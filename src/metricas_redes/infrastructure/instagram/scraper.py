"""Recolector de publicaciones, carruseles y reels de Instagram.

Pasos medidos en los logs: instagram.navigate -> instagram.read_page -> instagram.resolve.
Estrategia: el HTML ya trae el JSON del post en un <script type="application/json"> (no hace falta esperar
a que pinte la interfaz). Se valida que el media encontrado sea el del link (shortcode).
"""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime, timezone
from typing import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from ...domain.errors import BlockedByPlatform, DataNotFound, NavigationFailed, PostUnavailable, ScrapeError, SessionRequired
from ...domain.models import Platform, PostMetrics
from ...domain.ports import Telemetry
from ..artifacts import ArtifactStore
from ..browser import BrowserSession
from .parser import find_media, is_unavailable_title, load_json_blobs, parse_media, parse_reel_counter, shortcode_from_url

_JSON_BLOBS_JS = """() => Array.from(document.querySelectorAll('script[type="application/json"]')).map(s => s.textContent)"""
_LOGIN_URL = re.compile(r"/accounts/login|/challenge|/suspended")
_JSON_READY_JS = """(code) => Array.from(document.querySelectorAll('script[type="application/json"]'))
    .some(s => s.textContent.includes('"like_count"') && s.textContent.includes(code))"""
_PROFILE_COUNTERS_JS = """(code) => {
    const texts = [];
    for (const link of document.querySelectorAll('a[href*="/reel/"]')) {
        const parts = new URL(link.href).pathname.split('/').filter(Boolean);
        if (parts.at(-2) !== 'reel' || parts.at(-1) !== code) continue;
        const icon = link.querySelector(
            'svg[aria-label*="número de reproducciones" i], svg[aria-label*="play count" i]'
        );
        if (icon && link.innerText.trim()) texts.push(link.innerText.trim());
    }
    return texts.length ? texts : null;
}"""


class InstagramScraper:
    platform = Platform.INSTAGRAM

    def __init__(
        self,
        session: BrowserSession,
        telemetry: Telemetry,
        artifacts: ArtifactStore,
        render_wait_ms: int = 6000,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._session = session
        self._tele = telemetry
        self._artifacts = artifacts
        self._render_wait_ms = render_wait_ms
        self._clock = clock

    def scrape(self, url: str) -> PostMetrics:
        code = shortcode_from_url(url)
        if not code:
            raise DataNotFound("El link no parece un post/reel de Instagram (falta /p/, /reel/ o /tv/)", url=url)
        if not self._session.has_cookie("instagram.com", "sessionid"):
            raise SessionRequired(
                "Instagram sin sesión iniciada en el perfil del programa: las cifras saldrían desfasadas. "
                "Inicia sesión con scripts\\iniciar_sesion.py instagram")
        page = self._session.new_page()
        try:
            self._navigate(page, url)
            blobs, title = self._read_page(page, code)
            return self._resolve(url, code, blobs, title, page)
        except ScrapeError:
            self._artifacts.capture(page, f"ig_{code}")
            raise
        except PlaywrightError as exc:
            self._artifacts.capture(page, f"ig_{code}")
            raise NavigationFailed(f"Error de Playwright: {str(exc).splitlines()[0][:200]}") from exc
        finally:
            page.close()

    # -- pasos -------------------------------------------------------------------------
    def _navigate(self, page: Page, url: str) -> None:
        with self._tele.span("instagram.navigate") as sp:
            try:
                response = page.goto(url, wait_until="domcontentloaded")
            except PlaywrightError as exc:
                raise NavigationFailed(f"No cargó la página: {str(exc).splitlines()[0][:200]}") from exc
            status = response.status if response else None
            sp.set(http_status=status, final_url=page.url[:120])
            if status in (403, 429):
                raise BlockedByPlatform(f"HTTP {status} de Instagram", http_status=status)
            if _LOGIN_URL.search(page.url):
                raise BlockedByPlatform("Instagram redirigió a login/challenge", page_url=page.url)
            if status == 404:
                raise PostUnavailable("Instagram respondió 404", http_status=status)
            if status is not None and status >= 400:
                raise NavigationFailed(f"HTTP {status}", http_status=status)

    def _read_page(self, page: Page, code: str) -> tuple[list[str], str]:
        with self._tele.span("instagram.read_page") as sp:
            try:  # no fatal: si no aparece, se lee igual y resolve decide por qué falló
                page.wait_for_function(_JSON_READY_JS, arg=code, timeout=self._render_wait_ms)
                sp.set(json_ready=True)
            except PlaywrightError:
                sp.set(json_ready=False)
            blobs = page.evaluate(_JSON_BLOBS_JS)
            title = page.title()
            sp.set(json_blobs=len(blobs), title=title[:60])
            return blobs, title

    def _resolve(self, url: str, code: str, blobs: list[str], title: str, page: Page) -> PostMetrics:
        with self._tele.span("instagram.resolve") as sp:
            media = find_media(load_json_blobs(blobs, code), code)
            if media is None:
                if is_unavailable_title(title):
                    raise PostUnavailable("Instagram indica 'Post no está disponible' (borrado, privado o enlace roto)",
                                          title=title)
                if _LOGIN_URL.search(page.url) or "iniciar sesión" in title.lower() or "login" in title.lower():
                    raise BlockedByPlatform("Instagram pidió iniciar sesión", page_url=page.url, title=title)
                raise DataNotFound("No hay un media con el shortcode del link en el HTML (¿cambió la estructura?)",
                                   title=title, page_url=page.url)
            metrics = parse_media(media, url, self._clock())
            source = "publicacion" if metrics.views is not None else None
            author = metrics.extra.get("author")
            if (
                metrics.views is None
                and not metrics.extra.get("likes_hidden")
                and (metrics.extra.get("kind") == "clips" or re.search(r"/reels?/", url))
                and isinstance(author, str)
                and re.fullmatch(r"[A-Za-z0-9._]+", author)
            ):
                counter = self._profile_counter(page, author, code)
                if counter is not None:
                    views, approximate = counter
                    source = "perfil_reels"
                    metrics = replace(metrics, views=views, extra={
                        **metrics.extra, "views_source": source,
                        "approximate_fields": ["views"] if approximate else [],
                    })
            sp.set(likes=metrics.likes, comments=metrics.comments, views=metrics.views,
                   views_source=source,
                   kind=metrics.extra.get("kind"), likes_hidden=metrics.extra.get("likes_hidden"))
            if metrics.extra.get("likes_hidden"):
                self._tele.event("instagram.likes_hidden", level="warning",
                                 hint="El autor ocultó los 'Me gusta'; se dejan vacíos.", url=url)
            return metrics

    def _profile_counter(self, page: Page, author: str, code: str) -> tuple[int, bool] | None:
        try:
            self._navigate(page, f"https://www.instagram.com/{author}/reels/")
            with self._tele.span("instagram.profile_reels") as sp:
                handle = page.wait_for_function(_PROFILE_COUNTERS_JS, arg=code, timeout=self._render_wait_ms)
                texts = handle.json_value()
                counts = {result for raw in texts if (result := parse_reel_counter(raw)) is not None}
                sp.set(shortcode=code, counters=len(counts))
                return counts.pop() if len(counts) == 1 else None
        except (NavigationFailed, PostUnavailable, PlaywrightError) as exc:
            self._tele.event("instagram.profile_reels_failed", level="warning",
                             shortcode=code, reason=str(exc).splitlines()[0][:160])
            return None
