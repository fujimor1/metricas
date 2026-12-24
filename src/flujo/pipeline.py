"""Flujo completo: RSS.app -> publicaciones nuevas -> métricas -> comentarios -> Excel final por región.

Cada paso pesado (métricas, comentarios) corre en su propio proceso: Playwright admite un solo navegador por proceso.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import openpyxl

from agro_rss import generar
from .excel_final import PENDIENTE, armar

ROOT = Path(__file__).resolve().parents[2]
LIMA = dt.timezone(dt.timedelta(hours=-5))
NO_TIKTOK_PLATFORMS = ["facebook", "instagram", "linkedin"]


def _say(message: str = "") -> None:
    print(message, flush=True)


def _run(args: list[str], ok_codes: tuple = (0,)) -> list[str]:
    """Ejecuta `python -m metricas_redes ...` mostrando su salida en vivo; devuelve las líneas."""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": "utf-8"}
    process = subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-m", "metricas_redes", *args], cwd=ROOT, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    lines = []
    for line in process.stdout:
        line = line.rstrip("\n")
        lines.append(line)
        if not re.match(r"^\s*\d\d:\d\d:\d\d (INFO|DEBUG|WARNING|ERROR)", line):  # el log detallado queda en logs\; aquí solo lo importante
            _say("   " + line)
    if process.wait() not in ok_codes:
        raise RuntimeError(f"metricas_redes {' '.join(args[:1])} terminó con error ({process.returncode})")
    return lines


def _find(lines: list[str], pattern: str) -> Path:
    for line in reversed(lines):
        hit = re.search(pattern, line)
        if hit:
            return Path(hit.group(1).strip())
    raise RuntimeError(f"No encontré en la salida: {pattern}")


def _links(path: Path) -> list[str]:
    book = openpyxl.load_workbook(path, read_only=True)
    sheet = book["Publicaciones"] if "Publicaciones" in book.sheetnames else book.worksheets[0]
    return [str(row[16]) for row in sheet.iter_rows(min_row=2, values_only=True) if len(row) > 16 and row[16]]


def medir_y_comentar(publicaciones: Path, destino: Path, con_tiktok: bool, espera_captcha: float, etiqueta: str) -> dict:
    """Métricas + comentarios + Excel final de un Excel de publicaciones. Devuelve el resumen de la región."""
    links = _links(publicaciones)
    if not links:
        _say(f"[{etiqueta}] No hay publicaciones nuevas: se omite.")
        return {"region": etiqueta, "publicaciones": 0}
    inter = destino / "intermedios"
    inter.mkdir(parents=True, exist_ok=True)

    _say(f"[{etiqueta}] 2/4 Métricas de {len(links)} publicaciones (Facebook, Instagram, TikTok, LinkedIn)...")
    lines = _run(["recolectar", "--excel", str(publicaciones)], ok_codes=(0, 1))  # 1 = algún link no se pudo leer (normal)
    metricas = _find(lines, r"Excel\s*:\s*(.+\.xlsx)\s*$")
    reporte = _find(lines, r"Reporte:\s*(.+\.json)\s*$")

    _say(f"[{etiqueta}] 3/4 Comentarios de Facebook, Instagram y LinkedIn...")
    lines = _run(["comentarios", "--excel", str(metricas), "--plataformas", *NO_TIKTOK_PLATFORMS])
    comments = [_find(lines, r"Archivo:\s*(.+\.xlsx)\s*$")]
    if con_tiktok and any("tiktok.com" in link for link in links):
        _say(f"[{etiqueta}]     Comentarios de TikTok (ventana visible: si pide el captcha, resuélvelo; se espera {espera_captcha:g} min).")
        lines = _run(["comentarios", "--excel", str(metricas), "--plataformas", "tiktok", "--espera-captcha", str(espera_captcha)])
        comments.append(_find(lines, r"Archivo:\s*(.+\.xlsx)\s*$"))

    _say(f"[{etiqueta}] 4/4 Excel final...")
    final = destino / f"RSS_Final_{publicaciones.stem.removeprefix('Publicaciones_')}.xlsx"
    resumen = armar(metricas, comments, final)
    for path in (metricas, reporte, *comments):
        shutil.move(str(path), str(inter / path.name))
    resumen.update(region=etiqueta, archivo=str(final))
    return resumen


def ejecutar(desde: dt.date, hasta: dt.date, regiones: list[str], rss_crudo: Path | None, publicaciones: list[Path],
             con_tiktok: bool, espera_captcha: float, registrar: bool) -> int:
    marca = dt.datetime.now(LIMA).strftime("%Y-%m-%d_%H%M")
    destino = ROOT / "salida" / f"{marca}_{desde:%d-%m}_al_{hasta:%d-%m}"
    destino.mkdir(parents=True, exist_ok=True)
    resumenes, vistos = [], None

    if publicaciones:
        _say(f"1/4 Se usan las publicaciones ya armadas: {', '.join(p.name for p in publicaciones)}")
        fuentes = [(p.stem, p) for p in publicaciones]
    else:
        _say(f"1/4 Captando publicaciones de RSS.app del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}...")
        crudo = json.loads(rss_crudo.read_text(encoding="utf-8")) if rss_crudo else None
        rutas, vistos, sin_cuenta = generar.captar(desde, hasta, destino, crudo=crudo,
                                                   guardar_crudo=destino / "intermedios" / "rss_crudo.json")
        for url in sin_cuenta:
            _say(f"   AVISO: el feed {url} no tiene ID_EMPRESA en el catálogo y se omitió.")
        fuentes = []
        for region, (ruta, cantidad) in rutas.items():
            _say(f"   {region}: {cantidad} publicaciones nuevas")
            if region in regiones:
                fuentes.append((region, ruta))

    for etiqueta, ruta in fuentes:
        resumenes.append(medir_y_comentar(ruta, destino, con_tiktok, espera_captcha, etiqueta.upper()))

    if registrar and vistos is not None:
        generar.registrar_entregados(vistos)
        _say("Las publicaciones entregadas quedaron registradas (no se repetirán en la próxima corrida).")
    (destino / "resumen.json").write_text(json.dumps(resumenes, ensure_ascii=False, indent=1), encoding="utf-8")

    _say("\n=== RESUMEN ===")
    pendientes = []
    for r in resumenes:
        if not r.get("publicaciones"):
            _say(f"{r['region']}: sin publicaciones nuevas")
            continue
        _say(f"{r['region']}: {r['publicaciones']} publicaciones ({r['sin_metricas']} sin métricas), "
             f"{r['comentarios']} comentarios -> {r['archivo']}")
        pendientes += [(r["archivo"], link) for link in r["pendientes"]]
    if pendientes:
        _say(f"\n{len(pendientes)} publicaciones de TikTok quedaron PENDIENTES por el captcha. Complétalas con:")
        for archivo in dict.fromkeys(a for a, _ in pendientes):
            _say(f'   python -m flujo --completar "{archivo}"')
    _say(f"Carpeta de la corrida: {destino}")
    return 0


def completar(final: Path, espera_captcha: float) -> int:
    """Vuelve a leer los comentarios de TikTok que quedaron PENDIENTES y actualiza el Excel final."""
    book = openpyxl.load_workbook(final)
    pending = {row[3] for row in book["Revisión"].iter_rows(min_row=2, values_only=True) if str(row[5] or "").startswith(PENDIENTE)}
    if not pending:
        _say("No hay publicaciones pendientes en ese Excel.")
        return 0
    posts = book["Publicaciones"]
    temp = openpyxl.Workbook()
    sheet = temp.active
    sheet.title = "Publicaciones"
    sheet.append([c.value for c in posts[1]][:17])
    for row in posts.iter_rows(min_row=2, values_only=True):
        if row[16] in pending:
            sheet.append(list(row[:17]))
    work = ROOT / "salida" / "intermedios_completar"
    work.mkdir(parents=True, exist_ok=True)
    source = work / f"pendientes_{final.stem}.xlsx"
    temp.save(source)
    _say(f"Se leerán {len(pending)} publicaciones de TikTok (ventana visible; resuelve el captcha si aparece).")
    lines = _run(["comentarios", "--excel", str(source), "--plataformas", "tiktok", "--espera-captcha", str(espera_captcha)])
    new = _find(lines, r"Archivo:\s*(.+\.xlsx)\s*$")
    target = final
    try:
        resumen = armar(final, [final, new], target)
    except PermissionError:
        target = final.with_name(final.stem + "_completado.xlsx")
        resumen = armar(final, [final, new], target)
        _say("El Excel original está abierto: guardé una copia con '_completado'.")
    shutil.move(str(new), str(work / new.name))
    _say(f"Listo: {target}. Pendientes que quedan: {len(resumen['pendientes'])}")
    return 0
