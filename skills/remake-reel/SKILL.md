---
name: remake-reel
description: Remake a reference video or reel with someone's own footage. Measures its cuts, beat, movement and colour, then plans, builds and checks a version with the same rhythm. Use when the user shares a reel, short or edit and says "make one like this", "same style with our clips", "copy this effect", or wants several variants of a reference.
---

# Remake a reference reel

Rebuild the rhythm and the idea with the user's own clips. Never copy a watermark, a name or a logo from the reference.

## 1. Find the main idea first

Play or step through the reference and write one sentence: "every shot plays six frames forward and six back over a slow zoom-out". Do this before colours. A remake with the right colours and the wrong idea has to be done again. If the user already said what they like about it, that is the main idea.

Look at pairs of neighbouring frames, not only a contact sheet: rewinds, small stutters and slow zooms are invisible on a sheet.

## 2. Measure it

- **Cuts and sound:** `resolve-bake check reference.mp4` lists the frame of every cut, the moments the music hits, and how far each cut is from the nearest hit.
- **Movement per shot:** still, slow zoom, sideways slide or fast whip, and how much per frame.
- **Colour:** the average colour of the darkest tenth, the middle and the brightest tenth of the picture. Note which lamps keep their own colour.
- **Song:** if the user has the full song, find where the reference starts in it. Sped-up and slowed versions are common, so compare at a few speeds.

Keep the reference's cut times. At another frame rate, round each cut from the start of the song, not from the cut before, or the error adds up.

## 3. Plan

Make a table: shot, frames, clip, part of the clip, movement, effect, look. Then check it:

- Every clip has visible movement in the part you use (see the `check-video` skill).
- No place twice in a row, and no clip twice unless it is on purpose.
- Every effect lands on a hit you can hear. A measured hit nobody notices doesn't count.
- The first two seconds show the strongest shot or the effect itself.
- Nobody who asked to be left out, and no stranger's face up close.

Then make one picture of the plan and send it before you build:

```
resolve-bake plan plan.csv plan.jpg --title "Version B"
```

Don't wait for an answer, keep building. A wrong clip is the most common reason for another round, and it takes the user five seconds to spot on this picture. Fix what the command names: gaps, shots longer than their clip, repeated frames, a shot that ends nearly black.

## 4. Build

- New timeline and new file names every time. Earlier versions stay.
- One shot per process, one heavy job at a time (see `safe-heavy-jobs`).
- Steady first, then masks, then effects, then colour.
- For the effects see `beat-effects`, for a single-hue look `one-colour-night`.
- Try each effect as one rough still before baking the whole shot.

## 5. Check and show

Run `check-video` on the finished file, and show nothing before that: the checks are a small part of the waiting time and save whole rounds. Send a small preview before any full-size export. Say what you did not check: a script can read frames and timing, not how it feels to watch.

## Variants

The user's notes go before new variants: start those jobs with `resolve-bake guard --first`.

When asked for several, change one thing per variant (order, clips, look or effect) and say which. When the user likes one and dislikes a single shot, change only that shot and prove the rest is the same with `resolve-bake compare`.
