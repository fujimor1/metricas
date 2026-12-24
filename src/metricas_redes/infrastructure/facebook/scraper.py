"""Scraper de Facebook (publicaciones y reels públicos, sin sesión).

Pasos medidos en los logs: facebook.navigate -> facebook.read_page -> facebook.resolve.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from typing import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from ...domain.errors import BlockedByPlatform, DataNotFound, NavigationFailed, PostUnavailable, ScrapeError
from ...domain.models import Platform, PostMetrics
from ...domain.ports import Telemetry
from ..artifacts import ArtifactStore
from ..browser import BrowserSession
from .parser import ShownCount, watch_play_count
from .parser import Resolved, parse_views, parse_visible_post, parse_visible_reel, resolve_post, resolve_reel

_JSON_BLOBS_JS = """() => Array.from(document.querySelectorAll('script[type="application/json"]')).map(s => s.textContent)"""
_OG_TITLE_JS = """() => { const m = document.querySelector('meta[property="og:title"]'); return m ? m.content : ''; }"""
_UNAVAILABLE = ("este contenido no está disponible", "this content isn't available", "no está disponible en este momento")
_REEL = re.compile(r"/reel/(\d+)")
# Condiciones de "la página ya pintó lo que necesito" (expresiones JS para wait_for_function).
_REEL_COUNTERS_READY = r"/\n\s*[\d.,]+(\s(mil|M))?\s*\nReels/.test(document.body.innerText)"
_POST_READY = r"/Todas las reacciones|Publicaciones recientes|no está disponible/i.test(document.body.innerText)"


class FacebookScraper:
    platform = Platform.FACEBOOK

    def __init__(
        self,
        session: BrowserSession,
        telemetry: Telemetry,
        artifacts: ArtifactStore,
        likes_mode: str = "total",
        render_wait_ms: int = 8000,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        if likes_mode not in ("total", "like_only"):
            raise ValueError("likes_mode debe ser 'total' o 'like_only'")
        self._session = session
        self._tele = telemetry
        self._artifacts = artifacts
        self._likes_mode = likes_mode
        self._render_wait_ms = render_wait_ms
        self._clock = clock

    def scrape(self, url: str) -> PostMetrics:
        page = self._session.new_page()
        label = "fb_" + (_REEL.search(url).group(1) if _REEL.search(url) else re.sub(r"\W+", "", url[-24:]))
        try:
            is_reel = bool(_REEL.search(url))
            self._navigate(page, url)
            docs, body, og_title = self._read_page(page, is_reel)
            exact = self._watch_views(page, _REEL.search(url).group(1)) if is_reel else None
            return self._resolve(url, docs, body, og_title, is_reel, exact)
        except ScrapeError:
            self._artifacts.capture(page, label)
            raise
        except PlaywrightError as exc:
            self._artifacts.capture(page, label)
            raise NavigationFailed(f"Error de Playwright: {str(exc).splitlines()[0][:200]}") from exc
        finally:
            page.close()

    # -- pasos -------------------------------------------------------------------------
    def _navigate(self, page: Page, url: str) -> None:
        with self._tele.span("facebook.navigate") as sp:
            try:
                response = page.goto(url, wait_until="domcontentloaded")
            except PlaywrightError as exc:
                raise NavigationFailed(f"No cargó la página: {str(exc).splitlines()[0][:200]}") from exc
            status = response.status if response else None
            sp.set(http_status=status, final_url=page.url[:120])
            if status in (403, 429):
                raise BlockedByPlatform(f"HTTP {status} de Facebook", http_status=status)
            if re.search(r"/(login|checkpoint)", page.url):
                raise BlockedByPlatform("Facebook redirigió a login/checkpoint", page_url=page.url)

    def _read_page(self, page: Page, is_reel: bool):
        with self._tele.span("facebook.read_page", kind="reel" if is_reel else "post") as sp:
            # El contador visible se pinta unos segundos después de cargar el HTML.
            # Reel: esperar a los NÚMEROS pegados a la línea "Reels" (la palabra sola aparece antes de pintarlos).
            marker = (_REEL_COUNTERS_READY if is_reel else _POST_READY)
            sp.set(render_marker_found=self._wait_for_render(page, marker, sp))  # no fatal: se lee igual
            body = page.inner_text("body")
            og_title = page.evaluate(_OG_TITLE_JS)
            docs = []
            for raw in page.evaluate(_JSON_BLOBS_JS):
                try:
                    docs.append(json.loads(raw))
                except json.JSONDecodeError:
                    continue
            sp.set(json_blobs=len(docs), body_chars=len(body))
            return docs, body, og_title

    def _wait_for_render(self, page: Page, marker: str, sp) -> bool:
        """Espera a que la página pinte los contadores. Si Facebook navega/redirige a mitad de la espera,
        Playwright lanza 'contexto destruido': eso NO es un timeout, se reintenta hasta agotar el plazo."""
        deadline = time.monotonic() + self._render_wait_ms / 1000
        last_error = None
        while (remaining_ms := int((deadline - time.monotonic()) * 1000)) > 0:
            try:
                page.wait_for_function(marker, timeout=remaining_ms)
                return True
            except PlaywrightTimeoutError:
                break
            except PlaywrightError as exc:
                last_error = str(exc).splitlines()[0][:160]
                page.wait_for_timeout(300)
        if last_error:
            sp.set(render_wait_error=last_error)
        return False

    def _watch_views(self, page: Page, video_id: str) -> int | None:
        try:
            self._navigate(page, f"https://www.facebook.com/watch/?v={video_id}")
            with self._tele.span("facebook.watch") as sp:
                self._wait_for_render(page, """() => Array.from(document.querySelectorAll(
                    'script[type="application/json"]')).some(s => s.textContent.includes('video_view_count_renderer'))""", sp)
                docs = []
                for raw in page.evaluate(_JSON_BLOBS_JS):
                    if "video_view_count_renderer" in raw:
                        try:
                            docs.append(json.loads(raw))
                        except json.JSONDecodeError:
                            continue
                count = watch_play_count(docs, video_id)
                sp.set(video_id=video_id, play_count=count)
                return count
        except (NavigationFailed, PlaywrightError) as exc:
            self._tele.event("facebook.watch_failed", level="warning", reason=str(exc)[:160])
            return None

    def _resolve(self, url: str, docs, body: str, og_title: str, is_reel: bool,
                 exact: int | None = None) -> PostMetrics:
        with self._tele.span("facebook.resolve", kind="reel" if is_reel else "post") as sp:
            lowered = body.lower()
            views = ShownCount(exact, False) if exact is not None else parse_views(og_title)
            sp.set(views_source="watch.play_count" if exact is not None else "og:title" if views else None)
            try:
                if is_reel:
                    resolved = resolve_reel(docs, parse_visible_reel(body), views)
                else:
                    resolved = resolve_post(docs, parse_visible_post(body), views)
            except DataNotFound:
                if any(t in lowered for t in _UNAVAILABLE):
                    raise PostUnavailable("Facebook indica que el contenido no está disponible") from None
                raise
            sp.set(verified=resolved.verified, approximate=",".join(resolved.approximate) or None,
                   likes=resolved.reactions, comments=resolved.comments, shares=resolved.shares, views=resolved.views)
            if not resolved.verified:
                self._tele.event("facebook.unverified", level="warning",
                                 hint="El JSON no coincidió con lo visible; se usaron cifras visibles.")
            return self._to_metrics(url, resolved, is_reel)

    def _to_metrics(self, url: str, r: Resolved, is_reel: bool) -> PostMetrics:
        likes = r.reactions
        reactions = {k: v for k, v in r.breakdown.items() if k != "like"}
        if self._likes_mode == "like_only" and r.breakdown:
            likes = r.breakdown.get("like", 0)
        return PostMetrics(
            platform=Platform.FACEBOOK, url=url, captured_at=self._clock(),
            likes=likes, comments=r.comments, shares=r.shares, views=r.views,
            reactions=reactions,
            extra={"kind": "reel" if is_reel else "post", "total_reactions": r.reactions,
                   "approximate_fields": r.approximate, "verified": r.verified,
                   "has_breakdown": bool(r.breakdown)},
        )
