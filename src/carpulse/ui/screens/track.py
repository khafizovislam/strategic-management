"""Track performance hub (pick a circuit) and session setup."""

from __future__ import annotations

import flet as ft

from ... import units as u
from ...track.analysis import fmt_lap
from ...track.physics import Car, lap_time, speed_profile
from ...track.simulator import SKILLS
from ...track.tracks import TRACKS, geometry
from .. import theme as t
from .. import widgets as w
from ..app import Screen
from .vehicle import header

LAPS = ["1", "3", "5"]
SPEEDS = [("1", "Real time"), ("10", "Fast · 10×"), ("60", "Instant")]


class TrackScreen(Screen):
    tab = 2

    def build(self) -> ft.Control:
        store = self.app.store
        hero = ft.Container(ft.Column([
            ft.Row([
                ft.Container(ft.Icon(ft.Icons.SPORTS_SCORE_ROUNDED, color="white", size=26), width=52, height=52,
                             border_radius=16, bgcolor=ft.Colors.with_opacity(0.18, "white"),
                             alignment=ft.Alignment.CENTER),
                ft.Column([w.text("Track performance", 22, ft.FontWeight.W_800, "white"),
                           w.text(f"{self.app.profile.title} · {self.app.profile.power_hp} hp · "
                                  f"{u.num(self.app.profile.weight_kg)} kg", 13,
                                  color=ft.Colors.with_opacity(0.85, "white"))], spacing=0, expand=True),
            ], spacing=14),
            w.text("Pick a circuit, drive your laps, and get lap times, pace and a corner-by-corner "
                   "breakdown of braking, apex and exit speed.", 14, color=ft.Colors.with_opacity(0.9, "white")),
        ], spacing=12), gradient=t.RACE_GRADIENT, shadow=t.RACE_SHADOW, border_radius=28, padding=20)

        cards = [self._track_card(tid) for tid in TRACKS]
        items: list[ft.Control] = [hero, w.section_title("Choose a circuit")] + cards
        if store.sessions:
            items.append(w.section_title("Recent sessions"))
            items += [session_row(self.app, x) for x in store.sessions[:5]]
        items.append(ft.Container(height=12))
        self.items = w.reveal(items, dy=0.06)
        return ft.ListView(self.items, spacing=12, expand=True,
                           padding=ft.Padding.symmetric(horizontal=t.GUTTER, vertical=14))

    def _track_card(self, tid: str) -> ft.Control:
        tr = TRACKS[tid]
        geo = geometry(tid)
        best = self.app.store.best_session(tid)
        m = w.TrackMap(geo, 120, max_height=96, numbers=False, stroke=4, color=t.RACE)
        car = Car.from_profile(self.app.profile.power_hp, self.app.profile.weight_kg)
        ideal = lap_time(speed_profile(geo, car))
        facts = [f"{tr.length_m / 1000:.3f} km", f"{len(geo.corners)} corners"]
        pb = (ft.Row([ft.Icon(ft.Icons.EMOJI_EVENTS_ROUNDED, color=t.BEST, size=16),
                      w.text(f"Best {fmt_lap(best.best.time_s)}", 13, ft.FontWeight.W_700, t.BEST)], spacing=4)
              if best else w.text(f"Car limit ≈ {fmt_lap(ideal)}", 12, color=t.MUTED))
        return w.card(ft.Row([
            ft.Container(m.canvas, width=120, height=100, alignment=ft.Alignment.CENTER,
                         bgcolor=t.RACE_SOFT, border_radius=16),
            ft.Column([
                w.text(tr.short, 18, ft.FontWeight.W_800),
                w.text(f"{tr.country} · " + " · ".join(facts), 12, color=t.MUTED),
                pb,
            ], spacing=4, expand=True),
            ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, color=t.SUBTLE),
        ], spacing=14), padding=12, on_click=lambda e, x=tid: self.app.go(TrackSetupScreen, track_id=x))

    async def did_show(self):
        await w.play_reveal(self.items, 0.05)


def session_row(app, x) -> ft.Control:
    from .track_session import SessionScreen
    tr = TRACKS[x.track_id]
    return w.card(ft.Row([
        w.icon_badge("SPORTS_SCORE_ROUNDED", t.RACE, t.RACE_SOFT, 44),
        ft.Column([
            w.text(f"{tr.short} · {fmt_lap(x.best.time_s)}", 15, ft.FontWeight.W_700),
            w.text(f"{u.dmy(x.created_at)} {x.created.strftime('%H:%M')} · {len(x.laps)} "
                   f"lap{'s' if len(x.laps) != 1 else ''} · {x.pace_pct:.1f}% of car limit", 12, color=t.MUTED),
            w.text(x.source, 11, color=t.SUBTLE, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
        ], spacing=1, expand=True),
        ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, color=t.SUBTLE),
    ], spacing=12), padding=14, on_click=lambda e: app.go(SessionScreen, session=x))


class TrackSetupScreen(Screen):
    def build(self) -> ft.Control:
        tid = self.kwargs["track_id"]
        self.track_id = tid
        tr = TRACKS[tid]
        geo = geometry(tid)
        p = self.app.profile
        car = Car.from_profile(p.power_hp, p.weight_kg)
        ideal = lap_time(speed_profile(geo, car))
        best = self.app.store.best_session(tid)
        self.laps, self.skill, self.speed = "3", "club", "10"

        width = self.app.content_width - 24
        m = w.TrackMap(geo, width, max_height=300, numbers=True, stroke=7, color=t.TEXT)
        map_card = w.card(ft.Column([
            m.canvas,
            ft.Row([self._fact("STRAIGHTEN_ROUNDED", f"{tr.length_m / 1000:.3f} km", "Length"),
                    self._fact("TURN_RIGHT_ROUNDED", str(len(geo.corners)), "Corners"),
                    self._fact("TIMER_ROUNDED", fmt_lap(ideal), "Car limit"),
                    ], spacing=8),
        ], spacing=12, horizontal_alignment=ft.CrossAxisAlignment.CENTER), padding=12)

        corner_names = w.text(" · ".join(c.label for c in geo.corners), 12, color=t.MUTED)

        def seg(options, selected, on_change):
            return ft.SegmentedButton(
                segments=[ft.Segment(value=v, label=ft.Text(label, size=13)) for v, label in options],
                selected=[selected], allow_empty_selection=False, show_selected_icon=False, expand=True,
                on_change=on_change,
                style=ft.ButtonStyle(
                    bgcolor={ft.ControlState.SELECTED: t.RACE_SOFT, ft.ControlState.DEFAULT: t.CARD},
                    color={ft.ControlState.SELECTED: t.RACE_DARK, ft.ControlState.DEFAULT: t.MUTED},
                    side=ft.BorderSide(1, t.BORDER), shape=ft.RoundedRectangleBorder(radius=14)),
            )

        self.skill_cards: dict[str, ft.Container] = {}
        skill_row = ft.Column([self._skill_card(sid) for sid in SKILLS], spacing=10)

        start = ft.Container(
            ft.Row([ft.Icon(ft.Icons.FLAG_ROUNDED, color="white"), w.text("Start session", 16, ft.FontWeight.W_700, "white")],
                   alignment=ft.MainAxisAlignment.CENTER, spacing=8),
            height=56, border_radius=18, gradient=t.RACE_GRADIENT, shadow=t.RACE_SHADOW, on_click=self.start)

        self.items = w.reveal([
            map_card,
            corner_names,
            *([w.card(ft.Row([ft.Icon(ft.Icons.EMOJI_EVENTS_ROUNDED, color=t.BEST),
                              w.text(f"Your best here: {fmt_lap(best.best.time_s)} ({u.dmy(best.created_at)})",
                                     14, ft.FontWeight.W_600)], spacing=10), padding=14)] if best else []),
            w.section_title("Driver (simulation)"), skill_row,
            w.section_title("Laps"), ft.Row([seg([(x, f"{x} lap{'s' if x != '1' else ''}") for x in LAPS],
                                                 self.laps, self._on_laps)]),
            w.section_title("Simulation speed"), ft.Row([seg(SPEEDS, self.speed, self._on_speed)]),
            w.text(f"Car: {p.power_hp} hp · {u.num(p.weight_kg)} kg. Change it on the vehicle screen.",
                   12, color=t.MUTED),
            start,
            w.text("Layouts are simplified from public track maps: corner order and character match the "
                   "real circuit, exact radii are approximate.", 11, color=t.SUBTLE),
            ft.Container(height=12),
        ], dy=0.05)
        return ft.Column([
            header(tr.short, self.back, f"{tr.name} · {tr.country}"),
            ft.ListView(self.items, spacing=12, expand=True,
                        padding=ft.Padding.only(left=t.GUTTER, right=t.GUTTER, bottom=12)),
        ], spacing=0, expand=True)

    def _fact(self, icon_name, value, label) -> ft.Control:
        return ft.Container(ft.Column([
            ft.Icon(w.icon(icon_name), color=t.RACE, size=18),
            w.text(value, 15, ft.FontWeight.W_700),
            w.text(label, 11, color=t.MUTED),
        ], spacing=2, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            bgcolor=t.RACE_SOFT, border_radius=14, padding=10, expand=True)

    def _skill_card(self, sid: str) -> ft.Control:
        sk = SKILLS[sid]
        icon = {"novice": "SCHOOL_ROUNDED", "club": "PERSON_ROUNDED", "pro": "WORKSPACE_PREMIUM_ROUNDED"}[sid]
        tile = ft.Container(ft.Row([
            w.icon_badge(icon, t.RACE, t.RACE_SOFT, 40),
            ft.Column([w.text(sk.name, 15, ft.FontWeight.W_700), w.text(sk.description, 12, color=t.MUTED)],
                      spacing=1, expand=True),
        ], spacing=12), padding=12, border_radius=18, data=sid, on_click=self._pick,
            animate=ft.Animation(200, t.EASE))
        self.skill_cards[sid] = tile
        self._style(tile, sid == self.skill)
        return tile

    def _style(self, tile, on: bool):
        tile.bgcolor = t.RACE_SOFT if on else t.CARD
        tile.border = ft.Border.all(2, t.RACE if on else t.CARD)
        tile.shadow = t.SOFT_SHADOW

    def _pick(self, e):
        self.skill = e.control.data
        for sid, tile in self.skill_cards.items():
            self._style(tile, sid == self.skill)
            tile.update()

    def _on_laps(self, e):
        self.laps = e.control.selected[0]

    def _on_speed(self, e):
        self.speed = e.control.selected[0]

    def back(self, e=None):
        self.app.go(TrackScreen)

    def start(self, e):
        from .track_live import LiveTrackScreen
        self.app.go(LiveTrackScreen, track_id=self.track_id, skill=self.skill, laps=int(self.laps),
                    speedup=float(self.speed))

    async def did_show(self):
        await w.play_reveal(self.items, 0.04)
