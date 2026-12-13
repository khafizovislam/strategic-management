"""Circuit layouts and the geometry builder.

Each circuit is a sequence of straights (metres) and corners (angle + radius),
driven clockwise from the start/finish line. The builder turns that into a
centre line sampled every metre, with curvature and the position of every
corner. Layouts are simplified from public track maps: corner order, direction
and character match the real circuits; exact radii and lengths are approximate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache


TRACK_WIDTH = 11.0  # metres of usable width the racing line can use

@dataclass(frozen=True)
class C:
    """A corner: + angle turns right, - turns left (degrees)."""

    name: str
    angle: float
    radius: float
    number: str = ""


@dataclass(frozen=True)
class TrackDef:
    id: str
    name: str
    short: str
    country: str
    length_m: int
    layout: tuple  # floats (straights) and C (corners)
    sectors: tuple[float, float]  # sector 1|2 and 2|3 boundaries as a fraction of the lap
    heading_deg: float = 0.0  # direction of travel at the start line (0 = east, 90 = north)
    note: str = ""


TRACKS: dict[str, TrackDef] = {t.id: t for t in [
    TrackDef(
        "nurburgring", "Nürburgring GP-Strecke", "Nürburgring", "Germany", 5148,
        (
            420.0,
            C("Yokohama-S", 105, 20, "1"), 60.0, C("Yokohama-S", -40, 45, "2"),
            150.0, C("Mercedes-Arena", 75, 40, "3"), 90.0, C("Mercedes-Arena", -110, 28, "4"),
            260.0, C("Valvoline-Kurve", -60, 70, "5"),
            180.0, C("Ford-Kurve", 75, 55, "6"),
            520.0, C("Dunlop-Kehre", 170, 24, "7"),
            380.0, C("Schumacher-S", -60, 120, "8"), 40.0, C("Schumacher-S", 25, 140, "9"),
            250.0, C("Kumho-Kurve", 75, 70, "10"),
            110.0, C("Bit-Kurve", -85, 38, "11"),
            420.0, C("ADAC-Kurve", 70, 95, "12"),
            330.0, C("NGK-Schikane", -65, 22, "13"), 30.0, C("NGK-Schikane", 70, 22, "14"),
            110.0, C("Coca-Cola-Kurve", 115, 35, "15"),
            300.0,
        ),
        (0.33, 0.68), heading_deg=180,
    ),
    TrackDef(
        "spa", "Circuit de Spa-Francorchamps", "Spa", "Belgium", 7004,
        (
            260.0,
            C("La Source", 165, 17, "1"),
            480.0, C("Eau Rouge", -35, 110, "2"), 20.0, C("Raidillon", 55, 140, "3"),
            30.0, C("Raidillon", -25, 200, "4"),
            620.0, C("Kemmel kink", 18, 600, ""), 380.0,
            C("Les Combes", 70, 40, "5"), 30.0, C("Les Combes", -75, 38, "6"),
            120.0, C("Malmedy", 90, 55, "7"),
            260.0, C("Bruxelles", 160, 28, "8"),
            110.0, C("Speaker's Corner", -80, 50, "9"),
            360.0, C("Pouhon", -85, 105, "10"), 60.0, C("Pouhon", -80, 115, "10"),
            230.0, C("Les Fagnes", 60, 60, "11"), 40.0, C("Les Fagnes", -40, 70, "12"),
            170.0, C("Campus", 85, 65, "13"),
            110.0, C("Stavelot", 60, 85, "14"), 40.0, C("Stavelot", 45, 90, "15"),
            420.0, C("Paul Frère", 22, 300, "16"),
            380.0, C("Blanchimont", -45, 330, "17"),
            480.0, C("Bus Stop", 70, 24, "18"), 25.0, C("Bus Stop", -75, 24, "19"),
            60.0,
        ),
        (0.27, 0.73), heading_deg=20,
    ),
    TrackDef(
        "brno", "Automotodrom Brno", "Brno", "Czech Republic", 5403,
        (
            560.0,
            C("Turn 1", 95, 70, "1"),
            118.0, C("Turn 2", -60, 90, "2"),
            131.0, C("Turn 3", 90, 30, "3"),
            160.0, C("Turn 4", -45, 120, "4"),
            83.0, C("Turn 5", 70, 60, "5"),
            140.0, C("Turn 6", 80, 22, "6"),
            511.0, C("Turn 7", -70, 140, "7"),
            146.0, C("Turn 8", -85, 75, "8"),
            199.0, C("Turn 9", 60, 50, "9"),
            230.0, C("Turn 10", 90, 19, "10"),
            205.0, C("Turn 11", -60, 85, "11"),
            169.0, C("Turn 12", 55, 160, "12"),
            451.0, C("Turn 13", 70, 90, "13"),
            232.0, C("Turn 14", 70, 45, "14"),
            500.0,
        ),
        (0.35, 0.70), heading_deg=90,
    ),
]}


@dataclass
class CornerInfo:
    index: int
    name: str
    number: str
    direction: str  # "right" / "left"
    angle: float
    radius: float
    start: float  # metres from the start line
    end: float
    apex: float
    zone_start: float = 0.0  # lap section that belongs to this corner (braking -> exit)
    zone_end: float = 0.0

    @property
    def label(self) -> str:
        if not self.number or self.name == f"Turn {self.number}":
            return self.name
        return f"T{self.number} · {self.name}"


@dataclass
class Geometry:
    track: TrackDef
    length: float
    xs: list[float]
    ys: list[float]
    curvature: list[float]  # signed 1/R per metre (+ right), centre line
    racing: list[float]  # curvature of the racing line, used for corner speeds
    corners: list[CornerInfo]
    sector_bounds: tuple[float, float]
    bbox: tuple[float, float, float, float] = field(default=(0, 0, 0, 0))

    def index(self, s: float) -> int:
        return int(s) % len(self.xs)

    def point(self, s: float) -> tuple[float, float]:
        i = self.index(s)
        return self.xs[i], self.ys[i]

    def corner_at(self, s: float) -> CornerInfo | None:
        for c in self.corners:
            if c.zone_start <= s < c.zone_end:
                return c
        return None


def _scaled_layout(t: TrackDef) -> list:
    """Scale the straights to the official lap length, then nudge their lengths
    (smallest relative change, same total) so the loop closes on itself."""
    corner_len = sum(abs(math.radians(x.angle)) * x.radius for x in t.layout if isinstance(x, C))
    straight_len = sum(x for x in t.layout if not isinstance(x, C))
    k = (t.length_m - corner_len) / straight_len
    layout = [x if isinstance(x, C) else x * k for x in t.layout]

    # walk the layout: gap vector and the heading of every straight
    heading = math.radians(-t.heading_deg)
    gx = gy = 0.0
    straights: list[tuple[int, float, float, float]] = []  # (index, length, ux, uy)
    for i, item in enumerate(layout):
        if isinstance(item, C):
            n = max(1, round(abs(math.radians(item.angle)) * item.radius))
            step = math.radians(item.angle) / n
            for _ in range(n):
                heading += step
                gx += math.cos(heading)
                gy += math.sin(heading)
        else:
            ux, uy = math.cos(heading), math.sin(heading)
            straights.append((i, item, ux, uy))
            gx += item * ux
            gy += item * uy

    # minimise sum((d_i / L_i)^2) subject to sum(d_i * u_i) = -gap and sum(d_i) = 0
    rows = [[ux for _, _, ux, _ in straights], [uy for _, _, _, uy in straights], [1.0] * len(straights)]
    w = [length ** 2 for _, length, _, _ in straights]
    m = [[sum(w[j] * rows[a][j] * rows[b][j] for j in range(len(w))) for b in range(3)] for a in range(3)]
    rhs = [-gx, -gy, 0.0]
    lam = _solve3(m, rhs)
    for j, (i, length, _, _) in enumerate(straights):
        d = w[j] * sum(lam[a] * rows[a][j] for a in range(3))
        layout[i] = max(length * 0.4, length + d)
    return layout


def _solve3(m: list[list[float]], r: list[float]) -> list[float]:
    def det(a):
        return (a[0][0] * (a[1][1] * a[2][2] - a[1][2] * a[2][1])
                - a[0][1] * (a[1][0] * a[2][2] - a[1][2] * a[2][0])
                + a[0][2] * (a[1][0] * a[2][1] - a[1][1] * a[2][0]))
    d = det(m)
    out = []
    for col in range(3):
        mc = [row[:] for row in m]
        for row in range(3):
            mc[row][col] = r[row]
        out.append(det(mc) / d)
    return out


@lru_cache(maxsize=None)
def geometry(track_id: str) -> Geometry:
    t = TRACKS[track_id]
    layout = _scaled_layout(t)
    # One sample per metre.
    curv: list[float] = []
    race: list[float] = []  # curvature of the racing line, which uses the full track width
    raw_corners: list[tuple[C, int, int]] = []
    for item in layout:
        if isinstance(item, C):
            n = max(1, round(abs(math.radians(item.angle)) * item.radius))
            k = math.radians(item.angle) / n  # heading change per metre (+ right)
            half = math.radians(min(abs(item.angle), 180)) / 2
            r_line = item.radius + TRACK_WIDTH / max(1 - math.cos(half), 0.05)
            raw_corners.append((item, len(curv), len(curv) + n))
            curv += [k] * n
            race += [k * item.radius / r_line] * n
        else:
            curv += [0.0] * max(1, round(item))
            race += [0.0] * max(1, round(item))
    n = len(curv)

    # Make the loop close: spread any heading error over the corners, then any
    # position error along the lap (keeps the drawing tidy, changes little).
    total_turn = sum(curv)
    target = 2 * math.pi
    corner_total = sum(abs(v) for v in curv)
    if corner_total:
        fix = (target - total_turn) / corner_total
        curv = [v + abs(v) * fix for v in curv]

    heading = math.radians(-t.heading_deg)  # screen coordinates: y grows downward
    x = y = 0.0
    xs, ys = [], []
    for k in curv:
        xs.append(x)
        ys.append(y)
        heading += k
        x += math.cos(heading)
        y += math.sin(heading)
    ex, ey = x - 0.0, y - 0.0
    xs = [xi - ex * i / n for i, xi in enumerate(xs)]
    ys = [yi - ey * i / n for i, yi in enumerate(ys)]

    # Group complexes (same name in a row, e.g. both parts of a chicane) into one corner,
    # and leave out flat-out kinks, which need no braking.
    groups: list[list[tuple[C, int, int]]] = []
    for item in raw_corners:
        c = item[0]
        if abs(c.angle) < 20 and c.radius > 400:
            continue
        if groups and groups[-1][-1][0].name == c.name and item[1] - groups[-1][-1][2] < 150:
            groups[-1].append(item)
        else:
            groups.append([item])
    corners = []
    for idx, grp in enumerate(groups):
        first, last = grp[0], grp[-1]
        nums = [g[0].number for g in grp if g[0].number]
        number = nums[0] if len(set(nums)) <= 1 else f"{nums[0]}–{nums[-1]}"
        tight = min(grp, key=lambda g: g[0].radius)
        corners.append(CornerInfo(
            idx, first[0].name, number or "", "right" if first[0].angle > 0 else "left",
            sum(abs(g[0].angle) for g in grp), tight[0].radius,
            float(first[1]), float(last[2]), (tight[1] + tight[2]) / 2,
        ))
    # Each corner owns the lap from halfway along the previous straight to halfway along the next.
    for i, c in enumerate(corners):
        prev_end = corners[i - 1].end - (n if i == 0 else 0)
        nxt_start = corners[(i + 1) % len(corners)].start + (n if i == len(corners) - 1 else 0)
        c.zone_start = max(0.0, (prev_end + c.start) / 2) if i else 0.0
        c.zone_end = min(float(n), (c.end + nxt_start) / 2) if i < len(corners) - 1 else float(n)
    for a, b in zip(corners, corners[1:]):
        b.zone_start = a.zone_end

    g = Geometry(t, float(n), xs, ys, [v for v in curv], race, corners,
                 (t.sectors[0] * n, t.sectors[1] * n))
    g.bbox = (min(xs), min(ys), max(xs), max(ys))
    return g


def closure_report(track_id: str) -> str:
    """Diagnostics used while tuning layouts: how far the raw layout is from closing."""
    t = TRACKS[track_id]
    layout = _scaled_layout(t)
    heading = math.radians(-t.heading_deg)
    x = y = 0.0
    turn = 0.0
    for item in layout:
        if isinstance(item, C):
            n = max(1, round(abs(math.radians(item.angle)) * item.radius))
            k = math.radians(item.angle) / n
            for _ in range(n):
                heading += k
                x += math.cos(heading)
                y += math.sin(heading)
            turn += item.angle
        else:
            for _ in range(max(1, round(item))):
                x += math.cos(heading)
                y += math.sin(heading)
    return f"{track_id}: net turn {turn:.0f}°, gap {math.hypot(x, y):.0f} m"
