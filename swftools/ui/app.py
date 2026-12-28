"""Modern OLED-dark Tkinter GUI for SWFTools GIF -> SWF conversion."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.filedialog as filedialog
import tkinter.messagebox as messagebox
import tkinter.ttk as ttk
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from swftools.core.gif2swf import (
    collect_gif_paths,
    convert_file,
    decode_gif,
    find_duplicate_outputs,
    plan_batch_outputs,
)
from swftools.ui.icons import load_svg_icon
from swftools.ui.preview import build_preview_frames
from swftools.ui.widgets import (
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
    STATUS_ERROR,
    STATUS_OK,
    TEXT,
    TEXT_MUTED,
    TEXT_SECONDARY,
    DropZone,
    FpsStepper,
    RoundedButton,
    RoundedEntry,
    SmoothProgressBar,
    SmoothScrollbar,
    ToggleSwitch,
    draw_rounded_rect,
)
from swftools.ui.win32 import (
    WindowsFileDropTarget,
    apply_dark_titlebar,
    enable_dpi_awareness,
)

PREVIEW_MAX_W = 264
PREVIEW_MAX_H = 196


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
        candidates.append(Path(getattr(sys, "_MEIPASS")) / "favicon.ico")
    candidates.append(Path(__file__).resolve().parents[2] / "favicon.ico")
    candidates.append(Path(sys.executable).resolve().parent / "favicon.ico")
    for p in candidates:
        if p.is_file():
            return p
    return None


class Gif2SwfApp:
    """Main application window for GIF -> SWF conversion."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("SWFTools · GIF to SWF")
        self.root.configure(bg=BG_ROOT)
        self.root.minsize(900, 620)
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
        self._worker_thread: threading.Thread | None = None
        self._cancel_event = threading.Event()
        self._converting = False

        self._preview_gen = 0
        self._preview_after_id: str | None = None
        self._preview_photos: list[tk.PhotoImage] = []
        self._preview_delays: list[int] = []
        self._preview_idx = 0
        self._preview_paused = False

        self.output_dir_var = tk.StringVar(value="")
        self.fps_var = tk.StringVar(value="24")
        self.fixed_fps_var = tk.BooleanVar(value=False)
        self.recursive_var = tk.BooleanVar(value=True)
        self.icon_var = tk.BooleanVar(value=False)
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
        outer = tk.Frame(self.root, bg=BG_ROOT, padx=18, pady=16)
        outer.pack(fill="both", expand=True)
        outer.grid_columnconfigure(0, weight=1)
        outer.grid_rowconfigure(2, weight=1)

        # 1. Header
        header = tk.Frame(outer, bg=BG_ROOT)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.grid_columnconfigure(1, weight=1)

        brand = tk.Frame(header, bg=BG_ROOT)
        brand.grid(row=0, column=0, sticky="w")

        logo_cv = tk.Canvas(brand, width=30, height=30, bg=BG_ROOT, highlightthickness=0, bd=0)
        logo_cv.pack(side="left", padx=(0, 10))
        draw_rounded_rect(logo_cv, 1, 1, 29, 29, 8, fill=ACCENT_SKY_SOFT, outline="#1E4976", width=1.2)
        self._logo_photo = load_svg_icon(self.root, "bolt", 16, ACCENT_SKY)
        logo_cv.create_image(15, 15, image=self._logo_photo, anchor="center")

        tk.Label(
            brand,
            text="SWFTools",
            bg=BG_ROOT,
            fg=TEXT,
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")

        pill = tk.Canvas(brand, width=78, height=22, bg=BG_ROOT, highlightthickness=0, bd=0)
        pill.pack(side="left", padx=(10, 0))
        draw_rounded_rect(pill, 1, 1, 77, 21, 10, fill=ACCENT_SKY_SOFT, outline="#1E4976")
        pill.create_text(39, 11, text="GIF → SWF", fill=ACCENT_SKY, font=("Segoe UI", 8, "bold"))

        spec_chip = tk.Canvas(header, width=216, height=24, bg=BG_ROOT, highlightthickness=0, bd=0)
        spec_chip.grid(row=0, column=1, sticky="e")
        draw_rounded_rect(spec_chip, 1, 1, 215, 23, 10, fill=BG_CARD, outline=BORDER)
        spec_chip.create_text(108, 12, text="SWF v10 · AS3 · RGBA Lossless", fill=TEXT_MUTED, font=("Consolas", 8))

        # 2. Hero Drop Zone
        self.drop_zone = DropZone(
            outer,
            on_click_area=self._pick_files,
            on_pick_files=self._pick_files,
            on_pick_dir=self._pick_directory,
        )
        self.drop_zone.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        self.btn_add_files = self.drop_zone.btn_add_files
        self.btn_add_dir = self.drop_zone.btn_add_dir

        # 3. Middle Split: Queue (left) + Preview (right)
        mid = tk.Frame(outer, bg=BG_ROOT)
        mid.grid(row=2, column=0, sticky="nsew", pady=(0, 12))
        mid.grid_columnconfigure(0, weight=3)
        mid.grid_columnconfigure(1, weight=2)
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
            font=("Segoe UI", 10, "bold"),
        ).grid(row=0, column=0, sticky="w")

        q_actions = tk.Frame(q_hdr, bg=BG_CARD)
        q_actions.grid(row=0, column=1, sticky="e")
        self.btn_remove = RoundedButton(
            q_actions, "Xóa chọn", self.remove_selected, variant="ghost", icon="trash", height=28, padx=10, radius=7, bg_surface=BG_CARD
        )
        self.btn_remove.pack(side="left", padx=(0, 6))
        self.btn_clear = RoundedButton(
            q_actions, "Xóa tất cả", self.clear_queue, variant="ghost", icon="x_circle", height=28, padx=10, radius=7, bg_surface=BG_CARD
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
        self.tree.column("src", width=165, minwidth=100)
        self.tree.column("dst", width=165, minwidth=100)
        self.tree.column("info", width=105, minwidth=80)
        self.tree.column("status", width=110, minwidth=85)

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
            text="Xem trước GIF",
            bg=BG_CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
        ).grid(row=0, column=0, sticky="w")
        self.btn_toggle_play = RoundedButton(
            p_hdr, "Tạm dừng", self._toggle_preview_play, variant="ghost", icon="pause", height=28, padx=10, radius=7, bg_surface=BG_CARD
        )
        self.btn_toggle_play.grid(row=0, column=1, sticky="e")

        well = tk.Frame(
            preview_card,
            bg=BG_WELL,
            highlightthickness=1,
            highlightbackground=BORDER,
            width=PREVIEW_MAX_W + 20,
            height=PREVIEW_MAX_H + 20,
        )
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

        # 4. Settings Card
        settings_card = self._make_card(outer, padx=14, pady=12)
        settings_card.grid(row=3, column=0, sticky="ew", pady=(0, 14))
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

        tk.Label(opts_row, text="FPS", bg=BG_CARD, fg=TEXT_SECONDARY, font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 8))
        self.fps_spin = FpsStepper(opts_row, self.fps_var, min_val=1, max_val=60, bg_surface=BG_CARD)
        self.fps_spin.pack(side="left", padx=(0, 22))

        self.chk_fixed = ToggleSwitch(opts_row, "Fixed FPS (1:1)", self.fixed_fps_var, bg_surface=BG_CARD)
        self.chk_fixed.pack(side="left", padx=(0, 18))

        self.chk_recursive = ToggleSwitch(opts_row, "Quét thư mục con (-r)", self.recursive_var, bg_surface=BG_CARD)
        self.chk_recursive.pack(side="left", padx=(0, 18))

        self.chk_icon = ToggleSwitch(
            opts_row,
            "Xuất icon.swf (--icon)",
            self.icon_var,
            command=self._refresh_planned_outputs,
            bg_surface=BG_CARD,
        )
        self.chk_icon.pack(side="left")

        # 5. Footer Progress & Actions
        footer = tk.Frame(outer, bg=BG_ROOT)
        footer.grid(row=4, column=0, sticky="ew")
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
            btns_right, "Chuyển đổi sang SWF", self.start_conversion, variant="primary", icon="bolt", height=36, padx=16, bg_surface=BG_ROOT
        )
        self.btn_convert.pack(side="left")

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
        self.root.bind("<Control-o>", lambda _e: self._pick_files())
        self.root.bind("<Control-O>", lambda _e: self._pick_directory())
        self.root.bind("<Control-Return>", lambda _e: self.start_conversion())
        self.root.bind("<Escape>", lambda _e: self.cancel_conversion())
        self.output_dir_var.trace_add("write", lambda *_: self._refresh_planned_outputs())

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
        if self._converting:
            self._set_status_dot(ACCENT_SKY)
            self.status_var.set("Đang chuyển đổi — hãy chờ hoàn tất hoặc nhấn Hủy trước khi thêm tệp")
            return
        self.drop_zone.flash_drop()
        added, skipped = self.add_paths(paths)
        if added == 0 and skipped > 0:
            self._set_status_dot(STATUS_ERROR)
            self.status_var.set(f"Không có file .gif hợp lệ (đã bỏ qua {skipped} mục không phải GIF)")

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
            icon=self.icon_var.get(),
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

    def _clear_preview(self) -> None:
        self._preview_gen += 1
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        self._preview_photos.clear()
        self._preview_delays.clear()
        self.preview_label.configure(image=self._empty_preview_photo, text="Chưa có ảnh GIF")
        self.preview_meta_var.set("Chọn một tệp GIF để xem trước")
        self.preview_sub_var.set("Ctrl+O chọn tệp · Ctrl+Enter chuyển đổi")

    def _toggle_preview_play(self) -> None:
        self._preview_paused = not self._preview_paused
        self.btn_toggle_play.set_text("Tiếp tục" if self._preview_paused else "Tạm dừng")
        self.btn_toggle_play.set_icon("play" if self._preview_paused else "pause")
        if not self._preview_paused and len(self._preview_photos) > 1:
            self._schedule_next_preview_frame()

    def _start_preview_load(self, idx: int) -> None:
        src = self._items[idx].src
        self._preview_gen += 1
        gen = self._preview_gen
        if self._preview_after_id is not None:
            self.root.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        self.preview_label.configure(image="", text="Đang tải...")
        self.preview_meta_var.set(src.name)
        self.preview_sub_var.set("Đang giải mã frame GIF...")

        def worker() -> None:
            try:
                w, h, frames = decode_gif(src)
                encoded = build_preview_frames(w, h, frames, max_w=PREVIEW_MAX_W, max_h=PREVIEW_MAX_H)
                total_sec = sum(d for _, d in frames)
                size_kb = src.stat().st_size / 1024.0
                meta = f"{w}×{h} px · {len(frames)} frame · {total_sec:.2f}s"
                sub = f"{src.name} ({size_kb:.1f} KB) · Nhấp đúp dòng để mở vị trí file"
                info = f"{w}×{h} · {len(frames)}f"
                self.root.after(0, lambda: self._apply_preview(gen, idx, encoded, meta, sub, info, None))
            except Exception as exc:
                self.root.after(0, lambda err=str(exc): self._apply_preview(gen, idx, [], err, "", "-", err))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_preview(
        self,
        gen: int,
        idx: int,
        encoded: list[tuple[bytes, int]],
        meta: str,
        sub: str,
        info: str,
        err: str | None,
    ) -> None:
        if gen != self._preview_gen:
            return
        if 0 <= idx < len(self._items):
            self._items[idx].info = info
            if self.tree.exists(str(idx)):
                self.tree.set(str(idx), "info", info)

        if err is not None or not encoded:
            self._preview_photos.clear()
            self._preview_delays.clear()
            self.preview_label.configure(image="", text="Không xem trước được")
            self.preview_meta_var.set(f"Lỗi: {err or 'Trống'}")
            self.preview_sub_var.set("")
            return

        self._preview_photos = [
            tk.PhotoImage(master=self.root, data=png_bytes, format="png")
            for png_bytes, _ in encoded
        ]
        self._preview_delays = [delay_ms for _, delay_ms in encoded]
        self._preview_idx = 0
        self.preview_meta_var.set(meta)
        self.preview_sub_var.set(sub)
        self.preview_label.configure(image=self._preview_photos[0], text="")

        if len(self._preview_photos) > 1 and not self._preview_paused:
            self._schedule_next_preview_frame()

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
            self.btn_add_files,
            self.btn_add_dir,
            self.btn_remove,
            self.btn_clear,
            self.btn_out_dir,
            self.btn_convert,
            self.out_entry,
            self.fps_spin,
            self.chk_fixed,
            self.chk_recursive,
            self.chk_icon,
        ):
            widget.configure(state=state_idle)
        self.btn_cancel.configure(state="normal" if converting else "disabled")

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

        self._refresh_planned_outputs()
        pairs = [(item.src, item.dst) for item in self._items]
        dups = find_duplicate_outputs(pairs)
        if dups:
            sample = "\n".join(f"• {dst}" for dst in list(dups.keys())[:3])
            proceed = messagebox.askyesno(
                "Cảnh báo trùng tên tệp xuất",
                f"Có {len(dups)} đường dẫn đầu ra bị trùng (thường gặp khi bật --icon cho nhiều GIF cùng thư mục):\n{sample}\n\nBạn có muốn tiếp tục và ghi đè không?",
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
                    w, h, n_frames = convert_file(src, dst, fps=fps, fixed_fps=fixed_fps)
                    ok_count += 1
                    self._worker_queue.put(("item_ok", idx, w, h, n_frames, dst))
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
        self._cancel_event.set()
        self._preview_gen += 1
        if self._preview_after_id is not None:
            try:
                self.root.after_cancel(self._preview_after_id)
            except tk.TclError:
                pass
            self._preview_after_id = None
        self._drop_target.detach()
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def launch_gui() -> int:
    """Create and run the SWFTools GIF -> SWF GUI window."""
    enable_dpi_awareness()
    root = tk.Tk()
    width, height = 1040, 710
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 2)
    root.geometry(f"{width}x{height}+{x}+{y}")
    apply_dark_titlebar(root, True)

    Gif2SwfApp(root)
    root.mainloop()
    return 0
