"""Raíz de composición: único lugar que conoce todas las implementaciones y las conecta."""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path

from ..application.collect_metrics import CollectMetrics
from ..domain.models import Platform
from ..infrastructure.artifacts import ArtifactStore
from ..infrastructure.browser import BrowserSession
from ..infrastructure.config import DEFAULT_CONFIG, Settings, load_settings
from ..infrastructure.excel_repository import ExcelPostRepository
from ..infrastructure.history_store import JsonlHistoryStore
from ..infrastructure.observability import JsonTelemetry
from ..application.platform_resolver import resolve_platform
from ..domain.ports import MetricsScraper, Telemetry
from ..infrastructure.facebook.scraper import FacebookScraper
from ..infrastructure.instagram.scraper import InstagramScraper
from ..infrastructure.linkedin.scraper import LinkedInScraper
from ..infrastructure.tiktok.scraper import TikTokScraper


def _make_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _settings(args: argparse.Namespace) -> Settings:
    settings = load_settings(args.config)
    if args.visible:
        settings = dataclasses.replace(settings, browser=dataclasses.replace(settings.browser, headless=False))
    return settings


def _build_scrapers(settings: Settings, session: BrowserSession, tele: Telemetry,
                    artifacts: ArtifactStore) -> dict[Platform, MetricsScraper]:
    """Único lugar que sabe qué plataformas están implementadas. Agregar una = una línea aquí."""
    return {
        Platform.TIKTOK: TikTokScraper(session, tele, artifacts, settings.tiktok_network_wait_ms),
        Platform.FACEBOOK: FacebookScraper(session, tele, artifacts, settings.facebook_likes_mode,
                                           settings.facebook_render_wait_ms),
        Platform.INSTAGRAM: InstagramScraper(session, tele, artifacts, settings.instagram_render_wait_ms),
        Platform.LINKEDIN: LinkedInScraper(session, tele, artifacts, settings.linkedin_render_wait_ms),
    }


def cmd_recolectar(args: argparse.Namespace) -> int:
    settings = _settings(args)
    run_id = _make_run_id()
    tele = JsonTelemetry(run_id, settings.paths.logs / f"run-{run_id}.jsonl")
    source: Path = args.excel.resolve()
    if not source.exists():
        print(f"No existe el archivo: {source}")
        return 2
    output = source if args.en_sitio else settings.paths.output_dir / f"{source.stem}_metricas{source.suffix}"

    with ExitStack() as stack:
        stack.callback(tele.close)
        tele.event("run.config", level="info", excel=str(source), output=str(output), browser=settings.browser.channel
                   or settings.browser.executable_path or "chromium", headless=settings.browser.headless)
        repo = ExcelPostRepository(source, output, tele, save_every=settings.excel_save_every)
        session = stack.enter_context(BrowserSession(settings.browser, tele))
        artifacts = ArtifactStore(settings.paths.artifacts, run_id, tele)
        scrapers = _build_scrapers(settings, session, tele, artifacts)
        use_case = CollectMetrics(
            repo=repo,
            history=JsonlHistoryStore(settings.paths.history),
            scrapers=scrapers,
            telemetry=tele,
            retry=settings.retry,
            pacing=settings.pacing,
            max_consecutive_blocks=settings.max_consecutive_blocks,
        )
        platforms = {Platform(p) for p in args.plataforma} if args.plataforma else None
        summary = use_case.execute(run_id, platforms=platforms, limit=args.limite,
                                   refresh=args.refrescar, dry_run=args.sin_escribir)

    report_path = settings.paths.reports / f"run-{run_id}.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(summary.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 60)
    print(f"Corrida {run_id}: {len(summary.ok)} ok, {len(summary.failed)} con error, "
          f"{sum(summary.skipped.values())} omitidos")
    if summary.errors_by_code():
        print("Errores por tipo:", summary.errors_by_code())
    if summary.aborted_reason:
        print("CORRIDA DETENIDA:", summary.aborted_reason)
    if not args.sin_escribir:
        print("Excel :", repo.output_path)
    print("Log   :", tele.log_file)
    print("Reporte:", report_path)
    return 1 if (summary.failed or summary.aborted_reason) else 0


def cmd_probar(args: argparse.Namespace) -> int:
    settings = _settings(args)
    run_id = _make_run_id()
    tele = JsonTelemetry(run_id, settings.paths.logs / f"probar-{run_id}.jsonl")
    with ExitStack() as stack:
        stack.callback(tele.close)
        session = stack.enter_context(BrowserSession(settings.browser, tele))
        scrapers = _build_scrapers(settings, session, tele, ArtifactStore(settings.paths.artifacts, run_id, tele))
        scraper = scrapers.get(resolve_platform(args.url))
        if scraper is None:
            print(f"Plataforma sin scraper implementado para: {args.url}")
            return 2
        try:
            metrics = scraper.scrape(args.url)
        except Exception as exc:
            print(f"\nFALLÓ [{getattr(exc, 'code', type(exc).__name__)}]: {exc}")
            return 1
    data = dataclasses.asdict(metrics)
    data["platform"] = metrics.platform.value
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="metricas", description="Recolecta métricas de publicaciones y llena el Excel.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--visible", action="store_true", help="Muestra el navegador (para depurar o iniciar sesión).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("recolectar", help="Llena las métricas de un Excel.")
    r.add_argument("--excel", type=Path, required=True)
    r.add_argument("--plataforma", action="append", choices=[p.value for p in Platform if p != Platform.UNKNOWN])
    r.add_argument("--limite", type=int, help="Procesa solo los primeros N links (para pruebas).")
    r.add_argument("--refrescar", action="store_true", help="Vuelve a medir también las filas que ya tienen métricas.")
    r.add_argument("--en-sitio", action="store_true", help="Escribe en el Excel original en vez de una copia.")
    r.add_argument("--sin-escribir", action="store_true", help="Mide pero no guarda nada (ensayo).")
    r.set_defaults(func=cmd_recolectar)

    p = sub.add_parser("probar", help="Mide un solo link y muestra el resultado.")
    p.add_argument("url")
    p.set_defaults(func=cmd_probar)

    c = sub.add_parser("comentarios", help="Exporta el texto visible de los comentarios de Facebook e Instagram.")
    c.add_argument("--excel", type=Path, action="append", required=True, help="Excel de publicaciones con sus enlaces.")
    c.add_argument("--url", action="append", default=[], help="Selecciona un enlace del Excel. Se puede repetir.")
    c.add_argument("--plataformas", nargs="+", choices=["facebook", "instagram", "tiktok", "linkedin"],
                   help="Lee solo estas redes (por defecto, todas; TikTok siempre queda al final).")
    c.add_argument("--espera-captcha", type=float, default=5.0,
                   help="Minutos que se espera a que alguien resuelva el captcha de TikTok (por defecto 5).")
    c.set_defaults(func=cmd_comentarios)

    args = parser.parse_args(argv)
    return args.func(args)


def cmd_comentarios(args: argparse.Namespace) -> int:
    from .comments import export_comments

    settings = _settings(args)
    run_id = _make_run_id()
    output = settings.paths.output_dir / f"Comentarios_{run_id}.xlsx"
    tele = JsonTelemetry(run_id, settings.paths.logs / f"comentarios-{run_id}.jsonl")
    with ExitStack() as stack:
        stack.callback(tele.close)
        def open_session(platform: str) -> BrowserSession:
            # Facebook, TikTok y LinkedIn usan su propio perfil (con sesión); Instagram, el principal. Playwright no admite dos a la vez.
            browser = settings.browser
            own_profile = {"Facebook": browser.facebook_comments_profile_dir, "TikTok": browser.tiktok_comments_profile_dir,
                           "LinkedIn": browser.linkedin_comments_profile_dir}.get(platform)
            if own_profile:
                browser = dataclasses.replace(browser, profile_dir=own_profile)
            if platform == "TikTok sin sesión":
                browser = dataclasses.replace(browser, headless=False)  # perfil principal (sin sesión de TikTok)
            if platform == "TikTok":
                # TikTok pide un captcha: con ventana visible, la persona lo resuelve y el programa continúa.
                browser = dataclasses.replace(browser, headless=False)
            return BrowserSession(browser, tele)

        from . import comments as comments_module
        comments_module.TIKTOK_CAPTCHA_MINUTES = args.espera_captcha
        total = export_comments(open_session, args.excel, args.url, output, args.plataformas)
    print(f"Comentarios guardados: {total}. Archivo: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
