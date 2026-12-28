---
name: one-colour-night
description: Grade night city footage into a single hue (blue, pink, amber or another) with deep blacks, one or two lamps that keep their colour, believable skin and thin sideways light streaks. Use when the user wants a one-colour, monochrome-hue, neon, cyber or "all blue / all pink / all orange" night look, or variants of one edit in different hues.
---

# One-colour night look

The picture is mapped from brightness to a colour ramp, so everything shares one hue, and a little of the original colour is let back in where it helps.

## Steps

1. Normal grade first: right exposure, a gentle S-curve, dark sky. Match the brightness of the shots before adding the hue.
2. Turn each pixel into a brightness: about 45 % of its strongest channel and 55 % of its luminance. Luminance alone makes red and blue signs go black.
3. Look that up in a ramp (below), with straight lines between the points.
4. Bring back about 35 to 40 % of the differences between lamps, as a small shift within the hue: in a blue look, blue lamps deeper and warm lamps greener.
5. Let one thing keep its own colour: red lamps in blue, lanterns in pink, a dusk sky in amber. One, not three.
6. Skin gets its own softer version: mostly the natural colour, slightly lifted, nudged towards the hue.
7. Put it in a 3D LUT if every rule depends on colour alone. Bake it if you used masks.

## Ramps

Red, green and blue from 0 to 1 on a normal video display, at these brightness points:

| At | Blue | Pink | Amber |
|---|---|---|---|
| 0 | 0, 0, .004 | 0, 0, .003 | .003, .001, 0 |
| .06 | 0, .013, .040 | .016, .003, .021 | .022, .009, .004 |
| .14 | .002, .050, .105 | .065, .010, .072 | .085, .030, .009 |
| .28 | .008, .155, .235 | .235, .026, .185 | .29, .092, .014 |
| .45 | .03, .36, .45 | .55, .085, .37 | .62, .225, .030 |
| .65 | .12, .68, .74 | .87, .30, .60 | .91, .43, .095 |
| .85 | .42, .94, .94 | 1, .66, .84 | 1, .71, .34 |
| 1 | .80, 1, .99 | 1, .93, .975 | 1, .91, .72 |

The first three points keep the night dark. Don't raise them to show more detail: that is what makes these looks milky and noisy.

## Light streaks

- Take only the brightest lights, and leave big bright signs out.
- Smear them sideways, fading to a third after about 5 % of the picture width.
- Subtract a vertically blurred copy, so that a thin line is left and no haze.
- Lay it over the picture in Add mode, weaker on shots with a face.

## Choosing shots

Night only, with lights at different distances. Mix wide, street and detail. Slow drift or a slide past something dark works well as an opening, and one or two fast whips break up the still shots. If two shots show the same skyline, drop one.

## Mistakes to avoid

- The same edit in three colours. For real variants, change the clips and the order too.
- A wide glow. The hue already spreads the light.
- Neon-coloured skin.
- One shot in a different mood because it was pretty by itself. It feels random next to the others.
- Judging the look on one still. Put a frame of every shot side by side.
