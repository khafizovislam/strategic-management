"""Simulated track session: a virtual driver lapping a circuit in your car.

The driver brakes a little early, carries a little less speed than the car
could and waits a moment before full throttle, by an amount that depends on
skill. Each driver also has a few corners they consistently get wrong, and
improves slightly lap by lap, so the analysis has something real to find.
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import AsyncIterator

from .models import TrackSample
from .physics import Car, Limits, speed_profile, throttle_from_accel
from .tracks import Geometry, geometry


@dataclass(frozen=True)
class Skill:
    id: str
    name: str
    description: str
    corner: tuple[float, float]  # range of cornering-speed fraction
    brake: tuple[float, float]  # range of braking-force fraction (lower = brakes earlier)
    throttle_delay_m: tuple[float, float]  # metres after the apex before full throttle
    weak_corners: int  # corners this driver is consistently worse at


SKILLS: dict[str, Skill] = {s.id: s for s in [
    Skill("novice", "Novice", "First track days: brakes early, cautious in corners.",
          (0.80, 0.88), (0.50, 0.68), (50, 110), 4),
    Skill("club", "Club racer", "Confident, a few corners still need work.",
          (0.89, 0.95), (0.72, 0.88), (15, 45), 3),
    Skill("pro", "Pro", "Close to the limit almost everywhere.",
          (0.955, 0.99), (0.88, 0.97), (0, 15), 2),
]}

SAMPLE_HZ = 10


class TrackSimulator:
    def __init__(self, track_id: str, car: Car, skill_id: str = "club", laps: int = 3,
                 speedup: float = 10.0, seed: int | None = None):
        self.geo: Geometry = geometry(track_id)
        self.car = car
        self.skill = SKILLS[skill_id]
        self.laps = laps
        self.speedup = speedup
        self.rng = random.Random(seed)
        self.name = f"Simulation · {self.skill.name}"
        # weak spots are corners that need braking: that's where drivers lose time
        ideal = speed_profile(self.geo, car)
        braking = [c.index for c in self.geo.corners
                   if max(ideal[int(c.zone_start):int(c.apex) + 1]) - ideal[int(c.apex)] > 15 / 3.6]
        self.weak = set(self.rng.sample(braking, min(self.skill.weak_corners, len(braking))))

    # ------------------------------------------------------------------ driver
    def _lap_limits(self, lap: int) -> Limits:
        g, sk, rng = self.geo, self.skill, self.rng
        n = len(g.curvature)
        corner = [1.0] * n
        brake = [1.0] * n
        accel = [1.0] * n
        learn = min(lap, 4) * 0.25  # gets a little better every lap
        for c in g.corners:
            lo, hi = sk.corner
            weak = c.index in self.weak
            f = rng.uniform(lo, hi) + learn * 0.01 - (0.035 if weak else 0)
            b = rng.uniform(*sk.brake) + learn * 0.015 - (0.08 if weak else 0)
            d = rng.uniform(*sk.throttle_delay_m) * (1.6 if weak else 1) * (1 - learn * 0.15)
            f, b = min(f, 0.995), min(b, 0.985)
            for i in range(int(c.zone_start), int(c.end)):
                brake[i] = b
            for i in range(int(c.start), int(c.end)):
                corner[i] = f
            apex = int(c.apex)
            for i in range(apex, min(n, apex + int(c.end - c.apex + d))):
                accel[i] = 0.35 if i < apex + d else 1.0
        return Limits(corner, brake, accel)

    # ------------------------------------------------------------------ output
    def samples(self) -> list[TrackSample]:
        """Generate the whole session at once (tests use this directly)."""
        g, car = self.geo, self.car
        n = len(g.curvature)
        out: list[TrackSample] = []
        t = 0.0
        next_tick = 0.0
        coolant = 86.0 + self.rng.uniform(-1, 1)
        for lap in range(self.laps):
            limits = self._lap_limits(lap)
            v = speed_profile(g, car, limits)
            for i in range(n):
                vi, vj = v[i], v[(i + 1) % n]
                dt = 2 / (vi + vj)
                while next_tick <= t + dt:
                    frac = (next_tick - t) / dt
                    s = i + frac
                    kmh = (vi + (vj - vi) * frac) * 3.6
                    accel = (vj * vj - vi * vi) / 2  # m/s² over this metre
                    throttle = throttle_from_accel(accel, holding_back=limits.accel[i] < 1)
                    if 0 < throttle < 100:
                        throttle += self.rng.uniform(-6, 6)
                    gear = car.gear_for(kmh)
                    coolant += (0.0025 * throttle / 100) - 0.0012 * (coolant - 92) / 10
                    out.append(TrackSample(
                        t=round(next_tick, 2), s=round(s, 1),
                        x=g.xs[i], y=g.ys[i], speed_kmh=round(kmh, 1),
                        rpm=round(car.rpm(kmh, gear)), gear=gear,
                        throttle_pct=round(min(100.0, max(0.0, throttle)), 0),
                        coolant_c=round(coolant, 1), voltage=round(14.1 + self.rng.gauss(0, 0.05), 2),
                    ))
                    next_tick += 1 / SAMPLE_HZ
                t += dt
        return out

    async def stream(self) -> AsyncIterator[TrackSample]:
        """Yield samples at `speedup` times real time."""
        start = time.monotonic()
        for s in self.samples():
            if self.speedup:
                ahead = s.t / self.speedup - (time.monotonic() - start)
                if ahead > 0:
                    await asyncio.sleep(ahead)
                elif int(s.t * SAMPLE_HZ) % 50 == 0:
                    await asyncio.sleep(0)  # keep the UI responsive at very high speed-ups
            yield s
