import cv2
import numpy as np
import pytest

from conftest import save, shot
from resolve_bake import plan
from resolve_bake.video import BakeError


def write(folder, *lines):
    f = folder / "plan.csv"
    f.write_text("start,frames,clip,from,effect\n" + "\n".join(lines))
    return f


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("clips")
    save(d / "city.mp4", [shot(n) for n in range(40)])
    save(d / "ends dark.mp4", [shot(n) * (1 if n < 20 else .03) for n in range(30)])
    save(d / "tall.mp4", [np.full((480, 270, 3), (200, 40, 40), "f4") for _ in range(12)])
    return d


def test_a_good_plan_has_no_remarks(clips, tmp_path):
    f = write(clips, "0,20,city.mp4,0,", "20,12,tall.mp4,0,doubling on the beat", "32,18,city.mp4,20,")
    shots, problems = plan.sheet(f, tmp_path / "a.jpg", "Harbour", columns=2)
    assert problems == [] and [s.start for s in shots] == [0, 20, 32]
    x = cv2.imread(str(tmp_path / "a.jpg"))
    assert x.shape[1] == 2 * plan.WIDE + plan.GAP
    red = x[40 + plan.HEAD + 100, plan.WIDE + plan.GAP + plan.WIDE // 2].astype(int)  # the middle of shot 2: the upright clip, in its own colour
    assert red[2] > 150 and red[0] < 90 and red[1] < 90
    with pytest.raises(BakeError, match="not replacing"):
        plan.sheet(f, tmp_path / "a.jpg")


def test_the_pictures_are_the_first_middle_and_last_frame(clips):
    from conftest import number
    i = plan.probe(clips / "city.mp4")
    assert [number(plan.frame(clips / "city.mp4", n, i, (640, 480))) for n in (0, 9, 39)] == [0, 9, 39]


def test_it_finds_what_would_cost_a_round(clips, tmp_path):
    f = write(clips, "0,24,ends dark.mp4,0,", "25,10,city.mp4,35,", "35,10,city.mp4,30,", "45,5,tall.mp4,12,")
    _, problems = plan.sheet(f, tmp_path / "b.png")
    assert problems == ["shot 2 starts at 25, but the one before ends at 24", "shot 2 is too long: city.mp4 has 40 frames, the plan needs 45",
                        "shot 3 shows the same frames as shot 2", "shot 4 is too long: tall.mp4 has 12 frames, the plan needs 17", "shot 1 is nearly black at its end"]


@pytest.mark.parametrize("line", ["0,x,city.mp4,0,", "0,0,city.mp4,0,", "-1,5,city.mp4,0,", "0,5"])
def test_a_broken_line_is_named(clips, line):
    with pytest.raises(BakeError, match="Line 2"):
        plan.read_plan(write(clips, line))


def test_a_look_is_applied_and_strange_names_are_refused(clips, tmp_path):
    black = tmp_path / "black.cube"
    black.write_text("LUT_3D_SIZE 2\n" + "0 0 0\n" * 8)
    i = plan.probe(clips / "city.mp4")
    assert plan.frame(clips / "city.mp4", 3, i, (64, 48), black).max() < 3 < plan.frame(clips / "city.mp4", 3, i, (64, 48)).max()
    with pytest.raises(BakeError, match="cube"):
        plan.frame(clips / "city.mp4", 3, i, (64, 48), "a'b.cube")
