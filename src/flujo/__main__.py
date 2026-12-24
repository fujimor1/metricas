"""python -m flujo [--desde AAAA-MM-DD] [--hasta AAAA-MM-DD] ...   (ver README.md)"""
import argparse
import datetime as dt
import sys
from pathlib import Path

from .pipeline import LIMA, completar, ejecutar


def main(argv=None) -> int:
    hoy = dt.datetime.now(LIMA).date()
    ap = argparse.ArgumentParser(prog="flujo", description="RSS.app -> métricas -> comentarios -> Excel final (Norte y Sur).")
    ap.add_argument("--desde", type=dt.date.fromisoformat, default=hoy - dt.timedelta(days=2),
                    help="primer día de publicaciones (por defecto, hace 2 días)")
    ap.add_argument("--hasta", type=dt.date.fromisoformat, default=hoy, help="último día (por defecto, hoy, hora de Lima)")
    ap.add_argument("--regiones", nargs="+", choices=["NORTE", "SUR"], default=["NORTE", "SUR"])
    ap.add_argument("--rss-crudo", type=Path, help="repite una corrida usando el rss_crudo.json guardado, sin llamar a RSS.app")
    ap.add_argument("--publicaciones", type=Path, nargs="+",
                    help="salta RSS.app y usa estos Excel de publicaciones ya armados (17 columnas de la BD)")
    ap.add_argument("--sin-tiktok-comentarios", action="store_true", help="no lee comentarios de TikTok (no pide captcha)")
    ap.add_argument("--espera-captcha", type=float, default=5.0, help="minutos de espera por cada captcha de TikTok (5)")
    ap.add_argument("--no-registrar", action="store_true",
                    help="no recuerda las publicaciones entregadas: la próxima corrida las vuelve a traer (para pruebas)")
    ap.add_argument("--completar", type=Path, help="lee de nuevo los comentarios de TikTok PENDIENTES de un Excel final")
    a = ap.parse_args(argv)
    if a.completar:
        return completar(a.completar, a.espera_captcha)
    return ejecutar(a.desde, a.hasta, a.regiones, a.rss_crudo, a.publicaciones or [], not a.sin_tiktok_comentarios,
                    a.espera_captcha, not a.no_registrar)


if __name__ == "__main__":
    sys.exit(main())
