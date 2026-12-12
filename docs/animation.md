# 2D animated style (free)

Andy picked "2D and free" on 2026-12-12. Shorts on both channels get a cartoon layer drawn in code
with Pillow: no paid AI video tools, no downloads, no stock art.

What it adds (aisocial/cartoon.py):

- **Guide character**: a round, flat character in the channel's accent colour (gold on navy for
  Mindset Compounded, emerald on mint for Health Compounded). It hops in on the hook, bounces,
  blinks, and changes pose with the scene: waves on the hook, points at numbers and charts,
  presents lists and tables, shrugs at comparisons, looks worried at warnings, thinks at payoff
  charts. It doesn't talk (no lip-sync to get wrong); it reacts when something new appears.
- **Props** that pop in and keep moving, picked from the scene's words: coins, chart, calendar,
  shield, target (options); heart, apple, dumbbell, moon, water, shoe, clock (health).
- **Shapes**: a ring burst on each new element (the same moments as the click sounds), confetti on
  the hook, soft shapes drifting in the background.
- **Text** pops in with a small overshoot instead of sliding.
- **End card**: the guide waves goodbye under the "Follow for more" text.

Layout (Shorts): the visual keeps the top of the frame down to 47% of the height; the guide and the
prop stand on a strip at about 48-63%, just above the caption band. Busy visuals (decision trees,
tables, payoff charts, myth vs fact) keep the space down to 54.5%, and the guide shrinks and moves
to the right edge, without a prop.

Settings (config/channel.yaml, inherited by config/channels/health.yaml):

```yaml
animation:
  enabled: true        # false = the plain motion-graphics look
  formats: [short]     # add long to use it in 16:9 videos too
```

## Story scenes (2026-12-12, after Andy's reference screenshots)

The writer can now pick visual kind `story` for a scene: a full-screen cartoon scene that acts the
line out (aisocial/story.py, schema in aisocial/storyspec.py):

- **People:** stick figures with round black heads, white dot eyes and mouths, thin limbs with a warm
  rim light, and an optional coloured shirt, suit and tie, or doctor's coat. Actions: walk_in, talk,
  point, wave, shrug, cheer, think, sad, worried, surprised, typing, count_money, lift, eat, run,
  sleepy. The same look in the same slot is the same person in every scene, so a Short can follow one
  character. Speech bubbles are optional (`say`, up to 6 words).
- **Places:** dusk street (houses with lit windows, fence, street lamps), city, park, office, home,
  kitchen, gym, bedroom, clinic, bank, trading desk, stage. Navy sky with a gold sunset glow on
  Mindset Compounded, and a soft mint sky on Health Compounded. Lamp and window glow, a vignette and
  floating dust.
- **Props:** money, coins, gold bars, charts, calendar, house, heart, apple, salad, dumbbell, water,
  BP monitor, clock and more. They pop or drop in one after another, and money props bring falling bills.

The number scenes take their look from the second reference: soft bokeh lights, a glowing outlined
card behind the big number, and a "2 / 6" progress pill under the brand tag.

Settings: `animation.people` (stick | flat), `animation.guide` (the round mascot, off by default now),
`animation.story_banner` (a headline banner on story scenes; off, like the reference).
Sample package: samples/options-story-demo.json.
