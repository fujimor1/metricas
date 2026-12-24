"""Scraper de TikTok con Playwright.

Estrategias, en orden (cada una queda registrada en los logs con su nombre):
  1. embedded_json: la página ya trae un <script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"> con todo.
     Es lo más estable (no depende del diseño visual ni de timing de red).
  2. network_item_detail: si el JSON incrustado faltara, se escucha la respuesta XHR /api/item/detail.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page, Response

from ...domain.errors import BlockedByPlatform, DataNotFound, NavigationFailed, ScrapeError
from ...domain.models import Platform, PostMetrics
from ...domain.ports import Telemetry
from ..artifacts import ArtifactStore
from ..browser import BrowserSession
from .parser import parse_video_detail, video_id_from_url

_EMBEDDED_JS = """() => {
  const el = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
  return el ? el.textContent : null;
}"""
_CAPTCHA_SELECTORS = "#captcha-verify-container, .captcha_verify_container, #tiktok-verify-ele, [id*='captcha']"


class TikTokScraper:
    platform = Platform.TIKTOK

    def __init__(
        self,
        session: BrowserSession,
        telemetry: Telemetry,
        artifacts: ArtifactStore,
        network_wait_ms: int = 4000,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._session = session
        self._tele = telemetry
        self._artifacts = artifacts
        self._network_wait_ms = network_wait_ms
        self._clock = clock

    def scrape(self, url: str) -> PostMetrics:
        page = self._session.new_page()
        detail_responses: list[Response] = []
        page.on("response", lambda r: detail_responses.append(r) if "/api/item/detail" in r.url else None)
        try:
            # Los carruseles de fotos (/photo/) solo traen sus datos si se abren como /video/ (TikTok redirige).
            self._navigate(page, re.sub(r"/photo/(\d+)", r"/video/\1", url))
            metrics = self._extract(page, url, detail_responses)
            self._check_identity(url, metrics)
            return metrics
        except ScrapeError:
            self._artifacts.capture(page, f"tiktok_{video_id_from_url(url) or 'sin_id'}")
            raise
        except PlaywrightError as exc:
            self._artifacts.capture(page, f"tiktok_{video_id_from_url(url) or 'sin_id'}")
            raise NavigationFailed(f"Error de Playwright: {str(exc).splitlines()[0][:200]}") from exc
        finally:
            page.close()

    # -- pasos -------------------------------------------------------------------------
    def _navigate(self, page: Page, url: str) -> None:
        with self._tele.span("tiktok.navigate") as sp:
            try:
                response = page.goto(url, wait_until="domcontentloaded")
            except PlaywrightError as exc:
                raise NavigationFailed(f"No cargó la página: {str(exc).splitlines()[0][:200]}") from exc
            status = response.status if response else None
            sp.set(http_status=status, final_url=page.url)
            if status in (403, 429):
                raise BlockedByPlatform(f"HTTP {status} de TikTok", http_status=status)
            if status is not None and status >= 400:
                raise NavigationFailed(f"HTTP {status}", http_status=status)

    def _extract(self, page: Page, url: str, detail_responses: list[Response]) -> PostMetrics:
        strategies = (
            ("embedded_json", lambda: self._from_embedded(page)),
            ("network_item_detail", lambda: self._from_network(page, detail_responses)),
        )
        last_error: DataNotFound | None = None
        for name, get_detail in strategies:
            try:
                with self._tele.span("tiktok.extract", strategy=name) as sp:
                    detail = get_detail()
                    if detail is None:
                        raise DataNotFound(f"La estrategia '{name}' no encontró datos")
                    metrics = parse_video_detail(detail, url, self._clock())
                    sp.set(likes=metrics.likes, comments=metrics.comments, shares=metrics.shares, views=metrics.views)
                    return metrics
            except DataNotFound as exc:  # probar la siguiente estrategia
                last_error = exc
            # PostUnavailable (y otros ScrapeError) suben tal cual: no tiene sentido seguir probando.
        raise self._diagnose_failure(page, last_error)

    def _from_embedded(self, page: Page) -> dict | None:
        raw = page.evaluate(_EMBEDDED_JS)
        if not raw:
            return None
        try:
            scope = json.loads(raw).get("__DEFAULT_SCOPE__", {})
        except json.JSONDecodeError as exc:
            raise DataNotFound(f"JSON incrustado ilegible: {exc}") from exc
        return scope.get("webapp.video-detail")

    def _from_network(self, page: Page, detail_responses: list[Response]) -> dict | None:
        waited = 0
        while not detail_responses and waited < self._network_wait_ms:
            page.wait_for_timeout(250)
            waited += 250
        for response in detail_responses:
            try:
                return response.json()
            except (PlaywrightError, ValueError):  # respuesta vacía o no JSON (p. ej. posts /photo/)
                continue
        return None

    def _diagnose_failure(self, page: Page, last_error: DataNotFound | None) -> ScrapeError:
        """Sin datos: ¿nos bloquearon o cambió la página? La respuesta decide si se reintenta o se alerta."""
        if "captcha" in page.url.lower() or page.locator(_CAPTCHA_SELECTORS).count() > 0:
            return BlockedByPlatform("TikTok mostró una verificación (captcha)", page_url=page.url)
        if "login" in page.url.lower():
            return BlockedByPlatform("TikTok redirigió a login", page_url=page.url)
        return last_error or DataNotFound("Sin datos y sin causa identificable")

    def _check_identity(self, url: str, metrics: PostMetrics) -> None:
        """Alerta si TikTok devolvió otro video distinto al del link (redirecciones raras)."""
        wanted = video_id_from_url(url)
        got = str(metrics.extra.get("video_id") or "")
        if wanted and got and wanted != got:
            self._tele.event("tiktok.id_mismatch", level="warning", wanted_id=wanted, got_id=got)
