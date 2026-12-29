import argparse
import json
import sys
from pathlib import Path

from .curves import CURVES
from .video import BakeError


def floats(n):
    def parse(s):
        v = [float(x) for x in s.split(",")]
        if len(v) != n:
            raise argparse.ArgumentTypeError(f"needs {n} numbers separated by commas")
        return v
    return parse


def whole(s):
    try:
        return [int(x) for x in s.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("needs whole numbers separated by commas") from None


def pixels(s):
    w, h = s.lower().split("x")
    return int(w), int(h)


def parser():
    p = argparse.ArgumentParser(prog="resolve-bake", description=__doc__ or "Effect layers for the free edition of DaVinci Resolve")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="tool")

    def add(name, help, *files, span=True, layer=False):
        s = sub.add_parser(name, help=help, description=help)
        for f in files:
            s.add_argument(f)
        if span:
            s.add_argument("--start", type=int, default=0, help="first frame of the clip (from 0)")
            s.add_argument("--frames", type=int, required=span == "need", help="how many frames")
        if layer:
            s.add_argument("--timeline-start", type=int, help="timeline frame the layer will sit at (from 0)")
            s.add_argument("--placement", help="file made by `fit`, for a clip that is zoomed or moved in the timeline")
            s.add_argument("--size", type=pixels, help="layer size, e.g. 3840x2160 (default: the clip's own)")
        return s

    s = add("fit", "measure the zoom and position a clip has in the timeline", "clip", "render", "out", span="need")
    s.add_argument("--timeline-start", type=int, required=True)
    s.add_argument("--degree", default="2", help="0 still, 1 even zoom, 2-4 eased, 'free' for a stabilised clip")
    s = add("timing", "check that a clip or layer runs on the same frame as the render", "clip", "render", span="need")
    s.add_argument("--timeline-start", type=int, required=True)
    s.add_argument("--search", type=int, default=3, help="how many frames either way to try")
    s = add("focus", "find when a clip is in focus", "clip")
    s.add_argument("--region", type=floats(4), help="x0,y0,x1,y1 as fractions")
    s.add_argument("--level", type=float, default=.75)
    s = add("person", "outline a person and follow their head (macOS)", "clip", "folder", span="need", layer=True)
    s.add_argument("--head", type=floats(4), help="x,y,w,h of the head in the first frame, as fractions")
    s = add("facelight", "a soft layer on someone's face that follows them", "clip", "folder", "out", span="need", layer=True)
    s.add_argument("--body", type=float, default=.5, help="0 lights only the face, 1 the whole upper body")
    s.add_argument("--fade-out", type=int, default=0)
    s = add("glow", "halos around lights, for a track in Add mode", "render", "out", span="need")
    s.add_argument("--strength", type=float, default=.13)
    s.add_argument("--threshold", type=float, default=.6)
    s.add_argument("--person", help="folder made by `person` from the same render, to keep the glow off someone")
    s.add_argument("--size", type=pixels)
    s.add_argument("--fade-in", type=int, default=0)
    s.add_argument("--fade-out", type=int, default=0)
    s = add("denoise", "average lined-up neighbour frames", "clip", "out", layer=True)
    s.add_argument("--strength", type=float, default=1.)
    s.add_argument("--reach", type=int, default=3)
    s = add("melt", "blur one clip into another, or into black", "clip", "out", span="need")
    s.add_argument("--into", help="second clip (leave out to end on black)")
    s.add_argument("--into-start", type=int, default=0)
    s.add_argument("--split", help="also write the second clip's half as its own layer with alpha")
    s.add_argument("--placement")
    s.add_argument("--into-placement")
    s.add_argument("--timeline-start", type=int)
    s.add_argument("--size", type=pixels)
    s.add_argument("--radius", type=float, default=.023, help="biggest blur, as a fraction of the width")
    s.add_argument("--curve", choices=CURVES, default="rec709", help="how the footage is encoded")
    s = add("streaks", "slow-shutter look for moving traffic", "clip", "out", span="need", layer=True)
    s.add_argument("--reach", type=int, default=4)
    s.add_argument("--person", help="folder made by `person` from the same clip without a placement")
    s.add_argument("--region", type=floats(4), help="only here: x0,y0,x1,y1 as fractions of the clip")
    s.add_argument("--curve", choices=CURVES, default="rec709")
    s = add("rewind", "a shot that stutters forward and backward", "clip", "out", span="need")
    s.add_argument("--every", type=int, default=6, help="flip the direction every so many frames")
    s.add_argument("--turns", type=whole, help="flip on these frames of the layer instead, e.g. 41,47,53,59")
    s.add_argument("--zoom-out", type=float, default=0., help="how much the picture shrinks per frame, e.g. 0.0024")
    s.add_argument("--size", type=pixels, help="layer size, e.g. 3840x2160 (default: the clip's own)")
    s = add("compare", "what changed between two renders, and what got worse", "before", "after", span=False)
    s.add_argument("--sheet", help="also save a side by side picture here (.jpg or .png)")
    s.add_argument("--at", help="frames for the picture, e.g. 12,80,200")
    s.add_argument("--no-motion", action="store_true", help="skip the slower camera shake check")
    s = add("stale", "which baked layers no longer fit the edit", "render", span=False)
    s.add_argument("notes", nargs="+", help=".bake.json files, or folders with them")
    s = add("check", "cuts, beat, black and repeated frames, and sound of a finished video", "video", span=False)
    s.add_argument("--cuts", type=whole, help="frames where new shots should start, to check them against the plan")
    s.add_argument("--song", help="the music file, to check that the sound lines up with it")
    s.add_argument("--song-start", type=float, default=0., help="second of the song that the video begins with")
    s = add("still", "which shots look like a photo", "video", span=False)
    s.add_argument("--cuts", type=whole, help="frames where new shots start (default: finds them)")
    s.add_argument("--least", type=float, default=12., help="percent of the lit picture that must change")
    s = add("plan", "one picture of the clips you plan to use, before anything is built", "plan", "out", span=False)
    s.add_argument("--title", default="", help="line at the top of the picture")
    s.add_argument("--lut", help=".cube file, to see log footage in normal colours")
    s.add_argument("--columns", type=int, default=4)
    s = add("guard", "run a heavy command alone, and stop it before the memory runs out (macOS)", span=False)
    s.add_argument("--job-mb", type=float, default=3000, help="most memory the command may use")
    s.add_argument("--swap-mb", type=float, default=3000, help="stop when the computer swaps more than this")
    s.add_argument("--free", type=float, default=20, help="stop when less than this percent of the memory is free")
    s.add_argument("--patience", type=float, default=900, help="seconds to wait for its turn, and again for a calm computer")
    s.add_argument("--first", action="store_true", help="go ahead of the jobs that are waiting, for work someone is waiting for")
    s.add_argument("--log", help="add a line about the job to this file")
    s.add_argument("command", nargs=argparse.REMAINDER, help="after --, the command to run")
    s = add("export", "upload copies from a master, checked against it", "master", "folder", span=False)
    s.add_argument("--limit-mb", type=float, default=30)
    s.add_argument("--limit-height", type=int, default=1620)
    s.add_argument("--only", choices=["full", "limited"])
    return p


def work(a):
    from . import align, check, compare, denoise, export, facelight, focus, glow, guard, melt, person, plan, rewind, stale, still, streaks, video
    placement = lambda f: align.Placement.load(f) if f else None
    if getattr(a, "placement", None) and a.timeline_start is None:
        raise BakeError("--placement also needs --timeline-start")
    match a.cmd:
        case "fit":
            p, miss = align.fit(a.clip, a.render, a.start, a.timeline_start, a.frames, None if a.degree == "free" else int(a.degree))
            p.save(a.out)
            first, last = p.rows[0], p.rows[-1]
            print(f"zoom {first[0]:.4f} to {last[0]:.4f}, centre {first[2]:.4f},{first[3]:.4f} to {last[2]:.4f},{last[3]:.4f}, worst misfit {miss:.2f} px")
            if miss > 1.5:
                print("That is a loose fit: try a higher --degree, or 'free' if the clip is stabilised")
        case "timing":
            t = align.timing(a.clip, a.render, a.start, a.timeline_start, a.frames, a.search)
            print(json.dumps(t))
            print("Too little movement to be sure" if not t["sure"] else "On the right frame" if not t["offset"] else f"Off: use --start {a.start + t['offset']}")
            return int(t["sure"] and t["offset"] != 0)
        case "focus":
            v = focus.curve(a.clip, a.start, a.frames, a.region)
            print("sharpness", " ".join(f"{x:.1f}" for x in v))
            print("in focus:", ", ".join(f"{x}-{y}" for x, y in focus.spans(v, a.level, start=a.start)) or "nowhere for long")
        case "person":
            t = person.find(a.clip, a.folder, a.start, a.frames, a.timeline_start, placement(a.placement), a.size, a.head)
            weak = [n for n, b in t.items() if b[4] < .5]
            print(f"{a.frames} outlines; head followed in {len(t)} frames" + (f", unsure in {weak}" if weak else ""))
            if not t:
                print("No face found: run it again with --head if you need `facelight`")
        case "facelight":
            facelight.bake(a.clip, a.out, a.start, a.frames, person.outlines(a.folder), person.heads(a.folder), a.timeline_start, placement(a.placement), a.size, a.body, a.fade_out)
        case "glow":
            glow.bake(a.render, a.out, a.start, a.frames, a.strength, a.threshold, person.outlines(a.person) if a.person else None, a.size, a.fade_in, a.fade_out)
        case "denoise":
            if a.placement:
                raise BakeError("denoise keeps the clip's own framing; copy the zoom onto it in Resolve")
            denoise.bake(a.clip, a.out, a.start, a.frames, a.reach, a.strength, a.size, a.timeline_start)
        case "melt":
            melt.bake(a.clip, a.start, a.out, a.frames, a.into, a.into_start, a.size, a.radius, log=a.curve, place_a=placement(a.placement),
                      place_b=placement(a.into_placement), split=a.split, timeline_start=a.timeline_start or 0)
        case "streaks":
            streaks.bake(a.clip, a.out, a.start, a.frames, a.reach, a.curve, person.outlines(a.person) if a.person else None, a.region, size=a.size,
                         placement=placement(a.placement), timeline_start=a.timeline_start)
        case "compare":
            for k, v in (r := compare.compare(a.before, a.after, not a.no_motion)).items():
                print(f"{k}: {v if v else 'no'}")
            if a.sheet:
                n = min(r["frames"])
                compare.sheet(a.before, a.after, [int(x) for x in a.at.split(",")] if a.at else [n // 6, n // 2, 5 * n // 6], a.sheet)
        case "stale":
            files = [f for x in map(Path, a.notes) for f in (sorted(x.glob("*.bake.json")) if x.is_dir() else [x])]
            bad = 0
            for f in files:
                verdict, why = stale.check(f, a.render)
                bad += verdict == "rebuild"
                print(f"{verdict:8} {f.name.removesuffix('.bake.json')}" + (f": {why}" if why else ""))
            return int(bad > 0)
        case "rewind":
            rewind.bake(a.clip, a.out, a.start, a.frames, a.every, a.turns, a.zoom_out, a.size)
        case "check":
            r = check.check(a.video, a.cuts, a.song, a.song_start)
            for k, v in r.items():
                print(f"{k}: {v if v or v == 0 else 'no'}")
            return int(bool(r["problems"]))
        case "still":
            r = still.shots(a.video, a.cuts, a.least)
            for first, last, share, verdict in r:
                print(f"{first:6}-{last:<6} {'' if share is None else f'{share:.1f} %':>7}  {verdict}")
            return int(any(v == "looks like a photo" for *_, v in r))
        case "plan":
            shots, problems = plan.sheet(a.plan, a.out, a.title, a.lut, a.columns)
            print(f"{a.out}: {len(shots)} shots, {sum(s.frames for s in shots)} frames")
            for p in problems:
                print(p)
            return int(bool(problems))
        case "guard":
            command = a.command[a.command[:1] == ["--"]:]
            if not command:
                raise BakeError("Give the command to run after --")
            return guard.run(command, guard.Limits(job_mb=a.job_mb, swap_mb=a.swap_mb, free=a.free), a.patience, log=a.log, first=a.first)
        case "export":
            out = Path(a.folder)
            out.mkdir(parents=True, exist_ok=True)
            name, made = Path(a.master).stem, []
            if a.only != "limited":
                made.append(export.full(a.master, out / f"{name} - full.mp4"))
            if a.only != "full":
                made.append(export.limited(a.master, out / f"{name} - under {a.limit_mb:g} MB.mp4", a.limit_mb, a.limit_height))
            results = [export.verify(f, a.master) for f in made]
            for r in results:
                print(json.dumps(r))
            return int(any(r["problems"] for r in results))
    if hasattr(a, "out") and a.cmd != "fit":
        i = video.probe(a.out)
        print(f"{a.out}: {i.frames} frames, {i.width}x{i.height}")
    return 0


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        return work(a)
    except BakeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
