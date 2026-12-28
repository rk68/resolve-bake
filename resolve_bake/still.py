"""Which shots look like a photo: how much of the lit picture changes while a shot runs.

A real clip can still read as a photo when nothing in it moves, and even more so once it has been stabilised to a full stop.
"""
from collections import deque

import cv2
import numpy as np

from . import check
from .video import BakeError, probe, read


def alive(frames, fps=24.):
    """frames: 8-bit grey pictures of one shot. Returns the share (0-100) of the lit picture that changes within about half a second,
    or None if the shot is too short to say."""
    gaps = sorted({max(2, round(fps * s)) for s in (.5, .29)})  # two, because a forward and back loop can repeat after exactly one of them
    held, seen, changed, pairs = deque(maxlen=gaps[-1] + 1), None, {}, dict.fromkeys(gaps, 0)
    for k, x in enumerate(frames):
        x = cv2.GaussianBlur(x, (0, 0), 1.2)  # noise is not movement
        seen = x if seen is None else np.maximum(seen, x)
        held.append(x)
        if k % 4 == 0:
            for g in gaps:
                if len(held) > g:
                    m = (cv2.absdiff(x, held[-1 - g]) > 8).astype("f4")
                    changed[g] = changed.get(g, 0) + m
                    pairs[g] += 1
    if not pairs[gaps[-1]]:
        return None
    lit = seen > 20
    if not lit.any():
        return None
    return max(float(100 * changed[g][lit].mean() / pairs[g]) for g in gaps)


def shots(path, cuts=None, least=12.):
    """[(first frame, last frame, share that changes, verdict)] for every shot. cuts: frames where a new shot starts; found by itself if left out."""
    i = probe(path)
    if cuts is None:
        cuts = check.cuts(check.steps(path)[0])
    if any(not 0 <= c < i.frames for c in cuts):
        raise BakeError(f"The video has frames 0-{i.frames - 1}; a cut is outside it")
    edges = sorted({0, *cuts, i.frames})
    out, size = [], (480, max(2, round(480 * i.height / i.width)))
    source = read(path, size=size, gray=True)
    for a, b in zip(edges, edges[1:]):
        share = alive((next(source) for _ in range(b - a)), float(i.fps))
        verdict = "too short or too dark to say" if share is None else "looks like a photo" if share < least else "moves"
        out.append((a, b - 1, share, verdict))
    return out
