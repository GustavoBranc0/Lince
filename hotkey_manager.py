import ctypes
import os
import queue
import sys
import threading
from ctypes import wintypes
from typing import Callable, Dict, FrozenSet, List, Optional, Set, Tuple

MODIFIER_ORDER: Tuple[str, ...] = ("Ctrl", "Shift", "Alt", "Win")


class HotkeyValidationError(ValueError):
    """Erro disparado quando a combinação informada não pode ser interpretada."""


class HotkeyConflictError(ValueError):
    """Erro disparado quando outro perfil já utiliza exatamente o mesmo atalho."""


VK_MOD_MAP: Dict[int, str] = {
    0x11: "Ctrl",
    0xA2: "Ctrl",
    0xA3: "Ctrl",
    0x10: "Shift",
    0xA0: "Shift",
    0xA1: "Shift",
    0x12: "Alt",
    0xA4: "Alt",
    0xA5: "Alt",
    0x5B: "Win",
    0x5C: "Win",
}

MOD_TO_VKS: Dict[str, Tuple[int, ...]] = {
    "Ctrl": (0xA2, 0xA3, 0x11),
    "Shift": (0xA0, 0xA1, 0x10),
    "Alt": (0xA4, 0xA5, 0x12),
    "Win": (0x5B, 0x5C),
}

_MOD_ALIASES: Dict[str, Tuple[str, ...]] = {
    "ctrl": ("Ctrl",),
    "control": ("Ctrl",),
    "ctl": ("Ctrl",),
    "ctrl_l": ("Ctrl",),
    "ctrl_r": ("Ctrl",),
    "lctrl": ("Ctrl",),
    "rctrl": ("Ctrl",),
    "shift": ("Shift",),
    "shft": ("Shift",),
    "shift_l": ("Shift",),
    "shift_r": ("Shift",),
    "lshift": ("Shift",),
    "rshift": ("Shift",),
    "alt": ("Alt",),
    "menu": ("Alt",),
    "alt_l": ("Alt",),
    "alt_r": ("Alt",),
    "lalt": ("Alt",),
    "ralt": ("Alt",),
    "altgr": ("Ctrl", "Alt"),
    "win": ("Win",),
    "windows": ("Win",),
    "super": ("Win",),
    "meta": ("Win",),
    "cmd": ("Win",),
    "win_l": ("Win",),
    "win_r": ("Win",),
    "lwin": ("Win",),
    "rwin": ("Win",),
}

STATIC_VK_NAMES: Dict[int, str] = {
    0x08: "Backspace",
    0x09: "Tab",
    0x0C: "Clear",
    0x0D: "Enter",
    0x13: "Pause",
    0x14: "CapsLock",
    0x1B: "Esc",
    0x20: "Space",
    0x21: "PageUp",
    0x22: "PageDown",
    0x23: "End",
    0x24: "Home",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x29: "Select",
    0x2A: "Print",
    0x2C: "PrintScreen",
    0x2D: "Insert",
    0x2E: "Delete",
    0x2F: "Help",
    0x5D: "Menu",
    0x5F: "Sleep",
    0x6A: "NumMul",
    0x6B: "NumPlus",
    0x6C: "NumSep",
    0x6D: "NumMinus",
    0x6E: "NumDot",
    0x6F: "NumDiv",
    0xC2: "NumComma",
    0x90: "NumLock",
    0x91: "ScrollLock",
    0xA6: "BrowserBack",
    0xA7: "BrowserForward",
    0xA8: "BrowserRefresh",
    0xA9: "BrowserStop",
    0xAA: "BrowserSearch",
    0xAB: "BrowserFavorites",
    0xAC: "BrowserHome",
    0xAD: "VolumeMute",
    0xAE: "VolumeDown",
    0xAF: "VolumeUp",
    0xB0: "MediaNext",
    0xB1: "MediaPrev",
    0xB2: "MediaStop",
    0xB3: "MediaPlay",
    0xB4: "LaunchMail",
    0xB5: "LaunchMedia",
    0xB6: "LaunchApp1",
    0xB7: "LaunchApp2",
}

for _code in range(0x41, 0x5B):
    STATIC_VK_NAMES[_code] = chr(_code)
for _code in range(0x30, 0x3A):
    STATIC_VK_NAMES[_code] = chr(_code)
for _idx in range(1, 25):
    STATIC_VK_NAMES[0x6F + _idx] = f"F{_idx}"
for _num in range(10):
    STATIC_VK_NAMES[0x60 + _num] = f"Num{_num}"

_OEM_FALLBACK_NAMES: Dict[int, str] = {
    0xBA: "OEM_1",
    0xBB: "Equal",
    0xBC: "Comma",
    0xBD: "Minus",
    0xBE: "Period",
    0xBF: "OEM_2",
    0xC0: "OEM_3",
    0xC1: "ABNT_Slash",
    0xDB: "OEM_4",
    0xDC: "OEM_5",
    0xDD: "OEM_6",
    0xDE: "OEM_7",
    0xDF: "OEM_8",
    0xE2: "OEM_102",
}

VK_TO_NAME: Dict[int, str] = dict(STATIC_VK_NAMES)
NAME_TO_VK: Dict[str, int] = {name.lower(): vk for vk, name in VK_TO_NAME.items()}

_EXTRA_ALIASES: Dict[str, int] = {
    "escape": 0x1B,
    "return": 0x0D,
    "back": 0x08,
    "spacebar": 0x20,
    "prior": 0x21,
    "pgup": 0x21,
    "next": 0x22,
    "pgdn": 0x22,
    "ins": 0x2D,
    "del": 0x2E,
    "snapshot": 0x2C,
    "prtsc": 0x2C,
    "prtscr": 0x2C,
    "print_screen": 0x2C,
    "break": 0x13,
    "apps": 0x5D,
    "contextmenu": 0x5D,
    "nummultiply": 0x6A,
    "multiply": 0x6A,
    "kp_multiply": 0x6A,
    "numadd": 0x6B,
    "add": 0x6B,
    "kp_add": 0x6B,
    "plus": 0xBB,
    "numsubtract": 0x6D,
    "subtract": 0x6D,
    "kp_subtract": 0x6D,
    "numdecimal": 0x6E,
    "decimal": 0x6E,
    "kp_decimal": 0x6E,
    "numdivide": 0x6F,
    "divide": 0x6F,
    "kp_divide": 0x6F,
    "kp_separator": 0xC2,
    "ccedilla": 0xBA,
    "equal": 0xBB,
    "comma": 0xBC,
    "minus": 0xBD,
    "period": 0xBE,
    "semicolon": 0xBA,
    "slash": 0xBF,
    "backslash": 0xDC,
    "bracketopen": 0xDB,
    "bracketclose": 0xDD,
    "quote": 0xDE,
    "abnt_slash": 0xC1,
    "oem_1": 0xBA,
    "oem_2": 0xBF,
    "oem_3": 0xC0,
    "oem_4": 0xDB,
    "oem_5": 0xDC,
    "oem_6": 0xDD,
    "oem_7": 0xDE,
    "oem_8": 0xDF,
    "oem_102": 0xE2,
}
for _n in range(10):
    _EXTRA_ALIASES[f"numpad{_n}"] = 0x60 + _n
    _EXTRA_ALIASES[f"kp_{_n}"] = 0x60 + _n
NAME_TO_VK.update(_EXTRA_ALIASES)

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    WH_KEYBOARD_LL = 13
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_SYSKEYDOWN = 0x0104
    WM_SYSKEYUP = 0x0105
    WM_QUIT = 0x0012
    HC_ACTION = 0
    LLKHF_EXTENDED = 0x01
    KEYEVENTF_KEYUP = 0x0002
    _MASK_VK = 0xE8

    LRESULT = ctypes.c_ssize_t
    ULONG_PTR = (
        ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32
    )

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int,
        HOOKPROC,
        wintypes.HINSTANCE,
        wintypes.DWORD,
    ]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK

    user32.CallNextHookEx.argtypes = [
        wintypes.HHOOK,
        ctypes.c_int,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.CallNextHookEx.restype = LRESULT

    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL

    user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.GetMessageW.restype = wintypes.BOOL

    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL

    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT

    user32.PostThreadMessageW.argtypes = [
        wintypes.DWORD,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostThreadMessageW.restype = wintypes.BOOL

    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT

    user32.keybd_event.argtypes = [
        wintypes.BYTE,
        wintypes.BYTE,
        wintypes.DWORD,
        ULONG_PTR,
    ]
    user32.keybd_event.restype = None

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND

    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD

    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    for _oem_vk, _fallback in _OEM_FALLBACK_NAMES.items():
        _raw_char = user32.MapVirtualKeyW(_oem_vk, 2) & 0xFFFF
        _label = _fallback
        if 0x21 <= _raw_char <= 0xFFFF and _raw_char != 0x7F:
            _ch = chr(_raw_char).upper()
            if _ch.isprintable() and _ch != "+" and _ch.lower() not in NAME_TO_VK:
                _label = _ch
        VK_TO_NAME[_oem_vk] = _label
        NAME_TO_VK.setdefault(_label.lower(), _oem_vk)
else:
    VK_TO_NAME.update(_OEM_FALLBACK_NAMES)
    for _oem_vk, _fallback in _OEM_FALLBACK_NAMES.items():
        NAME_TO_VK.setdefault(_fallback.lower(), _oem_vk)


def vk_to_name(vk_code: int, extended: bool = False) -> str:
    if vk_code == 0x0D and extended:
        return "NumEnter"
    if vk_code in VK_TO_NAME:
        return VK_TO_NAME[vk_code]
    return f"VK_{vk_code:02X}"


def _parse_single_trigger(token: str) -> Tuple[int, bool, str]:
    cleaned = token.strip()
    low = cleaned.lower()

    if low in ("numenter", "kp_enter", "numpadenter"):
        return 0x0D, True, "NumEnter"

    if low in NAME_TO_VK:
        vk = NAME_TO_VK[low]
        return vk, False, VK_TO_NAME[vk]

    if low.startswith("vk_"):
        hex_part = low[3:].removeprefix("0x")
        try:
            vk = int(hex_part, 16)
            if 0x01 <= vk <= 0xFE:
                return vk, False, vk_to_name(vk, False)
        except ValueError:
            pass

    if len(cleaned) == 1:
        ch_low = cleaned.lower()
        if ch_low in NAME_TO_VK:
            vk = NAME_TO_VK[ch_low]
            return vk, False, VK_TO_NAME[vk]

    raise HotkeyValidationError(
        f"Tecla desconhecida: '{cleaned}'. Use a gravação automática ou formato VK_XX."
    )


def parse_hotkey(
    raw_value: str,
) -> Tuple[FrozenSet[str], Optional[int], bool, str]:
    cleaned = raw_value.strip()
    if not cleaned:
        return frozenset(), None, False, ""

    parts = [p.strip() for p in cleaned.split("+") if p.strip()]
    if not parts:
        return frozenset(), None, False, ""

    mods: Set[str] = set()
    trigger_vk: Optional[int] = None
    trigger_ext = False
    trigger_name = ""

    for part in parts:
        low = part.lower()
        if low in _MOD_ALIASES:
            mods.update(_MOD_ALIASES[low])
            continue

        vk, is_ext, canonical_name = _parse_single_trigger(part)
        if trigger_vk is not None:
            raise HotkeyValidationError(
                "Use apenas uma tecla principal por atalho (combinada com Ctrl, Shift, Alt ou Win)."
            )
        trigger_vk = vk
        trigger_ext = is_ext
        trigger_name = canonical_name

    ordered_mods = [m for m in MODIFIER_ORDER if m in mods]
    final_parts = ordered_mods + ([trigger_name] if trigger_name else [])
    return frozenset(mods), trigger_vk, trigger_ext, "+".join(final_parts)


def validate_hotkey_choice(
    raw_value: str,
    current_profile_id: str,
    existing_profiles: List[Tuple[str, str, str]],
) -> str:
    mods, trigger_vk, trigger_ext, canonical = parse_hotkey(raw_value)
    if not canonical:
        return ""

    target_sig = (mods, trigger_vk, trigger_ext)
    for other_id, other_name, other_hotkey in existing_profiles:
        if other_id == current_profile_id or not other_hotkey.strip():
            continue
        try:
            o_mods, o_vk, o_ext, _ = parse_hotkey(other_hotkey)
        except HotkeyValidationError:
            continue
        if (o_mods, o_vk, o_ext) == target_sig:
            raise HotkeyConflictError(
                f"O atalho '{canonical}' já está em uso pelo perfil '{other_name}'."
            )

    return canonical


def get_hotkey_warning(canonical_hotkey: str) -> str:
    if not canonical_hotkey:
        return ""

    try:
        mods, vk, _ext, canonical = parse_hotkey(canonical_hotkey)
    except HotkeyValidationError:
        return ""

    if mods == frozenset({"Win"}) and vk == 0x4C:
        return "Aviso: Win+L é bloqueado pelo kernel do Windows e não pode ser interceptado."
    if mods == frozenset({"Ctrl", "Alt"}) and vk == 0x2E:
        return "Aviso: Ctrl+Alt+Delete é protegido pelo Windows e não pode ser interceptado."

    if not mods and vk is not None:
        if (
            (0x41 <= vk <= 0x5A)
            or (0x30 <= vk <= 0x39)
            or vk in (0x20, 0x0D, 0x08, 0x09, 0x1B)
        ):
            return (
                f"Dica: '{canonical}' sozinha será capturada enquanto o Lince estiver aberto "
                "(você pode pausar no botão Ativo)."
            )
    if canonical in ("Ctrl+C", "Ctrl+V", "Ctrl+X", "Ctrl+Z", "Ctrl+A", "Alt+Tab", "Alt+F4"):
        return (
            f"Dica: '{canonical}' será interceptado globalmente no lugar da função padrão "
            "enquanto o perfil estiver ativo."
        )
    if mods and vk is None:
        return (
            f"Dica: '{canonical}' disparará ao soltar a combinação sem pressionar outra tecla."
        )
    return ""


def _is_own_process_foreground() -> bool:
    if not IS_WINDOWS:
        return False
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


class GlobalHotkeyManager:
    """Gerencia atalhos globais via hook WH_KEYBOARD_LL."""

    def __init__(
        self,
        on_trigger: Callable[[str], None],
        on_paste_detected: Optional[Callable[[], None]] = None,
    ) -> None:
        self._on_trigger = on_trigger
        self._on_paste_detected = on_paste_detected

        self._combo_bindings: Dict[Tuple[FrozenSet[str], int, bool], str] = {}
        self._mod_only_bindings: Dict[FrozenSet[str], str] = {}

        self._fired_keys: Set[Tuple[int, bool]] = set()
        self._solo_mod_candidate: Optional[Tuple[FrozenSet[str], str]] = None

        self._paused = False
        self._recorder_callback: Optional[Callable[[str], None]] = None
        self._rec_held_mods: Set[int] = set()
        self._rec_suppressed_vks: Set[int] = set()

        self._dispatch_queue: "queue.Queue[Optional[Tuple[str, tuple]]]" = queue.Queue()
        self._running = False
        self._hook_thread_id: Optional[int] = None
        self._hook_handle = None
        self._hook_proc_ref = None
        self._hook_error: Optional[str] = None
        self._hook_ready = threading.Event()

        self._dispatch_thread: Optional[threading.Thread] = None
        self._hook_thread: Optional[threading.Thread] = None

        if IS_WINDOWS:
            self._start_threads()

    def _start_threads(self) -> None:
        if self._running:
            return
        self._running = True
        self._hook_ready.clear()

        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop, daemon=True
        )
        self._dispatch_thread.start()

        self._hook_thread = threading.Thread(target=self._hook_loop, daemon=True)
        self._hook_thread.start()
        self._hook_ready.wait(timeout=2.0)

    def _dispatch_loop(self) -> None:
        while True:
            item = self._dispatch_queue.get()
            if item is None:
                break
            kind, args = item
            try:
                if kind == "trigger":
                    self._on_trigger(args[0])
                elif kind == "record":
                    cb, combo_text = args
                    cb(combo_text)
                elif kind == "paste" and self._on_paste_detected is not None:
                    self._on_paste_detected()
            except Exception:
                pass

    def _send_win_menu_mask(self) -> None:
        try:
            user32.keybd_event(_MASK_VK, 0, 0, 0)
            user32.keybd_event(_MASK_VK, 0, KEYEVENTF_KEYUP, 0)
        except Exception:
            pass

    def _current_async_modifiers(
        self, current_vk: int, is_down: bool
    ) -> FrozenSet[str]:
        mods: Set[str] = set()
        for mod_name, vks in MOD_TO_VKS.items():
            if any(user32.GetAsyncKeyState(v) & 0x8000 for v in vks):
                mods.add(mod_name)

        if current_vk in VK_MOD_MAP:
            mod_name = VK_MOD_MAP[current_vk]
            if is_down:
                mods.add(mod_name)
            else:
                other_vks = [v for v in MOD_TO_VKS[mod_name] if v != current_vk]
                if not any(user32.GetAsyncKeyState(v) & 0x8000 for v in other_vks):
                    mods.discard(mod_name)

        return frozenset(mods)

    def _hook_proc(self, nCode: int, wparam: int, lparam: int) -> int:
        if nCode != HC_ACTION or wparam not in (
            WM_KEYDOWN,
            WM_SYSKEYDOWN,
            WM_KEYUP,
            WM_SYSKEYUP,
        ):
            return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

        kb = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
        vk = int(kb.vkCode)
        extended = bool(kb.flags & LLKHF_EXTENDED)
        is_down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)

        if vk in (0x00, _MASK_VK, 0xFF):
            return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

        rec_cb = self._recorder_callback
        if rec_cb is not None:
            if is_down:
                if not _is_own_process_foreground():
                    self._rec_held_mods.clear()
                    return user32.CallNextHookEx(
                        self._hook_handle, nCode, wparam, lparam
                    )

                self._rec_suppressed_vks.add(vk)
                if vk in VK_MOD_MAP:
                    self._rec_held_mods.add(vk)
                    active_mods = {VK_MOD_MAP[v] for v in self._rec_held_mods}
                    combo = "+".join(m for m in MODIFIER_ORDER if m in active_mods)
                else:
                    active_mods = {VK_MOD_MAP[v] for v in self._rec_held_mods}
                    ordered = [m for m in MODIFIER_ORDER if m in active_mods]
                    combo = "+".join(ordered + [vk_to_name(vk, extended)])

                self._dispatch_queue.put(("record", (rec_cb, combo)))
                return 1

            if vk in self._rec_suppressed_vks:
                self._rec_suppressed_vks.discard(vk)
                self._rec_held_mods.discard(vk)
                return 1
            return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

        if self._paused:
            return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

        ext_key = extended if vk == 0x0D else False
        key_id = (vk, ext_key)

        if not is_down:
            if key_id in self._fired_keys:
                self._fired_keys.discard(key_id)
                return 1

            cand = self._solo_mod_candidate
            if cand is not None and vk in VK_MOD_MAP:
                cand_mods, pid = cand
                if VK_MOD_MAP[vk] in cand_mods:
                    self._solo_mod_candidate = None
                    if "Win" in cand_mods:
                        self._send_win_menu_mask()
                    self._dispatch_queue.put(("trigger", (pid,)))
            return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

        if key_id in self._fired_keys:
            return 1

        mods = self._current_async_modifiers(vk, is_down=True)

        if vk in VK_MOD_MAP:
            mod_pid = self._mod_only_bindings.get(mods)
            if mod_pid is not None:
                self._solo_mod_candidate = (mods, mod_pid)
            else:
                self._solo_mod_candidate = None
            return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

        self._solo_mod_candidate = None

        pid = self._combo_bindings.get((mods, vk, ext_key))
        if pid is not None:
            self._fired_keys.add(key_id)
            if "Win" in mods:
                self._send_win_menu_mask()
            self._dispatch_queue.put(("trigger", (pid,)))
            return 1

        # Observa Ctrl+V sem bloquear para resetar o lote após o app colar
        if mods == frozenset({"Ctrl"}) and vk == 0x56 and self._on_paste_detected is not None:
            self._dispatch_queue.put(("paste", ()))

        return user32.CallNextHookEx(self._hook_handle, nCode, wparam, lparam)

    def _hook_loop(self) -> None:
        self._hook_thread_id = int(kernel32.GetCurrentThreadId())
        self._hook_proc_ref = HOOKPROC(self._hook_proc)
        handle = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc_ref, None, 0)
        if not handle:
            err = ctypes.get_last_error()
            self._hook_error = f"Falha ao ativar hook global de teclado (erro {err})."
            self._hook_ready.set()
            return

        self._hook_handle = handle
        self._hook_ready.set()

        msg = wintypes.MSG()
        try:
            while self._running:
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self._hook_handle:
                user32.UnhookWindowsHookEx(self._hook_handle)
                self._hook_handle = None

    def register_profiles(
        self, profiles: List[Tuple[str, str, str, bool]]
    ) -> List[str]:
        warnings: List[str] = []
        if not IS_WINDOWS:
            warnings.append("Atalhos globais via hook funcionam apenas no Windows.")
            return warnings
        if self._hook_error:
            warnings.append(self._hook_error)

        new_combos: Dict[Tuple[FrozenSet[str], int, bool], str] = {}
        new_mod_only: Dict[FrozenSet[str], str] = {}
        seen_names: Dict[tuple, str] = {}

        for pid, name, hotkey, enabled in profiles:
            if not enabled or not hotkey.strip():
                continue
            try:
                mods, vk, is_ext, canonical = parse_hotkey(hotkey)
            except HotkeyValidationError as exc:
                warnings.append(f"{name}: {exc}")
                continue

            if not canonical:
                continue

            sig = (mods, vk, is_ext)
            if sig in seen_names:
                warnings.append(
                    f"Conflito: '{name}' e '{seen_names[sig]}' usam '{canonical}'."
                )
                continue
            seen_names[sig] = name

            if vk is None:
                new_mod_only[mods] = pid
            else:
                new_combos[(mods, vk, is_ext)] = pid

            if mods == frozenset({"Win"}) and vk == 0x4C:
                warnings.append(
                    f"{name}: Win+L é protegido pelo Windows e não pode ser capturado."
                )
            elif mods == frozenset({"Ctrl", "Alt"}) and vk == 0x2E:
                warnings.append(
                    f"{name}: Ctrl+Alt+Delete é protegido pelo Windows."
                )

        self._combo_bindings = new_combos
        self._mod_only_bindings = new_mod_only
        self._fired_keys.clear()
        self._solo_mod_candidate = None
        return warnings

    def set_recorder_callback(
        self, callback: Optional[Callable[[str], None]]
    ) -> None:
        self._rec_held_mods.clear()
        self._rec_suppressed_vks.clear()
        self._solo_mod_candidate = None
        self._fired_keys.clear()
        self._recorder_callback = callback

    def pause(self) -> None:
        self._paused = True
        self._solo_mod_candidate = None

    def resume(self) -> None:
        self._paused = False
        self._fired_keys.clear()
        self._solo_mod_candidate = None

    def stop(self) -> None:
        self._running = False
        self._recorder_callback = None
        self._paused = True
        if IS_WINDOWS and self._hook_thread_id:
            try:
                user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        self._dispatch_queue.put(None)
        if self._hook_thread and self._hook_thread.is_alive():
            self._hook_thread.join(timeout=1.0)
        if self._dispatch_thread and self._dispatch_thread.is_alive():
            self._dispatch_thread.join(timeout=1.0)
