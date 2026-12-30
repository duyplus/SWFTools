"""Modern OLED-dark Tkinter GUI for SWFTools GIF -> SWF conversion."""

from __future__ import annotations

import io
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.colorchooser as colorchooser
import tkinter.filedialog as filedialog
import tkinter.messagebox as messagebox
import tkinter.ttk as ttk
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from core.bgremove import (
    BgRemoveConfig,
    compute_content_bbox,
    detect_background_colors,
    format_hex_color,
    process_frames,
    sample_region_color,
)
from core.gif2swf import (
    collect_gif_paths,
    convert_file,
    decode_gif,
    find_duplicate_outputs,
    plan_batch_outputs,
)
from interface.icons import load_svg_icon
from interface.animation import AnimationTab
from interface.preview import (
    composite_checkerboard,
    compute_preview_size,
    encode_png_rgb,
    scale_rgba,
)
from interface.widgets import (
    ACCENT_RUN,
    ACCENT_SKY,
    ACCENT_SKY_SOFT,
    BG_CARD,
    BG_CARD_ALT,
    BG_ROOT,
    BG_ROW_ALT,
    BG_ROW_HOVER,
    BG_ROW_SELECT,
    BG_WELL,
    BORDER,
    BORDER_LIGHT,
    STATUS_ERROR,
    STATUS_OK,
    TEXT,
    TEXT_MUTED,
    TEXT_SECONDARY,
    FpsStepper,
    RoundedButton,
    RoundedButton,
    RoundedEntry,
    SegmentedControl,
    SmoothProgressBar,
    SmoothScrollbar,
    SmoothSlider,
    ToggleSwitch,
    draw_rounded_rect,
)
from interface.win32 import (
    WindowsFileDropTarget,
    enable_dpi_awareness,
)

PREVIEW_MAX_W = 540
PREVIEW_MAX_H = 420
PREVIEW_CAP_W = 680
PREVIEW_CAP_H = 520


@dataclass
class QueueItem:
    src: Path
    dst: Path
    info: str = "-"
    status: str = "Sẵn sàng"
    tag: str = "ready"


def _norm(path: Path) -> str:
    s = str(path.resolve())
    return s.lower() if os.name == "nt" else s


def _resolve_icon_path() -> Path | None:
    candidates: list[Path] = []
    if hasattr(sys, "_MEIPASS"):
        candidates.append(Path(getattr(sys, "_MEIPASS")) / "icon.ico")
    candidates.append(Path(__file__).resolve().parents[1] / "icon.ico")
    candidates.append(Path(sys.executable).resolve().parent / "icon.ico")
    for p in candidates:
        if p.is_file():
            return p
    return None


def _load_logo_photo(master: tk.Misc, size: int) -> tk.PhotoImage:
    icon_path = _resolve_icon_path()
    if icon_path is not None:
        try:
            from PIL import Image

            with Image.open(icon_path) as img:
                rgba = img.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                rgba.save(buf, format="PNG")
            return tk.PhotoImage(master=master, data=buf.getvalue(), format="png")
        except Exception:
            pass
    return load_svg_icon(master, "bolt", max(14, size // 2), ACCENT_SKY)


class Gif2SwfApp:
    """Main application window for GIF -> SWF conversion."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("SWFTools 1.0.0 | DUYPLUS")
        self.root.configure(bg=BG_ROOT)
        self.root.minsize(1000, 700)
        icon_path = _resolve_icon_path()
        if icon_path is not None and os.name == "nt":
            try:
                self.root.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

        self._items: list[QueueItem] = []
        self._item_keys: set[str] = set()
        self._root_dirs: list[Path] = []
        self._last_output_dir: Path | None = None
        self._hover_iid: str | None = None

        self._worker_queue: queue.Queue[tuple] = queue.Queue()
        self._preview_queue: queue.Queue[tuple] = queue.Queue()
        self._preview_poll_id: str | None = None
        self._preview_threads: list[threading.Thread] = []
        self._worker_thread: threading.Thread | None = None
        self._cancel_event = threading.Event()
        self._converting = False

        self._preview_gen = 0
        self._preview_after_id: str | None = None
        self._preview_debounce_id: str | None = None
        self._preview_resize_id: str | None = None
        self._last_preview_box: tuple[int, int] = (PREVIEW_MAX_W, PREVIEW_MAX_H)
        self._preview_raw_data: tuple[int, int, int, list[tuple[bytes, float]]] | None = None
        self._preview_scaled_data: tuple[int, int, list[tuple[bytes, float]]] | None = None
        self._preview_display_size: tuple[int, int] = (0, 0)
        self._preview_src_rect: tuple[int, int, int, int] = (0, 0, 1, 1)
        self._preview_photos: list[tk.PhotoImage] = []
        self._preview_delays: list[int] = []
        self._preview_orig_photos: list[tk.PhotoImage] = []
        self._preview_orig_delays: list[int] = []
        self._preview_proc_photos: list[tk.PhotoImage] = []
        self._preview_proc_delays: list[int] = []
        self._preview_idx = 0
        self._preview_paused = False
        self._compare_orig = False

        self.output_dir_var = tk.StringVar(value="")
        self.fps_var = tk.StringVar(value="24")
        self.fixed_fps_var = tk.BooleanVar(value=False)
        self.recursive_var = tk.BooleanVar(value=True)
        self.resize_w_var = tk.StringVar(value="")
        self.resize_h_var = tk.StringVar(value="")

        self.remove_bg_var = tk.BooleanVar(value=False)
        self.bg_mode_var = tk.StringVar(value="edge")
        self.bg_tolerance_var = tk.IntVar(value=28)
        self.bg_softness_var = tk.IntVar(value=12)
        self.bg_despeckle_var = tk.BooleanVar(value=False)
        self.auto_crop_var = tk.BooleanVar(value=False)
        self._bg_colors: list[tuple[int, int, int]] = []
        self._bg_detected_colors: tuple[tuple[int, int, int], ...] = ()
        self.bg_tol_label_var = tk.StringVar(value="28")
        self.bg_soft_label_var = tk.StringVar(value="12")

        self.status_var = tk.StringVar(value="Sẵn sàng · Kéo thả file GIF hoặc thư mục vào cửa sổ")
        self.progress_label_var = tk.StringVar(value="0 / 0")
        self.queue_title_var = tk.StringVar(value="Danh sách tệp (0)")
        self.preview_meta_var = tk.StringVar(value="Chọn một tệp GIF để xem trước")
        self.preview_sub_var = tk.StringVar(value="Ctrl+O chọn tệp · Ctrl+Enter chuyển đổi")

        self._configure_styles()
        self._build_ui()
        self._bind_events()

        self._drop_target = WindowsFileDropTarget(self.root, self._on_files_dropped)
        self._drop_target.attach()
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")

        style.configure(".", background=BG_ROOT, foreground=TEXT, font=("Segoe UI", 9))
        style.layout("Tools.TNotebook.Tab", [])
        style.layout("Tools.TNotebook", [("Tools.TNotebook.client", {"sticky": "nswe"})])
        style.configure(
            "Tools.TNotebook",
            background=BG_ROOT,
            borderwidth=0,
            bordercolor=BG_ROOT,
            lightcolor=BG_ROOT,
            darkcolor=BG_ROOT,
            tabmargins=(0, 0, 0, 0),
        )
        style.layout("Modern.Treeview", [("Modern.Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "Modern.Treeview",
            background=BG_WELL,
            fieldbackground=BG_WELL,
            foreground=TEXT,
            borderwidth=0,
            relief="flat",
            bordercolor=BG_WELL,
            lightcolor=BG_WELL,
            darkcolor=BG_WELL,
            rowheight=34,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Modern.Treeview.Heading",
            background=BG_CARD_ALT,
            foreground=TEXT_MUTED,
            relief="flat",
            borderwidth=0,
            bordercolor=BG_CARD_ALT,
            lightcolor=BG_CARD_ALT,
            darkcolor=BG_CARD_ALT,
            padding=(10, 8),
            font=("Segoe UI", 8, "bold"),
        )
        style.map("Modern.Treeview.Heading", background=[("active", "#202D44")], foreground=[("active", TEXT)])
        style.map(
            "Modern.Treeview",
            background=[("selected", BG_ROW_SELECT)],
            foreground=[("selected", TEXT)],
        )

    def _make_card(self, parent: tk.Misc, *, padx: int = 14, pady: int = 12) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=padx,
            pady=pady,
        )

    def _build_ui(self) -> None:
        # Unified top navigation bar (brand + modern pill tabs + context spec chip)
        topbar = tk.Frame(self.root, bg=BG_CARD, padx=18, pady=10)
        topbar.pack(fill="x")
        topbar.grid_columnconfigure(1, weight=1)

        brand = tk.Frame(topbar, bg=BG_CARD, cursor="hand2")
        brand.grid(row=0, column=0, sticky="w")

        logo_cv = tk.Canvas(brand, width=32, height=32, bg=BG_CARD, highlightthickness=0, bd=0, cursor="hand2")
        logo_cv.pack(side="left", padx=(0))
        self._logo_photo = _load_logo_photo(self.root, 30)
        logo_cv.create_image(16, 16, image=self._logo_photo, anchor="center")

        brand_lbl = tk.Label(
            brand,
            text="SWFTools",
            bg=BG_CARD,
            fg=TEXT,
            font=("Segoe UI", 14, "bold"),
            cursor="hand2",
        )
        brand_lbl.pack(side="left")
        for w in (brand, logo_cv, brand_lbl):
            w.bind("<Button-1>", lambda _e: self._show_about_dialog())

        # Centered segmented pill tab switcher synced with ttk.Notebook
        tab_track = tk.Frame(
            topbar,
            bg=BG_WELL,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=3,
            pady=3,
        )
        tab_track.grid(row=0, column=1)
        self._tab_buttons: dict[str, tk.Canvas] = {}
        self._tab_icons: dict[tuple[str, bool], tk.PhotoImage] = {}
        self._tab_hover: str | None = None
        for key, label, icon_name in (
            ("anim", "Tạo ảnh động", "image"),
            ("gif", "GIF → SWF", "bolt"),
        ):
            cv = tk.Canvas(
                tab_track,
                width=136 if key == "anim" else 118,
                height=30,
                bg=BG_WELL,
                highlightthickness=0,
                bd=0,
                cursor="hand2",
            )
            cv.pack(side="left", padx=2)
            self._tab_icons[(key, True)] = load_svg_icon(self.root, icon_name, 14, ACCENT_SKY)
            self._tab_icons[(key, False)] = load_svg_icon(self.root, icon_name, 14, TEXT_MUTED)
            cv._tab_label = label  # type: ignore[attr-defined]
            cv.bind("<Button-1>", lambda _e, k=key: self._select_top_tab(k))
            cv.bind("<Enter>", lambda _e, k=key: self._set_top_tab_hover(k))
            cv.bind("<Leave>", lambda _e: self._set_top_tab_hover(None))
            self._tab_buttons[key] = cv

        self._spec_chip = tk.Canvas(topbar, width=216, height=26, bg=BG_CARD, highlightthickness=0, bd=0)
        self._spec_chip.grid(row=0, column=2, sticky="e")

        # Crisp 1px divider below topbar
        tk.Frame(self.root, bg=BORDER, height=1).pack(fill="x")

        self.notebook = ttk.Notebook(self.root, style="Tools.TNotebook")
        self.notebook.pack(fill="both", expand=True)
        self.animation_tab = AnimationTab(self.notebook)
        self.notebook.add(self.animation_tab, text="Tạo ảnh động")
        self.gif_tab = tk.Frame(self.notebook, bg=BG_ROOT)
        self.notebook.add(self.gif_tab, text="GIF → SWF")
        outer = tk.Frame(self.gif_tab, bg=BG_ROOT, padx=16, pady=12)
        outer.pack(fill="both", expand=True)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(0, weight=1)

        # 1. Middle Split: Queue (left) + Preview (right)
        mid = tk.Frame(outer, bg=BG_ROOT)
        mid.grid(row=0, column=0, sticky="nsew", pady=(0, 12))
        mid.grid_columnconfigure(0, weight=1)
        mid.grid_columnconfigure(1, weight=1)
        mid.grid_rowconfigure(0, weight=1)

        # Left Card: Queue
        queue_card = self._make_card(mid, padx=14, pady=12)
        queue_card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        queue_card.grid_rowconfigure(1, weight=1)
        queue_card.grid_columnconfigure(0, weight=1)

        q_hdr = tk.Frame(queue_card, bg=BG_CARD)
        q_hdr.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        q_hdr.grid_columnconfigure(0, weight=1)

        tk.Label(
            q_hdr,
            textvariable=self.queue_title_var,
            bg=BG_CARD,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))

        q_actions = tk.Frame(q_hdr, bg=BG_CARD)
        q_actions.grid(row=0, column=1, sticky="e")
        self._add_popup: tk.Toplevel | None = None

        self.btn_add = RoundedButton(
            q_actions, "Chọn GIF...", self._show_add_menu, variant="sky", icon="folder", height=28, padx=10, radius=7, bg_surface=BG_CARD
        )
        self.btn_add.pack(side="left", padx=(0, 6))
        self.btn_remove = RoundedButton(
            q_actions, "Xóa chọn", self.remove_selected, variant="ghost", icon="trash", height=28, padx=8, radius=7, bg_surface=BG_CARD
        )
        self.btn_remove.pack(side="left", padx=(0, 6))
        self.btn_clear = RoundedButton(
            q_actions, "Xóa tất cả", self.clear_queue, variant="ghost", icon="x_circle", height=28, padx=8, radius=7, bg_surface=BG_CARD
        )
        self.btn_clear.pack(side="left")

        tree_wrap = tk.Frame(queue_card, bg=BG_WELL, highlightthickness=1, highlightbackground=BORDER)
        tree_wrap.grid(row=1, column=0, sticky="nsew")
        tree_wrap.grid_rowconfigure(0, weight=1)
        tree_wrap.grid_columnconfigure(0, weight=1)

        self.tree = ttk.Treeview(
            tree_wrap,
            columns=("src", "dst", "info", "status"),
            show="headings",
            selectmode="extended",
            style="Modern.Treeview",
        )
        self.tree.heading("src", text="TỆP NGUỒN", anchor="w")
        self.tree.heading("dst", text="ĐẦU RA", anchor="w")
        self.tree.heading("info", text="THÔNG TIN", anchor="w")
        self.tree.heading("status", text="TRẠNG THÁI", anchor="w")
        self.tree.column("src", width=145, minwidth=100)
        self.tree.column("dst", width=145, minwidth=100)
        self.tree.column("info", width=90, minwidth=80)
        self.tree.column("status", width=90, minwidth=85)

        self.tree.tag_configure("even", background=BG_WELL)
        self.tree.tag_configure("odd", background=BG_ROW_ALT)
        self.tree.tag_configure("hover", background=BG_ROW_HOVER)
        self.tree.tag_configure("ready", foreground=TEXT_MUTED)
        self.tree.tag_configure("working", foreground=ACCENT_SKY)
        self.tree.tag_configure("ok", foreground=STATUS_OK)
        self.tree.tag_configure("error", foreground=STATUS_ERROR)

        y_scroll = SmoothScrollbar(tree_wrap, command=self.tree.yview, bg_surface=BG_WELL)
        self.tree.configure(yscrollcommand=y_scroll.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")

        # Right Card: Live Animated Preview
        preview_card = self._make_card(mid, padx=14, pady=12)
        preview_card.grid(row=0, column=1, sticky="nsew")
        preview_card.grid_rowconfigure(1, weight=1)
        preview_card.grid_columnconfigure(0, weight=1)

        p_hdr = tk.Frame(preview_card, bg=BG_CARD)
        p_hdr.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        p_hdr.grid_columnconfigure(0, weight=1)
        tk.Label(
            p_hdr,
            text="Xem trước",
            bg=BG_CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
        ).grid(row=0, column=0, sticky="w")

        p_btns = tk.Frame(p_hdr, bg=BG_CARD)
        p_btns.grid(row=0, column=1, sticky="e")
        self.btn_compare_orig = RoundedButton(
            p_btns, "Xem gốc", self._toggle_compare_orig, variant="ghost", height=28, padx=10, radius=7, bg_surface=BG_CARD
        )
        self.btn_compare_orig.pack(side="left", padx=(0, 6))
        self.btn_toggle_play = RoundedButton(
            p_btns, "Tạm dừng", self._toggle_preview_play, variant="ghost", icon="pause", height=28, padx=10, radius=7, bg_surface=BG_CARD
        )
        self.btn_toggle_play.pack(side="left")

        well = tk.Frame(
            preview_card,
            bg=BG_WELL,
            highlightthickness=1,
            highlightbackground=BORDER,
            width=480,
            height=420,
        )
        self.preview_well = well
        well.grid(row=1, column=0, sticky="nsew")
        well.grid_propagate(False)
        well.grid_rowconfigure(0, weight=1)
        well.grid_columnconfigure(0, weight=1)

        self._empty_preview_photo = load_svg_icon(self.root, "image", 32, "#475569")
        self.preview_label = tk.Label(
            well,
            bg=BG_WELL,
            fg=TEXT_MUTED,
            text="Chưa có ảnh GIF",
            image=self._empty_preview_photo,
            compound="top",
            pady=8,
            font=("Segoe UI", 9),
        )
        self.preview_label.grid(row=0, column=0)

        meta_box = tk.Frame(preview_card, bg=BG_CARD, pady=2)
        meta_box.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        tk.Label(
            meta_box,
            textvariable=self.preview_meta_var,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Consolas", 9),
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            meta_box,
            textvariable=self.preview_sub_var,
            bg=BG_CARD,
            fg=TEXT_MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        # 2. Settings Card
        settings_card = self._make_card(outer, padx=14, pady=12)
        settings_card.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        settings_card.grid_columnconfigure(1, weight=1)

        tk.Label(
            settings_card,
            text="Thư mục xuất",
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 9, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=(0, 10))

        self.out_entry = RoundedEntry(
            settings_card,
            self.output_dir_var,
            placeholder="(Mặc định: lưu cạnh file GIF gốc)",
            bg_surface=BG_CARD,
        )
        self.out_entry.grid(row=0, column=1, sticky="ew", pady=(0, 10))

        self.btn_out_dir = RoundedButton(
            settings_card, "Chọn...", self._pick_output_dir, variant="secondary", icon="folder_open", height=34, padx=12, bg_surface=BG_CARD
        )
        self.btn_out_dir.grid(row=0, column=2, sticky="e", padx=(10, 0), pady=(0, 10))

        opts_row = tk.Frame(settings_card, bg=BG_CARD)
        opts_row.grid(row=1, column=0, columnspan=3, sticky="ew")

        tk.Label(opts_row, text="FPS", bg=BG_CARD, fg=TEXT_SECONDARY, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.fps_spin = FpsStepper(opts_row, self.fps_var, min_val=1, max_val=60, bg_surface=BG_CARD)
        self.fps_spin.pack(side="left", padx=(0, 14))

        self.chk_fixed = ToggleSwitch(opts_row, "Fixed FPS", self.fixed_fps_var, bg_surface=BG_CARD)
        self.chk_fixed.pack(side="left", padx=(0, 12))

        self.chk_recursive = ToggleSwitch(opts_row, "Quét con (-r)", self.recursive_var, bg_surface=BG_CARD)
        self.chk_recursive.pack(side="left", padx=(0, 14))

        tk.Label(opts_row, text="Kích thước", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8)).pack(side="left", padx=(0, 4))
        self.resize_w_entry = tk.Entry(
            opts_row,
            textvariable=self.resize_w_var,
            bg=BG_WELL,
            fg=TEXT,
            disabledbackground=BG_WELL,
            disabledforeground=TEXT_MUTED,
            insertbackground=ACCENT_SKY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT_SKY,
            width=5,
            justify="center",
            font=("Consolas", 9),
        )
        self.resize_w_entry.pack(side="left", ipady=2)
        tk.Label(opts_row, text="×", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9)).pack(side="left", padx=3)
        self.resize_h_entry = tk.Entry(
            opts_row,
            textvariable=self.resize_h_var,
            bg=BG_WELL,
            fg=TEXT,
            disabledbackground=BG_WELL,
            disabledforeground=TEXT_MUTED,
            insertbackground=ACCENT_SKY,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=ACCENT_SKY,
            width=5,
            justify="center",
            font=("Consolas", 9),
        )
        self.resize_h_entry.pack(side="left", ipady=2)

        # Divider + Row 3 & Row 4: Pure-Python Multi-Color Background Removal
        tk.Frame(settings_card, bg=BORDER, height=1).grid(row=2, column=0, columnspan=3, sticky="ew", pady=10)

        bg_row = tk.Frame(settings_card, bg=BG_CARD)
        bg_row.grid(row=3, column=0, columnspan=3, sticky="ew")

        self.chk_remove_bg = ToggleSwitch(
            bg_row,
            "Xóa nền",
            self.remove_bg_var,
            command=self._on_bg_setting_changed,
            bg_surface=BG_CARD,
        )
        self.chk_remove_bg.pack(side="left", padx=(0, 10))

        self.seg_bg_mode = SegmentedControl(
            bg_row,
            self.bg_mode_var,
            [("edge", "Từ viền"), ("global", "Toàn ảnh")],
            command=self._on_bg_setting_changed,
            bg_surface=BG_CARD,
        )
        self.seg_bg_mode.pack(side="left", padx=(0, 10))

        tk.Label(bg_row, text="Độ lệch màu", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8)).pack(side="left", padx=(0, 3))
        self.slider_tol = SmoothSlider(
            bg_row,
            self.bg_tolerance_var,
            from_=0,
            to=120,
            width=96,
            command=self._on_bg_setting_changed,
            bg_surface=BG_CARD,
        )
        self.slider_tol.pack(side="left")
        tk.Label(
            bg_row,
            textvariable=self.bg_tol_label_var,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Consolas", 8),
            width=3,
            anchor="w",
        ).pack(side="left", padx=(2, 10))

        tk.Label(bg_row, text="Làm mịn", bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8)).pack(side="left", padx=(0, 3))
        self.slider_soft = SmoothSlider(
            bg_row,
            self.bg_softness_var,
            from_=0,
            to=60,
            width=84,
            command=self._on_bg_setting_changed,
            bg_surface=BG_CARD,
        )
        self.slider_soft.pack(side="left")
        tk.Label(
            bg_row,
            textvariable=self.bg_soft_label_var,
            bg=BG_CARD,
            fg=TEXT_SECONDARY,
            font=("Consolas", 8),
            width=2,
            anchor="w",
        ).pack(side="left", padx=(2, 12))

        self.chk_despeckle = ToggleSwitch(
            bg_row,
            "Khử nhiễu",
            self.bg_despeckle_var,
            command=self._on_bg_setting_changed,
            bg_surface=BG_CARD,
        )
        self.chk_despeckle.pack(side="left", padx=(0, 10))

        self.chk_auto_crop = ToggleSwitch(
            bg_row,
            "Cắt viền",
            self.auto_crop_var,
            command=self._on_bg_setting_changed,
            bg_surface=BG_CARD,
        )
        self.chk_auto_crop.pack(side="left")

        # Row 4: Eyedropper & Multi-color chips
        color_row = tk.Frame(settings_card, bg=BG_CARD)
        color_row.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(8, 0))

        self.btn_pick_color = RoundedButton(
            color_row,
            "Chấm màu trên ảnh",
            self._focus_eyedropper,
            variant="ghost",
            icon="pipette",
            height=26,
            padx=10,
            radius=7,
            bg_surface=BG_CARD,
        )
        self.btn_pick_color.pack(side="left", padx=(0, 6))

        self.btn_add_color = RoundedButton(
            color_row,
            "+ Chọn màu",
            self._pick_custom_color,
            variant="ghost",
            height=26,
            padx=10,
            radius=7,
            bg_surface=BG_CARD,
        )
        self.btn_add_color.pack(side="left", padx=(0, 10))

        self._color_chips_frame = tk.Frame(color_row, bg=BG_CARD)
        self._color_chips_frame.pack(side="left", fill="x", expand=True)

        self.btn_reset_colors = RoundedButton(
            color_row,
            "Đặt lại",
            self._reset_bg_colors,
            variant="ghost",
            height=26,
            padx=10,
            radius=7,
            bg_surface=BG_CARD,
        )

        self._render_color_chips()
        self._sync_bg_controls_state()

        # 3. Footer Progress & Actions
        footer = tk.Frame(outer, bg=BG_ROOT)
        footer.grid(row=2, column=0, sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        prog_row = tk.Frame(footer, bg=BG_ROOT)
        prog_row.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        prog_row.grid_columnconfigure(0, weight=1)

        self.progress = SmoothProgressBar(prog_row, height=10, bg_surface=BG_ROOT)
        self.progress.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        tk.Label(
            prog_row,
            textvariable=self.progress_label_var,
            bg=BG_ROOT,
            fg=TEXT_MUTED,
            font=("Consolas", 9),
        ).grid(row=0, column=1, sticky="e")

        act_row = tk.Frame(footer, bg=BG_ROOT)
        act_row.grid(row=1, column=0, sticky="ew")
        act_row.grid_columnconfigure(1, weight=1)

        self.status_dot = tk.Canvas(act_row, width=10, height=10, bg=BG_ROOT, highlightthickness=0, bd=0)
        self.status_dot.grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._set_status_dot(TEXT_MUTED)

        tk.Label(
            act_row,
            textvariable=self.status_var,
            bg=BG_ROOT,
            fg=TEXT_SECONDARY,
            font=("Segoe UI", 9),
            anchor="w",
        ).grid(row=0, column=1, sticky="ew", padx=(0, 12))

        btns_right = tk.Frame(act_row, bg=BG_ROOT)
        btns_right.grid(row=0, column=2, sticky="e")
        self.btn_open_out = RoundedButton(
            btns_right, "Mở thư mục", self._open_output_folder, variant="secondary", icon="open", height=36, bg_surface=BG_ROOT
        )
        self.btn_open_out.pack(side="left", padx=(0, 8))
        self.btn_cancel = RoundedButton(
            btns_right, "Hủy", self.cancel_conversion, variant="danger", icon="stop", height=36, bg_surface=BG_ROOT
        )
        self.btn_cancel.configure(state="disabled")
        self.btn_cancel.pack(side="left", padx=(0, 8))
        self.btn_convert = RoundedButton(
            btns_right, "Chuyển đổi", self.start_conversion, variant="primary", icon="bolt", height=36, padx=16, bg_surface=BG_ROOT
        )
        self.btn_convert.pack(side="left")
        self.notebook.enable_traversal()
        self.notebook.select(self.animation_tab)
        self.animation_tab.set_active(True)
        self._refresh_top_tabs()

    def _show_about_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Thông tin")
        dlg.configure(bg=BG_ROOT)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()

        wrap = tk.Frame(dlg, bg=BG_ROOT, padx=22, pady=18)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap, text="Thông tin", bg=BG_ROOT, fg=TEXT,
            font=("Segoe UI", 15, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            wrap, text="Thông tin ứng dụng", bg=BG_ROOT, fg=TEXT_MUTED,
            font=("Segoe UI", 9), anchor="w",
        ).pack(fill="x", pady=(2, 12))

        tk.Frame(wrap, bg=BORDER, height=1).pack(fill="x", pady=(0, 14))

        # Rounded card sized dynamically from content so no DPI can clip text
        card_cv = tk.Canvas(wrap, width=376, height=190, bg=BG_ROOT, highlightthickness=0, bd=0)
        card_cv.pack()
        card = tk.Frame(card_cv, bg=BG_CARD)
        card_win = card_cv.create_window(0, 0, window=card, anchor="center")

        top_row = tk.Frame(card, bg=BG_CARD)
        top_row.pack(fill="x", pady=(2, 12))
        icon_cv = tk.Canvas(top_row, width=44, height=44, bg=BG_CARD, highlightthickness=0, bd=0)
        icon_cv.pack(side="left", padx=(0, 12))
        dlg_logo = _load_logo_photo(dlg, 42)
        dlg._about_logo = dlg_logo  # type: ignore[attr-defined]
        icon_cv.create_image(22, 22, image=dlg_logo, anchor="center")

        title_col = tk.Frame(top_row, bg=BG_CARD)
        title_col.pack(side="left", fill="x")
        tk.Label(title_col, text="SWFTools", bg=BG_CARD, fg=TEXT,
                 font=("Segoe UI", 13, "bold"), anchor="w").pack(fill="x")
        tk.Label(title_col, text="v1.0.0", bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 9), anchor="w").pack(fill="x")

        tk.Frame(card, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))

        grid = tk.Frame(card, bg=BG_CARD)
        grid.pack(fill="x")
        grid.grid_columnconfigure(1, weight=1)

        rows = (
            ("Created by", "Hoàng Duy (DUYPLUS)", TEXT, None, "bold"),
            ("Email", "duyplusdz@gmail.com", "#2DD4BF", "mailto:duyplusdz@gmail.com", "normal"),
            ("Trang chủ", "github.com/duyplus", "#2DD4BF", "https://github.com/duyplus", "normal"),
        )
        for r_idx, (label, val, fg, url, weight) in enumerate(rows):
            tk.Label(grid, text=label, bg=BG_CARD, fg=TEXT_MUTED,
                     font=("Segoe UI", 9), anchor="w", width=11).grid(row=r_idx, column=0, sticky="w", pady=4)
            lbl = tk.Label(
                grid, text=val, bg=BG_CARD, fg=fg,
                font=("Segoe UI", 9, weight), anchor="w",
                cursor="hand2" if url else "arrow",
            )
            lbl.grid(row=r_idx, column=1, sticky="w", pady=4)
            if url:
                lbl.bind("<Button-1>", lambda _e, u=url: webbrowser.open(u))
                lbl.bind("<Enter>", lambda _e, w=lbl: w.configure(fg=ACCENT_SKY))
                lbl.bind("<Leave>", lambda _e, w=lbl, c=fg: w.configure(fg=c))

        dlg.update_idletasks()
        card_w = max(384, card.winfo_reqwidth() + 40)
        card_h = card.winfo_reqheight() + 36
        card_cv.configure(width=card_w, height=card_h)
        draw_rounded_rect(card_cv, 1, 1, card_w - 1, card_h - 1, 12, fill=BG_CARD, outline=BORDER, width=1.0)
        card_cv.coords(card_win, card_w / 2, card_h / 2)
        card_cv.itemconfigure(card_win, width=card_w - 40, height=card_h - 36)
        card_cv.tag_lower(card_cv.find_all()[-1])

        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        dlg.update_idletasks()
        pw = self.root.winfo_width()
        ph = self.root.winfo_height()
        px = self.root.winfo_rootx()
        py = self.root.winfo_rooty()
        dw = dlg.winfo_reqwidth()
        dh = dlg.winfo_reqheight()
        dlg.geometry(f"+{px + max(0, (pw - dw) // 2)}+{py + max(0, (ph - dh) // 2)}")
        dlg.focus_force()

    def _select_top_tab(self, key: str) -> None:
        target = self.animation_tab if key == "anim" else self.gif_tab
        self.notebook.select(target)

    def _set_top_tab_hover(self, key: str | None) -> None:
        self._tab_hover = key
        self._refresh_top_tabs()

    def _refresh_top_tabs(self) -> None:
        active_key = "anim" if self._animation_selected() else "gif"
        for key, cv in self._tab_buttons.items():
            cv.delete("all")
            w = int(float(cv.cget("width")))
            h = int(float(cv.cget("height")))
            is_active = key == active_key
            if is_active:
                draw_rounded_rect(cv, 1, 1, w - 1, h - 1, 7, fill=ACCENT_SKY_SOFT, outline="#1E4976", width=1.0)
                fg = ACCENT_SKY
            elif key == self._tab_hover:
                draw_rounded_rect(cv, 1, 1, w - 1, h - 1, 7, fill=BG_ROW_HOVER, outline="")
                fg = TEXT
            else:
                fg = TEXT_MUTED
            icon = self._tab_icons[(key, is_active)]
            label = cv._tab_label  # type: ignore[attr-defined]
            cx = w / 2
            cy = h / 2
            text_x = cx + 9
            cv.create_image(cx - (38 if key == "anim" else 31), cy, image=icon, anchor="center")
            cv.create_text(text_x, cy, text=label, fill=fg, font=("Segoe UI", 9, "bold"), anchor="center")

        self._spec_chip.delete("all")
        draw_rounded_rect(self._spec_chip, 1, 1, 215, 25, 10, fill=BG_WELL, outline=BORDER)
        spec_text = "24 FPS · 1s · 60 hiệu ứng" if active_key == "anim" else "SWF v10 · AS3 · RGBA Lossless"
        self._spec_chip.create_text(108, 13, text=spec_text, fill=TEXT_MUTED, font=("Consolas", 8))

    def _on_tab_changed(self, _event=None) -> None:
        self._refresh_top_tabs()
        self.animation_tab.set_active(self._animation_selected())

    def _set_status_dot(self, color: str) -> None:
        self.status_dot.delete("all")
        self.status_dot.create_oval(1, 1, 9, 9, fill=color, outline="")

    def _bind_events(self) -> None:
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Motion>", self._on_tree_motion)
        self.tree.bind("<Leave>", self._on_tree_leave)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<Delete>", lambda _e: self.remove_selected())
        self.tree.bind("<Control-a>", self._select_all_rows)
        self.root.bind("<Control-o>", lambda _e: self.animation_tab.pick_source() if self._animation_selected() else self._pick_files())
        self.root.bind("<Control-O>", lambda _e: self.animation_tab.pick_source() if self._animation_selected() else self._pick_directory())
        self.root.bind("<Control-Return>", lambda _e: self.animation_tab.start_generation() if self._animation_selected() else self.start_conversion())
        self.preview_label.bind("<Button-1>", self._on_preview_click)
        self.preview_well.bind("<Configure>", self._on_preview_well_resize)
        self.root.bind("<Escape>", lambda _e: self.animation_tab.cancel() if self._animation_selected() else self.cancel_conversion())
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.output_dir_var.trace_add("write", lambda *_: self._refresh_planned_outputs())
        self.bg_tolerance_var.trace_add("write", lambda *_: self.bg_tol_label_var.set(str(self.bg_tolerance_var.get())))
        self.bg_softness_var.trace_add("write", lambda *_: self.bg_soft_label_var.set(str(self.bg_softness_var.get())))
        self.remove_bg_var.trace_add("write", lambda *_: self._sync_bg_controls_state())

    def _animation_selected(self) -> bool:
        return self.notebook.select() == str(self.animation_tab)

    def _row_tags(self, idx: int, status_tag: str, *, hovered: bool = False) -> tuple[str, ...]:
        stripe = "hover" if hovered else ("even" if idx % 2 == 0 else "odd")
        return (stripe, status_tag)

    def _on_tree_motion(self, event: tk.Event) -> None:
        iid = self.tree.identify_row(event.y)
        if iid == self._hover_iid:
            return
        prev = self._hover_iid
        self._hover_iid = iid or None
        if prev and prev.isdigit() and self.tree.exists(prev):
            idx = int(prev)
            if 0 <= idx < len(self._items):
                self.tree.item(prev, tags=self._row_tags(idx, self._items[idx].tag, hovered=False))
        if self._hover_iid and self._hover_iid.isdigit() and self.tree.exists(self._hover_iid):
            idx = int(self._hover_iid)
            if 0 <= idx < len(self._items):
                self.tree.item(self._hover_iid, tags=self._row_tags(idx, self._items[idx].tag, hovered=True))

    def _on_tree_leave(self, _event=None) -> None:
        if self._hover_iid and self._hover_iid.isdigit() and self.tree.exists(self._hover_iid):
            idx = int(self._hover_iid)
            if 0 <= idx < len(self._items):
                self.tree.item(self._hover_iid, tags=self._row_tags(idx, self._items[idx].tag, hovered=False))
        self._hover_iid = None

    def _on_tree_double_click(self, event: tk.Event) -> None:
        iid = self.tree.identify_row(event.y)
        if not iid or not iid.isdigit():
            return
        idx = int(iid)
        if 0 <= idx < len(self._items) and os.name == "nt":
            item = self._items[idx]
            target = item.dst if item.dst.exists() else item.src
            if target.exists():
                subprocess.Popen(["explorer", "/select,", str(target)])

    def _select_all_rows(self, _event=None) -> str:
        children = self.tree.get_children()
        if children:
            self.tree.selection_set(children)
        return "break"

    def _on_files_dropped(self, paths: list[Path]) -> None:
        if self._animation_selected():
            if len(paths) == 1 and paths[0].is_file():
                self.animation_tab.set_source(paths[0])
            else:
                self.animation_tab.status_var.set("Hãy kéo thả một ảnh gốc vào tab Tạo ảnh động.")
            return
        if self._converting:
            self._set_status_dot(ACCENT_SKY)
            self.status_var.set("Đang chuyển đổi — hãy chờ hoàn tất hoặc nhấn Hủy trước khi thêm tệp")
            return
        added, skipped = self.add_paths(paths)
        if added == 0 and skipped > 0:
            self._set_status_dot(STATUS_ERROR)
            self.status_var.set(f"Không có file .gif hợp lệ (đã bỏ qua {skipped} mục không phải GIF)")

    def _close_add_menu(self, _event=None) -> None:
        if self._add_popup is not None:
            try:
                self._add_popup.destroy()
            except tk.TclError:
                pass
            self._add_popup = None

    def _show_add_menu(self) -> None:
        if self._converting:
            return
        if self._add_popup is not None:
            self._close_add_menu()
            return
        popup = tk.Toplevel(self.root)
        popup.overrideredirect(True)
        popup.configure(bg=BORDER)
        popup.attributes("-topmost", True)
        self._add_popup = popup

        inner = tk.Frame(popup, bg=BG_CARD_ALT, padx=4, pady=4)
        inner.pack(padx=1, pady=1)

        def run_item(fn) -> None:
            self._close_add_menu()
            fn()

        for text, shortcut, fn in (
            ("Chọn file GIF...", "Ctrl+O", self._pick_files),
            ("Chọn thư mục...", "Ctrl+Shift+O", self._pick_directory),
        ):
            row = tk.Frame(inner, bg=BG_CARD_ALT, padx=10, pady=6, cursor="hand2")
            row.pack(fill="x")
            lbl = tk.Label(row, text=text, bg=BG_CARD_ALT, fg=TEXT, font=("Segoe UI", 9), anchor="w", cursor="hand2")
            lbl.pack(side="left", padx=(0, 18))
            sc = tk.Label(row, text=shortcut, bg=BG_CARD_ALT, fg=TEXT_MUTED, font=("Consolas", 8), anchor="e", cursor="hand2")
            sc.pack(side="right")

            def on_enter(_e, r=row, l1=lbl, l2=sc) -> None:
                for w in (r, l1, l2):
                    w.configure(bg=BG_ROW_SELECT)
                l1.configure(fg=ACCENT_SKY)

            def on_leave(_e, r=row, l1=lbl, l2=sc) -> None:
                for w in (r, l1, l2):
                    w.configure(bg=BG_CARD_ALT)
                l1.configure(fg=TEXT)

            for w in (row, lbl, sc):
                w.bind("<Enter>", on_enter)
                w.bind("<Leave>", on_leave)
                w.bind("<Button-1>", lambda _e, f=fn: run_item(f))

        x = self.btn_add.winfo_rootx()
        y = self.btn_add.winfo_rooty() + self.btn_add.winfo_height() + 4
        popup.geometry(f"+{x}+{y}")
        popup.focus_force()
        popup.bind("<FocusOut>", self._close_add_menu)
        popup.bind("<Escape>", self._close_add_menu)

    def _pick_files(self) -> None:
        if self._converting:
            return
        chosen = filedialog.askopenfilenames(
            parent=self.root,
            title="Chọn ảnh GIF",
            filetypes=[("GIF Images", "*.gif;*.GIF"), ("All Files", "*.*")],
        )
        if chosen:
            self.add_paths([Path(p) for p in chosen])

    def _pick_directory(self) -> None:
        if self._converting:
            return
        chosen = filedialog.askdirectory(parent=self.root, title="Chọn thư mục chứa GIF")
        if chosen:
            self.add_paths([Path(chosen)])

    def _pick_output_dir(self) -> None:
        chosen = filedialog.askdirectory(parent=self.root, title="Chọn thư mục xuất SWF")
        if chosen:
            self.output_dir_var.set(chosen)

    def _get_output_dir(self) -> Path | None:
        raw = self.output_dir_var.get().strip()
        return Path(raw) if raw else None

    def add_paths(self, paths: Sequence[Path]) -> tuple[int, int]:
        """Collect GIF files from paths and enqueue unseen items. Returns (added, skipped)."""
        for p in paths:
            path_obj = Path(p)
            if path_obj.is_dir():
                key = _norm(path_obj)
                if all(_norm(d) != key for d in self._root_dirs):
                    self._root_dirs.append(path_obj)

        gifs, skipped = collect_gif_paths(paths, recursive=self.recursive_var.get())
        added = 0
        for gif in gifs:
            key = _norm(gif)
            if key in self._item_keys:
                continue
            self._item_keys.add(key)
            self._items.append(QueueItem(src=gif, dst=gif.with_suffix(".swf")))
            added += 1

        self._refresh_planned_outputs()
        self._rebuild_tree()

        if added > 0 and not self.tree.selection():
            children = self.tree.get_children()
            if children:
                self.tree.selection_set(children[0])
                self._start_preview_load(0)

        msg = f"Đã thêm {added} file GIF"
        if skipped:
            msg += f" (bỏ qua {skipped} mục không phải GIF)"
        self._set_status_dot(ACCENT_SKY if added > 0 else TEXT_MUTED)
        self.status_var.set(msg)
        return added, skipped

    def _refresh_planned_outputs(self) -> None:
        if not self._items:
            return
        pairs = plan_batch_outputs(
            [item.src for item in self._items],
            output_dir=self._get_output_dir(),
            root_dirs=self._root_dirs,
        )
        for idx, (_, dst) in enumerate(pairs):
            self._items[idx].dst = dst
            iid = str(idx)
            if self.tree.exists(iid):
                self.tree.set(iid, "dst", self._format_dst(dst))

    def _format_dst(self, dst: Path) -> str:
        out_dir = self._get_output_dir()
        if out_dir is not None:
            try:
                return str(dst.resolve().relative_to(out_dir.resolve()))
            except ValueError:
                pass
        return dst.name

    def _rebuild_tree(self) -> None:
        selected_srcs = {
            _norm(self._items[int(iid)].src)
            for iid in self.tree.selection()
            if iid.isdigit() and int(iid) < len(self._items)
        }
        self._hover_iid = None
        self.tree.delete(*self.tree.get_children())
        to_select: list[str] = []
        for idx, item in enumerate(self._items):
            iid = str(idx)
            self.tree.insert(
                "",
                "end",
                iid=iid,
                values=(item.src.name, self._format_dst(item.dst), item.info, item.status),
                tags=self._row_tags(idx, item.tag),
            )
            if _norm(item.src) in selected_srcs:
                to_select.append(iid)
        if to_select:
            self.tree.selection_set(to_select)
        self.queue_title_var.set(f"Danh sách tệp ({len(self._items)})")
        self.progress_label_var.set(f"0 / {len(self._items)}")

    def remove_selected(self) -> None:
        if self._converting:
            return
        sel = sorted((int(i) for i in self.tree.selection() if i.isdigit()), reverse=True)
        if not sel:
            return
        for idx in sel:
            if 0 <= idx < len(self._items):
                removed = self._items.pop(idx)
                self._item_keys.discard(_norm(removed.src))
        self._refresh_planned_outputs()
        self._rebuild_tree()
        if not self._items:
            self._clear_preview()

    def clear_queue(self) -> None:
        if self._converting:
            return
        self._items.clear()
        self._item_keys.clear()
        self._root_dirs.clear()
        self._rebuild_tree()
        self._clear_preview()
        self.progress.set_progress(0, 1, color=ACCENT_SKY)
        self._set_status_dot(TEXT_MUTED)
        self.status_var.set("Đã xóa danh sách tệp")

    def _on_tree_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel or not sel[0].isdigit():
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._items):
            self._start_preview_load(idx)

    def _build_bg_config(self) -> BgRemoveConfig:
        return BgRemoveConfig(
            enabled=self.remove_bg_var.get(),
            mode=self.bg_mode_var.get(),
            colors=tuple(self._bg_colors),
            tolerance=self.bg_tolerance_var.get(),
            softness=self.bg_softness_var.get(),
            despeckle=self.bg_despeckle_var.get(),
            auto_crop=self.auto_crop_var.get(),
        )

    def _get_resize_target(self) -> tuple[int | None, int | None] | None:
        rw_s = self.resize_w_var.get().strip()
        rh_s = self.resize_h_var.get().strip()
        if not rw_s and not rh_s:
            return None
        rw = int(rw_s) if rw_s else None
        rh = int(rh_s) if rh_s else None
        if (rw is not None and rw <= 0) or (rh is not None and rh <= 0):
            raise ValueError("Kích thước xuất phải là số nguyên dương.")
        return (rw, rh)

    def _sync_bg_controls_state(self) -> None:
        bg_on = self.remove_bg_var.get() and not self._converting
        st_bg = "normal" if bg_on else "disabled"
        self.seg_bg_mode.configure(state=st_bg)
        self.slider_tol.configure(state=st_bg)
        self.slider_soft.configure(state=st_bg)
        self.chk_despeckle.configure(state=st_bg)
        self.btn_pick_color.configure(state=st_bg)
        self.btn_add_color.configure(state=st_bg)
        self.btn_reset_colors.configure(state=st_bg)
        can_pick = bg_on and self._preview_raw_data is not None and not self._compare_orig
        self.preview_label.configure(cursor="crosshair" if can_pick else "arrow")

    def _focus_eyedropper(self) -> None:
        if self._converting:
            return
        if not self.remove_bg_var.get():
            self.remove_bg_var.set(True)
            self._on_bg_setting_changed()
        if self._compare_orig:
            self._toggle_compare_orig()
        self.status_var.set("Hãy click trực tiếp lên vùng nền trong khung Xem trước GIF để chấm màu")

    def _pick_custom_color(self) -> None:
        if self._converting:
            return
        if not self.remove_bg_var.get():
            self.remove_bg_var.set(True)
        init = self._bg_colors[-1] if self._bg_colors else (self._bg_detected_colors[0] if self._bg_detected_colors else (68, 68, 68))
        chosen = colorchooser.askcolor(color=format_hex_color(init), title="Chọn màu nền cần xóa", parent=self.root)
        if chosen and chosen[0] is not None:
            rgb = (int(round(chosen[0][0])), int(round(chosen[0][1])), int(round(chosen[0][2])))
            if rgb not in self._bg_colors:
                if len(self._bg_colors) >= 8:
                    self._bg_colors.pop(0)
                self._bg_colors.append(rgb)
                self._render_color_chips()
                self._on_bg_setting_changed()

    def _reset_bg_colors(self) -> None:
        if self._converting:
            return
        self._bg_colors.clear()
        self._render_color_chips()
        self._on_bg_setting_changed()

    def _remove_bg_color(self, rgb: tuple[int, int, int]) -> None:
        if self._converting:
            return
        if rgb in self._bg_colors:
            self._bg_colors.remove(rgb)
            self._render_color_chips()
            self._on_bg_setting_changed()

    def _render_color_chips(self) -> None:
        for child in self._color_chips_frame.winfo_children():
            child.destroy()

        if not self._bg_colors:
            self.btn_reset_colors.pack_forget()
            if self._bg_detected_colors:
                for rgb in self._bg_detected_colors[:3]:
                    sw = tk.Canvas(self._color_chips_frame, width=12, height=12, bg=BG_CARD, highlightthickness=0, bd=0)
                    sw.pack(side="left", padx=(0, 4))
                    draw_rounded_rect(sw, 0, 0, 11, 11, 3, fill=format_hex_color(rgb), outline=BORDER_LIGHT)
                hex_list = ", ".join(format_hex_color(c) for c in self._bg_detected_colors[:3])
                text = f"Tự động ({hex_list})"
            else:
                text = "Tự động (viền ảnh)"
            tk.Label(
                self._color_chips_frame,
                text=text,
                bg=BG_CARD,
                fg=TEXT_MUTED,
                font=("Consolas", 8),
            ).pack(side="left", padx=(2, 0))
            return

        for rgb in self._bg_colors:
            hex_col = format_hex_color(rgb)
            chip = tk.Frame(
                self._color_chips_frame,
                bg=BG_WELL,
                highlightthickness=1,
                highlightbackground=BORDER_LIGHT,
                padx=6,
                pady=2,
                cursor="hand2",
            )
            chip.pack(side="left", padx=(0, 6))
            sw = tk.Canvas(chip, width=11, height=11, bg=BG_WELL, highlightthickness=0, bd=0)
            sw.pack(side="left", padx=(0, 5))
            draw_rounded_rect(sw, 0, 0, 10, 10, 2, fill=hex_col, outline=BORDER_LIGHT)
            lbl = tk.Label(chip, text=f"{hex_col} ×", bg=BG_WELL, fg=TEXT_SECONDARY, font=("Consolas", 8), cursor="hand2")
            lbl.pack(side="left")
            for w in (chip, sw, lbl):
                w.bind("<Button-1>", lambda _e, c=rgb: self._remove_bg_color(c))

        self.btn_reset_colors.pack(side="right")

    def _on_preview_click(self, event: tk.Event) -> None:
        if self._converting or not self.remove_bg_var.get() or self._preview_raw_data is None or self._compare_orig:
            return
        dst_w, dst_h = self._preview_display_size
        if dst_w <= 0 or dst_h <= 0:
            return

        lbl_w = max(dst_w, self.preview_label.winfo_width())
        lbl_h = max(dst_h, self.preview_label.winfo_height())
        x_off = (lbl_w - dst_w) / 2.0
        y_off = (lbl_h - dst_h) / 2.0
        rel_x = (event.x - x_off) / dst_w
        rel_y = (event.y - y_off) / dst_h
        if not (0.0 <= rel_x <= 1.0 and 0.0 <= rel_y <= 1.0):
            return

        _, w, h, frames = self._preview_raw_data
        x0, y0, cw, ch = self._preview_src_rect
        rx = max(0, min(w - 1, int(x0 + rel_x * cw)))
        ry = max(0, min(h - 1, int(y0 + rel_y * ch)))

        picked = sample_region_color(w, h, frames[0][0], rx, ry, radius=1)
        if picked is None:
            return
        if picked not in self._bg_colors:
            if len(self._bg_colors) >= 8:
                self._bg_colors.pop(0)
            self._bg_colors.append(picked)
            self._render_color_chips()
            self._on_bg_setting_changed()
            self.status_var.set(f"Đã chấm thêm màu nền {format_hex_color(picked)} (trung vị 3×3)")

    def _toggle_compare_orig(self) -> None:
        if self._preview_raw_data is None:
            return
        self._compare_orig = not self._compare_orig
        self.btn_compare_orig.set_text("Xem kết quả" if self._compare_orig else "Xem gốc")
        self._sync_bg_controls_state()
        if self._compare_orig and self._preview_orig_photos:
            self._swap_preview_photos(self._preview_orig_photos, self._preview_orig_delays, keep_index=True)
        elif not self._compare_orig and self._preview_proc_photos:
            self._swap_preview_photos(self._preview_proc_photos, self._preview_proc_delays, keep_index=True)

    def _swap_preview_photos(
        self,
        photos: list[tk.PhotoImage],
        delays: list[int],
        *,
        keep_index: bool = False,
    ) -> None:
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        if not photos:
            return
        self._preview_photos = photos
        self._preview_delays = delays
        self._preview_idx = (self._preview_idx % len(photos)) if keep_index else 0
        self.preview_label.configure(image=self._preview_photos[self._preview_idx], text="")
        if len(self._preview_photos) > 1 and not self._preview_paused:
            self._schedule_next_preview_frame()

    def _on_bg_setting_changed(self) -> None:
        self._sync_bg_controls_state()
        if self._preview_raw_data is None:
            return
        if self._preview_debounce_id is not None:
            self.root.after_cancel(self._preview_debounce_id)
        self._preview_debounce_id = self.root.after(140, self._render_cached_preview)

    def _clear_preview(self) -> None:
        self._preview_gen += 1
        self._preview_raw_data = None
        self._preview_scaled_data = None
        self._bg_detected_colors = ()
        self._preview_display_size = (0, 0)
        self._preview_orig_photos = []
        self._preview_orig_delays = []
        self._preview_proc_photos = []
        self._preview_proc_delays = []
        self._compare_orig = False
        self.btn_compare_orig.set_text("Xem gốc")
        self._render_color_chips()
        self._sync_bg_controls_state()
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        if self._preview_debounce_id is not None:
            self.root.after_cancel(self._preview_debounce_id)
            self._preview_debounce_id = None
        if self._preview_resize_id is not None:
            self.root.after_cancel(self._preview_resize_id)
            self._preview_resize_id = None
        self._preview_photos = []
        self._preview_delays = []
        self.preview_label.configure(image=self._empty_preview_photo, text="Chưa có ảnh GIF")
        self.preview_meta_var.set("Chọn một tệp GIF để xem trước")
        self.preview_sub_var.set("Ctrl+O chọn tệp · Ctrl+Enter chuyển đổi")

    def _toggle_preview_play(self) -> None:
        self._preview_paused = not self._preview_paused
        self.btn_toggle_play.set_text("Tiếp tục" if self._preview_paused else "Tạm dừng")
        self.btn_toggle_play.set_icon("play" if self._preview_paused else "pause")
        if not self._preview_paused and len(self._preview_photos) > 1:
            self._schedule_next_preview_frame()

    def _get_preview_box_size(self) -> tuple[int, int]:
        try:
            w = self.preview_well.winfo_width() - 12
            h = self.preview_well.winfo_height() - 12
        except tk.TclError:
            return (PREVIEW_MAX_W, PREVIEW_MAX_H)
        if w < 120 or h < 120:
            return (PREVIEW_MAX_W, PREVIEW_MAX_H)
        return (max(260, min(PREVIEW_CAP_W, w)), max(200, min(PREVIEW_CAP_H, h)))

    def _on_preview_well_resize(self, _event=None) -> None:
        if self._preview_raw_data is None:
            return
        box = self._get_preview_box_size()
        if abs(box[0] - self._last_preview_box[0]) < 24 and abs(box[1] - self._last_preview_box[1]) < 24:
            return
        if self._preview_resize_id is not None:
            self.root.after_cancel(self._preview_resize_id)
        self._preview_resize_id = self.root.after(180, self._on_preview_box_resized)

    def _on_preview_box_resized(self) -> None:
        self._preview_resize_id = None
        raw = self._preview_raw_data
        if raw is None:
            return
        idx, w, h, frames = raw
        if not 0 <= idx < len(self._items):
            return
        box_w, box_h = self._get_preview_box_size()
        self._last_preview_box = (box_w, box_h)
        src = self._items[idx].src
        self._preview_gen += 1
        gen = self._preview_gen
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        bg_cfg = self._build_bg_config()
        detected = self._bg_detected_colors

        def worker() -> None:
            try:
                dst_w, dst_h = compute_preview_size(w, h, box_w, box_h)
                total_sec = sum(d for _, d in frames)
                size_kb = src.stat().st_size / 1024.0
                meta = f"{w}×{h} px · {len(frames)} frame · {total_sec:.2f}s"
                sub = (
                    "Click trực tiếp lên ảnh để chấm màu · Xuất SWF xử lý nguyên độ phân giải gốc"
                    if bg_cfg.enabled
                    else f"{src.name} ({size_kb:.1f} KB) · Nhấp đúp dòng để mở vị trí file"
                )
                info = f"{w}×{h} · {len(frames)}f"

                scale_cache: dict[bytes, bytes] = {}
                scaled_all: list[tuple[bytes, float]] = []
                for rgba, delay in frames:
                    if gen != self._preview_gen:
                        return
                    sr = scale_cache.get(rgba)
                    if sr is None:
                        sr = scale_rgba(rgba, w, h, dst_w, dst_h) if (w, h) != (dst_w, dst_h) else rgba
                        scale_cache[rgba] = sr
                        if len(frames) > 1:
                            time.sleep(0.002)
                    scaled_all.append((sr, delay))

                orig_enc_all, _ = self._encode_frames_list(
                    dst_w, dst_h, scaled_all, max_w=box_w, max_h=box_h,
                    cancel_check=lambda: gen != self._preview_gen, yield_gil=True,
                )
                if gen != self._preview_gen:
                    return
                scaled_tuple = (dst_w, dst_h, scaled_all)
                self._enqueue_preview(gen, lambda: self._set_orig_preview_cache(gen, scaled_tuple, orig_enc_all))

                use_scaled = w * h > 250_000
                if bg_cfg.enabled or bg_cfg.auto_crop:
                    work_w, work_h, work_all = (dst_w, dst_h, scaled_all) if use_scaled else (w, h, frames)
                    proc_enc_all, disp_all, rect_all = self._render_preview_fast(
                        w, h, work_w, work_h, work_all, bg_cfg, detected, gen,
                        box_w=box_w, box_h=box_h, yield_gil=True,
                    )
                else:
                    proc_enc_all, disp_all, rect_all = orig_enc_all, (dst_w, dst_h), (0, 0, w, h)
                self._enqueue_preview(
                    gen,
                    lambda: self._apply_preview(gen, idx, proc_enc_all, meta, sub, info, None, disp_all, rect_all),
                )
            except InterruptedError:
                return
            except Exception as exc:
                self._enqueue_preview(gen, lambda err=str(exc): self._apply_preview(gen, idx, [], err, "", "-", err))

        self._start_preview_worker(worker)

    def _encode_frames_list(
        self,
        w: int,
        h: int,
        frames: Sequence[tuple[bytes, float]],
        *,
        max_w: int = PREVIEW_MAX_W,
        max_h: int = PREVIEW_MAX_H,
        cancel_check=None,
        yield_gil: bool = False,
    ) -> tuple[list[tuple[bytes, int]], tuple[int, int]]:
        dst_w, dst_h = compute_preview_size(w, h, max_w, max_h)
        png_cache: dict[bytes, bytes] = {}
        out: list[tuple[bytes, int]] = []
        for idx, (rgba, delay) in enumerate(frames):
            if cancel_check is not None and cancel_check():
                raise InterruptedError("Cancelled")
            png_bytes = png_cache.get(rgba)
            if png_bytes is None:
                s_rgba = scale_rgba(rgba, w, h, dst_w, dst_h) if (w, h) != (dst_w, dst_h) else rgba
                rgb = composite_checkerboard(s_rgba, dst_w, dst_h)
                png_bytes = encode_png_rgb(rgb, dst_w, dst_h)
                png_cache[rgba] = png_bytes
                if yield_gil and idx > 0:
                    time.sleep(0.002)
            out.append((png_bytes, max(20, int(round(delay * 1000)))))
        return out, (dst_w, dst_h)

    def _render_preview_fast(
        self,
        orig_w: int,
        orig_h: int,
        work_w: int,
        work_h: int,
        frames_subset: Sequence[tuple[bytes, float]],
        bg_cfg: BgRemoveConfig,
        detected_colors: tuple[tuple[int, int, int], ...],
        gen: int,
        *,
        box_w: int = PREVIEW_MAX_W,
        box_h: int = PREVIEW_MAX_H,
        yield_gil: bool = False,
    ) -> tuple[list[tuple[bytes, int]], tuple[int, int], tuple[int, int, int, int]]:
        """Process preview frames fast (pre-scaled for large GIFs) using full-res detected bg colors."""
        if not bg_cfg.enabled and not bg_cfg.auto_crop:
            encoded, disp_sz = self._encode_frames_list(
                work_w, work_h, frames_subset,
                max_w=box_w, max_h=box_h,
                cancel_check=lambda: gen != self._preview_gen, yield_gil=yield_gil,
            )
            return encoded, disp_sz, (0, 0, orig_w, orig_h)

        proc_no_crop = BgRemoveConfig(
            enabled=bg_cfg.enabled,
            mode=bg_cfg.mode,
            colors=bg_cfg.colors or detected_colors,
            tolerance=bg_cfg.tolerance,
            softness=bg_cfg.softness,
            despeckle=bg_cfg.despeckle,
            auto_crop=False,
        )

        def on_frame(_done: int, _total: int) -> None:
            if yield_gil:
                time.sleep(0.002)

        pw, ph, bg_frames = process_frames(
            work_w,
            work_h,
            frames_subset,
            proc_no_crop,
            frame_cb=on_frame if yield_gil else None,
            cancel_check=lambda: gen != self._preview_gen,
        )
        src_rect = (0, 0, orig_w, orig_h)
        if bg_cfg.auto_crop:
            x0, y0, x1, y1 = compute_content_bbox(pw, ph, bg_frames)
            sx = orig_w / work_w if work_w > 0 else 1.0
            sy = orig_h / work_h if work_h > 0 else 1.0
            ox0 = max(0, min(orig_w - 1, int(round(x0 * sx))))
            oy0 = max(0, min(orig_h - 1, int(round(y0 * sy))))
            ocw = max(1, min(orig_w - ox0, int(round((x1 - x0 + 1) * sx))))
            och = max(1, min(orig_h - oy0, int(round((y1 - y0 + 1) * sy))))
            src_rect = (ox0, oy0, ocw, och)
            pw, ph, out_frames = process_frames(
                pw, ph, bg_frames, BgRemoveConfig(enabled=False, auto_crop=True)
            )
        else:
            out_frames = bg_frames

        encoded, disp_sz = self._encode_frames_list(
            pw, ph, out_frames,
            max_w=box_w, max_h=box_h,
            cancel_check=lambda: gen != self._preview_gen, yield_gil=yield_gil,
        )
        return encoded, disp_sz, src_rect

    def _build_photos(self, encoded: list[tuple[bytes, int]]) -> tuple[list[tk.PhotoImage], list[int]]:
        photos = [
            tk.PhotoImage(master=self.root, data=png_bytes, format="png")
            for png_bytes, _ in encoded
        ]
        delays = [delay_ms for _, delay_ms in encoded]
        return photos, delays

    def _enqueue_preview(self, gen: int, fn) -> None:
        if gen == self._preview_gen:
            self._preview_queue.put((gen, fn))

    def _ensure_preview_poll(self) -> None:
        if self._preview_poll_id is None:
            self._preview_poll_id = self.root.after(15, self._poll_preview_queue)

    def _poll_preview_queue(self) -> None:
        self._preview_poll_id = None
        while True:
            try:
                gen, fn = self._preview_queue.get_nowait()
            except queue.Empty:
                break
            if gen == self._preview_gen:
                fn()
        if not self._preview_queue.empty() or self._preview_busy():
            self._preview_poll_id = self.root.after(15, self._poll_preview_queue)

    def _preview_busy(self) -> bool:
        return any(t.is_alive() for t in self._preview_threads)

    def _start_preview_worker(self, target) -> None:
        self._preview_threads = [t for t in getattr(self, "_preview_threads", []) if t.is_alive()]
        t = threading.Thread(target=target, daemon=True)
        self._preview_threads.append(t)
        t.start()
        self._ensure_preview_poll()

    def _render_cached_preview(self) -> None:
        self._preview_debounce_id = None
        raw = self._preview_raw_data
        if raw is None:
            return
        idx, w, h, frames = raw
        if not 0 <= idx < len(self._items):
            return
        src = self._items[idx].src
        self._preview_gen += 1
        gen = self._preview_gen
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        bg_cfg = self._build_bg_config()
        detected = self._bg_detected_colors
        box_w, box_h = self._get_preview_box_size()
        self._last_preview_box = (box_w, box_h)
        scaled_data = self._preview_scaled_data
        use_scaled = (w * h > 250_000) and (scaled_data is not None)
        work_w, work_h, work_frames = scaled_data if use_scaled else (w, h, frames)
        if bg_cfg.enabled and len(work_frames) > 1:
            self.preview_sub_var.set("Đang cập nhật xem trước...")

        def worker() -> None:
            try:
                total_sec = sum(d for _, d in frames)
                size_kb = src.stat().st_size / 1024.0
                meta = f"{w}×{h} px · {len(frames)} frame · {total_sec:.2f}s"
                sub = (
                    "Click trực tiếp lên ảnh để chấm màu · Xuất SWF xử lý nguyên độ phân giải gốc"
                    if bg_cfg.enabled
                    else f"{src.name} ({size_kb:.1f} KB) · Nhấp đúp dòng để mở vị trí file"
                )
                info = f"{w}×{h} · {len(frames)}f"

                # Stage 1: Frame 0 fast preview
                enc0, disp_sz0, rect0 = self._render_preview_fast(
                    w, h, work_w, work_h, [work_frames[0]], bg_cfg, detected, gen,
                    box_w=box_w, box_h=box_h,
                )
                self._enqueue_preview(gen, lambda: self._apply_preview(gen, idx, enc0, meta, sub, info, None, disp_sz0, rect0))

                # Stage 2: Full animated sequence with GIL yields
                if len(work_frames) > 1 and (bg_cfg.enabled or bg_cfg.auto_crop):
                    enc_all, disp_all, rect_all = self._render_preview_fast(
                        w, h, work_w, work_h, work_frames, bg_cfg, detected, gen,
                        box_w=box_w, box_h=box_h, yield_gil=True,
                    )
                    self._enqueue_preview(gen, lambda: self._apply_preview(gen, idx, enc_all, meta, sub, info, None, disp_all, rect_all))
            except InterruptedError:
                return
            except Exception as exc:
                self._enqueue_preview(gen, lambda err=str(exc): self._apply_preview(gen, idx, [], err, "", "-", err))

        self._start_preview_worker(worker)

    def _start_preview_load(self, idx: int) -> None:
        src = self._items[idx].src
        self._preview_gen += 1
        gen = self._preview_gen
        self._preview_raw_data = None
        self._preview_scaled_data = None
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        if self._preview_debounce_id is not None:
            self.root.after_cancel(self._preview_debounce_id)
            self._preview_debounce_id = None
        self.preview_label.configure(image="", text="Đang tải...")
        self.preview_meta_var.set(src.name)
        self.preview_sub_var.set("Đang giải mã frame GIF...")
        bg_cfg = self._build_bg_config()
        box_w, box_h = self._get_preview_box_size()
        self._last_preview_box = (box_w, box_h)

        def worker() -> None:
            try:
                w, h, frames = decode_gif(src)
                if gen != self._preview_gen:
                    return
                detected = detect_background_colors(w, h, frames[0][0])
                dst_w, dst_h = compute_preview_size(w, h, box_w, box_h)
                total_sec = sum(d for _, d in frames)
                size_kb = src.stat().st_size / 1024.0
                meta = f"{w}×{h} px · {len(frames)} frame · {total_sec:.2f}s"
                sub = (
                    "Click trực tiếp lên ảnh để chấm màu · Xuất SWF xử lý nguyên độ phân giải gốc"
                    if bg_cfg.enabled
                    else f"{src.name} ({size_kb:.1f} KB) · Nhấp đúp dòng để mở vị trí file"
                )
                info = f"{w}×{h} · {len(frames)}f"

                # Stage 1: Frame 0 scaled + encoded immediately
                s0 = scale_rgba(frames[0][0], w, h, dst_w, dst_h) if (w, h) != (dst_w, dst_h) else frames[0][0]
                scaled0 = [(s0, frames[0][1])]
                orig_enc0, _ = self._encode_frames_list(dst_w, dst_h, scaled0, max_w=box_w, max_h=box_h)
                use_scaled = w * h > 250_000
                if bg_cfg.enabled or bg_cfg.auto_crop:
                    work_w, work_h, work0 = (dst_w, dst_h, scaled0) if use_scaled else (w, h, [frames[0]])
                    proc_enc0, disp0, rect0 = self._render_preview_fast(
                        w, h, work_w, work_h, work0, bg_cfg, detected, gen,
                        box_w=box_w, box_h=box_h,
                    )
                else:
                    proc_enc0, disp0, rect0 = orig_enc0, (dst_w, dst_h), (0, 0, w, h)
                self._enqueue_preview(
                    gen,
                    lambda: self._on_raw_preview_decoded(
                        gen, idx, w, h, frames, (dst_w, dst_h, scaled0), detected, orig_enc0, proc_enc0, meta, sub, info, disp0, rect0
                    ),
                )

                # Stage 2: Scale & encode remaining frames in background with GIL yields
                if len(frames) > 1:
                    scale_cache: dict[bytes, bytes] = {frames[0][0]: s0}
                    scaled_all: list[tuple[bytes, float]] = [scaled0[0]]
                    for rgba, delay in frames[1:]:
                        if gen != self._preview_gen:
                            return
                        sr = scale_cache.get(rgba)
                        if sr is None:
                            sr = scale_rgba(rgba, w, h, dst_w, dst_h) if (w, h) != (dst_w, dst_h) else rgba
                            scale_cache[rgba] = sr
                            time.sleep(0.002)
                        scaled_all.append((sr, delay))

                    orig_enc_all, _ = self._encode_frames_list(
                        dst_w, dst_h, scaled_all, max_w=box_w, max_h=box_h,
                        cancel_check=lambda: gen != self._preview_gen, yield_gil=True,
                    )
                    if gen != self._preview_gen:
                        return
                    scaled_tuple = (dst_w, dst_h, scaled_all)
                    self._enqueue_preview(gen, lambda: self._set_orig_preview_cache(gen, scaled_tuple, orig_enc_all))

                    if bg_cfg.enabled or bg_cfg.auto_crop:
                        work_w, work_h, work_all = (dst_w, dst_h, scaled_all) if use_scaled else (w, h, frames)
                        proc_enc_all, disp_all, rect_all = self._render_preview_fast(
                            w, h, work_w, work_h, work_all, bg_cfg, detected, gen,
                            box_w=box_w, box_h=box_h, yield_gil=True,
                        )
                    else:
                        proc_enc_all, disp_all, rect_all = orig_enc_all, (dst_w, dst_h), (0, 0, w, h)
                    self._enqueue_preview(gen, lambda: self._apply_preview(gen, idx, proc_enc_all, meta, sub, info, None, disp_all, rect_all))
            except InterruptedError:
                return
            except Exception as exc:
                self._enqueue_preview(gen, lambda err=str(exc): self._apply_preview(gen, idx, [], err, "", "-", err))

        self._start_preview_worker(worker)

    def _set_orig_preview_cache(
        self,
        gen: int,
        scaled_data: tuple[int, int, list[tuple[bytes, float]]],
        orig_enc: list[tuple[bytes, int]],
    ) -> None:
        if gen != self._preview_gen:
            return
        self._preview_scaled_data = scaled_data
        self._preview_orig_photos, self._preview_orig_delays = self._build_photos(orig_enc)
        if self._compare_orig:
            self._swap_preview_photos(self._preview_orig_photos, self._preview_orig_delays, keep_index=True)

    def _on_raw_preview_decoded(
        self,
        gen: int,
        idx: int,
        w: int,
        h: int,
        frames: list[tuple[bytes, float]],
        scaled_data: tuple[int, int, list[tuple[bytes, float]]],
        detected: tuple[tuple[int, int, int], ...],
        orig_enc: list[tuple[bytes, int]],
        proc_enc: list[tuple[bytes, int]],
        meta: str,
        sub: str,
        info: str,
        disp_sz: tuple[int, int],
        src_rect: tuple[int, int, int, int],
    ) -> None:
        if gen != self._preview_gen:
            return
        self._preview_raw_data = (idx, w, h, frames)
        self._preview_scaled_data = scaled_data
        self._bg_detected_colors = detected
        self._preview_orig_photos, self._preview_orig_delays = self._build_photos(orig_enc)
        self._render_color_chips()
        self._sync_bg_controls_state()
        self._apply_preview(gen, idx, proc_enc, meta, sub, info, None, disp_sz, src_rect)

    def _apply_preview(
        self,
        gen: int,
        idx: int,
        encoded: list[tuple[bytes, int]],
        meta: str,
        sub: str,
        info: str,
        err: str | None,
        disp_sz: tuple[int, int] = (0, 0),
        src_rect: tuple[int, int, int, int] = (0, 0, 1, 1),
    ) -> None:
        if gen != self._preview_gen:
            return
        self._preview_display_size = disp_sz
        self._preview_src_rect = src_rect
        if 0 <= idx < len(self._items):
            self._items[idx].info = info
            if self.tree.exists(str(idx)):
                self.tree.set(str(idx), "info", info)

        if err is not None or not encoded:
            self._preview_photos = []
            self._preview_delays = []
            self._preview_proc_photos = []
            self._preview_proc_delays = []
            self.preview_label.configure(image="", text="Không xem trước được")
            self.preview_meta_var.set(f"Lỗi: {err or 'Trống'}")
            self.preview_sub_var.set("")
            return

        photos, delays = self._build_photos(encoded)
        self._preview_proc_photos = photos
        self._preview_proc_delays = delays
        self.preview_meta_var.set(meta)
        self.preview_sub_var.set(sub)
        if self._compare_orig and self._preview_orig_photos:
            self._swap_preview_photos(self._preview_orig_photos, self._preview_orig_delays, keep_index=True)
        else:
            self._swap_preview_photos(photos, delays, keep_index=False)

    def _schedule_next_preview_frame(self) -> None:
        if self._preview_paused or len(self._preview_photos) <= 1:
            return
        delay_ms = self._preview_delays[self._preview_idx]
        self._preview_after_id = self.root.after(delay_ms, self._advance_preview_frame)

    def _advance_preview_frame(self) -> None:
        self._preview_after_id = None
        if self._preview_paused or not self._preview_photos:
            return
        self._preview_idx = (self._preview_idx + 1) % len(self._preview_photos)
        self.preview_label.configure(image=self._preview_photos[self._preview_idx])
        if len(self._preview_photos) > 1:
            self._schedule_next_preview_frame()

    def _set_controls_converting(self, converting: bool) -> None:
        self._converting = converting
        state_idle = "disabled" if converting else "normal"
        for widget in (
            self.btn_add,
            self.btn_remove,
            self.btn_clear,
            self.btn_out_dir,
            self.btn_convert,
            self.out_entry,
            self.fps_spin,
            self.chk_fixed,
            self.chk_recursive,
            self.resize_w_entry,
            self.resize_h_entry,
            self.chk_remove_bg,
            self.chk_auto_crop,
        ):
            widget.configure(state=state_idle)
        self.btn_cancel.configure(state="normal" if converting else "disabled")
        self._sync_bg_controls_state()

    def start_conversion(self) -> bool:
        """Validate options and start background batch conversion."""
        if self._converting:
            return False
        if not self._items:
            messagebox.showinfo("SWFTools", "Vui lòng thêm ít nhất một tệp .gif trước khi chuyển đổi.", parent=self.root)
            return False

        try:
            fps = int(self.fps_var.get().strip())
        except ValueError:
            messagebox.showerror("Lỗi FPS", "FPS phải là số nguyên từ 1 đến 60.", parent=self.root)
            return False
        if not 1 <= fps <= 60:
            messagebox.showerror("Lỗi FPS", "FPS phải nằm trong khoảng 1..60.", parent=self.root)
            return False

        try:
            resize_target = self._get_resize_target()
        except ValueError as exc:
            messagebox.showerror("Lỗi kích thước", str(exc), parent=self.root)
            return False

        self._refresh_planned_outputs()
        pairs = [(item.src, item.dst) for item in self._items]
        dups = find_duplicate_outputs(pairs)
        if dups:
            sample = "\n".join(f"• {dst}" for dst in list(dups.keys())[:3])
            proceed = messagebox.askyesno(
                "Cảnh báo trùng tên tệp xuất",
                f"Có {len(dups)} đường dẫn đầu ra bị trùng:\n{sample}\n\nBạn có muốn tiếp tục và ghi đè không?",
                parent=self.root,
            )
            if not proceed:
                return False

        self._cancel_event.clear()
        self._set_controls_converting(True)
        self.progress.set_progress(0, len(pairs), color=ACCENT_SKY)
        self.progress_label_var.set(f"0 / {len(pairs)}")
        self._set_status_dot(ACCENT_SKY)
        self.status_var.set("Đang chuyển đổi...")

        fixed_fps = self.fixed_fps_var.get()
        bg_cfg = self._build_bg_config()

        def worker() -> None:
            ok_count = 0
            err_count = 0
            cancelled = False
            for idx, (src, dst) in enumerate(pairs):
                if self._cancel_event.is_set():
                    cancelled = True
                    break
                self._worker_queue.put(("item_start", idx))
                try:
                    def on_fr(done_f: int, total_f: int, i=idx) -> None:
                        self._worker_queue.put(("item_progress", i, f"Xóa nền {done_f}/{total_f}"))

                    w, h, n_frames = convert_file(
                        src,
                        dst,
                        fps=fps,
                        fixed_fps=fixed_fps,
                        bg_remove=bg_cfg,
                        resize=resize_target,
                        frame_cb=on_fr,
                        cancel_check=self._cancel_event.is_set,
                    )
                    ok_count += 1
                    self._worker_queue.put(("item_ok", idx, w, h, n_frames, dst))
                except InterruptedError:
                    cancelled = True
                    self._worker_queue.put(("item_err", idx, "Đã hủy"))
                    break
                except Exception as exc:
                    err_count += 1
                    self._worker_queue.put(("item_err", idx, str(exc)))
            self._worker_queue.put(("done", ok_count, err_count, cancelled))

        self._worker_thread = threading.Thread(target=worker, daemon=True)
        self._worker_thread.start()
        self.root.after(25, self._poll_worker_queue)
        return True

    def cancel_conversion(self) -> None:
        if self._converting:
            self._cancel_event.set()
            self._set_status_dot(STATUS_ERROR)
            self.status_var.set("Đang hủy...")

    def _poll_worker_queue(self) -> None:
        done = False
        while True:
            try:
                msg = self._worker_queue.get_nowait()
            except queue.Empty:
                break

            kind = msg[0]
            if kind == "item_start":
                idx = msg[1]
                self._update_row(idx, status="Đang xử lý...", tag="working")
            elif kind == "item_progress":
                _, idx, st_msg = msg
                self._update_row(idx, status=st_msg, tag="working")
            elif kind == "item_ok":
                _, idx, w, h, n_frames, dst = msg
                self._last_output_dir = dst.parent
                self._update_row(idx, info=f"{w}×{h} · {n_frames}f", status="OK", tag="ok")
                self._step_progress()
            elif kind == "item_err":
                _, idx, err_msg = msg
                self._update_row(idx, status=f"Lỗi: {err_msg[:45]}", tag="error")
                self._step_progress()
            elif kind == "done":
                _, ok_count, err_count, cancelled = msg
                self._set_controls_converting(False)
                if cancelled:
                    self._set_status_dot(STATUS_ERROR)
                    self.status_var.set(f"Đã hủy · Thành công {ok_count}, Lỗi {err_count}")
                elif err_count > 0:
                    self._set_status_dot(STATUS_ERROR)
                    self.progress.set_progress(self.progress["value"], len(self._items), color=STATUS_ERROR)
                    self.status_var.set(f"Hoàn tất với cảnh báo · Thành công {ok_count}, Lỗi {err_count}")
                else:
                    self._set_status_dot(ACCENT_RUN)
                    self.progress.set_progress(len(self._items), len(self._items), color=ACCENT_RUN)
                    self.status_var.set(f"Hoàn tất · Thành công {ok_count}/{len(self._items)} tệp")
                done = True

        if not done and self._converting:
            self.root.after(25, self._poll_worker_queue)

    def _step_progress(self) -> None:
        val = int(self.progress["value"]) + 1
        total = len(self._items)
        self.progress.set_progress(val, total)
        self.progress_label_var.set(f"{val} / {total}")

    def _update_row(self, idx: int, *, info: str | None = None, status: str, tag: str) -> None:
        if not 0 <= idx < len(self._items):
            return
        item = self._items[idx]
        if info is not None:
            item.info = info
        item.status = status
        item.tag = tag
        iid = str(idx)
        if self.tree.exists(iid):
            if info is not None:
                self.tree.set(iid, "info", info)
            self.tree.set(iid, "status", status)
            self.tree.item(iid, tags=self._row_tags(idx, tag, hovered=(self._hover_iid == iid)))

    def _open_output_folder(self) -> None:
        target = self._get_output_dir() or self._last_output_dir
        if target is None and self._items:
            target = self._items[0].dst.parent
        if target is None or not target.exists():
            messagebox.showinfo("Mở thư mục", "Chưa có thư mục đích tồn tại.", parent=self.root)
            return
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]

    def shutdown(self) -> None:
        """Clean up timers, worker cancellation, Win32 subclass, and destroy root."""
        self._close_add_menu()
        self.animation_tab.shutdown()
        self._cancel_event.set()
        self._preview_gen += 1
        if self._preview_after_id is not None:
            try:
                self.root.after_cancel(self._preview_after_id)
            except tk.TclError:
                pass
            self._preview_after_id = None
        if self._preview_debounce_id is not None:
            try:
                self.root.after_cancel(self._preview_debounce_id)
            except tk.TclError:
                pass
            self._preview_debounce_id = None
        if self._preview_resize_id is not None:
            try:
                self.root.after_cancel(self._preview_resize_id)
            except tk.TclError:
                pass
            self._preview_resize_id = None
        if self._preview_poll_id is not None:
            try:
                self.root.after_cancel(self._preview_poll_id)
            except tk.TclError:
                pass
            self._preview_poll_id = None
        self._drop_target.detach()
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def launch_gui() -> int:
    """Create and run the SWFTools GIF -> SWF GUI window."""
    enable_dpi_awareness()
    root = tk.Tk()
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    width = min(1220, max(1000, screen_w - 60))
    height = min(820, max(700, screen_h - 80))
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 2)
    root.geometry(f"{width}x{height}+{x}+{y}")

    Gif2SwfApp(root)
    root.mainloop()
    return 0
