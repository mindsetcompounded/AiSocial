# AISocial

Faceless, automated short videos (finance, health and more) for one YouTube channel.
This first piece is the **upload scheduler**: it takes videos a human has approved,
uploads them as private with a scheduled publish time, and files each into a playlist
by topic.

## How it works

1. Finished videos sit in the review queue: `data/queue/<id>/item.json` plus the video
   (`video.mp4`, or the first .mp4/.mov/.webm/.m4v in the folder). The review queue tool
   (`review_queue`) creates these as `pending`.
2. **Human review:** a person approves or rejects each one in the review queue.
   (`python -m scheduler approve <id>` also works.)
3. `python -m scheduler run` (from cron, hourly or daily):
   - picks up to `max_uploads_per_run` approved items,
   - gives each the next free slot from `config/schedule.json` (or its own `publish_at`),
   - uploads it as private with `publishAt`, so YouTube makes it public at that time,
   - adds it to a playlist, creating the playlist the first time,
   - writes `video_id`, `publish_at` and `status: uploaded` back to `item.json`, adds a
     `history` entry, and keeps every other key as it was (atomic write).
   Failures set `status: failed` with an `error`; send it back to approved to retry.
   If only the playlist step failed, the next run retries it without re-uploading.

`python -m scheduler status` lists the queue. `python -m scheduler run --dry-run` shows
what would happen without calling YouTube.

### Fields the scheduler reads from item.json

| field | notes |
|---|---|
| `title` | required, max 100 chars |
| `description`, `tags` | optional; the topic's tags from config are added |
| `topic` | finance / health / growth / other, or any alias listed in config (e.g. trading, personality); empty means `fallback_topic` |
| `playlist` | playlist **name**; if set it wins over the topic's playlist |
| `publish_at` | optional ISO time, e.g. `2026-12-10T22:00:00Z`; otherwise next free slot |
| `thumbnail` | optional image file name in the same folder |
| `made_for_kids` | default from config (`false`) |
| `contains_synthetic_media` | YouTube's altered/synthetic disclosure; default from config (`true`, since the voice is AI) |

A plain `<name>.json` with a `"video": "<file>"` key next to the video also works.

## Setup (one time, about 15 minutes)

1. Sign in to <https://console.cloud.google.com> with the brand's Google account and
   create a project (e.g. "Mindset Compounded uploader").
2. **APIs & Services > Library**: enable **YouTube Data API v3**.
3. **Google Auth Platform** (OAuth consent screen): app name, your email as support and
   developer contact, audience **External**. Then press **Publish app** (moving it to
   "In production"). Unverified is fine for your own account; you'll see an
   "unverified app" warning once at sign-in. Leaving it in Testing makes the sign-in
   expire after about 7 days.
4. **Clients > Create client**, type **Desktop app**. Copy the client ID and secret.
5. On the machine that will run uploads:
   ```
   pip install -r requirements.txt
   cp .env.example .env        # then paste the client ID and secret into .env
   python -m scheduler auth
   ```
   A browser opens: sign in, **pick the Mindset Compounded channel** if asked, allow
   access. It prints the channel it got and a `YOUTUBE_REFRESH_TOKEN=` line; paste
   that into `.env`.
6. `python -m scheduler run --dry-run`, then schedule `python -m scheduler run`
   (cron on Mac/Linux, Task Scheduler on Windows), e.g. hourly:
   `0 * * * * cd /path/to/AISocial && python -m scheduler run >> scheduler.log 2>&1`

`config/schedule.json` holds `channel_id`; a run refuses to upload if the sign-in
belongs to any other channel.

Keys are read **only** from environment variables: `YOUTUBE_CLIENT_ID`,
`YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`.

### Things to know

- Default quota: 100 uploads/day in their own bucket, plus 10,000 units/day for other
  calls (adding to a playlist costs 50, creating one 50).
  [Quota calculator](https://developers.google.com/youtube/v3/determine_quota_cost)
- If the OAuth consent screen stays in **Testing** mode, Google expires refresh tokens
  after about 7 days. Publish the consent screen (it can stay unverified for your own
  account) to keep the token working.
- Custom thumbnails need a phone-verified channel; a thumbnail failure is logged on the
  item but does not block the upload.

## Tests

`python -m pytest`
