"""Data for track sessions: raw samples in, laps / corners / session out."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime


@dataclass
class TrackSample:
    """One 10 Hz reading: OBD (speed, rpm, throttle, temps) + phone GPS (position)."""

    t: float  # seconds since the session started
    s: float  # metres from the start/finish line (from GPS map-matching)
    x: float
    y: float
    speed_kmh: float
    rpm: float
    gear: int
    throttle_pct: float
    coolant_c: float
    voltage: float


@dataclass
class CornerStat:
    corner: int  # index into the track's corner list
    section_s: float  # time through the corner's section of the lap
    brake_before_m: float | None  # braking point, metres before turn-in (None: no braking)
    entry_kmh: float  # speed when braking started (or entering the section)
    min_kmh: float  # apex speed
    exit_kmh: float  # speed leaving the corner
    full_throttle_after_m: float | None  # metres after the apex until full throttle
    max_brake_g: float
    max_lat_g: float


@dataclass
class LapResult:
    number: int
    time_s: float
    sectors: list[float]
    top_kmh: float
    avg_kmh: float
    corners: list[CornerStat]
    trace: list[float]  # speed (km/h) every TRACE_STEP metres


@dataclass
class CornerSummary:
    corner: int
    label: str
    direction: str
    best: CornerStat  # from the lap with the fastest section here
    ideal: CornerStat  # what the car could do at its limit
    lost_s: float  # time lost on the best lap vs ideal
    spread_s: float  # best-to-worst section time across laps (consistency)
    advice: list[str]


@dataclass
class TrackSession:
    id: str
    created_at: str
    track_id: str
    source: str
    driver: str
    car: str  # "150 hp · 1300 kg"
    laps: list[LapResult]
    best_lap: int  # index into laps
    ideal_lap_s: float
    theoretical_best_s: float  # sum of your best sections
    top_kmh: float
    max_lat_g: float
    max_brake_g: float
    coolant_max_c: float
    corners: list[CornerSummary]
    ideal_trace: list[float]
    tips: list[str] = field(default_factory=list)

    @property
    def created(self) -> datetime:
        return datetime.fromisoformat(self.created_at)

    @property
    def best(self) -> LapResult:
        return self.laps[self.best_lap]

    @property
    def pace_pct(self) -> float:
        """How close the best lap is to the car's theoretical limit."""
        return 100 * self.ideal_lap_s / self.best.time_s

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "TrackSession":
        d = dict(d)
        d["laps"] = [LapResult(**{**lap, "corners": [CornerStat(**c) for c in lap["corners"]]})
                     for lap in d["laps"]]
        d["corners"] = [CornerSummary(**{**c, "best": CornerStat(**c["best"]), "ideal": CornerStat(**c["ideal"])})
                        for c in d["corners"]]
        return cls(**d)


TRACE_STEP = 10  # metres between stored speed-trace points
