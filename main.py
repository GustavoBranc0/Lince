import ctypes
import os
import subprocess
import sys
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, List, Optional, Tuple

import customtkinter as ctk
from PIL import Image

from capture_engine import BatchClipboardQueue, CaptureError, ScreenCapturer
from config_manager import CaptureProfile, CaptureRegion, ConfigManager
from hotkey_manager import (
    GlobalHotkeyManager,
    HotkeyConflictError,
    HotkeyValidationError,
    get_hotkey_warning,
    validate_hotkey_choice,
)
from overlay_selector import AreaSelectorOverlay
from toast_notification import CaptureFlashOverlay, CaptureToastNotification
from tray_manager import (
    ProfileSnapshot,
    SystemTrayManager,
    create_tray_icon_image,
    find_logo_path,
    is_tray_available,
    load_header_logo_image,
    save_app_ico,
)

# ---------------------------------------------------------------------------
# Design System — Paleta neutra escura harmonizada com a logo do Lince
# ---------------------------------------------------------------------------
BG_CANVAS = "#090E16"
BG_SURFACE = "#0E1622"
BG_CARD = "#111B29"
BG_CARD_HOVER = "#152132"
BG_ELEVATED = "#182436"
BG_INPUT = "#0C131E"

BORDER_SUBTLE = "#1E2B3E"
BORDER_DEFAULT = "#28394F"

TEXT_PRIMARY = "#F1F5F9"
TEXT_SECONDARY = "#94A3B8"
TEXT_MUTED = "#64748B"

ACCENT = "#3B6B8C"
ACCENT_HOVER = "#4A80A5"
ACCENT_ICE = "#8FB4D1"

SUCCESS = "#34D399"
SUCCESS_BG = "#0D2A24"
SUCCESS_BTN = "#0F766E"
SUCCESS_BTN_HOVER = "#0D9488"

WARNING = "#FBBF24"
DANGER = "#F87171"
DANGER_HOVER_BG = "#3B181C"


def enable_dpi_awareness() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def set_windows_app_id(app_id: str = "Lince.ScreenCapture.App") -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
        except Exception:
            pass


def apply_window_ico(window: tk.Misc, ico_path: Optional[Path]) -> None:
    if sys.platform != "win32" or ico_path is None or not ico_path.exists():
        return
    path_str = str(ico_path)

    def _set() -> None:
        try:
            if window.winfo_exists():
                window.iconbitmap(path_str)  # type: ignore[attr-defined]
        except Exception:
            pass

    _set()
    window.after(250, _set)


def open_folder_in_explorer(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class HotkeyRecorderDialog(ctk.CTkToplevel):
    """Modal limpo para gravar ou digitar qualquer atalho global."""

    def __init__(
        self,
        master: ctk.CTk,
        profile: CaptureProfile,
        existing_profiles: List[Tuple[str, str, str]],
        hotkey_manager: GlobalHotkeyManager,
        on_save: Callable[[str], None],
        ico_path: Optional[Path] = None,
    ) -> None:
        super().__init__(master)
        self._profile = profile
        self._existing_profiles = existing_profiles
        self._hotkey_manager = hotkey_manager
        self._on_save = on_save
        self._is_closing = False

        self.title(f"Atalho — {profile.name}")
        self.geometry("460x340")
        self.resizable(False, False)
        self.configure(fg_color=BG_CANVAS)
        self.transient(master)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        apply_window_ico(self, ico_path)

        card = ctk.CTkFrame(
            self,
            corner_radius=14,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(
            card,
            text="Definir atalho global",
            font=ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(pady=(18, 4))

        ctk.CTkLabel(
            card,
            text=f"Pressione a combinação desejada para '{profile.name}'.",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
        ).pack(pady=(0, 14))

        self.combo_var = tk.StringVar(value=profile.hotkey)
        self.combo_entry = ctk.CTkEntry(
            card,
            textvariable=self.combo_var,
            font=ctk.CTkFont(family="Consolas", size=18, weight="bold"),
            justify="center",
            height=48,
            corner_radius=10,
            fg_color=BG_INPUT,
            border_color=BORDER_DEFAULT,
            text_color=ACCENT_ICE,
            state="readonly",
            placeholder_text="Aguardando tecla...",
        )
        self.combo_entry.pack(fill="x", padx=24, pady=(0, 10))

        self.manual_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            card,
            text="Digitar manualmente (ex.: Win+Shift+S, NumPlus, VK_B3)",
            variable=self.manual_var,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_DEFAULT,
            text_color=TEXT_SECONDARY,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._toggle_manual_mode,
        ).pack(pady=(0, 8))

        self.feedback_label = ctk.CTkLabel(
            card,
            text=get_hotkey_warning(profile.hotkey),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=WARNING,
            wraplength=396,
            height=34,
        )
        self.feedback_label.pack(fill="x", padx=22, pady=(0, 6))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.pack(fill="x", padx=24, pady=(4, 16))

        ctk.CTkButton(
            btn_row,
            text="Limpar",
            width=80,
            height=34,
            corner_radius=8,
            fg_color="transparent",
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_DEFAULT,
            text_color=TEXT_SECONDARY,
            command=self._clear_hotkey,
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="Salvar atalho",
            width=126,
            height=34,
            corner_radius=8,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._confirm,
        ).pack(side="right")

        ctk.CTkButton(
            btn_row,
            text="Cancelar",
            width=90,
            height=34,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._on_close,
        ).pack(side="right", padx=(0, 8))

        self._hotkey_manager.pause()
        self._hotkey_manager.set_recorder_callback(self._on_hook_record)
        self.after(50, self._safe_focus)

    def _safe_focus(self) -> None:
        if self.winfo_exists():
            self.focus_force()

    def _toggle_manual_mode(self) -> None:
        if self.manual_var.get():
            self._hotkey_manager.set_recorder_callback(None)
            self._hotkey_manager.pause()
            self.combo_entry.configure(state="normal")
            self.combo_entry.focus_set()
            self.combo_entry.icursor("end")
            self.feedback_label.configure(
                text="Modo digitação ativo — escreva o atalho e clique em Salvar.",
                text_color=TEXT_SECONDARY,
            )
        else:
            self.combo_entry.configure(state="readonly")
            self.focus_force()
            self._hotkey_manager.pause()
            self._hotkey_manager.set_recorder_callback(self._on_hook_record)
            self._show_warning_for(self.combo_var.get())

    def _on_hook_record(self, combo_str: str) -> None:
        if self._is_closing:
            return
        self.after(0, lambda c=combo_str: self._apply_recorded_combo(c))

    def _apply_recorded_combo(self, combo_str: str) -> None:
        if self._is_closing or not self.winfo_exists() or self.manual_var.get():
            return
        self.combo_var.set(combo_str)
        self._show_warning_for(combo_str)

    def _show_warning_for(self, combo_str: str) -> None:
        warning = get_hotkey_warning(combo_str)
        self.feedback_label.configure(text=warning or "", text_color=WARNING)

    def _clear_hotkey(self) -> None:
        self.combo_var.set("")
        self.feedback_label.configure(text="")

    def _confirm(self) -> None:
        raw_value = self.combo_var.get().strip()
        try:
            validated = validate_hotkey_choice(
                raw_value, self._profile.id, self._existing_profiles
            )
        except (HotkeyValidationError, HotkeyConflictError) as exc:
            self.feedback_label.configure(text=str(exc), text_color=DANGER)
            return

        self._release_hook_and_destroy()
        self._on_save(validated)

    def _release_hook_and_destroy(self) -> None:
        self._is_closing = True
        self._hotkey_manager.set_recorder_callback(None)
        self._hotkey_manager.resume()
        try:
            self.grab_release()
        except tk.TclError:
            pass
        if self.winfo_exists():
            self.destroy()

    def _on_close(self) -> None:
        self._release_hook_and_destroy()


class SettingsDialog(ctk.CTkToplevel):
    """Modal de configurações com rodapé fixo e seções sem cortes."""

    def __init__(
        self,
        master: ctk.CTk,
        output_dir: str,
        save_to_disk: bool,
        copy_to_clipboard: bool,
        hide_during_selection: bool,
        minimize_to_tray: bool,
        tray_available: bool,
        config_path: Path,
        on_save: Callable[[str, bool, bool, bool, bool], Tuple[bool, str]],
        ico_path: Optional[Path] = None,
    ) -> None:
        super().__init__(master)
        self._config_path = config_path
        self._tray_available = tray_available
        self._on_save = on_save
        self._dialog_logo_ctk: Optional[ctk.CTkImage] = None

        self.title("Configurações — Lince")
        self.geometry("560x590")
        self.minsize(540, 580)
        self.resizable(False, False)
        self.configure(fg_color=BG_CANVAS)
        self.transient(master)
        self.grab_set()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        apply_window_ico(self, ico_path)

        self.save_to_disk_var = tk.BooleanVar(value=save_to_disk)
        self.clipboard_var = tk.BooleanVar(value=copy_to_clipboard)
        self.hide_select_var = tk.BooleanVar(value=hide_during_selection)
        self.minimize_tray_var = tk.BooleanVar(value=minimize_to_tray)
        self.output_dir_var = tk.StringVar(value=output_dir)

        self._build_ui()
        self._update_output_dir_controls()

        self.bind("<Escape>", lambda _e: self._on_close())
        self.after(50, self._safe_focus)

    def _safe_focus(self) -> None:
        if self.winfo_exists():
            self.focus_force()

    def _section_card(self, parent: ctk.CTkFrame, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(
            parent,
            corner_radius=12,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(
            card,
            text=title.upper(),
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=ACCENT_ICE,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(12, 8))
        return card

    def _build_ui(self) -> None:
        footer_bar = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=0, height=64)
        footer_bar.pack(side="bottom", fill="x")
        footer_bar.pack_propagate(False)

        ctk.CTkFrame(self, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(
            side="bottom", fill="x"
        )

        btn_row = ctk.CTkFrame(footer_bar, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=14)

        self.warning_label = ctk.CTkLabel(
            btn_row,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=WARNING,
            anchor="w",
            wraplength=260,
        )
        self.warning_label.pack(side="left", fill="x", expand=True, padx=(0, 10))

        ctk.CTkButton(
            btn_row,
            text="Salvar alterações",
            width=140,
            height=36,
            corner_radius=8,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._save,
        ).pack(side="right")

        ctk.CTkButton(
            btn_row,
            text="Cancelar",
            width=96,
            height=36,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._on_close,
        ).pack(side="right", padx=(0, 8))

        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=20, pady=(16, 12))

        title_row = ctk.CTkFrame(container, fg_color="transparent")
        title_row.pack(fill="x", pady=(0, 14))

        try:
            logo_pil = load_header_logo_image(size=28)
            self._dialog_logo_ctk = ctk.CTkImage(
                light_image=logo_pil, dark_image=logo_pil, size=(28, 28)
            )
            ctk.CTkLabel(
                title_row, image=self._dialog_logo_ctk, text=""
            ).pack(side="left", padx=(0, 10))
        except Exception:
            pass

        title_col = ctk.CTkFrame(title_row, fg_color="transparent")
        title_col.pack(side="left")
        ctk.CTkLabel(
            title_col,
            text="Configurações",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_col,
            text="Preferências de destino e comportamento do Lince",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).pack(anchor="w")

        dest_card = self._section_card(container, "Destino das capturas")

        ctk.CTkCheckBox(
            dest_card,
            text="Salvar imagens em pasta (PNG)",
            variable=self.save_to_disk_var,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_DEFAULT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=lambda: self._on_destination_toggled("save_to_disk"),
        ).pack(anchor="w", padx=16, pady=(0, 8))

        dir_row = ctk.CTkFrame(dest_card, fg_color="transparent")
        dir_row.pack(fill="x", padx=16, pady=(0, 12))

        self.output_dir_label = ctk.CTkLabel(
            dir_row,
            text="Pasta",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
        )
        self.output_dir_label.pack(side="left", padx=(0, 8))

        self.output_dir_entry = ctk.CTkEntry(
            dir_row,
            textvariable=self.output_dir_var,
            state="readonly",
            height=32,
            corner_radius=8,
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
        )
        self.output_dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.choose_dir_btn = ctk.CTkButton(
            dir_row,
            text="Alterar",
            width=74,
            height=32,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            border_width=1,
            border_color=BORDER_DEFAULT,
            command=self._choose_output_dir,
        )
        self.choose_dir_btn.pack(side="left", padx=(0, 6))

        self.open_dir_btn = ctk.CTkButton(
            dir_row,
            text="Abrir",
            width=60,
            height=32,
            corner_radius=8,
            fg_color="transparent",
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_SECONDARY,
            command=self._open_output_dir,
        )
        self.open_dir_btn.pack(side="left")

        ctk.CTkCheckBox(
            dest_card,
            text="Copiar automaticamente para a área de transferência (Ctrl+V)",
            variable=self.clipboard_var,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_DEFAULT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=lambda: self._on_destination_toggled("copy_to_clipboard"),
        ).pack(anchor="w", padx=16, pady=(0, 14))

        behavior_card = self._section_card(container, "Comportamento")

        ctk.CTkCheckBox(
            behavior_card,
            text="Ocultar janela principal durante a seleção de área",
            variable=self.hide_select_var,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_DEFAULT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        ).pack(anchor="w", padx=16, pady=(0, 10))

        ctk.CTkCheckBox(
            behavior_card,
            text="Minimizar e fechar (X) para a bandeja do sistema",
            variable=self.minimize_tray_var,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            border_color=BORDER_DEFAULT,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            state="normal" if self._tray_available else "disabled",
        ).pack(
            anchor="w",
            padx=16,
            pady=(0, 6 if not self._tray_available else 14),
        )

        if not self._tray_available:
            ctk.CTkLabel(
                behavior_card,
                text="Instale 'pystray' (pip install pystray) para habilitar a bandeja.",
                font=ctk.CTkFont(family="Segoe UI", size=11),
                text_color=WARNING,
                anchor="w",
            ).pack(fill="x", padx=40, pady=(0, 12))

        cfg_card = self._section_card(container, "Arquivo de configuração")

        cfg_row = ctk.CTkFrame(cfg_card, fg_color="transparent")
        cfg_row.pack(fill="x", padx=16, pady=(0, 14))

        cfg_path_var = tk.StringVar(value=str(self._config_path))
        ctk.CTkEntry(
            cfg_row,
            textvariable=cfg_path_var,
            state="readonly",
            height=32,
            corner_radius=8,
            fg_color=BG_INPUT,
            border_color=BORDER_SUBTLE,
            font=ctk.CTkFont(family="Consolas", size=11),
            text_color=TEXT_SECONDARY,
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            cfg_row,
            text="Abrir pasta",
            width=92,
            height=32,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            border_width=1,
            border_color=BORDER_DEFAULT,
            text_color=TEXT_PRIMARY,
            command=self._open_config_dir,
        ).pack(side="left")

    def _on_destination_toggled(self, changed_option: str) -> None:
        if not self.save_to_disk_var.get() and not self.clipboard_var.get():
            if changed_option == "save_to_disk":
                self.save_to_disk_var.set(True)
            else:
                self.clipboard_var.set(True)
            self.warning_label.configure(
                text="Mantenha pelo menos um destino ativo.",
                text_color=WARNING,
            )
        else:
            self.warning_label.configure(text="")
        self._update_output_dir_controls()

    def _update_output_dir_controls(self) -> None:
        enabled = self.save_to_disk_var.get()
        btn_state = "normal" if enabled else "disabled"
        text_color = TEXT_PRIMARY if enabled else TEXT_MUTED

        self.output_dir_label.configure(text_color=text_color)
        self.output_dir_entry.configure(text_color=text_color)
        self.choose_dir_btn.configure(state=btn_state)
        self.open_dir_btn.configure(state=btn_state)

    def _choose_output_dir(self) -> None:
        current = Path(self.output_dir_var.get())
        initial_dir = str(current) if current.exists() else str(Path.home())
        selected = filedialog.askdirectory(
            parent=self,
            title="Selecione a pasta para salvar as capturas",
            initialdir=initial_dir,
        )
        if selected:
            self.output_dir_var.set(selected)
            self.warning_label.configure(text="")

    def _open_output_dir(self) -> None:
        if not self.save_to_disk_var.get():
            return
        try:
            open_folder_in_explorer(Path(self.output_dir_var.get()))
        except OSError as exc:
            messagebox.showerror(
                "Erro", f"Não foi possível abrir a pasta:\n{exc}", parent=self
            )

    def _open_config_dir(self) -> None:
        try:
            open_folder_in_explorer(self._config_path.parent)
        except OSError as exc:
            messagebox.showerror(
                "Erro", f"Não foi possível abrir a pasta:\n{exc}", parent=self
            )

    def _save(self) -> None:
        save_disk = self.save_to_disk_var.get()
        copy_clip = self.clipboard_var.get()
        hide_select = self.hide_select_var.get()
        minimize_tray = self.minimize_tray_var.get()
        output_dir = self.output_dir_var.get().strip()

        if not save_disk and not copy_clip:
            self.warning_label.configure(
                text="Mantenha pelo menos um destino ativo.",
                text_color=WARNING,
            )
            return

        if save_disk and not output_dir:
            self.warning_label.configure(
                text="Selecione uma pasta de saída válida.",
                text_color=WARNING,
            )
            return

        ok, error_msg = self._on_save(
            output_dir, save_disk, copy_clip, hide_select, minimize_tray
        )
        if not ok:
            self.warning_label.configure(text=error_msg, text_color=DANGER)
            return

        self._on_close()

    def _on_close(self) -> None:
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class ProfileCard(ctk.CTkFrame):
    """Card minimalista com alça de arrastar (⠿), status, título, chip de atalho e ações."""

    def __init__(
        self,
        master: ctk.CTkBaseClass,
        profile: CaptureProfile,
        can_delete: bool,
        on_select_area: Callable[[str], None],
        on_edit_hotkey: Callable[[str], None],
        on_capture_now: Callable[[str], None],
        on_toggle_enabled: Callable[[str, bool], None],
        on_rename: Callable[[str, str], None],
        on_delete: Callable[[str], None],
        on_drag_start: Callable[[str, int], None],
        on_drag_motion: Callable[[str, int], None],
        on_drag_end: Callable[[str], None],
    ) -> None:
        super().__init__(
            master,
            corner_radius=12,
            fg_color=BG_CARD,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        self.profile = profile
        has_region = bool(profile.region is not None and profile.region.is_valid())

        top_row = ctk.CTkFrame(self, fg_color="transparent")
        top_row.pack(fill="x", padx=12, pady=(12, 4))

        self.drag_handle = ctk.CTkLabel(
            top_row,
            text="⠿",
            font=ctk.CTkFont(family="Segoe UI", size=14),
            text_color=TEXT_MUTED,
            width=20,
            cursor="fleur",
        )
        self.drag_handle.pack(side="left", padx=(0, 4))
        self.drag_handle.bind(
            "<ButtonPress-1>",
            lambda e: on_drag_start(profile.id, e.y_root),
        )
        self.drag_handle.bind(
            "<B1-Motion>",
            lambda e: on_drag_motion(profile.id, e.y_root),
        )
        self.drag_handle.bind(
            "<ButtonRelease-1>",
            lambda _e: on_drag_end(profile.id),
        )

        dot_color = (
            TEXT_MUTED if not profile.enabled else (SUCCESS if has_region else WARNING)
        )
        ctk.CTkLabel(
            top_row,
            text="●",
            font=ctk.CTkFont(size=10),
            text_color=dot_color,
            width=14,
        ).pack(side="left", padx=(0, 6))

        self.name_var = tk.StringVar(value=profile.name)
        self.name_entry = ctk.CTkEntry(
            top_row,
            textvariable=self.name_var,
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            fg_color="transparent",
            border_width=0,
            text_color=TEXT_PRIMARY if profile.enabled else TEXT_SECONDARY,
            width=300,
            height=28,
        )
        self.name_entry.pack(side="left")
        self.name_entry.bind(
            "<FocusOut>", lambda _e: on_rename(profile.id, self.name_var.get())
        )
        self.name_entry.bind(
            "<Return>", lambda _e: on_rename(profile.id, self.name_var.get())
        )

        if can_delete:
            ctk.CTkButton(
                top_row,
                text="✕",
                width=28,
                height=26,
                corner_radius=6,
                fg_color="transparent",
                hover_color=DANGER_HOVER_BG,
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(size=12),
                command=lambda: on_delete(profile.id),
            ).pack(side="right", padx=(6, 0))

        self.enabled_var = tk.BooleanVar(value=profile.enabled)
        ctk.CTkSwitch(
            top_row,
            text="",
            width=40,
            switch_width=36,
            switch_height=18,
            variable=self.enabled_var,
            progress_color=ACCENT,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_ICE,
            command=lambda: on_toggle_enabled(profile.id, self.enabled_var.get()),
        ).pack(side="right", padx=(8, 0))

        bottom_row = ctk.CTkFrame(self, fg_color="transparent")
        bottom_row.pack(fill="x", padx=16, pady=(2, 14))

        meta_col = ctk.CTkFrame(bottom_row, fg_color="transparent")
        meta_col.pack(side="left", fill="x", expand=True)

        hotkey_text = profile.hotkey if profile.hotkey else "Sem atalho"
        hotkey_chip = ctk.CTkFrame(
            meta_col,
            corner_radius=6,
            fg_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        hotkey_chip.pack(side="left", padx=(24, 10))

        ctk.CTkLabel(
            hotkey_chip,
            text=hotkey_text,
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color=ACCENT_ICE if profile.hotkey else TEXT_MUTED,
        ).pack(padx=9, pady=3)

        region_text = (
            profile.region.format_label()
            if has_region and profile.region
            else "Área não definida"
        )
        ctk.CTkLabel(
            meta_col,
            text=region_text,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY if has_region else WARNING,
            anchor="w",
        ).pack(side="left")

        actions = ctk.CTkFrame(bottom_row, fg_color="transparent")
        actions.pack(side="right")

        ctk.CTkButton(
            actions,
            text="Área",
            width=68,
            height=30,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            border_width=1,
            border_color=BORDER_DEFAULT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=lambda: on_select_area(profile.id),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            actions,
            text="Atalho",
            width=72,
            height=30,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            border_width=1,
            border_color=BORDER_DEFAULT,
            text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            command=lambda: on_edit_hotkey(profile.id),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="Capturar",
            width=86,
            height=30,
            corner_radius=8,
            fg_color=SUCCESS_BTN if has_region else ACCENT,
            hover_color=SUCCESS_BTN_HOVER if has_region else ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: on_capture_now(profile.id),
        ).pack(side="left")

    def set_dragging(self, active: bool) -> None:
        if active:
            self.configure(border_color=ACCENT, fg_color=BG_CARD_HOVER)
            self.drag_handle.configure(text_color=ACCENT_ICE)
        else:
            self.configure(border_color=BORDER_SUBTLE, fg_color=BG_CARD)
            self.drag_handle.configure(text_color=TEXT_MUTED)


class LinceApp(ctk.CTk):
    """Janela principal do Lince com layout limpo em camadas (Header / Toolbar / Lista / Footer)."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title("Lince")
        self.geometry("760x580")
        self.minsize(680, 480)
        self.configure(fg_color=BG_CANVAS)

        self.config_manager = ConfigManager()
        self.app_config, load_warning = self.config_manager.load()
        self._ico_path: Optional[Path] = None
        self._window_icon_photo: Optional[object] = None
        self._header_logo_ctk: Optional[ctk.CTkImage] = None
        self._apply_window_icon()

        self._batch_queue = BatchClipboardQueue()
        self._batch_mode_var = tk.BooleanVar(
            value=bool(getattr(self.app_config, "batch_mode", False))
        )

        self._profile_cards: List[ProfileCard] = []
        self._dragging_profile_id: Optional[str] = None
        self._drag_changed = False

        self.hotkey_manager = GlobalHotkeyManager(
            on_trigger=lambda pid: self.after(0, lambda p=pid: self._execute_capture(p)),
            on_paste_detected=lambda: self.after(350, self._reset_batch_after_paste),
        )

        self.tray_manager = SystemTrayManager(
            on_show=lambda: self.after(0, self._restore_from_tray),
            on_open_settings=lambda: self.after(0, self._open_settings_from_tray),
            on_capture_profile=lambda pid: self.after(
                0, lambda p=pid: self._execute_capture(p)
            ),
            on_exit=lambda: self.after(0, self._quit_app),
            app_name="Lince",
        )
        self.tray_manager.update_profiles(self._build_tray_snapshot())
        self._tray_active = self.tray_manager.start()

        self._preview_ctk_image: Optional[ctk.CTkImage] = None
        self._last_saved_path: Optional[str] = None
        self._active_toast: Optional[CaptureToastNotification] = None
        self._settings_dialog: Optional[SettingsDialog] = None
        self._is_selecting_area = False
        self._is_exiting = False
        self._tray_hint_shown = False

        self._build_ui()
        self._refresh_profiles_ui()
        hotkey_warnings = self._sync_global_hotkeys()

        if load_warning:
            self._set_status(load_warning, level="warning")
        elif hotkey_warnings:
            self._set_status(" | ".join(hotkey_warnings), level="warning")
        elif find_logo_path() is None:
            self._set_status(
                "Salve a logo oficial como 'lince_logo.jpeg' na pasta do app.",
                level="warning",
            )
        elif not self._tray_active and not is_tray_available():
            self._set_status(
                "Instale 'pystray' (pip install pystray) para ativar a bandeja do sistema.",
                level="warning",
            )
        elif self._batch_mode_var.get():
            self._set_status(
                "Modo Lote ativo: as capturas respeitarão a ordem dos cards ao colar com Ctrl+V.",
                level="info",
            )
        else:
            self._set_status(
                "Pronto. Arraste pela alça ⠿ para reordenar seus perfis.",
                level="info",
            )

        self.protocol("WM_DELETE_WINDOW", self._on_window_close_button)
        self.bind("<Unmap>", self._on_window_unmap)

    def _apply_window_icon(self) -> None:
        try:
            if sys.platform == "win32":
                ico_path = self.config_manager.config_path.parent / "lince.ico"
                save_app_ico(ico_path)
                if ico_path.exists():
                    self._ico_path = ico_path
                    apply_window_ico(self, ico_path)
            else:
                from PIL import ImageTk

                self._window_icon_photo = ImageTk.PhotoImage(
                    create_tray_icon_image(128)
                )
                self.iconphoto(True, self._window_icon_photo)
        except Exception:
            pass

    def _build_tray_snapshot(self) -> List[ProfileSnapshot]:
        return [
            (
                p.id,
                p.name,
                p.hotkey,
                bool(p.region is not None and p.region.is_valid()),
            )
            for p in self.app_config.profiles
        ]

    def _sync_tray_menu(self) -> None:
        self.tray_manager.update_profiles(self._build_tray_snapshot())

    def _build_ui(self) -> None:
        header = ctk.CTkFrame(self, corner_radius=0, fg_color=BG_SURFACE, height=72)
        header.pack(fill="x")
        header.pack_propagate(False)

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.pack(side="left", padx=20)

        try:
            logo_pil = load_header_logo_image(size=38)
            self._header_logo_ctk = ctk.CTkImage(
                light_image=logo_pil, dark_image=logo_pil, size=(38, 38)
            )
            ctk.CTkLabel(
                brand, image=self._header_logo_ctk, text=""
            ).pack(side="left", padx=(0, 12))
        except Exception:
            pass

        title_col = ctk.CTkFrame(brand, fg_color="transparent")
        title_col.pack(side="left")

        ctk.CTkLabel(
            title_col,
            text="Lince",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_col,
            text="Captura precisa com atalhos globais",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=TEXT_SECONDARY,
        ).pack(anchor="w")

        header_actions = ctk.CTkFrame(header, fg_color="transparent")
        header_actions.pack(side="right", padx=20)

        ctk.CTkButton(
            header_actions,
            text="+  Novo perfil",
            width=120,
            height=34,
            corner_radius=8,
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._add_profile,
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            header_actions,
            text="⚙",
            width=36,
            height=34,
            corner_radius=8,
            fg_color=BG_ELEVATED,
            hover_color=BG_CARD_HOVER,
            border_width=1,
            border_color=BORDER_SUBTLE,
            font=ctk.CTkFont(size=15),
            text_color=TEXT_SECONDARY,
            command=self._open_settings_dialog,
        ).pack(side="left")

        ctk.CTkFrame(self, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(
            fill="x"
        )

        toolbar = ctk.CTkFrame(self, corner_radius=0, fg_color=BG_CANVAS, height=48)
        toolbar.pack(fill="x", padx=20, pady=(10, 4))

        ctk.CTkSwitch(
            toolbar,
            text="Modo Lote  (Ctrl+V cola todas juntas na ordem acima e reseta)",
            variable=self._batch_mode_var,
            switch_width=38,
            switch_height=18,
            progress_color=ACCENT,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_ICE,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=TEXT_SECONDARY,
            command=self._on_batch_mode_toggled,
        ).pack(side="left")

        right_batch = ctk.CTkFrame(toolbar, fg_color="transparent")
        right_batch.pack(side="right")

        self.batch_badge = ctk.CTkLabel(
            right_batch,
            text="0 na fila",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=TEXT_MUTED,
            fg_color=BG_SURFACE,
            corner_radius=6,
            width=78,
            height=24,
        )
        self.batch_badge.pack(side="left", padx=(0, 8))

        self.clear_batch_btn = ctk.CTkButton(
            right_batch,
            text="Limpar fila",
            width=82,
            height=26,
            corner_radius=6,
            fg_color="transparent",
            hover_color=BG_ELEVATED,
            border_width=1,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_MUTED,
            font=ctk.CTkFont(family="Segoe UI", size=11),
            state="disabled",
            command=self._clear_batch_queue,
        )
        self.clear_batch_btn.pack(side="left")

        self.profiles_scroll = ctk.CTkScrollableFrame(
            self,
            corner_radius=0,
            fg_color="transparent",
            scrollbar_button_color=BORDER_SUBTLE,
            scrollbar_button_hover_color=BORDER_DEFAULT,
        )
        self.profiles_scroll.pack(fill="both", expand=True, padx=14, pady=(4, 8))

        ctk.CTkFrame(self, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(
            fill="x"
        )

        footer = ctk.CTkFrame(self, corner_radius=0, fg_color=BG_SURFACE, height=68)
        footer.pack(fill="x")
        footer.pack_propagate(False)

        self.preview_label = ctk.CTkLabel(
            footer,
            text="Prévia",
            width=84,
            height=46,
            fg_color=BG_CANVAS,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=10),
            text_color=TEXT_MUTED,
        )
        self.preview_label.pack(side="left", padx=(20, 14), pady=11)

        self.status_label = ctk.CTkLabel(
            footer,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            justify="left",
            anchor="w",
            wraplength=590,
        )
        self.status_label.pack(side="left", fill="both", expand=True, padx=(0, 20))

    # --- Drag & Drop dos cards ---
    def _find_card_index(self, profile_id: str) -> int:
        for i, card in enumerate(self._profile_cards):
            if card.profile.id == profile_id:
                return i
        return -1

    def _on_card_drag_start(self, profile_id: str, _y_root: int) -> None:
        if len(self._profile_cards) <= 1:
            return
        self._dragging_profile_id = profile_id
        self._drag_changed = False
        idx = self._find_card_index(profile_id)
        if idx >= 0:
            self._profile_cards[idx].set_dragging(True)

    def _on_card_drag_motion(self, profile_id: str, y_root: int) -> None:
        if self._dragging_profile_id != profile_id or len(self._profile_cards) <= 1:
            return

        current_idx = self._find_card_index(profile_id)
        if current_idx < 0:
            return

        target_idx = current_idx
        for i, card in enumerate(self._profile_cards):
            if not card.winfo_exists():
                continue
            top = card.winfo_rooty()
            mid = top + card.winfo_height() // 2
            if i < current_idx and y_root < mid:
                target_idx = i
                break
            if i > current_idx and y_root > mid:
                target_idx = i

        if target_idx == current_idx:
            return

        profile = self.app_config.profiles.pop(current_idx)
        self.app_config.profiles.insert(target_idx, profile)

        card = self._profile_cards.pop(current_idx)
        self._profile_cards.insert(target_idx, card)

        for c in self._profile_cards:
            c.pack_forget()
        for c in self._profile_cards:
            c.pack(fill="x", padx=6, pady=5)

        self._drag_changed = True

    def _on_card_drag_end(self, profile_id: str) -> None:
        if self._dragging_profile_id != profile_id:
            return
        idx = self._find_card_index(profile_id)
        if idx >= 0:
            self._profile_cards[idx].set_dragging(False)

        self._dragging_profile_id = None
        if self._drag_changed:
            self._drag_changed = False
            if self._persist_config():
                self._sync_tray_menu()
                if self._batch_mode_var.get() and self._batch_queue.count() > 0:
                    order_ids = [p.id for p in self.app_config.profiles]
                    self._batch_queue.reorder_by_profiles(order_ids)
                self._set_status("Ordem dos perfis atualizada.", level="success")

    # --- Modo Lote ---
    def _update_batch_badge(self) -> None:
        qtd = self._batch_queue.count()
        if qtd > 0:
            label = f"{qtd} captura" if qtd == 1 else f"{qtd} capturas"
            self.batch_badge.configure(
                text=label, text_color=SUCCESS, fg_color=SUCCESS_BG
            )
            self.clear_batch_btn.configure(
                state="normal", text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT
            )
        else:
            self.batch_badge.configure(
                text="0 na fila", text_color=TEXT_MUTED, fg_color=BG_SURFACE
            )
            self.clear_batch_btn.configure(
                state="disabled", text_color=TEXT_MUTED, border_color=BORDER_SUBTLE
            )

    def _on_batch_mode_toggled(self) -> None:
        enabled = bool(self._batch_mode_var.get())
        if hasattr(self.app_config, "batch_mode"):
            self.app_config.batch_mode = enabled
            self._persist_config()

        if enabled:
            self._set_status(
                "Modo Lote ativo: as capturas respeitarão a ordem dos cards ao colar com Ctrl+V.",
                level="info",
            )
        else:
            self._batch_queue.clear()
            self._update_batch_badge()
            self._set_status("Modo Lote desativado e fila limpa.", level="info")

    def _clear_batch_queue(self) -> None:
        self._batch_queue.clear_and_delete_temp()
        self._update_batch_badge()
        self._set_status("Fila do lote limpa.", level="info")

    def _reset_batch_after_paste(self) -> None:
        if not self._batch_mode_var.get() or self._batch_queue.count() == 0:
            return
        sent = self._batch_queue.count()
        self._batch_queue.clear()
        self._update_batch_badge()
        self._set_status(
            f"Ctrl+V detectado — {sent} arquivo(s) colados. Fila resetada para o próximo lote.",
            level="success",
        )

    def _set_status(self, message: str, level: str = "info") -> None:
        colors = {
            "info": TEXT_SECONDARY,
            "success": SUCCESS,
            "warning": WARNING,
            "error": DANGER,
        }
        self.status_label.configure(
            text=message, text_color=colors.get(level, TEXT_SECONDARY)
        )

    def _get_profile(self, profile_id: str) -> Optional[CaptureProfile]:
        for profile in self.app_config.profiles:
            if profile.id == profile_id:
                return profile
        return None

    def _refresh_profiles_ui(self) -> None:
        for widget in self.profiles_scroll.winfo_children():
            widget.destroy()
        self._profile_cards.clear()

        can_delete = len(self.app_config.profiles) > 1
        for profile in self.app_config.profiles:
            card = ProfileCard(
                self.profiles_scroll,
                profile=profile,
                can_delete=can_delete,
                on_select_area=self._start_area_selection,
                on_edit_hotkey=self._open_hotkey_dialog,
                on_capture_now=self._execute_capture,
                on_toggle_enabled=self._toggle_profile_enabled,
                on_rename=self._rename_profile,
                on_delete=self._delete_profile,
                on_drag_start=self._on_card_drag_start,
                on_drag_motion=self._on_card_drag_motion,
                on_drag_end=self._on_card_drag_end,
            )
            card.pack(fill="x", padx=6, pady=5)
            self._profile_cards.append(card)

    def _persist_config(self) -> bool:
        try:
            self.config_manager.save(self.app_config)
            return True
        except OSError as exc:
            self._set_status(
                f"Falha ao salvar {self.config_manager.config_path}: {exc}",
                level="error",
            )
            return False

    def _sync_global_hotkeys(self) -> List[str]:
        payload = [
            (p.id, p.name, p.hotkey, p.enabled) for p in self.app_config.profiles
        ]
        return self.hotkey_manager.register_profiles(payload)

    def _open_settings_dialog(self) -> None:
        if self._settings_dialog is not None and self._settings_dialog.winfo_exists():
            self._settings_dialog.lift()
            self._settings_dialog.focus_force()
            return

        def handle_save(
            output_dir: str,
            save_to_disk: bool,
            copy_to_clipboard: bool,
            hide_during_selection: bool,
            minimize_to_tray: bool,
        ) -> Tuple[bool, str]:
            prev = (
                self.app_config.output_dir,
                self.app_config.save_to_disk,
                self.app_config.copy_to_clipboard,
                self.app_config.hide_during_selection,
                self.app_config.minimize_to_tray,
            )
            self.app_config.output_dir = output_dir
            self.app_config.save_to_disk = save_to_disk
            self.app_config.copy_to_clipboard = copy_to_clipboard
            self.app_config.hide_during_selection = hide_during_selection
            self.app_config.minimize_to_tray = minimize_to_tray

            try:
                self.config_manager.save(self.app_config)
            except OSError as exc:
                (
                    self.app_config.output_dir,
                    self.app_config.save_to_disk,
                    self.app_config.copy_to_clipboard,
                    self.app_config.hide_during_selection,
                    self.app_config.minimize_to_tray,
                ) = prev
                return False, f"Falha ao salvar {self.config_manager.config_path}: {exc}"

            if save_to_disk and copy_to_clipboard:
                dest_summary = "salvar em pasta e copiar no Ctrl+C"
            elif save_to_disk:
                dest_summary = "somente salvar em pasta"
            else:
                dest_summary = "somente copiar no Ctrl+C"

            self._set_status(f"Configurações salvas — {dest_summary}.", level="success")
            return True, ""

        self._settings_dialog = SettingsDialog(
            self,
            output_dir=self.app_config.output_dir,
            save_to_disk=self.app_config.save_to_disk,
            copy_to_clipboard=self.app_config.copy_to_clipboard,
            hide_during_selection=self.app_config.hide_during_selection,
            minimize_to_tray=self.app_config.minimize_to_tray,
            tray_available=self._tray_active,
            config_path=self.config_manager.config_path,
            on_save=handle_save,
            ico_path=self._ico_path,
        )

    def _open_settings_from_tray(self) -> None:
        self._restore_from_tray()
        self.after(60, self._open_settings_dialog)

    def _restore_from_tray(self) -> None:
        if not self.winfo_exists() or self._is_exiting:
            return
        self.deiconify()
        self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(
            100,
            lambda: self.attributes("-topmost", False)
            if self.winfo_exists()
            else None,
        )
        self.focus_force()

    def _hide_to_tray(self, show_hint: bool = False) -> None:
        if self._settings_dialog is not None and self._settings_dialog.winfo_exists():
            self._settings_dialog.destroy()
            self._settings_dialog = None
        self.withdraw()
        if show_hint and not self._tray_hint_shown:
            self._tray_hint_shown = True
            self.tray_manager.notify(
                "Lince",
                "O app continua na bandeja do sistema. Seus atalhos globais seguem ativos.",
            )

    def _on_window_unmap(self, event: tk.Event) -> None:
        if (
            event.widget is not self
            or self._is_exiting
            or self._is_selecting_area
            or not self.app_config.minimize_to_tray
            or not self._tray_active
        ):
            return
        if self._settings_dialog is not None and self._settings_dialog.winfo_exists():
            return
        self.after(20, self._check_minimize_to_tray)

    def _check_minimize_to_tray(self) -> None:
        if (
            self.winfo_exists()
            and not self._is_exiting
            and not self._is_selecting_area
            and self.state() == "iconic"
        ):
            self._hide_to_tray(show_hint=False)

    def _on_window_close_button(self) -> None:
        if self.app_config.minimize_to_tray and self._tray_active:
            self._hide_to_tray(show_hint=True)
        else:
            self._quit_app()

    def _add_profile(self) -> None:
        idx = len(self.app_config.profiles) + 1
        new_profile = CaptureProfile(
            id=uuid.uuid4().hex[:8],
            name=f"Print {idx}",
            hotkey="",
            region=None,
            enabled=True,
        )
        self.app_config.profiles.append(new_profile)
        self._persist_config()
        self._refresh_profiles_ui()
        self._sync_tray_menu()
        self._set_status(
            f"Perfil '{new_profile.name}' criado. Defina a área e o atalho.",
            level="info",
        )

    def _delete_profile(self, profile_id: str) -> None:
        if len(self.app_config.profiles) <= 1:
            return
        profile = self._get_profile(profile_id)
        if not profile:
            return

        confirm = messagebox.askyesno(
            "Excluir perfil",
            f"Tem certeza que deseja excluir o perfil '{profile.name}'?\n\n"
            "A área e o atalho configurados serão perdidos.",
            parent=self,
        )
        if not confirm:
            return

        self.app_config.profiles = [
            p for p in self.app_config.profiles if p.id != profile_id
        ]
        self._persist_config()
        self._sync_global_hotkeys()
        self._refresh_profiles_ui()
        self._sync_tray_menu()
        self._set_status(f"Perfil '{profile.name}' removido.", level="info")

    def _rename_profile(self, profile_id: str, new_name: str) -> None:
        profile = self._get_profile(profile_id)
        cleaned = new_name.strip()
        if profile and cleaned and profile.name != cleaned:
            profile.name = cleaned
            self._persist_config()
            self._sync_global_hotkeys()
            self._sync_tray_menu()

    def _toggle_profile_enabled(self, profile_id: str, enabled: bool) -> None:
        profile = self._get_profile(profile_id)
        if not profile:
            return
        profile.enabled = enabled
        self._persist_config()
        warnings = self._sync_global_hotkeys()
        self._refresh_profiles_ui()
        self._sync_tray_menu()
        if warnings:
            self._set_status(" | ".join(warnings), level="warning")
        else:
            state = "ativado" if enabled else "pausado"
            self._set_status(f"Perfil '{profile.name}' {state}.", level="info")

    def _start_area_selection(self, profile_id: str) -> None:
        profile = self._get_profile(profile_id)
        if not profile:
            return

        hide_window = self.app_config.hide_during_selection
        was_visible = self.state() == "normal"
        self._is_selecting_area = True

        if hide_window and was_visible:
            self.withdraw()

        def restore_main() -> None:
            self._is_selecting_area = False
            if hide_window and was_visible:
                self.deiconify()
                self.lift()

        def handle_confirm(region: CaptureRegion) -> None:
            restore_main()
            profile.region = region
            if self._persist_config():
                self._refresh_profiles_ui()
                self._sync_tray_menu()
                self._set_status(
                    f"Área de '{profile.name}' salva: {region.format_label()}.",
                    level="success",
                )

        def handle_cancel() -> None:
            restore_main()
            self._set_status(
                f"Seleção cancelada — '{profile.name}' mantido como estava.",
                level="info",
            )

        delay = 140 if (hide_window and was_visible) else 10
        self.after(
            delay,
            lambda: AreaSelectorOverlay(
                self, on_confirm=handle_confirm, on_cancel=handle_cancel
            ),
        )

    def _open_hotkey_dialog(self, profile_id: str) -> None:
        profile = self._get_profile(profile_id)
        if not profile:
            return

        existing = [(p.id, p.name, p.hotkey) for p in self.app_config.profiles]

        def handle_save(new_hotkey: str) -> None:
            profile.hotkey = new_hotkey
            if self._persist_config():
                warnings = self._sync_global_hotkeys()
                self._refresh_profiles_ui()
                self._sync_tray_menu()
                if warnings:
                    self._set_status(" | ".join(warnings), level="warning")
                else:
                    label = new_hotkey if new_hotkey else "removido"
                    self._set_status(
                        f"Atalho de '{profile.name}' atualizado: {label}.",
                        level="success",
                    )

        HotkeyRecorderDialog(
            self,
            profile=profile,
            existing_profiles=existing,
            hotkey_manager=self.hotkey_manager,
            on_save=handle_save,
            ico_path=self._ico_path,
        )

    def _execute_capture(self, profile_id: str) -> None:
        profile = self._get_profile(profile_id)
        if not profile:
            return

        batch_mode = self._batch_mode_var.get()
        try:
            saved_path, captured_img, clipboard_warning = ScreenCapturer.capture_region(
                region=profile.region,
                output_dir=self.app_config.output_dir,
                profile_name=profile.name,
                copy_clipboard=False if batch_mode else self.app_config.copy_to_clipboard,
                save_to_disk=self.app_config.save_to_disk,
                allow_empty_destinations=batch_mode,
            )
        except CaptureError as exc:
            self._set_status(str(exc), level="error")
            return

        if saved_path:
            self._last_saved_path = saved_path

        if profile.region:
            CaptureFlashOverlay(self, profile.region)

        if self._active_toast is not None:
            self._active_toast.close_toast()

        self._update_thumbnail(captured_img)

        if batch_mode:
            order_ids = [p.id for p in self.app_config.profiles]
            qtd, batch_warn = self._batch_queue.add_and_copy(
                captured_img,
                saved_path,
                profile_id=profile.id,
                order_ids=order_ids,
            )
            self._update_batch_badge()
            self._active_toast = CaptureToastNotification(
                self,
                profile_name=f"{profile.name} (Lote {qtd})",
                image=captured_img,
                saved_path=saved_path,
                copied_to_clipboard=batch_warn is None,
                clipboard_warning=batch_warn,
            )
            if batch_warn:
                self._set_status(
                    f"Lote ({qtd}) salvo, mas falhou no Ctrl+C: {batch_warn}",
                    level="warning",
                )
            else:
                self._set_status(
                    f"Lote: {qtd} arquivo(s) prontos na ordem dos cards. Dê Ctrl+V para colar e resetar.",
                    level="success",
                )
            return

        copied_ok = self.app_config.copy_to_clipboard and clipboard_warning is None
        self._active_toast = CaptureToastNotification(
            self,
            profile_name=profile.name,
            image=captured_img,
            saved_path=saved_path,
            copied_to_clipboard=copied_ok,
            clipboard_warning=clipboard_warning,
        )

        if saved_path and clipboard_warning:
            self._set_status(
                f"Salvo em pasta, aviso no Ctrl+C: {clipboard_warning}",
                level="warning",
            )
        elif not saved_path and clipboard_warning:
            self._set_status(
                f"Falha ao copiar '{profile.name}' para o Ctrl+C: {clipboard_warning}",
                level="error",
            )
        elif saved_path and copied_ok:
            self._set_status(
                f"'{profile.name}' salvo em pasta e copiado para o Ctrl+C.",
                level="success",
            )
        elif saved_path:
            self._set_status(
                f"'{profile.name}' salvo em: {saved_path}",
                level="success",
            )
        else:
            self._set_status(
                f"'{profile.name}' copiado para o Ctrl+C.",
                level="success",
            )

    def _update_thumbnail(self, image: Image.Image) -> None:
        try:
            thumb = image.copy()
            thumb.thumbnail((84, 46))
            self._preview_ctk_image = ctk.CTkImage(
                light_image=thumb, dark_image=thumb, size=thumb.size
            )
            self.preview_label.configure(image=self._preview_ctk_image, text="")
        except Exception:
            pass

    def _quit_app(self) -> None:
        if self._is_exiting:
            return
        self._is_exiting = True
        if self._settings_dialog is not None and self._settings_dialog.winfo_exists():
            try:
                self._settings_dialog.destroy()
            except tk.TclError:
                pass
        if self._active_toast is not None:
            self._active_toast.close_toast()
        self.tray_manager.stop()
        self.hotkey_manager.stop()
        self.destroy()


if __name__ == "__main__":
    enable_dpi_awareness()
    set_windows_app_id()
    app = LinceApp()
    app.mainloop()
