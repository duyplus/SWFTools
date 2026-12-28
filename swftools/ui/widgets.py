"""Modern rounded, animated Canvas widgets for Tkinter (zero external dependencies)."""

from __future__ import annotations

import math
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, Sequence

from swftools.ui.icons import load_svg_icon
from swftools.ui.preview import encode_png_rgb

BG_ROOT = "#090E1A"
BG_CARD = "#111827"
BG_CARD_ALT = "#182235"
BG_WELL = "#0B1220"
BG_ROW_ALT = "#0E172A"
BG_ROW_HOVER = "#16243D"
BG_ROW_SELECT = "#1D3557"

BORDER = "#1F2937"
BORDER_LIGHT = "#334155"
BORDER_FOCUS = "#38BDF8"

TEXT = "#F8FAFC"
TEXT_SECONDARY = "#CBD5E1"
TEXT_MUTED = "#94A3B8"

ACCENT_RUN = "#22C55E"
ACCENT_RUN_HOVER = "#16A34A"
ACCENT_RUN_PRESS = "#15803D"
ACCENT_RUN_FG = "#052E16"

ACCENT_SKY = "#38BDF8"
ACCENT_SKY_BG = "#0284C7"
ACCENT_SKY_HOVER = "#0369A1"
ACCENT_SKY_SOFT = "#0C2D48"

BTN_SEC_BG = "#1E293B"
BTN_SEC_HOVER = "#2B3B55"
BTN_GHOST_BG = "#111827"
BTN_GHOST_HOVER = "#1E293B"
BTN_DANGER_BG = "#DC2626"
BTN_DANGER_HOVER = "#B91C1C"

STATUS_OK = "#4ADE80"
STATUS_ERROR = "#F87171"


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _lerp_color(c1: str, c2: str, t: float) -> str:
    t = max(0.0, min(1.0, t))
    r1, g1, b1 = _hex_to_rgb(c1)
    r2, g2, b2 = _hex_to_rgb(c2)
    r = int(round(r1 + (r2 - r1) * t))
    g = int(round(g1 + (g2 - g1) * t))
    b = int(round(b1 + (b2 - b1) * t))
    return f"#{r:02X}{g:02X}{b:02X}"


def _rounded_rect_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    w = max(1.0, x2 - x1)
    h = max(1.0, y2 - y1)
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


def draw_rounded_rect(
    canvas: tk.Canvas,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    r: float,
    *,
    fill: str = "",
    outline: str = "",
    width: float = 1.0,
    dash: tuple[int, ...] | None = None,
    tags: str | tuple[str, ...] = (),
) -> int:
    pts = _rounded_rect_points(x1, y1, x2, y2, r)
    kwargs: dict = {
        "smooth": True,
        "splinesteps": 16,
        "fill": fill,
        "outline": outline,
        "width": width,
        "tags": tags,
    }
    if dash is not None:
        kwargs["dash"] = dash
    return canvas.create_polygon(pts, **kwargs)


_BUTTON_PALETTES = {
    "primary": (ACCENT_RUN, ACCENT_RUN_HOVER, ACCENT_RUN_PRESS, ACCENT_RUN, ACCENT_RUN_FG),
    "sky": (ACCENT_SKY_BG, ACCENT_SKY_HOVER, "#075985", ACCENT_SKY, TEXT),
    "secondary": (BTN_SEC_BG, BTN_SEC_HOVER, "#334155", BORDER_LIGHT, TEXT),
    "ghost": (BTN_GHOST_BG, BTN_GHOST_HOVER, "#1F2937", BORDER, TEXT_SECONDARY),
    "danger": (BTN_DANGER_BG, BTN_DANGER_HOVER, "#991B1B", "#EF4444", TEXT),
}


class RoundedButton(tk.Canvas):
    """Pill/rounded button with smooth color transitions and optional vector icon."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        command: Callable[[], None],
        *,
        variant: str = "secondary",
        icon: str | None = None,
        radius: int = 8,
        height: int = 34,
        padx: int = 14,
        font: tuple | None = None,
        bg_surface: str | None = None,
    ) -> None:
        surface = bg_surface or str(parent.cget("bg"))
        self._palette = _BUTTON_PALETTES.get(variant, _BUTTON_PALETTES["secondary"])
        self._text = text
        self._command = command
        self._icon = icon
        self._radius = radius
        self._height = height
        self._padx = padx
        self._font = font or ("Segoe UI", 9, "bold" if variant in ("primary", "sky") else "normal")
        self._tk_font = tkfont.Font(root=parent, font=self._font)

        self._enabled = True
        self._hovered = False
        self._pressed = False
        self._focused = False
        self._cur_bg = self._palette[0]
        self._anim_id: str | None = None
        self._icon_photo: tk.PhotoImage | None = None

        width = self._compute_width()
        super().__init__(
            parent,
            width=width,
            height=height,
            bg=surface,
            highlightthickness=0,
            bd=0,
            takefocus=1,
            cursor="hand2",
        )
        self._redraw()

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<FocusIn>", self._on_focus_in)
        self.bind("<FocusOut>", self._on_focus_out)
        self.bind("<Return>", self._on_key_activate)
        self.bind("<space>", self._on_key_activate)
        self.bind("<Destroy>", self._on_destroy)

    def _compute_width(self) -> int:
        txt_w = self._tk_font.measure(self._text)
        icon_size = 15 if self._height >= 32 else 13
        icon_w = (icon_size + 7) if self._icon else 0
        return max(60, txt_w + icon_w + self._padx * 2)

    def _target_bg(self) -> str:
        if not self._enabled:
            return "#161E2E"
        if self._pressed:
            return self._palette[2]
        if self._hovered:
            return self._palette[1]
        return self._palette[0]

    def _animate_to(self, target: str, steps: int = 6) -> None:
        if self._anim_id is not None:
            self.after_cancel(self._anim_id)
            self._anim_id = None
        start = self._cur_bg
        if start == target:
            self._redraw()
            return

        def step(i: int) -> None:
            self._anim_id = None
            t = i / steps
            self._cur_bg = _lerp_color(start, target, t)
            self._redraw()
            if i < steps:
                self._anim_id = self.after(16, step, i + 1)

        step(1)

    def _redraw(self) -> None:
        self.delete("all")
        w = max(int(self["width"]), self.winfo_width() if self.winfo_width() > 1 else 0)
        h = self._height
        outline = BORDER_FOCUS if self._focused and self._enabled else (self._palette[3] if self._enabled else BORDER)
        fg = self._palette[4] if self._enabled else TEXT_MUTED

        draw_rounded_rect(
            self,
            1,
            1,
            w - 1,
            h - 1,
            self._radius,
            fill=self._cur_bg,
            outline=outline,
            width=1.4 if self._focused and self._enabled else 1.0,
        )

        cy = h / 2.0
        txt_w = self._tk_font.measure(self._text)
        if self._icon:
            icon_size = 15 if h >= 32 else 13
            gap = 7
            total_w = icon_size + gap + txt_w
            start_x = (w - total_w) / 2.0
            self._icon_photo = load_svg_icon(self, self._icon, icon_size, fg)
            self.create_image(start_x + icon_size / 2.0, cy, image=self._icon_photo, anchor="center")
            self.create_text(start_x + icon_size + gap, cy, text=self._text, anchor="w", fill=fg, font=self._font)
        else:
            self.create_text(w / 2.0, cy, text=self._text, anchor="center", fill=fg, font=self._font)

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        if self._enabled:
            self._animate_to(self._target_bg())

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._pressed = False
        self._animate_to(self._target_bg())

    def _on_press(self, _e=None) -> None:
        if not self._enabled:
            return
        self._pressed = True
        self._cur_bg = self._target_bg()
        self._redraw()

    def _on_release(self, event=None) -> None:
        if not self._enabled:
            return
        was_pressed = self._pressed
        self._pressed = False
        self._animate_to(self._target_bg(), steps=4)
        if was_pressed and event is not None:
            if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
                self._command()

    def _on_focus_in(self, _e=None) -> None:
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _e=None) -> None:
        self._focused = False
        self._redraw()

    def _on_key_activate(self, _e=None) -> str:
        if self._enabled:
            self._command()
        return "break"

    def _on_destroy(self, _e=None) -> None:
        if self._anim_id is not None:
            try:
                self.after_cancel(self._anim_id)
            except tk.TclError:
                pass
            self._anim_id = None

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow", takefocus=1 if enabled else 0)
        if not enabled:
            self._hovered = False
            self._pressed = False
        self._cur_bg = self._target_bg()
        self._redraw()

    def set_text(self, text: str) -> None:
        self._text = text
        super().configure(width=self._compute_width())
        self._redraw()

    def set_icon(self, icon: str | None) -> None:
        self._icon = icon
        super().configure(width=self._compute_width())
        self._redraw()

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            st = kw.pop("state")
            self.set_enabled(st != "disabled")
        if "text" in kw:
            self.set_text(kw.pop("text"))
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def __getitem__(self, key: str):
        if key == "state":
            return "normal" if self._enabled else "disabled"
        if key == "text":
            return self._text
        return super().__getitem__(key)


def _render_toggle_png(
    pos: float,
    bg_hex: str,
    off_hex: str,
    on_hex: str,
    knob_hex: str,
) -> bytes:
    """Render an anti-aliased 40x22 pill toggle switch using signed distance fields."""
    w, h = 40, 22
    cy = 11.0
    x1, x2 = 11.0, 29.0
    track_r = 9.5
    knob_r = 6.8
    cx = x1 + pos * (x2 - x1)

    bg_r, bg_g, bg_b = _hex_to_rgb(bg_hex)
    tr_hex = _lerp_color(off_hex, on_hex, pos)
    tr_r, tr_g, tr_b = _hex_to_rgb(tr_hex)
    kn_r, kn_g, kn_b = _hex_to_rgb(knob_hex)

    rgb = bytearray(w * h * 3)
    idx = 0
    for y in range(h):
        py = y + 0.5
        dy_c = py - cy
        dy_sh = py - (cy + 0.8)
        for x in range(w):
            px = x + 0.5
            qx = x1 if px < x1 else (x2 if px > x2 else px)
            d_track = math.hypot(px - qx, dy_c) - track_r
            a_track = max(0.0, min(1.0, 0.5 - d_track))

            r_f = bg_r + (tr_r - bg_r) * a_track
            g_f = bg_g + (tr_g - bg_g) * a_track
            b_f = bg_b + (tr_b - bg_b) * a_track

            if a_track > 0.0:
                d_sh = math.hypot(px - cx, dy_sh) - (knob_r + 0.4)
                a_sh = max(0.0, min(1.0, 0.5 - d_sh)) * 0.22 * a_track
                r_f *= 1.0 - a_sh
                g_f *= 1.0 - a_sh
                b_f *= 1.0 - a_sh

            d_knob = math.hypot(px - cx, dy_c) - knob_r
            a_knob = max(0.0, min(1.0, 0.5 - d_knob))
            if a_knob > 0.0:
                r_f = r_f + (kn_r - r_f) * a_knob
                g_f = g_f + (kn_g - g_f) * a_knob
                b_f = b_f + (kn_b - b_f) * a_knob

            rgb[idx] = int(round(r_f))
            rgb[idx + 1] = int(round(g_f))
            rgb[idx + 2] = int(round(b_f))
            idx += 3

    return encode_png_rgb(bytes(rgb), w, h)


class ToggleSwitch(tk.Frame):
    """Animated anti-aliased pill toggle switch paired with a clickable label."""

    def __init__(
        self,
        parent: tk.Misc,
        text: str,
        variable: tk.BooleanVar,
        *,
        command: Callable[[], None] | None = None,
        bg_surface: str | None = None,
    ) -> None:
        surface = bg_surface or str(parent.cget("bg"))
        if not surface.startswith("#") or len(surface) != 7:
            r16, g16, b16 = parent.winfo_rgb(surface)
            surface = f"#{r16 >> 8:02X}{g16 >> 8:02X}{b16 >> 8:02X}"
        super().__init__(parent, bg=surface, takefocus=1, cursor="hand2")
        self._surface = surface
        self._var = variable
        self._command = command
        self._enabled = True
        self._step_idx = 6 if self._var.get() else 0
        self._anim_id: str | None = None

        self._photos_enabled = [
            tk.PhotoImage(
                master=self,
                data=_render_toggle_png(i / 6.0, surface, "#263244", ACCENT_RUN, TEXT),
                format="png",
            )
            for i in range(7)
        ]
        self._photos_disabled = [
            tk.PhotoImage(
                master=self,
                data=_render_toggle_png(i / 6.0, surface, "#1A2230", "#166534", TEXT_MUTED),
                format="png",
            )
            for i in range(7)
        ]

        self._canvas = tk.Canvas(self, width=40, height=22, bg=surface, highlightthickness=0, bd=0)
        self._canvas.pack(side="left")
        self._img_id = self._canvas.create_image(20, 11, image=self._current_photo())

        self._label = tk.Label(
            self,
            text=text,
            bg=surface,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 9),
            padx=7,
            cursor="hand2",
        )
        self._label.pack(side="left")

        self._trace_id = self._var.trace_add("write", lambda *_: self._sync_from_var())

        for widget in (self, self._canvas, self._label):
            widget.bind("<Button-1>", self._on_click)
        self.bind("<space>", self._on_key)
        self.bind("<Return>", self._on_key)
        self.bind("<Destroy>", self._on_destroy)

    def _current_photo(self) -> tk.PhotoImage:
        bank = self._photos_enabled if self._enabled else self._photos_disabled
        return bank[self._step_idx]

    def _on_click(self, _e=None) -> None:
        if not self._enabled:
            return
        self._var.set(not self._var.get())
        if self._command is not None:
            self._command()

    def _on_key(self, _e=None) -> str:
        self._on_click()
        return "break"

    def _sync_from_var(self) -> None:
        target_step = 6 if self._var.get() else 0
        if self._anim_id is not None:
            self.after_cancel(self._anim_id)
            self._anim_id = None

        def tick() -> None:
            self._anim_id = None
            if self._step_idx < target_step:
                self._step_idx += 1
            elif self._step_idx > target_step:
                self._step_idx -= 1
            self._draw()
            if self._step_idx != target_step:
                self._anim_id = self.after(15, tick)

        if self._step_idx != target_step:
            tick()

    def _draw(self) -> None:
        self._canvas.itemconfigure(self._img_id, image=self._current_photo())

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        cur = "hand2" if enabled else "arrow"
        super().configure(cursor=cur, takefocus=1 if enabled else 0)
        self._label.configure(fg=TEXT_SECONDARY if enabled else TEXT_MUTED, cursor=cur)
        self._draw()

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            self.set_enabled(kw.pop("state") != "disabled")
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def _on_destroy(self, _e=None) -> None:
        if self._anim_id is not None:
            try:
                self.after_cancel(self._anim_id)
            except tk.TclError:
                pass
            self._anim_id = None
        try:
            self._var.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass


class SmoothScrollbar(tk.Canvas):
    """Auto-hiding, slim dark rounded scrollbar for Treeview."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        command: Callable[..., None],
        bg_surface: str = BG_WELL,
        width: int = 10,
    ) -> None:
        super().__init__(parent, width=width, bg=bg_surface, highlightthickness=0, bd=0)
        self._command = command
        self._first = 0.0
        self._last = 1.0
        self._hovered = False
        self._dragging = False
        self._drag_offset = 0.0
        self._thumb_y1 = 0.0
        self._thumb_y2 = 0.0

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set(self, first, last) -> None:
        self._first = max(0.0, min(1.0, float(first)))
        self._last = max(self._first, min(1.0, float(last)))
        self._draw()

    def _scrollable(self) -> bool:
        return not (self._first <= 0.001 and self._last >= 0.999)

    def _draw(self) -> None:
        self.delete("all")
        if not self._scrollable():
            return
        h = self.winfo_height() if self.winfo_height() > 1 else int(float(self.cget("height")))
        w = self.winfo_width() if self.winfo_width() > 1 else int(float(self.cget("width")))
        if h <= 4 or w <= 4:
            return

        pad_y = 4.0
        track_h = max(1.0, h - pad_y * 2)
        span = max(0.05, self._last - self._first)
        thumb_h = max(28.0, min(track_h, span * track_h))
        max_travel = max(0.0, track_h - thumb_h)
        denom = max(1e-6, 1.0 - span)
        frac = min(1.0, max(0.0, self._first / denom))

        y1 = pad_y + frac * max_travel
        y2 = y1 + thumb_h
        self._thumb_y1 = y1
        self._thumb_y2 = y2

        color = "#64748B" if self._dragging else ("#475569" if self._hovered else "#2B3A52")
        draw_rounded_rect(self, 2, y1, w - 3, y2, 3, fill=color, outline="")

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self._draw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        if not self._dragging:
            self._draw()

    def _on_press(self, event: tk.Event) -> None:
        if not self._scrollable():
            return
        h = max(1.0, float(self.winfo_height()))
        if self._thumb_y1 <= event.y <= self._thumb_y2:
            self._dragging = True
            self._drag_offset = event.y - self._thumb_y1
            self._draw()
        else:
            span = self._last - self._first
            target = max(0.0, min(1.0 - span, (event.y / h) - span / 2.0))
            self._command("moveto", str(target))

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragging:
            return
        h = max(1.0, float(self.winfo_height()))
        pad_y = 4.0
        track_h = max(1.0, h - pad_y * 2)
        thumb_h = max(1.0, self._thumb_y2 - self._thumb_y1)
        max_travel = max(1.0, track_h - thumb_h)
        new_y1 = max(pad_y, min(pad_y + max_travel, event.y - self._drag_offset))
        frac = (new_y1 - pad_y) / max_travel
        span = self._last - self._first
        self._command("moveto", str(frac * max(0.0, 1.0 - span)))

    def _on_release(self, _e=None) -> None:
        self._dragging = False
        self._draw()


class SmoothProgressBar(tk.Canvas):
    """Eased pill progress bar with smooth 60fps fill interpolation."""

    def __init__(self, parent: tk.Misc, *, height: int = 10, bg_surface: str = BG_ROOT) -> None:
        super().__init__(parent, height=height, bg=bg_surface, highlightthickness=0, bd=0)
        self._height = height
        self._maximum = 1.0
        self._target = 0.0
        self._display = 0.0
        self._color = ACCENT_SKY
        self._anim_id: str | None = None

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Destroy>", self._on_destroy)

    def set_progress(self, value: float, maximum: float | None = None, *, color: str | None = None) -> None:
        if maximum is not None:
            self._maximum = max(1.0, float(maximum))
        if color is not None:
            self._color = color
        self._target = max(0.0, min(self._maximum, float(value)))
        if self._anim_id is None:
            self._tick()

    def _tick(self) -> None:
        self._anim_id = None
        diff = self._target - self._display
        if abs(diff) <= 0.01:
            self._display = self._target
            self._draw()
            return
        self._display += diff * 0.28
        self._draw()
        self._anim_id = self.after(16, self._tick)

    def _draw(self) -> None:
        self.delete("all")
        w = max(20, self.winfo_width())
        h = self._height
        r = h / 2.0
        draw_rounded_rect(self, 0, 0, w - 1, h - 1, r, fill=BG_WELL, outline=BORDER)

        frac = max(0.0, min(1.0, self._display / self._maximum)) if self._maximum > 0 else 0.0
        fill_w = w * frac
        if fill_w >= 4:
            draw_rounded_rect(self, 0, 0, fill_w - 1, h - 1, r, fill=self._color, outline="")

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        max_v = kw.pop("maximum", None)
        val_v = kw.pop("value", None)
        if max_v is not None or val_v is not None:
            self.set_progress(
                val_v if val_v is not None else self._target,
                max_v if max_v is not None else self._maximum,
            )
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def __setitem__(self, key: str, value) -> None:
        if key in ("value", "maximum"):
            self.configure(**{key: value})
        else:
            super().__setitem__(key, value)

    def __getitem__(self, key: str):
        if key == "value":
            return self._target
        if key == "maximum":
            return self._maximum
        return super().__getitem__(key)

    def _on_destroy(self, _e=None) -> None:
        if self._anim_id is not None:
            try:
                self.after_cancel(self._anim_id)
            except tk.TclError:
                pass
            self._anim_id = None


class DropZone(tk.Canvas):
    """Dashed rounded drop zone with upload icon, hover tint, and drop flash."""

    def __init__(
        self,
        parent: tk.Misc,
        *,
        on_click_area: Callable[[], None],
        on_pick_files: Callable[[], None],
        on_pick_dir: Callable[[], None],
    ) -> None:
        super().__init__(parent, height=92, bg=BG_ROOT, highlightthickness=0, bd=0, cursor="hand2")
        self._on_click_area = on_click_area
        self._hovered = False
        self._flash_active = False
        self._flash_id: str | None = None
        self._upload_photo: tk.PhotoImage | None = None

        self._btns_frame = tk.Frame(self, bg=BG_CARD)
        self.btn_add_files = RoundedButton(
            self._btns_frame,
            "Chọn file GIF",
            on_pick_files,
            variant="sky",
            icon="file",
            height=36,
            bg_surface=BG_CARD,
        )
        self.btn_add_files.pack(side="left", padx=(0, 8))
        self.btn_add_dir = RoundedButton(
            self._btns_frame,
            "Chọn thư mục",
            on_pick_dir,
            variant="secondary",
            icon="folder",
            height=36,
            bg_surface=BG_CARD,
        )
        self.btn_add_dir.pack(side="left")
        self._btns_win = self.create_window(0, 0, window=self._btns_frame, anchor="e")

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Destroy>", self._on_destroy)

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self._draw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._draw()

    def _on_click(self, _e=None) -> None:
        self._on_click_area()

    def flash_drop(self) -> None:
        if self._flash_id is not None:
            self.after_cancel(self._flash_id)
        self._flash_active = True
        self._draw()
        self._flash_id = self.after(550, self._end_flash)

    def _end_flash(self) -> None:
        self._flash_id = None
        self._flash_active = False
        self._draw()

    def _draw(self) -> None:
        self.delete("chrome")
        w = max(400, self.winfo_width())
        h = max(84, self.winfo_height())

        if self._flash_active:
            fill = "#0D2B3E"
            outline = ACCENT_RUN
            dash = None
        elif self._hovered:
            fill = "#141F33"
            outline = ACCENT_SKY
            dash = (6, 4)
        else:
            fill = BG_CARD
            outline = BORDER_LIGHT
            dash = (6, 4)

        self._btns_frame.configure(bg=fill)
        self.btn_add_files.configure(bg=fill)
        self.btn_add_dir.configure(bg=fill)

        draw_rounded_rect(self, 1, 1, w - 2, h - 2, 12, fill=fill, outline=outline, width=1.4, dash=dash, tags="chrome")

        cy = h / 2.0
        # Upload icon circle badge
        cx = 42
        self.create_oval(cx - 20, cy - 20, cx + 20, cy + 20, fill=ACCENT_SKY_SOFT, outline="#1E4976", width=1, tags="chrome")
        self._upload_photo = load_svg_icon(self, "upload", 20, ACCENT_SKY)
        self.create_image(cx, cy, image=self._upload_photo, anchor="center", tags="chrome")

        self.create_text(
            76,
            cy - 10,
            text="Kéo & thả file .gif hoặc thư mục trực tiếp vào đây",
            anchor="w",
            fill=TEXT,
            font=("Segoe UI", 10, "bold"),
            tags="chrome",
        )
        self.create_text(
            76,
            cy + 12,
            text="Hỗ trợ ảnh tĩnh/động, giữ nguyên kênh alpha trong suốt và tên tiếng Việt",
            anchor="w",
            fill=TEXT_MUTED,
            font=("Segoe UI", 9),
            tags="chrome",
        )
        self.coords(self._btns_win, w - 18, cy)

    def _on_destroy(self, _e=None) -> None:
        if self._flash_id is not None:
            try:
                self.after_cancel(self._flash_id)
            except tk.TclError:
                pass
            self._flash_id = None


class RoundedEntry(tk.Frame):
    """Rounded dark text input with placeholder overlay and inline clear button."""

    def __init__(
        self,
        parent: tk.Misc,
        textvariable: tk.StringVar,
        *,
        placeholder: str = "",
        bg_surface: str = BG_CARD,
    ) -> None:
        super().__init__(parent, bg=bg_surface, height=34)
        self.pack_propagate(False)
        self._var = textvariable
        self._placeholder = placeholder
        self._focused = False
        self._enabled = True

        self._canvas = tk.Canvas(self, height=34, bg=bg_surface, highlightthickness=0, bd=0)
        self._canvas.pack(fill="both", expand=True)

        self.entry = tk.Entry(
            self._canvas,
            textvariable=self._var,
            bg=BG_WELL,
            fg=TEXT,
            disabledbackground=BG_WELL,
            disabledforeground=TEXT_MUTED,
            insertbackground=ACCENT_SKY,
            relief="flat",
            bd=0,
            font=("Consolas", 9),
        )
        self._entry_win = self._canvas.create_window(12, 17, window=self.entry, anchor="w")

        self._ph_label = tk.Label(
            self._canvas,
            text=placeholder,
            bg=BG_WELL,
            fg="#64748B",
            font=("Segoe UI", 9),
            bd=0,
            padx=0,
            pady=0,
            cursor="xterm",
        )
        self._ph_win = self._canvas.create_window(12, 17, window=self._ph_label, anchor="w")

        self._clear_hover = False
        self._clear_photo: tk.PhotoImage | None = None
        self._clear_id = self._canvas.create_image(0, 17, anchor="center")

        self._trace_id = self._var.trace_add("write", lambda *_: self._sync_overlay())
        self.entry.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.entry.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self._ph_label.bind("<Button-1>", lambda _e: self.entry.focus_set())
        self._canvas.tag_bind(self._clear_id, "<Button-1>", lambda _e: self._clear())
        self._canvas.tag_bind(self._clear_id, "<Enter>", lambda _e: self._set_clear_hover(True))
        self._canvas.tag_bind(self._clear_id, "<Leave>", lambda _e: self._set_clear_hover(False))
        self._canvas.bind("<Configure>", lambda _e: self._layout())
        self.bind("<Destroy>", self._on_destroy)

        self._sync_overlay()

    def _clear(self) -> None:
        if self._enabled:
            self._var.set("")
            self.entry.focus_set()

    def _set_clear_hover(self, hovered: bool) -> None:
        self._clear_hover = hovered
        self._canvas.configure(cursor="hand2" if hovered and self._enabled and self._var.get() else "")
        self._sync_overlay()

    def _set_focus(self, focused: bool) -> None:
        self._focused = focused
        self._draw_border()
        self._sync_overlay()

    def _sync_overlay(self) -> None:
        has_text = bool(self._var.get())
        self._canvas.itemconfigure(self._ph_win, state="hidden" if (has_text or self._focused) else "normal")
        if has_text and self._enabled:
            self._clear_photo = load_svg_icon(self, "x", 13, TEXT if self._clear_hover else TEXT_MUTED)
            self._canvas.itemconfigure(self._clear_id, image=self._clear_photo, state="normal")
        else:
            self._canvas.itemconfigure(self._clear_id, state="hidden")

    def _layout(self) -> None:
        w = max(80, self._canvas.winfo_width())
        self._draw_border()
        self._canvas.itemconfigure(self._entry_win, width=max(40, w - 46))
        self._canvas.coords(self._clear_id, w - 16, 17)

    def _draw_border(self) -> None:
        self._canvas.delete("border")
        w = max(80, self._canvas.winfo_width())
        outline = BORDER_FOCUS if self._focused and self._enabled else BORDER_LIGHT
        draw_rounded_rect(self._canvas, 1, 1, w - 1, 33, 8, fill=BG_WELL, outline=outline, width=1.2 if self._focused else 1.0, tags="border")
        self._canvas.tag_lower("border")

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            st = kw.pop("state")
            self._enabled = st != "disabled"
            self.entry.configure(state=st)
            self._sync_overlay()
            self._draw_border()
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def _on_destroy(self, _e=None) -> None:
        try:
            self._var.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass


class FpsStepper(tk.Frame):
    """Compact rounded - [ FPS ] + stepper control (1..60) with centered SVG icons."""

    def __init__(
        self,
        parent: tk.Misc,
        textvariable: tk.StringVar,
        *,
        min_val: int = 1,
        max_val: int = 60,
        bg_surface: str = BG_CARD,
    ) -> None:
        super().__init__(parent, bg=bg_surface, height=32, width=108)
        self.pack_propagate(False)
        self._var = textvariable
        self._min = min_val
        self._max = max_val
        self._enabled = True
        self._hover_side: str | None = None
        self._minus_photo: tk.PhotoImage | None = None
        self._plus_photo: tk.PhotoImage | None = None

        self._canvas = tk.Canvas(self, width=108, height=32, bg=bg_surface, highlightthickness=0, bd=0)
        self._canvas.pack(fill="both", expand=True)

        self._entry = tk.Entry(
            self._canvas,
            textvariable=self._var,
            bg=BG_WELL,
            fg=TEXT,
            disabledbackground=BG_WELL,
            disabledforeground=TEXT_MUTED,
            insertbackground=ACCENT_SKY,
            relief="flat",
            bd=0,
            highlightthickness=0,
            width=3,
            justify="center",
            font=("Consolas", 10, "bold"),
        )
        self._canvas.create_window(54, 16, window=self._entry, anchor="center")

        self._redraw_chrome()
        self._canvas.bind("<Motion>", self._on_motion)
        self._canvas.bind("<Leave>", self._on_leave)
        self._canvas.bind("<Button-1>", self._on_click)

    def _redraw_chrome(self) -> None:
        self._canvas.delete("chrome")
        draw_rounded_rect(self._canvas, 1, 1, 107, 31, 8, fill=BG_WELL, outline=BORDER_LIGHT, tags="chrome")

        for side, cx in (("minus", 18), ("plus", 90)):
            hovered = self._hover_side == side and self._enabled
            if hovered:
                self._canvas.create_oval(cx - 10, 6, cx + 10, 26, fill="#1E293B", outline="", tags="chrome")
            col = TEXT if hovered else (TEXT_SECONDARY if self._enabled else TEXT_MUTED)
            icon_name = "minus" if side == "minus" else "plus"
            photo = load_svg_icon(self, icon_name, 13, col)
            if side == "minus":
                self._minus_photo = photo
            else:
                self._plus_photo = photo
            self._canvas.create_image(cx, 16, image=photo, anchor="center", tags="chrome")

        self._canvas.tag_lower("chrome")

    def _hit_side(self, x: float) -> str | None:
        if x < 34:
            return "minus"
        if x > 74:
            return "plus"
        return None

    def _on_motion(self, event: tk.Event) -> None:
        side = self._hit_side(event.x)
        if side != self._hover_side:
            self._hover_side = side
            self._canvas.configure(cursor="hand2" if (side and self._enabled) else "arrow")
            self._redraw_chrome()

    def _on_leave(self, _e=None) -> None:
        if self._hover_side is not None:
            self._hover_side = None
            self._canvas.configure(cursor="arrow")
            self._redraw_chrome()

    def _on_click(self, event: tk.Event) -> None:
        side = self._hit_side(event.x)
        if side == "minus":
            self._step(-1)
        elif side == "plus":
            self._step(1)

    def _step(self, delta: int) -> None:
        if not self._enabled:
            return
        try:
            cur = int(self._var.get().strip())
        except ValueError:
            cur = 24
        nxt = max(self._min, min(self._max, cur + delta))
        self._var.set(str(nxt))

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            st = kw.pop("state")
            self._enabled = st != "disabled"
            self._entry.configure(state=st)
            self._redraw_chrome()
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure


class SmoothSlider(tk.Canvas):
    """Slim dark pill slider with circular thumb bound to an IntVar."""

    def __init__(
        self,
        parent: tk.Misc,
        variable: tk.IntVar,
        *,
        from_: int = 0,
        to: int = 100,
        width: int = 96,
        height: int = 24,
        command: Callable[[], None] | None = None,
        bg_surface: str = BG_CARD,
    ) -> None:
        super().__init__(parent, width=width, height=height, bg=bg_surface, highlightthickness=0, bd=0, cursor="hand2")
        self._var = variable
        self._from = int(from_)
        self._to = int(to)
        self._width = width
        self._height = height
        self._command = command
        self._enabled = True
        self._hovered = False
        self._dragging = False

        self._trace_id = self._var.trace_add("write", lambda *_: self._draw())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Destroy>", self._on_destroy)
        self._draw()

    def _set_hover(self, hovered: bool) -> None:
        self._hovered = hovered
        self._draw()

    def _set_from_x(self, x: float) -> None:
        pad = 8.0
        w = max(32.0, float(self.winfo_width() if self.winfo_width() > 1 else self._width))
        span = max(1.0, w - pad * 2)
        frac = max(0.0, min(1.0, (x - pad) / span))
        val = int(round(self._from + frac * (self._to - self._from)))
        if val != self._var.get():
            self._var.set(val)
            if self._command is not None:
                self._command()

    def _on_press(self, event: tk.Event) -> None:
        if not self._enabled:
            return
        self._dragging = True
        self._set_from_x(event.x)

    def _on_drag(self, event: tk.Event) -> None:
        if self._enabled and self._dragging:
            self._set_from_x(event.x)

    def _on_release(self, _e=None) -> None:
        self._dragging = False
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        w = float(self.winfo_width() if self.winfo_width() > 1 else self._width)
        h = float(self._height)
        cy = h / 2.0
        pad = 8.0
        span = max(1.0, w - pad * 2)

        val = max(self._from, min(self._to, self._var.get()))
        frac = (val - self._from) / max(1, self._to - self._from)
        cx = pad + frac * span

        trough_col = "#1E293B" if self._enabled else "#151C28"
        fill_col = ACCENT_SKY if self._enabled else "#334155"
        draw_rounded_rect(self, pad, cy - 2.5, w - pad, cy + 2.5, 2.5, fill=trough_col, outline="")
        if cx > pad + 2:
            draw_rounded_rect(self, pad, cy - 2.5, cx, cy + 2.5, 2.5, fill=fill_col, outline="")

        r = 6.5 if (self._hovered or self._dragging) and self._enabled else 5.5
        knob_col = TEXT if self._enabled else TEXT_MUTED
        knob_out = ACCENT_SKY if (self._hovered or self._dragging) and self._enabled else BORDER_LIGHT
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=knob_col, outline=knob_out, width=1.2)

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            st = kw.pop("state")
            self._enabled = st != "disabled"
            super().configure(cursor="hand2" if self._enabled else "arrow")
            self._draw()
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def _on_destroy(self, _e=None) -> None:
        try:
            self._var.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass


class SegmentedControl(tk.Frame):
    """Compact pill segmented selector bound to a StringVar."""

    def __init__(
        self,
        parent: tk.Misc,
        variable: tk.StringVar,
        options: Sequence[tuple[str, str]],
        *,
        command: Callable[[], None] | None = None,
        bg_surface: str = BG_CARD,
    ) -> None:
        super().__init__(parent, bg=BG_WELL, highlightthickness=1, highlightbackground=BORDER_LIGHT, padx=2, pady=2)
        self._var = variable
        self._items = list(options)
        self._command = command
        self._enabled = True
        self._hover_val: str | None = None
        self._labels: dict[str, tk.Label] = {}

        for val, text in self._items:
            lbl = tk.Label(
                self,
                text=text,
                font=("Segoe UI", 8, "bold"),
                padx=9,
                pady=3,
                cursor="hand2",
            )
            lbl.pack(side="left", padx=1)
            lbl.bind("<Button-1>", lambda _e, v=val: self._select(v))
            lbl.bind("<Enter>", lambda _e, v=val: self._set_hover(v))
            lbl.bind("<Leave>", lambda _e: self._set_hover(None))
            self._labels[val] = lbl

        self._trace_id = self._var.trace_add("write", lambda *_: self._refresh())
        self.bind("<Destroy>", self._on_destroy)
        self._refresh()

    def _set_hover(self, val: str | None) -> None:
        self._hover_val = val
        self._refresh()

    def _select(self, val: str) -> None:
        if not self._enabled:
            return
        if self._var.get() != val:
            self._var.set(val)
            if self._command is not None:
                self._command()

    def _refresh(self) -> None:
        cur = self._var.get()
        for val, lbl in self._labels.items():
            active = val == cur
            if not self._enabled:
                lbl.configure(
                    bg=BG_ROW_SELECT if active else BG_WELL,
                    fg=TEXT_MUTED,
                    cursor="arrow",
                )
            elif active:
                lbl.configure(bg=BG_ROW_SELECT, fg=ACCENT_SKY, cursor="hand2")
            elif val == self._hover_val:
                lbl.configure(bg=BG_ROW_HOVER, fg=TEXT, cursor="hand2")
            else:
                lbl.configure(bg=BG_WELL, fg=TEXT_MUTED, cursor="hand2")

    def configure(self, cnf=None, **kw):  # type: ignore[override]
        if "state" in kw:
            st = kw.pop("state")
            self._enabled = st != "disabled"
            self._refresh()
        if kw or cnf:
            return super().configure(cnf, **kw)
        return None

    config = configure

    def _on_destroy(self, _e=None) -> None:
        try:
            self._var.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass
