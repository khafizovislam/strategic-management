"""Turns a recorded track session into laps, sectors, corner stats and advice.

Works only from samples (speed, throttle, position along the lap), so the same
code will analyse a real OBD + GPS session later.
"""

from __future__ import annotations

import bisect
import statistics as st
import uuid
from datetime import datetime

from .models import (TRACE_STEP, CornerStat, CornerSummary, LapResult, TrackSample,
                     TrackSession)
from .physics import Car, speed_profile, throttle_from_accel
from .tracks import CornerInfo, Geometry, geometry

G = 9.81


class Trace:
    """One lap as parallel arrays, distance-ordered, with interpolation helpers."""

    def __init__(self, s: list[float], t: list[float], v: list[float], thr: list[float]):
        self.s, self.t, self.v, self.thr = s, t, v, thr  # v in km/h

    def _interp(self, arr: list[float], s: float) -> float:
        i = bisect.bisect_left(self.s, s)
        if i <= 0:
            return arr[0]
        if i >= len(self.s):
            return arr[-1]
        s0, s1 = self.s[i - 1], self.s[i]
        k = (s - s0) / (s1 - s0) if s1 > s0 else 0
        return arr[i - 1] + (arr[i] - arr[i - 1]) * k

    def time_at(self, s: float) -> float:
        return self._interp(self.t, s)

    def speed_at(self, s: float) -> float:
        return self._interp(self.v, s)


# ------------------------------------------------------------------ laps
def split_laps(samples: list[TrackSample], length: float) -> list[Trace]:
    """Cut the session at every start/finish crossing; keep only complete laps."""
    laps: list[list[TrackSample]] = [[]]
    for prev, cur in zip([None] + samples[:-1], samples):
        if prev is not None and cur.s < prev.s - length / 2:
            laps.append([])
        laps[-1].append(cur)
    traces = []
    for idx, lap in enumerate(laps):
        if len(lap) < 20 or lap[0].s > 50 or lap[-1].s < length - 60:
            continue  # out-lap or unfinished lap
        s = [x.s for x in lap]
        t = [x.t for x in lap]
        v = [x.speed_kmh for x in lap]
        thr = [x.throttle_pct for x in lap]
        # extend both ends to the exact line using the current speed
        if s[0] > 0:
            t.insert(0, t[0] - s[0] / max(v[0] / 3.6, 1))
            s.insert(0, 0.0); v.insert(0, v[0]); thr.insert(0, thr[0])
        if s[-1] < length:
            t.append(t[-1] + (length - s[-1]) / max(v[-1] / 3.6, 1))
            s.append(length); v.append(v[-1]); thr.append(thr[-1])
        traces.append(Trace(s, t, v, thr))
    return traces


def ideal_trace(geo: Geometry, car: Car) -> Trace:
    v = speed_profile(geo, car)
    n = len(v)
    s, t, kmh, thr = [], [], [], []
    clock = 0.0
    for i in range(n + 1):
        vi = v[i % n]
        s.append(float(i)); t.append(clock); kmh.append(vi * 3.6)
        nxt = v[(i + 1) % n]
        thr.append(throttle_from_accel((nxt * nxt - vi * vi) / 2))
        clock += 2 / (vi + nxt)
    return Trace(s, t, kmh, thr)


# --------------------------------------------------------------- corners
def corner_stat(tr: Trace, c: CornerInfo, geo: Geometry) -> CornerStat:
    idx = [i for i, s in enumerate(tr.s) if c.zone_start <= s <= c.zone_end]
    if len(idx) < 3:
        idx = list(range(len(tr.s)))
    s = [tr.s[i] for i in idx]
    t = [tr.t[i] for i in idx]
    v = [tr.v[i] for i in idx]
    thr = [tr.thr[i] for i in idx]

    # apex: slowest point around the corner itself
    near = [j for j, x in enumerate(s) if c.start - 30 <= x <= c.end + 30] or list(range(len(s)))
    apex_j = min(near, key=lambda j: v[j])
    v_min = v[apex_j]

    # longitudinal acceleration (g) between samples
    acc = [0.0] + [((v[j] - v[j - 1]) / 3.6) / max(t[j] - t[j - 1], 1e-3) / G for j in range(1, len(v))]

    # braking point: the fastest moment between the start of this section and the apex
    brake_j = max(range(apex_j + 1), key=lambda k: v[k])
    dropped = v[brake_j] - v_min
    # slowing down well inside a long complex (e.g. a lift over Raidillon) is not a braking point
    braking = dropped > 6 and s[brake_j] < c.start + 30
    brake_before = round(c.start - s[brake_j]) if braking else None
    entry = v[brake_j] if braking else v[0]
    max_brake = max(0.0, -min(acc[brake_j:apex_j + 1] or [0.0])) if braking else 0.0

    # full throttle after the apex
    fta = None
    for k in range(apex_j, len(s)):
        if thr[k] >= 95:
            fta = round(max(0.0, s[k] - s[apex_j]))
            break

    # lateral g from speed and racing-line curvature
    lat = 0.0
    for k in range(len(s)):
        if c.start <= s[k] <= c.end:
            ms = v[k] / 3.6
            lat = max(lat, ms * ms * abs(geo.racing[int(s[k]) % len(geo.racing)]) / G)

    return CornerStat(
        corner=c.index,
        section_s=round(tr.time_at(c.zone_end) - tr.time_at(c.zone_start), 3),
        brake_before_m=brake_before,
        entry_kmh=round(entry, 1),
        min_kmh=round(v_min, 1),
        exit_kmh=round(tr.speed_at(min(c.end + 20, c.zone_end)), 1),
        full_throttle_after_m=fta,
        max_brake_g=round(max_brake, 2),
        max_lat_g=round(lat, 2),
    )


def advice_for(best: CornerStat, ideal: CornerStat, spread: float, lost: float) -> list[str]:
    tips = []
    if ideal.min_kmh - best.min_kmh > 4:
        tips.append(f"Carry more speed through the apex: {best.min_kmh:.0f} km/h now, "
                    f"the car can do about {ideal.min_kmh:.0f} km/h.")
    if best.brake_before_m is not None and ideal.brake_before_m is not None:
        later = best.brake_before_m - ideal.brake_before_m
        if later > 10:
            step = max(5, int(round(later / 2 / 5)) * 5)
            tips.append(f"You brake {best.brake_before_m:.0f} m before turn-in; the car could brake at "
                        f"{ideal.brake_before_m:.0f} m. Try braking about {step} m later and build from there.")
    if best.full_throttle_after_m is not None and ideal.full_throttle_after_m is not None:
        late = best.full_throttle_after_m - ideal.full_throttle_after_m
        if late > 20:
            possible = ("the car could go flat right at the apex" if ideal.full_throttle_after_m < 5
                        else f"{ideal.full_throttle_after_m:.0f} m is possible")
            tips.append(f"Full throttle came {best.full_throttle_after_m:.0f} m after the apex ({possible}). "
                        "Unwind the steering and commit earlier.")
    if ideal.exit_kmh - best.exit_kmh > 6:
        tips.append(f"Exit speed is {ideal.exit_kmh - best.exit_kmh:.0f} km/h below the car's limit, "
                    "which costs time all along the next straight.")
    if spread > 0.4:
        tips.append(f"Your laps varied by {spread:.1f} s here. Pick a fixed braking marker and repeat it.")
    if not tips:
        tips.append("Close to the car's limit here. Keep it consistent." if lost < 0.2
                    else "Small gains everywhere: smoother inputs will add up.")
    return tips


# --------------------------------------------------------------- session
def analyze_session(samples: list[TrackSample], track_id: str, car: Car, *, source: str,
                    driver: str, car_label: str) -> TrackSession:
    geo = geometry(track_id)
    L = geo.length
    traces = split_laps(samples, L)
    if not traces:
        raise ValueError("No complete lap was recorded.")
    ideal = ideal_trace(geo, car)

    laps: list[LapResult] = []
    for n, tr in enumerate(traces, start=1):
        t0 = tr.time_at(0)
        b1, b2 = geo.sector_bounds
        sectors = [tr.time_at(b1) - t0, tr.time_at(b2) - tr.time_at(b1), tr.time_at(L) - tr.time_at(b2)]
        lap_time = tr.time_at(L) - t0
        laps.append(LapResult(
            number=n, time_s=round(lap_time, 3), sectors=[round(x, 3) for x in sectors],
            top_kmh=round(max(tr.v), 1), avg_kmh=round(L / lap_time * 3.6, 1),
            corners=[corner_stat(tr, c, geo) for c in geo.corners],
            trace=[round(tr.speed_at(d), 1) for d in range(0, int(L), TRACE_STEP)],
        ))
    best_i = min(range(len(laps)), key=lambda i: laps[i].time_s)
    ideal_stats = [corner_stat(ideal, c, geo) for c in geo.corners]
    ideal_lap = ideal.time_at(L)

    summaries: list[CornerSummary] = []
    for c in geo.corners:
        stats = [lap.corners[c.index] for lap in laps]
        best = min(stats, key=lambda x: x.section_s)
        spread = max(x.section_s for x in stats) - best.section_s
        lost = max(0.0, best.section_s - ideal_stats[c.index].section_s)
        summaries.append(CornerSummary(
            corner=c.index, label=c.label, direction=c.direction, best=best,
            ideal=ideal_stats[c.index], lost_s=round(lost, 3), spread_s=round(spread, 3),
            advice=advice_for(best, ideal_stats[c.index], spread, lost),
        ))

    theoretical = sum(min(lap.corners[c.index].section_s for lap in laps) for c in geo.corners)
    coolant_max = max(x.coolant_c for x in samples)
    session = TrackSession(
        id=uuid.uuid4().hex[:12],
        created_at=datetime.now().isoformat(timespec="seconds"),
        track_id=track_id, source=source, driver=driver, car=car_label,
        laps=laps, best_lap=best_i,
        ideal_lap_s=round(ideal_lap, 3), theoretical_best_s=round(theoretical, 3),
        top_kmh=max(lap.top_kmh for lap in laps),
        max_lat_g=max(x.max_lat_g for lap in laps for x in lap.corners),
        max_brake_g=max(x.max_brake_g for lap in laps for x in lap.corners),
        coolant_max_c=coolant_max, corners=summaries,
        ideal_trace=[round(ideal.speed_at(d), 1) for d in range(0, int(L), TRACE_STEP)],
    )
    session.tips = session_tips(session)
    return session


def session_tips(sess: TrackSession) -> list[str]:
    tips = []
    worst = sorted(sess.corners, key=lambda c: c.lost_s, reverse=True)[:3]
    if worst and worst[0].lost_s > 0.1:
        tips.append("Biggest time gains: " + ", ".join(f"{c.label} ({c.lost_s:.2f} s)" for c in worst) + ".")
    gap = sess.best.time_s - sess.theoretical_best_s
    if gap > 0.2:
        tips.append(f"Putting your best corners together would give {fmt_lap(sess.theoretical_best_s)}, "
                    f"{gap:.2f} s quicker than your best lap.")
    if len(sess.laps) >= 3:
        spread = st.pstdev(lap.time_s for lap in sess.laps)
        if spread > 1.0:
            tips.append(f"Lap times varied by ±{spread:.1f} s. Consistency first, then speed.")
    if sess.coolant_max_c > 105:
        tips.append(f"Coolant reached {sess.coolant_max_c:.0f} °C. Do a cool-down lap and check the cooling system.")
    return tips


def fmt_lap(seconds: float) -> str:
    m, s = divmod(seconds, 60)
    return f"{int(m)}:{s:06.3f}"


def fmt_delta(seconds: float) -> str:
    return f"{'+' if seconds >= 0 else '−'}{abs(seconds):.2f}"
