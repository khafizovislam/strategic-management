"""Home: choose between the maintenance check and track performance."""

from __future__ import annotations

from datetime import datetime

import flet as ft

from ... import units as u
from ...track.analysis import fmt_lap
from ...track.tracks import TRACKS
from .. import theme as t
from .. import widgets as w
from ..app import Screen
from .health import counts_line


def greeting() -> str:
    h = datetime.now().hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 18 else "Good evening"


class HomeScreen(Screen):
    tab = 0

    def build(self) -> ft.Control:
        p = self.app.profile
        store = self.app.store
        report = store.latest
        session = store.sessions[0] if store.sessions else None
        self.ring = None

        top = ft.Row([
            ft.Column([w.text(greeting(), 14, color=t.MUTED),
                       w.text(p.title or "My car", 26, ft.FontWeight.W_800)], spacing=0, expand=True),
            ft.Container(ft.Icon(ft.Icons.DIRECTIONS_CAR_ROUNDED, color=t.PRIMARY), width=48, height=48,
                         border_radius=16, bgcolor=t.CARD, shadow=t.SOFT_SHADOW,
                         alignment=ft.Alignment.CENTER, on_click=self.open_vehicle, tooltip="Your vehicle"),
        ])

        # --- maintenance card
        if report:
            self.ring, self.number = w.score_ring(report.overall, size=84, stroke=8, light=True)
            right = self.ring
            status = f"Last check {u.dmy(report.created_at)} · {counts_line(report.components)}"
        else:
            right = self._chevron()
            status = "No checks yet"
        health = self._mode_card(
            t.HERO_GRADIENT, t.LIFT_SHADOW, "MONITOR_HEART_ROUNDED", "Maintenance check",
            "5-minute drive · condition of every key part · service plan", status, right, self.open_health)

        # --- track card
        if session:
            tr = TRACKS[session.track_id]
            status = f"Last: {fmt_lap(session.best.time_s)} at {tr.short} · {u.dmy(session.created_at)}"
        else:
            status = f"{len(TRACKS)} circuits: " + ", ".join(x.short for x in TRACKS.values())
        track = self._mode_card(
            t.RACE_GRADIENT, t.RACE_SHADOW, "SPORTS_SCORE_ROUNDED", "Track performance",
            "Lap timing · pace · corner-by-corner braking and speed", status, self._chevron(),
            self.open_track)

        recent = self._recent()
        self.items = w.reveal([
            top,
            w.text("What would you like to do?", 16, ft.FontWeight.W_600, t.MUTED),
            health, track,
        ] + ([w.section_title("Recent activity"), w.card(ft.Column(recent, spacing=2), padding=8)] if recent else [])
            + [ft.Container(height=12)])
        return ft.ListView(self.items, spacing=14,
                           padding=ft.Padding.symmetric(horizontal=t.GUTTER, vertical=12), expand=True)

    def _chevron(self) -> ft.Control:
        return ft.Container(ft.Icon(ft.Icons.ARROW_FORWARD_ROUNDED, color="white"), width=44, height=44,
                            border_radius=22, bgcolor=ft.Colors.with_opacity(0.18, "white"),
                            alignment=ft.Alignment.CENTER)

    def _mode_card(self, gradient, shadow, icon_name, title, subtitle, status, right, on_click) -> ft.Control:
        card = ft.Container(
            ft.Column([
                ft.Row([
                    ft.Container(ft.Icon(w.icon(icon_name), color="white", size=26), width=52, height=52,
                                 border_radius=16, bgcolor=ft.Colors.with_opacity(0.18, "white"),
                                 alignment=ft.Alignment.CENTER),
                    ft.Container(expand=True),
                    right,
                ], vertical_alignment=ft.CrossAxisAlignment.START),
                w.text(title, 22, ft.FontWeight.W_800, "white"),
                w.text(subtitle, 14, color=ft.Colors.with_opacity(0.85, "white")),
                ft.Container(w.text(status, 12, ft.FontWeight.W_600, "white", max_lines=1,
                                    overflow=ft.TextOverflow.ELLIPSIS),
                             bgcolor=ft.Colors.with_opacity(0.16, "white"), border_radius=12,
                             padding=ft.Padding.symmetric(horizontal=12, vertical=7)),
            ], spacing=8),
            gradient=gradient, shadow=shadow, border_radius=28, padding=20,
            scale=1, animate_scale=ft.Animation(160, t.EASE),
        )

        async def press(e):
            import asyncio
            card.scale = 0.97
            card.update()
            await asyncio.sleep(0.12)
            card.scale = 1
            card.update()
            on_click()

        card.on_click = press
        return card

    def _recent(self) -> list[ft.Control]:
        store = self.app.store
        rows = []
        events = [(r.created_at, "report", r) for r in store.reports[:3]] + \
                 [(x.created_at, "session", x) for x in store.sessions[:3]]
        for _, kind, obj in sorted(events, key=lambda e: e[0], reverse=True)[:3]:
            if kind == "report":
                rows.append(self._row("MONITOR_HEART_ROUNDED", t.PRIMARY, "#EEF0FF",
                                      f"Health check · {obj.overall}/100", u.dmy(obj.created_at),
                                      lambda e, r=obj: self._open_report(r)))
            else:
                rows.append(self._row("SPORTS_SCORE_ROUNDED", t.RACE, t.RACE_SOFT,
                                      f"{TRACKS[obj.track_id].short} · best {fmt_lap(obj.best.time_s)}",
                                      f"{u.dmy(obj.created_at)} · {len(obj.laps)} laps",
                                      lambda e, x=obj: self._open_session(x)))
        return rows

    def _row(self, icon_name, color, bg, title, subtitle, on_click) -> ft.Control:
        return ft.Container(ft.Row([
            w.icon_badge(icon_name, color, bg, 40),
            ft.Column([w.text(title, 15, ft.FontWeight.W_600), w.text(subtitle, 12, color=t.MUTED)],
                      spacing=1, expand=True),
            ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, color=t.SUBTLE),
        ], spacing=12), padding=10, border_radius=16, on_click=on_click)

    async def did_show(self):
        if self.ring:
            self.page.run_task(w.animate_score, self.ring, self.number, self.app.store.latest.overall)
        await w.play_reveal(self.items)

    # --------------------------------------------------------------- actions
    def open_vehicle(self, e=None):
        from .vehicle import VehicleScreen
        self.app.go(VehicleScreen)

    def open_health(self):
        from .health import HealthScreen
        self.app.go(HealthScreen)

    def open_track(self):
        from .track import TrackScreen
        self.app.go(TrackScreen)

    def _open_report(self, r):
        from .report import ReportScreen
        self.app.current_report = r
        self.app.go(ReportScreen)

    def _open_session(self, x):
        from .track_session import SessionScreen
        self.app.go(SessionScreen, session=x)
