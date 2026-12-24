r"""Abre el navegador del programa (perfil persistente, visible) para iniciar sesión UNA vez en una red social.
La sesión queda guardada en data/perfil-navegador (Instagram, LinkedIn) o, para Facebook, en data/perfil-navegador-fb
(solo para leer comentarios: con sesión de Facebook las métricas salen mal).

Uso:  .venv\Scripts\python.exe -X utf8 scripts\iniciar_sesion.py [instagram|linkedin|facebook|tiktok]
Inicia sesión a mano en la ventana (el programa nunca ve tu contraseña) y luego CIERRA la ventana.
No abras a la vez una corrida de recolectar: comparten el perfil.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URLS = {"instagram": "https://www.instagram.com/accounts/login/", "linkedin": "https://www.linkedin.com/login",
        "facebook": "https://www.facebook.com/login", "tiktok": "https://www.tiktok.com/login"}
# Facebook y TikTok tienen perfil propio (solo para leer comentarios); el resto usa el perfil principal.
PROFILES = {"facebook": "perfil-navegador-fb", "tiktok": "perfil-navegador-tt", "linkedin": "perfil-navegador-li"}
site = sys.argv[1] if len(sys.argv) > 1 else "instagram"

CHROME_CANDIDATES = [Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
                     Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
                     Path.home() / "AppData/Local/Google/Chrome/Application/chrome.exe"]
profile = ROOT / "data" / PROFILES.get(site, "perfil-navegador")
chrome = next((c for c in CHROME_CANDIDATES if c.exists()), None)

if chrome:
    # Chrome normal (sin la marca de automatización de Playwright): así TikTok, Google, etc. no lo toman por "no seguro".
    # La sesión queda en el perfil y las corridas del programa (Playwright) lo reutilizan después.
    import subprocess
    print("Inicia sesión en la ventana y ciérrala cuando termines.")
    profile.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(chrome), f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                    "--lang=es-PE", URLS[site]])
    print("Sesión guardada.")
    raise SystemExit(0)

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(user_data_dir=str(ROOT / "data" / PROFILES.get(site, "perfil-navegador")), channel="chrome",
                                                headless=False, locale="es-PE", timezone_id="America/Lima",
                                                viewport=None)
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(URLS[site])
    print("Inicia sesión en la ventana y ciérrala cuando termines.")
    try:
        page.wait_for_event("close", timeout=0)
        while ctx.pages:
            ctx.pages[0].wait_for_event("close", timeout=0)
    except Exception:
        pass
    try:
        ctx.close()
    except Exception:
        pass
print("Sesión guardada.")
