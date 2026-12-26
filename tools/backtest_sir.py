#!/usr/bin/env python3
"""
Read only: GO 15m -> OK 5m -> SIR 15m on one pair's history. Prints a summary, sends nothing.

    python tools/backtest_sir.py SOLUSDT 365        LIST=1 prints every trade

  GO   wissam_go.go_signals, as on main
  OK   old: 5m dip with both lines < OK_LEVEL, then the first candle with both above EMA7
       new: first 5m candle with both above EMA7 AND both < OK_LEVEL   (wissam_go.ok_signal)
  SIR  after the new OK: first closed 15m candle (closing after the OK candle) with
       15m macdRSI and macdRSIx both < SIR_LEVEL, any colour            (wissam_go.sir_signal)
  A new GO ends the wait. Waits: OK_HOURS after the GO, SIR_HOURS after the OK.
  trade: entry = close of the signal candle, stop 0.2% below the last green line low
  at the GO, targets +0.5% / +1%, followed on 5m for 24h; target and stop inside one
  candle count as the stop. Fees FEE_RT round trip.
"""
import bisect, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wissam_go as g  # noqa: E402
sys.argv = sys.argv[:3]
import backtest_ok as b  # noqa: E402  (data fetch helpers)

OK_LEVEL = float(os.getenv("OK_LEVEL", "30"))
SIR_LEVEL = float(os.getenv("SIR_LEVEL", "57"))
OK_H = float(os.getenv("OK_HOURS", "24"))
SIR_H = float(os.getenv("SIR_HOURS", "24"))
FEE = b.FEE_RT
BUF = b.GREEN_BUF
LIST = os.getenv("LIST") == "1"
fmt = lambda ms: time.strftime("%m-%d %H:%M", time.gmtime(ms / 1000))


def main():
    end = int(time.time() * 1000)
    begin = end - b.DAYS * 86_400_000
    warm = begin - b.WARM_DAYS * 86_400_000
    k15, k1h, k5 = b.klines("15m", warm, end), b.klines("1h", warm - 20 * 86_400_000, end), b.klines("5m", warm, end)
    print(f"{b.SYM}: {len(k15)} x 15m, {len(k1h)} x 1h, {len(k5)} x 5m, {b.DAYS} days")
    flt = g.h1_filter_series([k[3] for k in k1h])
    flt = [None if j < 120 else v for j, v in enumerate(flt)]
    h1 = g.align_h1([k[4] for k in k15], [k[4] for k in k1h], flt)
    start = next(i for i, v in enumerate(h1) if v is not None)
    gos = [h for h in g.go_signals([k[1] for k in k15], [k[2] for k in k15], [k[3] for k in k15], h1, start=start)
           if k15[h["bar"]][0] >= begin]
    ev = g.connector_events([k[1] for k in k15], [k[2] for k in k15], g._macd([k[3] for k in k15], 15, 30))
    green, cur = [], None
    for e in ev:
        cur = e[0] if e else cur
        green.append(cur)
    c5, t5 = [k[3] for k in k5], [k[4] for k in k5]
    mr, mrx = g.macd_rsi(c5), g.macd_rsi_x(c5)
    sg, sgx = g.ema(mr, 7), g.ema(mrx, 7)
    c15, t15 = [k[3] for k in k15], [k[4] for k in k15]
    mr15, mrx15 = g.macd_rsi(c15), g.macd_rsi_x(c15)

    def follow(entry, t_from, stop):
        """5m path after t_from: result for target 0.5% and 1%."""
        j = bisect.bisect_right(t5, t_from)
        t_end = t_from + 24 * 3_600_000
        hit = {0.5: None, 1.0: None}
        s = None
        while j < len(k5) and t5[j] <= t_end:
            hi, lo = k5[j][1], k5[j][2]
            if s is None and stop and lo <= stop:
                s = j
            for tg in hit:
                if hit[tg] is None and (hi / entry - 1) * 100 >= tg:
                    hit[tg] = j
            j += 1
        done = t5[-1] >= t_end
        out = {}
        for tg, h in hit.items():
            if h is not None and (s is None or h < s):
                out[tg] = "win"
            elif s is not None:
                out[tg] = "loss"
            else:
                out[tg] = "flat" if done else "open"
        return out

    sets = {"OK old rule": [], "OK new rule": [], "SIR 15m": []}
    for n, h in enumerate(gos):
        go_close = k15[h["bar"]][4]
        nxt = k15[gos[n + 1]["bar"]][4] if n + 1 < len(gos) else 10**15
        until = min(go_close + int(OK_H * 3_600_000), nxt)
        gl = green[h["bar"]]
        i0 = bisect.bisect_right(t5, go_close)
        # old rule
        dip = None
        for i in range(i0, len(k5)):
            if t5[i] > until:
                break
            if None in (mr[i], mrx[i], sg[i], sgx[i]):
                continue
            if dip is None:
                if mr[i] < OK_LEVEL and mrx[i] < OK_LEVEL:
                    dip = i
            elif mr[i] > sg[i] and mrx[i] > sgx[i]:
                sets["OK old rule"].append((h, gl, c5[i], t5[i]))
                break
        # new rule
        ok = None
        for i in range(i0, len(k5)):
            if t5[i] > until:
                break
            if None in (mr[i], mrx[i], sg[i], sgx[i]):
                continue
            if mr[i] < OK_LEVEL and mrx[i] < OK_LEVEL and mr[i] > sg[i] and mrx[i] > sgx[i]:
                ok = i
                break
        if ok is None:
            continue
        sets["OK new rule"].append((h, gl, c5[ok], t5[ok]))
        s_until = min(t5[ok] + int(SIR_H * 3_600_000), nxt)
        for q in range(bisect.bisect_right(t15, t5[ok]), len(k15)):
            if t15[q] > s_until:
                break
            if None in (mr15[q], mrx15[q]):
                continue
            if mr15[q] < SIR_LEVEL and mrx15[q] < SIR_LEVEL:
                sets["SIR 15m"].append((h, gl, c15[q], t15[q]))
                break

    print(f"GO 15m: {len(gos)}   " + "   ".join(f"{k}: {len(v)}" for k, v in sets.items())
          + f"   (OK<{OK_LEVEL:g}, SIR<{SIR_LEVEL:g})")
    for name, rows in sets.items():
        res = []
        for h, gl, entry, t in rows:
            stop = gl * (1 - BUF / 100) if gl else None
            stop = stop if stop and stop < entry else None
            if not stop:
                continue
            r = follow(entry, t, stop)
            res.append((r, (stop / entry - 1) * 100, h, entry, t))
            if LIST:
                print(f"  {name:12s} GO {fmt(k15[h['bar']][0])}  signal close {fmt(t)}  entry {entry:.7g}"
                      f"  stop {stop:.7g} ({(stop / entry - 1) * 100:+.2f}%)  0.5%: {r[0.5]}  1%: {r[1.0]}")
        out = [f"{name}: {len(res)} with a green stop"]
        for tg in (0.5, 1.0):
            rs = [x for x in res if x[0][tg] in ("win", "loss", "flat")]
            if not rs:
                continue
            w = sum(x[0][tg] == "win" for x in rs)
            l = sum(x[0][tg] == "loss" for x in rs)
            avg = (w * tg - sum(abs(x[1]) for x in rs if x[0][tg] == "loss")) / len(rs)
            out.append(f"target {tg:g}%: win {w} ({w / len(rs) * 100:.0f}%), stop {l}, flat {len(rs) - w - l}, "
                       f"avg {avg:+.3f}% before fees, {avg - FEE:+.3f}% after")
        d = sorted(abs(x[1]) for x in res)
        if d:
            out.append(f"stop distance median {d[len(d) // 2]:.2f}%")
        print("\n  ".join(out))


if __name__ == "__main__":
    main()
