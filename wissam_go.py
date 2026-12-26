"""
إشارة GO — نقل حرفي لمنطق مؤشّر "Clean Momentum RSI MACD + Connector" على إطار 15 دقيقة.

تسلسل الإشارة كما في المؤشّر:
    1) مربّع أحمر: أوّل شمعة يفشل فيها فلتر الساعة
       (فلتر الساعة "ناجح" = macdRSI > 80 أو macdRSI أحمر أو macdRSIx أحمر على 1h)
       الأصفر في كلّ مكان = الخطّ فوق متوسّطه EMA7، والأحمر = تحته أو عليه
    2) خطّ أخضر (MACD 15/30) أو أزرق (MACD 30/50) ظهر خلال آخر 6 شمعات،
       وإلّا ننتظر ظهور خطّ جديد ما دام المربّع أحمر
    3) macdRSI فوق متوسّطه EMA7، و macdRSIx فوق متوسّطه EMA7، و RSI5 > 50  =>  GO
    المربّع الأخضر يلغي الدورة كلّها.

فلتر الساعة يُقرأ كما يقرؤه request.security بلا lookahead على الشموع التاريخية:
كلّ شمعة 15 دقيقة ترى آخر شمعة ساعة مغلقة عند إغلاقها هي.

لا اعتماد إلّا على المكتبة القياسية.
"""

# ════════════════════════════════════════════════════════════
#  الإعدادات الافتراضية — نفس قيم المؤشّر
# ════════════════════════════════════════════════════════════
DEFAULTS = {
    "rsi_len": 14, "macd_fast": 15, "macd_slow": 30,   # macdRSI
    "sig_len": 7,                                      # signalRSI = EMA(macdRSI, 7)
    "x_fast": 12, "x_slow": 26, "x_rsi": 15,           # macdRSIx
    "h1_level": 80.0,                                  # فلتر الساعة: macdRSI فوق هذا
    "lookback": 6,                                     # عمر الخطّ الأخضر/الأزرق بالشمعات
    "rsi5_len": 5, "rsi5_min": 50.0,                   # RSI 5 فوق هذا
}


# ════════════════════════════════════════════════════════════
#  سلاسل مطابقة لـ Pine (None = na)
# ════════════════════════════════════════════════════════════
def _first(v):
    s = 0
    while s < len(v) and v[s] is None:
        s += 1
    return s


def ema(v, p):
    """ta.ema — يتخطّى na في البداية ويبدأ بمتوسّط بسيط."""
    out = [None] * len(v)
    s = _first(v)
    if len(v) - s < p:
        return out
    prev = sum(v[s:s + p]) / p
    out[s + p - 1] = prev
    k = 2 / (p + 1)
    for i in range(s + p, len(v)):
        prev = v[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rma(v, p):
    """ta.rma"""
    out = [None] * len(v)
    s = _first(v)
    if len(v) - s < p:
        return out
    prev = sum(v[s:s + p]) / p
    out[s + p - 1] = prev
    for i in range(s + p, len(v)):
        prev = (prev * (p - 1) + v[i]) / p
        out[i] = prev
    return out


def _rsi_of_delta(delta, length, pine_rsi=False):
    gain = [None if d is None else max(d, 0.0) for d in delta]
    loss = [None if d is None else max(-d, 0.0) for d in delta]
    ag, al = rma(gain, length), rma(loss, length)
    out = []
    for g, l in zip(ag, al):
        if g is None or l is None:
            out.append(None)
        elif pine_rsi:                       # ta.rsi
            out.append(100.0 if l == 0 else 0.0 if g == 0 else 100 - 100 / (1 + g / l))
        else:                                # الصيغة المكتوبة يدوياً في المؤشّر
            rs = 100.0 if l == 0 else g / l
            out.append(100 - 100 / (1 + rs))
    return out


def _macd(c, fast, slow):
    ef, es = ema(c, fast), ema(c, slow)
    return [None if (a is None or b is None) else a - b for a, b in zip(ef, es)]


def macd_rsi(c, k=DEFAULTS):
    m = _macd(c, k["macd_fast"], k["macd_slow"])
    d = [None if (i == 0 or m[i] is None or m[i - 1] is None) else m[i] - m[i - 1]
         for i in range(len(m))]
    return _rsi_of_delta(d, k["rsi_len"])


def macd_rsi_x(c, k=DEFAULTS):
    m = _macd(c, k["x_fast"], k["x_slow"])
    d = []
    for i in range(len(m)):
        if m[i] is None:
            d.append(None)
        elif i > 0 and m[i - 1] is not None:
            d.append(m[i] - m[i - 1])
        else:
            d.append(0.0)                    # nz(macdx[1], macdx)
    return _rsi_of_delta(d, k["x_rsi"])


def rsi(c, length):
    d = [None] + [c[i] - c[i - 1] for i in range(1, len(c))]
    return _rsi_of_delta(d, length, pine_rsi=True)


def _gt(a, b):
    """مقارنة Pine: أيّ na يعطي false"""
    return a is not None and b is not None and a > b


def _le(a, b):
    return a is not None and b is not None and a <= b


# ════════════════════════════════════════════════════════════
#  فلتر الساعة — f_h1()
# ════════════════════════════════════════════════════════════
def h1_filter_series(c1h, k=DEFAULTS):
    """True = المربّع أخضر (الدورة ملغاة)، False = أحمر."""
    mr = macd_rsi(c1h, k)
    sg = ema(mr, k["sig_len"])
    mrx = macd_rsi_x(c1h, k)
    sgx = ema(mrx, k["sig_len"])
    out = []
    for i in range(len(c1h)):
        ok = _gt(mr[i], k["h1_level"]) or _le(mr[i], sg[i]) or _le(mrx[i], sgx[i])
        out.append(ok)
    return out


def align_h1(close_times_15, close_times_1h, values_1h):
    """لكلّ شمعة 15د: قيمة آخر شمعة ساعة أُغلقت عند إغلاقها أو قبله (None إن لم توجد)."""
    out, j = [], -1
    for t in close_times_15:
        while j + 1 < len(close_times_1h) and close_times_1h[j + 1] <= t:
            j += 1
        out.append(values_1h[j] if j >= 0 else None)
    return out


# ════════════════════════════════════════════════════════════
#  MACD High-Low Connector — آخر شمعة ظهر فيها خطّ
# ════════════════════════════════════════════════════════════
def connector_events(highs, lows, macd_line):
    """يرجع لكلّ شمعة (رُسم خطّ صاعد هنا؟, قاع الخطّ, قمّة الخطّ)."""
    last_low = last_high = None
    low_bar = high_bar = None
    out = []
    for i, m in enumerate(macd_line):
        drawn = None
        if m is not None and m < 0:
            if last_low is None or lows[i] < last_low:
                last_low, low_bar = lows[i], i
        if m is not None and m > 0:
            if last_high is None or highs[i] > last_high:
                last_high, high_bar = highs[i], i
        if last_low is not None and last_high is not None:
            if low_bar < high_bar:
                drawn = (last_low, last_high)       # خطّ أخضر/أزرق
            last_low = last_high = None
            low_bar = high_bar = None
        out.append(drawn)
    return out


# ════════════════════════════════════════════════════════════
#  التسلسل الكامل على 15 دقيقة
# ════════════════════════════════════════════════════════════
def go_signals(highs, lows, closes, h1, k=DEFAULTS, start=0):
    """
    highs/lows/closes: شموع 15د مغلقة.
    h1: قيمة فلتر الساعة لكلّ شمعة 15د (True أخضر، False أحمر، None غير متاح).
    start: أوّل شمعة تبدأ عندها الحالة (حين يصبح فلتر الساعة متاحاً).
    يرجع قائمة بالشمعات التي ظهرت فيها GO، مع قاع آخر خطّ صاعد.
    """
    n = len(closes)
    mr = macd_rsi(closes, k)
    sig = ema(mr, k["sig_len"])
    mrx = macd_rsi_x(closes, k)
    sigx = ema(mrx, k["sig_len"])
    r5 = rsi(closes, k["rsi5_len"])

    green = connector_events(highs, lows, _macd(closes, 15, 30))   # MACD 1 (15/30)
    blue = connector_events(highs, lows, _macd(closes, 30, 50))    # MACD 2 (30/50)

    last_green = last_blue = None
    line_low = None                 # قاع آخر خطّ ظهر
    armed = line_ok = False
    prev_filter = None
    hits = []

    for i in range(n):
        if green[i]:
            last_green, line_low = i, green[i][0]
        if blue[i]:
            last_blue = i
            if not green[i]:
                line_low = blue[i][0]
        if i < start:
            continue

        h1_ok = bool(h1[i])                       # na في Pine v6 يُقرأ false
        last_line = max(-1 if last_green is None else last_green,
                        -1 if last_blue is None else last_blue)
        new_line = last_line == i
        red_start = (not h1_ok) and (prev_filter is True)

        if h1_ok:
            armed = line_ok = False
        elif red_start:
            armed = True
            line_ok = last_line >= 0 and (i - last_line) <= k["lookback"]
        elif armed and not line_ok and new_line:
            line_ok = True

        go = (not h1_ok and armed and line_ok
              and _gt(mr[i], sig[i])
              and _gt(mrx[i], sigx[i])
              and _gt(r5[i], k["rsi5_min"]))
        if go:
            armed = line_ok = False
            hits.append({"bar": i, "line_low": line_low,
                         "mr": mr[i], "mrx": mrx[i], "rsi5": r5[i]})
        prev_filter = h1_ok
    return hits


# ════════════════════════════════════════════════════════════
#  OK على 5 دقائق — المرحلة الثانية بعد GO
# ════════════════════════════════════════════════════════════
def ok_signal(closes5, close_times5, armed_from, until, level=30.0, k=DEFAULTS):
    """
    بعد GO: أوّل شمعة 5د مغلقة يكون فيها macdRSI و macdRSIx معاً أصفرين
    (كلّ خطّ فوق متوسّطه EMA7) ومعاً تحت `level` على الشمعة نفسها => OK.
    هذه قاعدة المؤشّر نفسها (f_5m_ok): لا OK إذا صعد الخطّان فوق الحدّ قبل أن يصفرّا.
    armed_from / until: أوقات إغلاق بالميلّي ثانية تحدّ النافذة.
    يرجع {"bar", "dip_bar", "mr", "mrx"} أو None؛ dip_bar أوّل شمعة بعد GO نزل فيها
    الخطّان معاً تحت `level` (قد تكون شمعة OK نفسها).
    """
    mr, mrx = macd_rsi(closes5, k), macd_rsi_x(closes5, k)
    sg, sgx = ema(mr, k["sig_len"]), ema(mrx, k["sig_len"])
    dip = None
    for i in range(1, len(closes5)):
        t = close_times5[i]
        if t <= armed_from:
            continue
        if t > until:
            break
        if None in (mr[i], mrx[i], sg[i], sgx[i]):
            continue
        if mr[i] < level and mrx[i] < level:
            if dip is None:
                dip = i
            if mr[i] > sg[i] and mrx[i] > sgx[i]:
                return {"bar": i, "dip_bar": dip, "mr": mr[i], "mrx": mrx[i]}
    return None


def sir_signal(closes15, close_times15, armed_from, until, level=57.0, k=DEFAULTS):
    """
    بعد OK: أوّل شمعة 15د مغلقة بعد شمعة OK يكون فيها macdRSI و macdRSIx معاً
    تحت `level` (57)، دون شرط اللون => SIR.
    armed_from / until: أوقات إغلاق بالميلّي ثانية تحدّ النافذة.
    يرجع {"bar", "mr", "mrx"} أو None.
    """
    mr, mrx = macd_rsi(closes15, k), macd_rsi_x(closes15, k)
    for i in range(1, len(closes15)):
        t = close_times15[i]
        if t <= armed_from:
            continue
        if t > until:
            break
        if None in (mr[i], mrx[i]):
            continue
        if mr[i] < level and mrx[i] < level:
            return {"bar": i, "mr": mr[i], "mrx": mrx[i]}
    return None
