"""Which baked layers no longer fit the edit.

A baked layer is matched to one cut and one zoom. Move either and it slides against the picture underneath. Every layer has a
small .bake.json next to it saying what it was matched to; this measures the same things again in a fresh render.
"""
import json
from pathlib import Path

import numpy as np

from .align import Placement, _rows, features, similarity, small, timing
from .video import BakeError, probe, read


def check(sidecar, render, tolerance=2.):
    """render: the timeline with the baked tracks switched OFF. tolerance: pixels on a 1080-line picture. Returns (verdict, why)."""
    d = json.loads(Path(sidecar).read_text())
    if d["timeline_start"] is None:
        return "unknown", "made without --timeline-start"
    a, n = d["timeline_start"], d["frames"]
    if a + n > probe(render).frames:
        return "rebuild", "the timeline is now shorter than this layer"
    if d["tool"] == "glow":
        return "unknown", "made from a render: rebuild it whenever anything under it changes"
    if not Path(d["source"]).is_file():
        return "unknown", "its source clip has moved"
    i, r = probe(d["source"]), probe(render)
    p = Placement(d["placement"]["start"], np.array(d["placement"]["rows"])) if d["placement"] else Placement.fill(a, n, (i.width, i.height), (r.width, r.height))
    ss, rs, far, seen = small(d["source"]), small(render), [], 0
    corners = np.array([[0, 0, 1], [ss[0], 0, 1], [0, ss[1], 1], [ss[0], ss[1], 1]], float).T
    look = sorted(set(np.linspace(0, n - 1, min(n, 5)).round().astype(int).tolist()))
    for k in look:
        x, y = next(read(d["source"], d["source_start"] + k, 1, ss, gray=True)), next(read(render, a + k, 1, rs, gray=True))
        f, _ = similarity(features(x), features(y))
        if f is None:
            continue
        seen += 1
        now = Placement(0, _rows([f], ss, rs)).matrix(0, ss, rs)
        far.append(np.abs((now - p.matrix(a + k, ss, rs)) @ corners).max() * 1080 / rs[1])
    if seen < (len(look) + 1) // 2:
        return "rebuild", f"its shot is no longer at frames {a}-{a + n - 1} (or it is too blurred to tell)"
    if np.median(far) > tolerance:
        return "rebuild", f"the shot sits {np.median(far):.1f} px away from where the layer expects it: zoom, position or cut changed"
    try:
        t = timing(d["source"], render, d["source_start"], a, n)
    except BakeError as e:
        return "unknown", str(e)
    if t["sure"] and t["offset"]:
        return "rebuild", f"the cut slid by {t['offset']} frame(s)"
    return "fits", "" if t["sure"] else "position fits; the shot is too still to check the exact frame"
