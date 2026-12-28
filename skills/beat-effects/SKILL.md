---
name: beat-effects
description: How to build effects that land on the music with baked layers - rewind stutter, lights or people lighting up one after another, copies of a subject that double, fan or spiral (with and without rotation), slow-shutter traffic, and melts between shots. Use when the user asks for a rewind, stutter, doubling, echo, kaleidoscope, flash, light-up, light trails or slow-shutter effect, or says an effect feels off the beat.
---

# Effects on the beat

Read the page for the effect you need:

- [rewind.md](rewind.md): a shot that goes back and forth
- [lights.md](lights.md): lamps, buildings or people light up in time
- [doubling.md](doubling.md): copies of a subject, with and without rotation
- [traffic-and-melts.md](traffic-and-melts.md): slow-shutter cars and soft blends between shots

## Timing, for all of them

1. Ask which sound it should follow. "The beat" may be the kick, a clap, a high hit or a synth line. If the user hums it ("the du-du-du part"), look in that pitch range and not at the loudest hits.
2. Measure the hits in the exact piece of music in the edit. `resolve-bake check` gives them to about 0.02 s. For a hit that matters, look at the waveform and take the start of the rise, not the peak.
3. The first frame that shows the change is the frame that is on screen when the hit starts: round down, never to the nearest. Late looks wrong much sooner than early.
4. Real songs are not an even grid. Use the measured hits, not a tempo.
5. Read the turn or flash frames back from the finished file and compare them with the hits. The plan being right proves nothing.

## How much

- An effect that isn't the idea of the whole video: use it in one or two shots.
- An effect with nothing to hear at that moment looks like a mistake. Leave it out.
- Blur or whip transitions only where the camera already moves that way, one to three in a video.
- Skip moments where the effect meets a big head turn or a stumble; small, even movement works best.
