"""Lectura de comentarios en las páginas de Facebook e Instagram."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from .facebook.parser import walk
from .instagram.parser import shortcode_from_url

_LIMA = timezone(timedelta(hours=-5))

INSTAGRAM_COMMENTS = r"""code => {
    const result = [];
    for (const link of document.querySelectorAll('a[href*="/c/"]')) {
        const match = new URL(link.href).pathname.match(/\/(?:p|reel)\/([^/]+)\/c\/(\d+)(?:\/r\/(\d+))?\/?$/);
        if (!match || match[1] !== code) continue;
        const time = link.querySelector('time');
        if (!time) continue;
        for (let box = link.parentElement, level = 0; box && level < 7; box = box.parentElement, level++) {
            if (box.querySelectorAll('time').length !== 1) break;
            const author = [...box.querySelectorAll('a[href]')].find(a =>
                a.innerText.trim() && /^\/[\w.]+\/$/.test(new URL(a.href).pathname)
            );
            if (!author) continue;
            const text = [...box.querySelectorAll('span[dir="auto"], div[dir="auto"], span[dir="ltr"]')].find(el =>
                !el.contains(author) && !author.contains(el) && !el.contains(link)
                && !link.contains(el) && !el.closest('button, [role="button"], time')
                && (author.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)
                && el.innerText.trim()
            );
            if (text) {
                result.push([match[3] || match[2], author.innerText.trim(), text.innerText.trim(), time.dateTime]);
                break;
            }
        }
    }
    return result;
}"""


# Respaldo de Facebook cuando el JSON no trae comentarios (p. ej. permalink.php, que muestra el post dentro de un
# listado): el post pedido es el primer artículo y sus comentarios son los artículos "Comentario de ..." que le
# siguen, hasta el próximo post.
FACEBOOK_DOM_COMMENTS = r"""onlyFirst => {
    const out = [];
    // Con sesión, Facebook abre el post en una ventana o panel propio: ahí todos los comentarios visibles son suyos.
    const logged = !!document.querySelector('[aria-label="Cuenta"], [aria-label="Tu perfil"]');
    onlyFirst = onlyFirst && !logged;
    let inFirst = !onlyFirst, seen = 0;
    const HEADER = [/^[·•\u00a0\s]+$/, /\d{4} a las /, /^(\d+\s?(sem|min|h|d|s|a|m)\b|hace |ayer|ahora)/i,
        /^(del autor|Autor|(Top )?Fan( destacado| en ascenso)?|Seguir|Colaborador.*|Editado|Fijado|Destacado|Superfan.*)$/i];
    const STOP = /^(Responder|Me gusta|Compartir|Ocultar|Editar|Eliminar|Traducir|Ver traducción|Ver (las |los )?\d*.*respuestas?.*)$/i;
    for (const art of document.querySelectorAll('[role="article"]')) {
        const label = art.getAttribute('aria-label') || '';
        const isComment = label.startsWith('Comentario de ') || label.startsWith('Respuesta de ');
        if (isComment && art.offsetParent === null) continue;  // de posts no abiertos
        if (!isComment) {
            if (art.parentElement && art.parentElement.closest('[role="article"]')) continue;
            seen += 1;
            if (onlyFirst) inFirst = seen === 1;
            continue;
        }
        if (!inFirst) continue;
        // Facebook pinta los emojis como imágenes: se devuelven a texto. Las imágenes grandes son stickers, GIF o fotos.
        const giphy = /GIPHY/.test(art.innerText);
        const attachments = [];
        for (const img of art.querySelectorAll('img')) {
            const alt = (img.alt || '').trim(), size = Math.max(img.width, img.height);
            if (alt && size <= 34 && /[^\x00-\x7F]/.test(alt)) { img.replaceWith(document.createTextNode(alt)); continue; }
            if (size >= 60) attachments.push(giphy || /gif/i.test(alt) ? '[GIF]'
                : /sticker|avatar|\[newsfeed\]/i.test(alt) ? '[Sticker]' : '[Imagen]');
        }
        if (art.querySelector('video')) attachments.push('[Video]');
        const lines = art.innerText.split('\n').map(s => s.trim()).filter(Boolean);
        const author = label.replace(/^(Comentario|Respuesta) de /, '').replace(/ a(l| la) (comentario|respuesta) de .*$/, '')
            .replace(/ hace .*$/, '');
        let start = lines.indexOf(author) + 1;
        while (start < lines.length && HEADER.some(r => r.test(lines[start]))) start += 1;
        let end = start;
        while (end < lines.length && !STOP.test(lines[end]) && lines[end] !== 'GIPHY') end += 1;
        const when = lines.find(s => /\d{4} a las /.test(s)) || '';
        const body = [lines.slice(start, end).join(' ').trim(), ...attachments].filter(Boolean).join(' ');
        if (body) out.push([author + '|' + body.slice(0, 40) + '|' + when, author, body, when]);
    }
    return out;
}"""

_MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}


def parse_facebook_date(text: str) -> datetime | None:
    """'sábado, 21 de noviembre de 2026 a las 9:39 am' -> datetime (hora de Lima, tal como la muestra la página)."""
    match = re.search(r"(\d{1,2}) de (\w+) de (\d{4}) a las (\d{1,2}):(\d{2})\W*([ap])", text, re.I)
    if not match:
        return None
    day, month, year, hour, minute, ampm = match.groups()
    month_number = _MESES.get(month.lower())
    if month_number is None:
        return None
    hour = int(hour) % 12 + (12 if ampm.lower() == "p" else 0)
    return datetime(int(year), month_number, int(day), hour, int(minute))


def facebook_video_id(url: str) -> str | None:
    parsed = urlsplit(url)
    match = re.search(r"/(?:reel|videos)/(\d+)(?:/|$)", parsed.path)
    candidate = match[1] if match else parse_qs(parsed.query).get("v", [""])[0]
    return candidate if candidate.isascii() and candidate.isdigit() else None


def _post_key(url: str) -> str | None:
    parsed = urlsplit(url)
    match = re.search(r"/posts/([^/]+)", parsed.path)
    return match[1] if match else parse_qs(parsed.query).get("story_fbid", [None])[0]


_STORY_TOKEN = re.compile(r'"initialRouteInfo".{0,6000}?"story_token":"(pfbid\w+)"', re.S)


def _canonical_post_keys(blobs: list[str], post_key: str) -> set[str]:
    """Facebook escribe el mismo post con distintos `pfbid` (el del link no es el que usa dentro de sus datos).
    El `story_token` de la ruta de la página sí coincide con el de los comentarios."""
    keys = {post_key}
    for raw in blobs:
        if "initialRouteInfo" in raw and (match := _STORY_TOKEN.search(raw)):
            keys.add(match[1])
            break
    return keys


def facebook_comments(blobs: list[str], url: str) -> list[tuple[str, str, str, datetime | None]]:
    video_id, post_key = facebook_video_id(url), _post_key(url)
    if video_id is None and post_key is None:
        return []
    post_keys = _canonical_post_keys(blobs, post_key) if post_key else set()
    comments = {}
    for raw in blobs:
        if "comment_list_renderer" not in raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for node in walk(data):
            renderer = node.get("comment_list_renderer")
            if not isinstance(renderer, dict):
                continue
            feedback = renderer.get("feedback") or {}
            video = node.get("associated_video") or {}
            if video_id:
                if str(video.get("id")) != video_id:
                    continue
            elif _post_key(feedback.get("url") or "") not in post_keys:
                continue
            instance = feedback.get("comment_rendering_instance_for_feed_location") or {}
            for edge in (instance.get("comments") or {}).get("edges") or []:
                comment = edge.get("node") or {}
                key = comment.get("id")
                author = (comment.get("author") or {}).get("name")
                body = (comment.get("body") or {}).get("text")
                if key and author and isinstance(body, str) and body.strip():
                    time = comment.get("created_time")
                    date = datetime.fromtimestamp(time, _LIMA).replace(tzinfo=None) if isinstance(time, int) else None
                    comments[key] = (key, author, body, date)
    return list(comments.values())


def tiktok_comments(payloads: list[dict]) -> list[tuple[str, str, str, datetime | None]]:
    """Comentarios y respuestas desde las respuestas JSON de /api/comment/list/ y /api/comment/list/reply/."""
    comments = {}
    for payload in payloads:
        for item in payload.get("comments") or []:
            for node in (item, *(item.get("reply_comment") or [])):  # TikTok a veces anida respuestas en el comentario
                cid = str(node.get("cid") or "")
                user = node.get("user") or {}
                author = user.get("nickname") or user.get("unique_id")
                text = (node.get("text") or "").strip()
                attachments = []
                if node.get("image_list") or node.get("comment_image"):
                    attachments.append("[Imagen]")
                if node.get("sticker"):
                    attachments.append("[Sticker]")
                body = " ".join(part for part in (text, *attachments) if part)
                if cid and author and body:
                    stamp = node.get("create_time")
                    date = datetime.fromtimestamp(stamp, _LIMA).replace(tzinfo=None) if isinstance(stamp, int) else None
                    comments[cid] = (cid, author, body, date)
    return list(comments.values())


# LinkedIn, vista pública: cada comentario es un `section.comment` (autor, texto y antigüedad).
LINKEDIN_COMMENTS = r"""() => [...document.querySelectorAll('section.comment')].map(s => {
    const author = s.querySelector('a.comment__author, .comment__header a');
    const body = s.querySelector('.attributed-text-segment-list__content, p');
    const text = (body ? body.innerText : '').trim();
    const attachments = [...s.querySelectorAll('.comment__body img')]
        .filter(i => !/avatar|profile|ghost|emoji/i.test((i.className || '') + (i.alt || '')) && Math.max(i.width, i.height) >= 60)
        .map(() => '[Imagen]');
    return [(author ? author.innerText : '').trim(), [text, ...attachments].filter(Boolean).join(' ')];
}).filter(c => c[0] && c[1])"""


# LinkedIn con sesión: clases ofuscadas; cada comentario (y respuesta) tiene el botón "Ver más opciones para el comentario de X".
LINKEDIN_SESSION_COMMENTS = r"""() => {
    const SEL = "[aria-label^='Ver más opciones para el comentario de']";
    const TIME = /^(hace )?\d+\s*(s|seg|segundos?|min|minutos?|h|horas?|d|días?|sem|semanas?|mes(es)?|a|años?)(\s|$)/i;
    const STOP = /^(\d+\s+reacci(ón|ones)|\d+|Recomendar|Responder|Me gusta|Cargar|Ver \d+)/i;
    const SKIP = /^(Seguir|Mostrar traducción|Mostrar original|Editado|Autor|Enviar)$/i;
    return [...document.querySelectorAll(SEL)].map(b => {
        let e = b;
        while (e.parentElement && e.parentElement.querySelectorAll(SEL).length <= 1) e = e.parentElement;
        const author = b.getAttribute('aria-label').replace('Ver más opciones para el comentario de ', '').trim();
        const lines = e.innerText.split('\n').map(s => s.trim()).filter(Boolean);
        const at = lines.findIndex(l => TIME.test(l));
        const body = [];
        for (const l of lines.slice(at + 1)) {
            if (STOP.test(l)) break;
            if (!SKIP.test(l)) body.push(l);
        }
        const media = [...e.querySelectorAll('img')].filter(i => i.width >= 120 && i.height >= 80).map(() => '[Imagen]');
        return [author, [body.join(' '), ...media].filter(Boolean).join(' ')];
    }).filter(c => c[0] && c[1]);
}"""


def read_visible_comments(page, platform: str, url: str) -> list[tuple[str, str, str, datetime | None]]:
    if platform == "facebook":
        blobs = page.locator('script[type="application/json"]').all_text_contents()
        dom = [(key, author, body, parse_facebook_date(when))
               for key, author, body, when in page.evaluate(FACEBOOK_DOM_COMMENTS, facebook_video_id(url) is None)]
        from_json = facebook_comments(blobs, url)

        def norm(text: str) -> str:
            return re.sub(r"\W+", "", text).lower()

        result = list(dom)
        for record in from_json:  # el JSON aporta lo que el HTML no mostró; el mismo comentario no se repite
            body = norm(record[2])
            if not any(r[1] == record[1] and (norm(r[2]).startswith(body) or body.startswith(norm(r[2])))
                       for r in dom):
                result.append(record)
        return result

    if platform == "linkedin":
        found = page.evaluate(LINKEDIN_SESSION_COMMENTS) or page.evaluate(LINKEDIN_COMMENTS)
        return [(f"{author}|{body[:60]}", author, body, None) for author, body in found]

    code = shortcode_from_url(url)
    if code is None:
        return []
    comments = {}
    for key, author, body, timestamp in page.evaluate(INSTAGRAM_COMMENTS, code):
        try:
            date = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(_LIMA).replace(tzinfo=None)
        except ValueError:
            date = None
        comments[key] = (key, author, body, date)
    return list(comments.values())
