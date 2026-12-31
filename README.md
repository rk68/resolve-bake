# resolve-bake

Command line tools that make effect layers for the **free** edition of DaVinci Resolve. Each one reads your clip or a render, does the work outside Resolve, and writes a ProRes file that you put on a track above the shot. There are also tools to check that a layer really sits on the right frame, and to make upload copies.

## Why

Noise reduction and several effects are only in the paid Studio edition. Others, like a tracked window on a face, work in the free one but only by hand, so a script can't build them. A finished layer works everywhere: it plays back without rendering, and you can still change its strength in Resolve with the opacity slider or a colour node.

The catch is that a baked layer belongs to one cut and one zoom. Move either and it no longer lines up. That is why half of these tools measure things.

## The tools

| | |
|---|---|
| `person` | outlines a person and follows their head (macOS) |
| `facelight` | a soft layer on someone's face that follows them |
| `glow` | halos around lights, blacks stay black, kept off the person |
| `denoise` | averages lined-up neighbour frames |
| `melt` | blurs one clip into another, or into black |
| `streaks` | slow-shutter look for moving traffic, the rest stays sharp |
| `rewind` | a shot that stutters forward and backward, on the beat if you like |
| `fit` | measures the zoom and position a clip has in your timeline |
| `timing` | tells you if a clip or layer is a frame or more out |
| `focus` | finds when a clip comes into focus |
| `compare` | what changed between two renders, and what got worse |
| `check` | cuts, beat, black and repeated frames, and sound of a finished video |
| `still` | which shots look like a photo because nothing moves |
| `plan` | one picture of the clips you plan to use, before anything is built |
| `guard` | runs a heavy command alone and stops it before the memory runs out (macOS) |
| `stale` | which layers must be rebuilt after you changed the edit |
| `export` | upload copies from a master, checked against it |

## Install

You need Python 3.11 or newer and [ffmpeg](https://ffmpeg.org) with x264. `person` also needs macOS with Apple's command line tools (`xcode-select --install`).

```
git clone https://github.com/rk68/resolve-bake
cd resolve-bake
pip install .
```

## How frames are counted

From 0, everywhere. `--start` is a frame of the clip. `--timeline-start` is a frame of the timeline, counted from its beginning, not its timecode. The clip and the timeline must have the same frame rate, and the clip must play at normal speed.

"Render" below means an export of your timeline. A small one is fine for measuring; use a full-size, high-quality one for `glow`, which is built from its picture.

## Examples

**Find out where a clip sits.** If you zoomed or moved a clip, measure it first. Give the result to the other tools with `--placement`.

```
resolve-bake fit shot.mov render.mp4 shot.place.json --start 120 --frames 80 --timeline-start 400
```

Moves with easing may need `--degree 3` or `4`; use `--degree free` for a stabilised clip.

**Check the frame.** A layer that is one frame out looks fine on a still shot and wobbles on a moving one.

```
resolve-bake timing shot.mov render.mp4 --start 120 --frames 80 --timeline-start 400
```

**Light a face.** Put the layer above the shot and copy the shot's grade onto it, but not its zoom, which is already in the layer. Then raise the offset or gain on the layer. Keep it under about half a stop, or it starts to look like a halo.

```
resolve-bake person shot.mov who --start 120 --frames 80 --timeline-start 400 --placement shot.place.json --size 3840x2160
resolve-bake facelight shot.mov who face.mov --start 120 --frames 80 --timeline-start 400 --placement shot.place.json --size 3840x2160
```

If no face is found (turned away, very dark), say where the head is in the first frame: `--head 0.4,0.3,0.1,0.15` (x, y, width, height as fractions).

**Glow.** Make it from a render without the glow track, put it on top, set its composite mode to Add, and use the opacity as the strength. `--person` keeps it off someone standing in front of the lights; that folder has to come from the same render.

```
resolve-bake person render.mov who-render --start 400 --frames 80
resolve-bake glow render.mov glow.mov --start 400 --frames 80 --person who-render
```

**Remove noise.** Replaces the shot; copy the grade and the zoom onto it.

```
resolve-bake denoise shot.mov clean.mov --start 120 --frames 80
```

**Melt two shots together,** or leave out `--into` to end on black. Use `--curve flog2` for ungraded Fujifilm F-Log2 footage. With `--split` the second shot's half is also written as its own layer, so that each half can have its own grade.

```
resolve-bake melt first.mov melt.mov --start 200 --frames 16 --into second.mov --into-start 30
```

**Light streaks.** `--region` limits it to part of the picture, here the lower half.

```
resolve-bake streaks road.mov streaks.mov --start 50 --frames 60 --region 0,0.5,1,1
```

**Rewind stutter.** Six frames forward, six back, over a slow zoom-out. With `--turns` it flips on the frames you give, counted from the start of the layer, so you can put it on the beat. It replaces the shot.

```
resolve-bake rewind shot.mov stutter.mov --start 100 --frames 50 --every 6 --zoom-out 0.0024
resolve-bake rewind shot.mov stutter.mov --start 100 --frames 72 --turns 20,26,31,37
```

**Find the focus.** Handy before a melt, because a clip may start blurred by itself.

```
resolve-bake focus shot.mov --region 0.3,0.2,0.7,0.8
```

**Compare two renders.** Lists the frames that changed, got softer, noisier or shakier, or that suddenly jump in brightness.

```
resolve-bake compare before.mp4 after.mp4 --sheet compare.jpg
```

**Check a finished video.** Without `--cuts` it lists the cuts it finds and the moments the music hits, which is also a quick way to measure a video you like.

```
resolve-bake check video.mp4 --cuts 0,48,96,144 --song song.wav --song-start 30
```

**Find shots that look like a photo.** It says how much of the lit picture changes inside each shot. Under about 12 %, a real clip starts to look like a still.

```
resolve-bake still video.mp4 --cuts 0,48,96,144
```

**Keep the computer alive.** Several video jobs at once can fill the memory and freeze a Mac. This runs one at a time, waits until the computer is calm, and stops the job (exit code 75) if memory gets tight.

```
resolve-bake guard --log heavy.log -- resolve-bake denoise shot.mov clean.mov --start 120 --frames 80
```

Jobs that wait run in the order you started them. With `--first` a job goes ahead of them, for the change someone is waiting for while a long series runs. The running job is always finished first.

**See the plan before you build it.** Write the shots into a small CSV file and get one picture with the first, middle and last frame of each. It also names shots that are too long for their clip, leave a gap, repeat the same frames or end nearly black.

```
start,frames,clip,from,effect
0,48,clips/harbour.mov,120,
48,24,clips/lanterns.mov,30,doubling on the beat
```

```
resolve-bake plan plan.csv plan.jpg --title "Harbour, version B" --lut my-log-to-rec709.cube
```

**Find layers that no longer fit.** Every layer (except `rewind`) gets a small `.bake.json` file next to it that says what it was matched to. After changing the edit, export it with the baked tracks switched off and run:

```
resolve-bake stale render.mp4 layers/
```

It only knows about layers made with `--timeline-start`. Glow layers always need a rebuild when something under them changes.

**Make the upload copies.** One at full size and one under a size limit, both straight from the master, with SSIM (1 = identical) for the whole video and for the worst frame.

```
resolve-bake export master.mov out --limit-mb 30
```

Each tool has `--help`. Nothing ever replaces an existing file.

## Rushes, the review board

A black and white dashboard, light or dark, for looking through many versions of many videos, for when a folder full of "final 3b" gets out of hand. It runs in your browser and only on your own computer. Python's standard library is enough; with ffmpeg it also makes preview pictures.

```
cp -r tools/review-board/example my-board     # then edit the files in it
python tools/review-board/board.py my-board/config.json
```

- **Overview:** what is being worked on, ready for review, reviewed. A click on a card plays the video, next to a star and a box for your notes. Arrow keys go to the next one waiting, space plays and stops.
- **Ready for review** means: finished, the newest of its line (`A3` replaces `A` and `A2`), and no star, no note and not marked as seen.
- **Notes on a frame:** pause the video and the note you write belongs to that frame. It shows up as a dot under the video, and a click brings you back to it. `,` and `.` go one frame back and forward, `C` starts a note, `F` makes it a favourite.
- **Every version stays visible** on the page of its reel. You decide what to hide, one version at a time or all older ones at once, and you can bring them back.
- **To delete** is a list for clearing out: mark single versions (`D`), all older ones of a reel, or planned ones that don't need making. Favourites can't be marked. The board itself never moves or deletes a file.
- **Previews** are files called `r1 A2 - Some name.mp4` (reel, version, name) in the folder set in `config.json`. `pattern` changes that.
- **`checklist.md`** has a `## Reel 1: ...` heading per video and lines that start with `DONE`, `NOW`, `NEXT` or `TO DO`. The board only reads it, so you or a script can edit it at any time.
- **`progress.json`** holds an estimate in minutes per job, and its real start and end. The time it shows is corrected by how long the last five jobs really took. If a job runs far over, or nothing has moved for 90 minutes, it shows no time instead of a wrong one.
- **Notes** wait until you press "Send all notes", so you can look at everything first and change your mind. `python tools/review-board/board.py my-board/config.json --wait` stops at that moment and prints what is new, or a minute after your last mark for deletion. Run it in the background and a script or an assistant can start on your notes without you having to say so.
- Your stars, notes and marks are in `board-data/picks.json`, what shall not be made in `board-data/drops.json`. Back them up, nothing else holds them.
- Optional settings: `songs` (a file like `{"1": {"A": "Song one", "*": "Song two"}}`, to group the versions of a reel by song), `older` (a second folder with previews), `full_quality` (a folder with final exports, called like the preview plus ` - full quality`; a bar shows how many of your favourites are done), `drive_db` (Google Drive's local database, only read, to show which files are really uploaded) and `poster_command` (put `["resolve-bake", "guard", "--"]` in front of ffmpeg).

## Claude skills

`skills/` has instructions for [Claude Code](https://code.claude.com/docs/en/skills), written from real edits: the steps, the numbers that worked and the mistakes to avoid. They are plain text, so they are also readable without Claude.

| | |
|---|---|
| `remake-reel` | measure a reference video and rebuild its rhythm with your own clips |
| `beat-effects` | rewind stutter, lights coming on, doubling, slow-shutter traffic, melts |
| `one-colour-night` | night footage in a single hue |
| `check-video` | what to check before you show a video |
| `safe-heavy-jobs` | video work without freezing the computer |

They use the tools above, so install those first. Then copy or link a skill's folder into `~/.claude/skills/`:

```
ln -s "$PWD/skills/check-video" ~/.claude/skills/check-video
```

## Things we learned the hard way

- `ffmpeg -ss` to just before a frame, piped as raw video, repeats the first frame unless you add `-fps_mode passthrough`. Everything after it is one frame late.
- With raw input, ffmpeg 8 ignores `-color_primaries` and friends and writes an untagged file. Set the tags in the filter chain with `setparams`.
- Test timing on something that moves. A still background hides mistakes.
- Blur and average in linear light. Done on log or display values, lights turn grey and don't open up.
- A light on a face must stop just inside the outline. A few pixels of spill read as a halo.
- A clip where nothing moves looks like a photo, and a perfect camera lock makes it worse. Leave some of the camera's own movement in.
- An effect on the beat has to start on the frame that is on screen when the sound starts. Rounding to the nearest frame makes it late half the time.
- ffmpeg reads ahead: a 6K clip piped into a slow script can queue several GB of frames. Read it a few frames at a time.
- Leave a bit of grain in after noise reduction, or skies show bands once they are compressed.

## Limits

- The Resolve side is manual: these tools read and write files and never connect to Resolve.
- Layers are tagged Rec.709 and keep the clip's own values, log included. HDR and wide-gamut timelines are untested.
- `glow` and the default melt curve expect normal graded (gamma 2.4) pictures. Other log formats need a new entry in `curves.py`.
- `fit` and `timing` need detail to hold on to, and a shot that is mostly visible in the render. `timing` says so when there is too little movement to be sure.
- `person` struggles with dark clothes against a dark background. Look at the outlines before you use them. It follows one person.
- `denoise` leaves moving people mostly alone. It also can't line up neighbours if a big foreground object fills the frame.
- `check` and `still` find cuts by themselves, in dark footage too, but can miss a cut between two very similar shots, inside a blur transition, or to a picture shown for less than six frames. Give them your own list with `--cuts` if you have one. Small, strongly compressed videos of a still scene can show up as repeated frames.
- `still` counts fades and flashes as movement, and its 12 % comes from one set of night videos. Treat it as a hint.
- `guard` only knows about jobs that were started with it.
- It isn't fast: some tools take a few seconds per 4K frame.

## Tests

```
pip install pytest
pytest
```

The tests draw their own footage, so there is nothing to download. The review board and guard tests, and part of the check tests, need no video at all:

```
pytest --noconftest tests/test_review_board.py
pytest --noconftest tests/test_guard.py tests/test_check.py -k "not video"
```

## Licence

MIT
