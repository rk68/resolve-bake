# Rewind stutter

```
resolve-bake rewind shot.mov stutter.mov --start 100 --frames 50 --every 6 --zoom-out 0.0024
resolve-bake rewind shot.mov stutter.mov --start 100 --frames 72 --turns 20,26,31,37
```

The first form goes back and forth all the time. The second flips only on the frames you give (counted from the start of the layer), which is how you put it on the hits: back on the first, forward on the next. Give an even number of turns so that the shot ends going forward.

## Numbers that worked

- 5 to 6 frames each way, at normal speed. At 30 fps, 6 and 6 is the constant stutter seen in many reels.
- For very quick hits (about 4 frames apart) about 3 frames each way is enough.
- Slow zoom-out over the top: about 0.24 % per frame. It hides that the same frames come round again.

## Mistakes to avoid

- **Too big.** 13 to 28 frames in a few frames looks choppy and four times too fast. More frames per second or motion blur don't cure that; a smaller step does.
- **A pause or speed-up after the last turn.** Keep every step at one frame.
- **Skipping a hit** in a quick run because it falls on a louder one. The gap is what feels off.
- **Nothing moves in the shot,** so no one sees it. Use traffic, trains, water, animals, dancers, a crowd.
- **Camera shake** rewinds too. Steady the shot first, then only the subject goes back and forth.
- If the shot ends on something important (a train going into a tunnel), plan backwards from that frame.
