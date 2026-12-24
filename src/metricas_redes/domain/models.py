"""Entidades del dominio. No dependen de Playwright, Excel ni de ninguna librería externa."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Platform(str, Enum):
    TIKTOK = "tiktok"
    FACEBOOK = "facebook"
    INSTAGRAM = "instagram"
    LINKEDIN = "linkedin"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class PostRef:
    """Una publicación a medir = una fila de la tabla."""

    sheet: str
    row: int
    url: str
    owner: str = ""  # ID_EMPRESA; solo sirve para leer mejor los logs


@dataclass(frozen=True)
class PostMetrics:
    """Métricas de una publicación en un instante. Un campo None = la plataforma no lo entrega."""

    platform: Platform
    url: str
    captured_at: datetime
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    views: int | None = None
    saves: int | None = None
    # Facebook: {"love": 3, "haha": 1, ...}. Claves: ver REACTION_KEYS en el Excel.
    reactions: dict[str, int] = field(default_factory=dict)
    published_at: datetime | None = None
    # Datos auxiliares (autor, id del video...). Útiles para diagnóstico y para crecer sin tocar el modelo.
    extra: dict[str, object] = field(default_factory=dict)

    def has_any_metric(self) -> bool:
        return any(v is not None for v in (self.likes, self.comments, self.shares, self.views))
