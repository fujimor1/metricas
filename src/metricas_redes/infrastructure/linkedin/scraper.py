"""Scraper de LinkedIn (publicaciones de páginas/empresas, vista pública).

Pasos medidos en los logs: linkedin.navigate -> linkedin.read_page -> linkedin.resolve.
Estrategia: JSON-LD de la raíz (cifra exacta) cruzado con el contador visible de la tarjeta del post (por data-activity-urn).
Si LinkedIn muestra el muro de login ("authwall") o responde 999/429, es `blocked`: el cortacircuito detiene la corrida.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Callable

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page

from ...domain.errors import BlockedByPlatform, DataNotFound, NavigationFailed, PostUnavailable, ScrapeError
from ...domain.models import Platform, PostMetrics
from ...domain.ports import Telemetry
from ..artifacts import ArtifactStore
from ..browser import BrowserSession
from .parser import activity_id_from_url, is_unavailable_title, parse_posting, primary_posting

_READ_JS = """(id) => {
  const ld = Array.from(document.querySelectorAll('script[type="application/ld+json"]')).map(s => s.textContent);
  const card = Array.from(document.querySelectorAll('[data-activity-urn]'))
      .find(e => (e.getAttribute('data-activity-urn') || '').includes(id));
  const attr = (sel, a) => { const el = card && card.querySelector(sel); return el ? el.getAttribute(a) : null; };
  return {ld, urn: card ? card.getAttribute('data-activity-urn') : null,
          reactions: attr('[data-num-reactions]', 'data-num-reactions'),
          comments: attr('[data-num-comments]', 'data-num-comments'),
          title: document.title, body: (document.body.innerText || '').slice(0, 600)};
}"""
_BLOCK_URL = re.compile(r"/authwall|/login|/uas/|/checkpoint|/signup")


class LinkedInScraper:
    platform = Platform.LINKEDIN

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
        activity = activity_id_from_url(url)
        if not activity:
            raise DataNotFound("No se encontró el id de actividad en el link de LinkedIn", url=url)
        page = self._session.new_page()
        try:
            self._navigate(page, url)
            data = self._read_page(page, activity)
            return self._resolve(url, activity, data, page)
        except ScrapeError:
            self._artifacts.capture(page, f"li_{activity}")
            raise
        except PlaywrightError as exc:
            self._artifacts.capture(page, f"li_{activity}")
            raise NavigationFailed(f"Error de Playwright: {str(exc).splitlines()[0][:200]}") from exc
        finally:
            page.close()

    # -- pasos -------------------------------------------------------------------------
    def _navigate(self, page: Page, url: str) -> None:
        with self._tele.span("linkedin.navigate") as sp:
            try:
                response = page.goto(url, wait_until="domcontentloaded")
            except PlaywrightError as exc:
                raise NavigationFailed(f"No cargó la página: {str(exc).splitlines()[0][:200]}") from exc
            status = response.status if response else None
            sp.set(http_status=status, final_url=page.url[:120])
            if status in (403, 429, 999):  # 999 = código propio de LinkedIn para "eres un bot"
                raise BlockedByPlatform(f"HTTP {status} de LinkedIn", http_status=status)
            if _BLOCK_URL.search(page.url):
                raise BlockedByPlatform("LinkedIn mostró el muro de login (authwall)", page_url=page.url)
            if status == 404:
                raise PostUnavailable("LinkedIn respondió 404", http_status=status)
            if status is not None and status >= 400:
                raise NavigationFailed(f"HTTP {status}", http_status=status)

    def _read_page(self, page: Page, activity: str) -> dict:
        with self._tele.span("linkedin.read_page") as sp:
            try:  # no fatal: si no aparece se lee igual y resolve decide por qué falló
                page.wait_for_selector('script[type="application/ld+json"]', state="attached", timeout=self._render_wait_ms)
                sp.set(ld_ready=True)
            except PlaywrightError:
                sp.set(ld_ready=False)
            data = page.evaluate(_READ_JS, activity)
            sp.set(ld_blocks=len(data["ld"]), card_found=data["urn"] is not None, title=(data["title"] or "")[:60])
            return data

    def _resolve(self, url: str, activity: str, data: dict, page: Page) -> PostMetrics:
        with self._tele.span("linkedin.resolve") as sp:
            title, body = data["title"] or "", (data["body"] or "").lower()
            posting = primary_posting(data["ld"])
            if posting is None and data["reactions"] is None and data["comments"] is None:
                if is_unavailable_title(title) or "esta página no existe" in body:
                    raise PostUnavailable("LinkedIn indica que la publicación no existe o no está disponible", title=title)
                if _BLOCK_URL.search(page.url) or "iniciar sesión para ver" in body or "sign in to view" in body:
                    raise BlockedByPlatform("LinkedIn pidió iniciar sesión para ver la publicación", page_url=page.url)
            metrics = parse_posting(posting, data["reactions"], data["comments"], url, self._clock(), urn=data["urn"])
            mismatch = metrics.extra.get("mismatch")
            sp.set(likes=metrics.likes, comments=metrics.comments, source=metrics.extra.get("source"),
                   mismatch=bool(mismatch), card_found=data["urn"] is not None)
            if mismatch:
                self._tele.event("linkedin.mismatch", level="warning",
                                 hint="El JSON-LD y el contador visible no coinciden; se usó el JSON-LD.",
                                 url=url, detail=mismatch)
            return metrics
