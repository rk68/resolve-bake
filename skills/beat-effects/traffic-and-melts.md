# Slow-shutter traffic

```
resolve-bake streaks road.mov streaks.mov --start 50 --frames 60 --reach 4 --region 0,0.5,1,1
```

It averages lined-up neighbour frames, so cars and their lamps smear while the scene stays sharp.

- `--reach 4` gives long streaks, `--reach 2` a hint of it. Show both if you're not sure; the long one reads better on a phone.
- Best with a steady camera, dark road and visible lamps. With a person in front, make outlines with `person` and pass them with `--person`.
- Lamps move in jumps between frames, so fast cars can leave dotted lines. Then use a shorter reach or a slower stretch.
- The layer belongs to one cut and one zoom. After changing either, rebuild it.
- Give the layer the same grade as the shot, or the road changes colour where it starts.

# Melts

```
resolve-bake melt first.mov melt.mov --start 200 --frames 16 --into second.mov --into-start 30
```

The lights open into soft discs and the next shot comes into focus out of them. It suits the change into the last shot of a night edit.

- 12 to 16 frames at 24 fps, the middle on the hit.
- Use it once in a video. In a fast song a plain cut is better.
- Check with `resolve-bake focus` that the second clip isn't blurred by itself at that point.
