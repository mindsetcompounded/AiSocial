# AISocial

Faceless, automated social videos (finance, health and more): AI script, AI voice,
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
data/queue/2026-12-06-emergency-fund/
    video.mp4
    item.json   # title, description, script, tags, topic, playlist, status
```

The video pipeline can add one with:

```bash
python -m review_queue add 2026-12-06-emergency-fund \
  --title "Why You Need an Emergency Fund" \
  --script @out/script.txt --description @out/description.txt \
  --tags "personal finance, saving money" --topic finance \
  --playlist "Money Basics" --video out/final.mp4
```

The scheduler reads approved items with `python -m review_queue list --status approved`
(JSON), or straight from the `item.json` files. Rejected items keep the reviewer's
note and a history of decisions.

The page also flags soft warnings: an empty or too-long title, description or tags
(YouTube limits), a missing video file, and finance or health videos with no disclaimer.

### Tests

```bash
python -m unittest
```
