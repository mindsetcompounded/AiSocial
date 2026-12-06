"""Market inputs for the director. Every source is optional: when one fails, the run goes on
without it and the director falls back to historical or labelled example numbers.

- Yahoo Finance (free, no key, unofficial): prices, daily history, option chains with IV,
  next earnings date with an "estimated" flag.
- Financial Modeling Prep (FMP_API_KEY): earnings calendar with confirmed/estimated status,
  consensus EPS and revenue, results, market caps. Starter plan or above.
"""
from __future__ import annotations

import datetime as dt
import logging
import math
import os
import time
from typing import Any

import requests

from .rules import TickerInfo

log = logging.getLogger("marketdata")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
CT = dt.timezone(dt.timedelta(hours=-6))


def _stamp(ts: float | None = None) -> str:
    t = dt.datetime.fromtimestamp(ts or time.time(), tz=dt.timezone.utc).astimezone(CT)
    return t.strftime("%Y-%m-%d %H:%M CT")


class Yahoo:
    def __init__(self, session: requests.Session | None = None):
        self.s = session or requests.Session()
        self.s.headers.update(UA)
        self.crumb: str | None = None

    def _crumb(self) -> str | None:
        if self.crumb is None:
            try:
                self.s.get("https://fc.yahoo.com", timeout=10)
                r = self.s.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=10)
                self.crumb = r.text.strip() if r.ok and r.text and "<" not in r.text else ""
            except requests.RequestException:
                self.crumb = ""
        return self.crumb or None

    def history(self, symbol: str, start: dt.date, end: dt.date | None = None) -> list[tuple[dt.date, float]]:
        """Daily closes (adjusted)."""
        end = end or dt.date.today()
        p1 = int(dt.datetime.combine(start, dt.time()).timestamp())
        p2 = int(dt.datetime.combine(end + dt.timedelta(days=1), dt.time()).timestamp())
        r = self.s.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                       params={"period1": p1, "period2": p2, "interval": "1d", "events": "div,split"},
                       timeout=20)
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        closes = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or res["indicators"]["quote"][0]["close"]
        out = []
        for ts, c in zip(res.get("timestamp", []), closes):
            if c is not None:
                out.append((dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date(), float(c)))
        return out

    def quotes(self, symbols: list[str]) -> dict[str, dict]:
        crumb = self._crumb()
        out: dict[str, dict] = {}
        for i in range(0, len(symbols), 50):
            chunk = [s.replace(".", "-") for s in symbols[i:i + 50]]
            params = {"symbols": ",".join(chunk)}
            if crumb:
                params["crumb"] = crumb
            r = self.s.get("https://query1.finance.yahoo.com/v7/finance/quote", params=params, timeout=20)
            r.raise_for_status()
            for q in r.json().get("quoteResponse", {}).get("result", []):
                out[q["symbol"].replace("-", ".")] = q
        return out

    def chain(self, symbol: str, expiry: dt.date | None = None) -> dict:
        params = {}
        if expiry:
            params["date"] = int(dt.datetime.combine(expiry, dt.time(), tzinfo=dt.timezone.utc).timestamp())
        crumb = self._crumb()
        if crumb:
            params["crumb"] = crumb
        r = self.s.get(f"https://query2.finance.yahoo.com/v7/finance/options/{symbol}", params=params, timeout=20)
        r.raise_for_status()
        return r.json()["optionChain"]["result"][0]


class FMP:
    BASE = "https://financialmodelingprep.com/stable"

    def __init__(self, key: str, session: requests.Session | None = None):
        self.key = key
        self.s = session or requests.Session()

    def _get(self, path: str, **params) -> Any:
        r = self.s.get(f"{self.BASE}/{path}", params={**params, "apikey": self.key}, timeout=30)
        r.raise_for_status()
        return r.json()

    def earnings_calendar(self, start: dt.date, end: dt.date) -> list[dict]:
        return self._get("earnings-calendar", **{"from": str(start), "to": str(end), "includeReportTimes": "true"})

    def earnings_history(self, symbol: str) -> list[dict]:
        return self._get("earnings", symbol=symbol, limit=12)

    def market_caps(self, symbols: list[str]) -> dict[str, float]:
        out = {}
        for i in range(0, len(symbols), 50):
            for row in self._get("market-capitalization-batch", symbols=",".join(symbols[i:i + 50])) or []:
                out[row["symbol"]] = float(row.get("marketCap") or 0)
        return out


def _is_confirmed(row: dict) -> bool | None:
    for key in ("confirmed", "isConfirmed", "confirmationStatus", "status", "dateConfirmed"):
        if key in row:
            v = row[key]
            if isinstance(v, bool):
                return v
            return str(v).lower() in ("confirmed", "true", "1", "yes")
    return None


def earnings_dates(tickers: list[str], today: dt.date) -> dict[str, tuple[dt.date, bool]]:
    """Next earnings date and whether it is confirmed. FMP first, Yahoo as a fallback."""
    out: dict[str, tuple[dt.date, bool]] = {}
    key = os.environ.get("FMP_API_KEY", "").strip()
    if key:
        try:
            rows = FMP(key).earnings_calendar(today, today + dt.timedelta(days=120))
            want = set(tickers)
            for row in sorted(rows, key=lambda r: r.get("date", "")):
                sym = row.get("symbol")
                if sym in want and sym not in out and row.get("date"):
                    conf = _is_confirmed(row)
                    out[sym] = (dt.date.fromisoformat(row["date"][:10]), bool(conf))
        except (requests.RequestException, ValueError, KeyError) as e:
            log.warning("FMP earnings calendar failed: %s", e)
    missing = [t for t in tickers if t not in out]
    if missing:
        try:
            for sym, q in Yahoo().quotes(missing).items():
                ts = q.get("earningsTimestamp") or q.get("earningsTimestampStart")
                if ts:
                    d = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc).date()
                    if d >= today:
                        out[sym] = (d, not q.get("isEarningsDateEstimate", True))
        except (requests.RequestException, ValueError, KeyError) as e:
            log.warning("Yahoo quotes failed: %s", e)
    return out


def atm_iv(chain: dict, price: float) -> float | None:
    calls = chain.get("options", [{}])[0].get("calls", [])
    puts = chain.get("options", [{}])[0].get("puts", [])
    best = None
    for c in calls + puts:
        iv = c.get("impliedVolatility")
        if iv and iv > 0.01:
            d = abs(c["strike"] - price)
            if best is None or d < best[0]:
                best = (d, iv)
    return best[1] if best else None


def chain_snippet(y: Yahoo, symbol: str, price: float, today: dt.date, max_dte: int,
                  min_dte: int = 0, n_expiries: int = 3) -> list[dict]:
    """A few expiries with ~8 strikes each (bid/ask/IV) around the money, for the prompt."""
    base = y.chain(symbol)
    dates = [dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).date() for t in base.get("expirationDates", [])]
    dates = [d for d in dates if min_dte <= (d - today).days <= max_dte]
    if len(dates) > n_expiries:  # spread them out
        step = (len(dates) - 1) / (n_expiries - 1)
        dates = [dates[round(i * step)] for i in range(n_expiries)]
    out = []
    for d in dates:
        ch = y.chain(symbol, d)
        opt = ch.get("options", [{}])[0]
        rows = []
        for side in ("puts", "calls"):
            near = sorted(opt.get(side, []), key=lambda c: abs(c["strike"] - price))[:8]
            for c in sorted(near, key=lambda c: c["strike"]):
                rows.append({"type": side[:-1], "strike": c["strike"], "bid": c.get("bid"), "ask": c.get("ask"),
                             "iv": round(c.get("impliedVolatility") or 0, 3), "oi": c.get("openInterest")})
        out.append({"expiry": str(d), "dte": (d - today).days, "contracts": rows})
    return out


def gather_tickers(tickers: list[str], today: dt.date) -> tuple[dict[str, TickerInfo], bool]:
    """Prices, ATM IV and next earnings for the universe. Returns (infos, any_live_data)."""
    infos = {t: TickerInfo(t) for t in tickers}
    live = False
    y = Yahoo()
    try:
        for sym, q in y.quotes(tickers).items():
            if sym in infos and q.get("regularMarketPrice"):
                infos[sym].price = float(q["regularMarketPrice"])
                infos[sym].price_time = _stamp(q.get("regularMarketTime"))
                live = True
    except (requests.RequestException, ValueError, KeyError) as e:
        log.warning("Yahoo prices failed: %s", e)
    for sym, (d, conf) in earnings_dates(tickers, today).items():
        if sym in infos:
            infos[sym].next_earnings, infos[sym].earnings_confirmed, infos[sym].earnings_known = d, conf, True
    return infos, live


def add_chains(infos: dict[str, TickerInfo], symbols: list[str], pillar: str, today: dt.date) -> None:
    """Option chain snippets for the allowed tickers (first few only, to keep the prompt small)."""
    y = Yahoo()
    lo, hi = (300, 550) if pillar == "leaps" else (0, 25)
    for sym in symbols:
        info = infos.get(sym)
        if not info or not info.price:
            continue
        try:
            snip = chain_snippet(y, sym, info.price, today, hi, lo)
            if snip:
                info.extra["option_chain"] = snip
                info.extra["chain_time"] = _stamp()
                ivs = [c["iv"] for e in snip for c in e["contracts"] if c["iv"]]
                info.iv = sorted(ivs)[len(ivs) // 2] if ivs else None
        except (requests.RequestException, ValueError, KeyError, IndexError) as e:
            log.warning("Option chain for %s failed: %s", sym, e)


# ---------- earnings week (Saturday) and recap (Friday) ----------

def week_bounds(today: dt.date, pillar: str) -> tuple[dt.date, dt.date]:
    if pillar == "earnings_week_ahead":  # the coming Monday-Friday
        mon = today + dt.timedelta(days=(7 - today.weekday()) % 7 or 7)
    else:  # this week's Monday-Friday
        mon = today - dt.timedelta(days=today.weekday())
    return mon, mon + dt.timedelta(days=4)


def implied_move(y: Yahoo, sym: str, price: float, report: dt.date, timing: str) -> dict | None:
    """ATM straddle on the first expiry after the report, as % of price."""
    base = y.chain(sym)
    dates = [dt.datetime.fromtimestamp(t, tz=dt.timezone.utc).date() for t in base.get("expirationDates", [])]
    after = report if timing.lower().startswith(("bmo", "before", "pre")) else report + dt.timedelta(days=1)
    exp = next((d for d in dates if d >= after), None)
    if not exp:
        return None
    opt = y.chain(sym, exp).get("options", [{}])[0]

    def mid(c):
        b, a = c.get("bid") or 0, c.get("ask") or 0
        return (a + b) / 2 if a and b else (c.get("lastPrice") or 0)
    calls = {c["strike"]: c for c in opt.get("calls", [])}
    puts = {c["strike"]: c for c in opt.get("puts", [])}
    common = sorted(set(calls) & set(puts), key=lambda k: abs(k - price))
    if not common:
        return None
    k = common[0]
    straddle = mid(calls[k]) + mid(puts[k])
    iv = ((calls[k].get("impliedVolatility") or 0) + (puts[k].get("impliedVolatility") or 0)) / 2
    return {"expiry": str(exp), "strike": k, "straddle": round(straddle, 2),
            "implied_move_pct": round(straddle / price * 100, 1), "atm_iv": round(iv, 3), "time": _stamp()}


def past_moves(y: Yahoo, sym: str, history: list[dict], n: int = 8) -> list[float]:
    """Absolute % move from the close before each past report to the close after it."""
    past = [h for h in history if h.get("epsActual") is not None and h.get("date")][:n]
    if not past:
        return []
    start = dt.date.fromisoformat(past[-1]["date"][:10]) - dt.timedelta(days=10)
    closes = y.history(sym, start)
    moves = []
    for h in past:
        d = dt.date.fromisoformat(h["date"][:10])
        before = [c for day, c in closes if day < d]
        after = [c for day, c in closes if day > d]
        same = [c for day, c in closes if day == d]
        # unknown timing: use close before the date vs close after it (covers both bmo and amc)
        if before and (after or same):
            a = after[0] if after else same[0]
            moves.append(round(abs(a / before[-1] - 1) * 100, 1))
    return moves


def earnings_week(pillar: str, today: dt.date, prefer: set[str], state: dict, max_n: int = 10) -> dict:
    """Inputs for the Week Ahead / Recap videos. Needs FMP_API_KEY for the calendar."""
    key = os.environ.get("FMP_API_KEY", "").strip()
    mon, fri = week_bounds(today, pillar)
    out: dict[str, Any] = {"week": f"{mon} to {fri}", "companies": [], "source_notes": []}
    if not key:
        out["source_notes"].append("No earnings calendar source configured (FMP_API_KEY missing).")
        return out
    fmp, y = FMP(key), Yahoo()
    try:
        rows = fmp.earnings_calendar(mon, fri)
    except requests.RequestException as e:
        out["source_notes"].append(f"Earnings calendar failed: {e}")
        return out
    syms = sorted({r["symbol"] for r in rows if r.get("symbol") and "." not in r["symbol"]})
    try:
        caps = fmp.market_caps(syms)
    except requests.RequestException:
        caps = {}
    rows = [r for r in rows if r.get("symbol") in caps]
    rows.sort(key=lambda r: (r["symbol"] not in prefer, -caps.get(r["symbol"], 0)))
    if pillar == "earnings_recap":
        planned = set(state.get("week_ahead", {}).get("symbols", []))
        if planned:
            rows = [r for r in rows if r["symbol"] in planned]
    seen, picked = set(), []
    for r in rows:
        if r["symbol"] not in seen:
            seen.add(r["symbol"])
            picked.append(r)
        if len(picked) >= max_n:
            break
    try:
        quotes = y.quotes([r["symbol"] for r in picked])
    except requests.RequestException:
        quotes = {}
    week_state = state.setdefault("week_ahead", {}).setdefault("pre", {})
    for r in picked:
        sym = r["symbol"]
        conf = _is_confirmed(r)
        c = {"symbol": sym, "date": r.get("date"), "timing": r.get("time") or r.get("reportTime") or "unknown",
             "status": "confirmed" if conf else "estimated", "market_cap_bn": round(caps.get(sym, 0) / 1e9),
             "eps_estimate": r.get("epsEstimated"), "revenue_estimate": r.get("revenueEstimated")}
        if pillar == "earnings_recap":
            c.update({"eps_actual": r.get("epsActual"), "revenue_actual": r.get("revenueActual")})
        price = (quotes.get(sym) or {}).get("regularMarketPrice")
        try:
            hist = fmp.earnings_history(sym)
            last = next((h for h in hist if h.get("epsActual") is not None
                         and h.get("date", "") < str(mon)), None)
            if last:
                c["last_quarter"] = {k: last.get(k) for k in ("date", "epsActual", "epsEstimated",
                                                               "revenueActual", "revenueEstimated")}
            moves = past_moves(y, sym, [h for h in hist if h.get("date", "") < str(mon)])
            if moves:
                c["past_moves_pct"] = moves
                c["avg_past_move_pct"] = round(sum(moves) / len(moves), 1)
        except (requests.RequestException, ValueError, KeyError) as e:
            out["source_notes"].append(f"{sym} history failed: {e}")
        try:
            if pillar == "earnings_week_ahead" and price and r.get("date"):
                im = implied_move(y, sym, float(price), dt.date.fromisoformat(r["date"][:10]), c["timing"])
                if im:
                    c["implied"] = im
                    week_state[sym] = im
            elif pillar == "earnings_recap":
                pre = week_state.get(sym)
                if pre:
                    c["implied_before"] = pre
                if price:
                    ch = y.chain(sym)
                    iv_now = atm_iv(ch, float(price))
                    if iv_now:
                        c["atm_iv_now"] = round(iv_now, 3)
                        if pre and pre.get("atm_iv"):
                            c["iv_drop_pct"] = round((1 - iv_now / pre["atm_iv"]) * 100, 1)
                d = dt.date.fromisoformat(r["date"][:10])
                closes = y.history(sym, d - dt.timedelta(days=7), today)
                before = [cl for day, cl in closes if day < d]
                after = [cl for day, cl in closes if day > d] if not c["timing"].lower().startswith(("bmo", "pre")) \
                    else [cl for day, cl in closes if day >= d]
                if before and after:
                    c["actual_move_pct"] = round((after[0] / before[-1] - 1) * 100, 1)
        except (requests.RequestException, ValueError, KeyError, IndexError) as e:
            out["source_notes"].append(f"{sym} options failed: {e}")
        out["companies"].append(c)
    if pillar == "earnings_week_ahead":
        state["week_ahead"]["symbols"] = [c["symbol"] for c in out["companies"]]
        state["week_ahead"]["week"] = out["week"]
    out["quiet_week"] = len(out["companies"]) < 5
    out["data_time"] = _stamp()
    return out


def market_snapshot(today: dt.date) -> dict:
    """Trend and volatility context for market-conditions videos (real data, with timestamp)."""
    y = Yahoo()
    out: dict[str, Any] = {"time": _stamp()}
    try:
        for sym in ("SPY", "QQQ", "^VIX", "^VIX3M"):
            closes = y.history(sym, today - dt.timedelta(days=400))
            px = [c for _, c in closes]
            if len(px) < 200:
                continue
            row = {"last": round(px[-1], 2), "change_5d_pct": round((px[-1] / px[-6] - 1) * 100, 2),
                   "change_1m_pct": round((px[-1] / px[-22] - 1) * 100, 2)}
            if not sym.startswith("^"):
                row["sma50"] = round(sum(px[-50:]) / 50, 2)
                row["sma200"] = round(sum(px[-200:]) / 200, 2)
                rets = [math.log(px[i] / px[i - 1]) for i in range(len(px) - 20, len(px))]
                mean = sum(rets) / len(rets)
                row["hv20_pct"] = round(math.sqrt(sum((r - mean) ** 2 for r in rets) / (len(rets) - 1) * 252) * 100, 1)
            out[sym] = row
        if "^VIX" in out and "^VIX3M" in out:
            out["vix_term_structure"] = "contango" if out["^VIX3M"]["last"] > out["^VIX"]["last"] else "backwardation"
    except (requests.RequestException, ValueError, KeyError, IndexError) as e:
        out["error"] = str(e)
    return out
