# Lights that come on in time

Three forms of the same thing: parts of a scene go from dark to lit one after another, buildings flash on a synth line, or people in a crowd light up one by one.

## Steps

1. Steady the shot, or track the parts, so the masks stay in place.
2. Cut the scene into real shapes: one roof, one lantern, one floor of a tower, one person. Follow the outline, with a soft edge of a few pixels.
3. Give each part one hit. Go in an order the eye can follow (near to far, bottom to top) or at random for a crowd.
4. **Coming on and staying on:** start clearly darker than the normal picture (try 2 to 3 stops), bring one part up to normal per hit within 2 or 3 frames, and end with everything lit.
5. **Flash:** about 2 stops up on the hit, then 72, 45, 24 and 10 % of that on the next four frames. On a long note, hold the light until the note ends instead.
6. Brighten in linear light, and only what is already brighter than the shadows. Black stays black.

## Mistakes to avoid

- Lighting a flat wall: it reads as a grey panel. Light roofs, beams, windows and lamps.
- A wide glow around the lit part. The change of light is the effect.
- Raising a dark sky with the building. Keep the sky the same on every frame.
- A layer that is a frame late. Check it with `resolve-bake timing`.
- Fast full-screen flashes. More than three a second can trigger seizures. Keep them small, soft and few.
- Using this to save a shot where nothing moves. Find real movement first, then add the lights.
