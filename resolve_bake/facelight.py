"""A light that follows someone's face: the shot itself, cut out softly, so its brightness is one slider in Resolve.

Turning the layer's offset (or gain) up in the colour page brightens the face most and fades out towards the chest.
"""
import cv2
import numpy as np

from .curves import ease
from .video import BakeError, Writer, note, probe, read


def snap(outline, gray):
    """Fit a rough outline to the real edges in the picture (guided filter), then pull it slightly inside.

    A light that spills even a few pixels past someone's outline shows up as a halo.
    """
    r = max(2, round(gray.shape[1] / 160))
    box = lambda x: cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1))
    mg, mm = box(gray), box(outline)
    a = (box(gray * outline) - mg * mm) / (box(gray * gray) - mg * mg + 2e-4)
    q = np.clip(box(a) * gray + box(mm - a * mg), 0, 1)
    q = np.minimum(q, cv2.GaussianBlur(cv2.dilate(outline, np.ones((3, 3))), (0, 0), 1.5))
    return cv2.GaussianBlur(np.clip((q - .35) / .6, 0, 1), (0, 0), max(.8, gray.shape[1] / 900))


def path(heads, frames, smooth=2.):
    """Head centre and height per frame, without the tracker's jitter. Held still where there is no measurement."""
    known = sorted(heads)
    P = np.array([[heads[k][0] + heads[k][2] / 2, heads[k][1] + heads[k][3] / 2, heads[k][3]] for k in known])
    X = np.stack([np.interp(frames, known, P[:, j]) for j in range(3)], 1)
    n = int(4 * smooth)
    g = np.exp(-.5 * (np.arange(-n, n + 1) / smooth) ** 2)
    pad = np.pad(X, ((n, n), (0, 0)), "edge")
    return np.stack([np.convolve(pad[:, j], g / g.sum(), "valid") for j in range(3)], 1)


def only(outline, x, y, size):
    """Drop everything that isn't joined to the head: bystanders, and things mistaken for a person.

    Gaps up to a quarter of a head still count as joined, so a dark scarf doesn't cut the body off.
    """
    r = max(1, round(size / 8))
    n, label = cv2.connectedComponents(cv2.dilate((outline > .2).astype("u1"), np.ones((2 * r + 1, 2 * r + 1))))
    h, w = outline.shape
    near = label[int(np.clip(y, 0, h - 1)), int(np.clip(x, 0, w - 1))]
    return outline * (label == near) if near and n > 2 else outline


def mask(outline, gray, head, body=.5):
    """Alpha for one frame. body: how much light is still left on the chest and arms (0 = face only)."""
    h, w = gray.shape
    cx, cy, size = head[0] * w, head[1] * h, head[2] * h
    y, x = np.mgrid[0:h, 0:w].astype("f4")
    d = np.hypot(x - cx, (y - cy) / 1.2) / size
    fall = lambda near, far: ease((far - d) / (far - near))
    return snap(only(outline, cx, cy, size), gray) * ((1 - body) * fall(.7, 2.) + body * fall(1.5, 4.5)).astype("f4")


def bake(clip, out, start, count, outlines, heads, timeline_start=None, placement=None, size=None, body=.5, fade_out=0):
    i = probe(clip)
    size = size or (i.width, i.height)
    first = start if timeline_start is None else timeline_start
    frames = np.arange(first, first + count)
    if missing := [int(n) for n in frames if n not in outlines]:
        raise BakeError(f"No outline for frames {missing[:5]}{'...' if len(missing) > 5 else ''}")
    P = path(heads, frames)
    mh, mw = outlines.get(first).shape
    if abs(mw / mh - size[0] / size[1]) > .02:
        raise BakeError("The outlines have a different shape than the picture: make them with the same placement and size")
    with Writer(out, size, i.fps, alpha=True) as w:
        for k, x in enumerate(read(clip, start, count)):
            n = first + k
            if placement or size != (i.width, i.height):
                from .align import Placement
                p = placement or Placement.fill(first, count, (i.width, i.height), size)
                x = cv2.warpAffine(x, p.matrix(n, (i.width, i.height), size), size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            g = cv2.resize(x, (mw, mh), interpolation=cv2.INTER_AREA).astype("f4").mean(2) / 65535
            a = cv2.resize(mask(outlines.get(n), g, P[k], body), size, interpolation=cv2.INTER_CUBIC)
            w.write(x, a * min(1, (count - k) / (fade_out + 1)))
    note(out, "facelight", clip, start, timeline_start, count, placement)
