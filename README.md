# AISocial: Mindset Compounded

Knowledge. Discipline. Growth. Faceless educational videos (trading, health 40+,
personality development) for the Mindset Compounded YouTube channel: AI script,
AI voice, motion graphics or stock footage, and a scheduler, with a quick human
review before anything is posted.

```
pipeline (script -> voice -> video)  ->  data/queue/<id>/  ->  review queue (approve / reject)
   ->  upload scheduler (private upload, scheduled publish, topic playlists)
```

| Part | Folder | Guide |
|---|---|---|
| Topics: your list first, then trend discovery | `topics/my-topics.txt`, `aisocial/trends.py` | [docs/topics.md](docs/topics.md) |
| Script, voice and video pipeline | `aisocial/` | [docs/pipeline.md](docs/pipeline.md) |
| Options channel director (daily long video + Shorts, rules, data sources) | `aisocial/director.py`, `prompts/` | [docs/options-director.md](docs/options-director.md) |
| Review queue (local web app) | `review_queue/` | [docs/review-queue.md](docs/review-queue.md) |
| YouTube upload scheduler | `scheduler/` | [docs/scheduler.md](docs/scheduler.md) |
| Daily run on GitHub Actions (drafts to YouTube Studio) | `.github/workflows/` | [docs/automation.md](docs/automation.md) |
| Instagram Reels auto-posting (7 AM, 12 PM, 6 PM Central) | `instagram/` | [docs/instagram.md](docs/instagram.md) |
| Channels: Mindset Compounded parent + child channels (Health Compounded) | `config/channels/` | [docs/channels.md](docs/channels.md) |

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # fill in the keys; .env is git-ignored, never commit it
```

The pipeline also needs ffmpeg (with libass) on your PATH.
