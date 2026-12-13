"""Live track session: car on the map, lap timer, live delta, speed and inputs."""

from __future__ import annotations

import asyncio
import bisect
import time

import flet as ft

from ...track.analysis import analyze_session, fmt_lap
from ...track.physics import Car
from ...track.simulator import SKILLS, TrackSimulator
from ...track.tracks import TRACKS, geometry
from .. import theme as t
from .. import widgets as w
from ..app import Screen


def fmt_running(sec: float) -> str:
    m, s = divmod(max(sec, 0), 60)
    return f"{int(m)}:{s:04.1f}"


class Bar:
    def __init__(self, label: str, color: str):
        self.bar = ft.ProgressBar(value=0, bar_height=8, border_radius=4, color=color, bgcolor=t.TRACK)
        self.value = w.text("0", 12, ft.FontWeight.W_700)
        self.control = ft.Column([ft.Row([w.text(label, 11, ft.FontWeight.W_600, t.MUTED), self.value],
                                         alignment=ft.MainAxisAlignment.SPACE_BETWEEN), self.bar],
                                 spacing=4, expand=True)


class LiveTrackScreen(Screen):
    def build(self) -> ft.Control:
        k = self.kwargs
        p = self.app.profile
        self.track_id = k["track_id"]
        self.geo = geometry(self.track_id)
        self.car = Car.from_profile(p.power_hp, p.weight_kg)
        self.sim = TrackSimulator(self.track_id, self.car, k["skill"], laps=k["laps"], speedup=k["speedup"])
        self.samples = []
        self.cancelled = False
        self.lap = 1
        self.lap_start = 0.0
        self.cur_lap: list[tuple[float, float]] = []  # (s, lap time) for the live delta
        self.best_lap: list[tuple[float, float]] | None = None
        self.lap_times: list[float] = []

        tr = TRACKS[self.track_id]
        self.lap_text = w.text(f"Lap 1 / {k['laps']}", 20, ft.FontWeight.W_800)
        self.dot = ft.Container(width=9, height=9, border_radius=5, bgcolor=t.DANGER,
                                animate_opacity=ft.Animation(500, ft.AnimationCurve.EASE_IN_OUT))
        top = ft.Container(ft.Row([
            ft.Container(ft.Icon(ft.Icons.CLOSE_ROUNDED, color=t.TEXT), width=44, height=44, border_radius=14,
                         bgcolor=t.CARD, shadow=t.SOFT_SHADOW, alignment=ft.Alignment.CENTER,
                         on_click=self.confirm_cancel),
            ft.Column([self.lap_text,
                       ft.Row([self.dot, w.text(f"{tr.short} · {SKILLS[k['skill']].name} · simulated", 13,
                                                color=t.MUTED)], spacing=6)], spacing=0, expand=True),
        ], spacing=14), padding=ft.Padding.only(left=t.GUTTER, right=t.GUTTER, top=12, bottom=4))

        width = self.app.content_width - 24
        self.map = w.TrackMap(self.geo, width, max_height=230, numbers=True, stroke=6,
                              color=t.SUBTLE, car=True)
        self.corner_text = w.text("Start / finish", 13, ft.FontWeight.W_700, t.RACE_DARK)
        map_card = w.card(ft.Column([
            self.map.canvas,
            ft.Container(ft.Row([ft.Icon(ft.Icons.TURN_RIGHT_ROUNDED, size=16, color=t.RACE), self.corner_text],
                                spacing=6, tight=True),
                         bgcolor=t.RACE_SOFT, border_radius=12,
                         padding=ft.Padding.symmetric(horizontal=10, vertical=6)),
        ], spacing=8, horizontal_alignment=ft.CrossAxisAlignment.CENTER), padding=12)

        self.time_text = ft.Text("0:00.0", size=44, weight=ft.FontWeight.W_800, color=t.TEXT,
                                 font_family="monospace")
        self.delta_text = w.text("first lap", 14, ft.FontWeight.W_700, t.MUTED)
        self.delta = ft.Container(self.delta_text,
                                  bgcolor="#F1F5F9", border_radius=12,
                                  padding=ft.Padding.symmetric(horizontal=12, vertical=6),
                                  animate=ft.Animation(200, t.EASE))
        self.best_text = w.text("Best –", 13, ft.FontWeight.W_600, t.BEST)
        timer = w.card(ft.Row([
            ft.Column([w.text("Lap time", 12, color=t.MUTED), self.time_text, self.best_text], spacing=0),
            ft.Column([w.text("vs best", 12, color=t.MUTED), self.delta], spacing=6,
                      horizontal_alignment=ft.CrossAxisAlignment.END),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN), padding=ft.Padding.symmetric(horizontal=18, vertical=12))

        self.speed_text = w.text("0", 40, ft.FontWeight.W_800)
        self.gear_text = w.text("1", 26, ft.FontWeight.W_800, "white")
        self.rpm = Bar("RPM", t.PRIMARY)
        self.thr = Bar("Throttle", t.GOOD)
        self.brk = Bar("Braking", t.DANGER)
        dash = w.card(ft.Column([
            ft.Row([
                ft.Row([self.speed_text, w.text("km/h", 14, ft.FontWeight.W_600, t.MUTED)],
                       vertical_alignment=ft.CrossAxisAlignment.END, spacing=6),
                ft.Container(self.gear_text, width=52, height=52, border_radius=16, gradient=t.RACE_GRADIENT,
                             alignment=ft.Alignment.CENTER),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            self.rpm.control,
            ft.Row([self.thr.control, self.brk.control], spacing=12),
        ], spacing=10), padding=16)

        self.laps_col = ft.Column(spacing=6)
        laps_card = w.card(ft.Column([w.text("Laps", 15, ft.FontWeight.W_700), self.laps_col], spacing=8))

        self.overlay = ft.Container(
            ft.Column([
                ft.ProgressRing(width=46, height=46, stroke_width=4, color=t.RACE),
                w.text("Analysing your laps…", 17, ft.FontWeight.W_700),
                w.text(f"Braking, apex and exit for {len(self.geo.corners)} corners", 13, color=t.MUTED),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=14, tight=True),
            bgcolor=ft.Colors.with_opacity(0.92, t.BG), alignment=ft.Alignment.CENTER,
            opacity=0, visible=False, animate_opacity=ft.Animation(300, t.EASE),
            left=0, right=0, top=0, bottom=0,
        )
        body = ft.ListView([map_card, timer, dash, laps_card, ft.Container(height=12)], spacing=12,
                           padding=ft.Padding.symmetric(horizontal=t.GUTTER, vertical=8), expand=True)
        return ft.Stack([ft.Column([top, body], spacing=0, expand=True), self.overlay], expand=True)

    # ---------------------------------------------------------------- loop
    async def did_show(self):
        self.page.run_task(self._blink)
        last_ui = 0.0
        prev = None
        async for smp in self.sim.stream():
            if self.cancelled:
                return
            self.samples.append(smp)
            if prev is not None and smp.s < prev.s - self.geo.length / 2:
                self._lap_done(prev, smp)
            lap_t = smp.t - self.lap_start
            self.cur_lap.append((smp.s, lap_t))
            now = time.monotonic()
            if now - last_ui >= 1 / 12:
                last_ui = now
                self._render(smp, prev, lap_t)
            prev = smp
        if self.cancelled:
            return
        if prev is not None:
            self._lap_done(prev, None)
        self.page.update()
        await self._finish()

    def _lap_done(self, last, nxt) -> None:
        # time of the line crossing, interpolated between the two samples
        if nxt is not None:
            gap = (self.geo.length - last.s) + nxt.s
            cross = last.t + (self.geo.length - last.s) / max(gap, 1e-6) * (nxt.t - last.t)
        else:
            cross = last.t + (self.geo.length - last.s) / max(last.speed_kmh / 3.6, 1)
        lap_time = cross - self.lap_start
        self.lap_times.append(lap_time)
        best = min(self.lap_times)
        if lap_time == best:
            self.best_lap = self.cur_lap
        self.cur_lap = []
        self.lap_start = cross
        self.laps_col.controls = [self._lap_row(i + 1, x, best) for i, x in enumerate(self.lap_times)]
        self.best_text.value = f"Best {fmt_lap(best)}"
        if nxt is not None:
            self.lap += 1
            self.lap_text.value = f"Lap {self.lap} / {self.kwargs['laps']}"

    def _lap_row(self, n: int, x: float, best: float) -> ft.Control:
        is_best = x == best
        return ft.Row([
            w.text(f"Lap {n}", 14, ft.FontWeight.W_600),
            ft.Row([
                w.text(fmt_lap(x), 14, ft.FontWeight.W_700, t.BEST if is_best else t.TEXT),
                w.text("best" if is_best else f"+{x - best:.2f}", 12, ft.FontWeight.W_600,
                       t.BEST if is_best else t.MUTED),
            ], spacing=8),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    def _render(self, smp, prev, lap_t: float) -> None:
        self.map.move_car(smp.s)
        self.time_text.value = fmt_running(lap_t)
        if self.best_lap:
            ss = [a for a, _ in self.best_lap]
            i = min(max(bisect.bisect_left(ss, smp.s), 1), len(ss) - 1)
            (s0, t0), (s1, t1) = self.best_lap[i - 1], self.best_lap[i]
            ref = t0 + (t1 - t0) * ((smp.s - s0) / (s1 - s0) if s1 > s0 else 0)
            d = lap_t - ref
            good = d <= 0
            self.delta_text.value = f"{'−' if good else '+'}{abs(d):.2f}"
            self.delta_text.size = 18
            self.delta_text.weight = ft.FontWeight.W_800
            self.delta_text.color = t.GOOD if good else t.DANGER
            self.delta.bgcolor = "#ECFDF5" if good else "#FEF2F2"
        self.speed_text.value = str(round(smp.speed_kmh))
        self.gear_text.value = str(smp.gear)
        self.rpm.bar.value = min(1.0, smp.rpm / self.car.redline)
        self.rpm.value.value = f"{smp.rpm:,.0f}".replace(",", " ")
        self.thr.bar.value = smp.throttle_pct / 100
        self.thr.value.value = f"{smp.throttle_pct:.0f}%"
        braking = 0.0
        if prev is not None and smp.t > prev.t:
            dec = ((prev.speed_kmh - smp.speed_kmh) / 3.6) / (smp.t - prev.t) / 9.81
            braking = max(0.0, min(1.0, dec / 1.1)) if dec > 0.15 else 0.0
        self.brk.bar.value = braking
        self.brk.value.value = f"{braking * 1.1:.1f} g" if braking else "–"
        c = self.geo.corner_at(smp.s)
        if c:
            self.corner_text.value = c.label
        self.page.update()

    async def _blink(self):
        while not self.cancelled and self.overlay.visible is False:
            self.dot.opacity = 0.25 if self.dot.opacity == 1 else 1
            try:
                self.dot.update()
            except Exception:
                return
            await asyncio.sleep(0.6)

    async def _finish(self):
        self.overlay.visible = True
        self.overlay.update()
        await asyncio.sleep(0.05)
        self.overlay.opacity = 1
        self.overlay.update()
        p = self.app.profile
        session = analyze_session(self.samples, self.track_id, self.car, source=self.sim.name,
                                  driver=self.sim.skill.name,
                                  car_label=f"{p.power_hp} hp · {p.weight_kg:,} kg".replace(",", " "))
        await asyncio.sleep(1.2)
        self.app.store.add_session(session)
        from .track_session import SessionScreen
        self.app.go(SessionScreen, session=session, fresh=True)

    def confirm_cancel(self, e):
        def stop(_):
            self.page.pop_dialog()
            self.cancelled = True
            from .track import TrackSetupScreen
            self.app.go(TrackSetupScreen, track_id=self.track_id)

        self.page.show_dialog(ft.AlertDialog(
            title=ft.Text("End the session?"),
            content=ft.Text("Laps from this session will be discarded."),
            actions=[ft.TextButton("Keep driving", on_click=lambda _: self.page.pop_dialog()),
                     ft.TextButton("End", on_click=stop, style=ft.ButtonStyle(color=t.DANGER))],
            shape=ft.RoundedRectangleBorder(radius=20), bgcolor=t.CARD,
        ))

    def dispose(self):
        self.cancelled = True
