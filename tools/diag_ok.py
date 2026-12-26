#!/usr/bin/env python3
"""Read only: print the 5m macdRSI / macdRSIx / EMA7 values for one pair over a window,
and where the scanner's OK rule (dip below LEVEL, then both above EMA7) fires after a GO."""
import os, sys, time
import requests
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import wissam_go as g
SYM, GO_CLOSE, END = sys.argv[1], sys.argv[2], sys.argv[3]          # times "2026-12-25T08:00"
LEVEL = float(os.getenv("OK_LEVEL", "30"))
ts = lambda s: int(time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M")) - time.timezone) * 1000
go_c, end = ts(GO_CLOSE), ts(END)
kl = requests.get(f"https://data-api.binance.vision/api/v3/klines?symbol={SYM}&interval=5m"
                  f"&endTime={end}&limit=1000", timeout=25).json()
c = [float(k[4]) for k in kl]; lo = [float(k[3]) for k in kl]; hi = [float(k[2]) for k in kl]
mr, mrx = g.macd_rsi(c), g.macd_rsi_x(c)
sg, sgx = g.ema(mr, 7), g.ema(mrx, 7)
dip = None
for i, k in enumerate(kl):
    t_close = int(k[6])
    if t_close <= go_c:
        continue
    yel = mr[i] > sg[i] and mrx[i] > sgx[i]
    mark = ""
    if dip is None and mr[i] < LEVEL and mrx[i] < LEVEL:
        dip = i; mark = "  <- dip: both below %g" % LEVEL
    elif dip is not None and yel and "OK" not in str(mark):
        mark = "  <- OK (first both above EMA7 after the dip)"
    t = time.strftime("%H:%M", time.gmtime(int(k[0]) / 1000))
    print(f"{t} close {c[i]:.7f} hi {hi[i]:.7f} lo {lo[i]:.7f} | mr {mr[i]:5.1f} sg {sg[i]:5.1f} | "
          f"mrx {mrx[i]:5.1f} sgx {sgx[i]:5.1f} | {'YELLOW' if yel else 'red'}{mark}")
    if "OK (" in mark:
        dip = None  # keep printing, but only mark the first OK
        LEVEL = -1
