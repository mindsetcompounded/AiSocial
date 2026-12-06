# AISocial

Faceless educational videos (trading, health 40+, personal growth) on autopilot,
with a human check before anything is posted.

```
pick topic + playlist  ->  Claude writes script  ->  TTS voiceover  ->  Pexels stock clips
        ->  ffmpeg: cut clips to the voice, burn in captions  ->  output/<date>-<title>/ for review
```

Each run writes a folder with `video.mp4`, `captions.srt`, `script.json` and
`metadata.json` (title, description, hashtags, playlist, footage credits,
`status: pending_review`). Real runs are also copied into `data/queue/<id>/`
(`video.mp4` + `item.json`) for the review queue app. Nothing is uploaded from here.

## Setup

Needs Python 3.10+ and ffmpeg (with libass, which the standard builds have).

```bash
brew install ffmpeg            # macOS  (Linux: sudo apt install ffmpeg)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env           # then fill in the keys
```

Keys (`.env` is git-ignored, never commit it):

| Key | Used for | Where |
|---|---|---|
| `ANTHROPIC_API_KEY` | script writing | console.anthropic.com (or run `ant auth login` instead) |
| `PEXELS_API_KEY` | stock footage | pexels.com/api (free) |
| `ELEVENLABS_API_KEY` | optional premium voice | elevenlabs.io |

The default voice is Microsoft Edge's free neural TTS (`edge-tts`), so no voice key is needed to start.

## Use

```bash
python -m aisocial make --offline          # test run: no API calls, placeholder clips
python -m aisocial make                    # real video, topic picked from the mix
python -m aisocial make --topic health -n 3        # topics: trading | health | personality
python -m aisocial make --playlist "Money Myths"
python -m aisocial review                  # list videos waiting for you
python -m aisocial approve output/<folder> # or: reject output/<folder> --note "too salesy"
```

## Configure

Everything lives in `config/channel.yaml`:

- **channel**: name, `format` (`short` = 9:16 for Shorts/Reels/TikTok, `long` = 16:9), target length, per-topic disclaimers.
- **topic_mix**: how often each pillar is picked (trading, health = 40+ wellness, personality = personal growth).
- **playlists**: per topic, each with seed ideas. Used ideas are skipped; when a playlist runs dry, Claude invents a new idea in its theme.
- **llm / voice / footage / captions**: model, voice name, clips per video, caption style.

Values marked `GUESS` are placeholders to change.

## Guardrails

- The script prompt keeps finance and health content educational (no personal advice, no dosages, no stock picks), and a disclaimer is appended to the description per topic.
- Pexels footage is free to use; credits are saved in `metadata.json` and added to the description.
- Every video stops at `pending_review`; only approved ones should be scheduled.

## Layout

```
aisocial/
  topics.py    pick topic + playlist + idea
  script.py    Claude -> structured script (hook, scenes w/ footage queries, CTA, hashtags)
  voice.py     edge-tts / ElevenLabs, with word timings
  captions.py  word timings -> SRT + styled ASS captions
  footage.py   Pexels search + download (cached in cache/)
  video.py     ffmpeg: trim/loop clips per scene, concat, add voice, burn captions
  pipeline.py  runs it all, writes the review folder
config/channel.yaml
```

## Next steps

- Scheduler + upload (YouTube Data API first) for approved videos.
- Background music bed, ducked under the voice.
- Simple review page instead of the CLI.
