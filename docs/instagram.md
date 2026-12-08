# Instagram Reels (automatic)

`.github/workflows/post-instagram.yml` posts the daily videos to
[@mindsetcompounded](https://www.instagram.com/mindsetcompounded/) as Reels:
one at **7 AM**, **12 PM** and **6 PM Central**, every day, newest video first. There is no review step for
Instagram: every daily video that isn't marked rejected gets posted.

How it works, per run:

1. Looks at the daily runs' videos (run downloads named `videos-<n>`, under 72 hours old), newest run first.
2. Picks the first one that isn't posted yet (a git tag `ig-<video id>` marks posted videos).
3. Checks the token belongs to @mindsetcompounded, or stops.
4. Puts the MP4 on a temporary release so Instagram can download it, posts the Reel with
   the title, description, a disclaimer and hashtags as the caption, then deletes the release.

Uses Meta's Instagram API with **Unified login** (or an older Instagram-login token; the
code tells them apart). No Facebook Page is needed.

## One-time setup

1. [developers.facebook.com](https://developers.facebook.com/): log in with the brand
   Facebook account and click **Get Started**.
2. [My Apps](https://developers.facebook.com/apps/) > **Create App**: name it
   *Mindset Compounded Publisher*, use case **Manage messaging & content on Instagram**,
   create a business portfolio under the brand name if asked.
3. In the app: **Use cases > Customize > API setup with Unified login**. Make sure
   `instagram_content_publish` is on. Under **Generate access tokens**, **Add account** and
   sign in as mindsetcompounded, accept the tester invite on instagram.com (Settings >
   Website permissions > Apps and websites > Tester invites), then **Generate token**
   (shown only once).
4. Repo [Settings > Secrets and variables > Actions > New repository secret](https://github.com/mindsetcompounded/AiSocial/settings/secrets/actions/new):
   name `INSTAGRAM_ACCESS_TOKEN`, value = the token.
   **If "Add account" fails** with "Unable to add a user with a role on the app's owning
   business": make a free Facebook Page *Mindset Compounded*, link the Instagram account to
   it, then in Business settings > Users > System users > Add (Admin), assign the app,
   the Instagram account and the Page with full control, and **Generate token** (app:
   Mindset Compounded Publisher, expiry Never, permissions instagram_basic,
   instagram_content_publish, pages_show_list, pages_read_engagement). Use that token.
5. Test: **Actions > Post to Instagram > Run workflow** with *Only show what would be posted*
   ticked. Then run it once without the tick to post for real.

The app can stay in Development mode: posting to your own account doesn't need App Review.

## Pause or resume

Repo **Settings > Secrets and variables > Actions > Variables > New repository variable**:
`INSTAGRAM_AUTO_POST` = `off`. Delete it (or set `on`) to resume. Manual runs still work.

To stop one video from posting, there's no review step, so delete the Reel in Instagram
after it goes up.

## Token

A Unified-login token's expiry is shown in the dashboard's configuration preview; older
Instagram-login tokens last 60 days and each run renews them. If a run fails with "Instagram sign-in expired", click **Generate token** again in the
dashboard and replace the secret.

## Notes

- Instagram allows 100 API posts per 24 hours; we use 3.
- The repo is public, so the temporary release is public for the minute or two Instagram
  needs to download it (the video goes public on Instagram right after anyway).
- **Cover:** each Short gets a `cover.jpg` (1080x1920, title text in the middle so the
  profile grid's crop shows it), sent as the Reel's cover. Videos without one use the frame
  at 2.5 s (`cover_frame_ms`) instead of the blank first frame.
- Caption settings (hashtag count, brand hashtag, disclaimer) are in `config/instagram.json`.
- Preview a caption: `python -m instagram caption output/<id>/metadata.json`.
