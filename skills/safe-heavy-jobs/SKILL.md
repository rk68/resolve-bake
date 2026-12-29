---
name: safe-heavy-jobs
description: Run video, image or numpy jobs without freezing the computer - one at a time, with a memory limit, resumable and with nothing overwritten. Use before starting ffmpeg, OpenCV, Vision or rendering work on large clips, before giving such work to subagents, or after a crash, freeze or "out of memory".
---

# Heavy jobs without a crash

Decoded video is huge: one 6K frame at 16 bits is about 150 MB. A dozen harmless-looking jobs together can freeze a 16 GB computer in under a minute, and a freeze also loses the temporary files.

## Rules

1. **One heavy job at a time, for the whole computer.** That includes subagents and open editing software. More helpers don't make video work faster, because they share the same memory.
2. **Run every heavy command through the guard** (macOS):
   ```
   resolve-bake guard --log heavy.log -- python bake.py shot3
   ```
   It waits for its turn and for a calm computer, then stops the job over 3 GB, over 3 GB of swap or under 20 % free memory. Exit code 75 means it was stopped: make the job smaller, don't start it again as it is. Don't put a guarded command inside another one.
   Add `--first` when a person is waiting for this job: it goes ahead of everything that only waits. Measure before you speed anything up. In one long session, most of the time between a note and the new video was the job standing in line behind other videos, not rendering.
3. **One shot per process.** Memory is given back between shots, and after a crash you lose one shot.
4. **Tell subagents the same rules** in their instructions. They don't know what else is running.
5. **Stop at the first warning.** Rising swap comes minutes before a freeze.

## Keep a job small

- Read frame by frame and crop or shrink in ffmpeg, before the data reaches Python.
- ffmpeg reads ahead. Piped into a slow script, it can queue several GB of decoded 6K frames. Read 3 or 4 frames per ffmpeg call, with `-threads 1 -filter_threads 1`. In one case this took a job from 4.1 to 1.7 GB.
- Encoders with `-threads 1` when something else is open.
- A helper that builds a missing file must not need that same file, or it calls itself and starts ffmpeg again and again. Add a check that stops it when it is already running.
- Give picture tools (outlines, detection) a few images per run.

## Survive a crash

- Work in a normal folder, not in the temporary one, which can be wiped on restart.
- Write to a temporary name and rename when finished, so a half-written file never looks done.
- New file name for every version. Never replace a file that an editing program has open: that can hang its next render.
- Keep a list on disk of what is done, running and next, with the user's feedback in their own words. Update it after every video.
- After a crash, look at the log and the list first. Then restart one job.
