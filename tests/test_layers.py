import json
import sys

import cv2
import numpy as np
import pytest
from conftest import FPS, PRORES, H, W, save, shot, zoomed

from resolve_bake import align, denoise, export, facelight, glow, melt, person, streaks
from resolve_bake.cli import main
from resolve_bake.video import BakeError, Writer, probe, read

f01 = lambda path, *a: [x.astype("f4") / 65535 for x in read(path, *a)]


def alpha(path):
    import subprocess
    i = probe(path)
    b = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "alphaextract", "-pix_fmt", "gray16le", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(b, "<u2").reshape(-1, i.height, i.width) / 65535


def test_writer_keeps_values_and_never_replaces(tmp_path):
    x = np.linspace(0, 1, W * H, dtype="f4").reshape(H, W, 1).repeat(3, 2)
    with Writer(tmp_path / "a.mov", (W, H), FPS, alpha=True) as w:
        w.write(x, x[..., 0])
    assert probe(tmp_path / "a.mov").color == ("bt709",) * 3
    assert np.abs(f01(tmp_path / "a.mov")[0] - x).max() < .01
    assert np.abs(alpha(tmp_path / "a.mov")[0] - x[..., 0]).max() < .005
    with pytest.raises(BakeError, match="not replacing"):
        Writer(tmp_path / "a.mov", (W, H), FPS)
    with pytest.raises(ValueError):
        with Writer(tmp_path / "b.mov", (W, H), FPS) as w:
            w.write(x)
            raise ValueError
    assert [p.name for p in tmp_path.iterdir()] == ["a.mov"]


def test_denoise_removes_noise_and_keeps_detail_without_ghosts(tmp_path):
    src = save(tmp_path / "n.mov", [shot(n, noise=7) for n in range(9)], PRORES)
    clean = save(tmp_path / "c.mov", [shot(n) for n in range(9)], PRORES)   # so that ProRes itself doesn't count as noise
    denoise.bake(src, tmp_path / "d.mov", 2, 4, strength=2.)
    want, got, was = f01(clean, 3, 1)[0], f01(tmp_path / "d.mov")[1], f01(src, 3, 1)[0]
    s = cv2.GaussianBlur(want.mean(2), (0, 0), 1)
    e = cv2.dilate(np.hypot(cv2.Sobel(s, cv2.CV_32F, 1, 0), cv2.Sobel(s, cv2.CV_32F, 0, 1)), np.ones((5, 5)))
    e[:14] = .1   # leave out the frame number
    err = lambda x, where: float(np.sqrt(((x - want)[where] ** 2).mean()))
    assert err(got, e < .05) < .4 * err(was, e < .05)
    assert err(got, e > .3) < err(was, e > .3)
    road = np.s_[375:415]   # the moving car: ghosts would push this up
    assert err(got, road) < .7 * err(was, road)


def test_glow_only_adds_around_lights(tmp_path):
    x = np.full((H, W, 3), 12, "f4")
    cv2.circle(x, (200, 240), 14, (255, 240, 200), -1)
    src = save(tmp_path / "g.mp4", [x] * 4)
    glow.bake(src, tmp_path / "g.mov", 0, 4, strength=.4)
    g = f01(tmp_path / "g.mov")[1].mean(2)
    assert g[240, 220] > .05 and g[240, 220] > g[240, 235] > 0
    assert g[:, 520:].max() < .002
    m = np.zeros((H, W), "f4")
    m[:, 212:] = 1
    masked = glow.added(x / 255, .4) * glow.off_person(m)
    assert masked[240, 230].max() < .1 * glow.added(x / 255, .4)[240, 230].max()


def test_melt_starts_on_a_ends_on_b_and_opens_lights(tmp_path):
    a = save(tmp_path / "a.mov", [shot(n, car=False) for n in range(20)], PRORES)
    b = save(tmp_path / "b.mov", [255 - shot(n, car=False) for n in range(20)], PRORES)
    melt.bake(a, 2, tmp_path / "m.mov", 12, b, 5, split=tmp_path / "s.mov")
    m = f01(tmp_path / "m.mov")
    near = lambda x, y: float(np.abs(x - y / 255).mean())
    assert len(m) == 12
    assert near(m[0], shot(2, car=False)) < .02
    assert near(m[-1], 255 - shot(16, car=False)) < .02
    detail = [cv2.Laplacian(x.mean(2), cv2.CV_32F).std() for x in m]
    assert min(detail) < .35 * detail[0]
    levels = alpha(tmp_path / "s.mov").mean((1, 2))
    assert levels[0] < .01 and levels[-1] > .97 and (np.diff(levels) >= -1e-3).all()


@pytest.mark.parametrize("log", ["rec709", "flog2"])
def test_melt_to_black_ends_black(tmp_path, log):
    a = save(tmp_path / "a.mov", [shot(n) for n in range(12)], PRORES)
    melt.bake(a, 0, tmp_path / "m.mov", 12, log=log)
    level = [x.mean() for x in f01(tmp_path / "m.mov")]
    assert level[0] > .2 and level[-1] < .002


def test_streaks_smear_the_car_and_leave_the_rest(tmp_path):
    src = save(tmp_path / "c.mov", [shot(n, code=False) for n in range(20)], PRORES)
    streaks.bake(src, tmp_path / "s.mov", 8, 4, reach=3, region=[0, .6, 1, 1])
    a, y, x = alpha(tmp_path / "s.mov")[2], f01(tmp_path / "s.mov")[2], f01(src, 10, 1)[0]
    car = (slice(385, 405), slice(135, 185))
    assert a[car].mean() > .8 and a[:250].max() < .02
    red = lambda p: p[385:405, :, 0] - p[385:405, :, 1]
    wide = lambda p: int((red(p).mean(0) > .15).sum())
    comp = x * (1 - a[..., None]) + y * a[..., None]
    assert wide(comp) > wide(x) + 15


def blob(n):
    """A bright figure on a dark, striped wall: head and shoulders."""
    x = np.zeros((H, W, 3), "f4") + 30
    x[:, ::16] = 60
    m = np.zeros((H, W), "u1")
    c = 260 + 4 * n
    cv2.ellipse(m, (c, 180), (34, 46), 0, 0, 360, 255, -1)
    cv2.ellipse(m, (c, 400), (110, 160), 0, 0, 360, 255, -1)
    x[m > 0] = 120
    return x, m, [(c - 34) / W, 134 / H, 68 / W, 92 / H, .99]


def test_facelight_follows_the_head_and_never_spills(tmp_path):
    frames = [blob(n) for n in range(10)]
    src = save(tmp_path / "p.mov", [x for x, _, _ in frames], PRORES)
    rough = {n: cv2.GaussianBlur(cv2.dilate(m, np.ones((5, 5))), (0, 0), 2).astype("f4") / 255 for n, (_, m, _) in enumerate(frames)}
    for r in rough.values():
        r[60:100, 560:600] = 1   # a second "person"
    facelight.bake(src, tmp_path / "f.mov", 0, 10, rough, {n: b for n, (_, _, b) in enumerate(frames)})
    A = alpha(tmp_path / "f.mov")
    for n in (2, 7):
        a, m = A[n], frames[n][1]
        assert a[180, 260 + 4 * n] > .95
        assert .02 < a[440, 260 + 4 * n] < .6
        assert a[cv2.dilate(m, np.ones((7, 7))) == 0].max() < .12


def test_facelight_uses_the_placement(tmp_path):
    x, m, head = blob(0)
    src = save(tmp_path / "p.mov", [x] * 4, PRORES)
    p = align.Placement(30, np.tile([1.3, 0, .55, .5], (4, 1)))
    big = zoomed(m.astype("f4"), 1.3, .55, .5) / 255
    h = [1.3 * (head[0] - .5) + .55, 1.3 * (head[1] - .5) + .5, 1.3 * head[2], 1.3 * head[3], 1]
    facelight.bake(src, tmp_path / "f.mov", 0, 4, {n: big for n in range(30, 34)}, {30: h}, 30, p, (W, H))
    assert np.abs(f01(tmp_path / "f.mov")[0] * 255 - zoomed(x, 1.3, .55, .5)).mean() < 1.5
    assert json.loads((tmp_path / "f.mov.bake.json").read_text())["placement"]["start"] == 30


def test_export_fits_the_limit_and_matches_the_master(tmp_path):
    master = save(tmp_path / "master.mov", [shot(n, noise=2) for n in range(48)], (*PRORES, "-c:a", "pcm_s16le"), audio=True)
    big = export.full(master, tmp_path / "full.mp4")
    little = export.limited(master, tmp_path / "small.mp4", limit_mb=.6, height=400)
    assert little.stat().st_size <= .6e6
    a, b = export.verify(big, master), export.verify(little, master)
    assert not a["problems"] and not b["problems"]
    assert a["ssim"] > .97 and b["ssim"] > .8 and b["size"][1] == 400
    short = save(tmp_path / "short.mp4", [shot(n) for n in range(40)])
    assert export.verify(short, master)["problems"]
    with pytest.raises(BakeError, match="won't fit"):
        export.limited(master, tmp_path / "x.mp4", limit_mb=.05)


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision")
def test_vision_helper_compiles_and_runs(tmp_path):
    src = save(tmp_path / "p.mov", [blob(n)[0] for n in range(6)], PRORES)
    head = blob(0)[2][:4]
    track = person.find(src, tmp_path / "who", 0, 6, number_from=100, head=head)
    assert sorted(track) == list(range(100, 106)) == sorted(person.outlines(tmp_path / "who"))
    moved = (track[105][0] - track[100][0]) * W
    assert 12 < moved < 28   # the figure walks 20 px


def test_command_line(clip, timeline, tmp_path, capsys):
    p = str(tmp_path / "place.json")
    assert main(["fit", str(clip), str(timeline), p, "--start", "12", "--frames", "40", "--timeline-start", "10"]) == 0
    assert main(["timing", str(clip), str(timeline), "--start", "11", "--frames", "40", "--timeline-start", "10"]) == 1
    assert "use --start 12" in capsys.readouterr().out
    assert main(["focus", str(clip)]) == 0
    assert main(["melt", str(clip), str(tmp_path / "m.mov"), "--start", "12", "--frames", "8", "--placement", p, "--timeline-start", "10"]) == 0
    assert main(["stale", str(timeline), str(tmp_path)]) == 0
    assert main(["melt", str(clip), str(tmp_path / "m.mov"), "--frames", "8"]) == 2
    assert "not replacing" in capsys.readouterr().err
