"""Crisp Lucide-style SVG icons rendered natively via Tk 9.0 PhotoImage(format='svg')."""

from __future__ import annotations

import tkinter as tk

_SVG_BODY: dict[str, tuple[str, bool]] = {
    "file": (
        '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/>'
        '<path d="M14 2v4a2 2 0 0 0 2 2h4"/>'
        '<path d="M9 15h6"/>'
        '<path d="M12 12v6"/>',
        False,
    ),
    "folder": (
        '<path d="M12 10v6"/>'
        '<path d="M9 13h6"/>'
        '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
        False,
    ),
    "folder_open": (
        '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
        False,
    ),
    "upload": (
        '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>'
        '<polyline points="17 8 12 3 7 8"/>'
        '<line x1="12" x2="12" y1="3" y2="15"/>',
        False,
    ),
    "play": (
        '<polygon points="6 4 20 12 6 20 6 4"/>',
        True,
    ),
    "pause": (
        '<rect x="6" y="4" width="4" height="16" rx="1"/>'
        '<rect x="14" y="4" width="4" height="16" rx="1"/>',
        True,
    ),
    "bolt": (
        '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
        True,
    ),
    "trash": (
        '<path d="M3 6h18"/>'
        '<path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>'
        '<path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>',
        False,
    ),
    "x": (
        '<path d="M18 6 6 18"/>'
        '<path d="m6 6 12 12"/>',
        False,
    ),
    "x_circle": (
        '<circle cx="12" cy="12" r="10"/>'
        '<path d="m15 9-6 6"/>'
        '<path d="m9 9 6 6"/>',
        False,
    ),
    "open": (
        '<path d="M15 3h6v6"/>'
        '<path d="M10 14 21 3"/>'
        '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
        False,
    ),
    "stop": (
        '<rect x="5" y="5" width="14" height="14" rx="2"/>',
        True,
    ),
    "minus": (
        '<path d="M5 12h14"/>',
        False,
    ),
    "plus": (
        '<path d="M5 12h14"/>'
        '<path d="M12 5v14"/>',
        False,
    ),
    "image": (
        '<rect width="18" height="18" x="3" y="3" rx="2" ry="2"/>'
        '<circle cx="9" cy="9" r="2"/>'
        '<path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21"/>',
        False,
    ),
    "pipette": (
        '<path d="m2 22 1-1h3l9-9"/>'
        '<path d="M3 21v-3l9-9"/>'
        '<path d="m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4.4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3l.4.4Z"/>',
        False,
    ),
}

ICON_NAMES = tuple(_SVG_BODY.keys())


def make_svg_markup(name: str, size: int, color: str) -> str:
    """Build an SVG string for the named icon at (size x size) in hex color."""
    if name not in _SVG_BODY:
        raise ValueError(f"Unknown icon: {name}")
    body, filled = _SVG_BODY[name]
    if filled:
        attrs = f'fill="{color}" stroke="none"'
    else:
        attrs = f'fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
        f'viewBox="0 0 24 24" {attrs}>{body}</svg>'
    )


def load_svg_icon(master: tk.Misc, name: str, size: int = 16, color: str = "#F8FAFC") -> tk.PhotoImage:
    """Load and cache a native Tk 9.0 SVG PhotoImage scoped to the widget's toplevel."""
    top = master.winfo_toplevel()
    cache: dict[tuple[str, int, str], tk.PhotoImage] | None = getattr(top, "_svg_icon_cache", None)
    if cache is None:
        cache = {}
        setattr(top, "_svg_icon_cache", cache)

    key = (name, size, color)
    img = cache.get(key)
    if img is None:
        markup = make_svg_markup(name, size, color)
        img = tk.PhotoImage(master=top, data=markup, format="svg")
        cache[key] = img
    return img
