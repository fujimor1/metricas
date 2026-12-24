"""Parser puro de TikTok: dict (JSON de la página) -> PostMetrics. Sin navegador, fácil de testear.

Forma del JSON (verificada contra una página real):
  detail = {"statusCode": 0, "statusMsg": "", "itemInfo": {"itemStruct": {
      "id": "...", "createTime": 1796676790, "author": {"uniqueId": "..."},
      "statsV2": {"diggCount": "6", "shareCount": "2", "commentCount": "0", "playCount": "266",
                  "collectCount": "0", "repostCount": "0"},
      "stats":   {... mismos números, algunos como int ...}}}}
`statsV2` viene como texto (no pierde precisión en cifras grandes), por eso se prefiere.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from ...domain.errors import DataNotFound, PostUnavailable
from ...domain.models import Platform, PostMetrics

_VIDEO_ID = re.compile(r"/(?:video|photo)/(\d+)")


def video_id_from_url(url: str) -> str | None:
    m = _VIDEO_ID.search(url)
    return m.group(1) if m else None


def _to_int(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def parse_video_detail(detail: dict, url: str, captured_at: datetime) -> PostMetrics:
    status = detail.get("statusCode", 0)
    if status not in (0, None):
        raise PostUnavailable(f"TikTok respondió statusCode={status} ({detail.get('statusMsg') or 'sin mensaje'})",
                              status_code=status)

    item = (detail.get("itemInfo") or {}).get("itemStruct")
    if not item:
        raise DataNotFound("No existe itemInfo.itemStruct en la respuesta de TikTok")

    stats = item.get("statsV2") or item.get("stats")
    if not stats:
        raise DataNotFound("El item no trae stats/statsV2", item_keys=sorted(item)[:15])

    metrics = PostMetrics(
        platform=Platform.TIKTOK,
        url=url,
        captured_at=captured_at,
        likes=_to_int(stats.get("diggCount")),
        comments=_to_int(stats.get("commentCount")),
        shares=_to_int(stats.get("shareCount")),
        views=_to_int(stats.get("playCount")),
        saves=_to_int(stats.get("collectCount")),
        published_at=_created(item.get("createTime")),
        extra={
            "video_id": item.get("id"),
            "author": _author(item.get("author")),
            "reposts": _to_int(stats.get("repostCount")),
        },
    )
    if not metrics.has_any_metric():
        raise DataNotFound("stats presente pero sin ninguna métrica reconocible", stats_keys=sorted(stats))
    return metrics


def _created(value: object) -> datetime | None:
    ts = _to_int(value)
    return datetime.fromtimestamp(ts, timezone.utc) if ts else None


def _author(author: object) -> str | None:
    if isinstance(author, dict):
        return author.get("uniqueId")
    return author if isinstance(author, str) else None
