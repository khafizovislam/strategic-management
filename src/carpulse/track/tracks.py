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
MIN_RADIUS = 14.0  # tightest corner radius a traced layout may have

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
    path: tuple = ()  # traced centre line (x, y), y down, from the start line in driving order
    marks: tuple = ()  # M(...) corners placed on the traced path


@dataclass(frozen=True)
class M:
    """A named corner on a traced path: one apex point, or several for an S / chicane."""

    name: str
    number: str
    apexes: tuple  # ((x, y), ...) in the trace's pixel coordinates


TRACKS: dict[str, TrackDef] = {t.id: t for t in [
    TrackDef(
        "nurburgring", "Nürburgring GP-Strecke", "Nürburgring", "Germany", 5148, (),
        (0.33, 0.68),
        # traced from the official GP-Strecke map
        path=(
            (532, 295), (470, 255), (415, 210), (398, 194), (380, 175), (369, 164), (373, 159),
            (382, 158), (400, 162), (420, 169), (433, 170), (440, 164), (445, 150), (444, 132),
            (440, 116), (432, 104), (422, 97), (411, 96), (403, 102), (400, 115), (400, 127),
            (395, 132), (350, 132), (310, 131), (260, 122), (230, 118), (216, 120), (208, 128),
            (203, 142), (197, 157), (191, 166), (183, 170), (174, 168), (164, 158), (148, 135),
            (125, 105), (100, 85), (70, 70), (40, 56), (22, 45), (18, 36), (22, 30), (31, 29),
            (45, 35), (75, 55), (110, 80), (132, 94), (145, 96), (165, 90), (185, 84),
            (210, 85), (250, 90), (300, 97), (330, 103), (345, 106), (352, 101), (358, 86),
            (365, 62), (373, 47), (382, 41), (392, 41), (405, 46), (450, 75), (500, 102),
            (518, 115), (528, 130), (545, 165), (565, 210), (582, 248), (590, 260), (597, 258),
            (604, 257), (610, 263), (625, 295), (638, 323), (642, 340), (637, 350), (628, 352),
            (612, 346), (575, 320),
        ),
        marks=(
            M("Yokohama-S", "1–2", ((370, 163), (437, 168))),
            M("Mercedes-Arena", "3–4", ((415, 96), (399, 128))),
            M("Valvoline-Kurve", "5", ((214, 121),)),
            M("Ford-Kurve", "6", ((183, 170),)),
            M("Dunlop-Kehre", "7", ((21, 33),)),
            M("Schumacher-S", "8–9", ((144, 96), (185, 84))),
            M("Kumho-Kurve", "10", ((350, 104),)),
            M("Warsteiner-Kurve", "11", ((385, 41),)),
            M("ADVAN-Bogen", "12", ((518, 115),)),
            M("NGK-Schikane", "13–14", ((591, 260), (605, 257))),
            M("Coca-Cola-Kurve", "15", ((636, 350),)),
        ),
    ),
    TrackDef(
        "spa", "Circuit de Spa-Francorchamps", "Spa", "Belgium", 7004, (),
        (0.27, 0.73),
        # traced from the official circuit map
        path=(
            (265, 635), (200, 673), (120, 720), (50, 760), (22, 777), (9, 782), (10, 768),
            (25, 730), (45, 690), (75, 630), (110, 580), (150, 540), (205, 490), (250, 440),
            (275, 395), (300, 368), (340, 352), (380, 343), (440, 300), (500, 255), (550, 217),
            (610, 190), (700, 160), (800, 120), (900, 82), (1000, 42), (1050, 22), (1080, 20),
            (1100, 32), (1120, 50), (1145, 57), (1175, 47), (1210, 37), (1240, 45), (1265, 75),
            (1300, 118), (1345, 170), (1385, 205), (1395, 225), (1388, 243), (1368, 250),
            (1347, 237), (1320, 210), (1290, 178), (1268, 162), (1248, 160), (1225, 168),
            (1150, 195), (1050, 228), (960, 252), (920, 265), (900, 285), (895, 320), (898, 360),
            (912, 405), (940, 435), (985, 457), (1060, 478), (1150, 505), (1195, 520),
            (1212, 540), (1213, 570), (1203, 610), (1203, 640), (1220, 665), (1280, 695),
            (1340, 725), (1360, 752), (1350, 782), (1325, 820), (1300, 852), (1260, 866),
            (1200, 858), (1120, 815), (1060, 768), (1000, 690), (950, 615), (910, 575),
            (860, 552), (780, 525), (715, 512), (670, 520), (610, 548), (550, 578), (470, 602),
            (400, 617), (365, 625), (352, 615), (350, 595), (345, 578), (335, 572), (318, 585),
            (292, 607),
        ),
        marks=(
            M("La Source", "1", ((9, 780),)),
            M("Eau Rouge – Raidillon", "3–5", ((250, 440), (285, 378), (345, 350))),
            M("Les Combes", "7–9", ((1083, 20), (1135, 55), (1215, 38))),
            M("Bruxelles", "10", ((1392, 232),)),
            M("Turn 11", "11", ((1250, 160),)),
            M("Pouhon", "12", ((903, 283), (928, 428))),
            M("Les Fagnes", "13", ((1207, 528),)),
            M("Campus", "14", ((1203, 625),)),
            M("Stavelot", "15", ((1360, 752),)),
            M("Courbe Paul Frère", "16", ((1290, 858),)),
            M("Blanchimont", "17", ((935, 600),)),
            M("Bus Stop", "19–20", ((360, 624), (338, 573))),
        ),
    ),
    TrackDef(
        "brno", "Automotodrom Brno", "Brno", "Czech Republic", 5403, (),
        (0.35, 0.70),
        # traced from the official circuit map
        path=(
            (198, 248), (150, 226), (100, 205), (85, 198), (76, 188), (73, 175), (75, 160),
            (82, 150), (95, 146), (106, 147), (118, 152), (132, 158), (145, 159), (200, 157),
            (250, 155), (288, 152), (298, 147), (302, 138), (301, 125), (298, 112), (293, 98),
            (291, 87), (294, 81), (302, 78), (350, 66), (400, 56), (425, 50), (436, 50),
            (444, 56), (447, 66), (445, 82), (442, 98), (436, 104), (420, 106), (405, 106),
            (396, 111), (392, 122), (397, 132), (410, 140), (430, 150), (447, 160), (455, 164),
            (462, 159), (467, 147), (472, 136), (481, 130), (492, 132), (505, 150), (530, 192),
            (555, 232), (578, 255), (585, 265), (582, 278), (572, 285), (558, 283), (530, 268),
            (500, 249), (490, 247), (482, 253), (477, 266), (470, 276), (460, 279), (448, 276),
            (420, 265), (370, 246), (320, 229), (310, 227), (302, 234), (296, 250), (290, 264),
            (281, 273), (265, 276), (248, 271), (225, 261),
        ),
        marks=(
            M("Turn 1", "1", ((74, 172),)),
            M("Turn 2", "2", ((128, 156),)),
            M("Turn 3", "3", ((301, 140),)),
            M("Turn 4", "4", ((292, 85),)),
            M("Turn 5", "5", ((442, 54),)),
            M("Turn 6", "6", ((440, 102),)),
            M("Turn 7", "7", ((393, 120),)),
            M("Turn 8", "8", ((456, 163),)),
            M("Turn 9", "9", ((483, 130),)),
            M("Turn 10", "10", ((583, 274),)),
            M("Turn 11", "11", ((488, 248),)),
            M("Turn 12", "12", ((466, 278),)),
            M("Turn 13", "13", ((308, 228),)),
            M("Turn 14", "14", ((283, 272),)),
        ),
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
    return _from_path(t) if t.path else _from_layout(t)


def _from_layout(t: TrackDef) -> Geometry:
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
    return _finish(t, xs, ys, curv, race, corners)


def _finish(t: TrackDef, xs, ys, curv, race, corners) -> Geometry:
    n = len(xs)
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


def _spline(points: list[tuple[float, float]], per_seg: int = 24) -> list[tuple[float, float]]:
    """Closed centripetal Catmull-Rom spline through the traced points."""
    n = len(points)
    out = []
    for i in range(n):
        p0, p1, p2, p3 = (points[(i + k) % n] for k in (-1, 0, 1, 2))

        def tj(ti, a, b):
            return ti + max(math.dist(a, b), 1e-6) ** 0.5

        t0 = 0.0
        t1 = tj(t0, p0, p1)
        t2 = tj(t1, p1, p2)
        t3 = tj(t2, p2, p3)
        for k in range(per_seg):
            u = t1 + (t2 - t1) * k / per_seg
            pt = []
            for d in range(2):
                a1 = ((t1 - u) * p0[d] + (u - t0) * p1[d]) / (t1 - t0)
                a2 = ((t2 - u) * p1[d] + (u - t1) * p2[d]) / (t2 - t1)
                a3 = ((t3 - u) * p2[d] + (u - t2) * p3[d]) / (t3 - t2)
                b1 = ((t2 - u) * a1 + (u - t0) * a2) / (t2 - t0)
                b2 = ((t3 - u) * a2 + (u - t1) * a3) / (t3 - t1)
                pt.append(((t2 - u) * b1 + (u - t1) * b2) / (t2 - t1))
            out.append((pt[0], pt[1]))
    return out


def _smooth(vals: list[float], half: int, passes: int = 2) -> list[float]:
    n = len(vals)
    for _ in range(passes):
        acc = [0.0]
        for v in vals + vals[:2 * half + 1]:
            acc.append(acc[-1] + v)
        # circular moving average centred on each sample
        vals = [(acc[i + 2 * half + 1] - acc[i]) / (2 * half + 1) for i in range(n)]
        vals = vals[-half:] + vals[:-half]
    return vals


def _limit(curv: list[float], kmax: float) -> list[float]:
    """Cap curvature at kmax, spreading the excess to the neighbours so the corner
    keeps its total angle (it just gets a little longer)."""
    k = curv[:]
    n = len(k)
    for _ in range(2000):
        over = [i for i in range(n) if abs(k[i]) > kmax * 1.0001]
        if not over:
            break
        for i in over:
            sign = 1 if k[i] > 0 else -1
            excess = k[i] - sign * kmax
            k[i] = sign * kmax
            k[i - 1] += excess / 2
            k[(i + 1) % n] += excess / 2
    return k


def _from_path(t: TrackDef) -> Geometry:
    """Geometry from a traced centre line. The drawing follows the trace; the physics uses
    its smoothed curvature (anything tighter than MIN_RADIUS is a tracing artefact)."""
    dense = _spline(list(t.path))
    seg = [math.dist(dense[i], dense[(i + 1) % len(dense)]) for i in range(len(dense))]
    scale = t.length_m / sum(seg)
    n = int(t.length_m)
    xs, ys = [], []
    j, run = 0, 0.0  # walk the dense polyline, one sample per metre
    for i in range(n):
        target = i / scale
        while run + seg[j] < target:
            run += seg[j]
            j += 1
        f = (target - run) / seg[j]
        a, b = dense[j], dense[(j + 1) % len(dense)]
        xs.append((a[0] + (b[0] - a[0]) * f) * scale)
        ys.append((a[1] + (b[1] - a[1]) * f) * scale)

    heading = [math.atan2(ys[(i + 1) % n] - ys[i], xs[(i + 1) % n] - xs[i]) for i in range(n)]
    raw = [(heading[(i + 1) % n] - heading[i] + math.pi) % (2 * math.pi) - math.pi for i in range(n)]
    curv = _smooth(raw, 4)
    curv = _limit(curv, 1 / MIN_RADIUS)

    def nearest(x: float, y: float) -> int:
        x, y = x * scale, y * scale
        return min(range(n), key=lambda i: (xs[i] - x) ** 2 + (ys[i] - y) ** 2)

    def extent(a: int) -> tuple[int, int]:
        sign = 1 if curv[a] > 0 else -1
        thr = abs(curv[a]) * 0.4
        lo = a
        while a - lo < 120 and sign * curv[(lo - 1) % n] > thr:
            lo -= 1
        hi = a
        while hi - a < 120 and sign * curv[(hi + 1) % n] > thr:
            hi += 1
        return lo, hi

    race = [v * 0.5 for v in curv]  # gentle unmarked bends: the line straightens them
    corners: list[CornerInfo] = []
    for idx, mk in enumerate(t.marks):
        parts = []
        for x, y in mk.apexes:
            a = nearest(x, y)
            # snap to the curvature peak close to the traced apex
            a = max(range(a - 25, a + 26), key=lambda i: abs(curv[i % n])) % n
            lo, hi = extent(a)
            radius = 1 / abs(curv[a])
            theta = sum(curv[i % n] for i in range(lo, hi + 1))
            half = min(abs(theta), math.pi) / 2
            r_line = radius + TRACK_WIDTH / max(1 - math.cos(half), 0.05)
            for i in range(lo, hi + 1):
                race[i % n] = curv[i % n] * radius / r_line
            parts.append((a, lo, hi, radius, theta))
        tight = min(parts, key=lambda p: p[3])
        corners.append(CornerInfo(
            idx, mk.name, mk.number, "right" if parts[0][4] > 0 else "left",
            round(sum(abs(math.degrees(p[4])) for p in parts)), float(round(tight[3])),
            float(min(p[1] for p in parts)), float(max(p[2] for p in parts)), float(tight[0]),
        ))
    return _finish(t, xs, ys, curv, race, corners)


def closure_report(track_id: str) -> str:
    """Diagnostics used while tuning layouts: how far the raw layout is from closing."""
    t = TRACKS[track_id]
    if t.path:
        g = geometry(track_id)
        return f"{track_id}: traced, net turn {math.degrees(sum(g.curvature)):.0f}°"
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
