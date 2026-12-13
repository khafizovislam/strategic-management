"""Point-mass lap model: the fastest speed the car can carry at every metre.

Classic forward/backward pass: accelerate as hard as power and grip allow,
then work backwards from every corner so the car brakes in time. Grip is
shared between cornering and accelerating/braking (friction circle).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .tracks import Geometry

G = 9.81
RHO = 1.2  # air density, kg/m³


@dataclass(frozen=True)
class Car:
    power_kw: float = 110.0
    mass_kg: float = 1350.0
    mu: float = 1.05  # tyre grip (road-legal performance tyres)
    brake_mu: float = 1.0
    cda: float = 0.68  # drag area, m²
    crr: float = 0.013
    drive_share: float = 0.58  # share of weight on the driven wheels (traction limit)
    eta: float = 0.85  # drivetrain efficiency
    vmax_kmh: float = 250.0
    gear_rpm_per_kmh: tuple[float, ...] = (118, 76, 55, 43, 35, 29)
    redline: float = 6800

    @classmethod
    def from_profile(cls, power_hp: float, weight_kg: float) -> "Car":
        return cls(power_kw=power_hp * 0.7355, mass_kg=weight_kg + 80)  # + driver

    def gear_for(self, kmh: float) -> int:
        for i, r in enumerate(self.gear_rpm_per_kmh):
            if kmh * r <= self.redline * 0.96:
                return i + 1
        return len(self.gear_rpm_per_kmh)

    def rpm(self, kmh: float, gear: int) -> float:
        return max(900.0, kmh * self.gear_rpm_per_kmh[gear - 1])


@dataclass
class Limits:
    """Per-metre multipliers a driver applies on top of the car's limit."""

    corner: list[float] = field(default_factory=list)  # fraction of max cornering speed
    brake: list[float] = field(default_factory=list)  # fraction of max braking
    accel: list[float] = field(default_factory=list)  # fraction of max acceleration


def _accel(car: Car, v: float, lat: float) -> float:
    grip = car.mu * G
    circle = math.sqrt(max(0.0, 1 - (lat / grip) ** 2))
    traction = car.drive_share * grip * circle
    power = car.power_kw * 1000 * car.eta / max(v, 1.0) / car.mass_kg
    drag = (0.5 * RHO * car.cda * v * v) / car.mass_kg + car.crr * G
    return min(power, traction) - drag


def _brake(car: Car, v: float, lat: float) -> float:
    grip = car.brake_mu * G
    circle = math.sqrt(max(0.0, 1 - (lat / (car.mu * G)) ** 2))
    drag = (0.5 * RHO * car.cda * v * v) / car.mass_kg + car.crr * G
    return grip * circle + drag


def speed_profile(geo: Geometry, car: Car, limits: Limits | None = None) -> list[float]:
    """Speed in m/s at every metre of the lap (a flying lap: start speed = end speed)."""
    n = len(geo.curvature)
    vmax = car.vmax_kmh / 3.6
    # smooth curvature a little so corner entries are not knife-edged
    k = geo.racing
    w = 6
    ks = [sum(abs(k[(i + j) % n]) for j in range(-w, w + 1)) / (2 * w + 1) for i in range(n)]
    cap = []
    for i in range(n):
        c = math.sqrt(car.mu * G / ks[i]) if ks[i] > 1e-6 else vmax
        if limits:
            c *= limits.corner[i]
        cap.append(min(c, vmax))

    # run three laps so the start of the lap knows how fast the end was
    big = cap * 3
    kk = ks * 3
    acc_f = (limits.accel * 3) if limits else [1.0] * (3 * n)
    brk_f = (limits.brake * 3) if limits else [1.0] * (3 * n)
    v = big[:]
    v[0] = min(v[0], 20.0)
    for i in range(1, len(v)):
        prev = v[i - 1]
        a = _accel(car, prev, prev * prev * kk[i - 1]) * acc_f[i - 1]
        v[i] = min(big[i], math.sqrt(max(0.0, prev * prev + 2 * max(a, -2.0))))
    for i in range(len(v) - 2, -1, -1):
        nxt = v[i + 1]
        b = _brake(car, nxt, nxt * nxt * kk[i + 1]) * brk_f[i + 1]
        v[i] = min(v[i], math.sqrt(nxt * nxt + 2 * b))
    return v[n:2 * n]


def lap_time(v: list[float]) -> float:
    n = len(v)
    return sum(2 / (v[i] + v[(i + 1) % n]) for i in range(n))


def throttle_from_accel(a: float, holding_back: bool = False) -> float:
    """Estimated throttle (%) from longitudinal acceleration (m/s²).

    Any real acceleration means the driver is on the power; `holding_back` marks
    a driver who is accelerating but not yet committed to full throttle.
    """
    if a > 0.25:
        return 55.0 if holding_back else 100.0
    if a < -1.0:
        return 0.0
    return 25.0
