import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from typing import Optional

import customtkinter as ctk
from PIL import Image

from config_manager import CaptureRegion


class CaptureFlashOverlay(ctk.CTkToplevel):
    """
    Exibe um flash rápido com borda destacada exatamente sobre a região capturada
    para confirmar visualmente que o print foi tirado.
    """

    def __init__(
        self, master: ctk.CTk, region: CaptureRegion, duration_ms: int = 260
    ) -> None:
        super().__init__(master)
        self.overrideredirect(True)
        self.geometry(f"{region.width}x{region.height}+{region.x}+{region.y}")
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.38)
        self.configure(fg_color="#38BDF8")

        canvas = tk.Canvas(
            self,
            width=region.width,
            height=region.height,
            bg="#0284C7",
            highlightthickness=3,
            highlightbackground="#7DD3FC",
        )
        canvas.pack(fill="both", expand=True)

        # Não chama focus_force() para não tirar o foco da janela onde o usuário vai colar
        self.after(duration_ms, self._safe_destroy)

    def _safe_destroy(self) -> None:
        try:
            self.destroy()
        except tk.TclError:
            pass


class CaptureToastNotification(ctk.CTkToplevel):
    """
    Notificação flutuante no canto inferior direito mostrando a miniatura
    da captura e o status de salvamento/Ctrl+C, sem roubar o foco do teclado.
    """

    def __init__(
        self,
        master: ctk.CTk,
        profile_name: str,
        image: Image.Image,
        saved_path: Optional[str],
        copied_to_clipboard: bool,
        clipboard_warning: Optional[str] = None,
        duration_ms: int = 4200,
    ) -> None:
        super().__init__(master)
        self._saved_path = saved_path
        self._after_id: Optional[str] = None

        width = 360
        height = 116
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        pos_x = max(16, screen_w - width - 24)
        pos_y = max(16, screen_h - height - 64)

        self.overrideredirect(True)
        self.geometry(f"{width}x{height}+{pos_x}+{pos_y}")
        self.attributes("-topmost", True)
        self.configure(fg_color="#0F172A")

        if clipboard_warning:
            border_color = "#FBBF24" if saved_path else "#F87171"
        elif copied_to_clipboard or saved_path:
            border_color = "#38BDF8"
        else:
            border_color = "#F87171"

        card = ctk.CTkFrame(
            self,
            corner_radius=12,
            fg_color="#0F172A",
            border_width=2,
            border_color=border_color,
        )
        card.pack(fill="both", expand=True)

        # Miniatura da imagem capturada
        thumb = image.copy()
        thumb.thumbnail((112, 76))
        self._thumb_ctk = ctk.CTkImage(
            light_image=thumb, dark_image=thumb, size=thumb.size
        )

        thumb_holder = ctk.CTkLabel(
            card,
            text="",
            image=self._thumb_ctk,
            width=116,
            height=80,
            fg_color="#1E293B",
            corner_radius=8,
        )
        thumb_holder.pack(side="left", padx=(12, 10), pady=14)

        # Informações da captura
        info_col = ctk.CTkFrame(card, fg_color="transparent")
        info_col.pack(side="left", fill="both", expand=True, padx=(0, 10), pady=10)

        top_row = ctk.CTkFrame(info_col, fg_color="transparent")
        top_row.pack(fill="x")

        ctk.CTkLabel(
            top_row,
            text=f"Print capturado • {profile_name}",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#F8FAFC",
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        close_btn = ctk.CTkButton(
            top_row,
            text="✕",
            width=22,
            height=22,
            corner_radius=6,
            fg_color="transparent",
            hover_color="#1E293B",
            text_color="#94A3B8",
            command=self.close_toast,
        )
        close_btn.pack(side="right")

        if copied_to_clipboard and saved_path:
            badge_text = "✓ Salvo na pasta e no Ctrl+C"
            badge_color = "#34D399"
        elif copied_to_clipboard:
            badge_text = "✓ Salvo no Ctrl+C (sem arquivo)"
            badge_color = "#34D399"
        elif clipboard_warning and saved_path:
            badge_text = f"⚠ Salvo na pasta | Falha Ctrl+C: {clipboard_warning}"
            badge_color = "#FBBF24"
        elif clipboard_warning:
            badge_text = f"✕ Falha no Ctrl+C: {clipboard_warning}"
            badge_color = "#F87171"
        elif saved_path:
            badge_text = "✓ Arquivo PNG salvo na pasta"
            badge_color = "#38BDF8"
        else:
            badge_text = "⚠ Nenhum destino configurado"
            badge_color = "#FBBF24"

        ctk.CTkLabel(
            info_col,
            text=badge_text,
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=badge_color,
            anchor="w",
            wraplength=205,
            justify="left",
        ).pack(fill="x", pady=(3, 4))

        bottom_row = ctk.CTkFrame(info_col, fg_color="transparent")
        bottom_row.pack(fill="x", side="bottom")

        if saved_path:
            file_name = Path(saved_path).name
            ctk.CTkLabel(
                bottom_row,
                text=file_name,
                font=ctk.CTkFont(size=10),
                text_color="#94A3B8",
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

            ctk.CTkButton(
                bottom_row,
                text="Abrir pasta",
                width=72,
                height=22,
                font=ctk.CTkFont(size=10),
                fg_color="#1E293B",
                hover_color="#334155",
                command=self._open_folder,
            ).pack(side="right")
        else:
            ctk.CTkLabel(
                bottom_row,
                text="Somente na área de transferência",
                font=ctk.CTkFont(size=10),
                text_color="#94A3B8",
                anchor="w",
            ).pack(side="left", fill="x", expand=True)

        self._after_id = self.after(duration_ms, self.close_toast)

    def _open_folder(self) -> None:
        if not self._saved_path:
            return
        folder = str(Path(self._saved_path).parent)
        try:
            if sys.platform == "win32":
                os.startfile(folder)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except OSError:
            pass
        self.close_toast()

    def close_toast(self) -> None:
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        try:
            self.destroy()
        except tk.TclError:
            pass
