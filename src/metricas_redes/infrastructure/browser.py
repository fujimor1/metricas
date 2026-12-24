from __future__ import annotations

from playwright.sync_api import BrowserContext, Page, Playwright, Route, sync_playwright

from ..domain.ports import Telemetry
from .config import BrowserConfig

_HEAVY = {"image", "media", "font"}


class BrowserSession:
    """Un solo navegador con perfil persistente para toda la corrida.

    Perfil persistente = las cookies/sesión sobreviven entre corridas (útil cuando haya cuenta secundaria).
    """

    def __init__(self, cfg: BrowserConfig, telemetry: Telemetry) -> None:
        self._cfg = cfg
        self._tele = telemetry
        self._pw: Playwright | None = None
        self._ctx: BrowserContext | None = None

    def __enter__(self) -> "BrowserSession":
        cfg = self._cfg
        with self._tele.span("browser.launch", channel=cfg.channel or "chromium",
                             executable=cfg.executable_path or None, headless=cfg.headless):
            cfg.profile_dir.mkdir(parents=True, exist_ok=True)
            self._pw = sync_playwright().start()
            kwargs: dict = dict(
                user_data_dir=str(cfg.profile_dir),
                headless=cfg.headless,
                locale=cfg.locale,
                timezone_id=cfg.timezone,
                viewport={"width": 1280, "height": 900},
            )
            if cfg.executable_path:
                kwargs["executable_path"] = cfg.executable_path
            elif cfg.channel:
                kwargs["channel"] = cfg.channel
            self._ctx = self._pw.chromium.launch_persistent_context(**kwargs)
            self._ctx.set_default_timeout(cfg.timeout_ms)
            if cfg.block_heavy_resources:
                self._ctx.route("**/*", self._route)
        return self

    @staticmethod
    def _route(route: Route) -> None:
        if route.request.resource_type in _HEAVY:
            route.abort()
        else:
            route.continue_()

    def new_page(self) -> Page:
        assert self._ctx is not None, "BrowserSession no iniciada"
        return self._ctx.new_page()

    def has_cookie(self, domain: str, name: str) -> bool:
        """¿El perfil guarda la cookie `name` de un dominio que contiene `domain`? (p. ej. la sesión de Instagram)."""
        assert self._ctx is not None, "BrowserSession no iniciada"
        return any(c["name"] == name and domain in c["domain"] for c in self._ctx.cookies())

    def __exit__(self, *exc) -> None:
        with self._tele.span("browser.close"):
            if self._ctx:
                self._ctx.close()
            if self._pw:
                self._pw.stop()
