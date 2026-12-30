"""Still-image animation tab, using the existing dark widgets and preview encoder."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from core.animation import EXTRA_EFFECTS, generate_animation, load_still_image, save_animation
from core.bgremove import parse_hex_color
from interface.icons import load_svg_icon
from interface.preview import build_preview_frames
from interface.widgets import (
    ACCENT_SKY,
    ACCENT_SKY_SOFT,
    BG_CARD,
    BG_ROOT,
    BG_ROW_HOVER,
    BG_WELL,
    BORDER,
    STATUS_ERROR,
    STATUS_OK,
    TEXT,
    TEXT_MUTED,
    TEXT_SECONDARY,
    RoundedButton,
    ToggleSwitch,
    draw_rounded_rect,
)


class AnimationTab(tk.Frame):
    """Generate a one-second loop without changing the source file."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, bg=BG_ROOT, padx=16, pady=12)
        self.source: Path | None = None
        self.frames: list[tuple[bytes, float]] = []
        self.width = self.height = 0
        self._photos: list[tk.PhotoImage] = []
        self._delays: list[int] = []
        self._frame_index = 0
        self._busy = False
        self._active = False
        self._paused = False
        self._closed = False
        self._cancel = threading.Event()
        self._queue: queue.Queue[tuple] = queue.Queue()
        self._poll_id: str | None = None
        self._play_id: str | None = None
        self._worker: threading.Thread | None = None
        self.color_var = tk.StringVar(self, value="#FFAA2D")
        self.glow_var = tk.BooleanVar(self, value=True)
        self.shimmer_var = tk.BooleanVar(self, value=True)
        self.particles_var = tk.BooleanVar(self, value=True)
        self.extra_effect_vars = {name: tk.BooleanVar(self, value=False) for name, _ in EXTRA_EFFECTS}
        self.remove_bg_var = tk.BooleanVar(self, value=False)
        self._color_presets = (
            "#FFAA2D", "#FF4D4D", "#FF66B2", "#A855F7",
            "#38BDF8", "#22D3EE", "#4ADE80", "#F8FAFC",
        )
        self._swatch_buttons: dict[str, tk.Canvas] = {}
        self._swatch_photos: dict[tuple[str, bool], tk.PhotoImage] = {}
        self._main_swatch_photo: tk.PhotoImage | None = None
        self.source_var = tk.StringVar(self, value="Chưa chọn ảnh")
        self.status_var = tk.StringVar(self, value="Chọn một ảnh để bắt đầu.")
        self.meta_var = tk.StringVar(self, value="Vòng lặp 1 giây · 24 khung hình · Nền trong suốt")
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        controls = tk.Frame(self, bg=BG_CARD, padx=16, pady=14, highlightthickness=1, highlightbackground=BORDER)
        controls.grid(row=0, column=0, sticky="ns", padx=(0, 12))

        # Bottom-pinned primary generation actions (aligns horizontally with preview footer)
        bottom_box = tk.Frame(controls, bg=BG_CARD)
        bottom_box.pack(side="bottom", fill="x")
        tk.Frame(bottom_box, bg=BORDER, height=1).pack(fill="x", pady=(6, 10))
        generate_actions = tk.Frame(bottom_box, bg=BG_CARD)
        generate_actions.pack(fill="x")
        self.btn_generate = RoundedButton(generate_actions, "Tạo ảnh động", self.start_generation, variant="primary", icon="bolt", bg_surface=BG_CARD)
        self.btn_generate.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_cancel = RoundedButton(generate_actions, "Hủy", self.cancel, variant="danger", icon="stop", bg_surface=BG_CARD)
        self.btn_cancel.pack(side="right")

        # Source picker section
        self.btn_pick = RoundedButton(controls, "Chọn ảnh gốc", self.pick_source, icon="file", variant="sky", bg_surface=BG_CARD)
        self.btn_pick.pack(fill="x")
        tk.Label(controls, textvariable=self.source_var, bg=BG_CARD, fg=TEXT_SECONDARY,
                 font=("Segoe UI", 9), wraplength=320, height=2, justify="left", anchor="w").pack(fill="x", pady=(6, 4))

        tk.Frame(controls, bg=BORDER, height=1).pack(fill="x", pady=(4, 10))
        tk.Label(controls, text="HIỆU ỨNG · CÓ THỂ KẾT HỢP", bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 6))

        # Hide native clam tab strip (eliminates white 3D tab borders) and render custom pill bar
        style = ttk.Style(self)
        style.layout("Effects.Tools.TNotebook.Tab", [])
        style.layout("Effects.Tools.TNotebook", [("Effects.Tools.TNotebook.client", {"sticky": "nswe"})])
        style.configure(
            "Effects.Tools.TNotebook",
            background=BG_CARD,
            borderwidth=0,
            bordercolor=BG_CARD,
            lightcolor=BG_CARD,
            darkcolor=BG_CARD,
            tabmargins=(0, 0, 0, 0),
        )

        # Custom segmented pill bar for Tab 1..Tab 6 synced with self.effect_notebook
        fx_track = tk.Frame(
            controls,
            bg=BG_WELL,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=3,
            pady=3,
        )
        fx_track.pack(fill="x", pady=(0, 6))
        self._fx_tab_buttons: list[tk.Canvas] = []
        self._fx_tab_hover: int | None = None
        for i in range(6):
            cv = tk.Canvas(
                fx_track,
                width=50,
                height=24,
                bg=BG_WELL,
                highlightthickness=0,
                bd=0,
                cursor="hand2",
            )
            cv.pack(side="left", fill="x", expand=True, padx=1)
            cv.bind("<Button-1>", lambda _e, idx=i: self._select_fx_tab(idx))
            cv.bind("<Enter>", lambda _e, idx=i: self._set_fx_tab_hover(idx))
            cv.bind("<Leave>", lambda _e: self._set_fx_tab_hover(None))
            cv.bind("<Configure>", lambda _e: self._refresh_fx_tabs())
            self._fx_tab_buttons.append(cv)

        self.effect_notebook = ttk.Notebook(controls, style="Effects.Tools.TNotebook")
        self.effect_notebook.pack(fill="x")
        self._options = []
        effects = [("Hào quang", self.glow_var), ("Ánh sáng quét", self.shimmer_var), ("Hạt sáng", self.particles_var)]
        effects.extend((label, self.extra_effect_vars[name]) for name, label in EXTRA_EFFECTS)
        for index, (text, variable) in enumerate(effects):
            if index % 10 == 0:
                effect_grid = tk.Frame(
                    self.effect_notebook,
                    bg=BG_WELL,
                    padx=12,
                    pady=8,
                    highlightthickness=1,
                    highlightbackground=BORDER,
                )
                effect_grid.grid_columnconfigure(0, weight=1, uniform="fx")
                effect_grid.grid_columnconfigure(1, weight=1, uniform="fx")
                self.effect_notebook.add(effect_grid, text=f"Tab {index // 10 + 1}")
            toggle = ToggleSwitch(effect_grid, text, variable, bg_surface=BG_WELL)
            toggle.grid(row=(index % 10) // 2, column=index % 2, sticky="w", pady=4, padx=(0, 8))
            self._options.append(toggle)
        self.effect_notebook.bind("<<NotebookTabChanged>>", lambda _e: self._refresh_fx_tabs())
        self.effect_notebook.enable_traversal()
        self._refresh_fx_tabs()

        remove_bg = ToggleSwitch(controls, "Xóa nền đồng nhất từ viền", self.remove_bg_var, bg_surface=BG_CARD)
        remove_bg.pack(anchor="w", pady=(12, 8))
        self._options.append(remove_bg)

        tk.Label(controls, text="MÀU HIỆU ỨNG", bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 5))

        self._color_bar_cv = tk.Canvas(controls, height=40, bg=BG_CARD, highlightthickness=0, bd=0)
        self._color_bar_cv.pack(fill="x", pady=(0, 8))
        color_bar = tk.Frame(self._color_bar_cv, bg=BG_WELL)
        self._color_bar_win = self._color_bar_cv.create_window(0, 0, window=color_bar, anchor="center")
        self._color_bar_cv.bind("<Configure>", self._draw_color_bar)

        self._color_swatch = tk.Canvas(color_bar, width=26, height=26, bg=BG_WELL, highlightthickness=0, bd=0, cursor="hand2")
        self._color_swatch.pack(side="left", padx=(0, 8))
        self._color_swatch.bind("<Button-1>", lambda _e: self._pick_color())

        dots_frame = tk.Frame(color_bar, bg=BG_WELL)
        dots_frame.pack(side="left", fill="x", expand=True)
        for hex_c in self._color_presets:
            dot = tk.Canvas(dots_frame, width=20, height=20, bg=BG_WELL, highlightthickness=0, bd=0, cursor="hand2")
            dot.pack(side="left", padx=2)
            dot.bind("<Button-1>", lambda _e, c=hex_c: self._set_effect_color(c))
            self._swatch_buttons[hex_c] = dot

        self._hex_label = tk.Label(
            color_bar,
            textvariable=self.color_var,
            bg=BG_WELL,
            fg=TEXT_SECONDARY,
            font=("Consolas", 8, "bold"),
            cursor="hand2",
            padx=4,
        )
        self._hex_label.pack(side="left", padx=(4, 4))
        self._hex_label.bind("<Button-1>", lambda _e: self._pick_color())

        self.btn_color = RoundedButton(
            color_bar,
            "",
            self._pick_color,
            variant="ghost",
            icon="pipette",
            height=26,
            padx=7,
            radius=6,
            bg_surface=BG_WELL,
        )
        self.btn_color.configure(width=30)
        self.btn_color.pack(side="right")
        self._refresh_color_picker()

        tk.Label(controls, text="PNG/WebP trong suốt · GIF lấy khung đầu.\nTự cắt vùng trống và chừa lề hiệu ứng.",
                 bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 8),
                 wraplength=320, justify="left").pack(anchor="w", pady=(2, 0))

        preview = tk.Frame(self, bg=BG_CARD, padx=16, pady=14, highlightthickness=1, highlightbackground=BORDER)
        preview.grid(row=0, column=1, sticky="nsew")
        preview.grid_columnconfigure(0, weight=1)
        preview.grid_rowconfigure(1, weight=1)

        p_hdr = tk.Frame(preview, bg=BG_CARD)
        p_hdr.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        p_hdr.grid_columnconfigure(1, weight=1)
        tk.Label(p_hdr, text="Xem trước", bg=BG_CARD, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(p_hdr, textvariable=self.meta_var, bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Consolas", 8)).grid(row=0, column=1, sticky="e")

        well = tk.Frame(preview, bg=BG_WELL, highlightthickness=1, highlightbackground=BORDER)
        well.grid(row=1, column=0, sticky="nsew")
        well.grid_rowconfigure(0, weight=1)
        well.grid_columnconfigure(0, weight=1)
        self._empty_preview_photo = load_svg_icon(self, "image", 32, "#475569")
        self.preview_label = tk.Label(
            well,
            text="Chọn ảnh và nhấn Tạo ảnh động",
            image=self._empty_preview_photo,
            compound="top",
            pady=8,
            bg=BG_WELL,
            fg=TEXT_MUTED,
            font=("Segoe UI", 9),
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew")
        self.preview_label.bind("<Button-1>", lambda _e: self.toggle_pause())

        actions = tk.Frame(preview, bg=BG_CARD)
        actions.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.btn_pause = RoundedButton(actions, "Tạm dừng", self.toggle_pause, variant="ghost", icon="pause", bg_surface=BG_CARD)
        self.btn_pause.pack(side="left")
        self.btn_export_swf = RoundedButton(actions, "Xuất SWF", lambda: self._pick_export(".swf"), variant="primary", bg_surface=BG_CARD)
        self.btn_export_swf.pack(side="right")
        self.btn_export_gif = RoundedButton(actions, "Xuất GIF", lambda: self._pick_export(".gif"), variant="secondary", bg_surface=BG_CARD)
        self.btn_export_gif.pack(side="right", padx=8)

        footer = tk.Frame(self, bg=BG_ROOT)
        footer.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        footer.grid_columnconfigure(1, weight=1)
        self._status_dot = tk.Canvas(footer, width=10, height=10, bg=BG_ROOT, highlightthickness=0, bd=0)
        self._status_dot.grid(row=0, column=0, sticky="w", padx=(0, 8))
        self._set_status_dot(TEXT_MUTED)
        tk.Label(footer, textvariable=self.status_var, bg=BG_ROOT, fg=TEXT_SECONDARY,
                 font=("Segoe UI", 9), anchor="w").grid(row=0, column=1, sticky="ew")
        tk.Label(footer, text="Nền caro chỉ để xem trước · SWF giữ alpha mềm, GIF hỗ trợ trong suốt 1-bit",
                 bg=BG_ROOT, fg=TEXT_MUTED, font=("Segoe UI", 8)).grid(row=0, column=2, sticky="e", padx=(12, 0))
        for variable in (self.color_var, self.glow_var, self.shimmer_var, self.particles_var,
                         *self.extra_effect_vars.values(), self.remove_bg_var):
            variable.trace_add("write", self._invalidate)
        self._sync_controls()

    def pick_source(self) -> None:
        if self._busy:
            return
        chosen = filedialog.askopenfilename(
            parent=self.winfo_toplevel(), title="Chọn ảnh gốc",
            filetypes=[("Ảnh", "*.png *.webp *.gif *.jpg *.jpeg *.bmp")],
        )
        if chosen:
            self.set_source(Path(chosen))

    def set_source(self, path: Path) -> bool:
        if self._busy:
            return False
        self.source = Path(path).resolve()
        self.source_var.set(self.source.name)
        self._invalidate()
        return self.start_generation()

    def _select_fx_tab(self, idx: int) -> None:
        tabs = self.effect_notebook.tabs()
        if 0 <= idx < len(tabs):
            self.effect_notebook.select(tabs[idx])

    def _set_fx_tab_hover(self, idx: int | None) -> None:
        self._fx_tab_hover = idx
        self._refresh_fx_tabs()

    def _refresh_fx_tabs(self) -> None:
        tabs = self.effect_notebook.tabs()
        selected = self.effect_notebook.select()
        active_idx = tabs.index(selected) if selected in tabs else 0
        for idx, cv in enumerate(self._fx_tab_buttons):
            cv.delete("all")
            w = cv.winfo_width()
            if w <= 2:
                w = int(float(cv.cget("width")))
            h = int(float(cv.cget("height")))
            if idx == active_idx:
                draw_rounded_rect(cv, 0, 0, w - 1, h - 1, 6, fill=ACCENT_SKY_SOFT, outline="#1E4976", width=1.0)
                fg = ACCENT_SKY
            elif idx == self._fx_tab_hover:
                draw_rounded_rect(cv, 0, 0, w - 1, h - 1, 6, fill=BG_ROW_HOVER, outline="")
                fg = TEXT
            else:
                fg = TEXT_MUTED
            cv.create_text(w / 2, h / 2, text=f"Tab {idx + 1}", fill=fg, font=("Segoe UI", 8, "bold"))

    def _draw_color_bar(self, _event=None) -> None:
        w = self._color_bar_cv.winfo_width()
        if w <= 4:
            return
        h = int(float(self._color_bar_cv.cget("height")))
        self._color_bar_cv.delete("bg")
        draw_rounded_rect(self._color_bar_cv, 1, 1, w - 1, h - 1, 9, fill=BG_WELL, outline=BORDER, width=1.0, tags="bg")
        self._color_bar_cv.tag_lower("bg")
        self._color_bar_cv.coords(self._color_bar_win, w / 2, h / 2)
        self._color_bar_cv.itemconfigure(self._color_bar_win, width=max(100, w - 16))

    def _set_effect_color(self, hex_color: str) -> None:
        if self._busy:
            return
        up = hex_color.upper()
        self.color_var.set(up)
        self._refresh_color_picker()

    def _refresh_color_picker(self) -> None:
        cur = self.color_var.get().upper()
        self._draw_color_swatch(cur)
        for hex_c, dot in self._swatch_buttons.items():
            active = hex_c.upper() == cur
            key = (hex_c.upper(), active)
            photo = self._swatch_photos.get(key)
            if photo is None:
                if active:
                    svg = (
                        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">'
                        '<circle cx="10" cy="10" r="8.5" fill="none" stroke="#F8FAFC" stroke-width="1.5"/>'
                        f'<circle cx="10" cy="10" r="6" fill="{hex_c}"/>'
                        '</svg>'
                    )
                else:
                    svg = (
                        '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 20 20">'
                        f'<circle cx="10" cy="10" r="6.8" fill="{hex_c}" stroke="#1F2937" stroke-width="1"/>'
                        '</svg>'
                    )
                photo = tk.PhotoImage(master=self.winfo_toplevel(), data=svg, format="svg")
                self._swatch_photos[key] = photo
            dot.delete("all")
            dot.create_image(10, 10, image=photo, anchor="center")

    def _draw_color_swatch(self, hex_color: str) -> None:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="26" height="26" viewBox="0 0 26 26">'
            f'<rect x="1" y="1" width="24" height="24" rx="7" fill="{hex_color}" stroke="#1F2937" stroke-width="1"/>'
            '</svg>'
        )
        self._main_swatch_photo = tk.PhotoImage(master=self.winfo_toplevel(), data=svg, format="svg")
        self._color_swatch.delete("all")
        self._color_swatch.create_image(13, 13, image=self._main_swatch_photo, anchor="center")

    def _set_status_dot(self, color: str) -> None:
        self._status_dot.delete("all")
        self._status_dot.create_oval(1, 1, 9, 9, fill=color, outline="")

    def _pick_color(self) -> None:
        if self._busy:
            return
        chosen = colorchooser.askcolor(self.color_var.get(), parent=self.winfo_toplevel(), title="Màu hiệu ứng")[1]
        if chosen:
            self._set_effect_color(chosen)

    def _invalidate(self, *_args) -> None:
        self.frames = []
        self._stop_playback()
        self._photos = []
        self.preview_label.configure(image=self._empty_preview_photo, text="Nhấn Tạo ảnh động để cập nhật xem trước")
        self.status_var.set("Sẵn sàng tạo hiệu ứng.")
        self._sync_controls()

    def start_generation(self) -> bool:
        if self._busy or self.source is None:
            return False
        try:
            color = parse_hex_color(self.color_var.get())
            options = dict(glow=self.glow_var.get(), shimmer=self.shimmer_var.get(), particles=self.particles_var.get())
            extra_effects = tuple(name for name, variable in self.extra_effect_vars.items() if variable.get())
            if not any(options.values()) and not extra_effects:
                raise ValueError("Vui lòng bật ít nhất một hiệu ứng.")
        except ValueError as exc:
            messagebox.showerror("Tạo ảnh động", str(exc), parent=self.winfo_toplevel())
            return False
        self._invalidate()
        source, remove_bg = self.source, self.remove_bg_var.get()

        def generate() -> tuple:
            image = load_still_image(source, remove_bg=remove_bg)
            width, height, frames = generate_animation(
                image, color=color, **options, extra_effects=extra_effects, cancel_check=self._cancel.is_set,
            )
            encoded = build_preview_frames(width, height, frames, max_w=480, max_h=320)
            if self._cancel.is_set():
                raise InterruptedError("Đã hủy.")
            return ("generated", width, height, frames, encoded)

        self._start_worker(generate, "Đang tạo 24 khung hình…")
        return True

    def _pick_export(self, suffix: str) -> None:
        if self._busy or not self.frames:
            return
        name = f"{self.source.stem if self.source else 'animation'}_animated{suffix}"
        chosen = filedialog.asksaveasfilename(
            parent=self.winfo_toplevel(), title="Xuất ảnh động", initialfile=name,
            defaultextension=suffix, filetypes=[("SWF" if suffix == ".swf" else "GIF", f"*{suffix}")],
        )
        if chosen:
            self.start_export(Path(chosen))

    def start_export(self, path: Path) -> bool:
        if self._busy or not self.frames:
            return False
        if self.source is not None and path.resolve() == self.source.resolve():
            messagebox.showerror("Xuất ảnh động", "Hãy chọn tên khác để giữ nguyên ảnh gốc.", parent=self.winfo_toplevel())
            return False
        width, height, frames = self.width, self.height, self.frames

        def export() -> tuple:
            save_animation(path, width, height, frames, cancel_check=self._cancel.is_set)
            return ("saved", path)

        self._start_worker(export, "Đang xuất ảnh động…")
        return True

    def _start_worker(self, work, status: str) -> None:
        self._cancel.clear()
        self._busy = True
        self._set_status_dot(ACCENT_SKY)
        self.status_var.set(status)
        self._sync_controls()

        def run() -> None:
            try:
                self._queue.put(work())
            except InterruptedError:
                self._queue.put(("cancelled",))
            except Exception as exc:
                self._queue.put(("error", str(exc)))

        self._worker = threading.Thread(target=run, daemon=True)
        self._worker.start()
        self._poll_id = self.after(25, self._poll_worker)

    def _poll_worker(self) -> None:
        self._poll_id = None
        if self._closed:
            return
        try:
            result = self._queue.get_nowait()
        except queue.Empty:
            self._poll_id = self.after(25, self._poll_worker)
            return
        self._busy = False
        kind = result[0]
        if kind == "generated" and self._cancel.is_set():
            kind = "cancelled"
        if kind == "generated":
            _, self.width, self.height, self.frames, encoded = result
            self._photos = [tk.PhotoImage(master=self, data=data, format="png") for data, _ in encoded]
            self._delays = [delay for _, delay in encoded]
            self._frame_index = 0
            self._paused = False
            self.preview_label.configure(image=self._photos[0], text="")
            self.meta_var.set(f"{self.width} × {self.height} · 24 khung hình · 1 giây · RGBA")
            self._set_status_dot(STATUS_OK)
            self.status_var.set("Đã tạo xong. Kiểm tra xem trước rồi xuất SWF hoặc GIF.")
            self._schedule_frame()
        elif kind == "saved":
            self._set_status_dot(STATUS_OK)
            self.status_var.set(f"Đã lưu: {result[1]}")
        elif kind == "cancelled":
            self._set_status_dot(TEXT_MUTED)
            self.status_var.set("Đã hủy.")
        else:
            self._set_status_dot(STATUS_ERROR)
            self.status_var.set(f"Lỗi: {result[1]}")
            messagebox.showerror("Tạo ảnh động", result[1], parent=self.winfo_toplevel())
        self._sync_controls()

    def _sync_controls(self) -> None:
        state = "disabled" if self._busy else "normal"
        for widget in (self.btn_pick, self.btn_color, *self._options):
            widget.configure(state=state)
        self.btn_generate.configure(state="normal" if self.source and not self._busy else "disabled")
        self.btn_cancel.configure(state="normal" if self._busy else "disabled")
        for button in (self.btn_export_gif, self.btn_export_swf, self.btn_pause):
            button.configure(state="normal" if self.frames and not self._busy else "disabled")
        self.btn_pause.configure(text="Tiếp tục" if self._paused else "Tạm dừng")

    def cancel(self) -> None:
        if self._busy:
            self._cancel.set()
            self.status_var.set("Đang hủy…")

    def toggle_pause(self) -> None:
        self._paused = not self._paused
        self._stop_playback()
        self._schedule_frame()
        self._sync_controls()

    def set_active(self, active: bool) -> None:
        self._active = active
        self._stop_playback()
        self._schedule_frame()

    def _schedule_frame(self) -> None:
        if self._active and not self._paused and self._photos and not self._closed:
            self._play_id = self.after(self._delays[self._frame_index], self._advance_frame)

    def _advance_frame(self) -> None:
        self._play_id = None
        self._frame_index = (self._frame_index + 1) % len(self._photos)
        self.preview_label.configure(image=self._photos[self._frame_index])
        self._schedule_frame()

    def _stop_playback(self) -> None:
        if self._play_id is not None:
            self.after_cancel(self._play_id)
            self._play_id = None

    def shutdown(self) -> None:
        self._closed = True
        self._cancel.set()
        self._stop_playback()
        if self._poll_id is not None:
            self.after_cancel(self._poll_id)
            self._poll_id = None
