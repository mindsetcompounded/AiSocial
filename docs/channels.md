# Channels: one parent brand, child channels under it

**Mindset Compounded** is the parent brand. Its settings are `config/channel.yaml`, and its
accounts (Gmail, Google sign-in, Facebook, Meta business portfolio, this GitHub repo) are shared
by every channel. Each other channel is a **child** that lists only what is different.

| Channel | Video settings | YouTube | Instagram | Workflows |
|---|---|---|---|---|
| Mindset Compounded (parent, finance) | `config/channel.yaml` | `config/schedule.json` | `config/instagram.json` | Daily videos, Post to Instagram |
| Health Compounded (health over 40) | `config/channels/health.yaml` | `config/schedule-health.json` | `config/instagram-health.json` | Health Compounded videos, Post Health Compounded to Instagram |

A child inherits everything it doesn't set (LLM, voice, captions, footage). `topic_mix` and
`playlists` replace the parent's whole lists. Run a child locally with
`python -m aisocial --channel health make` (or `AISOCIAL_CHANNEL=health`).

## How the channels are kept apart

- **Videos**: each child writes to its own folders (`output/health`, `data/queue-health`) and its
  run downloads are named `health-videos-<n>`, so nothing from one channel reaches another.
- **YouTube**: one Google sign-in owns both channels, but each channel has its own refresh token.
  The health workflow reads `YOUTUBE_REFRESH_TOKEN_HEALTH`, and uploads stop if the token's
  channel isn't the `channel_id` in `config/schedule-health.json`.
- **Instagram**: one Meta token (the "publisher" system user) serves every account. Each channel
  posts as the username in its `instagram-*.json`; the run stops if it can't find that account.
- **Seed ideas**: `state/health-ideas.json` records ideas already used, so they aren't repeated.

## Turning on Health Compounded

1. **YouTube token**: sign in again exactly as for the parent (`python -m scheduler auth`, or the
   OAuth Playground), but on Google's "Choose an account or brand account" screen pick
   **Health Compounded**. Save the refresh token as the repo secret `YOUTUBE_REFRESH_TOKEN_HEALTH`.
   While the OAuth app is in Testing mode this token also expires every 7 days.
2. **Instagram**: in business.facebook.com add the Health Compounded Page and Instagram account
   to the Mindset Compounded portfolio, and give the "publisher" system user full control of both.
   The existing `INSTAGRAM_ACCESS_TOKEN` then covers it (generate a new system-user token if Meta
   asks for one). Pause with repo variable `INSTAGRAM_HEALTH_AUTO_POST = off`.
3. Daily videos run at 4:30 AM Central (pause: repo variable `HEALTH_DAILY = off`). Instagram
   posts at 8 AM, 1 PM and 7 PM Central.

## Adding another channel later

Copy `config/channels/health.yaml` to `config/channels/<key>.yaml` and change it, copy the two
JSON files and the two health workflows, and change `health` to `<key>` in them.
