"""No footage needed. Run alone with: pytest --noconftest tests/test_guard.py"""
import subprocess
import sys
import time

import pytest

from resolve_bake import guard
from resolve_bake.guard import Limits
from resolve_bake.video import BakeError

EASY = Limits(start_free=0, start_swap_mb=1e9, start_load=1e9, free=0, swap_mb=1e9)
mac = pytest.mark.skipif(sys.platform != "darwin", reason="reads memory the macOS way")


def test_problem_names_what_is_wrong():
    lim = Limits()
    assert guard.problem(500, 60, 0, lim) is None
    assert "job uses" in guard.problem(3500, 60, 0, lim)
    assert "free" in guard.problem(500, 10, 0, lim)
    assert "swap" in guard.problem(500, 60, 4000, lim)


@mac
def test_reads_the_memory_and_treats_unreadable_as_bad(monkeypatch):
    free, swap = guard.state()
    assert 0 < free <= 100 and 0 <= swap < float("inf")
    monkeypatch.setattr(guard, "_out", lambda *a: "")
    assert guard.state() == (0, float("inf"))


@mac
def test_passes_the_exit_code_on_and_writes_the_log(tmp_path):
    job = [sys.executable, "-c", "raise SystemExit(3)"]
    assert guard.run(job, EASY, slot=tmp_path / "slot", log=tmp_path / "log", every=.1) == 3
    assert "exit 3" in (tmp_path / "log").read_text()


@mac
def test_stops_a_job_that_uses_too_much(tmp_path):
    job = [sys.executable, "-c", "import time; x = b'x' * 90_000_000; time.sleep(30)"]
    t = time.monotonic()
    lim = Limits(start_free=0, start_swap_mb=1e9, start_load=1e9, free=0, swap_mb=1e9, job_mb=60)
    assert guard.run(job, lim, slot=tmp_path / "slot", every=.1) == guard.STOPPED
    assert time.monotonic() - t < 15


@mac
def test_second_job_waits_even_if_the_first_guard_is_gone(tmp_path):
    code = "import sys; from resolve_bake import guard; guard.run([sys.executable, '-c', 'import time; time.sleep(4)'], guard.Limits(start_free=0, start_swap_mb=1e9, start_load=1e9, free=0, swap_mb=1e9), slot=sys.argv[1], every=.1)"
    first = subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "slot")])
    time.sleep(2)
    first.kill()  # the job itself lives on and keeps the slot
    first.wait()
    with pytest.raises(BakeError, match="still running"):
        guard.run(["true"], EASY, patience=.3, slot=tmp_path / "slot", every=.1)
    assert guard.run(["true"], EASY, patience=20, slot=tmp_path / "slot", every=.1) == 0


@mac
def test_does_not_start_on_a_busy_computer(tmp_path):
    with pytest.raises(BakeError, match="calm"):
        guard.run(["true"], Limits(start_load=-1), patience=.2, slot=tmp_path / "slot", every=.1)
