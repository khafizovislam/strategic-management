"""Track mode: geometry is sane, the simulator laps, and the analysis finds the driver's weak spots."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carpulse.models import VehicleProfile  # noqa: E402
from carpulse.storage import Store  # noqa: E402
from carpulse.track.analysis import analyze_session, split_laps  # noqa: E402
from carpulse.track.physics import Car, lap_time, speed_profile  # noqa: E402
from carpulse.track.simulator import SKILLS, TrackSimulator  # noqa: E402
from carpulse.track.tracks import TRACKS, geometry  # noqa: E402

CAR = Car.from_profile(150, 1300)


def _segments_cross(p1, p2, p3, p4):
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return o(p1, p2, p3) * o(p1, p2, p4) < 0 and o(p3, p4, p1) * o(p3, p4, p2) < 0


@pytest.mark.parametrize("track_id", TRACKS)
def test_layout_is_a_clean_closed_loop_of_the_right_length(track_id):
    g = geometry(track_id)
    assert abs(g.length - TRACKS[track_id].length_m) < 10
    gap = ((g.xs[-1] - g.xs[0]) ** 2 + (g.ys[-1] - g.ys[0]) ** 2) ** 0.5
    assert gap < 5
    pts = list(zip(g.xs[::25], g.ys[::25]))
    n = len(pts)
    for i in range(n):
        for j in range(i + 2, n):
            if (j + 1) % n != i:
                assert not _segments_cross(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n])
    # corner sections cover the whole lap without overlap
    assert sum(c.zone_end - c.zone_start for c in g.corners) == pytest.approx(g.length, abs=1)


@pytest.mark.parametrize("track_id,low,high", [("nurburgring", 125, 160), ("spa", 150, 190), ("brno", 120, 155)])
def test_ideal_lap_time_is_realistic(track_id, low, high):
    assert low < lap_time(speed_profile(geometry(track_id), CAR)) < high


def test_more_power_is_faster():
    slow = lap_time(speed_profile(geometry("spa"), Car.from_profile(110, 1300)))
    fast = lap_time(speed_profile(geometry("spa"), Car.from_profile(300, 1300)))
    assert fast < slow - 10


@pytest.mark.parametrize("track_id", TRACKS)
@pytest.mark.parametrize("skill", SKILLS)
def test_session_analysis(track_id, skill):
    sim = TrackSimulator(track_id, CAR, skill, laps=3, seed=4)
    samples = sim.samples()
    assert len(split_laps(samples, geometry(track_id).length)) == 3
    s = analyze_session(samples, track_id, CAR, source=sim.name, driver=skill, car_label="test")
    assert len(s.laps) == 3
    assert all(lap.time_s > s.ideal_lap_s for lap in s.laps)
    assert s.theoretical_best_s <= s.best.time_s + 0.01
    assert {"novice": (80, 92), "club": (91, 97.5), "pro": (96, 99.9)}[skill][0] < s.pace_pct \
        < {"novice": (80, 92), "club": (91, 97.5), "pro": (96, 99.9)}[skill][1]
    # every lap's sector times add up to the lap time
    for lap in s.laps:
        assert sum(lap.sectors) == pytest.approx(lap.time_s, abs=0.05)
        assert sum(c.section_s for c in lap.corners) == pytest.approx(lap.time_s, abs=0.05)
    # braking points are found before turn-in, and every corner gets advice
    for c in s.corners:
        assert c.advice
        if c.best.brake_before_m is not None:
            assert c.best.brake_before_m > -30


@pytest.mark.parametrize("track_id", TRACKS)
def test_weak_corners_show_up_as_biggest_losses(track_id):
    hits = 0
    for seed in range(4):
        sim = TrackSimulator(track_id, CAR, "club", laps=3, seed=seed)
        s = analyze_session(sim.samples(), track_id, CAR, source="", driver="", car_label="")
        lost = {c.corner: c.lost_s for c in s.corners}
        top = set(sorted(lost, key=lost.get, reverse=True)[:len(sim.weak) + 2])
        # a slow exit also costs time on the following straight, which belongs to the
        # next corner's section when two corners are close together
        n = len(s.corners)
        hits += sum(w in top or (w + 1) % n in top for w in sim.weak) / len(sim.weak)
    assert hits / 4 >= 0.6


def test_session_round_trips_through_storage(tmp_path):
    store = Store(tmp_path / "data.json")
    store.set_profile(VehicleProfile(make="Test", model="Car"))
    sim = TrackSimulator("brno", CAR, "pro", laps=2, seed=1)
    s = analyze_session(sim.samples(), "brno", CAR, source=sim.name, driver="Pro", car_label="x")
    store.add_session(s)
    again = Store(tmp_path / "data.json")
    assert again.sessions[0].to_dict() == s.to_dict()
    assert again.best_session("brno").best.time_s == s.best.time_s
    assert again.best_session("spa") is None
