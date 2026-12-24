from __future__ import annotations

import re
from pathlib import Path

from playwright.sync_api import Page

from ..domain.ports import Telemetry


class ArtifactStore:
    """Cuando un link falla, guarda captura + HTML de lo que el navegador vio.
    Es la evidencia para distinguir "me bloquearon" de "cambió la página" de "el post no existe"."""

    def __init__(self, base_dir: Path, run_id: str, telemetry: Telemetry) -> None:
        self._dir = base_dir / run_id
        self._tele = telemetry

    def capture(self, page: Page, label: str) -> None:
        safe = re.sub(r"[^\w.-]+", "_", label)[:80] or "pagina"
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            png = self._dir / f"{safe}.png"
            html = self._dir / f"{safe}.html"
            page.screenshot(path=str(png))
            html.write_text(page.content(), encoding="utf-8")
        except Exception as exc:  # capturar evidencia nunca debe esconder el error original
            self._tele.event("artifact.failed", level="warning", error_message=str(exc)[:200])
        else:
            self._tele.event("artifact.saved", level="info", screenshot=str(png), html=str(html))
