from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo
from playwright.sync_api import Error as PlaywrightError

import json

from ..infrastructure.comment_reader import facebook_video_id, read_visible_comments, tiktok_comments

_SOURCES = {"facebook.com": "Facebook", "instagram.com": "Instagram", "tiktok.com": "TikTok",
            "linkedin.com": "LinkedIn"}
_HEADERS = ("FECHA", "ID_EMPRESA", "ID_TÍTULO", "NOMBRE", "COMENTARIO",
            "SENTIMIENTO", "PALABRA CLAVE", "Enlace", "FUENTE")


def _platform(url: str) -> str | None:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower()
    return next((name for domain, name in _SOURCES.items()
                 if host == domain or host.endswith("." + domain)), None)


def _posts(paths: list[Path], selected: list[str]):
    seen = set()
    for path in paths:
        book = load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in book:
                rows = sheet.values
                headers = {str(value).strip().upper(): i for i, value in enumerate(next(rows, ()))}
                required = {"ID_EMPRESA", "ID_TÍTULO", "LINK"}
                date_col = headers.get("FECHA")
                if not required <= headers.keys():
                    continue
                for row in rows:
                    url = row[headers["LINK"]]
                    if not isinstance(url, str) or url in seen or (selected and url not in selected):
                        continue
                    platform = _platform(url)
                    if platform is None:
                        continue
                    seen.add(url)
                    posted = row[date_col] if date_col is not None else None
                    yield platform, url, row[headers["ID_EMPRESA"]], row[headers["ID_TÍTULO"]], posted
        finally:
            book.close()


_COMMENT_ARTICLES = ('xpath=//*[@role="article"][starts-with(@aria-label, "Comentario de ")]')
_MORE_COMMENTS = ("Ver más comentarios", "Ver comentarios anteriores", "Ver los comentarios anteriores",
                  "Ver comentarios ocultos", "View more comments", "View previous comments")
# Abre todas las respuestas visibles ("Ver 2 respuestas", "Ver las 3 respuestas anteriores"...). Devuelve cuántas abrió.
_OPEN_REPLIES_JS = """() => {
    let opened = 0;
    for (const b of document.querySelectorAll('[role="button"]')) {
        if (b.offsetParent !== null && /^Ver (las |los )?(\\d+[\\s\\u00a0]*)?(respuestas?|más respuestas)/i.test(b.innerText.trim())) {
            b.click(); opened += 1;
        }
    }
    return opened;
}"""
# Baja el contenedor con scroll que tiene los comentarios visibles (ventana del post o panel del reel).
_SCROLL_COMMENTS_JS = """() => {
    const arts = [...document.querySelectorAll('[role="article"][aria-label^="Comentario de "]')]
        .filter(a => a.offsetParent !== null);
    if (!arts.length) return 0;
    let box = arts[arts.length - 1].parentElement;
    while (box && !(box.scrollHeight > box.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(box).overflowY)))
        box = box.parentElement;
    if (box) box.scrollTop = box.scrollHeight;
    return arts.length;
}"""


def _expand_facebook(page, is_video: bool, max_rounds: int = 60) -> None:
    """Con sesión, Facebook carga los comentarios por tandas: abre el panel (reels), baja el contenedor de los
    comentarios y pulsa "Ver más comentarios" si aparece, hasta que dejan de llegar (o se alcanza el tope).
    Las respuestas anidadas ("Ver N respuestas") no se abren."""
    if is_video:
        button = page.locator('[aria-label^="Comentar,"]').first
        if button.count():
            button.click(timeout=8000)
            page.wait_for_timeout(2500)
    stalled = previous = 0
    for _ in range(max_rounds):
        try:
            total = page.evaluate(_SCROLL_COMMENTS_JS)
        except PlaywrightError:
            total = previous
        for text in _MORE_COMMENTS:
            more = page.get_by_role("button", name=text)
            if more.count():
                try:
                    more.first.click(timeout=3000)
                except PlaywrightError:
                    pass
                break
        page.wait_for_timeout(2500)
        stalled = stalled + 1 if total == previous else 0
        previous = total
        if stalled >= 4:
            break
    for _ in range(25):  # respuestas anidadas: cada apertura puede mostrar más botones
        try:
            if not page.evaluate(_OPEN_REPLIES_JS):
                break
        except PlaywrightError:
            break
        page.wait_for_timeout(1800)


# Instagram: baja el panel de comentarios y abre lo que esté cerrado (más comentarios, respuestas, ocultos).
_IG_SCROLL_JS = """() => {
    const links = [...document.querySelectorAll('a[href*="/c/"]')].filter(a => a.offsetParent !== null);
    let box = links.length ? links[links.length - 1].parentElement : null;
    while (box && !(box.scrollHeight > box.clientHeight + 20 && /auto|scroll/.test(getComputedStyle(box).overflowY)))
        box = box.parentElement;
    if (box) box.scrollTop = box.scrollHeight; else window.scrollTo(0, document.body.scrollHeight);
    return links.length;
}"""
_IG_OPEN_JS = """() => {
    let opened = 0;
    const text = /^(Ver (las |todas las )?(\\d+[\\s\\u00a0]*)?respuestas?|Ver respuestas|View (all )?\\d* ?repl|Ver comentarios ocultos|View hidden comments|Ver más comentarios|View more comments|Cargar más comentarios|Load more comments)/i;
    for (const e of document.querySelectorAll('[role="button"], button, span[role="link"]')) {
        if (e.offsetParent !== null && text.test((e.innerText || '').trim())) { e.click(); opened += 1; }
    }
    for (const s of document.querySelectorAll('svg[aria-label]')) {
        if (/^(Cargar más comentarios|Load more comments)$/i.test(s.getAttribute('aria-label'))) {
            (s.closest('button, [role="button"]') || s).click(); opened += 1;
        }
    }
    return opened;
}"""


def _expand_instagram(page, max_rounds: int = 40) -> None:
    stalled = previous = 0
    for _ in range(max_rounds):
        try:
            total = page.evaluate(_IG_SCROLL_JS)
            opened = page.evaluate(_IG_OPEN_JS)
        except PlaywrightError:
            break
        page.wait_for_timeout(1800)
        stalled = stalled + 1 if (opened == 0 and total == previous) else 0
        previous = total
        if stalled >= 3:
            break


_TIKTOK_CAPTCHA = "#captcha-verify-container, .captcha_verify_container, .captcha-verify-container, [class*='captcha']"
_TIKTOK_VIEW_REPLIES_JS = """() => {
    let opened = 0;
    for (const e of document.querySelectorAll('[data-e2e^="view-more"], [role="button"], span, p')) {
        if (e.offsetParent !== null && e.children.length < 3
            && /^(Ver (las |todas las )?(\\d+[\\s\\u00a0]*)?(respuestas?|más respuestas|más)|View (\\d+ )?(more )?repl)/i.test((e.innerText || '').trim())) {
            e.click(); opened += 1;
        }
    }
    return opened;
}"""
_TIKTOK_SCROLL_JS = """() => {
    const items = [...document.querySelectorAll('[data-e2e^="comment-level-"]')];
    if (!items.length) return 0;
    items[items.length - 1].scrollIntoView({block: 'end'});
    return items.length;
}"""


TIKTOK_CAPTCHA_MINUTES = 5
PENDING_CAPTCHA = "PENDIENTE: TikTok pidió un captcha que no se resolvió a tiempo"


def _wait_tiktok_captcha(page, minutes: int | None = None) -> bool:
    """Si TikTok muestra el captcha del deslizador, espera a que la persona lo resuelva en la ventana visible."""
    announced = False
    minutes = minutes or TIKTOK_CAPTCHA_MINUTES
    for _ in range(int(minutes * 30)):
        if not page.locator(_TIKTOK_CAPTCHA).count() and "Arrastra el deslizador" not in page.inner_text("body"):
            return True
        if not announced:
            print(f"   TikTok pide un captcha: resuélvelo en la ventana del navegador (se espera hasta {minutes} minutos).", flush=True)
            announced = True
        page.wait_for_timeout(2000)
    return False


_LINKEDIN_OPT = "[aria-label^='Ver más opciones para el comentario de']"


def _expand_linkedin(page):
    """Con sesión, LinkedIn carga 20 comentarios más cada vez que el último llega a la vista."""
    stalled = previous = 0
    for _ in range(60):
        total = page.locator(_LINKEDIN_OPT).count()
        if total == 0:
            return
        page.locator(_LINKEDIN_OPT).last.scroll_into_view_if_needed()
        page.evaluate("() => window.scrollBy(0, 1500)")
        for text in ("Cargar más comentarios", "Ver más comentarios", "Cargar comentarios anteriores"):
            button = page.get_by_role("button", name=text)
            if button.count():
                try:
                    button.first.click(timeout=2000)
                except PlaywrightError:
                    pass
        page.wait_for_timeout(2200)
        stalled = stalled + 1 if total == previous else 0
        previous = total
        if stalled >= 3:
            return


_TIKTOK_RETRY_WITHOUT_SESSION = "reintentar sin sesión"


def _inspect_tiktok(page, url):
    payloads = []

    def keep(response):
        if "/api/comment/list" in response.url:
            try:
                payloads.append(json.loads(response.text()))
            except Exception:  # captcha o respuesta vacía
                pass

    page.on("response", keep)
    page.goto(re.sub(r"/photo/(\d+)", r"/video/\1", url), wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)
    try:
        page.get_by_role("button", name="Entendido").click(timeout=2500)
    except PlaywrightError:
        pass
    if re.search(r"vídeo no está disponible|no está disponible en tu país", page.inner_text("body"), re.I):
        # Con sesión, TikTok puede negar un video por país/cuenta que sí se ve sin sesión: se reintenta sin ella.
        return [], _TIKTOK_RETRY_WITHOUT_SESSION
    try:
        page.locator('[data-e2e="comment-icon"]').first.click(timeout=8000)
    except PlaywrightError:
        return [], "Video no disponible en TikTok (sin panel de comentarios)"
    page.wait_for_timeout(3000)
    if not _wait_tiktok_captcha(page):
        return [], PENDING_CAPTCHA
    page.wait_for_timeout(3000)
    stalled = previous = previous_payloads = 0
    for _ in range(80):
        try:
            total = page.evaluate(_TIKTOK_SCROLL_JS)
            page.mouse.move(1080, 500)  # la rueda sobre el panel es lo que hace que TikTok pida la siguiente página
            for _ in range(4):
                page.mouse.wheel(0, 1200)
                page.wait_for_timeout(400)
            opened = page.evaluate(_TIKTOK_VIEW_REPLIES_JS)
        except PlaywrightError:
            break
        if page.locator(_TIKTOK_CAPTCHA).count():
            _wait_tiktok_captcha(page)
        page.wait_for_timeout(2000)
        count = len(payloads)
        stalled = stalled + 1 if (opened == 0 and total == previous and count == previous_payloads) else 0
        previous, previous_payloads = total, count
        if stalled >= 4:
            break
    comments = tiktok_comments(payloads)
    declared = next((p.get("total") for p in payloads if p.get("total")), None)
    if comments:
        if declared and len(comments) < declared * 0.97:
            return comments, (f"Comentarios visibles recuperados ({len(comments)} de {declared} que indica TikTok; "
                              "el resto lo oculta o elimina TikTok)")
        return comments, "Comentarios visibles recuperados"
    return [], "Sin comentarios disponibles en TikTok"


def _inspect(page, platform, url):
    if platform == "TikTok":
        return _inspect_tiktok(page, url)
    video = facebook_video_id(url) if platform == "Facebook" else None
    declared = None
    target = f"https://www.facebook.com/watch/?v={video}" if video else url
    response = page.goto(target, wait_until="domcontentloaded", timeout=25000)
    status = response.status if response else None
    if status in (403, 429, 999) or any(marker in urlsplit(page.url).path for marker in ("/login", "/checkpoint", "/challenge")):
        return [], "Acceso restringido"
    if status is not None and status >= 400:
        return [], f"Error HTTP {status}"
    if _platform(page.url) != platform:
        return [], "Redirección fuera de la red"
    page.wait_for_timeout(2500)
    if video and video not in page.url:
        # Si el video no existe, Facebook abre otro en su visor: nunca se leen comentarios de otro contenido.
        return [], "Facebook no abrió el video solicitado (no disponible)"
    if platform == "Facebook" and page.locator('[aria-label="Cuenta"], [aria-label="Tu perfil"]').count():
        if video and not page.locator('[aria-label^="Comentar,"]').count():
            return [], "Contenido no disponible en Facebook"
        if video:
            label = page.locator('[aria-label^="Comentar,"]').first.get_attribute("aria-label") or ""
            digits = re.match(r"Comentar, (\d+)[\s\u00a0]+comentarios?", label)
            declared = int(digits[1]) if digits else None
        _expand_facebook(page, video is not None)
    if platform == "Instagram" and "/reel" in urlsplit(page.url).path:
        # En el visor de reels el panel de comentarios está cerrado: se abre con el botón "Comentario".
        button = page.locator('svg[aria-label="Comentario"], svg[aria-label="Comment"]').first
        if button.count():
            button.click(timeout=8000)
            page.wait_for_timeout(3000)
    if platform == "Instagram":
        _expand_instagram(page)
    if platform == "LinkedIn":
        _expand_linkedin(page)
        declared_text = re.search(r"(\d[\d.,]*)\s+comentarios?", page.inner_text("body"))
        declared = int(re.sub(r"\D", "", declared_text[1])) if declared_text else None
    comments = read_visible_comments(page, platform.lower(), url)
    mirrored = re.search(r"(\d+)\s+comentarios? de Facebook", page.inner_text("body")) if platform == "Instagram" else None
    if platform == "Instagram" and mirrored:
        # Instagram suma a su contador los comentarios de la versión de Facebook del mismo contenido.
        extra = f" ({mirrored[1]} comentarios de Facebook republicados en Instagram no se incluyen)"
        return comments, ("Comentarios visibles recuperados" if comments else "Sin comentarios propios de Instagram") + extra
    if comments:
        if declared and len(comments) < declared:
            return comments, (f"Comentarios visibles recuperados ({len(comments)} de {declared} que indica {platform}; "
                              f"el resto lo oculta o filtra {platform}, o exige iniciar sesión)")
        return comments, "Comentarios visibles recuperados"
    if platform == "Instagram" and "Se limitaron los comentarios" in page.inner_text("body"):
        return [], "Comentarios limitados por la cuenta"
    if platform == "Facebook" and "Todavía no hay comentarios" in page.inner_text("body"):
        return [], 'Facebook indica "Todavía no hay comentarios"'
    if platform == "LinkedIn":
        return [], "Sin comentarios visibles en LinkedIn"
    return [], "Sin texto visible o disponible"


def export_comments(open_session, excel: list[Path], urls: list[str], output: Path,
                    platforms: list[str] | None = None) -> int:
    """`open_session(plataforma)` devuelve un navegador (context manager) con el perfil que corresponde.
    `platforms` (opcional) limita las redes; TikTok se deja siempre al final porque puede pedir un captcha."""
    posts = list(_posts(excel, urls))
    if platforms:
        wanted = {name.lower() for name in platforms}
        posts = [post for post in posts if post[0].lower() in wanted]
    if not posts:
        print("No hay publicaciones de las redes pedidas en los Excel indicados.", flush=True)
    book = Workbook()
    comments_sheet = book.active
    comments_sheet.title = "Comentarios"
    comments_sheet.append(_HEADERS)
    review = book.create_sheet("Revisión")
    review.append(("FUENTE", "ID_EMPRESA", "ID_TÍTULO", "Enlace", "TEXTOS RECUPERADOS", "ESTADO"))
    names = sorted(dict.fromkeys(post[0] for post in posts), key=lambda name: name == "TikTok")  # TikTok al final
    queue = [(name, name, [post for post in posts if post[0] == name]) for name in names]
    while queue:
        session_name, platform, group = queue.pop(0)
        blocked = False
        retry_without_session = []
        with open_session(session_name) as session:
            for post in group:
                _, url, owner, title, posted = post
                records, state = [], "Omitido tras una restricción de acceso"
                if not blocked:
                    page = session.new_page()
                    try:
                        records, state = _inspect(page, platform, url)
                    except PlaywrightError as error:
                        state = "Error al cargar la página"
                        print("   detalle:", str(error).splitlines()[0][:200], flush=True)
                    except Exception as exc:  # un enlace problemático no debe tumbar toda la exportación
                        state = f"Error al leer comentarios ({type(exc).__name__})"
                    finally:
                        page.close()
                    if state == _TIKTOK_RETRY_WITHOUT_SESSION:
                        if session_name == "TikTok":
                            retry_without_session.append(post)
                            continue
                        state = "Video no disponible en TikTok (tampoco sin sesión)"
                    blocked = state == "Acceso restringido"
                    if isinstance(posted, datetime):
                        # Un comentario no puede ser anterior a su publicación: sería de otro contenido de la página.
                        kept = [c for c in records if c[3] is None or c[3] >= posted - timedelta(days=1)]
                        if len(kept) < len(records):
                            state += f" ({len(records) - len(kept)} descartados por fecha anterior al post)"
                        records = kept
                records.sort(key=lambda c: (c[3] is None, c[3] or datetime.min))  # del más antiguo al más reciente
                for _, author, text, date in records:
                    # FECHA = fecha de la publicación (para asociar el comentario a su post); la del comentario solo filtra.
                    comments_sheet.append((posted or date, owner, title, author, text, None, None, url, platform))
                    comments_sheet.cell(comments_sheet.max_row, 1).number_format = "dd/mm/yyyy"
                    for cell in comments_sheet[comments_sheet.max_row][1:]:
                        if isinstance(cell.value, str):
                            cell.data_type = "s"
                review.append((platform, owner, title, url, len(records), state))
                for cell in review[review.max_row]:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
                print(f"{platform} | {owner} | {len(records)} textos | {state}", flush=True)
        if retry_without_session:
            queue.append(("TikTok sin sesión", "TikTok", retry_without_session))
    for sheet, name, widths in (
        (comments_sheet, "ComentariosRecuperados", (14, 26, 30, 30, 78, 18, 23, 56, 17)),
        (review, "RevisionComentarios", (15, 26, 30, 56, 24, 42)),
    ):
        sheet.freeze_panes = "A2"
        for column, width in zip("ABCDEFGHI", widths):
            sheet.column_dimensions[column].width = width
        if sheet.max_row > 1:
            table = Table(displayName=name, ref=sheet.dimensions)
            table.tableStyleInfo = TableStyleInfo(name="TableStyleLight13", showRowStripes=True)
            sheet.add_table(table)
    output.parent.mkdir(parents=True, exist_ok=True)
    book.save(output)
    return comments_sheet.max_row - 1
