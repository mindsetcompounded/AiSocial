# Topic photos

Real photos of what the narrator is talking about sit behind each scene of both channels' Shorts
and long videos (Andy, 2026-12-13). Code: `aisocial/photos.py`. Settings: `photos:` in
`config/channel.yaml` (Health Compounded inherits them and only changes `fallback_query`).

## How it works

- The script writer gives every scene a `photo_query` (2-5 words, e.g. "retiree reading
  statements", "woman 50s checking blood pressure"). Without one, key words from the scene's
  headline are used, then the channel's `fallback_query`.
- Staying on topic (Andy 2026-12-13): results are ranked by how many of the query's words the
  photo's own tags/description carry, and photos matching none are dropped. If too few are left, a
  shorter search on the same subject runs (the last two words, then the first two). The channel's
  `fallback_query` is used only when nothing at all is found, for one photo.
- Each scene gets one photo per ~2.5 seconds it is on screen (`seconds_per_photo`), at most 3
  (`max_per_scene`). The hook card borrows the first scene's search. No photo repeats in a video.
- Each photo fills the frame with a slow push-in or pull-out (some drift sideways) and crossfades
  into the next one.
- Photos are tinted with the look's colours: navy on Mindset Compounded (`tint`), mint on Health
  Compounded (`tint_light`, plus a slight blur). The tint is a little stronger behind the headline
  and the caption band, so graphics, the 2D props and the captions stay readable.
- Story scenes (stick figures) keep their full cartoon. Set `story_scenes: true` to put photos
  behind them too (the cartoon covers the frame, so this only matters if that changes).
- Offline runs (`--offline`) use no photos.

## Sources (free licences only, never random search-engine images)

| Source | Key | Licence |
|---|---|---|
| Pexels | `PEXELS_API_KEY` (not set: Pexels paused new keys in Dec 2026) | Pexels License: free, no credit needed |
| Pixabay | `PIXABAY_API_KEY` (set 2026-12-13, free at pixabay.com/api/docs) | Pixabay Content License |
| Wikimedia Commons | none | only public domain, CC0, CC BY, CC BY-SA JPEG photos |

They are tried in that order; a source without its key is skipped. Wikimedia Commons is off by
default: in the 2026-12-13 test runs its search often returned off-topic photos (a vintage car
for "monitor showing price table", app logos). Add `wikimedia` to `providers` to fill gaps from it.
With no key and no Commons, scenes keep the plain channel background. Every video's photos are listed
in `photos.json` next to it, and the description gets a "Photos:" line (with author and licence
for Commons photos, as CC BY / BY-SA ask).

To turn photos off: `photos: {enabled: false}`, or `formats: [short]` for Shorts only.

## Professional look (Mindset Compounded)

`animation.style: pro` (`aisocial/pro.py`): glass panels with depth, 3D bars, a faint light sweep,
and story scenes shown as full-screen photos with a glass caption bar, instead of the cartoon cast,
props, confetti and stick figures. Each scene's `ticket` ("Label: value", max 4) pins the worked
example's numbers in a "THE TRADE" box top-right. Health Compounded uses `style: cartoon`.
