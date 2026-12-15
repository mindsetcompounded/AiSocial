# Options channel director

Finance runs follow the weekly cadence (`cadence:` in `config/channel.yaml`, since 2026-12-15): **one Short
a day for six days** (a small "Shorts day" package: one clip, no long video, Claude at effort medium) and
**one long 16:9 video for the slot on Sunday** (effort high). Before that, every day made a long video plus 3 Shorts. About
selling options (cash-secured puts, covered calls, the Wheel) and LEAPs. Claude writes a
14-section video package; the code enforces the rules it shouldn't be trusted with, recalculates
the numbers, and draws the video locally.

## What runs when

| When (Central) | Run | What it makes |
|---|---|---|
| Every day 4 AM | morning | The day's slot from the weekly schedule (private settings) |
| Friday 4:30 PM | evening | Earnings Recap, after the close (skipped while live data is off) |

Every video is uploaded to YouTube Studio as a **private draft** with "altered or synthetic
content" set to yes. Review it there. Shorts go to Instagram automatically at 7 AM and 6 PM
(the long video never goes to Instagram).

Manual run: Actions > Daily videos > Run workflow, category `finance`, and optionally a `slot`
(`csp`, `covered_calls`, `wheel`, `leaps`, `backtest`, `market_conditions`, `basics`,
`taxes_accounts`, `psychology`, `earnings_week_ahead`, `earnings_recap`).

## What the code enforces (not left to the model)

- **Slot and playlist**: weekday -> slot, with weekly rotations (basics / taxes / psychology; covered
  calls / Wheel). Playlist follows the slot.
- **Tickers**: universe, multi-expiry list, rotation over the video log, and the earnings filter.
  Unknown or unconfirmed earnings dates block the ticker. Short options get a latest allowed expiry
  before the next report. Claude only sees tickers that pass.
- **Market calendar**: NYSE holidays and half days (computed), Fed / CPI / jobs dates from
  `config/market-events.yaml`. Expiries on holidays are rejected.
- **Variety**: background theme and palette never repeat within 5 videos and never reuse an exact
  combination; format not twice in a row and max 2 of the last 10; hook type not twice in a row;
  title structure not reused in the last 10; opening and outro lines not repeated.
- **Confidentiality**: viewer-facing text is scanned for lines that hint at how examples were chosen
  ("our scanner", "passed our filter", ...), hype ("free money", "guaranteed") and trade instructions.
- **Numbers**: breakeven, yield, annualized return, capital required and max loss are recalculated
  from the trade inputs and drawn on the key numbers card. PMCC short strike is checked against
  LEAP strike + debit. DTE ranges (0-25, 10-18 months) are checked.
- **Length and structure**: word count for the target length, at least 4 chapters, 3 clips of
  20-35 seconds (`shorts.target_seconds`, `shorts.clips_per_video`), no caveat or disclaimer wording
  in the opening, hooks, title, thumbnail or first scenes, 8-12 hashtags, title under 60 characters with the search phrase in the first 40.

If a package breaks a rule, Claude gets the list once and must fix it; if it still fails, no video
is made that run.

## Brand constants (fixed in code)

Watermark at the top, a cold open (the opening line and first scene from frame one), then the
2-second intro sting, lower-third chapter titles, end screen with "watch next" and "subscribe" slots
plus the disclaimer, same narrator voice. The disclaimer is also in every description. Shorts open
on the hook card and show the disclaimer on the end card (retention tweaks, 2026-12-12).

## Private settings (required)

The brief's internal rules are confidential and this repo is public, so they live in the GitHub
secret **`DIRECTOR_SETTINGS`** (the whole YAML file pasted as the value). It holds the internal
rules text, the ticker universe and multi-expiry list, rotation and variety thresholds, the
weekly schedule and video lengths. `config/director.example.yaml` shows the shape with placeholder
values; without the secret, runs fall back to it and log a warning.

## Live data is off (current setting)

`director.live_data: false` in `config/channel.yaml` (Andy, 2026-12-06): no live quotes, option
chains or earnings calendar. Every number is labelled "Example numbers" or is real historical data
with its period and source, and no current trade is presented, so the earnings filter isn't needed.
Free historical closes (Yahoo) still feed backtests and market-conditions charts when reachable.
The Saturday Earnings Week Ahead slot becomes an evergreen earnings-concept lesson (IV crush,
earnings gaps, implied vs actual moves with past examples) in the Basics playlist, and the Friday
evening Earnings Recap run is skipped. Set `live_data: true` (and add `FMP_API_KEY`) to turn the
live features below back on.

## Data sources (used when live data is on)

| Input | Source now | Cost | Notes |
|---|---|---|---|
| Prices, option chains (bid/ask/IV), next earnings date + "estimated" flag | Yahoo Finance | Free | Unofficial and can throttle or change. Failures fall back to historical or "Example numbers". |
| Earnings calendar with confirmed/estimated, consensus, results, market caps, past report dates | Financial Modeling Prep (`FMP_API_KEY`) | Starter $29/mo ($19/mo billed yearly) | Needed for Week Ahead / Recap and a reliable earnings filter. |
| Market trend and volatility (SMA, VIX term structure, HV) | Yahoo Finance daily closes | Free | For market-conditions videos. |
| Backtests | Yahoo daily closes + Black-Scholes with VIX/VXN as IV | Free | Labelled "Simplified illustration". Real option-price backtests need historical chains (ORATS from $199/mo, ThetaData from $40/mo). |
| Fed / CPI / jobs dates | `config/market-events.yaml` (federalreserve.gov, bls.gov) | Free | Add 2028 dates when published. |
| Channel analytics | YouTube Analytics API | Free | Needs the refresh token re-issued with the `yt-analytics.readonly` scope. CTR and retention curves aren't in the API's basic reports. |
| S&P 100 and multi-expiry lists | `DIRECTOR_SETTINGS` | Free | Refresh a few times a year. |

## Not built yet

- Music bed (the music mood is recorded but no track is mixed in).
- Pinned comment: written into the metadata, but YouTube's API can't pin, so paste it in Studio.
- Thumbnails: text and idea are in the metadata; no image is generated.
- Instagram analytics.
