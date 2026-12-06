"""Generic, textbook backtests for the Backtest slot.

Underlying prices are real (Yahoo Finance daily closes). Option prices are MODELED with
Black-Scholes using the VIX (SPY) or VXN (QQQ) close as implied volatility, so results are a
simplified illustration, not real fills. The label says so on screen.

The rules here are generic examples from the brief, never the channel's own selection rules.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Callable

from .optmath import bs_price, strike_for_delta

VOL_INDEX = {"SPY": "^VIX", "QQQ": "^VXN", "TQQQ": "^VXN", "IWM": "^RVX"}
SOURCE = ("Yahoo Finance daily closes; option prices modeled with Black-Scholes using the "
          "{vol} close as implied volatility (no skew, slippage or commissions)")


@dataclass
class Test:
    id: str
    title: str
    rule: str
    ticker: str
    start: dt.date
    run: Callable


def _step(price: float) -> float:
    return 1.0 if price > 50 else 0.5


def short_put(days, closes, vols, delta, dte, every):
    """Sell a cash-secured put every `every` trading days with `dte` calendar days, hold to expiry.
    Returns equity curve (start 1.0), per-trade returns on capital."""
    eq, curve, trades = 1.0, [], []
    i, n = 0, len(days)
    while i < n:
        s, iv = closes[i], vols[i] / 100
        t = dte / 365
        k = strike_for_delta("put", s, delta, t, iv, _step(s))
        prem = bs_price("put", s, k, t, iv)
        expiry = days[i] + dt.timedelta(days=dte)
        j = i
        base = eq
        while j + 1 < n and days[j + 1] <= expiry:
            j += 1
            left = max((expiry - days[j]).days, 0) / 365
            mark = bs_price("put", closes[j], k, left, vols[j] / 100)
            curve.append((days[j], base * (1 + (prem - mark) / k)))
        settle = max(k - closes[j], 0)
        r = (prem - settle) / k
        trades.append(r)
        eq = base * (1 + r)
        if curve:
            curve[-1] = (days[j], eq)
        i = max(j, i + every) if j > i else i + every
    return curve, trades


def covered_call(days, closes, vols, delta, dte):
    """Hold shares, sell a call every cycle; if called away, buy back the shares at the close
    (generic textbook version). Equity normalized to 1.0."""
    shares, cash = 1.0 / closes[0], 0.0
    curve, trades = [], []
    i, n = 0, len(days)
    while i < n - 1:
        s, iv = closes[i], vols[i] / 100
        t = dte / 365
        k = strike_for_delta("call", s, delta, t, iv, _step(s))
        prem = bs_price("call", s, k, t, iv)
        cash += prem * shares
        expiry = days[i] + dt.timedelta(days=dte)
        j = i
        while j + 1 < n and days[j + 1] <= expiry:
            j += 1
            left = max((expiry - days[j]).days, 0) / 365
            curve.append((days[j], shares * closes[j] + cash - shares * bs_price("call", closes[j], k, left, vols[j] / 100)))
        owed = max(closes[j] - k, 0) * shares
        cash -= owed
        trades.append((prem - max(closes[j] - k, 0)) / s)
        curve[-1:] = [(days[j], shares * closes[j] + cash)]
        i = j if j > i else i + 1
    return curve, trades


def leap(days, closes, vols, delta, months):
    """Buy one LEAP call at the start and hold it to the end of the period."""
    s, iv = closes[0], vols[0] / 100
    t = months * 30.4 / 365
    k = strike_for_delta("call", s, delta, t, iv, _step(s))
    cost = bs_price("call", s, k, t, iv)
    expiry = days[0] + dt.timedelta(days=int(months * 30.4))
    curve = []
    for d, c, v in zip(days, closes, vols):
        left = max((expiry - d).days, 0) / 365
        curve.append((d, bs_price("call", c, k, left, v / 100) / cost))
    return curve, [curve[-1][1] - 1], {"strike": k, "cost": round(cost, 2), "expiry": str(expiry)}


def stats(curve, trades, closes):
    vals = [v for _, v in curve]
    peak, mdd = vals[0], 0.0
    dd = []
    for v in vals:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
        dd.append(v / peak - 1)
    wins = sum(1 for r in trades if r > 0)
    return {
        "trades": len(trades),
        "win_rate_pct": round(wins / len(trades) * 100, 1) if trades else 0,
        "total_return_pct": round((vals[-1] / vals[0] - 1) * 100, 1),
        "buy_hold_return_pct": round((closes[-1] / closes[0] - 1) * 100, 1),
        "max_drawdown_pct": round(mdd * 100, 1),
        "worst_trade_pct": round(min(trades) * 100, 2) if trades else 0,
        "drawdown_series": dd,
    }


def _sample(series, n=40):
    if len(series) <= n:
        return series
    step = (len(series) - 1) / (n - 1)
    return [series[round(i * step)] for i in range(n)]


def crash_windows(curve, closes_by_day):
    out = {}
    for name, a, b in (("Covid crash (Feb 19 - Mar 23, 2020)", dt.date(2020, 2, 19), dt.date(2020, 3, 23)),
                       ("2022 bear market (Jan 3 - Oct 12, 2022)", dt.date(2022, 1, 3), dt.date(2022, 10, 12))):
        pts = [(d, v) for d, v in curve if a <= d <= b]
        px = [(d, c) for d, c in closes_by_day if a <= d <= b]
        if len(pts) > 1 and len(px) > 1:
            out[name] = {"strategy_pct": round((pts[-1][1] / pts[0][1] - 1) * 100, 1),
                         "buy_hold_pct": round((px[-1][1] / px[0][1] - 1) * 100, 1)}
    return out


TESTS = [
    ("spy_weekly_20d_puts", "Selling 0.20 delta weekly puts on SPY", "SPY", dt.date(2018, 1, 2),
     "Every week, sell one 7-day put at about 0.20 delta, cash-secured, held to expiry.",
     lambda d, c, v: short_put(d, c, v, 0.20, 7, 5)),
    ("qqq_short_vs_long_dte_puts", "QQQ puts: 7 DTE vs 21 DTE", "QQQ", dt.date(2018, 1, 2),
     "Sell 0.20 delta puts on QQQ, 7 days out every week, compared with 21 days out every 3 weeks.",
     lambda d, c, v: (short_put(d, c, v, 0.20, 7, 5), short_put(d, c, v, 0.20, 21, 15))),
    ("qqq_covered_calls_vs_hold", "Covered calls on QQQ vs just holding", "QQQ", dt.date(2018, 1, 2),
     "Hold QQQ and sell a 0.20 delta call about 3 weeks out each cycle, compared with holding only.",
     lambda d, c, v: covered_call(d, c, v, 0.20, 21)),
    ("leap_10_vs_18_months_2022", "10- vs 18-month LEAPs through 2022", "QQQ", dt.date(2022, 1, 3),
     "Buy a 0.80 delta QQQ call on Jan 3, 2022, with 10 months vs 18 months to expiry, and hold through Oct 2022.",
     lambda d, c, v: (leap(d, c, v, 0.80, 10), leap(d, c, v, 0.80, 18))),
    ("tqqq_weekly_puts_2022", "Weekly puts on TQQQ through 2022", "TQQQ", dt.date(2021, 7, 1),
     "Every week, sell one 7-day put at about 0.15 delta on TQQQ, cash-secured, held to expiry (Jul 2021 - Dec 2022).",
     lambda d, c, v: short_put(d, c, v, 0.15, 7, 5)),
]


def run_test(test_id: str, history_fn, today: dt.date) -> dict:
    """history_fn(symbol, start, end) -> [(date, close)] (marketdata.Yahoo().history)."""
    tid, title, ticker, start, rule, fn = next(t for t in TESTS if t[0] == test_id)
    end = {"leap_10_vs_18_months_2022": dt.date(2022, 10, 31),
           "tqqq_weekly_puts_2022": dt.date(2022, 12, 30)}.get(tid, today)
    vol_sym = VOL_INDEX.get(ticker, "^VIX")
    px = history_fn(ticker, start, end)
    vx = dict(history_fn(vol_sym, start, end))
    rows = [(d, c, vx[d]) for d, c in px if d in vx]
    days, closes, vols = [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]
    if ticker == "TQQQ":  # 3x leveraged: scale the vol index
        vols = [v * 3 for v in vols]
    res = fn(days, closes, vols)
    out = {"id": tid, "title": title, "rule": rule, "ticker": ticker,
           "period": f"{days[0]} to {days[-1]}", "source": SOURCE.format(vol=vol_sym),
           "label": "Simplified illustration: real prices, modeled option prices"}
    by_day = list(zip(days, closes))

    def pack(curve, trades, extra=None):
        st = stats(curve, trades, [c for d, c in by_day if d >= curve[0][0]])
        dd = st.pop("drawdown_series")
        bh0 = next(c for d, c in by_day if d >= curve[0][0])
        bh = {d: c / bh0 for d, c in by_day}
        return {**st, **(extra or {}),
                "equity_curve": [round(v, 4) for _, v in _sample(curve)],
                "buy_hold_curve": [round(bh.get(d, 1), 4) for d, _ in _sample(curve)],
                "drawdown_curve_pct": [round(x * 100, 1) for x in _sample(dd)],
                "curve_dates": [str(d) for d, _ in _sample(curve)],
                "crashes": crash_windows(curve, by_day)}

    if tid in ("qqq_short_vs_long_dte_puts",):
        out["variants"] = {"7 DTE weekly": pack(*res[0]), "21 DTE every 3 weeks": pack(*res[1])}
    elif tid == "leap_10_vs_18_months_2022":
        out["variants"] = {"10-month LEAP": pack(res[0][0], res[0][1], res[0][2]),
                           "18-month LEAP": pack(res[1][0], res[1][1], res[1][2])}
    else:
        out["result"] = pack(*res)
    return out


def next_test(log: list[dict]) -> str:
    used = [e.get("backtest_id") for e in log if e.get("backtest_id")]
    for tid, *_ in TESTS:
        if tid not in used:
            return tid
    # all used: oldest first
    return min((t[0] for t in TESTS), key=lambda t: max(i for i, u in enumerate(used) if u == t))
