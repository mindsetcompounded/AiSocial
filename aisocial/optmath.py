"""Option math the pipeline does itself, so on-screen numbers are recalculated, not trusted."""
from __future__ import annotations

import math
from dataclasses import dataclass


def _ncdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs_price(kind: str, s: float, k: float, t_years: float, iv: float, r: float = 0.04) -> float:
    """Black-Scholes price (no dividends). kind: 'call' | 'put'."""
    if t_years <= 0 or iv <= 0:
        return max(s - k, 0.0) if kind == "call" else max(k - s, 0.0)
    d1 = (math.log(s / k) + (r + iv * iv / 2) * t_years) / (iv * math.sqrt(t_years))
    d2 = d1 - iv * math.sqrt(t_years)
    if kind == "call":
        return s * _ncdf(d1) - k * math.exp(-r * t_years) * _ncdf(d2)
    return k * math.exp(-r * t_years) * _ncdf(-d2) - s * _ncdf(-d1)


def bs_delta(kind: str, s: float, k: float, t_years: float, iv: float, r: float = 0.04) -> float:
    if t_years <= 0 or iv <= 0:
        itm = (s > k) if kind == "call" else (s < k)
        return (1.0 if kind == "call" else -1.0) if itm else 0.0
    d1 = (math.log(s / k) + (r + iv * iv / 2) * t_years) / (iv * math.sqrt(t_years))
    return _ncdf(d1) if kind == "call" else _ncdf(d1) - 1


def strike_for_delta(kind: str, s: float, target: float, t_years: float, iv: float,
                     step: float = 1.0) -> float:
    """Strike whose |delta| is closest to target, on a grid of `step`."""
    best, best_err = s, 9.0
    lo, hi = s * 0.4, s * 1.6
    k = round(lo / step) * step
    while k <= hi:
        err = abs(abs(bs_delta(kind, s, k, t_years, iv)) - target)
        if err < best_err:
            best, best_err = k, err
        k += step
    return round(best, 2)


@dataclass
class Card:
    """Key numbers card rows (label, value) plus any problems found in the director's inputs."""
    rows: list[tuple[str, str]]
    problems: list[str]


def _money(x: float) -> str:
    return f"${x:,.2f}" if abs(x) < 1000 else f"${x:,.0f}"


def _exp(expiry: str, dte: int) -> str:
    return f"{expiry} ({dte} DTE)" if expiry else f"{dte} DTE"


def key_numbers(kn) -> Card | None:
    """Recalculate the card from package.KeyNumbers. None when there is no trade card."""
    s, k, p, dte = kn.underlying_price, kn.strike, kn.premium, kn.dte
    rows: list[tuple[str, str]] = []
    probs: list[str] = []
    if kn.strategy == "csp":
        if k <= 0 or p <= 0 or dte <= 0:
            return Card([], ["CSP card needs strike, premium and DTE"])
        y = p / k
        rows = [("Strike (delta)", f"{_money(k)} ({kn.delta:.2f})"), ("Expiry", _exp(kn.expiry, dte)),
                ("Premium", f"{_money(p)} ({_money(p * 100)} per contract)"),
                ("Breakeven", _money(k - p)), ("Yield / annualized", f"{y:.2%} / {y * 365 / dte:.1%}"),
                ("Capital required", _money(k * 100)),
                ("Max loss", f"{_money((k - p) * 100)} if it goes to 0")]
        if not 0 <= dte <= 25:
            probs.append(f"CSP DTE {dte} is outside 0-25")
    elif kn.strategy == "covered_call":
        if s <= 0 or k <= 0 or p <= 0 or dte <= 0:
            return Card([], ["Covered call card needs stock price, strike, premium and DTE"])
        y = p / s
        rows = [("Stock / call strike", f"{_money(s)} / {_money(k)} ({kn.delta:.2f} delta)"),
                ("Expiry", _exp(kn.expiry, dte)), ("Premium", f"{_money(p)} ({_money(p * 100)} per contract)"),
                ("Downside breakeven", _money(s - p)), ("Yield / annualized", f"{y:.2%} / {y * 365 / dte:.1%}"),
                ("Max gain if called", _money((k - s + p) * 100)),
                ("Capital required", _money(s * 100)), ("Max loss", f"{_money((s - p) * 100)} if it goes to 0")]
        if not 0 <= dte <= 25:
            probs.append(f"Covered call DTE {dte} is outside 0-25")
    elif kn.strategy == "leap":
        if k <= 0 or p <= 0:
            return Card([], ["LEAP card needs strike and premium"])
        intrinsic = max(s - k, 0)
        extrinsic = max(p - intrinsic, 0)
        rows = [("Stock / strike", f"{_money(s)} / {_money(k)} ({kn.delta:.2f} delta)"),
                ("Expiry", _exp(kn.expiry, dte)), ("Cost", f"{_money(p * 100)} vs {_money(s * 100)} for 100 shares"),
                ("Breakeven at expiry", _money(k + p)),
                ("Extrinsic (time value)", f"{_money(extrinsic)} ({extrinsic / p:.0%} of premium)"),
                ("Max loss", f"{_money(p * 100)} (the premium)")]
        if dte and not 300 <= dte <= 550:
            probs.append(f"LEAP DTE {dte} is outside 10-18 months")
    elif kn.strategy == "pmcc":
        lk, lp = kn.long_strike, kn.long_premium
        if not (k > 0 and p > 0 and lk > 0 and lp > 0):
            return Card([], ["PMCC card needs both strikes and premiums"])
        debit = lp - p
        rows = [("LEAP strike / cost", f"{_money(lk)} / {_money(lp)}"),
                ("Short call strike / credit", f"{_money(k)} / {_money(p)}"),
                ("Expiry (short)", _exp(kn.expiry, dte)), ("Net debit", _money(debit * 100)),
                ("Short strike floor", f"{_money(lk + lp)} (LEAP strike + debit paid)"),
                ("Max loss", f"about {_money(debit * 100)} (net debit)")]
        if k <= lk + lp:
            probs.append(f"PMCC short strike {k} must be above LEAP strike + debit paid ({lk + lp:.2f})")
    elif kn.strategy == "backtest":
        rows = [("Win rate", f"{kn.win_rate_pct:.1f}%"), ("Total return", f"{kn.total_return_pct:.1f}%"),
                ("Buy and hold", f"{kn.buy_hold_return_pct:.1f}%"), ("Max drawdown", f"{kn.max_drawdown_pct:.1f}%")]
    else:
        return None
    return Card(rows, probs)


def payoff_at_expiry(legs, prices: list[float]) -> list[float]:
    """P&L in dollars at expiry for each price. legs: package.PayoffLeg."""
    out = []
    for x in prices:
        total = 0.0
        for leg in legs:
            sign = 1 if leg.side == "long" else -1
            if leg.kind == "stock":
                total += sign * (x - leg.strike) * 100 * leg.qty
            else:
                intrinsic = max(x - leg.strike, 0) if leg.kind == "call" else max(leg.strike - x, 0)
                total += sign * (intrinsic - leg.premium) * 100 * leg.qty
        out.append(total)
    return out
