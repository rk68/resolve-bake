"""Rewind stutter: a shot plays a few frames forward, the same frames backward, and so on, always at normal speed."""
import cv2
import numpy as np

from .video import BakeError, Writer, probe, read


def order(count, every=6, turns=None):
    """Which frame to show when, counted from the first one.

    turns: output frames where the direction flips; the first of them is the first frame that moves backward. Without them it flips
    every `every` frames. Each step is one frame, so nothing speeds up, slows down or pauses.
    """
    if every < 1 or count < 1:
        raise BakeError("every and frames must be 1 or more")
    flips = set(range(every + 1, count, every) if turns is None else turns)
    if any(not 0 < t < count for t in flips):
        raise BakeError(f"Turns must be between 1 and {count - 1}")
    out, way = [0], 1
    for k in range(1, count):
        way = -way if k in flips else way
        out.append(out[-1] + way)
    return out


def bake(clip, out, start, count, every=6, turns=None, zoom_out=0., size=None):
    """zoom_out: how much the picture shrinks per frame (0.0024 is a slow zoom); it ends on the clip's own framing."""
    i = probe(clip)
    size = size or (i.width, i.height)
    show = [start + k for k in order(count, every, turns)]
    lo, hi = min(show), max(show)
    if lo < 0 or hi >= i.frames:
        raise BakeError(f"This needs frames {lo}-{hi}, the clip has 0-{i.frames - 1}: change --start or the turns")
    last = {f: k for k, f in enumerate(show)}
    fill = max(size[0] / i.width, size[1] / i.height)
    w, h = (round(i.width * fill), round(i.height * fill)) if fill < 1 else (i.width, i.height)  # ffmpeg shrinks more cleanly than a warp
    source, held, have = read(clip, lo, hi - lo + 1, (w, h)), {}, lo - 1
    with Writer(out, size, i.fps) as layer:
        for k, f in enumerate(show):
            while have < f:
                have += 1
                x = next(source)
                if last.get(have, -1) >= k:
                    held[have] = x
            z = max(fill, 1) * np.exp(zoom_out * (count - 1 - k))
            y = held[f]
            if z != 1 or size != (w, h):
                M = np.float64([[z, 0, (size[0] - 1) / 2 - z * (w - 1) / 2], [0, z, (size[1] - 1) / 2 - z * (h - 1) / 2]])
                y = cv2.warpAffine(y, M, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            layer.write(y)
            for q in [q for q in held if last[q] <= k]:
                del held[q]
