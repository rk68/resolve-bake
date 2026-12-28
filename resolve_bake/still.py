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
    gap, half = max(4, round(fps / 2)), max(2, round(fps * .29))
    held, seen, changed, pairs = deque(maxlen=gap + 1), None, {gap: 0, half: 0}, 0
    for k, x in enumerate(frames):
        x = cv2.GaussianBlur(x, (0, 0), 1.2)  # noise is not movement
        seen = x if seen is None else np.maximum(seen, x)
        held.append(x)
        if len(held) > gap:  # every pair counts: with only some of them, one flicker of a lamp can decide the score
            pairs += 1
            for g in changed:
                changed[g] = changed[g] + (cv2.absdiff(x, held[-1 - g]) > 8).astype("f4")
    if not pairs or not (seen > 20).any():
        return None
    share, middle = (float(100 * changed[g][seen > 20].mean() / pairs) for g in (gap, half))
    # a forward and back loop can be at the same picture again after exactly half a second: then look in the middle of it
    return middle if share < .25 * middle else share


def found(path):
    change, _, _, thumbs = check.steps(path)
    return check.cuts(change, thumbs)


def shots(path, cuts=None, least=12.):
    """[(first frame, last frame, share that changes, verdict)] for every shot. cuts: frames where a new shot starts; found by itself if left out."""
    i = probe(path)
    if cuts is None:
        cuts = found(path)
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
