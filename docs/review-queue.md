# AISocial

Knowledge. Discipline. Growth. A faceless educational video brand (trading, health 40+,
personality development): AI script, AI voice,
stock footage and a scheduler, with a quick human review before anything is posted.

## Review queue

A small local web page for checking each finished video before it is posted:
watch the video, read the script, fix the title, description and tags, then
approve or reject (with a reason).

Needs only Python 3.10+; no packages to install.

```bash
python -m review_queue seed      # optional: add 3 sample videos to try it
python -m review_queue serve     # open http://127.0.0.1:8765
```

Keyboard: `J`/`K` next and previous, `A` approve, `R` reject (type the reason, then Enter).

### How videos get into the queue

Each video is a folder under `data/queue/` (change it with `--dir` or `REVIEW_QUEUE_DIR`):

```
data/queue/2026-12-06-200-day-average/
    video.mp4
    item.json   # title, description, script, tags, topic, playlist, sources, format, status
```

The video pipeline can add one with:

```bash
python -m review_queue add 2026-12-06-200-day-average \
  --title "Why Smart Investors Watch the 200-Day Moving Average" \
  --script @out/script.txt --description @out/description.txt \
  --tags "stock market, investing" --topic trading --format short \
  --source https://www.investopedia.com/terms/m/movingaverage.asp \
  --playlist "Market Concepts" --video out/final.mp4
```

The scheduler reads approved items with `python -m review_queue list --status approved`
(JSON), or straight from the `item.json` files. Rejected items keep the reviewer's
note and a history of decisions.

Topics follow the three pillars: `trading`, `health`, `personality`. The page flags
soft warnings (they never block approval): an empty or too-long title, description or
tags (YouTube limits), a missing video file, trading or health videos with no disclaimer
or no sources, and hype wording the brand rules out ("guaranteed", "risk-free",
"miracle" and similar). Times are shown in Central Time. Shorts (9:16) and long-form
(16:9) videos both display at their real shape.

The upload scheduler writes back `uploaded` or `failed`; those have their own tabs.

### Tests

```bash
python -m unittest
```
