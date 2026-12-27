import cv2
import numpy as np
import pytest
from conftest import PRORES, H, W, number, save, shot, zoomed

from resolve_bake import align, compare, focus, stale
from resolve_bake.video import BakeError, note, probe, read


@pytest.mark.parametrize("kind", ["h264", "prores"])
def test_reads_exactly_the_frames_asked_for(clip, tmp_path, kind):
    path = clip if kind == "h264" else save(tmp_path / "p.mov", [shot(n) for n in range(60)], PRORES)
    assert probe(path).frames == 60
    for start in (0, 1, 7, 24, 25, 47):
        assert [number(x) for x in read(path, start, 5)] == list(range(start, start + 5))
    assert [number(x) for x in read(path, 58, gray=True)] == [58, 59]
    with pytest.raises(BakeError):
        list(read(path, 58, 5))


def test_fit_finds_zoom_and_position(clip, timeline):
    p, miss = align.fit(clip, timeline, 12, 10, 40)
    assert miss < .6
    assert np.allclose(p.rows[[0, -1], 0], [1.25, 1.05], atol=.003)
    assert np.allclose(p.rows[:, 2:], [.52, .49], atol=.002)


def test_fit_says_when_the_clip_is_not_there(clip, tmp_path):
    other = save(tmp_path / "x.mp4", [np.full((H, W, 3), 90, "f4")] * 20)
    with pytest.raises(BakeError, match="could be found"):
        align.fit(clip, other, 0, 0, 20)


@pytest.mark.parametrize("wrong", [-2, -1, 0, 1, 2])
def test_timing_finds_a_layer_that_is_frames_out(clip, timeline, wrong):
    t = align.timing(clip, timeline, 12 + wrong, 10, 40)
    assert t["sure"] and t["offset"] == -wrong, t


def test_timing_works_from_a_moving_subject_alone(tmp_path):
    a = save(tmp_path / "a.mp4", [shot(n, shake=False, code=False) for n in range(40)])
    b = save(tmp_path / "b.mp4", [shot(n + 6, shake=False, code=False) for n in range(24)])
    t = align.timing(a, b, 5, 0, 24)
    assert t["sure"] and t["offset"] == 1


def test_timing_admits_it_cannot_tell_on_a_static_shot(tmp_path):
    a = save(tmp_path / "a.mp4", [shot(0, shake=False, car=False, code=False, noise=0)] * 30)
    assert not align.timing(a, a, 5, 5, 20)["sure"]


def test_focus_finds_the_sharp_stretch(tmp_path):
    f = [cv2.GaussianBlur(shot(n), (0, 0), max(.01, 6 - n / 4)) if n < 24 else shot(n) for n in range(50)]
    v = focus.curve(save(tmp_path / "f.mp4", f))
    (a, b), = focus.spans(v)
    assert 20 <= a <= 25 and b == 49


def test_onto_lines_up_shaken_frames():
    g = lambda n: shot(n, car=False, code=False).mean(2).astype("u1")
    from conftest import SHAKE
    M = align.onto(g(3), g(9))
    assert np.allclose(M[:, 2], SHAKE[9] - SHAKE[3], atol=.35) and abs(M[0, 0] - 1) < .002


def test_compare_reports_what_got_worse(tmp_path):
    good = [shot(n, shake=False, car=False, noise=1) for n in range(40)]
    bad = [x.copy() for x in good]
    for n in range(10, 16):
        bad[n] = cv2.GaussianBlur(bad[n], (0, 0), 3)
    bad[20] = np.clip(bad[20] + 60, 0, 255)
    for n in range(28, 36):
        bad[n] = zoomed(bad[n], 1.02, .5 + .01 * (n % 2))
    r = compare.compare(save(tmp_path / "a.mp4", good), save(tmp_path / "b.mp4", bad))
    assert any(a <= 11 and b >= 14 for a, b in r["softer"])
    assert 20 in [k for k, _ in r["new_jumps"]]
    assert any(a >= 28 and b <= 37 for a, b in r["shakier"])
    assert not compare.compare(tmp_path / "a.mp4", tmp_path / "a.mp4")["changed"]


def test_stale_spots_a_changed_edit(clip, timeline, tmp_path):
    p, _ = align.fit(clip, timeline, 12, 10, 40)
    layer = tmp_path / "layer.mov"
    note(layer, "facelight", clip, 12, 10, 40, p)
    side = f"{layer}.bake.json"
    assert stale.check(side, timeline)[0] == "fits"
    black = [np.zeros((H, W, 3), "f4")] * 10
    zoom = save(tmp_path / "zoom.mp4", black + [zoomed(shot(12 + k), 1.3 - .2 * k / 39, .52, .49) for k in range(40)])
    slid = save(tmp_path / "slid.mp4", black + [zoomed(shot(13 + k), 1.25 - .2 * k / 39, .52, .49) for k in range(40)])
    gone = save(tmp_path / "gone.mp4", [np.zeros((H, W, 3), "f4")] * 50)
    for changed in (zoom, slid, gone):
        assert stale.check(side, changed)[0] == "rebuild"
