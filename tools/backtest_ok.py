#!/usr/bin/env python3
"""
Backtest of the live rules on one pair's history: GO on 15m, then OK on 5m.
Read only: fetches public Binance candles and prints a summary; sends nothing.

    python tools/backtest_ok.py ETHUSDT 180

Rules, as in wissam_scan.py / wissam_go.py on main:
  GO   wissam_go.go_signals on closed 15m candles, 1h filter from closed 1h candles
  OK   after a GO candle closes, within OK_HOURS: a 5m candle with macdRSI and
       macdRSIx both below OK_LEVEL, then the first later 5m candle with both above
       their EMA7. A new GO restarts the wait; after an OK the coin waits for a new GO.
  trade entry = close of the OK candle. Targets +0.5% and +1%. Followed on 5m
       candles for 24h. A target and a stop inside the same candle count as the stop.
  stops  far  = low of the last green/blue connector line at the GO (the live stop)
         near = lowest 5m low from the dip candle to the OK candle
"""
import bisect
import csv
import os
import sys
import time

import requests

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wissam_go as g  # noqa: E402

SYM = sys.argv[1] if len(sys.argv) > 1 else "ETHUSDT"
DAYS = int(sys.argv[2]) if len(sys.argv) > 2 else 180
OK_LEVEL = float(os.getenv("OK_LEVEL", "30"))
OK_HOURS = float(os.getenv("OK_HOURS", "24"))
HOLD_H = 24
GREEN_BUF = float(os.getenv("GREEN_BUF", "0.2"))   # % below the green wave low
FEE_RT = float(os.getenv("FEE_RT", "0.2"))         # % round trip (0.1% each side)
WARM_DAYS = 12
HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"]
S = requests.Session()
S.headers["User-Agent"] = "wissam-backtest/1.0"
MS = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000}


def get(path):
    for h in HOSTS:
        for a in range(3):
            try:
                r = S.get(h + path, timeout=25)
                if r.status_code == 200:
                    return r.json()
                time.sleep(2 + a * 3)
            except Exception:
                time.sleep(1 + a)
    raise RuntimeError("no data for " + path)


def klines(tf, start, end):
    out, t = [], start
    while t < end:
        kl = get(f"/api/v3/klines?symbol={SYM}&interval={tf}&startTime={t}&endTime={end}&limit=1000")
        if not kl:
            break
        out += [(int(k[0]), float(k[2]), float(k[3]), float(k[4]), int(k[6])) for k in kl]
        t = int(kl[-1][0]) + MS[tf]
        time.sleep(0.15)
    now = int(time.time() * 1000)
    return [k for k in out if k[4] < now]          # closed candles only


def main():
    end = int(time.time() * 1000)
    begin = end - DAYS * 86_400_000
    warm = begin - WARM_DAYS * 86_400_000
    k15, k1h, k5 = klines("15m", warm, end), klines("1h", warm - 20 * 86_400_000, end), klines("5m", warm, end)
    print(f"{SYM}: {len(k15)} x 15m, {len(k1h)} x 1h, {len(k5)} x 5m")

    # GO, exactly as the scanner computes it
    flt = g.h1_filter_series([k[3] for k in k1h])
    flt = [None if j < 120 else v for j, v in enumerate(flt)]
    h1 = g.align_h1([k[4] for k in k15], [k[4] for k in k1h], flt)
    start = next(i for i, v in enumerate(h1) if v is not None)
    gos = [h for h in g.go_signals([k[1] for k in k15], [k[2] for k in k15], [k[3] for k in k15], h1, start=start)
           if k15[h["bar"]][0] >= begin]

    # low of the last GREEN line (MACD 15/30 connector) at each 15m bar
    green = g.connector_events([k[1] for k in k15], [k[2] for k in k15], g._macd([k[3] for k in k15], 15, 30))
    green_low, cur = [], None
    for ev in green:
        if ev:
            cur = ev[0]
        green_low.append(cur)

    # 5m series once
    c5 = [k[3] for k in k5]
    t5 = [k[4] for k in k5]
    mr, mrx = g.macd_rsi(c5), g.macd_rsi_x(c5)
    sg, sgx = g.ema(mr, 7), g.ema(mrx, 7)

    trades = []
    for n, h in enumerate(gos):
        go_close = k15[h["bar"]][4]
        nxt = k15[gos[n + 1]["bar"]][4] if n + 1 < len(gos) else 10**15
        until = min(go_close + int(OK_HOURS * 3_600_000), nxt)
        i = bisect.bisect_right(t5, go_close)
        dip = ok = None
        while i < len(k5) and t5[i] <= until:
            if None not in (mr[i], mrx[i], sg[i], sgx[i]):
                if dip is None:
                    if mr[i] < OK_LEVEL and mrx[i] < OK_LEVEL:
                        dip = i
                elif mr[i] > sg[i] and mrx[i] > sgx[i]:
                    ok = i
                    break
            i += 1
        if ok is None:
            continue
        entry = c5[ok]
        far = h["line_low"] if h.get("line_low") and h["line_low"] < entry else None
        near = min(k[2] for k in k5[dip:ok + 1])
        near = near if near < entry else None
        gl = green_low[h["bar"]]
        grn = gl * (1 - GREEN_BUF / 100) if gl else None
        grn = grn if grn and grn < entry else None
        res = {"go": time.strftime("%Y-%m-%d %H:%M", time.gmtime(k15[h["bar"]][0] / 1000)),
               "ok": time.strftime("%Y-%m-%d %H:%M", time.gmtime(k5[ok][0] / 1000)),
               "entry": entry, "far": far, "near": near}
        # follow on 5m
        t05 = t10 = sf = sn = sg_ = None
        mfe = mae = 0.0
        j, stop_t = ok + 1, t5[ok] + HOLD_H * 3_600_000
        while j < len(k5) and t5[j] <= stop_t:
            _, hi, lo, _, _ = k5[j]
            up, dn = (hi / entry - 1) * 100, (lo / entry - 1) * 100
            mfe, mae = max(mfe, up), min(mae, dn)
            if far and sf is None and lo <= far:
                sf = j
            if near and sn is None and lo <= near:
                sn = j
            if grn and sg_ is None and lo <= grn:
                sg_ = j
            if t05 is None and up >= 0.5:
                t05 = j
            if t10 is None and up >= 1.0:
                t10 = j
            j += 1
        open_ = t5[-1] < stop_t and (t10 is None)

        def outcome(s):
            if t10 is not None and (s is None or t10 < s):
                return "1%"
            if t05 is not None and (s is None or t05 < s):
                return "0.5%"
            if s is not None:
                return "stop"
            return "open" if open_ else "none"
        def res_for(tgt, s):
            if tgt is not None and (s is None or tgt < s):
                return "win"
            if s is not None:
                return "loss"
            return "open" if open_ else "flat"
        res.update(far05=res_for(t05, sf) if far else "no stop", far10=res_for(t10, sf) if far else "no stop",
                   near05=res_for(t05, sn) if near else "no stop", near10=res_for(t10, sn) if near else "no stop",
                   green05=res_for(t05, sg_) if grn else "no stop", green10=res_for(t10, sg_) if grn else "no stop",
                   green_pct=(grn / entry - 1) * 100 if grn else None)
        res.update(far_pct=(far / entry - 1) * 100 if far else None,
                   near_pct=(near / entry - 1) * 100 if near else None,
                   out_far=outcome(sf) if far else "no stop", out_near=outcome(sn) if near else "no stop",
                   mfe=round(mfe, 2), mae=round(mae, 2),
                   min_to_05=(t05 - ok) * 5 if t05 is not None else None)
        trades.append(res)

    print(f"period: {time.strftime('%Y-%m-%d', time.gmtime(begin / 1000))} -> "
          f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime(end / 1000))} UTC  ({DAYS} days)")
    print(f"GO 15m: {len(gos)}   OK 5m: {len(trades)}   (OK level {OK_LEVEL:g}, wait {OK_HOURS:g}h)")

    def summary(name, pfx, pct):
        line = [name]
        for tgt, lab in (("05", 0.5), ("10", 1.0)):
            rs = [t for t in trades if t[pfx + tgt] in ("win", "loss", "flat")]
            if not rs:
                line.append(f"target {lab:g}%: nothing resolved")
                continue
            n = len(rs)
            w = sum(1 for t in rs if t[pfx + tgt] == "win")
            l = sum(1 for t in rs if t[pfx + tgt] == "loss")
            f = n - w - l
            avg = (w * lab - sum(abs(t[pct]) for t in rs if t[pfx + tgt] == "loss")) / n
            line.append(f"target {lab:g}%: {n} resolved, win {w} ({w / n * 100:.0f}%), stop {l} ({l / n * 100:.0f}%), "
                        f"flat {f}, avg per trade {avg:+.3f}% (after {FEE_RT:g}% fees {avg - FEE_RT:+.3f}%)")
        d = sorted(abs(t[pct]) for t in trades if t[pct] is not None)
        if d:
            m = len(d)
            med = d[m // 2] if m % 2 else (d[m // 2 - 1] + d[m // 2]) / 2
            line.append(f"stop distance median {med:.2f}% (avg {sum(d) / m:.2f}%)")
        print("\n  ".join(line))
    summary("FAR stop (live: low of last green/blue line)", "far", "far_pct")
    summary("NEAR stop (lowest 5m low dip -> OK)", "near", "near_pct")
    summary(f"GREEN stop ({GREEN_BUF:g}% below the low of the last green line on 15m)", "green", "green_pct")
    print("no usable green stop:", sum(1 for t in trades if t["green05"] == "no stop"))
    print("no usable far stop:", sum(1 for t in trades if t["far05"] == "no stop"),
          " no usable near stop:", sum(1 for t in trades if t["near05"] == "no stop"),
          " still open:", sum(1 for t in trades if t["far10"] == "open" or t["near10"] == "open"))

    # how long after the GO the OK came, and whether that matters (green stop)
    from datetime import datetime as _D
    def _h(t):
        return (_D.strptime(t["ok"], "%Y-%m-%d %H:%M") - _D.strptime(t["go"], "%Y-%m-%d %H:%M")).total_seconds() / 3600
    hs = sorted(_h(t) for t in trades)
    if hs:
        print(f"GO -> OK delay: median {hs[len(hs) // 2]:.1f}h, quarter of them within {hs[len(hs) // 4]:.1f}h, "
              f"three quarters within {hs[3 * len(hs) // 4]:.1f}h")

    def _grp(label, rs):
        rs = [t for t in rs if t["green05"] in ("win", "loss", "flat")]
        if not rs:
            return
        n = len(rs)
        out = [f"{label}: {n}"]
        for tgt, lab in (("05", 0.5), ("10", 1.0)):
            w = sum(t["green" + tgt] == "win" for t in rs)
            avg = (w * lab - sum(abs(t["green_pct"]) for t in rs if t["green" + tgt] == "loss")) / n
            out.append(f"target {lab:g}% win {w / n * 100:.0f}% avg {avg:+.3f}%")
        print(" | ".join(out))
    for lo, hi in ((0, 2), (2, 6), (6, 12), (12, 25)):
        _grp(f"OK {lo}-{hi}h after GO", [t for t in trades if lo <= _h(t) < hi])
    for mo in sorted({t["ok"][:7] for t in trades}):
        _grp(f"month {mo}", [t for t in trades if t["ok"].startswith(mo)])

    with open(f"backtest_{SYM}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(trades[0]) if trades else ["go"])
        w.writeheader()
        w.writerows(trades)


if __name__ == "__main__":
    main()
