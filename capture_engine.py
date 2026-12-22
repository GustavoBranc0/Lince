import ctypes
import re
import sys
import tempfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PIL import Image, ImageGrab

try:
    import mss

    HAS_MSS = True
except ImportError:
    HAS_MSS = False


class CaptureError(RuntimeError):
    """Erro lançado quando uma captura de tela falha."""


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name.strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._")
    return cleaned or "captura"


def _copy_image_to_clipboard_windows(image: Image.Image) -> Optional[str]:
    """Copia uma única imagem (CF_DIB) para a área de transferência do Windows."""
    if sys.platform != "win32":
        return "Cópia direta para clipboard só é suportada no Windows."

    output = BytesIO()
    image.convert("RGB").save(output, "BMP")
    dib_data = output.getvalue()[14:]
    output.close()

    CF_DIB = 8
    GMEM_MOVEABLE = 0x0002

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p

    if not user32.OpenClipboard(None):
        return "Não foi possível abrir a área de transferência do Windows."

    try:
        user32.EmptyClipboard()
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(dib_data))
        if not h_mem:
            return "Falha ao alocar memória para o clipboard."

        p_mem = kernel32.GlobalLock(h_mem)
        if not p_mem:
            kernel32.GlobalFree(h_mem)
            return "Falha ao travar memória do clipboard."

        try:
            ctypes.memmove(p_mem, dib_data, len(dib_data))
        finally:
            kernel32.GlobalUnlock(h_mem)

        if not user32.SetClipboardData(CF_DIB, h_mem):
            kernel32.GlobalFree(h_mem)
            return "Falha ao enviar a imagem para a área de transferência."
    finally:
        user32.CloseClipboard()

    return None


def _copy_files_to_clipboard_windows(file_paths: List[str]) -> Optional[str]:
    """Copia uma lista de arquivos via CF_HDROP para o Ctrl+V do Windows."""
    if sys.platform != "win32":
        return "Cópia em lote (CF_HDROP) só é suportada no Windows."

    valid_paths = [str(Path(p).resolve()) for p in file_paths if Path(p).exists()]
    if not valid_paths:
        return "Nenhum arquivo válido para copiar no lote."

    CF_HDROP = 15
    GMEM_MOVEABLE = 0x0002
    GMEM_ZEROINIT = 0x0040

    class DROPFILES(ctypes.Structure):
        _fields_ = [
            ("pFiles", ctypes.c_uint32),
            ("pt_x", ctypes.c_int32),
            ("pt_y", ctypes.c_int32),
            ("fNC", ctypes.c_int32),
            ("fWide", ctypes.c_int32),
        ]

    dropfiles = DROPFILES()
    dropfiles.pFiles = ctypes.sizeof(DROPFILES)
    dropfiles.pt_x = 0
    dropfiles.pt_y = 0
    dropfiles.fNC = 0
    dropfiles.fWide = 1

    files_blob = ("\0".join(valid_paths) + "\0\0").encode("utf-16le")
    header_blob = bytes(dropfiles)
    total_data = header_blob + files_blob

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p

    if not user32.OpenClipboard(None):
        return "Não foi possível abrir a área de transferência do Windows."

    try:
        user32.EmptyClipboard()
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(total_data))
        if not h_mem:
            return "Falha ao alocar memória para o lote no clipboard."

        p_mem = kernel32.GlobalLock(h_mem)
        if not p_mem:
            kernel32.GlobalFree(h_mem)
            return "Falha ao travar memória do clipboard."

        try:
            ctypes.memmove(p_mem, total_data, len(total_data))
        finally:
            kernel32.GlobalUnlock(h_mem)

        if not user32.SetClipboardData(CF_HDROP, h_mem):
            kernel32.GlobalFree(h_mem)
            return "Falha ao enviar os arquivos para a área de transferência."
    finally:
        user32.CloseClipboard()

    return None


class BatchClipboardQueue:
    """Gerencia a fila de prints em lote respeitando a ordem visual dos perfis."""

    def __init__(self) -> None:
        self._temp_dir = Path(tempfile.gettempdir()) / "lince_batch"
        self._temp_dir.mkdir(parents=True, exist_ok=True)
        self._files: List[str] = []
        self._temp_files: set[str] = set()
        self._item_profiles: Dict[str, Optional[str]] = {}
        self._seq = 0

    def count(self) -> int:
        return len(self._files)

    def _create_temp_png(self, image: Image.Image) -> str:
        self._temp_dir.mkdir(parents=True, exist_ok=True)
        self._seq += 1
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        file_path = self._temp_dir / f"{self._seq:02d}_lince_{stamp}.png"
        image.save(file_path, format="PNG")
        path_str = str(file_path)
        self._temp_files.add(path_str)
        return path_str

    def _apply_numeric_prefixes(self) -> None:
        new_files: List[str] = []
        new_temp_files: set[str] = set()
        new_item_profiles: Dict[str, Optional[str]] = {}

        for idx, path_str in enumerate(self._files, start=1):
            profile_id = self._item_profiles.get(path_str)
            p = Path(path_str)

            if path_str in self._temp_files and p.exists():
                base_name = re.sub(r"^\d+_", "", p.name)
                target = p.with_name(f"{idx:02d}_{base_name}")
                if target != p:
                    try:
                        if target.exists():
                            target.unlink()
                        p.rename(target)
                        path_str = str(target)
                    except OSError:
                        pass
                new_temp_files.add(path_str)

            new_files.append(path_str)
            new_item_profiles[path_str] = profile_id

        self._files = new_files
        self._temp_files = new_temp_files
        self._item_profiles = new_item_profiles

    def add_and_copy(
        self,
        image: Image.Image,
        saved_path: Optional[str] = None,
        profile_id: Optional[str] = None,
        order_ids: Optional[List[str]] = None,
    ) -> Tuple[int, Optional[str]]:
        if saved_path and Path(saved_path).exists():
            file_path = str(Path(saved_path).resolve())
        else:
            file_path = self._create_temp_png(image)

        self._files.append(file_path)
        self._item_profiles[file_path] = profile_id

        if order_ids:
            err = self.reorder_by_profiles(order_ids)
        else:
            self._apply_numeric_prefixes()
            err = _copy_files_to_clipboard_windows(self._files)

        return len(self._files), err

    def reorder_by_profiles(self, order_ids: List[str]) -> Optional[str]:
        if not self._files:
            return None

        pos_map = {pid: idx for idx, pid in enumerate(order_ids)}
        fallback = len(order_ids)

        self._files.sort(
            key=lambda path: pos_map.get(self._item_profiles.get(path), fallback)
        )
        self._apply_numeric_prefixes()
        return _copy_files_to_clipboard_windows(self._files)

    def clear(self) -> None:
        self._files.clear()
        self._temp_files.clear()
        self._item_profiles.clear()

    def clear_and_delete_temp(self) -> None:
        for path_str in list(self._temp_files):
            try:
                p = Path(path_str)
                if p.exists():
                    p.unlink()
            except OSError:
                pass
        self.clear()


class ScreenCapturer:
    """Realiza a captura de uma região da tela e envia para disco e/ou clipboard."""

    @staticmethod
    def get_virtual_screen_bounds() -> Dict[str, int]:
        """Retorna {'left', 'top', 'width', 'height'} abrangendo todos os monitores."""
        if sys.platform == "win32":
            user32 = ctypes.windll.user32
            SM_XVIRTUALSCREEN = 76
            SM_YVIRTUALSCREEN = 77
            SM_CXVIRTUALSCREEN = 78
            SM_CYVIRTUALSCREEN = 79
            left = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
            top = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
            width = int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
            height = int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
            if width > 0 and height > 0:
                return {
                    "left": left,
                    "top": top,
                    "width": width,
                    "height": height,
                }

        if HAS_MSS:
            try:
                with mss.mss() as sct:
                    m = sct.monitors[0]
                    return {
                        "left": int(m["left"]),
                        "top": int(m["top"]),
                        "width": int(m["width"]),
                        "height": int(m["height"]),
                    }
            except Exception:
                pass

        return {"left": 0, "top": 0, "width": 1920, "height": 1080}

    @staticmethod
    def capture_region(
        region: object,
        output_dir: str,
        profile_name: str = "captura",
        copy_clipboard: bool = True,
        save_to_disk: bool = True,
        allow_empty_destinations: bool = False,
    ) -> Tuple[Optional[str], Image.Image, Optional[str]]:
        if region is None or not region.is_valid():  # type: ignore[attr-defined]
            raise CaptureError(
                f"O perfil '{profile_name}' ainda não tem uma área definida."
            )

        if not save_to_disk and not copy_clipboard and not allow_empty_destinations:
            raise CaptureError(
                "Ative pelo menos um destino nas Configurações (pasta ou Ctrl+C)."
            )

        # Compatível tanto com (left, top) quanto com (x, y)
        left = int(getattr(region, "left", getattr(region, "x", 0)))
        top = int(getattr(region, "top", getattr(region, "y", 0)))
        width = int(getattr(region, "width", 0))
        height = int(getattr(region, "height", 0))

        image = ScreenCapturer._grab_bbox(left, top, width, height)

        saved_path: Optional[str] = None
        if save_to_disk:
            if not output_dir or not str(output_dir).strip():
                raise CaptureError("Pasta de saída inválida nas Configurações.")
            folder = Path(output_dir)
            folder.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            safe_name = _sanitize_filename(profile_name)
            file_path = folder / f"{safe_name}_{stamp}.png"
            try:
                image.save(file_path, format="PNG")
            except OSError as exc:
                raise CaptureError(f"Falha ao salvar imagem em {file_path}: {exc}")
            saved_path = str(file_path)

        clipboard_warning: Optional[str] = None
        if copy_clipboard:
            clipboard_warning = _copy_image_to_clipboard_windows(image)

        return saved_path, image, clipboard_warning

    @staticmethod
    def _grab_bbox(left: int, top: int, width: int, height: int) -> Image.Image:
        if HAS_MSS:
            try:
                with mss.mss() as sct:
                    monitor = {
                        "left": left,
                        "top": top,
                        "width": width,
                        "height": height,
                    }
                    sct_img = sct.grab(monitor)
                    return Image.frombytes(
                        "RGB", sct_img.size, sct_img.bgra, "raw", "BGRX"
                    )
            except Exception:
                pass

        try:
            bbox = (left, top, left + width, top + height)
            return ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
        except Exception as exc:
            raise CaptureError(f"Falha ao capturar a tela: {exc}")
