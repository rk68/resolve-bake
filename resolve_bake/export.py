"""Upload copies from one master, each made straight from it so nothing is compressed twice, and measured against it."""
import os
import re
import tempfile
from pathlib import Path

from .video import TAG, BakeError, probe, run

TAGS = ["-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv", "-movflags", "+faststart"]
SOUND = ["-c:a", "aac", "-b:a", "320k", "-ar", "48000"]


def _scale(h):
    size = f"-2:{h}:flags=lanczos+accurate_rnd:" if h else ""
    return f"scale={size}out_color_matrix=bt709:out_range=tv,format=yuv420p,{TAG}"


def _encode(master, out, passes):
    out = Path(out)
    if out.exists():
        raise BakeError(f"Already there, not replacing: {out}")
    tmp = out.with_name(f".{out.stem}.part.mp4")
    try:
        for p in passes(tmp):
            run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(master), "-map", "0:v:0", *p])
        os.rename(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return out


def full(master, out, crf=13, max_mbps=90):
    """Same size as the master, high quality: for platforms that take big files."""
    audio = ["-map", "0:a:0", *SOUND] if probe(master).has_audio else ["-an"]
    return _encode(master, out, lambda t: [["-vf", _scale(0), "-c:v", "libx264", "-preset", "medium", "-profile:v", "high", "-crf", str(crf),
                                            "-maxrate", f"{max_mbps}M", "-bufsize", f"{max_mbps * 4 // 3}M", *TAGS, *audio, str(t)]])


def limited(master, out, limit_mb=30, height=1620):
    """The best copy that fits a size limit (chat apps, email). limit_mb is in MB of 1,000,000 bytes."""
    i = probe(master)
    seconds, sound = i.frames / i.fps, 320_000 if i.has_audio else 0
    rate = int(float(limit_mb * 8e6 * .955 / seconds) - sound)
    if rate < 400_000:
        raise BakeError(f"{float(seconds):.0f} s won't fit in {limit_mb} MB at a watchable quality")
    h = min(height, i.height) // 2 * 2
    with tempfile.TemporaryDirectory() as d:
        v = ["-vf", _scale(h), "-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-b:v", str(rate), "-passlogfile", f"{d}/x264"]
        audio = ["-map", "0:a:0", *SOUND] if i.has_audio else ["-an"]
        made = _encode(master, out, lambda t: [[*v, "-pass", "1", "-pix_fmt", "yuv420p", "-an", "-f", "null", "-"],
                                               [*v, "-pass", "2", "-maxrate", str(2 * rate), "-bufsize", str(3 * rate), *TAGS, *audio, str(t)]])
    if made.stat().st_size > limit_mb * 1e6:
        made.unlink()
        raise BakeError("The copy came out over the limit; try a smaller height")
    return made


def verify(copy, master, width=1080):
    """Complete, right colours, and how close to the master it looks at the width a phone app shows (SSIM, 1 = identical)."""
    c, m = probe(copy), probe(master)
    w = min(width, c.width, m.width) // 2 * 2
    prep = f"scale={w}:-2:flags=area,format=yuv420p,setpts=N/24/TB"
    with tempfile.TemporaryDirectory() as d:
        e = run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(copy), "-i", str(master), "-lavfi",
                 f"[0:v]{prep}[a];[1:v]{prep}[b];[a][b]ssim=stats_file={d}/s.txt", "-an", "-f", "null", "-"]).stderr.decode()
        frames = [(float(x[1]), int(x[0]) - 1) for x in re.findall(r"n:(\d+).*?All:([\d.]+)", Path(d, "s.txt").read_text())]
    problems = [s for bad, s in ((c.frames != m.frames, f"{c.frames} frames, master has {m.frames}"),
                                 (len(frames) != m.frames, f"only {len(frames)} frames could be decoded"),
                                 (c.color != ("bt709",) * 3, f"colour tags are {c.color}"), (m.has_audio and not c.has_audio, "the sound is missing")) if bad]
    worst = min(frames)
    return dict(file=str(copy), mb=round(Path(copy).stat().st_size / 1e6, 1), size=[c.width, c.height],
                ssim=float(re.search(r"All:([\d.]+)", e)[1]), worst_frame=worst[1], worst_ssim=worst[0], problems=problems)
