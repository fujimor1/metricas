r"""Une métricas y comentarios en un Excel final.
Uso:  python -X utf8 scripts\armar_excel.py --metricas X_metricas.xlsx --comentarios Comentarios_1.xlsx [Comentarios_2.xlsx ...] --salida Final.xlsx
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from flujo.excel_final import armar  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--metricas", type=Path, required=True)
parser.add_argument("--comentarios", type=Path, nargs="+", required=True)
parser.add_argument("--salida", type=Path, required=True)
args = parser.parse_args()
print(args.salida, armar(args.metricas, args.comentarios, args.salida))
