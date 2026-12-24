from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

from ..application.collect_metrics import PacingPolicy, RetryPolicy

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "config.toml"


@dataclass(frozen=True)
class BrowserConfig:
    channel: str = "chrome"
    executable_path: str = ""
    headless: bool = True
    profile_dir: Path = PROJECT_ROOT / "data" / "perfil-navegador"
    # Perfil aparte con la sesión de Facebook, SOLO para leer comentarios. Con sesión, Facebook cambia el diseño de
    # las páginas y las métricas salen mal, así que el recolector nunca debe usar este perfil.
    facebook_comments_profile_dir: Path = PROJECT_ROOT / "data" / "perfil-navegador-fb"
    # Igual para TikTok (sin sesión pide un captcha) y LinkedIn (sin sesión muestra pocos comentarios).
    tiktok_comments_profile_dir: Path = PROJECT_ROOT / "data" / "perfil-navegador-tt"
    linkedin_comments_profile_dir: Path = PROJECT_ROOT / "data" / "perfil-navegador-li"
    locale: str = "es-PE"
    timezone: str = "America/Lima"
    timeout_ms: int = 45000
    block_heavy_resources: bool = True


@dataclass(frozen=True)
class Paths:
    logs: Path = PROJECT_ROOT / "logs"
    reports: Path = PROJECT_ROOT / "reports"
    artifacts: Path = PROJECT_ROOT / "artifacts"
    history: Path = PROJECT_ROOT / "data" / "historial.jsonl"
    output_dir: Path = PROJECT_ROOT / "salida"


@dataclass(frozen=True)
class Settings:
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    paths: Paths = field(default_factory=Paths)
    retry: RetryPolicy = field(default_factory=RetryPolicy)
    pacing: PacingPolicy = field(default_factory=PacingPolicy)
    max_consecutive_blocks: int = 3
    excel_save_every: int = 10
    tiktok_network_wait_ms: int = 4000
    facebook_likes_mode: str = "total"
    facebook_render_wait_ms: int = 8000
    instagram_render_wait_ms: int = 6000
    linkedin_render_wait_ms: int = 6000


def _build(cls, raw: dict, path_fields: tuple[str, ...] = ()):
    known = {f.name for f in fields(cls)}
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"Claves desconocidas en la sección de {cls.__name__}: {sorted(unknown)}")
    values = {k: (PROJECT_ROOT / v if k in path_fields and not Path(v).is_absolute() else v) for k, v in raw.items()}
    values = {k: (Path(v) if k in path_fields else v) for k, v in values.items()}
    return cls(**values)


def load_settings(path: Path | None = None) -> Settings:
    path = path or DEFAULT_CONFIG
    raw = tomllib.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return Settings(
        browser=_build(BrowserConfig, raw.get("browser", {}), ("profile_dir", "facebook_comments_profile_dir", "tiktok_comments_profile_dir",
                                                                 "linkedin_comments_profile_dir")),
        paths=_build(Paths, raw.get("paths", {}), tuple(f.name for f in fields(Paths))),
        retry=_build(RetryPolicy, raw.get("retry", {})),
        pacing=_build(PacingPolicy, raw.get("pacing", {})),
        max_consecutive_blocks=raw.get("safety", {}).get("max_consecutive_blocks", 3),
        excel_save_every=raw.get("excel", {}).get("save_every", 10),
        tiktok_network_wait_ms=raw.get("tiktok", {}).get("network_wait_ms", 4000),
        facebook_likes_mode=raw.get("facebook", {}).get("likes_mode", "total"),
        facebook_render_wait_ms=raw.get("facebook", {}).get("render_wait_ms", 8000),
        instagram_render_wait_ms=raw.get("instagram", {}).get("render_wait_ms", 6000),
        linkedin_render_wait_ms=raw.get("linkedin", {}).get("render_wait_ms", 6000),
    )
