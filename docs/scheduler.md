# AISocial

Faceless, automated short videos (finance, health and more) for one YouTube channel.
This first piece is the **upload scheduler**: it takes videos a human has approved,
uploads them as private with a scheduled publish time, and files each into a playlist
by topic.

## How it works

1. Each video in `queue/` has a JSON sidecar next to it (see `queue/example-compound-interest.json`).
   Everything starts as `"status": "draft"`.
2. **Human review:** watch the video, then approve it:
   `python -m scheduler approve my-video.json` (or edit `status` to `approved`).
3. `python -m scheduler run` (from cron, hourly or daily):
   - picks up to `max_uploads_per_run` approved items,
   - gives each the next free slot from `config/schedule.json` (or its own `publish_at`),
   - uploads it as private with `publishAt`, so YouTube makes it public at that time,
   - adds it to the topic's playlist, creating the playlist the first time,
   - writes `video_id`, `publish_at` and `status: uploaded` back to the sidecar.
   Failures set `status: failed` with an `error`; fix and set it back to `approved` to retry.
   If only the playlist step failed, the next run retries it without re-uploading.

`python -m scheduler status` lists the queue. `python -m scheduler run --dry-run` shows
what would happen without calling YouTube.

### Sidecar fields

| field | required | notes |
|---|---|---|
| `video` | yes | file name, relative to the sidecar |
| `title` | yes | max 100 chars |
| `topic` | yes | must be a key under `topics` in the config |
| `description`, `tags`, `thumbnail` | no | topic tags are added automatically |
| `publish_at` | no | ISO time with zone, e.g. `2026-12-10T22:00:00Z`; otherwise next free slot |
| `made_for_kids` | no | default `false` |
| `contains_synthetic_media` | no | YouTube's "altered or synthetic content" disclosure, default `false` |

## Setup

1. Google Cloud Console: create a project, enable **YouTube Data API v3**, create an
   OAuth client of type **Desktop app**.
2. `pip install -r requirements.txt`
3. Put the client id and secret in your environment (or a `.env` file, which git ignores;
   see `.env.example`).
4. `python -m scheduler auth`: sign in as the channel's account; it prints
   `YOUTUBE_REFRESH_TOKEN`. Add that to the environment too.
5. Edit `config/schedule.json` (time zone, publish times, topics and playlist titles).
6. Try `python -m scheduler run --dry-run`, then add a cron entry, e.g.
   `0 * * * * cd /path/to/AISocial && python -m scheduler run >> scheduler.log 2>&1`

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
