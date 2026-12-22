import tkinter as tk
from typing import Callable, Optional

import customtkinter as ctk

from capture_engine import ScreenCapturer
from config_manager import CaptureRegion


class AreaSelectorOverlay(ctk.CTkToplevel):
    """
    Overlay sem bordas, semitransparente e em tela cheia (multi-monitor)
    para selecionar a região de captura arrastando o mouse.
    """

    def __init__(
        self,
        master: ctk.CTk,
        on_confirm: Callable[[CaptureRegion], None],
        on_cancel: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._on_confirm = on_confirm
        self._on_cancel = on_cancel

        bounds = ScreenCapturer.get_virtual_screen_bounds()
        self._v_left = bounds["left"]
        self._v_top = bounds["top"]
        self._v_width = bounds["width"]
        self._v_height = bounds["height"]

        self._start_x: Optional[int] = None
        self._start_y: Optional[int] = None
        self._rect_id: Optional[int] = None
        self._badge_bg_id: Optional[int] = None
        self._badge_text_id: Optional[int] = None

        self.overrideredirect(True)
        self.geometry(
            f"{self._v_width}x{self._v_height}+{self._v_left}+{self._v_top}"
        )
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.32)
        self.configure(fg_color="#090D16")

        self.canvas = tk.Canvas(
            self,
            width=self._v_width,
            height=self._v_height,
            bg="#090D16",
            highlightthickness=0,
            cursor="cross",
        )
        self.canvas.pack(fill="both", expand=True)

        # Faixa de instrução centralizada no monitor principal
        primary_w = self.winfo_screenwidth()
        center_x = abs(self._v_left) + (primary_w // 2)
        self.canvas.create_rectangle(
            center_x - 260,
            24,
            center_x + 260,
            62,
            fill="#111827",
            outline="#38BDF8",
            width=1,
        )
        self.canvas.create_text(
            center_x,
            43,
            text="Clique e arraste para definir a área  •  ESC para cancelar",
            fill="#F8FAFC",
            font=("Segoe UI", 11, "bold"),
        )

        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.canvas.bind("<ButtonPress-3>", self._cancel)
        self.bind("<Escape>", self._cancel)

        self.after(20, self._grab_focus)

    def _grab_focus(self) -> None:
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except tk.TclError:
            pass

    def _on_mouse_down(self, event: tk.Event) -> None:
        self._start_x = event.x
        self._start_y = event.y

        if self._rect_id is not None:
            self.canvas.delete(self._rect_id)
        if self._badge_bg_id is not None:
            self.canvas.delete(self._badge_bg_id)
        if self._badge_text_id is not None:
            self.canvas.delete(self._badge_text_id)

        self._rect_id = self.canvas.create_rectangle(
            event.x,
            event.y,
            event.x,
            event.y,
            outline="#38BDF8",
            width=2,
            fill="#0284C7",
            stipple="gray25",
        )
        self._badge_bg_id = self.canvas.create_rectangle(
            event.x, event.y, event.x + 120, event.y + 24, fill="#0F172A", outline="#38BDF8"
        )
        self._badge_text_id = self.canvas.create_text(
            event.x + 60,
            event.y + 12,
            text="0 × 0 px",
            fill="#E0F2FE",
            font=("Consolas", 10, "bold"),
        )

    def _on_mouse_drag(self, event: tk.Event) -> None:
        if self._start_x is None or self._start_y is None or self._rect_id is None:
            return

        x1 = min(self._start_x, event.x)
        y1 = min(self._start_y, event.y)
        x2 = max(self._start_x, event.x)
        y2 = max(self._start_y, event.y)
        w = x2 - x1
        h = y2 - y1

        self.canvas.coords(self._rect_id, x1, y1, x2, y2)

        badge_x = x2 + 8 if (x2 + 150) < self._v_width else max(8, x1 - 145)
        badge_y = y2 + 8 if (y2 + 34) < self._v_height else max(8, y1 - 30)

        if self._badge_bg_id and self._badge_text_id:
            self.canvas.coords(
                self._badge_bg_id, badge_x, badge_y, badge_x + 136, badge_y + 24
            )
            self.canvas.coords(self._badge_text_id, badge_x + 68, badge_y + 12)
            self.canvas.itemconfig(self._badge_text_id, text=f"{w} × {h} px")

    def _on_mouse_up(self, event: tk.Event) -> None:
        if self._start_x is None or self._start_y is None:
            return

        x1 = min(self._start_x, event.x)
        y1 = min(self._start_y, event.y)
        x2 = max(self._start_x, event.x)
        y2 = max(self._start_y, event.y)

        width = x2 - x1
        height = y2 - y1

        if width < 5 or height < 5:
            # Ignora cliques acidentais muito pequenos
            self._start_x = None
            self._start_y = None
            if self._rect_id:
                self.canvas.delete(self._rect_id)
            if self._badge_bg_id:
                self.canvas.delete(self._badge_bg_id)
            if self._badge_text_id:
                self.canvas.delete(self._badge_text_id)
            return

        region = CaptureRegion(
            x=self._v_left + x1,
            y=self._v_top + y1,
            width=width,
            height=height,
        )
        self._close()
        self._on_confirm(region)

    def _cancel(self, _event: Optional[tk.Event] = None) -> None:
        self._close()
        self._on_cancel()

    def _close(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
