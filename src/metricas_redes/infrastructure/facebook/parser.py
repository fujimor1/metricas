"""Parser puro de Facebook (sin navegador).

Facebook, sin sesión, entrega la misma publicación por DOS vías que se cruzan entre sí:
  * JSON incrustado (<script type="application/json">): cifras EXACTAS, pero mezcla varias publicaciones
    (el post pedido + "publicaciones recientes"/reels relacionados) y no trae un ID que las ligue al link.
  * Texto visible: cifras a veces redondeadas ("4,3 mil"), pero es inequívocamente la del post pedido.
Estrategia: el texto visible IDENTIFICA cuál bloque del JSON es el correcto; el JSON aporta la cifra exacta.
Si no hay coincidencia, se usa la cifra visible marcada como aproximada (nunca se inventa un dato).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterator

from ...domain.errors import DataNotFound

# Nombre localizado en el JSON (es) -> clave interna. Las claves coinciden con REACTION_COLUMNS del Excel.
REACTION_NAMES = {
    "me gusta": "like", "me encanta": "love", "me importa": "care", "me divierte": "haha",
    "me asombra": "wow", "me entristece": "sad", "me enoja": "angry",
}

_NUM = r"\d+(?:[.,]\d+)*(?:[\s ]+(?:mil|M)\b)?"
_NUM_ONLY = re.compile(rf"^\s*({_NUM})\s*$", re.I)
_RE_REACTIONS = re.compile(rf"Todas las reacciones:\s*({_NUM})", re.I)
_RE_SHARES = re.compile(rf"({_NUM})\s+(?:vez|veces)\s+compartid", re.I)
_RE_COMMENTS = re.compile(rf"({_NUM})\s+comentarios?\b", re.I)
_RE_VIEWS = re.compile(rf"({_NUM})\s+(?:reproducciones|visualizaciones)", re.I)


@dataclass(frozen=True)
class ShownCount:
    """Cifra tal como la muestra la página. approx=True si venía abreviada ("4,3 mil")."""

    value: int
    approx: bool


def parse_count_text(text: str) -> ShownCount | None:
    m = _NUM_ONLY.match(text.replace(" ", " "))
    if not m:
        return None
    token = m.group(1).strip()
    suffix = re.search(r"\s(mil|M)$", token, re.I)
    if suffix:
        number = token[: suffix.start()].replace(",", ".")
        mult = 1000 if suffix.group(1).lower() == "mil" else 1_000_000
        return ShownCount(round(float(number) * mult), True)
    return ShownCount(int(re.sub(r"[.,]", "", token)), False)


def consistent(exact: int, shown: ShownCount) -> bool:
    """¿La cifra exacta del JSON puede ser la que la página muestra?"""
    if not shown.approx:
        return exact == shown.value
    return abs(exact - shown.value) <= max(0.06 * shown.value, 1)


# ----------------------------------------------------------------------------- JSON
def walk(obj: Any) -> Iterator[dict]:
    """Todos los dict del JSON, en orden de documento."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)


@dataclass
class PostFeedback:
    reactions: int
    shares: int | None
    comments: int | None
    breakdown: dict[str, int] = field(default_factory=dict)


def post_candidates(docs: list[Any]) -> list[PostFeedback]:
    out: list[PostFeedback] = []
    for doc in docs:
        for node in walk(doc):
            rc = node.get("reaction_count")
            if not (isinstance(rc, dict) and isinstance(rc.get("count"), int) and "comment_rendering_instance" in node):
                continue
            out.append(PostFeedback(
                reactions=rc["count"],
                shares=_dig(node, "share_count", "count"),
                comments=_comments_total(node),
                breakdown=_breakdown(node.get("top_reactions")),
            ))
    return out


def _comments_total(node: dict) -> int | None:
    for path in (("comments_count_summary_renderer", "feedback", "comment_rendering_instance", "comments", "total_count"),
                 ("comment_rendering_instance", "comments", "total_count")):
        value = _dig(node, *path)
        if isinstance(value, int):
            return value
    return None


def _breakdown(top_reactions: Any) -> dict[str, int]:
    result: dict[str, int] = {}
    for edge in (top_reactions or {}).get("edges", []):
        name = str(((edge.get("node") or {}).get("localized_name")) or "").strip().lower()
        key = REACTION_NAMES.get(name)
        if key and isinstance(edge.get("reaction_count"), int):
            result[key] = edge["reaction_count"]
    return result


def reel_reactor_counts(docs: list[Any]) -> list[int]:
    return [n["unified_reactors"]["count"] for d in docs for n in walk(d)
            if isinstance(n.get("unified_reactors"), dict) and isinstance(n["unified_reactors"].get("count"), int)]


def reel_comment_counts(docs: list[Any]) -> list[int]:
    return [n["total_comment_count"] for d in docs for n in walk(d) if isinstance(n.get("total_comment_count"), int)]


def _dig(obj: Any, *keys: str) -> Any:
    for k in keys:
        if not isinstance(obj, dict):
            return None
        obj = obj.get(k)
    return obj


# ----------------------------------------------------------------------------- texto visible
@dataclass
class VisibleCounts:
    reactions: ShownCount | None = None
    comments: ShownCount | None = None
    shares: ShownCount | None = None
    # Solo reels: los números de la barra lateral, en orden. Facebook OCULTA los que valen 0, así que pueden
    # ser 1, 2 o 3 y no se sabe cuál falta: resolve_reel lo decide con ayuda del JSON.
    numbers: list[ShownCount] = field(default_factory=list)


def parse_visible_post(body_text: str) -> VisibleCounts:
    """Solo mira lo anterior a 'Publicaciones recientes' (después hay OTRAS publicaciones)."""
    main = body_text.split("Publicaciones recientes")[0]
    return VisibleCounts(
        reactions=_first(_RE_REACTIONS, main),
        comments=_first(_RE_COMMENTS, main),
        shares=_first(_RE_SHARES, main),
    )


def parse_visible_reel(body_text: str) -> VisibleCounts:
    """La barra lateral de un reel muestra, justo antes de la línea 'Reels', hasta tres números seguidos:
    reacciones, comentarios, compartidos (los que valen 0 no se muestran)."""
    lines = [ln.strip() for ln in body_text.splitlines() if ln.strip()]
    for i, line in enumerate(lines):
        if line != "Reels":
            continue
        numbers: list[ShownCount] = []
        j = i - 1
        while j >= 0 and len(numbers) < 3 and (c := parse_count_text(lines[j])):
            numbers.insert(0, c)
            j -= 1
        if numbers:
            return VisibleCounts(reactions=numbers[0], numbers=numbers)
    return VisibleCounts()


def watch_play_count(docs: list[Any], video_id: str) -> int | None:
    """Solo el contador del video solicitado, nunca los de recomendaciones."""
    counts = set()
    for node in walk(docs):
        if str(node.get("id")) != video_id:
            continue
        for key in ("feedback", "video_view_count_renderer", "feedback", "play_count"):
            if not isinstance(node, dict):
                break
            node = node.get(key)
        if type(node) is int and node >= 0:
            counts.add(node)
    return counts.pop() if len(counts) == 1 else None


def parse_views(og_title: str) -> ShownCount | None:
    return _first(_RE_VIEWS, og_title or "")


def _first(pattern: re.Pattern, text: str) -> ShownCount | None:
    m = pattern.search(text.replace(" ", " "))
    return parse_count_text(m.group(1)) if m else None


# ----------------------------------------------------------------------------- selección
@dataclass
class Resolved:
    reactions: int
    comments: int | None
    shares: int | None
    views: int | None
    breakdown: dict[str, int]
    approximate: list[str]
    verified: bool


def resolve_post(docs: list[Any], visible: VisibleCounts, views: ShownCount | None) -> Resolved:
    candidates = post_candidates(docs)
    if not candidates and visible.reactions is None:
        raise DataNotFound("Sin bloques de feedback en el JSON ni reacciones visibles")

    chosen: PostFeedback | None = None
    verified = False
    if visible.reactions is not None:
        chosen = next((c for c in candidates if consistent(c.reactions, visible.reactions)), None)
        verified = chosen is not None
    elif candidates:
        chosen = candidates[0]  # post sin reacciones visibles: no hay con qué validar

    approximate: list[str] = []
    if chosen is None:  # el JSON no coincide con la página: se usa lo visible, marcado como aproximado
        v = visible.reactions
        return Resolved(v.value, _val(visible.comments), _val(visible.shares), _val(views), {},
                        ["likes", "comments", "shares"] if v.approx else [], verified=False)
    comments = chosen.comments if chosen.comments is not None else _val(visible.comments)
    shares = chosen.shares if chosen.shares is not None else _val(visible.shares)
    if views and views.approx:
        approximate.append("views")
    return Resolved(chosen.reactions, comments, shares, _val(views), chosen.breakdown, approximate, verified)


def resolve_reel(docs: list[Any], visible: VisibleCounts, views: ShownCount | None) -> Resolved:
    nums = visible.numbers
    if not nums:
        raise DataNotFound("No se encontró la barra de contadores del reel (reacciones/comentarios/compartidos)")
    approximate: list[str] = []
    reactors, comment_counts = reel_reactor_counts(docs), reel_comment_counts(docs)

    # Bloque de reacciones del reel pedido = el que coincide con la cifra visible. Su posición k enlaza con
    # el k-ésimo conteo de comentarios (verificado: ambas listas siguen el mismo orden de documento).
    k = next((i for i, r in enumerate(reactors) if consistent(r, nums[0])), None)
    reactions = reactors[k] if k is not None else nums[0].value
    if k is None and nums[0].approx:
        approximate.append("likes")
    paired = comment_counts[k] if k is not None and k < len(comment_counts) else None

    if len(nums) >= 3:
        comments, shares = _pick_comments(paired, comment_counts, nums[1], approximate), nums[2]
    elif len(nums) == 2:  # falta uno de los dos porque vale 0: ¿cuál?
        x = nums[1]
        if paired is not None and consistent(paired, x):
            comments, shares = paired, None            # el número es de comentarios; compartidos = 0
        elif paired == 0:
            comments, shares = 0, x                    # comentarios = 0; el número es de compartidos
        else:
            raise DataNotFound("Reel con 2 contadores visibles y no se pudo saber si son reacciones+comentarios "
                               "o reacciones+compartidos", visible=[n.value for n in nums], paired_comments=paired)
    else:  # solo reacciones visibles: comentarios y compartidos valen 0
        if paired not in (None, 0):
            raise DataNotFound("El JSON indica comentarios pero la página no los muestra", paired_comments=paired)
        comments, shares = 0, None

    if shares is not None and shares.approx:
        approximate.append("shares")
    if views and views.approx:
        approximate.append("views")
    return Resolved(reactions, comments, shares.value if shares else 0, _val(views), {}, approximate, verified=k is not None)


def _pick_comments(paired: int | None, all_counts: list[int], shown: ShownCount, approximate: list[str]) -> int:
    if paired is not None and consistent(paired, shown):
        return paired
    other = next((c for c in all_counts if consistent(c, shown)), None)
    if other is not None:
        return other
    if shown.approx:
        approximate.append("comments")
    return shown.value


def _val(shown: ShownCount | None) -> int | None:
    return shown.value if shown else None
