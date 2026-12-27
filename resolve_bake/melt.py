"""Transitions through blur: one shot goes out of focus, its lights open into discs, and the next one (or black) takes over."""
import cv2
import numpy as np

from .align import Placement
from .curves import curve, ease
from .video import BakeError, Writer, note, probe, read


def defocus(x, radius):
    """A lens blur: a flat disc with a soft rim. x is linear light."""
    if radius < .7:
        return x
    h, w = x.shape[:2]
    k = max(1, int(radius // 14))
    y = cv2.resize(x, (w // k, h // k), interpolation=cv2.INTER_AREA) if k > 1 else x
    q = radius / k
    m = int(np.ceil(q)) + 1
    yy, xx = np.mgrid[-m:m + 1, -m:m + 1]
    disc = np.clip(q + .5 - np.hypot(xx, yy), 0, 1).astype("f4")
    y = cv2.filter2D(y, -1, disc / disc.sum(), borderType=cv2.BORDER_REPLICATE)
    return cv2.resize(y, (w, h), interpolation=cv2.INTER_LINEAR) if k > 1 else y


def open_lights(x, amount, white):
    """Recorded highlights are cut off at white; give some back so that they bloom when blurred."""
    return x * (1 + amount * np.clip((x.max(2, keepdims=True) - .6 * white) / (.4 * white), 0, 1))


def bake(a, a_start, out, frames, b=None, b_start=0, size=None, radius=.023, blur=.65, fade=.62, log="rec709",
         place_a=None, place_b=None, split=None, timeline_start=0):
    """Melt clip a into clip b, or into black when b is None. Takes `frames` frames.

    radius: biggest blur as a fraction of the picture width. blur: share of the time until it is reached.
    fade: share of the time, at the end, in which b (or black) fades in.
    split: also write b's half as a second layer with alpha. Put it on the track above, and each half can wear its own grade.
    """
    ia = probe(a)
    size = size or (ia.width, ia.height)
    W, H = size
    lin, back = curve(log)
    white = float(lin(np.float32(1 if log != "flog2" else .75)))
    if b and probe(b).fps != ia.fps:
        raise BakeError("The two clips have different frame rates")
    sizes = [(probe(p).width, probe(p).height) if p else None for p in (a, b)]
    place = [p or (Placement.fill(timeline_start, frames, s, size) if s else None) for p, s in zip((place_a, place_b), sizes)]
    lead = min(frames - 1, round(frames * (1 - fade)))    # b isn't needed before it starts to show
    A, B = read(a, a_start, frames), read(b, b_start + lead, frames - lead) if b else None
    view = lambda x, p, s, n: lin(cv2.warpAffine(x, p.matrix(n, s, size), size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101).astype("f4") / 65535)
    second = Writer(split, size, ia.fps, alpha=True) if split and b else None
    try:
        with Writer(out, size, ia.fps) as w:
            for k, x in enumerate(A):
                t, n = (k + 1) / frames, timeline_start + k
                r = radius * W * float(ease(t / blur))
                x = defocus(open_lights(view(x, place[0], sizes[0], n), 1.5 * min(1, r / (.017 * W)), white), r)
                m = float(ease((t - (1 - fade)) / fade))
                if b is None:
                    y = back(x * np.cos(np.pi / 2 * m) ** 2.2)
                    y = y * (1 - float(ease((t - .75) / .25)))   # log footage has raised blacks: finish on real black
                else:
                    y = back((1 - m) * x + m * view(next(B), place[1], sizes[1], n)) if k >= lead else back(x)
                w.write(y)
                if second:
                    second.write(y, np.full((H, W), m, "f4"))
    except BaseException as e:
        if second:
            second.__exit__(type(e))
        raise
    if second:
        second.__exit__(None)
    note(out, "melt", a, a_start, timeline_start, frames, place_a, into=str(b) if b else "black", into_start=b_start)
