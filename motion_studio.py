"""Motion Studio: desktop app for the v4 detector. Plays a video or webcam with live detection,
and every setting sits next to a small animated picture of what it does.

Run: python motion_studio.py        Build the .exe: see build_studio.ps1
"""
import math
import os
import re
import sys
import threading
import time
import traceback
from urllib.parse import quote

for _n in ("stdout", "stderr"):   # the windowed .exe has no console; model loaders print progress bars
    if getattr(sys, _n) is None:
        setattr(sys, _n, open(os.devnull, "w"))

import cv2
from PySide6.QtCore import QPointF, QRectF, QStandardPaths, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QButtonGroup, QColorDialog, QComboBox, QDialog,
                               QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMenu, QPushButton, QScrollArea, QSizePolicy, QSlider, QVBoxLayout,
                               QWidget)

from motion_v4 import Engine, Settings

HEAD, BODY = "Bahnschrift", "Segoe UI"
KEYS = "bg panel raised line ink muted accent go stop idle sunk video".split()
# popular editor themes, official palettes. Columns follow KEYS:
# window, settings panel, buttons, borders, text, hint text, focus/accent, moving, stopped, untouched,
# picture backgrounds, video backdrop
THEMES = {
    "Catppuccin Mocha": "#1e1e2e #181825 #313244 #45475a #cdd6f4 #a6adc8 #cba6f7 #a6e3a1 #f38ba8 #9399b2 #11111b #11111b",
    "Catppuccin Latte": "#eff1f5 #e6e9ef #ccd0da #bcc0cc #4c4f69 #6c6f85 #8839ef #40a02b #d20f39 #7c7f93 #dce0e8 #dce0e8",
    "Dracula": "#282a36 #21222c #343746 #44475a #f8f8f2 #9aa2c4 #bd93f9 #50fa7b #ff5555 #a8aecb #191a21 #191a21",
    "Tokyo Night": "#1a1b26 #16161e #24283b #3b4261 #c0caf5 #9aa5ce #7aa2f7 #9ece6a #f7768e #a9b1d6 #101014 #101014",
    "GitHub Dark": "#0d1117 #161b22 #21262d #30363d #e6edf3 #8b949e #2f81f7 #3fb950 #f85149 #b1bac4 #010409 #010409",
    "GitHub Light": "#ffffff #f6f8fa #eaeef2 #d0d7de #1f2328 #656d76 #0969da #1a7f37 #cf222e #6e7781 #ffffff #eaeef2",
    "One Dark": "#282c34 #21252b #2c313a #3e4451 #abb2bf #8b919d #61afef #98c379 #e06c75 #abb2bf #1b1f24 #1b1f24",
    "Nord": "#2e3440 #3b4252 #434c5e #4c566a #eceff4 #a9b3c4 #88c0d0 #a3be8c #bf616a #d8dee9 #272c36 #242933",
    "Gruvbox Dark": "#282828 #1d2021 #3c3836 #504945 #ebdbb2 #a89984 #fabd2f #b8bb26 #fb4934 #a89984 #141617 #141617",
}
THEMES = {k: dict(zip(KEYS, v.split())) for k, v in THEMES.items()}
DEFAULT_THEME = "Catppuccin Mocha"


def set_theme(name):
    """Point the colour globals every painter reads at one theme."""
    global BG, PANEL, RAISED, LINE, INK, MUTED, ACCENT, GO, STOP, IDLE, SUNK, VIDEO
    t = THEMES.get(name, THEMES[DEFAULT_THEME])
    BG, PANEL, RAISED, LINE, INK, MUTED, ACCENT, GO, STOP, IDLE, SUNK, VIDEO = (t[k] for k in KEYS)


set_theme(DEFAULT_THEME)


def qss():
    return f"""
* {{ font-family: '{BODY}'; color: {INK}; }}
QMainWindow, #root {{ background: {BG}; }}
#panel {{ background: {PANEL}; border-left: 1px solid {LINE}; }}
QScrollArea, #sections {{ background: {PANEL}; border: none; }}
QScrollBar:vertical {{ background: {PANEL}; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 40px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QPushButton {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 6px; padding: 7px 14px;
              font-family: '{HEAD}'; font-size: 13px; }}
QPushButton:hover {{ border-color: {MUTED}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton:checked {{ background: {INK}; color: {BG}; border-color: {INK}; }}
QPushButton:disabled {{ color: {LINE}; }}
#seg QPushButton {{ border-radius: 0; padding: 6px 10px; }}
#seg QPushButton:first-child {{ border-top-left-radius: 6px; border-bottom-left-radius: 6px; }}
#seg QPushButton:last-child {{ border-top-right-radius: 6px; border-bottom-right-radius: 6px; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {INK}; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; }}
QSlider::handle:horizontal:focus {{ background: {ACCENT}; }}
#title {{ font-family: '{HEAD}'; font-size: 14px; }}
#hint {{ color: {MUTED}; font-size: 12px; }}
#value {{ font-family: '{HEAD}'; font-size: 14px; color: {ACCENT}; }}
#section {{ font-family: '{HEAD}'; font-size: 19px; padding-top: 18px; }}
#brand {{ font-family: '{HEAD}'; font-size: 20px; }}
#status {{ color: {MUTED}; font-size: 12px; }}
#row {{ border-top: 1px solid {LINE}; }}
QDialog {{ background: {PANEL}; }}
QLineEdit, QComboBox {{ background: {SUNK}; border: 1px solid {LINE}; border-radius: 6px; padding: 6px 8px;
                       selection-background-color: {ACCENT}; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {LINE}; selection-background-color: {RAISED}; }}
QMenu {{ background: {PANEL}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px 7px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: {RAISED}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QPushButton::menu-indicator {{ width: 0; }}
"""


def C(hex_color, alpha=255):
    c = QColor(hex_color)
    c.setAlpha(alpha)
    return c


# ---------------------------------------------------------------- illustrations
class Illus(QWidget):
    """A small animated picture of one setting. `draw(p, w, h, t)` reads the live settings."""
    clock = time.time()

    def __init__(self, s, draw, height=104):
        super().__init__()
        self.s, self.draw = s, draw
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(C(SUNK))
        p.drawRoundedRect(QRectF(0, 0, w, h), 8, 8)
        self.draw(p, self.s, w, h, time.time() - Illus.clock)
        p.end()


def box(p, x, y, w, h, color, width=2, dashed=False, fill=0):
    pen = QPen(C(color), width)
    if dashed:
        pen.setStyle(Qt.DashLine)
    p.setPen(pen)
    p.setBrush(C(color, fill) if fill else Qt.NoBrush)
    p.drawRect(QRectF(x, y, w, h))


def text(p, x, y, s, color=MUTED, size=10, bold=False, align=Qt.AlignLeft):
    f = QFont(HEAD, size)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(C(color))
    p.drawText(QRectF(x, y - size - 4, 400, size + 8) if align == Qt.AlignLeft else QRectF(x - 400, y - size - 4, 400, size + 8),
               align | Qt.AlignVCenter, s)


def person(p, x, y, hgt, color, arm=0.0):
    """Stick person standing at (x, y feet), arm 0 = down .. 1 = straight up."""
    p.setPen(QPen(C(color), 2.2, Qt.SolidLine, Qt.RoundCap))
    head = hgt * 0.16
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(x, y - hgt + head / 2), head / 2, head / 2)
    neck, hip = y - hgt + head, y - hgt * 0.45
    p.drawLine(QPointF(x, neck), QPointF(x, hip))
    p.drawLine(QPointF(x, hip), QPointF(x - hgt * 0.15, y))
    p.drawLine(QPointF(x, hip), QPointF(x + hgt * 0.15, y))
    p.drawLine(QPointF(x, neck + 4), QPointF(x - hgt * 0.18, neck + hgt * 0.28))
    a = math.radians(-60 + 210 * arm)   # down-ish .. up
    L = hgt * 0.36
    p.drawLine(QPointF(x, neck + 4), QPointF(x + L * math.sin(math.radians(30) + a * 0.9) * 0.9,
                                            neck + 4 + L * math.cos(math.radians(30) + a * 0.9)))


def bicycle(p, x, y, r, color):
    p.setPen(QPen(C(color), 2))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(x, y), r, r)
    p.drawEllipse(QPointF(x + 3.2 * r, y), r, r)
    path = QPainterPath(QPointF(x, y))
    for dx, dy in ((1.4, -1.2), (2.7, -1.2), (3.2, 0), (1.5, 0), (1.4, -1.2), (1.3, -1.5)):
        path.lineTo(x + dx * r, y + dy * r)
    p.drawPath(path)
    p.drawLine(QPointF(x + 2.7 * r, y - 1.2 * r), QPointF(x + 2.6 * r, y - 1.6 * r))


def wave(t, period=4.0):
    return 0.5 - 0.5 * math.cos(2 * math.pi * (t % period) / period)


def il_show(p, s, w, h, t):
    x = 40 + wave(t, 5) * (w - 160)
    if s.show == "everything":
        box(p, w - 70, 20, 44, 66, IDLE, 1)
        text(p, w - 70, 16, "Tree")
    else:
        box(p, w - 70, 20, 44, 66, IDLE, 1, dashed=True)
        text(p, w - 70, 16, "hidden until it moves", IDLE)
    person(p, x + 16, 88, 60, GO)
    box(p, x - 2, 24, 36, 68, GO)
    text(p, x - 2, 20, "MOVING", GO)


def il_group(p, s, w, h, t):
    x = 30 + wave(t, 6) * (w - 230)
    bicycle(p, x + 20, 72, 18, GO)
    if s.group_parts:
        box(p, x, 38, 100, 56, GO)
        text(p, x, 34, "Bicycle +2", GO)
        text(p, w - 12, h - 10, "one thing", MUTED, align=Qt.AlignRight)
    else:
        box(p, x, 38, 100, 56, GO)
        box(p, x + 1, 53, 38, 38, GO, 1.5)
        box(p, x + 59, 53, 38, 38, GO, 1.5)
        text(p, x, 34, "Bicycle", GO)
        text(p, x + 2, h - 2, "Wheel", GO, 9)
        text(p, x + 60, h - 2, "Wheel", GO, 9)
        text(p, w - 12, h - 10, "three things", MUTED, align=Qt.AlignRight)


def il_overlap(p, s, w, h, t):
    px, py, pw, ph = 40, 18, 150, 70
    inside = 1 - wave(t, 5) * 0.75                 # 100% .. 25% inside
    bw = 50
    bx = px + pw - bw * inside
    joined = inside >= s.part_overlap
    box(p, px, py, pw, ph, GO, 2)
    box(p, bx, 40, bw, 34, GO if joined else IDLE, 1.5, dashed=joined)
    text(p, px, py - 4, "Bicycle", GO)
    text(p, w - 12, 40, f"{inside:.0%} inside", INK, 12, align=Qt.AlignRight)
    text(p, w - 12, 64, "part of the bicycle" if joined else "its own thing", GO if joined else IDLE, 10, align=Qt.AlignRight)
    text(p, w - 12, 84, f"needs {s.part_overlap:.0%}", ACCENT, 10, align=Qt.AlignRight)


def il_depth_tol(p, s, w, h, t):
    # left: what the camera sees. right: the same scene seen from the side (depth)
    box(p, 20, 16, 130, 74, IDLE, 1.5)
    text(p, 20, 13, "Building")
    pd = 0.35 + wave(t, 6) * 0.5                   # a parked car, from against the wall to near the camera
    cw = 44 + 40 * (pd - 0.3)
    box(p, 85 - cw / 2, 88 - cw * 0.5, cw, cw * 0.5, IDLE, 1.5)
    text(p, 85 - cw / 2, 86 - cw * 0.5, "Car", IDLE, 9)
    rx, rw = 180, w - 200
    p.setPen(QPen(C(LINE), 2))
    p.drawLine(QPointF(rx, 70), QPointF(rx + rw, 70))
    text(p, rx, 92, "far")
    text(p, rx + rw, 92, "near", align=Qt.AlignRight)
    bus_x = rx + 0.3 * rw
    if s.depth_check:
        p.setPen(Qt.NoPen)
        p.setBrush(C(ACCENT, 60))
        p.drawRect(QRectF(bus_x - s.depth_tolerance * rw, 58, 2 * s.depth_tolerance * rw, 24))
    p.setBrush(C(IDLE))
    p.setPen(Qt.NoPen)
    p.drawRect(QRectF(bus_x - 3, 52, 6, 36))
    p.setBrush(C(INK))
    p.drawEllipse(QPointF(rx + pd * rw, 70), 5, 5)
    merged = not s.depth_check or abs(pd - 0.3) <= s.depth_tolerance
    msg = "car hidden as part of the building" if merged else "car is its own thing"
    text(p, rx, 28, "depth ignored" if not s.depth_check else "same depth = same thing", MUTED)
    text(p, rx, 46, msg, STOP if merged else GO)


def il_meter(p, s, w, h, t):
    for x, y, bw, bh, d, name in ((30, 14, 70, 80, 0.85, "near"), (170, 46, 28, 34, 0.25, "far")):
        box(p, x, y, bw, bh, IDLE, 1.5)
        text(p, x, y - 3, name)
        if s.depth_meter:
            p.setPen(Qt.NoPen)
            p.setBrush(C(LINE))
            p.drawRect(QRectF(x + bw + 4, y, 5, bh))
            p.setBrush(C(ACCENT))
            dd = d + 0.04 * math.sin(t * 2)
            p.drawRect(QRectF(x + bw + 4, y + bh * (1 - dd), 5, bh * dd))
    text(p, w - 12, h - 12, "bar full = close to the camera" if s.depth_meter else "meter off", MUTED, align=Qt.AlignRight)


def il_move(p, s, w, h, t):
    bh, bw, cx, y = 66, 36, w / 2 - 18, 22
    shift = math.sin(2 * math.pi * t / 4) * 0.22    # -22% .. 22% of height
    moved = abs(shift) > s.move_ratio
    for sign in (-1, 1):                              # threshold marks
        xx = cx + sign * s.move_ratio * bh
        p.setPen(QPen(C(ACCENT), 1.5, Qt.DotLine))
        p.drawLine(QPointF(xx, 14), QPointF(xx, 96))
        p.drawLine(QPointF(xx + bw, 14), QPointF(xx + bw, 96))
    box(p, cx, y, bw, bh, MUTED, 1, dashed=True)
    box(p, cx + shift * bh, y, bw, bh, GO if moved else IDLE, 2)
    text(p, 14, 30, f"shifted {abs(shift):.0%}", INK, 11)
    text(p, 14, 48, f"of its height", MUTED)
    text(p, w - 14, 30, "MOVING" if moved else "not enough", GO if moved else IDLE, 11, align=Qt.AlignRight)
    text(p, w - 14, 48, f"needs {s.move_ratio:.0%}", ACCENT, align=Qt.AlignRight)


def il_pose(p, s, w, h, t):
    arm = wave(t, 4)
    added = arm * 0.8
    moved = added > s.shape_change
    x = w / 2
    box(p, x - 26, 22, 52, 76, MUTED, 1, dashed=True)
    if arm > 0.05:
        p.setPen(Qt.NoPen)
        p.setBrush(C(ACCENT, 70))
        p.drawPie(QRectF(x - 30, 0, 60, 60), int(-30 * 16), int(-210 * arm * 16 * 0.55))
    person(p, x, 96, 74, GO if moved else IDLE, arm)
    text(p, 14, 30, f"new body area {added:.0%}", INK, 11)
    text(p, 14, 48, "box hasn't moved", MUTED)
    text(p, w - 14, 30, "MOVING" if moved else "not enough", GO if moved else IDLE, 11, align=Qt.AlignRight)
    text(p, w - 14, 48, f"needs {s.shape_change:.0%}", ACCENT, align=Qt.AlignRight)


def il_confirm(p, s, w, h, t):
    pattern = [0, 1, 0, 0, 1, 1, 1, 0, 0, 1, 1, 0]
    n, cw = len(pattern), (w - 28) / len(pattern)
    head = int(t * 3) % (n + 4)
    for i, ch in enumerate(pattern):
        a = b = i                                   # the run of changed frames this one is in
        while a > 0 and pattern[a - 1] and ch:
            a -= 1
        while b + 1 < n and pattern[b + 1] and ch:
            b += 1
        ok = ch and b - a + 1 >= s.confirm          # long enough run = real move, else a glitch
        x = 14 + i * cw
        p.setPen(QPen(C(LINE), 1))
        p.setBrush(C(GO, 150) if ok and i < head else C(IDLE, 90) if ch and i < head else C(LINE, 70))
        p.drawRect(QRectF(x + 2, 30, cw - 4, 36))
    text(p, 14, 88, f"change must last {s.confirm} frame{'s' * (s.confirm > 1)} in a row", MUTED)
    text(p, 14, 22, "frames", MUTED, 9)
    p.setPen(QPen(C(ACCENT), 2))
    hx = 14 + min(head, n) * cw
    p.drawLine(QPointF(hx, 24), QPointF(hx, 72))


def il_hold(p, s, w, h, t):
    span, x0, x1 = 4.0, 14, w - 14
    sx = lambda sec: x0 + (x1 - x0) * sec / span
    stop_at = 1.2
    p.setPen(QPen(C(INK), 2))
    path = QPainterPath(QPointF(sx(0), 40))
    for i in range(61):
        sec = stop_at * i / 60
        path.lineTo(sx(sec), 40 - 10 * math.sin(sec * 12) * (1 - i / 60))
    path.lineTo(sx(span), 40)
    p.drawPath(path)
    text(p, x0, 18, "moving", MUTED, 9)
    text(p, sx(stop_at) + 4, 18, "stops", MUTED, 9)
    red_from = min(stop_at + s.still_seconds, span)
    p.setPen(Qt.NoPen)
    p.setBrush(C(GO))
    p.drawRect(QRectF(sx(0), 62, sx(red_from) - sx(0), 12))
    p.setBrush(C(STOP))
    p.drawRect(QRectF(sx(red_from), 62, sx(span) - sx(red_from), 12))
    head = sx((t * 1.0) % span)
    p.setPen(QPen(C(ACCENT), 2))
    p.drawLine(QPointF(head, 54), QPointF(head, 80))
    text(p, x0, 96, f"stays green {s.still_seconds:.1f} s after the last move, then red", MUTED)


def il_enter(p, s, w, h, t):
    fx, fy, fw, fh = 14, 10, w - 28, 84
    box(p, fx, fy, fw, fh, LINE, 1)
    band = max(3, s.edge * fw * 4)                  # drawn 4x wider so it's visible
    p.setPen(Qt.NoPen)
    p.setBrush(C(ACCENT, 50))
    p.drawRect(QRectF(fx, fy, band, fh))
    k = (t % 5) / 5
    cx = fx - 60 + k * (fw * 0.6)
    p.save()
    p.setClipRect(QRectF(fx, fy, fw, fh))
    green = s.entering or k > 0.55
    box(p, cx, 50, 60, 30, GO if green else IDLE, 2)
    p.restore()
    if cx + 60 > fx:
        text(p, max(cx, fx + 4), 46, "came in: MOVING" if green else "waiting for a real move", GO if green else IDLE)
    box(p, fx + fw - 80, 30, 40, 40, IDLE, 1)
    text(p, fx + fw - 80, 26, "was here", IDLE, 9)


def il_camera(p, s, w, h, t):
    jx, jy = 6 * math.sin(t * 9), 4 * math.sin(t * 7 + 1)
    p.save()
    p.translate(jx, jy)
    x = w * 0.22
    p.setPen(QPen(C(MUTED), 3))
    p.drawLine(QPointF(x, 90), QPointF(x, 26))
    p.drawLine(QPointF(x, 26), QPointF(x + 22, 26))
    false_alarm = not s.camera_fix and abs(jx) > 3
    box(p, x - 12, 18, 40, 76, STOP if false_alarm else IDLE, 1.5)
    p.restore()
    text(p, w - 14, 40, "the camera is shaking", MUTED, align=Qt.AlignRight)
    msg = "shake removed: the post stays still" if s.camera_fix else "the lamp post looks like it moves"
    text(p, w - 14, 62, msg, IDLE if s.camera_fix else STOP, 11, align=Qt.AlignRight)


def il_conf(p, s, w, h, t):
    scores = [0.92, 0.71, 0.48, 0.31, 0.14]
    cw = (w - 28) / len(scores)
    for i, sc in enumerate(scores):
        x = 14 + i * cw + 8
        keep = sc >= s.conf
        box(p, x, 26, cw - 16, 50, GO if keep else LINE, 1.5 if keep else 1, dashed=not keep)
        text(p, x, 92, f"{sc:.0%} sure", INK if keep else LINE, 9)
    text(p, 14, 18, f"boxes below {s.conf:.0%} sure are ignored", MUTED)


def il_size(p, s, w, h, t):
    size = s.imgsz or 1920
    cutoff = {960: 26, 1280: 18, 1600: 13, 1920: 10}.get(size, 10)
    for i, hh in enumerate((56, 40, 30, 22, 16, 12, 9)):
        x = 26 + i * (w - 52) / 7
        person(p, x + 10, 92, hh, IDLE)
        if hh >= cutoff:
            box(p, x + 10 - hh * 0.3, 92 - hh - 2, hh * 0.6, hh + 4, GO, 1.2)
    text(p, 14, 18, "smaller people found at higher detail (slower)", MUTED)


# ---------------------------------------------------------------- controls
class Switch(QAbstractButton):
    def __init__(self, on):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(42, 24)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setPen(QPen(C(ACCENT), 2) if self.hasFocus() else Qt.NoPen)
        p.setBrush(C(GO if on else LINE))
        p.drawRoundedRect(QRectF(1, 1, 40, 22), 11, 11)
        p.setPen(Qt.NoPen)
        p.setBrush(C(BG if on else INK))
        p.drawEllipse(QPointF(30 if on else 12, 12), 8, 8)
        p.end()


class ThemeCard(QAbstractButton):
    """A theme drawn in its own colours: its background, its name in its text colour, its lamps."""

    def __init__(self, name, current):
        super().__init__()
        self.name, self.t, self.current = name, THEMES[name], current
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip(f"Use the {name} theme")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t, w = self.t, self.width()
        ring = ACCENT if self.current else (ACCENT if self.hasFocus() else LINE)
        p.setPen(QPen(C(ring), 2.5 if self.current else 1))
        p.setBrush(C(t["bg"]))
        p.drawRoundedRect(QRectF(1.5, 1.5, w - 3, 61), 9, 9)
        text(p, 12, 27, self.name, t["ink"], 11)
        p.setPen(Qt.NoPen)
        for i, k in enumerate(("go", "stop", "idle", "accent")):
            p.setBrush(C(t[k]))
            p.drawEllipse(QPointF(19 + i * 17, 45), 6, 6)
        if self.current:
            text(p, w - 12, 49, "in use", t["muted"], 9, align=Qt.AlignRight)
        p.end()


class Lamp(QWidget):
    """Big signal-lamp readout: a lit lamp, a count, a word."""

    def __init__(self, color, word):
        super().__init__()
        self.color, self.word, self.n = color, word, 0
        self.setFixedSize(150, 56)

    def set(self, n):
        if n != self.n:
            self.n = n
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        lit = self.n > 0
        if lit:
            p.setPen(Qt.NoPen)
            p.setBrush(C(globals()[self.color], 60))
            p.drawEllipse(QPointF(24, 28), 20, 20)
        p.setPen(QPen(C(LINE), 2))
        p.setBrush(C(globals()[self.color]) if lit else C(SUNK))
        p.drawEllipse(QPointF(24, 28), 13, 13)
        text(p, 52, 34, str(self.n), INK, 22, True)
        text(p, 52 + 16 * len(str(self.n)) + 10, 33, self.word, MUTED, 11)
        p.end()


class Stage(QLabel):
    dropped = Signal(str)

    def __init__(self):
        super().__init__("Open a video or start the webcam.\nYou can also drop a video file here.")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(480, 300)
        self.restyle()
        self.setAcceptDrops(True)
        self.img = None

    def restyle(self):
        self.setStyleSheet(f"background: {VIDEO}; color: {MUTED}; font-family: '{HEAD}'; font-size: 15px;")

    def show_image(self, img):
        self.img = img
        self.rescale()

    def rescale(self):
        if self.img is not None:
            self.setPixmap(QPixmap.fromImage(self.img).scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        self.rescale()
        super().resizeEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.dropped.emit(e.mimeData().urls()[0].toLocalFile())


# ---------------------------------------------------------------- video thread
class Worker(QThread):
    frame = Signal(QImage, dict)
    status = Signal(str)

    def __init__(self, source, settings):
        super().__init__()
        self.source, self.s = source, settings
        self.running, self.paused, self.rec_path, self.writer = True, False, None, None

    def run(self):
        try:
            self.play()
        except Exception as e:
            log = os.path.join(QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation), "error.log")
            with open(log, "w") as f:
                traceback.print_exc(file=f)
            self.status.emit(f"Stopped: {type(e).__name__}: {e}  (details in {log})")
        finally:
            if self.writer is not None:
                self.writer.release()

    def play(self):
        live, what = is_live(self.source), describe(self.source, self.s.cameras)
        self.status.emit(f"Connecting to {what}…")
        if live:
            feed = Latest(self.source)
            t = time.time()
            while feed.frame is None and self.running and time.time() - t < 15:
                self.msleep(50)
            if feed.frame is None:
                feed.alive = False
                self.status.emit(f"No picture from {what}. {no_picture_help(self.source)}")
                return
            fps = 10.0   # replaced by the measured detection speed: live frames are dropped to stay current
        else:
            cap = cv2.VideoCapture(self.source)
            if not cap.isOpened():
                self.status.emit(f"Can't open {what}. Is it a video file?")
                return
            fps = cap.get(cv2.CAP_PROP_FPS) or 30
        self.status.emit("Loading models (first time takes a moment)…")
        eng = Engine(self.s, fps)
        try:
            while self.running:
                if self.paused:
                    self.msleep(30)
                    continue
                t0 = time.time()
                if live:
                    img = feed.take()
                    if img is None:
                        if feed.lost:
                            self.status.emit(f"Lost {what}, reconnecting…")
                        self.msleep(10)
                        continue
                else:
                    ok, img = cap.read()
                    if not ok:
                        self.status.emit("Finished. Open another video or press Play to restart.")
                        break
                frame, st = eng.process(img)
                if live:   # "1 s still" must mean 1 s of real time at whatever speed detection runs
                    eng.fps = 0.9 * eng.fps + 0.1 / max(time.time() - t0, 1e-3)
                if self.rec_path:
                    if self.writer is None:
                        self.writer = cv2.VideoWriter(self.rec_path, cv2.VideoWriter_fourcc(*"mp4v"),
                                                      round(eng.fps, 1), frame.shape[1::-1])
                    self.writer.write(frame)
                elif self.writer is not None:
                    self.writer.release()
                    self.writer = None
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                self.frame.emit(QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy(), st)
                if not live:
                    self.msleep(max(0, int((1 / fps - (time.time() - t0)) * 1000)))   # no faster than real time
        finally:
            if live:
                feed.alive = False
            else:
                cap.release()


# ---------------------------------------------------------------- cameras
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")   # RTSP over Wi-Fi: TCP drops fewer frames

BRANDS = {   # RTSP path of the main stream, by CCTV brand
    "Hikvision": "/Streaming/Channels/101",
    "Dahua / Amcrest": "/cam/realmonitor?channel=1&subtype=0",
    "Reolink": "/h264Preview_01_main",
    "TP-Link Tapo": "/stream1",
    "Uniview": "/media/video1",
    "Other (type the path)": "",
}


def camera_url(kind, ip, port="", user="", password="", path=""):
    """phone = the Android 'IP Webcam' app, cctv = RTSP camera/recorder, link = a full address as typed."""
    ip = ip.strip()
    if kind == "phone":
        return f"http://{ip}:{port or 8080}/video"
    if kind == "cctv":
        auth = f"{quote(user, safe='')}:{quote(password, safe='')}@" if user else ""
        path = path.strip()
        return f"rtsp://{auth}{ip}:{port or 554}{'' if not path or path.startswith('/') else '/'}{path}"
    return ip


def hide_password(url):
    return re.sub(r"(://[^:/@]+:)[^@]*@", r"\1•••@", url)


def is_live(source):
    return isinstance(source, int) or "://" in str(source)


def describe(source, cameras=()):
    if isinstance(source, int):
        return f"webcam {source + 1}"
    for c in cameras:
        if c["url"] == source:
            return c["name"]
    return hide_password(source) if "://" in source else os.path.basename(source)


def no_picture_help(source):
    if isinstance(source, int):
        return ("Close other apps using the camera (Zoom, Teams, Camera) and check Windows Settings > "
                "Privacy > Camera lets desktop apps use it.")
    if source.startswith("http"):
        return ("Check the phone and this PC are on the same Wi-Fi, the IP Webcam app is running "
                "(Start server), and the address opens in a browser.")
    return "Check the IP address, username and password, and that RTSP is turned on in the camera's settings."


def open_source(source):
    if isinstance(source, int):
        return cv2.VideoCapture(source, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    return cv2.VideoCapture(source, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 8000,
                                                     cv2.CAP_PROP_READ_TIMEOUT_MSEC, 8000])


class Latest:
    """Reads a live camera on its own thread and keeps only the newest frame, so a detector slower
    than the camera shows what is happening now instead of falling further behind. Reconnects
    by itself when the connection drops."""

    def __init__(self, source):
        self.source, self.frame, self.lost, self.alive = source, None, False, True
        self.lock = threading.Lock()
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        cap = open_source(self.source)
        while self.alive:
            ok, f = cap.read() if cap.isOpened() else (False, None)
            if ok:
                self.lost = False
                with self.lock:
                    self.frame = f
                continue
            self.lost = True
            cap.release()
            time.sleep(2)
            if self.alive:
                cap = open_source(self.source)
        cap.release()

    def take(self):
        with self.lock:
            f, self.frame = self.frame, None
        return f


class Probe(QThread):
    done = Signal(str)

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        cap = open_source(self.url)
        ok, f = cap.read() if cap.isOpened() else (False, None)
        cap.release()
        self.done.emit(f"Connected: {f.shape[1]}x{f.shape[0]} picture." if ok else
                       f"No picture. {no_picture_help(self.url)}")


class AddCamera(QDialog):
    """Add a phone (IP Webcam app), a CCTV camera / recorder (RTSP) or any stream link."""
    KINDS = [("phone", "Phone"), ("cctv", "CCTV camera"), ("link", "Other link")]
    HELP = {
        "phone": "1. Install the free <b>IP Webcam</b> app on an Android phone.<br>2. Connect the phone to the "
                 "same Wi-Fi as this PC.<br>3. In the app tap <b>Start server</b> and type the IP it shows "
                 "(like 192.168.1.23) below.",
        "cctv": "Most CCTV cameras and recorders (NVR/DVR) stream over <b>RTSP</b>. Use the camera's IP "
                "address and the username and password you log in to it with. Pick the brand to fill in "
                "the stream path. The password is saved on this PC only.",
        "link": "Paste any stream address: <b>rtsp://</b>, <b>http://</b> (MJPEG), or a video file path. "
                "Example: rtsp://admin:password@192.168.1.64:554/stream1",
    }

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Add a camera")
        self.setMinimumWidth(520)
        self.kind, self.probe = "phone", None
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 20)
        v.setSpacing(12)
        v.addWidget(QLabel("Add a camera", objectName="section"))
        seg = QWidget(objectName="seg")
        hb = QHBoxLayout(seg)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(0)
        grp, self.kind_btn = QButtonGroup(seg), {}
        for k, label in self.KINDS:
            b = self.kind_btn[k] = QPushButton(label, checkable=True)
            b.clicked.connect(lambda _=False, k=k: self.set_kind(k))
            grp.addButton(b)
            hb.addWidget(b)
        v.addWidget(seg)
        self.help = QLabel(objectName="hint", wordWrap=True, textFormat=Qt.RichText)
        v.addWidget(self.help)
        self.form = QFormLayout()
        self.form.setSpacing(8)
        self.f = {k: QLineEdit() for k in ("name", "ip", "port", "user", "password", "path", "link")}
        self.f["password"].setEchoMode(QLineEdit.Password)
        self.brand = QComboBox()
        self.brand.addItems(BRANDS)
        self.brand.currentTextChanged.connect(lambda b: (self.f["path"].setText(BRANDS[b]), self.refresh()))
        self.f["path"].setText(BRANDS["Hikvision"])
        for w in self.f.values():
            w.textChanged.connect(self.refresh)
        rows = [("Name", self.f["name"]), ("IP address", self.f["ip"]), ("Port", self.f["port"]),
                ("Username", self.f["user"]), ("Password", self.f["password"]), ("Brand", self.brand),
                ("Stream path", self.f["path"]), ("Address", self.f["link"])]
        for label, w in rows:
            self.form.addRow(QLabel(label, objectName="title"), w)
        v.addLayout(self.form)
        self.preview = QLabel(objectName="hint", wordWrap=True)
        self.result = QLabel(objectName="hint", wordWrap=True)
        v.addWidget(self.preview)
        v.addWidget(self.result)
        bar = QHBoxLayout()
        self.btn_test = QPushButton("Test connection", clicked=self.test)
        bar.addWidget(self.btn_test)
        bar.addStretch()
        bar.addWidget(QPushButton("Cancel", clicked=self.reject))
        self.btn_ok = QPushButton("Save and play", clicked=self.accept, default=True)
        bar.addWidget(self.btn_ok)
        v.addLayout(bar)
        self.set_kind("phone")

    def set_kind(self, kind):
        self.kind = kind
        self.kind_btn[kind].setChecked(True)
        show = {"phone": {"name", "ip", "port"}, "cctv": {"name", "ip", "port", "user", "password", "brand", "path"},
                "link": {"name", "link"}}[kind]
        for i, key in enumerate(("name", "ip", "port", "user", "password", "brand", "path", "link")):
            self.form.setRowVisible(i, key in show)
        self.f["port"].setPlaceholderText("8080" if kind == "phone" else "554")
        self.f["ip"].setPlaceholderText("192.168.1.23" if kind == "phone" else "192.168.1.64")
        self.f["name"].setPlaceholderText({"phone": "Phone camera", "cctv": "Front door", "link": "My stream"}[kind])
        self.help.setText(self.HELP[kind])
        self.result.setText("")
        self.refresh()

    def url(self):
        f = {k: w.text() for k, w in self.f.items()}
        if self.kind == "link":
            return f["link"].strip()
        return camera_url(self.kind, f["ip"], f["port"].strip(), f["user"], f["password"], f["path"])

    def name(self):
        return self.f["name"].text().strip() or self.f["name"].placeholderText()

    def refresh(self):
        ready = bool(self.f["link"].text().strip() if self.kind == "link" else self.f["ip"].text().strip())
        self.preview.setText(f"Will connect to:  {hide_password(self.url())}" if ready else "")
        self.btn_ok.setEnabled(ready)
        self.btn_test.setEnabled(ready)

    def test(self):
        self.result.setText("Testing… (up to 8 seconds)")
        self.btn_test.setEnabled(False)
        self.probe = Probe(self.url())
        self.probe.done.connect(lambda msg: (self.result.setText(msg), self.btn_test.setEnabled(True)))
        self.probe.start()


# ---------------------------------------------------------------- window
class Studio(QMainWindow):
    def __init__(self):
        super().__init__()
        cfg = QStandardPaths.writableLocation(QStandardPaths.AppConfigLocation)
        os.makedirs(cfg, exist_ok=True)
        self.cfg_path = os.path.join(cfg, "settings.json")
        self.s = Settings.load(self.cfg_path)
        self.worker, self.source = None, None
        self.illus = []
        self.save_timer = QTimer(self, singleShot=True, interval=400, timeout=lambda: self.s.save(self.cfg_path))
        self.setWindowTitle("Motion Studio")
        self.resize(1440, 900)
        set_theme(self.s.theme)
        self.build()
        self.apply_theme(self.s.theme)
        tick = QTimer(self, interval=33, timeout=self.animate)
        tick.start()

    # ---- layout
    def build(self):
        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        left = QVBoxLayout()
        left.setContentsMargins(20, 16, 20, 16)
        left.setSpacing(12)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Motion Studio", objectName="brand"))
        bar.addStretch()
        self.btn_open = QPushButton("Open video", clicked=self.open_file)
        self.btn_cam = QPushButton("Camera ▾")
        self.cam_menu = QMenu(self)
        self.cam_menu.aboutToShow.connect(self.fill_camera_menu)
        self.btn_cam.setMenu(self.cam_menu)
        self.btn_play = QPushButton("Pause", clicked=self.toggle_pause, enabled=False)
        self.btn_rec = QPushButton("Record", checkable=True, clicked=self.toggle_record, enabled=False)
        for b in (self.btn_open, self.btn_cam, self.btn_play, self.btn_rec):
            b.setCursor(Qt.PointingHandCursor)
            bar.addWidget(b)
        left.addLayout(bar)
        self.stage = Stage()
        self.stage.dropped.connect(self.start)
        left.addWidget(self.stage, 1)
        readout = QHBoxLayout()
        self.lamp_go, self.lamp_stop = Lamp("GO", "moving"), Lamp("STOP", "stopped")
        readout.addWidget(self.lamp_go)
        readout.addWidget(self.lamp_stop)
        readout.addSpacing(10)
        self.info = QLabel("", objectName="status")
        readout.addWidget(self.info, 1)
        left.addLayout(readout)
        self.status = QLabel("Pick a video to start.", objectName="status")
        left.addWidget(self.status)
        lay.addLayout(left, 1)

        panel = QWidget(objectName="panel")
        panel.setFixedWidth(440)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget(objectName="sections")
        self.form = QVBoxLayout(inner)
        self.form.setContentsMargins(22, 4, 22, 22)
        self.form.setSpacing(0)
        self.settings_ui()
        self.form.addStretch()
        scroll.setWidget(inner)
        pl.addWidget(scroll)
        foot = QHBoxLayout()
        foot.setContentsMargins(22, 10, 22, 14)
        foot.addWidget(QLabel("Changes apply instantly and are saved.", objectName="hint"))
        foot.addStretch()
        foot.addWidget(QPushButton("Reset to defaults", clicked=self.reset))
        pl.addLayout(foot)
        lay.addWidget(panel)

    def section(self, name):
        self.form.addWidget(QLabel(name, objectName="section"))

    def row(self, title, hint, control, draw=None, value_label=None):
        w = QWidget(objectName="row")
        w.setAttribute(Qt.WA_StyledBackground)
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 12, 0, 12)
        v.setSpacing(6)
        top = QHBoxLayout()
        top.addWidget(QLabel(title, objectName="title"), 1)
        if value_label:
            top.addWidget(value_label)
        if not isinstance(control, QSlider):
            top.addWidget(control)
        v.addLayout(top)
        h = QLabel(hint, objectName="hint")
        h.setWordWrap(True)
        v.addWidget(h)
        if isinstance(control, QSlider):
            v.addWidget(control)
        if draw:
            il = Illus(self.s, draw)
            self.illus.append(il)
            v.addWidget(il)
        self.form.addWidget(w)
        return w

    def changed(self):
        self.save_timer.start()
        for il in self.illus:
            il.update()

    def toggle(self, key, title, hint, draw=None):
        sw = Switch(getattr(self.s, key))
        sw.toggled.connect(lambda on: (setattr(self.s, key, on), self.changed()))
        self.controls[key] = sw
        return self.row(title, hint, sw, draw)

    def slider(self, key, title, hint, lo, hi, step, fmt, draw=None, cast=float):
        sl = QSlider(Qt.Horizontal)
        sl.setRange(0, round((hi - lo) / step))
        val = QLabel(fmt(getattr(self.s, key)), objectName="value")

        def moved(i):
            x = cast(lo + i * step)
            setattr(self.s, key, round(x, 4) if cast is float else x)
            val.setText(fmt(getattr(self.s, key)))
            self.changed()
        sl.setValue(round((getattr(self.s, key) - lo) / step))
        sl.valueChanged.connect(moved)
        self.controls[key] = (sl, lo, step)
        return self.row(title, hint, sl, draw, val)

    def choice(self, key, title, hint, options, draw=None):
        box_ = QWidget(objectName="seg")
        hb = QHBoxLayout(box_)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(0)
        grp = QButtonGroup(box_)
        for value, label in options:
            b = QPushButton(label, checkable=True)
            b.setChecked(getattr(self.s, key) == value)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, v=value: (setattr(self.s, key, v), self.changed()))
            grp.addButton(b)
            hb.addWidget(b)
        self.controls[key] = grp
        w = self.row(title, hint, QWidget(), draw)
        w.layout().insertWidget(2, box_)
        return w

    def color(self, key, title):
        b = QPushButton()
        b.setFixedSize(44, 26)
        paint = lambda: b.setStyleSheet(f"background: {getattr(self.s, key)}; border: 1px solid {LINE}; border-radius: 6px;")
        paint()

        def pick():
            c = QColorDialog.getColor(QColor(getattr(self.s, key)), self, title)
            if c.isValid():
                setattr(self.s, key, c.name())
                paint()
                self.changed()
        b.clicked.connect(pick)
        self.controls[key] = b
        self.row(title, "", b).findChild(QLabel, "hint").hide()

    def settings_ui(self):
        self.controls = {}
        pct = lambda x: f"{x:.0%}"
        self.section("What to show")
        self.choice("show", "Boxes", "Box everything the camera sees from the start, or only things once they move.",
                    [("everything", "Everything"), ("moved", "Only things that moved")], il_show)
        self.toggle("people", "People", "Find people and outline their bodies.")
        self.toggle("objects", "Objects", "Find vehicles, signs, trees, animals and about 600 other kinds of things.")
        self.toggle("masks", "Body outlines", "Draw people as their body shape instead of a box.")
        self.toggle("labels", "Labels", "Show the name and state above each box.")

        self.section("Connected parts")
        self.toggle("group_parts", "Group parts into one thing",
                    "A bicycle's wheels, a car's plate and doors become part of the bicycle or car. "
                    "Turn off to box every part on its own.", il_group)
        self.slider("part_overlap", "How far inside", "A part has to sit at least this far inside the bigger box.",
                    0.4, 1.0, 0.05, pct, il_overlap)
        self.toggle("depth_check", "Use depth", "Only group things at the same distance from the camera, so a car "
                    "parked in front of a building isn't swallowed by the building. People are never grouped into "
                    "anything.")
        self.slider("depth_tolerance", "Depth difference allowed", "How different in distance a part may be and still "
                    "count as part of the bigger thing.", 0.02, 0.4, 0.02, pct, il_depth_tol)

        self.section("Depth")
        self.toggle("depth_meter", "Depth meter", "A bar beside every box: the fuller it is, the closer the thing is.", il_meter)
        self.toggle("depth_view", "Depth picture", "Show the whole depth map in the corner. Warm = near, cool = far.")
        self.slider("depth_every", "Measure depth every", "Fewer measurements = faster video.", 1, 10, 1,
                    lambda x: f"{x} frame{'s' * (x > 1)}", cast=int)

        self.section("Movement")
        self.slider("move_ratio", "Movement needed", "How far a box must shift, as a share of its own height, to count "
                    "as moving. Near and far things are judged alike.", 0.02, 0.3, 0.01, pct, il_move)
        self.slider("shape_change", "Pose change needed", "For people standing in place: how much new body area "
                    "(an arm going up) counts as moving.", 0.1, 1.5, 0.05, pct, il_pose)
        self.slider("confirm", "Frames to confirm", "Ignores one-frame glitches. Higher = calmer but slower to react.",
                    1, 6, 1, lambda x: f"{x}", il_confirm, cast=int)
        self.slider("still_seconds", "Stop delay", "How long without moving before green turns red.",
                    0.2, 4.0, 0.1, lambda x: f"{x:.1f} s", il_hold)

        self.section("Edges and camera")
        self.toggle("entering", "Arrivals are moving", "Anything that comes in from the edge of the picture is green "
                    "from its first frame.", il_enter)
        self.slider("edge", "Edge width", "How close to the edge something must first appear to count as arriving.",
                    0.005, 0.08, 0.005, lambda x: f"{x:.1%}")
        self.toggle("camera_fix", "Remove camera shake", "Measures how the camera itself moved and subtracts it, so a "
                    "shaky or panning camera doesn't make everything look like it moves.", il_camera)

        self.section("Detection")
        self.slider("conf", "Certainty needed", "How sure the detector must be before it draws a box. Lower finds more, "
                    "with more mistakes.", 0.05, 0.9, 0.05, pct, il_conf)
        self.choice("imgsz", "Detail", "Higher detail finds small and far-away things but runs slower.",
                    [(0, "Auto"), (960, "960"), (1280, "1280"), (1920, "1920")], il_size)

        self.section("Look")
        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 12, 0, 12)
        g.setSpacing(10)
        for i, name in enumerate(THEMES):
            card = ThemeCard(name, name == self.s.theme)
            card.clicked.connect(lambda _=False, n=name: self.apply_theme(n, True))
            g.addWidget(card, i // 2, i % 2)
        self.form.addWidget(grid)
        self.color("color_moving", "Moving")
        self.color("color_still", "Stopped")
        self.color("color_idle", "Hasn't moved")

    def rebuild_settings(self):
        sb = self.form.parentWidget().parentWidget().parentWidget().verticalScrollBar()
        pos = sb.value()
        while self.form.count():
            item = self.form.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.illus = []
        self.settings_ui()
        self.form.addStretch()
        QTimer.singleShot(0, lambda: sb.setValue(pos))

    def apply_theme(self, name, recolor_boxes=False):
        """Restyle the whole app. Picking a theme also gives the video boxes that theme's colours."""
        set_theme(name)
        self.s.theme = name if name in THEMES else DEFAULT_THEME
        if recolor_boxes:
            self.s.color_moving, self.s.color_still, self.s.color_idle = GO, STOP, IDLE
        QApplication.instance().setStyleSheet(qss())
        self.stage.restyle()
        self.rebuild_settings()
        for w in self.findChildren(QWidget):
            w.update()
        self.changed()

    def reset(self):
        fresh = Settings(cameras=self.s.cameras)   # resetting settings doesn't forget saved cameras
        for k in fresh.__dataclass_fields__:
            setattr(self.s, k, getattr(fresh, k))
        self.apply_theme(fresh.theme)

    # ---- video
    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open video", "", "Videos (*.mp4 *.avi *.mov *.mkv *.webm);;All files (*)")
        if path:
            self.start(path)

    def fill_camera_menu(self):
        m = self.cam_menu
        m.clear()
        for i, label in enumerate(("Webcam (built-in)", "Webcam 2 (USB)", "Webcam 3 (USB)")):
            m.addAction(label, lambda i=i: self.start(i))
        m.addSeparator()
        for c in self.s.cameras:
            m.addAction(c["name"], lambda c=c: self.start(c["url"]))
        m.addAction("Add phone or CCTV camera…", self.add_camera)
        if self.s.cameras:
            forget = m.addMenu("Forget a camera")
            for c in self.s.cameras:
                forget.addAction(c["name"], lambda c=c: (self.s.cameras.remove(c), self.changed()))

    def add_camera(self):
        d = AddCamera(self)
        if d.exec():
            cam = {"name": d.name(), "url": d.url()}
            self.s.cameras = [c for c in self.s.cameras if c["name"] != cam["name"]] + [cam]
            self.changed()
            self.start(cam["url"])

    def start(self, source):
        if self.worker:
            self.worker.running = False
            self.worker.wait()
        self.source = source
        self.worker = Worker(source, self.s)
        self.worker.frame.connect(self.on_frame)
        self.worker.status.connect(self.status.setText)
        self.worker.finished.connect(self.on_finished)
        self.worker.start()
        self.btn_play.setEnabled(True)
        self.btn_play.setText("Pause")
        self.btn_rec.setEnabled(True)
        self.btn_rec.setChecked(False)

    def on_frame(self, img, st):
        self.stage.show_image(img)
        self.lamp_go.set(st["moving"])
        self.lamp_stop.set(st["still"])
        self.info.setText(f"{st['things']} thing{'s' * (st['things'] != 1)} on screen   ·   {st['parts']} part{'s' * (st['parts'] != 1)} grouped   ·   {st['fps']:.1f} fps")
        name = describe(self.source, self.s.cameras)
        self.status.setText(f"Playing {name}" + ("   ·   recording" if self.btn_rec.isChecked() else ""))

    def on_finished(self):
        if self.worker and not self.worker.running:
            return
        self.btn_play.setText("Play")

    def toggle_pause(self):
        if self.worker is None or self.worker.isFinished():
            if self.source is not None:
                self.start(self.source)
            return
        self.worker.paused = not self.worker.paused
        self.btn_play.setText("Play" if self.worker.paused else "Pause")
        if self.worker.paused:
            self.status.setText("Paused")

    def toggle_record(self, on):
        if not self.worker:
            return
        if on:
            path, _ = QFileDialog.getSaveFileName(self, "Save recording", "motion_recording.mp4", "MP4 video (*.mp4)")
            if not path:
                self.btn_rec.setChecked(False)
                return
            self.worker.rec_path = path
            self.btn_rec.setText("Stop recording")
        else:
            self.worker.rec_path = None
            self.btn_rec.setText("Record")

    def animate(self):
        for il in self.illus:
            if not il.visibleRegion().isEmpty():
                il.update()

    def closeEvent(self, e):
        if self.worker:
            self.worker.running = False
            self.worker.wait()
        self.s.save(self.cfg_path)
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("MotionStudio")
    icon = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))), "studio.ico")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    win = Studio()
    win.show()
    if len(sys.argv) > 1 and sys.argv[1] != "--shot":
        win.start(int(sys.argv[1]) if sys.argv[1].isdigit() else sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
