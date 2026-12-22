import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

try:
    import pystray
except ImportError:
    pystray = None

# (id, nome, atalho, tem_area_valida)
ProfileSnapshot = Tuple[str, str, str, bool]

RESAMPLE_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
MAX_WORK_SIZE = 512

_LOGO_CANDIDATES = (
    "assets/lince_logo.png",
    "assets/lince_logo.jpg",
    "assets/lince_logo.jpeg",
    "assets/lince_logo.webp",
    "lince_logo.png",
    "lince_logo.jpg",
    "lince_logo.jpeg",
    "lince_logo.webp",
    "assets/Gemini_Generated_Image.jpeg",
    "Gemini_Generated_Image.jpeg",
)

# Cache em memória: (caminho, mtime_ns, imagem_recortada_rgba)
_cached_logo_state: Optional[Tuple[str, int, Image.Image]] = None


def is_tray_available() -> bool:
    return pystray is not None


def _get_search_roots() -> List[Path]:
    """Retorna os diretórios onde a logo oficial pode estar (script ou .exe)."""
    roots: List[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass))
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).resolve().parent)
    roots.append(Path(__file__).resolve().parent)
    return roots


def find_logo_path() -> Optional[Path]:
    """Localiza o arquivo da logo oficial do Lince no projeto ou pacote .exe."""
    seen = set()
    for root in _get_search_roots():
        for rel in _LOGO_CANDIDATES:
            candidate = (root / rel).resolve()
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate.is_file():
                return candidate
    return None


def _sample_background_rgb(rgb: Image.Image) -> Tuple[int, int, int]:
    """Amostra a cor de fundo pelos quatro cantos da imagem."""
    w, h = rgb.size
    corners = [
        rgb.getpixel((0, 0)),
        rgb.getpixel((w - 1, 0)),
        rgb.getpixel((0, h - 1)),
        rgb.getpixel((w - 1, h - 1)),
    ]
    return (
        sum(int(c[0]) for c in corners) // 4,
        sum(int(c[1]) for c in corners) // 4,
        sum(int(c[2]) for c in corners) // 4,
    )


def _load_cropped_logo_data() -> Optional[Image.Image]:
    """Carrega, remove apenas o fundo externo com suavização e recorta o lince."""
    global _cached_logo_state
    logo_path = find_logo_path()
    if logo_path is None:
        return None

    try:
        stat = logo_path.stat()
        key_path = str(logo_path)
        key_mtime = stat.st_mtime_ns

        if (
            _cached_logo_state is not None
            and _cached_logo_state[0] == key_path
            and _cached_logo_state[1] == key_mtime
        ):
            return _cached_logo_state[2].copy()

        with Image.open(logo_path) as raw:
            img = raw.convert("RGBA")

        alpha_min = img.getchannel("A").getextrema()[0]
        if alpha_min < 250:
            # PNG/WEBP já possui transparência real
            rgba = img
            alpha = rgba.getchannel("A")
        else:
            # Limita para 512px antes do flood-fill (rápido e maior que 256px do .ico)
            w, h = img.size
            if max(w, h) > MAX_WORK_SIZE:
                scale = MAX_WORK_SIZE / max(w, h)
                img = img.resize(
                    (max(1, round(w * scale)), max(1, round(h * scale))),
                    RESAMPLE_LANCZOS,
                )

            rgb = img.convert("RGB")
            bg_color = _sample_background_rgb(rgb)
            bg_layer = Image.new("RGB", rgb.size, bg_color)
            diff = ImageChops.difference(rgb, bg_layer)
            r_d, g_d, b_d = diff.split()
            max_diff = ImageChops.lighter(ImageChops.lighter(r_d, g_d), b_d)

            low, high = 16, 52
            lut = [
                0
                if v <= low
                else (255 if v >= high else int((v - low) * 255 / (high - low)))
                for v in range(256)
            ]
            soft_alpha = max_diff.point(lut)

            # Flood-fill a partir dos 4 cantos: remove só o fundo externo
            # e mantém olhos e interior das orelhas escuros e opacos.
            flood = max_diff.point(lambda v: 255 if v <= 42 else 0)
            fw, fh = flood.size
            for corner in ((0, 0), (fw - 1, 0), (0, fh - 1), (fw - 1, fh - 1)):
                if flood.getpixel(corner) == 255:
                    ImageDraw.floodfill(flood, corner, 128, thresh=0)

            outer_mask = flood.point(lambda v: 255 if v == 128 else 0)
            outer_edge = outer_mask.filter(ImageFilter.MaxFilter(3))
            alpha = ImageChops.lighter(soft_alpha, ImageChops.invert(outer_edge))

            rgba = rgb.copy()
            rgba.putalpha(alpha)

        # Limiar mais firme evita que resíduos do JPEG desloquem a centralização
        bbox = alpha.point(lambda v: 255 if v > 110 else 0).getbbox()
        if bbox is None:
            return None

        cropped = rgba.crop(bbox)
        _cached_logo_state = (key_path, key_mtime, cropped.copy())
        return cropped
    except Exception:
        return None


def _center_on_square(
    cropped: Image.Image, target_size: int, fill_ratio: float
) -> Image.Image:
    """Centraliza o recorte mantendo proporção dentro de um canvas transparente."""
    cw, ch = cropped.size
    inner_max = max(1, int(round(target_size * fill_ratio)))
    scale = inner_max / max(cw, ch)
    new_w = max(1, int(round(cw * scale)))
    new_h = max(1, int(round(ch * scale)))

    resized = cropped.resize((new_w, new_h), RESAMPLE_LANCZOS)
    canvas = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
    offset_x = int(round((target_size - new_w) / 2))
    offset_y = int(round((target_size - new_h) / 2))
    canvas.alpha_composite(resized, (offset_x, offset_y))
    return canvas


def _create_fallback_icon(size: int = 256) -> Image.Image:
    """Silhueta transparente provisória caso a logo ainda não esteja na pasta."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    s = size
    pts = [
        (0.20 * s, 0.08 * s),
        (0.38 * s, 0.27 * s),
        (0.62 * s, 0.27 * s),
        (0.80 * s, 0.08 * s),
        (0.84 * s, 0.45 * s),
        (0.92 * s, 0.62 * s),
        (0.72 * s, 0.90 * s),
        (0.50 * s, 0.78 * s),
        (0.28 * s, 0.90 * s),
        (0.08 * s, 0.62 * s),
        (0.16 * s, 0.45 * s),
    ]
    draw.polygon(pts, fill="#8FB4D1")
    return img


def load_header_logo_image(size: int = 42) -> Image.Image:
    """Retorna a logo oficial com fundo transparente para o cabeçalho da UI."""
    cropped = _load_cropped_logo_data()
    if cropped is not None:
        return _center_on_square(cropped, target_size=size, fill_ratio=0.96)
    return _create_fallback_icon(size=size)


def create_tray_icon_image(size: int = 128) -> Image.Image:
    """Gera o ícone do Lince apenas com a silhueta em fundo transparente."""
    cropped = _load_cropped_logo_data()
    if cropped is None:
        return _create_fallback_icon(size=size)
    return _center_on_square(cropped, target_size=size, fill_ratio=0.94)


def save_app_ico(ico_path: Path) -> bool:
    """Gera o arquivo .ico multi-resolução (16px–256px) sem fundo."""
    try:
        ico_path.parent.mkdir(parents=True, exist_ok=True)
        icon_img = create_tray_icon_image(size=256)
        icon_img.save(
            ico_path,
            format="ICO",
            sizes=[
                (16, 16),
                (24, 24),
                (32, 32),
                (48, 48),
                (64, 64),
                (128, 128),
                (256, 256),
            ],
        )
        return True
    except Exception:
        return False


class SystemTrayManager:
    """Gerencia o ícone oficial do Lince e o menu de contexto na bandeja."""

    def __init__(
        self,
        on_show: Callable[[], None],
        on_open_settings: Callable[[], None],
        on_capture_profile: Callable[[str], None],
        on_exit: Callable[[], None],
        app_name: str = "Lince",
    ) -> None:
        self._app_name = app_name
        self._on_show = on_show
        self._on_open_settings = on_open_settings
        self._on_capture_profile = on_capture_profile
        self._on_exit = on_exit

        self._profiles: List[ProfileSnapshot] = []
        self._icon: Optional["pystray.Icon"] = None
        self._thread: Optional[threading.Thread] = None

    def update_profiles(self, profiles: List[ProfileSnapshot]) -> None:
        """Atualiza o snapshot exibido no submenu 'Capturar agora'."""
        self._profiles = list(profiles)
        if self._icon is not None:
            try:
                self._icon.update_menu()
            except Exception:
                pass

    def _make_capture_action(
        self, profile_id: str
    ) -> Callable[["pystray.Icon", "pystray.MenuItem"], None]:
        def _action(_icon: "pystray.Icon", _item: "pystray.MenuItem") -> None:
            self._on_capture_profile(profile_id)

        return _action

    def _build_menu_items(self) -> List["pystray.MenuItem"]:
        capture_items: List[pystray.MenuItem] = []
        for pid, name, hotkey, has_region in self._profiles:
            if has_region:
                label = f"{name} ({hotkey})" if hotkey else name
                capture_items.append(
                    pystray.MenuItem(label, self._make_capture_action(pid))
                )
            else:
                capture_items.append(
                    pystray.MenuItem(f"{name} (sem área)", None, enabled=False)
                )

        if not capture_items:
            capture_items.append(
                pystray.MenuItem("Nenhum perfil disponível", None, enabled=False)
            )

        return [
            pystray.MenuItem(
                f"Abrir {self._app_name}",
                lambda _icon, _item: self._on_show(),
                default=True,
            ),
            pystray.MenuItem(
                "Capturar agora",
                pystray.Menu(*capture_items),
            ),
            pystray.MenuItem(
                "Configurações",
                lambda _icon, _item: self._on_open_settings(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Sair",
                lambda _icon, _item: self._on_exit(),
            ),
        ]

    def start(self) -> bool:
        """Inicia o ícone na bandeja em background. Retorna False se indisponível."""
        if pystray is None:
            return False
        if self._icon is not None:
            return True

        try:
            image = create_tray_icon_image(size=128)
            menu = pystray.Menu(self._build_menu_items)
            self._icon = pystray.Icon(
                self._app_name,
                image,
                f"{self._app_name} — Captura de Tela",
                menu,
            )
            self._thread = threading.Thread(target=self._icon.run, daemon=True)
            self._thread.start()
            return True
        except Exception:
            self._icon = None
            return False

    def notify(self, title: str, message: str) -> None:
        """Exibe uma notificação discreta do sistema, se suportado."""
        icon = self._icon
        if icon is None or not getattr(icon, "HAS_NOTIFICATION", False):
            return
        try:
            icon.notify(message, title=title)
        except Exception:
            pass

    def stop(self) -> None:
        """Remove o ícone da bandeja e encerra o loop do pystray."""
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
