---
name: check-video
description: Check a finished edit before showing or exporting it - cuts on the beat, sound in sync, shots that look like a still photo, repeated or black frames, camera jumps, strangers' faces, number plates, rough effect edges. Use after rendering any video, before sending a preview or calling something final, or when the user says something looks frozen, jumpy or out of sync.
---

# Check a finished video

Always check the exported file, not the timeline or the plan. If you change anything, export and check again.

## 1. Measure

```
resolve-bake check video.mp4 --cuts 0,48,96,144 --song song.wav --song-start 30
resolve-bake still video.mp4 --cuts 0,48,96,144
resolve-bake compare before.mp4 video.mp4 --sheet compare.jpg
```

- **`check`**: cuts on the planned frames, black and repeated frames, distance from each cut to the nearest hit, and how late the sound is. Over half a frame is worth fixing. Black at the end or in a planned gap is fine.
- **`still`**: how much of the lit picture changes inside each shot. In our tests shots people took for photos scored 1 to 9 %, normal ones 17 % and up. Under 12 %, change the shot: other part of the clip, a natural or slow camera move, or another clip. A light effect alone raises the number without curing it.
- **`compare`**: for a new version of an old edit. It shows whether anything changed that shouldn't have, and lists shots that got shakier.

A locked-off camera on a scene where nothing moves is the usual cause of a "photo". There, take out the bumps and keep the drift.

## 2. Look

Make a contact sheet with several frames per shot and go through it at a readable size:

- Faces of strangers, or anyone who asked to be left out. Look at every frame range where someone walks close to the camera.
- Number plates, screens, and names or watermarks.
- Someone stumbling, blinking or mid-word.
- Neighbouring shots that look alike.
- Exposure and colour that jump from shot to shot, washed-out skies, grey blacks.

Then look at 100 % size at every effect: outlines, halos, the picture's border. And at a strip of all frames across every transition: no doubled, black or jumping frame.

## 3. Report

Give the numbers, name the weak spots yourself, and say if you haven't watched it play. "Final" means the file itself was checked, including where the effects land on the music.

## Known traps

- Stills don't show shake. A shot can look perfect on a sheet and jump 15 pixels between frames.
- A re-render with the same file name may play from a cache. Use a new name per version.
- Track on or off settings don't always survive a render from another page. Check that every effect is really in the export.
- On a tripod shot in a small, strongly compressed preview, `check` can call real frames repeated. Look before you rebuild.
- `still` counts a fade or flash as movement.
