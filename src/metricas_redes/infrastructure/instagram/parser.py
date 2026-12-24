"""Parser puro de Instagram (sin sesión): bloques JSON de la página -> PostMetrics. Sin navegador, fácil de testear.

Forma verificada contra páginas reales (posts, carruseles y reels públicos). Dentro de un
<script type="application/json"> cuelga, a profundidad variable, un objeto "media" que se reconoce porque su
`code` es el shortcode del link y trae `like_count`/`comment_count`:
  {"code": "DgsmU2_jM5q", "taken_at": 1796752900, "media_type": 2, "product_type": "clips",
   "like_count": 5, "comment_count": 0, "like_and_view_counts_disabled": false,
   "user": {"username": "agrokasa.peru"}, ...}
Si la ficha individual omite las reproducciones, el recolector puede buscarlas en la pestaña Reels.
Si el autor oculta los "Me gusta", llega like_and_view_counts_disabled=true y/o like_count=-1: se informa como None.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from ...domain.errors import DataNotFound
from ...domain.models import Platform, PostMetrics

_SHORTCODE = re.compile(r"/(?:p|reel|reels|tv)/([A-Za-z0-9_-]+)")
# Claves que, si Instagram llegara a entregarlas, contienen las reproducciones (se prueban en este orden).
_VIEW_KEYS = ("play_count", "ig_play_count", "view_count", "video_view_count", "video_play_count")
_UNAVAILABLE_TITLES = ("post no está disponible", "page isn't available", "page not found", "no está disponible",
                       "isn't available")
_MAX_DEPTH = 40


def shortcode_from_url(url: str) -> str | None:
    m = _SHORTCODE.search(url)
    return m.group(1) if m else None


def is_unavailable_title(title: str) -> bool:
    lowered = (title or "").lower()
    return any(t in lowered for t in _UNAVAILABLE_TITLES)


def find_media(docs: list, shortcode: str) -> dict | None:
    """Busca, en los JSON de la página, el objeto media cuyo `code` es el del link (no el de otro post sugerido)."""
    stack: list[tuple[object, int]] = [(d, 0) for d in docs]
    while stack:
        node, depth = stack.pop()
        if depth > _MAX_DEPTH:
            continue
        if isinstance(node, dict):
            if node.get("code") == shortcode and ("like_count" in node or "comment_count" in node):
                return node
            stack.extend((v, depth + 1) for v in node.values() if isinstance(v, (dict, list)))
        elif isinstance(node, list):
            stack.extend((v, depth + 1) for v in node if isinstance(v, (dict, list)))
    return None


def load_json_blobs(raw_blobs: list[str], shortcode: str) -> list:
    """Solo parsea los bloques que mencionan el shortcode (los demás pesan y no sirven)."""
    docs = []
    for raw in raw_blobs:
        if shortcode not in raw:
            continue
        try:
            docs.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return docs


def _count(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        n = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None  # -1 = oculto


def parse_reel_counter(text: str) -> tuple[int, bool] | None:
    """Lee el contador visible del mosaico y señala si viene abreviado."""
    text = " ".join(text.split()).lower()
    if re.fullmatch(r"[0-9]+", text):
        return int(text), False
    if re.fullmatch(r"[0-9]{1,3}(?:[. ][0-9]{3})+", text):
        return int(text.replace(".", "").replace(" ", "")), False
    match = re.fullmatch(r"([0-9]+)(?:[,.]([0-9]+))?\s*(mil|k|m)", text)
    if match is None:
        return None
    whole, fraction, unit = match.groups()
    multiplier = 1_000_000 if unit == "m" else 1000
    fraction = fraction or ""
    return int(whole + fraction) * multiplier // (10 ** len(fraction)), True


def parse_media(media: dict, url: str, captured_at: datetime) -> PostMetrics:
    hidden = bool(media.get("like_and_view_counts_disabled"))
    likes = None if hidden else _count(media.get("like_count"))
    comments = _count(media.get("comment_count"))
    views = next((v for v in (_count(media.get(k)) for k in _VIEW_KEYS) if v is not None), None)

    metrics = PostMetrics(
        platform=Platform.INSTAGRAM,
        url=url,
        captured_at=captured_at,
        likes=likes,
        comments=comments,
        shares=None,
        views=views,
        published_at=_taken_at(media.get("taken_at")),
        extra={
            "shortcode": media.get("code"),
            "kind": media.get("product_type"),
            "media_type": media.get("media_type"),
            "author": (media.get("user") or {}).get("username") if isinstance(media.get("user"), dict) else None,
            "likes_hidden": hidden,
        },
    )
    if not metrics.has_any_metric():
        raise DataNotFound("El media está pero sin ninguna métrica legible", media_keys=sorted(media)[:20],
                           likes_hidden=hidden)
    return metrics


def _taken_at(value: object) -> datetime | None:
    n = _count(value)
    return datetime.fromtimestamp(n, timezone.utc) if n else None
