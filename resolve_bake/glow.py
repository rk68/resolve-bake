"""Soft halos around bright lights, as a layer for a track in "Add" mode.

The layer holds only what the glow adds, so wherever there is no light it is exactly black and the picture underneath,
blacks included, stays untouched. Opacity in the edit page is the strength.
"""
import cv2
import numpy as np

from .video import Writer, note, probe, read


def added(x, strength=.13, threshold=.6):
    """x: a graded frame, float 0-1. Returns what to add to it, float 0-1."""
    h, w = x.shape[:2]
    light, t, u = x.astype("f4") ** 2.4, threshold ** 2.4, w / 2880 / 2
    lights = light * np.clip((light.max(2, keepdims=True) - t) / (1 - t), 0, 1)
    q = cv2.resize(lights, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    g = sum(k * cv2.GaussianBlur(q, (0, 0), max(.5, r * u)) for k, r in ((.62, 11), (.32, 34), (.06, 90)))
    g = np.maximum(cv2.resize(g, (w, h)) * strength * 3 - .0035, 0)      # nothing far from a light
    near = cv2.GaussianBlur(x.max(2).astype("f4"), (0, 0), max(.5, w / 720))[..., None]
    g = np.clip(g * np.clip(1.15 - .55 * near, 0, 1), 0, 1)             # signs stay readable, the halo sits around them
    return np.clip((1 - (1 - light) * (1 - g)) ** (1 / 2.4) - x, 0, 1)


def off_person(outline, amount=.95, beside=.5):
    """Multiplier that keeps the glow off someone standing in front of the lights, and calmer right beside them."""
    w = outline.shape[1]
    r = 2 * round(w / 115) + 1
    wide = cv2.GaussianBlur(cv2.dilate(outline, np.ones((r, r))), (0, 0), w / 65)
    return 1 - np.maximum(amount * cv2.GaussianBlur(outline, (0, 0), w / 960), beside * wide)[..., None]


def bake(render, out, start, count, strength=.13, threshold=.6, outlines=None, size=None, fade_in=0, fade_out=0):
    """render: the finished timeline, exported WITHOUT the glow track. outlines: {timeline frame: mask 0-1}."""
    i = probe(render)
    with Writer(out, size or (i.width, i.height), i.fps) as w:
        for k, x in enumerate(read(render, start, count)):
            x = x.astype("f4") / 65535
            g = added(x, strength, threshold)
            m = (outlines or {}).get(start + k)
            if m is not None:
                g *= off_person(cv2.resize(m, (i.width, i.height)))
            g *= min(1, (k + 1) / (fade_in + 1), (count - k) / (fade_out + 1))
            w.write(cv2.resize(g, size, interpolation=cv2.INTER_CUBIC) if size else g)
    note(out, "glow", render, start, start, count)
