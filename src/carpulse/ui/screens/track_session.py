"""Results of a track session: laps, sectors, speed map, and a corner-by-corner breakdown."""

from __future__ import annotations

import flet as ft

from ... import units as u
from ...track.analysis import fmt_delta, fmt_lap
from ...track.models import TRACE_STEP, CornerStat, TrackSession
from ...track.tracks import TRACKS, geometry
from .. import theme as t
from .. import widgets as w
from ..app import Screen
from .vehicle import back_row


def _m(x: float | None) -> str:
    return "–" if x is None else f"{x:.0f} m"


def _kmh(x: float) -> str:
    return f"{x:.0f} km/h"


class SessionScreen(Screen):
    tab = 2

    def build(self) -> ft.Control:
        s: TrackSession = self.kwargs["session"]
        self.s = s
        self.geo = geometry(s.track_id)
        tr = TRACKS[s.track_id]
        best = s.best
        width = self.app.content_width

        pace = s.pace_pct
        hero = ft.Container(ft.Column([
            ft.Row([
                ft.Column([
                    w.text(tr.short, 14, ft.FontWeight.W_600, ft.Colors.with_opacity(0.85, "white")),
                    w.text(fmt_lap(best.time_s), 40, ft.FontWeight.W_800, "white"),
                    w.text(f"Best lap · lap {best.number} of {len(s.laps)}", 13,
                           color=ft.Colors.with_opacity(0.85, "white")),
                ], spacing=0, expand=True),
                ft.Container(ft.Column([
                    w.text(f"{pace:.1f}%", 22, ft.FontWeight.W_800, "white"),
                    w.text("of car limit", 11, color=ft.Colors.with_opacity(0.85, "white")),
                ], spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                    bgcolor=ft.Colors.with_opacity(0.18, "white"), border_radius=18, padding=12),
            ]),
            ft.ProgressBar(value=min(1.0, pace / 100), bar_height=8, border_radius=4, color="white",
                           bgcolor=ft.Colors.with_opacity(0.25, "white")),
            w.text(f"{u.dmy(s.created_at)} {s.created.strftime('%H:%M')} · {s.driver} · {s.car}", 12,
                   color=ft.Colors.with_opacity(0.85, "white")),
        ], spacing=10), gradient=t.RACE_GRADIENT, shadow=t.RACE_SHADOW, border_radius=28, padding=20)

        stats = ft.Column([
            ft.Row([self._stat("TIMER_ROUNDED", fmt_lap(s.ideal_lap_s), "Car limit"),
                    self._stat("AUTO_AWESOME_ROUNDED", fmt_lap(s.theoretical_best_s), "Best sections")],
                   spacing=10),
            ft.Row([self._stat("SPEED_ROUNDED", _kmh(s.top_kmh), "Top speed"),
                    self._stat("SHUTTER_SPEED_ROUNDED", _kmh(best.avg_kmh), "Average")], spacing=10),
            ft.Row([self._stat("SWAP_HORIZ_ROUNDED", f"{s.max_lat_g:.2f} g", "Max cornering"),
                    self._stat("SPORTS_SCORE_ROUNDED", f"{s.max_brake_g:.2f} g", "Max braking"),
                    self._stat("THERMOSTAT_ROUNDED", f"{s.coolant_max_c:.0f} °C", "Coolant max")], spacing=10),
        ], spacing=10)

        items: list[ft.Control] = [
            back_row("Session", self._back), hero, stats,
        ]
        if s.tips:
            items.append(w.card(ft.Column([
                ft.Row([ft.Icon(ft.Icons.LIGHTBULB_ROUNDED, color=t.RACE, size=20),
                        w.text("Coach", 16, ft.FontWeight.W_700)], spacing=8),
                *[ft.Row([w.text("•", 14, ft.FontWeight.W_700, t.RACE), w.text(x, 14, expand=True)],
                         spacing=8, vertical_alignment=ft.CrossAxisAlignment.START) for x in s.tips],
            ], spacing=8), bgcolor=t.RACE_SOFT))

        # speed map of the best lap
        m = w.TrackMap(self.geo, width - 24, max_height=280, trace=best.trace, trace_step=TRACE_STEP,
                       numbers=True, stroke=7)
        lo, hi = min(best.trace), max(best.trace)
        legend = ft.Row([
            w.text(_kmh(lo), 11, color=t.MUTED),
            ft.Container(height=8, border_radius=4, expand=True, gradient=ft.LinearGradient(
                begin=ft.Alignment.CENTER_LEFT, end=ft.Alignment.CENTER_RIGHT, colors=[w.SLOW, w.MID, w.FAST])),
            w.text(_kmh(hi), 11, color=t.MUTED),
        ], spacing=8)
        items += [w.section_title("Speed map · best lap"),
                  w.card(ft.Column([m.canvas, legend], spacing=10,
                                   horizontal_alignment=ft.CrossAxisAlignment.CENTER), padding=12)]

        # speed trace vs the car's limit
        chart_w = width - 36
        items += [w.section_title("Speed trace"), w.card(ft.Column([
            w.line_chart([(best.trace, t.RACE), (s.ideal_trace, t.MUTED)], chart_w, 130),
            ft.Row([self._key(t.RACE, "Your best lap"), self._key(t.MUTED, "Car limit", dashed=True),
                    ft.Container(expand=True), w.text(f"{self.geo.length / 1000:.1f} km", 11, color=t.MUTED)],
                   spacing=14),
        ], spacing=10))]

        items += [w.section_title("Laps"), self._laps_table()]

        ranked = sorted(s.corners, key=lambda c: c.lost_s, reverse=True)
        self.top_loss = {c.corner for c in ranked[:3] if c.lost_s > 0.1}
        items.append(w.section_title("Corners", w.text("tap for details", 12, color=t.MUTED)))
        items += [self._corner_tile(c) for c in s.corners]
        items.append(w.text("Braking point is measured back from where the corner starts; negative means "
                            "you braked after turn-in. Car limit = the same car driven at the grip limit on "
                            "the racing line.", 11, color=t.SUBTLE))
        items.append(ft.Container(height=12))
        self.items = w.reveal(items, dy=0.05)
        return ft.ListView(self.items, spacing=12, expand=True,
                           padding=ft.Padding.symmetric(horizontal=t.GUTTER, vertical=14))

    # ------------------------------------------------------------- pieces
    def _stat(self, icon_name: str, value: str, label: str) -> ft.Control:
        return ft.Container(ft.Column([
            ft.Icon(w.icon(icon_name), color=t.RACE, size=18),
            w.text(value, 15, ft.FontWeight.W_800),
            w.text(label, 11, color=t.MUTED),
        ], spacing=2), bgcolor=t.CARD, border_radius=18, padding=12, expand=True, shadow=t.SOFT_SHADOW)

    def _key(self, color: str, label: str, dashed: bool = False) -> ft.Control:
        return ft.Row([ft.Container(width=14, height=3 if not dashed else 2, bgcolor=color, border_radius=2),
                       w.text(label, 11, color=t.MUTED)], spacing=6, tight=True)

    def _laps_table(self) -> ft.Control:
        s = self.s
        best_t = s.best.time_s
        best_sec = [min(lap.sectors[i] for lap in s.laps) for i in range(3)]

        def cell(v: str, color=t.TEXT, weight=ft.FontWeight.W_600, flex=2):
            return ft.Container(w.text(v, 13, weight, color), expand=flex)

        rows = [ft.Row([cell("Lap", t.MUTED, flex=1), cell("Time", t.MUTED, flex=3),
                        *[cell(f"S{i + 1}", t.MUTED) for i in range(3)]])]
        for lap in s.laps:
            is_best = lap.time_s == best_t
            rows.append(ft.Divider(height=1, color=t.BORDER))
            rows.append(ft.Row([
                cell(str(lap.number), flex=1),
                ft.Container(ft.Column([
                    w.text(fmt_lap(lap.time_s), 14, ft.FontWeight.W_800, t.BEST if is_best else t.TEXT),
                    w.text("best" if is_best else fmt_delta(lap.time_s - best_t), 11, ft.FontWeight.W_600,
                           t.BEST if is_best else t.MUTED),
                ], spacing=0), expand=3),
                *[cell(f"{x:.2f}", t.BEST if abs(x - best_sec[i]) < 1e-6 else t.TEXT,
                       ft.FontWeight.W_700 if abs(x - best_sec[i]) < 1e-6 else ft.FontWeight.W_500)
                  for i, x in enumerate(lap.sectors)],
            ]))
        return w.card(ft.Column(rows, spacing=8), padding=16)

    def _corner_tile(self, c) -> ft.Control:
        s = self.s
        b, i = c.best, c.ideal
        big = c.corner in self.top_loss
        lost_color = t.DANGER if c.lost_s > 0.4 else (t.WATCH if c.lost_s > 0.15 else t.GOOD)
        chip = ft.Container(w.text(f"+{c.lost_s:.2f} s", 12, ft.FontWeight.W_700, lost_color),
                            bgcolor=ft.Colors.with_opacity(0.12, lost_color), border_radius=10,
                            padding=ft.Padding.symmetric(horizontal=8, vertical=4))
        dir_icon = ft.Icons.TURN_LEFT_ROUNDED if c.direction == "left" else ft.Icons.TURN_RIGHT_ROUNDED
        summary = ft.Row([
            w.icon_badge("FLAG_ROUNDED", t.RACE, t.RACE_SOFT, 40) if big else
            ft.Container(ft.Icon(dir_icon, color=t.MUTED, size=20), width=40, height=40, border_radius=13,
                         bgcolor="#F1F5F9", alignment=ft.Alignment.CENTER),
            ft.Column([
                w.text(c.label, 15, ft.FontWeight.W_700, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                w.text(f"In {b.entry_kmh:.0f} · apex {b.min_kmh:.0f} · out {b.exit_kmh:.0f} km/h", 12,
                       color=t.MUTED),
            ], spacing=1, expand=True),
            chip,
        ], spacing=12)

        def row(label: str, you: str, limit: str, diff: str = "", good: bool | None = None):
            color = t.MUTED if good is None else (t.GOOD if good else t.DANGER)
            return ft.Row([
                ft.Container(w.text(label, 13, color=t.MUTED), expand=7),
                ft.Container(w.text(you, 13, ft.FontWeight.W_700), expand=5),
                ft.Container(w.text(limit, 13, ft.FontWeight.W_500, t.MUTED), expand=5),
                ft.Container(w.text(diff, 12, ft.FontWeight.W_700, color), expand=5,
                             alignment=ft.Alignment.CENTER_RIGHT),
            ])

        def dv(a: float, b_: float, unit: str, higher_better: bool = True, tol: float = 2):
            d = a - b_
            if abs(d) < tol:
                return "", None
            return f"{d:+.0f}{unit}", (d > 0) == higher_better

        def brake_row(you: CornerStat, lim: CornerStat):
            if you.brake_before_m is None and lim.brake_before_m is None:
                return row("Braking point", "flat out", "flat out")
            d = None
            if you.brake_before_m is not None and lim.brake_before_m is not None:
                d = you.brake_before_m - lim.brake_before_m
            txt, good = ("", None) if d is None or abs(d) < 5 else (
                f"{'early' if d > 0 else 'late'} {abs(d):.0f} m", d < 0)
            return row("Braking point", _m(you.brake_before_m), _m(lim.brake_before_m), txt, good)

        def thr_row(you: CornerStat, lim: CornerStat):
            y, l_ = you.full_throttle_after_m, lim.full_throttle_after_m
            txt, good = "", None
            if y is not None and l_ is not None and abs(y - l_) >= 5:
                txt, good = f"{y - l_:+.0f} m", y < l_
            return row("Full throttle after apex", _m(y), _m(l_), txt, good)

        laps_times = " · ".join(
            f"L{lap.number} {lap.corners[c.corner].section_s:.2f}" for lap in s.laps)
        mini = w.TrackMap(self.geo, 150, max_height=110, numbers=False, stroke=4, color=t.SUBTLE,
                          highlight=c.corner, pad=10)
        details = ft.Column([
            ft.Divider(height=1, color=t.BORDER),
            ft.Row([ft.Container(mini.canvas, bgcolor=t.RACE_SOFT, border_radius=14, padding=4),
                    ft.Column([
                        w.text(f"{c.direction.capitalize()}-hander", 13, ft.FontWeight.W_700),
                        w.text(f"{abs(self.geo.corners[c.corner].angle):.0f}° · radius ≈ {self.geo.corners[c.corner].radius:.0f} m",
                               12, color=t.MUTED),
                        w.text(f"Max braking {b.max_brake_g:.2f} g", 12, color=t.MUTED),
                        w.text(f"Max cornering {b.max_lat_g:.2f} g", 12, color=t.MUTED),
                    ], spacing=3, expand=True)], spacing=12),
            row("", "You", "Limit", ""),
            brake_row(b, i),
            row("Entry speed", _kmh(b.entry_kmh), _kmh(i.entry_kmh), *dv(b.entry_kmh, i.entry_kmh, "")),
            row("Apex speed", _kmh(b.min_kmh), _kmh(i.min_kmh), *dv(b.min_kmh, i.min_kmh, "")),
            row("Exit speed", _kmh(b.exit_kmh), _kmh(i.exit_kmh), *dv(b.exit_kmh, i.exit_kmh, "")),
            thr_row(b, i),
            row("Section time", f"{b.section_s:.2f} s", f"{i.section_s:.2f} s",
                f"+{c.lost_s:.2f}" if c.lost_s >= 0.01 else "", False if c.lost_s >= 0.01 else None),
            w.text(f"Per lap: {laps_times} s" + (f" (spread {c.spread_s:.2f} s)" if len(s.laps) > 1 else ""),
                   12, color=t.MUTED),
            *[ft.Row([ft.Icon(ft.Icons.TIPS_AND_UPDATES_ROUNDED, color=t.RACE, size=16),
                      w.text(a, 13, expand=True)], spacing=8, vertical_alignment=ft.CrossAxisAlignment.START)
              for a in c.advice],
        ], spacing=8, visible=False)

        tile = w.card(ft.Column([summary, details], spacing=10), padding=14)

        def toggle(e):
            details.visible = not details.visible
            tile.update()

        tile.on_click = toggle
        tile.animate_size = ft.Animation(250, t.EASE)
        return tile

    def _back(self, e=None):
        from .track import TrackScreen
        self.app.go(TrackScreen)

    async def did_show(self):
        if self.kwargs.get("fresh"):
            self.app.toast(f"Session saved · best lap {fmt_lap(self.s.best.time_s)}")
        await w.play_reveal(self.items, 0.04)
