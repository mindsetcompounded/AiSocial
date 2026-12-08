# Where video topics come from

Every video starts from a topic. The daily run picks them in this order:

> **Finance runs:** while `director.enabled` is true in `config/channel.yaml`, finance runs make
> the options channel's weekly slot videos instead (see docs/options-director.md), so the
> order below applies to health, personality and mix runs of the Mindset Compounded channel.
> The Health Compounded channel follows its own 730-day calendar and doesn't use this list.


1. **Your topic list**: `topics/my-topics.txt`. Anything you write there is made first, top to
   bottom, whatever the category of the run.
2. **Trend discovery** (the default when your list is empty): the run looks at what people are
   paying attention to right now and turns it into evergreen, educational ideas for the three
   pillars. "Trends, not news": a jump in chip stocks becomes "Why chip stocks move together, and
   what sector rotation is", not "Nvidia is up 6% today".
3. **Seed ideas** in `config/channel.yaml` (under `playlists`), only if trend discovery is turned
   off or every source fails that day.

A topic that has been made into a video is never picked again (see "No repeats" below).

## Adding your own topics (on GitHub, no computer needed)

1. Open the repo on GitHub, then `topics` > `my-topics.txt`.
2. Click the **pencil icon** (Edit this file).
3. Type one idea per line under the notes, for example:

   ```
   finance: Why the 10-year Treasury yield affects mortgage rates
   health: Creatine after 40, what the research actually says
   How to stay calm when you make a big mistake at work
   ```

4. Click **Commit changes** (twice).

`finance:`, `health:` or `personality:` at the start of a line is optional. Without it, Claude
puts the idea in the best category and playlist. You can write a full title or just a rough
idea; the script writer turns it into a finished video.

Once a topic is made, the run moves its line to the **Already made** section at the bottom of the
file, with the date. You can delete those lines whenever you like.

## Trend discovery

Each run looks at these free sources (no keys or sign-ups):

| Source | What it shows |
|---|---|
| Google Trends, daily trending searches (US) | what the country is searching for today |
| Google News, last 7 days, per pillar | what's in the headlines for terms like "stock market", "sleep research", "self discipline" |
| Reddit, top posts of the week | what people ask about in r/stocks, r/investing, r/options, r/fitness30plus, r/nutrition, r/longevity, r/getdisciplined, r/productivity, r/selfimprovement |
| Sector ETF moves, last 5 trading days | market themes: which sectors are rising or falling (finance runs only) |

Claude reads those signals and proposes a few ideas per pillar, each scored for rising interest,
lasting value and brand fit, and each placed in one of the channel's playlists. It skips
celebrity, sports, politics, crime and tragedies, and never proposes buy/sell calls, predictions
or miracle cures. The run makes the best-scoring ideas for the chosen category. The video's
**Why now** note (in the run log and in `metadata.json` as `trend`) says which signal it came from.

If a source doesn't answer (Reddit sometimes blocks GitHub's servers), it is skipped. Cost: one
short extra Claude request per run, about a cent.

Change the search terms or communities in `config/channel.yaml` under `topic_sources.trend_sources`.
Turn trend discovery off with `trends: false` there.

## No repeats

Every topic that becomes a video is saved in `topics/used.json` (date, category, playlist, idea,
title and where it came from). The daily run commits that file back to the repo after each run,
so the next day's run knows what's been made. Trend discovery is told about those topics and
asked not to repeat them or close variants, and exact repeats are filtered out as well.

## See the next topics without making videos

GitHub > **Actions** > **Daily videos** > **Run workflow**, tick **Only show which topics would be
picked**, then **Run workflow**. The run page's summary lists the next topics and where each came
from. Nothing is made, uploaded or recorded.

On a computer: `python -m aisocial topics -n 3 --topic trading` (or `health`, `personality`, `mix`).
