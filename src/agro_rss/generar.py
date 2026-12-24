"""Capta las publicaciones nuevas de RSS.app (paquetes Agro - Norte y Agro - Sur) en el formato de BD_Empresas Agroindustriales.xlsx.

Las metricas (ME GUSTA ... ME ENOJA) se dejan SIEMPRE vacias: las llena una persona.
Uso:  python -m agro_rss.generar [--desde AAAA-MM-DD] [--hasta AAAA-MM-DD] [--sin-guardar]
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import cuentas, redaccion, rssapp

RAIZ = Path(__file__).resolve().parents[2]
CARPETA = RAIZ.parent                      # ec4SOA: ahí están la BD y las planillas Publicaciones_*.xlsx entregadas antes
BD = Path(os.environ.get("RSS_BD") or CARPETA / "BD_Empresas Agroindustriales.xlsx")
ESTADO = RAIZ / "data" / "vistos.json"
SALIDA = RAIZ / "salida"
LIMA = dt.timezone(dt.timedelta(hours=-5))
BUNDLES = {"NORTE": "Agro - Norte", "SUR": "Agro - Sur"}
ENCABEZADO = ["FECHA", "ID_EMPRESA", "ID_TÍTULO", "RESUMEN", "CATEGORÍA", "ETIQUETA", "ME GUSTA", "COMENTARIOS", "COMPARTIDOS",
              "REPRODUCCIÓN", "ME ENCANTA", "ME IMPORTA", "ME DIVIERTE", "ME ASOMBRA", "ME ENTRISTECE", "ME ENOJA", "LINK"]


def canonico(url):
    p = urlsplit((url or "").strip())
    host = (p.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("web.")
    ruta = p.path.rstrip("/").lower()
    return f"{host}{ruta}" + (f"?{p.query}" if host.endswith("facebook.com") and "story_fbid" in p.query else "")


def enlaces_previos(incluir_salida=True):
    """Todo lo ya registrado: la BD (solo lectura), las planillas anteriores y lo que este programa ya entrego."""
    vistos = set(json.loads(ESTADO.read_text(encoding="utf-8"))) if ESTADO.exists() else set()
    for ruta in glob.glob(str(CARPETA / "Publicaciones_*.xlsx")) + (glob.glob(str(SALIDA / "*.xlsx")) if incluir_salida else []):
        wb = openpyxl.load_workbook(ruta, read_only=True)
        for fila in wb.worksheets[0].iter_rows(min_row=2, min_col=17, max_col=17, values_only=True):
            if fila[0]:
                vistos.add(canonico(fila[0]))
        wb.close()
    wb = openpyxl.load_workbook(BD, read_only=True, data_only=True)
    for fila in wb["Publicaciones"].iter_rows(min_row=2, min_col=17, max_col=17, values_only=True):
        if fila[0]:
            vistos.add(canonico(fila[0]))
    wb.close()
    return vistos


def recolectar(desde, hasta, crudo=None, guardar_crudo=None):
    """`crudo`: volcado JSON de una corrida anterior ({paquete: [feeds]}) para repetir sin llamar a RSS.app.
    `guardar_crudo`: ruta donde guardar lo que devuelve RSS.app en esta corrida."""
    por_clave, _ = cuentas.cargar_catalogo(BD)
    filas = {"NORTE": [], "SUR": []}
    sin_cuenta = []
    volcado = {}
    for region, nombre in BUNDLES.items():
        if crudo is not None:
            feeds = crudo[nombre]
        else:
            feeds = list(rssapp.feeds_del_bundle(rssapp.buscar_bundle(nombre)))
        volcado[nombre] = feeds
        for feed in feeds:
            hallada = por_clave.get(cuentas.clave_cuenta(feed.get("source_url")))
            if not hallada:
                sin_cuenta.append(feed.get("source_url"))
                continue
            for it in feed.get("items", []):
                try:
                    fecha = dt.datetime.fromisoformat(it["date_published"].replace("Z", "+00:00")).astimezone(LIMA).date()
                except (KeyError, ValueError):
                    continue
                if desde <= fecha <= hasta and it.get("url"):
                    filas[region].append((fecha, hallada[0], it))
    if guardar_crudo and crudo is None:
        guardar_crudo.parent.mkdir(parents=True, exist_ok=True)
        guardar_crudo.write_text(json.dumps(volcado, ensure_ascii=False), encoding="utf-8")
    return filas, sin_cuenta


def captar(desde, hasta, carpeta_salida, crudo=None, guardar_crudo=None, amarillo_antes=None):
    """Capta las publicaciones nuevas y escribe un Excel por región en `carpeta_salida`.
    No marca nada como entregado: eso lo hace `registrar_entregados` cuando todo el flujo terminó bien.
    Devuelve ({region: ruta}, vistos_actualizados, sin_cuenta)."""
    vistos = enlaces_previos(incluir_salida=False)
    filas, sin_cuenta = recolectar(desde, hasta, crudo, guardar_crudo)
    rutas = {}
    for region, items in filas.items():
        registros = armar(items, vistos, amarillo_antes)
        rutas[region] = (escribir(region, registros, desde, hasta, carpeta_salida), len(registros))
    return rutas, vistos, sin_cuenta


def registrar_entregados(vistos):
    ESTADO.parent.mkdir(exist_ok=True)
    ESTADO.write_text(json.dumps(sorted(vistos), ensure_ascii=False), encoding="utf-8")


def armar(filas, vistos, repetir_desde=None):
    """Aplica las reglas de redaccion. Una misma publicacion en otra red de la misma empresa conserva titulo/resumen/etiqueta."""
    registros, memoria = [], {}
    for fecha, id_empresa, it in sorted(filas, key=lambda x: (x[0], x[1])):
        enlace = it["url"].strip()
        if canonico(enlace) in vistos and not (repetir_desde and fecha < repetir_desde):
            continue    # ya registrada (salvo el tramo que se pidió repetir, que va en amarillo)
        texto = it.get("description_text") or it.get("title") or ""
        empresa = re.sub(r"\s*\(\w+\)$", "", id_empresa)
        firma = (empresa.lower(), re.sub(r"\W+", "", redaccion.sin_etiquetas(redaccion.limpiar(texto)).lower())[:90])
        if firma in memoria:
            tit, res, cat, eti = memoria[firma]
        else:
            tit, res = redaccion.titulo(texto), redaccion.resumen(texto, empresa)
            cat, eti = redaccion.categoria(texto), redaccion.etiqueta(tit, texto)
            memoria[firma] = (tit, res, cat, eti)
        registros.append([fecha.strftime("%d/%m/%Y"), id_empresa, tit, res, cat, eti] + [None] * 10 + [enlace])
        vistos.add(canonico(enlace))
    return registros


def escribir(region, registros, desde, hasta, carpeta=None):
    nombre = f"Publicaciones_{region.title()}_{desde:%d-%m}_al_{hasta:%d-%m}_{hasta.year}.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = f"{region.title()} {desde:%d-%m} al {hasta:%d-%m}"
    ws.append(ENCABEZADO)
    for r in registros:
        # FECHA como fecha real (no texto): el flujo de métricas y comentarios ordena por ella.
        ws.append([dt.datetime.strptime(r[0], "%d/%m/%Y")] + r[1:])
        ws.cell(ws.max_row, 1).number_format = "dd/mm/yyyy"
    for c in ws[1]:
        c.font = Font(bold=True)
    for i, ancho in enumerate([12, 26, 34, 70, 26, 28] + [11] * 10 + [60], 1):
        ws.column_dimensions[get_column_letter(i)].width = ancho
    ws.freeze_panes = "A2"
    carpeta = Path(carpeta or SALIDA)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / nombre
    wb.save(ruta)
    return ruta


def escribir_juntos(por_region, desde, hasta, amarillo_antes):
    """Un solo Excel con una hoja por región. Las filas con fecha anterior a 'amarillo_antes' van con fondo amarillo."""
    amarillo = PatternFill("solid", start_color="FFFF00", end_color="FFFF00")
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for region, registros in por_region.items():
        ws = wb.create_sheet(f"{region.title()} {desde:%d-%m} al {hasta:%d-%m}")
        ws.append(ENCABEZADO)
        for r in registros:
            ws.append(r)
            if dt.datetime.strptime(r[0], "%d/%m/%Y").date() < amarillo_antes:
                for celda in ws[ws.max_row]:
                    celda.fill = amarillo
        for c in ws[1]:
            c.font = Font(bold=True)
        for i, ancho in enumerate([12, 26, 34, 70, 26, 28] + [11] * 10 + [60], 1):
            ws.column_dimensions[get_column_letter(i)].width = ancho
        ws.freeze_panes = "A2"
    SALIDA.mkdir(exist_ok=True)
    ruta = SALIDA / f"Publicaciones_Agro_Norte_y_Sur_{desde:%d-%m}_al_{hasta:%d-%m}_{hasta.year}.xlsx"
    wb.save(ruta)
    return ruta


def main(argv=None):
    ap = argparse.ArgumentParser()
    hoy = dt.datetime.now(LIMA).date()
    ap.add_argument("--desde", type=dt.date.fromisoformat, default=hoy - dt.timedelta(days=2))
    ap.add_argument("--hasta", type=dt.date.fromisoformat, default=hoy)
    ap.add_argument("--juntos", action="store_true", help="un solo Excel (hoja Norte y hoja Sur)")
    ap.add_argument("--amarillo-antes", type=dt.date.fromisoformat, help="filas con fecha anterior a esta van en amarillo")
    ap.add_argument("--sin-guardar", action="store_true", help="no recuerda los enlaces entregados (para pruebas)")
    a = ap.parse_args(argv)
    vistos = enlaces_previos(incluir_salida=not a.sin_guardar)
    filas, sin_cuenta = recolectar(a.desde, a.hasta)
    if a.juntos:
        por_region = {region: armar(items, vistos, a.amarillo_antes) for region, items in filas.items()}
        ruta = escribir_juntos(por_region, a.desde, a.hasta, a.amarillo_antes or a.desde)
        for region, regs in por_region.items():
            print(f"{region}: {len(regs)} publicaciones")
        print(f"-> {ruta}")
    else:
        for region, items in filas.items():
            registros = armar(items, vistos)
            ruta = escribir(region, registros, a.desde, a.hasta)
            print(f"{region}: {len(registros)} publicaciones nuevas -> {ruta}")
    for u in sin_cuenta:
        print("AVISO: feed sin ID_EMPRESA en el catalogo:", u, file=sys.stderr)
    if not a.sin_guardar:
        ESTADO.parent.mkdir(exist_ok=True)
        ESTADO.write_text(json.dumps(sorted(vistos), ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
