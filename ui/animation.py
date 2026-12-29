"""Still-image animation tab, using the existing dark widgets and preview encoder."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from core.animation import EXTRA_EFFECTS, generate_animation, load_still_image, save_animation
from core.bgremove import parse_hex_color
from ui.preview import build_preview_frames
from ui.widgets import (
    BG_CARD, BG_ROOT, BG_WELL, BORDER, TEXT, TEXT_MUTED,
    RoundedButton, ToggleSwitch,
)


class AnimationTab(tk.Frame):
    """Generate a one-second loop without changing the source file."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, bg=BG_ROOT, padx=18, pady=16)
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
        self.source_var = tk.StringVar(self, value="Chưa chọn ảnh")
        self.status_var = tk.StringVar(self, value="Chọn một ảnh để bắt đầu.")
        self.meta_var = tk.StringVar(self, value="Vòng lặp 1 giây · 24 khung hình · Nền trong suốt")
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)
        tk.Label(self, text="Tạo ảnh động từ ảnh tĩnh", bg=BG_ROOT, fg=TEXT,
                 font=("Segoe UI", 16, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 18))
        controls = tk.Frame(self, bg=BG_CARD, padx=18, pady=14, highlightthickness=1, highlightbackground=BORDER)
        controls.grid(row=1, column=0, sticky="ns", padx=(0, 14))
        self.btn_pick = RoundedButton(controls, "Chọn ảnh gốc", self.pick_source, icon="file", variant="sky")
        self.btn_pick.pack(fill="x")
        tk.Label(controls, textvariable=self.source_var, bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 9), wraplength=320, height=2, justify="left").pack(fill="x", pady=(6, 8))
        tk.Label(controls, text="HIỆU ỨNG · CÓ THỂ KẾT HỢP", bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 8))
        style = ttk.Style(self)
        style.configure("Effects.Tools.TNotebook", background=BG_CARD)
        style.configure("Effects.Tools.TNotebook.Tab", padding=(10, 4))
        self.effect_notebook = ttk.Notebook(controls, style="Effects.Tools.TNotebook")
        self.effect_notebook.pack(fill="x")
        self._options = []
        effects = [("Hào quang", self.glow_var), ("Ánh sáng quét", self.shimmer_var), ("Hạt sáng", self.particles_var)]
        effects.extend((label, self.extra_effect_vars[name]) for name, label in EXTRA_EFFECTS)
        for index, (text, variable) in enumerate(effects):
            if index % 10 == 0:
                effect_grid = tk.Frame(self.effect_notebook, bg=BG_CARD, pady=4)
                self.effect_notebook.add(effect_grid, text=f"Tab {index // 10 + 1}")
            toggle = ToggleSwitch(effect_grid, text, variable)
            toggle.grid(row=(index % 10) // 2, column=index % 2, sticky="w", pady=4, padx=(0, 10))
            self._options.append(toggle)
        self.effect_notebook.enable_traversal()
        remove_bg = ToggleSwitch(controls, "Xóa nền đồng nhất từ viền", self.remove_bg_var)
        remove_bg.pack(anchor="w", pady=(12, 4))
        self._options.append(remove_bg)
        self.btn_color = RoundedButton(controls, "Màu: #FFAA2D", self._pick_color)
        self.btn_color.pack(fill="x", pady=(8, 10))
        tk.Label(controls, text="PNG/WebP trong suốt · GIF lấy khung đầu.\nTự cắt vùng trống và chừa lề hiệu ứng.",
                 bg=BG_CARD, fg=TEXT_MUTED, font=("Segoe UI", 9),
                 wraplength=320, justify="left").pack(anchor="w")
        generate_actions = tk.Frame(controls, bg=BG_CARD)
        generate_actions.pack(fill="x", pady=(10, 0))
        self.btn_generate = RoundedButton(generate_actions, "Tạo ảnh động", self.start_generation, variant="primary", icon="bolt")
        self.btn_generate.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_cancel = RoundedButton(generate_actions, "Hủy", self.cancel, variant="danger", icon="stop")
        self.btn_cancel.pack(side="right")

        preview = tk.Frame(self, bg=BG_CARD, padx=16, pady=16, highlightthickness=1, highlightbackground=BORDER)
        preview.grid(row=1, column=1, sticky="nsew")
        preview.grid_columnconfigure(0, weight=1)
        preview.grid_rowconfigure(1, weight=1)
        tk.Label(preview, text="Xem trước", bg=BG_CARD, fg=TEXT,
                 font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 12))
        self.preview_label = tk.Label(preview, text="Chọn ảnh và nhấn Tạo ảnh động", bg=BG_WELL, fg=TEXT_MUTED)
        self.preview_label.grid(row=1, column=0, sticky="nsew")
        self.preview_label.bind("<Button-1>", lambda _e: self.toggle_pause())
        tk.Label(preview, textvariable=self.meta_var, bg=BG_CARD, fg=TEXT_MUTED,
                 font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w", pady=12)
        actions = tk.Frame(preview, bg=BG_CARD)
        actions.grid(row=3, column=0, sticky="ew")
        self.btn_pause = RoundedButton(actions, "Tạm dừng", self.toggle_pause, icon="pause")
        self.btn_pause.pack(side="left")
        self.btn_export_swf = RoundedButton(actions, "Xuất SWF", lambda: self._pick_export(".swf"), variant="primary")
        self.btn_export_swf.pack(side="right")
        self.btn_export_png = RoundedButton(actions, "Xuất PNG động", lambda: self._pick_export(".png"))
        self.btn_export_png.pack(side="right", padx=8)
        tk.Label(self, textvariable=self.status_var, bg=BG_ROOT, fg=TEXT_MUTED,
                 font=("Segoe UI", 9), anchor="w").grid(row=2, column=0, columnspan=2, sticky="ew", pady=(14, 6))
        tk.Label(self, text="Nền caro chỉ để xem trước. SWF và PNG động giữ nền trong suốt và viền sáng mềm.",
                 bg=BG_ROOT, fg=TEXT_MUTED, font=("Segoe UI", 9)).grid(row=3, column=0, columnspan=2, sticky="w")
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

    def _pick_color(self) -> None:
        chosen = colorchooser.askcolor(self.color_var.get(), parent=self.winfo_toplevel(), title="Màu hiệu ứng")[1]
        if chosen:
            self.color_var.set(chosen.upper())
            self.btn_color.configure(text=f"Màu: {chosen.upper()}")

    def _invalidate(self, *_args) -> None:
        self.frames = []
        self._stop_playback()
        self._photos = []
        self.preview_label.configure(image="", text="Nhấn Tạo ảnh động để cập nhật xem trước")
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
            defaultextension=suffix, filetypes=[("SWF" if suffix == ".swf" else "PNG động (APNG)", f"*{suffix}")],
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
            self.status_var.set("Đã tạo xong. Kiểm tra xem trước rồi xuất SWF hoặc PNG động.")
            self._schedule_frame()
        elif kind == "saved":
            self.status_var.set(f"Đã lưu: {result[1]}")
        elif kind == "cancelled":
            self.status_var.set("Đã hủy.")
        else:
            self.status_var.set(f"Lỗi: {result[1]}")
            messagebox.showerror("Tạo ảnh động", result[1], parent=self.winfo_toplevel())
        self._sync_controls()

    def _sync_controls(self) -> None:
        state = "disabled" if self._busy else "normal"
        for widget in (self.btn_pick, self.btn_color, *self._options):
            widget.configure(state=state)
        self.btn_generate.configure(state="normal" if self.source and not self._busy else "disabled")
        self.btn_cancel.configure(state="normal" if self._busy else "disabled")
        for button in (self.btn_export_png, self.btn_export_swf, self.btn_pause):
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
