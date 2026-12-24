"""Parser puro de LinkedIn (publicaciones de página/empresa, vista pública): datos de la página -> PostMetrics.

Forma verificada contra páginas reales (texto, imagen y video). El HTML público trae un <script type="application/ld+json">
con el post PRINCIPAL en la raíz:
  {"@type": "SocialMediaPosting" | "VideoObject" | ..., "datePublished": "2026-12-12T19:25:01.063Z",
   "commentCount": 0,
   "interactionStatistic": [{"interactionType": ".../LikeAction", "userInteractionCount": 36},
                            {"interactionType": ".../CommentAction", "userInteractionCount": 0}]}
CUIDADO: dentro de ese JSON puede haber otros `interactionStatistic` anidados (el autor con FollowAction, el
video con LikeAction=0). Solo vale el de la raíz. La página además lista posts "relacionados" con sus propios
contadores: lo visible se lee SOLO de la tarjeta cuyo data-activity-urn es el del link.
Sin sesión LinkedIn no entrega compartidos ni vistas: quedan en None. ME GUSTA = total de reacciones.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from ...domain.errors import DataNotFound
from ...domain.models import Platform, PostMetrics

_ACTIVITY_ID = re.compile(r"(?:urn:li:(?:activity|ugcPost|share):|activity[-:])(\d{15,20})")
_BARE_ID = re.compile(r"(?<!\d)(\d{18,20})(?!\d)")
_UNAVAILABLE_TITLES = ("página no encontrada", "page not found", "esta página no existe", "this page doesn't exist",
                       "publicación no disponible", "post unavailable", "contenido no disponible")


def activity_id_from_url(url: str) -> str | None:
    m = _ACTIVITY_ID.search(url) or _BARE_ID.search(url)
    return m.group(1) if m else None


def is_unavailable_title(title: str) -> bool:
    lowered = (title or "").lower()
    return any(t in lowered for t in _UNAVAILABLE_TITLES)


def _count(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        n = int(str(value).replace(",", "").replace(".", "")) if isinstance(value, str) else int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def _roots(raw_ld: list[str]) -> list[dict]:
    out: list[dict] = []
    for raw in raw_ld:
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = doc.get("@graph", [doc]) if isinstance(doc, dict) else doc
        out.extend(i for i in items if isinstance(i, dict))
    return out


def primary_posting(raw_ld: list[str]) -> dict | None:
    """El objeto raíz que lleva las estadísticas de interacción del post (lista, no la del autor)."""
    for root in _roots(raw_ld):
        stats = root.get("interactionStatistic")
        if isinstance(stats, list) and stats:
            return root
    return None


def _stat(stats: list, kind: str) -> int | None:
    for s in stats:
        if isinstance(s, dict) and kind.lower() in str(s.get("interactionType", "")).lower():
            return _count(s.get("userInteractionCount"))
    return None


def parse_posting(posting: dict | None, visible_reactions: object, visible_comments: object, url: str,
                  captured_at: datetime, urn: str | None = None) -> PostMetrics:
    """`visible_*` = contadores de la tarjeta del post principal (respaldo y verificación del JSON)."""
    stats = (posting or {}).get("interactionStatistic") or []
    json_likes = _stat(stats, "LikeAction")
    json_comments = _stat(stats, "CommentAction")
    if json_comments is None and posting:
        json_comments = _count(posting.get("commentCount"))
    vis_likes, vis_comments = _count(visible_reactions), _count(visible_comments)

    likes = json_likes if json_likes is not None else vis_likes
    comments = json_comments if json_comments is not None else vis_comments
    # LinkedIn solo pinta el contador de comentarios cuando hay alguno: ausencia visible + JSON válido = 0.
    mismatch = {}
    if json_likes is not None and vis_likes is not None and json_likes != vis_likes:
        mismatch["likes"] = {"json": json_likes, "visible": vis_likes}
    if json_comments is not None and vis_comments is not None and json_comments != vis_comments:
        mismatch["comments"] = {"json": json_comments, "visible": vis_comments}

    metrics = PostMetrics(
        platform=Platform.LINKEDIN, url=url, captured_at=captured_at,
        likes=likes, comments=comments, shares=None, views=None,
        published_at=_published(posting),
        extra={
            "source": "json_ld" if json_likes is not None else ("visible" if vis_likes is not None else None),
            "type": (posting or {}).get("@type"), "activity_urn": urn,
            "mismatch": mismatch or None,
        },
    )
    if not metrics.has_any_metric():
        raise DataNotFound("LinkedIn: sin interactionStatistic ni contadores visibles del post",
                           has_posting=posting is not None, urn=urn)
    return metrics


def _published(posting: dict | None) -> datetime | None:
    raw = (posting or {}).get("datePublished")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None
