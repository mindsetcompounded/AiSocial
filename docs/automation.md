# Daily automation (GitHub Actions)

`.github/workflows/daily-videos.yml` runs every day at 4 AM Central (and on demand from
the **Actions** tab, **Daily videos > Run workflow**):

1. makes the day's videos (`python -m aisocial daily`, 2 by default). Topics come from your
   list in `topics/my-topics.txt` first, then trend discovery (see docs/topics.md), and the
   topics used are committed back to the repo so they aren't repeated,
2. uploads each to YouTube **as a private draft** in its series playlist
   (`python -m scheduler run --drafts --all-pending`),
3. keeps the MP4s, captions and metadata as a download on the run page for 14 days
   (handy for TikTok, or if the YouTube upload is off).

A second workflow, **Post to Instagram**, posts those videos as Reels at 7 AM and 6 PM
Central with no review step. See docs/instagram.md.

**Review happens in YouTube Studio:** open the app, go to Content, watch each private
draft, then schedule it, publish it, or delete it. Nothing goes public on its own.

## One-time setup

Repo **Settings > Secrets and variables > Actions > New repository secret**:

| Secret | What | Needed |
|---|---|---|
| `ANTHROPIC_API_KEY` | writes the scripts (console.anthropic.com) | yes |
| `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN` | upload drafts; see docs/scheduler.md for how to get them | for YouTube upload |
| `INSTAGRAM_ACCESS_TOKEN` | posts Reels; see docs/instagram.md | for Instagram |
| `PEXELS_API_KEY` | stock footage, only if a pillar's style is `footage` | no |

Without the YouTube secrets the workflow still makes the videos; they're only in the
run's downloads.

## If Google keeps the app in Testing

Google sometimes won't let a personal app leave **Testing** (the Publish app button stays
greyed out). That works, with two catches:

- Add the brand Gmail under **Google Auth Platform > Audience > Test users**.
- The YouTube sign-in expires every 7 days. When it does, the upload step fails with
  "YouTube sign-in expired" and GitHub emails you about the failed run. The videos are
  still in the run's downloads. To renew, get a new token in the browser (below).

## Getting the YouTube refresh token in the browser (no computer setup)

1. Google Cloud > **Google Auth Platform > Clients > Create client**, type **Web application**,
   authorized redirect URI `https://developers.google.com/oauthplayground`. Put its ID and
   secret in the `YOUTUBE_CLIENT_ID` and `YOUTUBE_CLIENT_SECRET` secrets.
2. Open <https://developers.google.com/oauthplayground>, click the gear, tick
   **Use your own OAuth credentials** and paste the same ID and secret. Skipping this gives a
   token for Google's own client, which fails with "sign-in expired".
3. Scopes: `https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube`,
   then **Authorize APIs**, sign in with the brand account and pick the channel.
4. **Exchange authorization code for tokens**, copy the **Refresh token** into the
   `YOUTUBE_REFRESH_TOKEN` secret.

(`python -m scheduler auth` on a computer also works, with a Desktop-app client.)

## YouTube API audit (important)

YouTube locks every video uploaded through the API to **private** until the Google Cloud
project passes YouTube's free API compliance audit. Drafts are private anyway, so review
works from day one, but you can't make an API-uploaded video public until the audit is
approved. Apply early with the [YouTube API Services form](https://support.google.com/youtube/contact/yt_api_form).
Until then, download the video from the run page and post it by hand.

## Cost

GitHub Actions minutes are free for public repositories. Each video costs a few cents
of Claude usage for the script. The voice (Kokoro) is free and runs inside the job.
