import json
import os
import shutil
import sys
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple


def get_default_config_path(app_name: str = "Lince") -> Path:
    """Retorna o caminho gravável do config.json no perfil do usuário."""
    if sys.platform == "win32":
        base_dir = Path(
            os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")
        )
    elif sys.platform == "darwin":
        base_dir = Path.home() / "Library" / "Application Support"
    else:
        base_dir = Path(
            os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")
        )

    return base_dir / app_name / "config.json"


@dataclass
class CaptureRegion:
    x: int
    y: int
    width: int
    height: int

    def is_valid(self) -> bool:
        return (
            isinstance(self.x, int)
            and isinstance(self.y, int)
            and isinstance(self.width, int)
            and isinstance(self.height, int)
            and self.width >= 5
            and self.height >= 5
        )

    def format_label(self) -> str:
        if not self.is_valid():
            return "Área não definida"
        return f"{self.width}×{self.height} px em ({self.x}, {self.y})"

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> Optional["CaptureRegion"]:
        if not isinstance(data, dict):
            return None
        try:
            region = cls(
                x=int(data["x"]),
                y=int(data["y"]),
                width=int(data["width"]),
                height=int(data["height"]),
            )
            return region if region.is_valid() else None
        except (KeyError, TypeError, ValueError):
            return None


@dataclass
class CaptureProfile:
    id: str
    name: str
    hotkey: str = ""
    region: Optional[CaptureRegion] = None
    enabled: bool = True

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "hotkey": self.hotkey,
            "region": asdict(self.region) if self.region else None,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CaptureProfile":
        if not isinstance(data, dict):
            raise ValueError("Perfil inválido no arquivo de configuração.")
        profile_id = str(data.get("id") or uuid.uuid4().hex[:8])
        name = str(data.get("name") or "Captura sem nome").strip()
        hotkey = str(data.get("hotkey") or "").strip()
        region = CaptureRegion.from_dict(data.get("region"))
        enabled = bool(data.get("enabled", True))
        return cls(
            id=profile_id,
            name=name,
            hotkey=hotkey,
            region=region,
            enabled=enabled,
        )


@dataclass
class AppConfig:
    output_dir: str
    save_to_disk: bool = True
    copy_to_clipboard: bool = True
    hide_during_selection: bool = True
    minimize_to_tray: bool = True
    profiles: List[CaptureProfile] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "output_dir": self.output_dir,
            "save_to_disk": self.save_to_disk,
            "copy_to_clipboard": self.copy_to_clipboard,
            "hide_during_selection": self.hide_during_selection,
            "minimize_to_tray": self.minimize_to_tray,
            "profiles": [p.to_dict() for p in self.profiles],
        }


class ConfigManager:
    """Gerencia leitura, migração, validação e escrita atômica do config.json."""

    def __init__(
        self,
        config_path: Optional[str] = None,
        app_name: str = "Lince",
    ) -> None:
        self.app_name = app_name
        self._is_default_path = config_path is None
        self.config_path = (
            Path(config_path)
            if config_path is not None
            else get_default_config_path(app_name)
        )

    def _migrate_legacy_config_if_needed(self) -> None:
        """Copia um config.json antigo da pasta do projeto (apenas fora de .exe)."""
        if self.config_path.exists() or getattr(sys, "frozen", False):
            return

        legacy_path = Path(__file__).resolve().parent / "config.json"
        if legacy_path.exists() and legacy_path.resolve() != self.config_path.resolve():
            try:
                self.config_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy_path, self.config_path)
            except OSError:
                pass

    def create_default_config(self) -> AppConfig:
        default_pictures = Path.home() / "Pictures" / self.app_name
        return AppConfig(
            output_dir=str(default_pictures),
            save_to_disk=True,
            copy_to_clipboard=True,
            hide_during_selection=True,
            minimize_to_tray=True,
            profiles=[
                CaptureProfile(
                    id=uuid.uuid4().hex[:8],
                    name="Print 1 (Área Principal)",
                    hotkey="Shift+Win+A",
                    region=None,
                    enabled=True,
                ),
                CaptureProfile(
                    id=uuid.uuid4().hex[:8],
                    name="Print 2 (Secundário)",
                    hotkey="Ctrl+Shift+S",
                    region=None,
                    enabled=True,
                ),
            ],
        )

    def load(self) -> Tuple[AppConfig, Optional[str]]:
        """Carrega config.json. Trata ausência ou corrupção sem travar o app."""
        if self._is_default_path:
            self._migrate_legacy_config_if_needed()

        if not self.config_path.exists():
            default_cfg = self.create_default_config()
            try:
                self.save(default_cfg)
            except OSError as exc:
                return default_cfg, f"Não foi possível criar {self.config_path}: {exc}"
            return default_cfg, None

        try:
            raw_text = self.config_path.read_text(encoding="utf-8")
            data = json.loads(raw_text)
            if not isinstance(data, dict):
                raise ValueError("A raiz do JSON deve ser um objeto.")

            output_dir = str(
                data.get("output_dir") or (Path.home() / "Pictures" / self.app_name)
            )
            save_to_disk = bool(data.get("save_to_disk", True))
            copy_to_clipboard = bool(data.get("copy_to_clipboard", True))
            hide_during_selection = bool(data.get("hide_during_selection", True))
            minimize_to_tray = bool(data.get("minimize_to_tray", True))

            raw_profiles = data.get("profiles")
            if not isinstance(raw_profiles, list) or len(raw_profiles) == 0:
                raise ValueError("Lista de perfis ausente ou vazia.")

            profiles = [CaptureProfile.from_dict(item) for item in raw_profiles]
            return (
                AppConfig(
                    output_dir=output_dir,
                    save_to_disk=save_to_disk,
                    copy_to_clipboard=copy_to_clipboard,
                    hide_during_selection=hide_during_selection,
                    minimize_to_tray=minimize_to_tray,
                    profiles=profiles,
                ),
                None,
            )

        except (json.JSONDecodeError, ValueError, KeyError, OSError) as exc:
            backup_path = self.config_path.with_name(
                f"{self.config_path.name}.corrupted.bak"
            )
            try:
                shutil.copy2(self.config_path, backup_path)
            except OSError:
                pass

            default_cfg = self.create_default_config()
            try:
                self.save(default_cfg)
            except OSError:
                pass

            warning = (
                f"Arquivo de configuração corrompido ({exc}). "
                f"Backup salvo em '{backup_path.name}' e padrões restaurados."
            )
            return default_cfg, warning

    def save(self, config: AppConfig) -> None:
        """Grava a configuração de forma atômica para evitar corrupção."""
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.config_path.with_name(f"{self.config_path.name}.tmp")
        payload = json.dumps(config.to_dict(), ensure_ascii=False, indent=2)
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.config_path)
