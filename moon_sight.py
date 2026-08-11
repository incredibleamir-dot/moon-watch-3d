"""Moon Watch - 3D moon sighting app.

A Sun-Earth-Moon 3D ephemeris with the moon-sight HUD: location setup with
city presets, a 24-hour time slider, sunset-crescent survey (MABIMS 2023 /
Danjon / Odeh 2006), a live-view panel and a NASA/JPL HORIZONS verification
table.  The layout is resolution-independent and fits 1920x1080 displays.

Run with ``python moon_sight.py`` or ``python3.13 moon_sight.py``.
Use ``--shot <dir>`` to render still frames headlessly and exit.
"""

import datetime
import math
import os
import random
import sys
import threading
import time

VENDOR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor",
                      "solarsystem")
if os.path.isdir(VENDOR) and VENDOR not in sys.path:
    sys.path.insert(0, VENDOR)

import pygame

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import astronomy
import islamic
import verification
from scene3d import (Camera, Scene, compute_state,
                     phase_name, render, to_surface)

# ---------------------------------------------------------------------------
# Layout (logical 1920 x 1080, scaled by ``S`` to fit any display)
# ---------------------------------------------------------------------------
LO_W, LO_H = 1920, 1080
LO_BAR_H = 104
LO_PANEL_W = 480
LO_CANVAS_H = LO_H - LO_BAR_H           # 976
FPS = 60

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
C_BG = (4, 7, 18)
C_CYAN = (0, 232, 255)
C_CYAN_DIM = (38, 140, 180)
C_MAGENTA = (255, 70, 170)
C_AMBER = (255, 208, 96)
C_GREEN = (110, 255, 150)
C_RED = (255, 96, 96)
C_TEXT = (226, 236, 252)
C_DIM = (138, 152, 188)
C_TASKBAR_EDGE = (64, 96, 180)
PANEL_FILL = (12, 18, 44, 178)
PANEL_LINE = (0, 232, 255, 130)
TASKBAR_BG = (9, 13, 32)
ICON_COLOR = (205, 244, 255)
MOON_LIT = (240, 240, 236)
MOON_DARK = (24, 32, 58)

BTN_RADIUS = 12

CITIES = [
    ("Ludhiana, India", 30.90, 75.85, 5.5),
    ("Roorkee, India", 29.87, 77.89, 5.5),
    ("Delhi, India", 28.61, 77.21, 5.5),
    ("Makkah, Saudi Arabia", 21.42, 39.83, 3.0),
    ("Karachi, Pakistan", 24.86, 67.01, 5.0),
    ("Kuala Lumpur, Malaysia", 3.14, 101.69, 8.0),
    ("Jakarta, Indonesia", -6.21, 106.85, 7.0),
    ("London, UK", 51.51, -0.13, 0.0),
    ("New York, USA", 40.71, -74.01, -5.0),
]

MABIMS_ARCL = 6.4
MABIMS_ALT = 3.0
DANJON_ARCL = 7.0

VIEWS = {
    "sight": ("SIGHTING", "Crescent prediction"),
    "live": ("LIVE", "Sun-Earth-Moon now"),
    "verify": ("VERIFY", "Check our math"),
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def lerp_color(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def fmt_time(dt):
    return dt.strftime("%H:%M") if dt else "--:--"


def fmt_date(dt):
    return dt.strftime("%A, %d %B %Y") if dt else "--"


def _poly(surf, pts, color):
    pygame.draw.polygon(surf, color, [(int(x), int(y)) for x, y in pts])


def _icon_prev(surf, s):
    _poly(surf, [(0.70 * s, 0.20 * s), (0.70 * s, 0.80 * s),
                 (0.30 * s, 0.50 * s)], ICON_COLOR)
    pygame.draw.rect(surf, ICON_COLOR,
                     (int(0.20 * s), int(0.20 * s), int(0.10 * s), int(0.60 * s)))


def _icon_next(surf, s):
    _poly(surf, [(0.30 * s, 0.20 * s), (0.30 * s, 0.80 * s),
                 (0.70 * s, 0.50 * s)], ICON_COLOR)
    pygame.draw.rect(surf, ICON_COLOR,
                     (int(0.70 * s), int(0.20 * s), int(0.10 * s), int(0.60 * s)))


def _icon_today(surf, s):
    pygame.draw.circle(surf, ICON_COLOR,
                       (int(0.5 * s), int(0.5 * s)), int(0.33 * s), int(0.09 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.5 * s), int(0.5 * s)),
                     (int(0.5 * s), int(0.28 * s)), int(0.08 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.5 * s), int(0.5 * s)),
                     (int(0.66 * s), int(0.58 * s)), int(0.08 * s))


def _icon_gear(surf, s):
    pygame.draw.circle(surf, ICON_COLOR,
                       (int(0.5 * s), int(0.5 * s)), int(0.18 * s), 0)
    for i in range(8):
        a = math.pi * 2 * i / 8
        x1 = int(0.5 * s + math.cos(a) * 0.24 * s)
        y1 = int(0.5 * s + math.sin(a) * 0.24 * s)
        x2 = int(0.5 * s + math.cos(a) * 0.40 * s)
        y2 = int(0.5 * s + math.sin(a) * 0.40 * s)
        pygame.draw.line(surf, ICON_COLOR, (x1, y1), (x2, y2), int(0.10 * s))


def _icon_crescent(surf, s):
    pygame.draw.circle(surf, ICON_COLOR, (int(0.46 * s), int(0.5 * s)),
                       int(0.30 * s), 0)
    pygame.draw.circle(surf, (10, 14, 34), (int(0.64 * s), int(0.44 * s)),
                       int(0.26 * s), 0)


def _icon_live(surf, s):
    c = (int(0.5 * s), int(0.5 * s))
    pygame.draw.circle(surf, ICON_COLOR, c, int(0.20 * s), int(0.07 * s))
    pygame.draw.circle(surf, ICON_COLOR, c, int(0.41 * s), int(0.05 * s))
    mx = int(c[0] + math.cos(math.radians(-35)) * 0.41 * s)
    my = int(c[1] + math.sin(math.radians(-35)) * 0.41 * s)
    pygame.draw.circle(surf, ICON_COLOR, (mx, my), int(0.09 * s), 0)


def _icon_check(surf, s):
    pts = [(0.22 * s, 0.52 * s), (0.42 * s, 0.70 * s), (0.80 * s, 0.28 * s)]
    pygame.draw.lines(surf, ICON_COLOR, False,
                      [(int(x), int(y)) for x, y in pts], int(0.09 * s))
    pygame.draw.circle(surf, ICON_COLOR, (int(0.5 * s), int(0.5 * s)),
                       int(0.40 * s), int(0.07 * s))


def _icon_calendar(surf, s):
    x0, y0 = int(0.20 * s), int(0.26 * s)
    w, h = int(0.60 * s), int(0.50 * s)
    pygame.draw.rect(surf, ICON_COLOR, (x0, y0, w, h), int(0.07 * s))
    for yy in (int(0.40 * s), int(0.52 * s), int(0.64 * s)):
        pygame.draw.line(surf, ICON_COLOR, (x0, yy), (x0 + w, yy), int(0.05 * s))
    for xx in (int(0.33 * s), int(0.48 * s), int(0.63 * s)):
        pygame.draw.line(surf, ICON_COLOR, (xx, y0), (xx, y0 + h), int(0.05 * s))
    for xx in (int(0.30 * s), int(0.70 * s)):
        pygame.draw.line(surf, ICON_COLOR, (xx, int(0.18 * s)), (xx, int(0.30 * s)),
                         int(0.08 * s))


def _icon_about(surf, s):
    c = (int(0.5 * s), int(0.5 * s))
    pygame.draw.circle(surf, ICON_COLOR, c, int(0.38 * s), int(0.08 * s))
    pygame.draw.circle(surf, ICON_COLOR, (c[0], int(0.30 * s)),
                       int(0.09 * s), 0)
    line = pygame.Rect(c[0] - int(0.05 * s), int(0.46 * s),
                       int(0.10 * s), int(0.26 * s))
    pygame.draw.rect(surf, ICON_COLOR, line)


def _icon_fullscreen(surf, s):
    pygame.draw.line(surf, ICON_COLOR, (int(0.22 * s), int(0.24 * s)),
                     (int(0.44 * s), int(0.24 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.22 * s), int(0.24 * s)),
                     (int(0.22 * s), int(0.46 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.78 * s), int(0.24 * s)),
                     (int(0.56 * s), int(0.24 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.78 * s), int(0.24 * s)),
                     (int(0.78 * s), int(0.46 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.22 * s), int(0.76 * s)),
                     (int(0.44 * s), int(0.76 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.22 * s), int(0.76 * s)),
                     (int(0.22 * s), int(0.54 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.78 * s), int(0.76 * s)),
                     (int(0.56 * s), int(0.76 * s)), int(0.07 * s))
    pygame.draw.line(surf, ICON_COLOR, (int(0.78 * s), int(0.76 * s)),
                     (int(0.78 * s), int(0.54 * s)), int(0.07 * s))


def _icon_fit(surf, s):
    for x in (int(0.24 * s), int(0.76 * s)):
        pygame.draw.line(surf, ICON_COLOR, (x, int(0.20 * s)), (x, int(0.80 * s)),
                         int(0.06 * s))
    for y in (int(0.20 * s), int(0.80 * s)):
        pygame.draw.line(surf, ICON_COLOR, (int(0.24 * s), y), (int(0.76 * s), y),
                         int(0.06 * s))
    pygame.draw.circle(surf, ICON_COLOR, (int(0.5 * s), int(0.5 * s)),
                       int(0.13 * s), int(0.07 * s))


def _icon_power(surf, s):
    c = (int(0.5 * s), int(0.5 * s))
    pygame.draw.circle(surf, ICON_COLOR, c, int(0.32 * s), int(0.08 * s))
    pygame.draw.line(surf, ICON_COLOR, (c[0], int(0.16 * s)),
                     (c[0], int(0.5 * s)), int(0.08 * s))


class InputBox:
    def __init__(self, rect, text="", numeric=True):
        self.rect = pygame.Rect(rect)
        self.text = text
        self.active = False
        self.numeric = numeric

    def handle_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN:
            self.active = self.rect.collidepoint(event.pos)
            return
        if event.type == pygame.KEYDOWN and self.active:
            if event.key == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            elif event.key == pygame.K_RETURN:
                self.active = False
            elif event.key == pygame.K_MINUS:
                if self.text == "" or self.text[0] != "-":
                    self.text = "-" + self.text
            elif event.unicode and event.unicode in "0123456789.-":
                self.text += event.unicode


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------
class MoonApp:
    def __init__(self, size=None):
        pygame.init()
        pygame.font.init()
        self.fullscreen = False
        self.window_size = size
        self._open_window()

        self.ctx = moderngl_create_context()
        self.S = min(self.W / LO_W, self.H / LO_H)
        self.sx = lambda v: int(round(v * self.S))
        self.bar_h = self.sx(LO_BAR_H)
        self.panel_w = self.sx(LO_PANEL_W)
        self.canvas_w = self.W - self.panel_w
        self.canvas_h = self.H - self.bar_h
        self.scene = Scene(self.ctx, self.canvas_w, self.canvas_h)
        self.cam = Camera(self.canvas_w / max(1, self.canvas_h))

        self.date = datetime.datetime.now().replace(hour=0, minute=0,
                                                    second=0, microsecond=0)
        self.lat, self.lon, self.tz = 30.90, 75.85, 5.5
        self.city = "Ludhiana, India"
        self.view = "sight"
        self.show_setup = False
        self.show_about = False
        self.show_dates = False
        self.dates_data = None

        self.reason = None
        self.frac = 0.0
        self.realtime = True
        self.advance = True
        self.speed = 1.0
        self.dragging_slider = False

        self.report_key = None
        self.report = None
        self.live = None
        self.live_ts = 0.0
        self.verify = {"hz_state": "idle", "hz": None, "error": None}
        self.verify_key = None

        self.caches = {}
        self.crescent_cache = {}
        self.pressed_btn = None
        self.hover_btn = None
        self.cursor = None

        self.rebuild_geometry()
        self.refresh(force=True)
        pygame.display.set_caption("Moon Watch - 3D Moon Sighting System")

    # ----------------------------------------------------------- window / ctx
    def _open_window(self):
        if self.fullscreen:
            info = pygame.display.Info()
            w, h = info.current_w, info.current_h
            flags = pygame.FULLSCREEN
        else:
            info = pygame.display.Info()
            dw, dh = info.current_w, info.current_h
            if self.window_size:
                w, h = self.window_size
            else:
                # windowed default: largest 16:9 layout that fits the desktop
                # with some margin, so the OS chrome and taskbar stay visible.
                maxw = max(640, int(dw * 0.94))
                maxh = max(480, int(dh * 0.90))
                sc = min(maxw / LO_W, maxh / LO_H)
                w, h = max(640, int(LO_W * sc)), max(480, int(LO_H * sc))
                w = min(w, dw)
                h = min(h, dh)
            flags = pygame.RESIZABLE
        self.screen = pygame.display.set_mode((w, h), flags)
        self.W, self.H = self.screen.get_size()

    @staticmethod
    def ctx_factory():
        import moderngl
        return moderngl.create_context(standalone=True, require=330)

    def rebuild_geometry(self):
        self.S = min(self.W / LO_W, self.H / LO_H)
        self.sx = lambda v: int(round(v * self.S))
        self.bar_h = self.sx(LO_BAR_H)
        self.panel_w = self.sx(LO_PANEL_W)
        self.canvas_w = self.W - self.panel_w
        self.canvas_h = self.H - self.bar_h
        self._build_fonts()
        self._build_surfaces()
        self._build_icons()
        self._build_buttons()
        self.slider_band = pygame.Rect(self.sx(24),
                                       self.sx(LO_CANVAS_H - 132),
                                       self.canvas_w - self.sx(48),
                                       self.sx(132))
        self.slider_track = pygame.Rect(self.slider_band.left + self.sx(12),
                                        self.slider_band.top + self.sx(84),
                                        self.slider_band.width - self.sx(24),
                                        self.sx(8))
        self._build_slider_buttons()
        self.cam.set_aspect(self.canvas_w / max(1, self.canvas_h))
        self.scene.resize(self.canvas_w, self.canvas_h)

    def _build_fonts(self):
        def f(px):
            for name in ("bahnschrift", "segoeui", "segoe ui", "consolas"):
                try:
                    return pygame.font.SysFont(name, px)
                except Exception:
                    continue
            return pygame.font.Font(None, px)
        g = self.sx
        self.f_title = f(g(32))
        self.f_section = f(g(22))
        self.f_body = f(g(17))
        self.f_small = f(g(14))
        self.f_tiny = f(g(12))
        self.f_big = f(g(26))
        self.f_clock = f(g(40))
        self.f_led = f(g(12))
        self.f_tooltip = f(g(13))

    def _build_surfaces(self):
        self.title_surf = self.neon("MOON WATCH", self.f_title, C_CYAN)
        star_rng = random.Random(11)
        self.stars = [(star_rng.randrange(self.canvas_w),
                       star_rng.randrange(self.canvas_h),
                       star_rng.choice((1, 1, 1, 2)),
                       star_rng.random() * math.tau) for _ in range(160)]
        ss = pygame.Surface((self.canvas_w, self.canvas_h), pygame.SRCALPHA)
        for y in range(0, self.canvas_h, 4):
            pygame.draw.line(ss, (0, 0, 0, 18), (0, y), (self.canvas_w, y))
        self.scanlines = ss

        p = pygame.Surface((self.panel_w, self.canvas_h), pygame.SRCALPHA)
        for y in range(0, self.canvas_h, 4):
            pygame.draw.line(p, (0, 0, 0, 24), (0, y), (self.panel_w, y))
        self.panel_scan = p

        dw = self.panel_w - self.sx(48)
        self.divider = pygame.Surface((dw, 2), pygame.SRCALPHA)
        for x in range(dw):
            t = x / max(1, dw - 1)
            pygame.draw.line(self.divider, (0, 232, 255, int(150 * (1 - t))),
                             (x, 0), (x, 1))

        self.taskbar_grad = pygame.Surface((self.W, self.bar_h))
        top, bottom = (12, 18, 44), (5, 8, 22)
        for y in range(self.bar_h):
            t = y / max(1, self.bar_h - 1)
            pygame.draw.line(self.taskbar_grad,
                             lerp_color(top, bottom, t), (0, y), (self.W, y))

        self.button_glow = pygame.Surface(
            (self.sx(70) + 14, self.sx(70) + 14), pygame.SRCALPHA)
        pygame.draw.rect(self.button_glow, (0, 232, 255, 36),
                         (3, 3, self.sx(70) + 8, self.sx(70) + 8),
                         border_radius=self.sx(18))
        pygame.draw.rect(self.button_glow, (0, 232, 255, 70),
                         (7, 7, self.sx(70), self.sx(70)),
                         border_radius=self.sx(16))

    def _build_icons(self):
        def mk(painter):
            big = pygame.Surface((104, 104), pygame.SRCALPHA)
            painter(big, 104)
            return pygame.transform.smoothscale(big, (self.sx(26), self.sx(26)))
        self.icons = {
            "prev": mk(_icon_prev), "next": mk(_icon_next),
            "today": mk(_icon_today), "setup": mk(_icon_gear),
            "sight": mk(_icon_crescent), "live": mk(_icon_live),
            "verify": mk(_icon_check), "calendar": mk(_icon_calendar),
            "about": mk(_icon_about), "fullscreen": mk(_icon_fullscreen),
            "fit": mk(_icon_fit), "quit": mk(_icon_power),
        }

    def _build_buttons(self):
        btn = self.sx(62)
        gap = self.sx(8)
        defs = [
            ("prev", "prev", "Previous day"),
            ("next", "next", "Next day"),
            ("today", "today", "Back to today (live)"),
            ("setup", "setup", "Date & location"),
            ("sight", "sight", "Moon sighting"),
            ("live", "live", "Live Sun-Earth-Moon view"),
            ("verify", "verify", "Verify our math (NASA HORIZONS)"),
            ("dates", "calendar", "Ramadan & Eid dates"),
            ("about", "about", "About"),
            ("fit", "fit", "Reset 3D view (R)"),
            ("fullscreen", "fullscreen", "Fullscreen (F11)"),
            ("quit", "quit", "Quit the app"),
        ]
        btns = []
        x = self.sx(96)
        y = self.canvas_h + (self.bar_h - btn) // 2
        for bid, icon, tip in defs:
            btns.append({"id": bid, "icon": icon, "tip": tip,
                         "rect": pygame.Rect(x, y, btn, btn)})
            x += btn + gap
        self.buttons = btns

    def _build_slider_buttons(self):
        band = self.slider_band
        sz = self.sx(52)
        gap = self.sx(8)
        labels = ["PLAY", "NOW", "SUNSET", "1x"]
        tips = [
            "Play / pause the sim clock (space)",
            "Jump to real current time",
            "Snap to sunset of this date",
            "Simulation speed (1x / 8x / 32x)",
        ]
        btns = []
        x = band.left + self.sx(12)
        y = band.top + self.sx(12)
        for lab, tip in zip(labels, tips):
            btns.append({"id": lab.lower(), "icon": None, "tip": tip,
                         "label": lab, "rect": pygame.Rect(x, y, sz, sz)})
            x += sz + gap
        self.slider_btns = btns

    # ----------------------------------------------------------- fonts / text
    def get_font(self, px):
        for name in ("bahnschrift", "segoeui", "segoe ui", "consolas"):
            try:
                return pygame.font.SysFont(name, px)
            except Exception:
                continue
        return pygame.font.Font(None, px)

    def neon(self, text, font, color):
        base = font.render(text, True, color)
        w, h = base.get_size()
        out = pygame.Surface((w + 12, h + 12), pygame.SRCALPHA)
        small = pygame.transform.smoothscale(base, (max(1, w // 2),
                                                    max(1, h // 2)))
        blur = pygame.transform.smoothscale(small, (w, h))
        blur.set_alpha(110)
        out.blit(blur, (6, 6))
        out.blit(base, (6, 6))
        return out

    def cached(self, key, font, text, color):
        item = self.caches.get((key, text, color))
        if item is None:
            item = font.render(text, True, color)
            self.caches[(key, text, color)] = item
            if len(self.caches) > 4000:
                self.caches.clear()
        return item

    def wrap_text(self, text, font, max_w):
        words = text.split(" ")
        lines, cur = [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if font.size(trial)[0] <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    # ----------------------------------------------------------- computation
    def refresh(self, force=False):
        key = (self.date.toordinal(), self.lat, self.lon, self.tz)
        if not force and key == self.report_key:
            return
        self.report_key = key
        self.report = astronomy.evening_report(self.date, self.lat, self.lon,
                                               self.tz)
        if self.verify["hz_state"] == "done":
            self.verify["hz_state"] = "stale"

    def get_scene_now(self):
        return (self.date - datetime.timedelta(hours=self.tz)
                + datetime.timedelta(days=self.frac))

    def advance_clock(self, dt):
        if not self.advance:
            return
        if self.realtime:
            now_utc = datetime.datetime.now(
                datetime.timezone.utc).replace(tzinfo=None)
            local = now_utc + datetime.timedelta(hours=self.tz)
            self.date = local.replace(hour=0, minute=0, second=0, microsecond=0)
            second = self.date + datetime.timedelta(days=1)
            self.frac = (local - self.date).total_seconds() / (
                second - self.date).total_seconds()
        else:
            self.frac += self.speed * dt / 86400.0
            if self.frac >= 1.0:
                self.frac -= 1.0
                self.date += datetime.timedelta(days=1)
                self.reason = None
            elif self.frac < 0.0:
                self.frac += 1.0
                self.date -= datetime.timedelta(days=1)

    def start_verify(self):
        if self.verify["hz_state"] == "running":
            return
        self.verify_key = (self.date.toordinal(), self.lat, self.lon, self.tz)
        self.verify["hz_state"] = "running"

        def work():
            try:
                res = verification.ephemeris_check(self.date, self.lat,
                                                   self.lon, self.tz)
                if self.verify_key != (self.date.toordinal(), self.lat,
                                       self.lon, self.tz):
                    self.verify["hz_state"] = "stale"
                    return
                self.verify["hz"] = res
                self.verify["hz_state"] = "done"
                self.verify["error"] = None
            except Exception as exc:
                self.verify["hz"] = {"ok": False, "error": str(exc)}
                self.verify["hz_state"] = "error"
                self.verify["error"] = str(exc)
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------- actions
    def activate(self, bid):
        if bid == "prev":
            self.date -= datetime.timedelta(days=1)
            self.realtime = False
            self._snap_sunset()
        elif bid == "next":
            self.date += datetime.timedelta(days=1)
            self.realtime = False
            self._snap_sunset()
        elif bid == "today":
            self.realtime = True
            self.advance = True
            self.refresh(force=True)
        elif bid == "setup":
            self.show_setup = not self.show_setup
            self.show_about = False
            self.show_dates = False
            self.build_inputs()
        elif bid in ("sight", "live", "verify"):
            self.view = bid
            self.show_setup = False
            self.show_about = False
            self.show_dates = False
            if bid == "verify" and self.verify["hz_state"] in ("idle",
                                                               "stale",
                                                               "error"):
                self.start_verify()
        elif bid == "about":
            self.show_about = not self.show_about
            self.show_dates = False
        elif bid == "dates":
            self.show_dates = not self.show_dates
            self.show_about = False
            self.show_setup = False
            if self.show_dates:
                self.dates_data = islamic.events(self.lat, self.lon, self.tz)
        elif bid == "fit":
            self.cam.reset()
        elif bid == "fullscreen":
            self.toggle_fullscreen()
        elif bid == "quit":
            pygame.event.post(pygame.event.Event(pygame.QUIT))
        elif bid == "play":
            self.advance = not self.advance
            if self.advance and not self.realtime:
                self.realtime = False
        elif bid == "now":
            self.realtime = True
            self.advance = True
        elif bid == "sunset":
            self.realtime = False
            self._snap_sunset()
        elif bid == "1x":
            self.speed = {1.0: 8.0, 8.0: 32.0, 32.0: 1.0}[self.speed]
            self._build_slider_buttons()

    def _snap_sunset(self):
        self.refresh()
        if not self.report or self.report["sunset"] is None:
            self.frac = 0.5
            return
        sunset = self.report["sunset"]
        self.frac = sunset.hour / 24.0 + sunset.minute / 1440.0
        if self.frac >= 1.0:
            self.frac = 0.9999

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        self._open_window()
        self.rebuild_geometry()
        self.refresh(force=True)

    def button_at(self, mx, my):
        for b in self.buttons:
            if b["rect"].collidepoint(mx, my):
                return b
        return None

    def slider_button_at(self, mx, my):
        for b in self.slider_btns:
            if b["rect"].collidepoint(mx, my):
                return b
        return None

    # --------------------------------------------------------------- helpers
    def slider_frac_from_x(self, x):
        t = self.slider_track
        f = (x - t.left) / max(1, t.width - 1)
        return max(0.0, min(0.9999, f))

    def _coord_str(self):
        return "%.2f°N, %.2f°E, UTC%+.0f" % (self.lat, self.lon, self.tz)

    def _fmt_age(self, hours):
        if hours is None:
            return "-"
        days = int(hours) // 24
        hrs = int(hours) % 24
        if days and hrs:
            return "%dd %dh" % (days, hrs)
        if days:
            return "%dd" % days
        return "%.1fh" % hours

    def _verdict(self):
        if self.report is None:
            return "NO SUNSET", C_AMBER
        r = self.report
        if r["zone"] in ("A", "B"):
            return "CRESCENT VISIBLE", C_GREEN
        if r["zone"] == "C" or r["mabims"] or r["danjon"]:
            return "BORDERLINE", C_AMBER
        return "NOT VISIBLE", C_RED

    def _phase_name(self, e):
        return phase_name(e)

    def compute_live(self):
        now_utc = datetime.datetime.now(
            datetime.timezone.utc).replace(tzinfo=None)
        st = compute_state(now_utc, self.lat, self.lon, self.tz)
        local = now_utc + datetime.timedelta(hours=self.tz)
        rise = set_ = None
        try:
            moon = astronomy.Moon(year=local.year, month=local.month,
                                  day=local.day, hour=0, minute=0, UT=self.tz,
                                  dst=0, longtitude=self.lon, latitude=self.lat)
            rise, set_ = moon.moonriseset()
        except Exception:
            pass
        st.update({"phase": self._phase_name(st["signed_e"]),
                   "moonrise": rise, "moonset": set_, "local": local})
        return st

    # ------------------------------------------------------------------ run
    def run(self):
        clock = pygame.time.Clock()
        running = True
        dt = 0.0
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif self.show_setup:
                    self.handle_setup_event(event)
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        if self.show_about or self.show_dates:
                            self.show_about = False
                            self.show_dates = False
                        elif self.dragging_slider:
                            self.dragging_slider = False
                    elif event.key in (pygame.K_i,):
                        self.show_about = not self.show_about
                        self.show_dates = False
                    elif event.key == pygame.K_d:
                        self.activate("dates")
                    elif event.key == pygame.K_r:
                        self.cam.reset()
                    elif event.key == pygame.K_SPACE:
                        self.activate("play")
                    elif event.key == pygame.K_n:
                        self.activate("now")
                    elif event.key in (pygame.K_1, pygame.K_s):
                        self.activate("sight")
                    elif event.key in (pygame.K_2, pygame.K_l):
                        self.activate("live")
                    elif event.key in (pygame.K_3, pygame.K_v):
                        self.activate("verify")
                    elif event.key == pygame.K_LEFT:
                        self.activate("prev")
                    elif event.key == pygame.K_RIGHT:
                        self.activate("next")
                    elif event.key == pygame.K_t:
                        self.activate("today")
                    elif event.key == pygame.K_F11:
                        self.toggle_fullscreen()
                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if event.button == 1:
                        sb = self.slider_button_at(*event.pos)
                        if sb:
                            self.activate(sb["id"])
                        elif self.slider_track.collidepoint(event.pos):
                            self.dragging_slider = True
                            self.realtime = False
                            self.frac = self.slider_frac_from_x(event.pos[0])
                        else:
                            b = self.button_at(*event.pos)
                            if b:
                                self.pressed_btn = b["id"]
                            else:
                                pygame.mouse.get_rel()
                elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                    if self.pressed_btn:
                        b = self.button_at(*event.pos)
                        if b and b["id"] == self.pressed_btn:
                            self.activate(self.pressed_btn)
                        self.pressed_btn = None
                    self.dragging_slider = False
                elif event.type == pygame.MOUSEMOTION:
                    if self.dragging_slider and event.buttons[0]:
                        self.realtime = False
                        self.frac = self.slider_frac_from_x(event.pos[0])
                    elif event.buttons[0]:
                        dx, dy = pygame.mouse.get_rel()
                        self.cam.yaw -= dx * 0.006
                        self.cam.pitch = max(-1.4, min(1.4,
                                                       self.cam.pitch + dy * 0.006))
                elif event.type == pygame.MOUSEWHEEL:
                    self.cam.dist = max(3.5, min(60.0,
                                                 self.cam.dist * (0.88 if event.y > 0
                                                                  else 1.13)))
                elif event.type == pygame.VIDEORESIZE:
                    self.W, self.H = event.w, event.h
                    self.rebuild_geometry()
                    self.refresh(force=True)

            self.hover_btn = self.button_at(*pygame.mouse.get_pos())
            want = pygame.SYSTEM_CURSOR_ARROW
            if self.hover_btn or self.slider_button_at(*pygame.mouse.get_pos()):
                want = pygame.SYSTEM_CURSOR_HAND
            if want != self.cursor:
                self.cursor = want
                try:
                    pygame.mouse.set_cursor(want)
                except pygame.error:
                    pass

            self.advance_clock(dt)
            now_utc = self.get_scene_now()
            state = compute_state(now_utc, self.lat, self.lon, self.tz)
            self.scene.update_ring(state)

            view = self.cam.view()
            proj = self.cam.proj()
            data = render(self.ctx, self.scene, state, self.cam, view, proj)
            surf = to_surface(data, self.canvas_w, self.canvas_h)
            self.draw_viewport(surf, state)
            self.screen.blit(surf, (0, 0))

            self.draw_panel()
            self.draw_taskbar()
            self.draw_tooltip()
            if self.show_setup:
                self.draw_setup_modal()
            if self.show_about:
                self.draw_about()
            if self.show_dates:
                self.draw_dates()
            pygame.display.flip()
            dt = clock.tick(FPS) / 1000.0
        pygame.quit()

    # ------------------------------------------------------- viewport chrome
    def draw_viewport(self, surf, state):
        g = self.sx
        surf.blit(self.scanlines, (0, 0))
        tick = pygame.time.get_ticks() * 0.002
        for x, y, size, phase in self.stars:
            a = int(60 + 120 * (0.5 + 0.5 * math.sin(tick + phase)))
            pygame.draw.circle(surf, (a, a, min(255, a + 24)), (x, y), size)

        surf.blit(self.title_surf, (g(28), g(14)))
        sub = self.cached("top", self.f_body,
                          "3D  SUN  ·  EARTH  ·  MOON  ephemeris", C_DIM)
        surf.blit(sub, (g(32), g(56)))

        t = state["local"]
        clock = self.f_clock.render("%02d:%02d:%02d"
                                    % (t.hour, t.minute, t.second),
                                    True, C_GREEN)
        surf.blit(clock, (self.canvas_w - clock.get_width() - g(28), g(12)))
        date = self.cached("top", self.f_small, t.strftime("%A, %d %B %Y"),
                           C_TEXT)
        surf.blit(date, (self.canvas_w - date.get_width() - g(28), g(62)))
        jd = state["jd"]
        jed = self.cached("top", self.f_tiny,
                          "JED %016.5f   UTC %+03d:%02d"
                          % (jd, int(self.tz), int(round((self.tz % 1) * 60))),
                          C_DIM)
        surf.blit(jed, (self.canvas_w - jed.get_width() - g(28), g(86)))

        if self.realtime and self.advance:
            tag, tcol = "LIVE", C_CYAN
        elif not self.advance:
            tag, tcol = "PAUSED", C_AMBER
        else:
            tag, tcol = "SIM %gx" % self.speed, C_AMBER
        tagimg = self.cached("top", self.f_small, tag, tcol)
        surf.blit(tagimg, (self.canvas_w - tagimg.get_width() - g(28), g(112)))

        help_line = self.cached("top", self.f_tiny,
                                "drag rotate · wheel zoom · R reset · space pause",
                                C_DIM)
        surf.blit(help_line, (self.canvas_w - help_line.get_width() - g(28),
                              self.canvas_h - g(168)))

        lx = self.canvas_w // 2
        leg = self.f_tiny
        items = [("— green ring: moon above horizon", C_GREEN)]
        imgs = [self.cached("top", leg, text, col) for text, col in items]
        total = sum(i.get_width() for i in imgs) + g(20) * (len(imgs) - 1)
        x = lx - total // 2
        for img in imgs:
            surf.blit(img, (x, g(16)))
            x += img.get_width() + g(20)

        col = (0, 190, 255)
        L = int(self.canvas_h * 0.02)
        corners = [(g(10), g(10)), (self.canvas_w - g(10), g(10))]
        for (ax, ay) in corners:
            bx, by = (ax + L, ay) if ax < self.canvas_w // 2 else (ax - L, ay)
            cx, cy = (ax, ay + L) if ax < self.canvas_w // 2 else (ax, ay - L)
            pygame.draw.line(surf, col, (ax, ay), (bx, by), 2)
            pygame.draw.line(surf, col, (ax, ay), (cx, cy), 2)

        # sun/moon alt-az strip on the left edge of the viewport
        alt = "SUN alt %+5.1f°  az %6.1f°    MOON alt %+5.1f°  az %6.1f°  ·  %s  %.1f%%"
        line = self.cached("top", self.f_small,
                           alt % (state["s_alt"], state["s_az"],
                                  state["m_alt"], state["m_az"],
                                  self._phase_name(state["signed_e"]),
                                  state["illum"] * 100), C_DIM)
        surf.blit(line, (g(30), self.canvas_h - g(200)))

        self.draw_time_slider(surf, state)

    def draw_time_slider(self, surf, state):
        g = self.sx
        band = self.slider_band
        track = self.slider_track
        pygame.draw.rect(surf, (14, 20, 46), band, border_radius=g(10))
        pygame.draw.rect(surf, (52, 70, 130), band, 1, border_radius=g(10))
        pygame.draw.line(surf, (40, 60, 110), (band.left + g(12), band.top),
                         (band.right - g(12), band.top), 1)

        for b in self.slider_btns:
            if b["id"] == "play":
                lab = "▶" if not self.advance else "Ⅱ"
            elif b["id"] == "1x":
                lab = "%gx" % self.speed
            else:
                lab = b["label"]
            col = C_CYAN if b["id"] == "play" and self.advance else C_TEXT
            pygame.draw.rect(surf, (24, 34, 70), b["rect"], border_radius=g(8))
            pygame.draw.rect(surf, C_CYAN_DIM, b["rect"], 1, border_radius=g(8))
            img = self.f_small.render(lab, True, col)
            surf.blit(img, img.get_rect(center=b["rect"].center))

        local = state["local"]
        ttext = "%02d:%02d:%02d" % (local.hour, local.minute, local.second)
        cimg = self.f_clock.render(ttext, True, C_GREEN)
        cx = self.slider_btns[-1]["rect"].right + g(20)
        cy = band.top + g(10)
        surf.blit(cimg, (cx, cy))
        cx += cimg.get_width() + g(16)
        ddate = self.cached("slide", self.f_small,
                            local.strftime("%d %b %Y"), C_TEXT)
        surf.blit(ddate, (cx, cy + g(2)))
        if self.report and self.report["sunset"] is not None:
            sst = self.cached("slide", self.f_tiny,
                              "sunset %s" % fmt_time(self.report["sunset"]),
                              C_AMBER)
            surf.blit(sst, (cx, cy + g(20)))
        elif self.report is not None:
            nst = self.cached("slide", self.f_tiny,
                              "no sunset this date", C_DIM)
            surf.blit(nst, (cx, cy + g(20)))

        pygame.draw.rect(surf, (60, 84, 150), track, border_radius=g(4))
        tx = track.left + int(self.frac * (track.width - 1))
        pygame.draw.circle(surf, (60, 84, 150), (tx, track.centery),
                           int(track.height * 2.2))
        pygame.draw.circle(surf, C_CYAN, (tx, track.centery),
                           int(track.height * 1.4))
        pygame.draw.circle(surf, (255, 255, 255), (tx, track.centery),
                           int(track.height * 0.6))

        for ff, label in ((0.0, "00:00"), (0.25, "06:00"), (0.5, "12:00"),
                          (0.75, "18:00"), (1.0, "24:00")):
            x = track.left + int(ff * track.width)
            if ff == 0.0:
                x = track.left
            elif ff == 1.0:
                x = track.right
            img = self.f_tiny.render(label, True, C_DIM)
            surf.blit(img, img.get_rect(midbottom=(x, band.bottom - g(6))))

        if self.dragging_slider:
            mins = int(self.frac * 1440)
            ft = "%02d:%02d" % (mins // 60, mins % 60)
            img = self.f_body.render(ft, True, C_TEXT)
            surf.blit(img, img.get_rect(midbottom=(tx, track.top - g(6))))

    # ------------------------------------------------------------- panel
    def draw_panel(self):
        g = self.sx
        surf = pygame.Surface((self.panel_w, self.canvas_h), pygame.SRCALPHA)
        surf.fill(PANEL_FILL)
        pygame.draw.line(surf, C_CYAN, (1, 0), (1, self.canvas_h), 2)
        surf.blit(self.title_surf, (g(20), g(14)))
        sub = self.cached("panel", self.f_small, "Moon sighting system · 3D",
                          C_DIM)
        surf.blit(sub, (g(24), g(52)))
        div = self.cached("panel", self.f_tiny,
                          "horizon-true solar & lunar ephemeris", C_DIM)
        surf.blit(div, (g(24), g(72)))
        surf.blit(self.divider, (g(24), g(94)))

        if self.view == "sight":
            self._panel_sight(surf)
        elif self.view == "live":
            self._panel_live(surf)
        else:
            self._panel_verify(surf)

        surf.blit(self.panel_scan, (0, 0))
        self.screen.blit(surf, (self.canvas_w, 0))

    def _panel_sight(self, surf):
        g = self.sx
        pad = g(24)
        y = g(106)
        if self.report:
            cx, cy, r = self.panel_w - g(64), g(52), g(28)
            pygame.draw.circle(surf, (8, 12, 30), (cx, cy), r + 4)
            pygame.draw.circle(surf, (40, 60, 100), (cx, cy), r + 4, 1)
            self.draw_crescent(surf, cx, cy, r, self.report["illum"],
                               self.report["pa"] - 90, MOON_LIT, MOON_DARK)
        date_img = self.cached("panel", self.f_section,
                               fmt_date(self.date), C_TEXT)
        surf.blit(date_img, (pad, y))
        y += g(30)
        loc = self.cached("panel", self.f_body,
                          "%s  %s" % (self.city, self._coord_str()), C_DIM)
        surf.blit(loc, (pad, y))
        y += g(36)

        verdict, vcol = self._verdict()
        banner = self.neon(verdict, self.f_big, vcol)
        surf.blit(banner, (pad - g(4), y))
        y += banner.get_height() + g(6)
        if self.report:
            zl = self.cached(
                "panel", self.f_small,
                "Odeh zone %s - %s" % (self.report["zone"],
                                       self.report["zone_label"]), vcol)
            surf.blit(zl, (pad, y))
            y += zl.get_height() + g(16)

        surf.blit(self.divider, (pad, y))
        y += g(16)
        if self.report is None:
            msg = self.cached("panel", self.f_body,
                              "No sunset on this date here.", C_AMBER)
            surf.blit(msg, (pad, y))
            return

        rows = [
            ("Sunset", fmt_time(self.report["sunset"])),
            ("Moonset", fmt_time(self.report["moonset"])),
            ("Lag", "%.0f min" % self.report["lag"] if
             self.report["lag"] is not None else
             ("above horizon all evening" if self.report["m_alt_sunset"] > 0
              else "moon already set")),
            ("Best time", fmt_time(self.report["best"])),
            ("Moon age", self._fmt_age(self.report["age_sunset"])),
            ("Illumination", "%.1f %%" % (self.report["illum"] * 100)),
            ("Arc of light", "%.2f°" % self.report["arc_l_sunset"]),
            ("Moon altitude", "%.2f°" % self.report["m_alt_sunset"]),
            ("Arc of vision", "%.2f°" % self.report["arc_v"]),
            ("Crescent width", "%.2f'" % self.report["w"]),
        ]
        for label, value in rows:
            lbl = self.cached("panel", self.f_tiny, label, C_CYAN_DIM)
            val = self.cached("panel", self.f_small, value, C_TEXT)
            surf.blit(lbl, (pad, y))
            surf.blit(val, (pad + g(118), y))
            y += g(22)
        y += g(8)
        surf.blit(self.divider, (pad, y))
        y += g(16)

        crit = [
            ("MABIMS 2023", self.report["mabims"],
             "ArcL>=%.1f & alt>=%.1f" % (MABIMS_ARCL, MABIMS_ALT)),
            ("Danjon", self.report["danjon"], "ArcL>=%.1f" % DANJON_ARCL),
            ("Odeh 2006", self.report["zone"] in ("A", "B", "C"),
             "zone %s" % self.report["zone"]),
        ]
        for name, ok, note in crit:
            col = C_GREEN if ok else C_RED
            pygame.draw.circle(surf, col, (pad + g(5), y + g(7)), g(5))
            nm = self.cached("panel", self.f_small, name, C_TEXT)
            surf.blit(nm, (pad + g(18), y))
            st = self.cached("panel", self.f_tiny,
                             "PASS" if ok else "FAIL", col)
            surf.blit(st, (pad + g(18), y + g(18)))
            nt = self.cached("panel", self.f_tiny, note, C_DIM)
            surf.blit(nt, (pad + g(96), y + g(18)))
            y += g(48)

        surf.blit(self.divider, (pad, y))
        y += g(16)
        head = self.cached("panel", self.f_small, "IN PLAIN WORDS", C_CYAN)
        surf.blit(head, (pad, y))
        y += g(24)
        text = " ".join(self.plain_summary())
        for line in self.wrap_text(text, self.f_tiny,
                                   self.panel_w - pad * 2 - g(8)):
            it = self.cached("panel", self.f_tiny, line, C_DIM)
            surf.blit(it, (pad, y))
            y += g(16)

    def _panel_live(self, surf):
        g = self.sx
        pad = g(24)
        y = g(106)
        if self.live is None or time.time() - self.live_ts >= 5.0:
            self.live = self.compute_live()
            self.live_ts = time.time()
        d = self.live
        now = datetime.datetime.now()
        clock = self.f_clock.render("%02d:%02d:%02d"
                                    % (now.hour, now.minute, now.second),
                                    True, C_GREEN)
        surf.blit(clock, (pad, y))
        y += g(30)
        st = self.cached("panel", self.f_tiny,
                         "local time (updates every 5 s)", C_DIM)
        surf.blit(st, (pad, y))
        y += g(24)
        surf.blit(self.divider, (pad, y))
        y += g(14)

        up = d["m_alt"] > 0.0
        rows = [
            ("Sun alt", "%.1f°  az %.1f°" % (d["s_alt"], d["s_az"])),
            ("Moon alt", "%.1f°  az %.1f°" % (d["m_alt"], d["m_az"])),
            ("Moon now", "UP" if up else "BELOW horizon"),
            ("Phase", d["phase"]),
            ("Moon age", self._fmt_age(d["age_h"])),
            ("Illumination", "%.1f %%" % (d["illum"] * 100)),
            ("Elongation", "%.2f°" % d["elong"]),
            ("Sun distance", "%.4f AU" % d["sun_dist_au"]),
            ("Moon distance", "%.0f x10^3 km"
             % (d["dist_m_er"] * 6378.0 / 1000.0)),
            ("Moonrise", fmt_time(d["moonrise"])),
            ("Moonset", fmt_time(d["moonset"])),
        ]
        for label, value in rows:
            lbl = self.cached("panel", self.f_tiny, label, C_CYAN_DIM)
            val = self.cached("panel", self.f_small, value, C_TEXT)
            surf.blit(lbl, (pad, y))
            surf.blit(val, (pad + g(140), y))
            y += g(22)
        y += g(8)
        if y + g(120) >= self.canvas_h:
            return
        surf.blit(self.divider, (pad, y))
        y += g(16)

        head = self.cached("panel", self.f_small,
                           "TONIGHT'S SUNSET VERDICT", C_CYAN)
        surf.blit(head, (pad, y))
        y += g(28)
        if self.report is None:
            msg = self.cached("panel", self.f_body,
                              "No sunset today here.", C_AMBER)
            surf.blit(msg, (pad, y))
            return
        verdict, vcol = self._verdict()
        banner = self.neon(verdict, self.f_big, vcol)
        surf.blit(banner, (pad - g(4), y))
        y += banner.get_height() + g(4)
        zl = self.cached("panel", self.f_small,
                         "Odeh zone %s - %s" % (self.report["zone"],
                                                self.report["zone_label"]),
                         vcol)
        surf.blit(zl, (pad, y))

    def _panel_verify(self, surf):
        g = self.sx
        pad = g(24)
        y = g(106)
        head = self.cached("panel", self.f_section,
                           "NASA · JPL HORIZONS", C_CYAN)
        surf.blit(head, (pad, y))
        y += g(28)
        sub = self.cached("panel", self.f_tiny,
                          "our sunset / moonset / moon-at-sunset values "
                          "vs the official ephemeris", C_DIM)
        surf.blit(sub, (pad, y))
        y += g(18)
        surf.blit(self.divider, (pad, y))
        y += g(14)

        cols = [("", g(150)), ("OURS", g(120)), ("NASA", g(120)), ("", g(34))]
        cx = pad
        cy = y
        for label, cw in cols:
            img = self.cached("pv", self.f_tiny, label, C_CYAN)
            surf.blit(img, (cx, cy))
            cx += cw
        y += g(14)
        names = [
            ("sunset", "Sunset"),
            ("moonset", "Moonset"),
            ("m_alt_sunset", "Moon alt. at sunset"),
            ("m_az_sunset", "Moon az. at sunset"),
            ("arc_l_sunset", "Arc of light"),
            ("illum", "Illumination"),
        ]
        state = self.verify["hz_state"]
        comp = self.verify.get("hz") or {}
        for i, (key, label) in enumerate(names):
            cy = y + i * g(18)
            img = self.cached("pv", self.f_tiny, label, C_TEXT)
            surf.blit(img, (pad, cy))
            cx = pad + g(150)
            if state in ("running", "idle"):
                pair = ("-", "-")
            elif key in comp:
                ours, hz = comp[key]
                pair = self._hz_fmt(key, ours, hz)
            else:
                pair = ("-", "-")
            surf.blit(self.cached("pv", self.f_tiny, pair[0], C_TEXT),
                      (cx, cy))
            cx += g(120)
            surf.blit(self.cached("pv", self.f_tiny, pair[1], C_TEXT),
                      (cx, cy))
            cx += g(120)
            if key in comp:
                v = comp["verdicts"].get(key)
                if v is None:
                    img = self.cached("pv", self.f_tiny, "-", C_DIM)
                elif v:
                    img = self.cached("pv", self.f_tiny, "PASS", C_GREEN)
                else:
                    img = self.cached("pv", self.f_tiny, "FAIL", C_RED)
                surf.blit(img, (cx, cy))
        y += g(6) + 6 * g(18)
        surf.blit(self.divider, (pad, y))
        y += g(14)

        status = {
            "idle": "press the VERIFY button to contact NASA",
            "running": "contacting NASA HORIZONS ...",
            "done": "all values within tolerance",
            "stale": "date changed - re-run to refresh",
            "error": "network / ephemeris error",
        }.get(state, "offline")
        if state == "error" and self.verify["error"]:
            status = self.verify["error"][:56]
        col = C_GREEN if state == "done" else (
            C_AMBER if state in ("idle", "stale") else C_DIM)
        img = self.cached("pv", self.f_tiny, status, col)
        surf.blit(img, (pad, y))
        y += g(20)
        if state == "done":
            okn = sum(1 for v in comp.get("verdicts", {}).values() if v)
            tot = len([v for v in comp.get("verdicts", {}).values()
                       if v is not None])
            img = self.cached("pv", self.f_small,
                              "%d / %d checks passed" % (okn, tot), C_TEXT)
            surf.blit(img, (pad, y))

    def _hz_fmt(self, key, ours, hz):
        if ours is None or hz is None:
            return ("-", "-")
        if key in ("sunset", "moonset"):
            return (ours.strftime("%H:%M"), hz.strftime("%H:%M"))
        return ("%.2f" % ours, "%.2f" % hz)

    def plain_summary(self):
        r = self.report
        if r is None:
            return ["The Sun does not set here this evening, so there is",
                    "nothing to check."]
        v, _ = self._verdict()
        word = {"CRESCENT VISIBLE": "it should be possible to see",
                "BORDERLINE": "it is borderline - binoculars may help",
                "NOT VISIBLE": "it is probably too faint to see"}[v]
        if r["lag"] is not None:
            lag = "%d minutes after sunset" % r["lag"]
        elif r["m_alt_sunset"] > 0:
            lag = "all evening (moon stays up)"
        else:
            lag = "already down at sunset"
        lines = [
            "The moon is %s old and %.1f%% lit - a thin crescent."
            % (self._fmt_age(r["age_sunset"]), r["illum"] * 100),
            "At sunset it stands %.1f degrees up, low in the west, and sets %s."
            % (r["m_alt_sunset"], lag),
            "Bottom line: %s." % word,
        ]
        return lines

    # ------------------------------------------------------------- taskbar
    def draw_taskbar(self):
        g = self.sx
        self.screen.blit(self.taskbar_grad, (0, self.canvas_h))
        led_col = C_GREEN if self.view == "sight" else C_CYAN
        lx, ly = g(18), self.canvas_h + self.bar_h // 2
        pygame.draw.circle(self.screen,
                           lerp_color((10, 14, 30), led_col, 0.35),
                           (lx, ly), g(7))
        pygame.draw.circle(self.screen, led_col, (lx, ly), g(5))
        led = self.f_led.render("MOON", True, led_col)
        self.screen.blit(led, (lx + g(14), ly - led.get_height() // 2))

        mouse = pygame.mouse.get_pos()
        for b in self.buttons:
            self.draw_button(b, mouse)

        tx = self.W - g(14)
        date = fmt_date(self.date)
        d = self.f_section.render(date, True, C_TEXT)
        self.screen.blit(d, (tx - d.get_width(), self.canvas_h + g(8)))
        loc = self.f_small.render("%s   %s" % (self.city, self._coord_str()),
                                  True, C_DIM)
        self.screen.blit(loc, (tx - loc.get_width(), self.canvas_h + g(38)))
        view = self.f_small.render(
            "VIEW: %s" % (VIEWS.get(self.view, ("", ""))[0] or ""), True,
            C_CYAN)
        self.screen.blit(view, (tx - view.get_width(),
                                self.canvas_h + g(60)))

    def draw_button(self, b, mouse):
        rect = b["rect"]
        over = rect.collidepoint(mouse)
        active = b["id"] == self.view and b["id"] in VIEWS
        pressed = self.pressed_btn == b["id"] and over
        if over or active:
            self.screen.blit(self.button_glow, (rect.x - 7, rect.y - 7))
        if pressed:
            bg, border = (8, 12, 26), C_CYAN
        elif over:
            bg, border = (26, 36, 76), C_CYAN
        elif active:
            bg, border = (22, 30, 68), C_CYAN
        else:
            bg, border = (15, 20, 44), (62, 74, 122)
        offset = int(self.S * 2) if pressed else 0
        r = rect.move(0, offset)
        pygame.draw.rect(self.screen, bg, r, border_radius=self.sx(BTN_RADIUS))
        pygame.draw.rect(self.screen, border, r, int(self.S * 2),
                         border_radius=self.sx(BTN_RADIUS))
        pygame.draw.line(self.screen, (120, 160, 220),
                         (r.x + self.sx(5), r.y + self.sx(3)),
                         (r.right - self.sx(5), r.y + self.sx(3)))
        icon = self.icons[b["icon"]]
        self.screen.blit(icon, icon.get_rect(center=r.center))

    def draw_tooltip(self):
        b = self.hover_btn
        if not b:
            return
        tip = self.cached("tip", self.f_tooltip, b["tip"], C_TEXT)
        pad = self.sx(10)
        pill = pygame.Rect(0, 0, tip.get_width() + pad * 2,
                           tip.get_height() + self.sx(8))
        pill.centerx = b["rect"].centerx
        pill.bottom = b["rect"].top - self.sx(6)
        if pill.left < self.sx(6):
            pill.left = self.sx(6)
        if pill.right > self.W - self.sx(6):
            pill.right = self.W - self.sx(6)
        pygame.draw.rect(self.screen, (10, 14, 36), pill, border_radius=8)
        pygame.draw.rect(self.screen, C_CYAN_DIM, pill, 1, border_radius=8)
        self.screen.blit(tip, tip.get_rect(center=pill.center))

    # ------------------------------------------------------------- modals
    def build_inputs(self):
        self.inputs = {
            "lat": InputBox(pygame.Rect(0, 0, 1, 1), "%.2f" % self.lat),
            "lon": InputBox(pygame.Rect(0, 0, 1, 1), "%.2f" % self.lon),
            "tz": InputBox(pygame.Rect(0, 0, 1, 1), "%.1f" % self.tz),
        }

    def handle_setup_event(self, event):
        box = self.setup_box()
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.show_setup = False
            return
        handled = False
        for inp in self.inputs.values():
            inp.handle_event(event)
            handled = handled or inp.active
        if event.type == pygame.MOUSEBUTTONDOWN:
            if not box.collidepoint(event.pos):
                self.show_setup = False
                self.commit_inputs()
                return
            sub = self.setup_sub_rects()
            for key, r in sub["days"].items():
                if r.collidepoint(event.pos):
                    self._step(key, -1)
                    return
            for key, r in sub["daysp"].items():
                if r.collidepoint(event.pos):
                    self._step(key, 1)
                    return
            for i, r in enumerate(sub["cities"]):
                if r.collidepoint(event.pos):
                    name, la, lo, tz = CITIES[i]
                    self.city, self.lat, self.lon, self.tz = name, la, lo, tz
                    self.inputs["lat"].text = "%.2f" % la
                    self.inputs["lon"].text = "%.2f" % lo
                    self.inputs["tz"].text = "%.1f" % tz
                    self.refresh(force=True)
                    return
            if sub["close"].collidepoint(event.pos):
                self.show_setup = False
                self.commit_inputs()
        elif event.type == pygame.KEYDOWN and event.key in (
                pygame.K_RETURN, pygame.K_TAB):
            self.commit_inputs()

    def _step(self, key, delta):
        y, m, d = self.date.year, self.date.month, self.date.day
        if key == "day":
            d += delta
        elif key == "month":
            m += delta
        else:
            y += delta
        try:
            self.date = datetime.datetime(y, m, d)
            self.realtime = False
            self.refresh()
        except ValueError:
            pass

    def commit_inputs(self):
        try:
            la = float(self.inputs["lat"].text or self.lat)
            lo = float(self.inputs["lon"].text or self.lon)
            tz = float(self.inputs["tz"].text or self.tz)
            if -90 <= la <= 90 and -180 <= lo <= 180 and -14 <= tz <= 14:
                self.lat, self.lon, self.tz = la, lo, tz
                self.city = "Custom"
                self.refresh(force=True)
        except ValueError:
            pass
        for inp in self.inputs.values():
            inp.active = False

    def setup_box(self):
        w, h = self.sx(720), self.sx(580)
        return pygame.Rect((self.W - w) // 2, (self.H - h) // 2, w, h)

    def setup_sub_rects(self):
        box = self.setup_box()
        g = self.sx
        sub = {"days": {}, "daysp": {}, "cities": [],
               "close": pygame.Rect(0, 0, 0, 0)}
        pad = g(30)
        x = box.x + pad
        y = box.y + g(114)
        for label, key in (("DAY", "day"), ("MONTH", "month"), ("YEAR", "year")):
            sub["days"][key] = pygame.Rect(x, y, g(30), g(36))
            sub["daysp"][key] = pygame.Rect(x + g(96), y, g(30), g(36))
            x += g(160)
        y = box.y + g(226)
        cw = (box.width - pad * 2 - g(24)) // 3
        for i in range(len(CITIES)):
            sub["cities"].append(
                pygame.Rect(box.x + pad + (i % 3) * (cw + g(12)),
                            y + (i // 3) * g(44), cw, g(38)))
        sub["close"] = pygame.Rect(box.right - g(140), box.bottom - g(56),
                                   g(110), g(38))
        return sub

    def draw_setup_modal(self):
        g = self.sx
        box = self.setup_box()
        shade = pygame.Surface((self.W, self.H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        self.screen.blit(shade, (0, 0))

        surf = pygame.Surface(box.size, pygame.SRCALPHA)
        surf.fill((10, 16, 40, 245))
        pygame.draw.rect(surf, C_CYAN, (0, 0, box.width, box.height), int(self.S * 2),
                         border_radius=g(14))
        pad = g(30)

        title = self.neon("DATE & LOCATION", self.f_title, C_CYAN)
        surf.blit(title, (pad, g(20)))
        sub = self.f_small.render("Pick the sighting evening and place", True,
                                  C_DIM)
        surf.blit(sub, (pad, g(66)))

        x = pad
        y = g(92)
        for label, key, val in (("DAY", "day", self.date.day),
                                ("MONTH", "month", self.date.month),
                                ("YEAR", "year", self.date.year)):
            lab = self.f_tiny.render(label, True, C_CYAN_DIM)
            surf.blit(lab, (x + g(8), y))
            rminus = pygame.Rect(x, y + g(18), g(30), g(36))
            rplus = pygame.Rect(x + g(96), y + g(18), g(30), g(36))
            pygame.draw.rect(surf, (24, 34, 70), rminus, border_radius=g(7))
            pygame.draw.rect(surf, (24, 34, 70), rplus, border_radius=g(7))
            pygame.draw.rect(surf, C_CYAN_DIM, rminus, 1, border_radius=g(7))
            pygame.draw.rect(surf, C_CYAN_DIM, rplus, 1, border_radius=g(7))
            self._center_text(surf, rminus, "-", self.f_body, C_CYAN)
            self._center_text(surf, rplus, "+", self.f_body, C_CYAN)
            valimg = self.f_section.render(str(val), True, C_TEXT)
            surf.blit(valimg, (x + g(44), y + g(24)))
            x += g(160)

        pygame.draw.line(surf, C_CYAN_DIM, (pad, g(176)), (box.width - pad, g(176)), 1)
        y = g(196)
        lab = self.f_tiny.render("CITY", True, C_CYAN_DIM)
        surf.blit(lab, (pad, y))
        cw = (box.width - pad * 2 - g(24)) // 3
        for i, (name, la, lo, tz) in enumerate(CITIES):
            r = pygame.Rect(pad + (i % 3) * (cw + g(12)),
                            y + g(24) + (i // 3) * g(44), cw, g(38))
            sel = (name == self.city)
            col = C_CYAN if sel else C_CYAN_DIM
            pygame.draw.rect(surf, (22, 32, 68) if sel else (14, 22, 52), r,
                             border_radius=g(8))
            pygame.draw.rect(surf, col, r, 1, border_radius=g(8))
            t = self.f_small.render(name, True, C_TEXT if sel else C_DIM)
            surf.blit(t, t.get_rect(midleft=(r.x + g(10), r.centery)))

        pygame.draw.line(surf, C_CYAN_DIM, (pad, g(372)), (box.width - pad, g(372)), 1)
        y = g(384)
        lab = self.f_tiny.render("OR TYPE COORDINATES", True, C_CYAN_DIM)
        surf.blit(lab, (pad, y))
        fields = [("LAT", "lat", self.inputs["lat"]),
                  ("LON", "lon", self.inputs["lon"]),
                  ("UTC+", "tz", self.inputs["tz"])]
        fx = pad
        fy = y + g(22)
        for label, key, inp in fields:
            lab = self.f_tiny.render(label, True, C_DIM)
            surf.blit(lab, (fx, fy))
            r = pygame.Rect(fx, fy + g(22), g(190), g(34))
            inp.rect = pygame.Rect(box.x + fx, box.y + fy + g(22), g(190), g(34))
            col = C_CYAN if inp.active else C_CYAN_DIM
            pygame.draw.rect(surf, (16, 26, 60), r, border_radius=g(7))
            pygame.draw.rect(surf, col, r, 1, border_radius=g(7))
            t = self.f_body.render(inp.text, True, C_TEXT)
            surf.blit(t, t.get_rect(midleft=(r.x + g(10), r.centery)))
            fx += g(200)

        close = pygame.Rect(box.width - g(140), box.height - g(56), g(110), g(38))
        pygame.draw.rect(surf, (26, 36, 76), close, border_radius=g(9))
        pygame.draw.rect(surf, C_CYAN, close, 1, border_radius=g(9))
        self._center_text(surf, close, "CLOSE", self.f_small, C_CYAN)
        self.screen.blit(surf, box.topleft)

    def _center_text(self, surf, rect, text, font, color):
        img = font.render(text, True, color)
        surf.blit(img, img.get_rect(center=rect.center))

    # ------------------------------------------------------------- crescent
    def draw_crescent(self, surf, cx, cy, r, k, rot_deg, lit, dark):
        key = (int(r), int(k * 200), int(rot_deg / 5), tuple(lit), tuple(dark))
        spr = self.crescent_cache.get(key)
        if spr is None:
            spr = self.render_crescent(int(r), k, rot_deg, lit, dark)
            self.crescent_cache[key] = spr
            if len(self.crescent_cache) > 256:
                self.crescent_cache.clear()
        surf.blit(spr, (int(cx) - r, int(cy) - r))
        pygame.draw.circle(surf, (255, 255, 255, 70), (int(cx), int(cy)),
                           int(r), 1)

    def render_crescent(self, r, k, rot_deg, lit, dark):
        spr = pygame.Surface((2 * r + 1, 2 * r + 1), pygame.SRCALPHA)
        if k >= 0.999:
            pygame.draw.circle(spr, lit, (r, r), r)
            return spr
        if k <= 0.001:
            pygame.draw.circle(spr, dark, (r, r), r)
            return spr
        i = math.acos(max(-1.0, min(1.0, 2.0 * k - 1.0)))
        sini, cosi = math.sin(i), math.cos(i)
        rot = math.radians(rot_deg)
        ux, uy = math.cos(rot), math.sin(rot)
        vx, vy = -math.sin(rot), math.cos(rot)
        r2 = r * r
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                u = dx * ux + dy * uy
                v = dx * vx + dy * vy
                d2 = u * u + v * v
                if d2 > r2:
                    continue
                w = math.sqrt(r2 - d2)
                if u * sini + w * cosi >= 0.0:
                    spr.set_at((r + dx, r + dy), lit)
                else:
                    spr.set_at((r + dx, r + dy), dark)
        return spr

    # ------------------------------------------------------- about / dates
    def draw_about(self):
        g = self.sx
        w, h = g(560), g(420)
        x = (self.W - w) // 2
        y = (self.H - h) // 2
        box = pygame.Surface((w, h), pygame.SRCALPHA)
        box.fill((10, 16, 40, 235))
        pygame.draw.rect(box, C_CYAN, (0, 0, w, h), int(self.S * 2),
                         border_radius=g(12))
        pad = g(26)
        ty = pad
        title = self.f_title.render("Moon Watch", True, C_CYAN)
        box.blit(title, (pad, ty))
        ty += g(38)
        sub = self.f_small.render(
            "A 3D Moon Sighting System for Ramadan & Eid", True, C_AMBER)
        box.blit(sub, (pad, ty))
        ty += g(28)
        pygame.draw.line(box, C_CYAN_DIM, (pad, ty), (w - pad, ty), 1)
        ty += g(16)
        story = ("See if the new crescent moon will be visible on any "
                 "evening, from any place. Watch the Sun-Earth-Moon system "
                 "in 3D, scrub through the 24-hour clock, check the MABIMS "
                 "2023, Danjon and Odeh (2006) criteria and verify the "
                 "calculations against the NASA/JPL HORIZONS ephemeris.")
        for line in self.wrap_text(story, self.f_body, w - pad * 2):
            box.blit(self.f_body.render(line, True, C_TEXT), (pad, ty))
            ty += g(24)
        ty += g(8)
        pygame.draw.line(box, C_CYAN_DIM, (pad, ty), (w - pad, ty), 1)
        ty += g(12)
        for line in self.wrap_text(
                "Calculations: solarsystem library  |  Ephemeris: "
                "NASA/JPL HORIZONS", self.f_body, w - pad * 2):
            box.blit(self.f_body.render(line, True, C_GREEN), (pad, ty))
            ty += g(24)
        ty += g(2)
        close = self.f_small.render(
            "Press Esc, I, or click About again to close", True, C_DIM)
        box.blit(close, (pad, ty))
        self.screen.blit(box, (x, y))

    def _fmt_dates_line(self, ah_name, ah_year, d):
        return "%s  (%s %d AH)" % (d.strftime("%d %b %Y"), ah_name, ah_year)

    def draw_dates(self):
        g = self.sx
        w, h = g(640), g(470)
        x = (self.W - w) // 2
        y = (self.H - h) // 2
        box = pygame.Surface((w, h), pygame.SRCALPHA)
        box.fill((10, 16, 40, 235))
        pygame.draw.rect(box, C_CYAN, (0, 0, w, h), int(self.S * 2),
                         border_radius=g(12))
        pad = g(26)
        ty = pad
        title = self.f_title.render("Ramadan & Eid Dates", True, C_CYAN)
        box.blit(title, (pad, ty))
        ty += g(38)
        sub = self.f_small.render(
            "Found from local crescent visibility at this place", True, C_AMBER)
        box.blit(sub, (pad, ty))
        ty += g(28)
        pygame.draw.line(box, C_CYAN_DIM, (pad, ty), (w - pad, ty), 1)
        ty += g(14)

        data = self.dates_data or islamic.events(self.lat, self.lon, self.tz)
        city = next((c for c in CITIES if c[1] == self.lat
                     and c[2] == self.lon and c[3] == self.tz), None)
        where = city[0] if city else (
            "lat %.2f, lon %.2f, UTC%+.1f" % (self.lat, self.lon, self.tz))

        for ev in data["events"]:
            name = self.f_section.render(ev["name"], True, C_AMBER)
            box.blit(name, (pad, ty))
            ty += g(22)
            desc = self.f_small.render(ev["desc"], True, C_DIM)
            box.blit(desc, (pad + g(2), ty))
            ty += g(20)
            if ev["prev"]:
                box.blit(self.f_body.render(
                    "Previous  " + self._fmt_dates_line(
                        ev["ah_name"], ev["prev"][0], ev["prev"][1]),
                    True, C_GREEN), (pad, ty))
            else:
                box.blit(self.f_body.render("Previous  ---", True, C_DIM),
                         (pad, ty))
            ty += g(20)
            if ev["next"]:
                box.blit(self.f_body.render(
                    "Next      " + self._fmt_dates_line(
                        ev["ah_name"], ev["next"][0], ev["next"][1]),
                    True, C_CYAN), (pad, ty))
            else:
                box.blit(self.f_body.render("Next      ---", True, C_DIM),
                         (pad, ty))
            ty += g(26)

        pygame.draw.line(box, C_CYAN_DIM, (pad, ty), (w - pad, ty), 1)
        ty += g(10)
        box.blit(self.f_small.render("Place: %s" % where, True, C_TEXT),
                 (pad, ty))
        ty += g(18)
        box.blit(self.f_small.render(
            "Today: %s" % (data["today"].strftime("%d %b %Y"), ), True,
            C_TEXT), (pad, ty))
        ty += g(18)
        close = self.f_small.render(
            "Press Esc, D, or click the calendar button again to close",
            True, C_DIM)
        box.blit(close, (pad, ty))
        self.screen.blit(box, (x, y))


def moderngl_create_context():
    import moderngl
    return moderngl.create_context(standalone=True, require=330)


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------
def shot(outdir="shots_3d"):
    os.makedirs(outdir, exist_ok=True)
    app = MoonApp()
    now_utc = app.get_scene_now()
    state = compute_state(now_utc, app.lat, app.lon, app.tz)
    app.scene.update_ring(state)

    def render_view(surf=None):
        view = app.cam.view()
        proj = app.cam.proj()
        data = render(app.ctx, app.scene, state, app.cam, view, proj)
        s = to_surface(data, app.canvas_w, app.canvas_h)
        app.draw_viewport(s, state)
        return s

    # main window - default camera, sighting panel
    surf = render_view()
    app.screen.blit(surf, (0, 0))
    app.draw_panel()
    app.draw_taskbar()
    pygame.image.save(app.screen, os.path.join(outdir, "app_window.png"))

    # sun view - camera framed on the sun
    app.cam.yaw = math.radians(state["lon_s"])
    app.cam.pitch = 0.0
    app.cam.dist = 55.0
    surf = render_view()
    pygame.image.save(to_surface(render(app.ctx, app.scene, state, app.cam,
                                        app.cam.view(), app.cam.proj()),
                                 app.canvas_w, app.canvas_h),
                      os.path.join(outdir, "sun_view.png"))

    # moon view - camera framed on the moon
    app.cam.yaw = math.radians(state["lon_m"]) + math.pi
    app.cam.pitch = 0.28
    app.cam.dist = 7.0
    surf = render_view()
    pygame.image.save(to_surface(render(app.ctx, app.scene, state, app.cam,
                                        app.cam.view(), app.cam.proj()),
                                 app.canvas_w, app.canvas_h),
                      os.path.join(outdir, "moon_view.png"))

    # setup modal
    app.cam.reset()
    surf = render_view()
    app.screen.blit(surf, (0, 0))
    app.draw_panel()
    app.draw_taskbar()
    app.build_inputs()
    app.show_setup = True
    app.draw_setup_modal()
    pygame.image.save(app.screen, os.path.join(outdir, "setup_modal.png"))

    # each panel view
    for vid in ("live", "verify"):
        app.cam.reset()
        app.view = vid
        surf = render_view()
        app.screen.blit(surf, (0, 0))
        app.draw_panel()
        app.draw_taskbar()
        pygame.image.save(app.screen, os.path.join(outdir,
                                                   "panel_%s.png" % vid))

    pygame.quit()
    print("shots saved to", outdir)


if __name__ == "__main__":
    if "--shot" in sys.argv:
        idx = sys.argv.index("--shot")
        shot(sys.argv[idx + 1] if len(sys.argv) > idx + 1 else "shots_3d")
    else:
        MoonApp().run()