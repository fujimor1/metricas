# RSS-Metricas-Final

Flujo completo y autónomo para las publicaciones de las empresas agro (Norte y Sur):

```
RSS.app (Agro - Norte / Agro - Sur)  ->  publicaciones nuevas  ->  métricas  ->  comentarios  ->  Excel final por región
        1/4 captación                         (17 columnas BD)      2/4 FB·IG·TikTok·LinkedIn    3/4 FB·IG·LinkedIn, luego TikTok     4/4
```

La captación respeta el flujo original de `agro-rss`: lee los paquetes de RSS.app, asocia cada feed con su ID_EMPRESA del catálogo
`Seguidores`, omite lo ya registrado (BD, planillas `Publicaciones_*.xlsx` entregadas antes y lo que este flujo ya entregó) y redacta
título (≤4 palabras), resumen (≤16), categoría y etiqueta con las reglas locales de siempre.

## Uso

Desde esta carpeta:

```
ejecutar.cmd --desde 2026-12-20 --hasta 2026-12-23
```

Sin argumentos toma de hace 2 días a hoy (hora de Lima). Cada corrida crea `salida\<fecha_hora>_<desde>_al_<hasta>\` con:

| Archivo | Qué es |
|---|---|
| `Publicaciones_Norte_...xlsx`, `Publicaciones_Sur_...xlsx` | Lo captado de RSS.app (métricas vacías) |
| `RSS_Final_Norte_...xlsx`, `RSS_Final_Sur_...xlsx` | **El resultado**: hojas Publicaciones, Comentarios y Revisión |
| `intermedios\` | Excel de métricas, de comentarios y el `rss_crudo.json` de la corrida |
| `resumen.json` | Cifras de la corrida |

El Excel final:
- **Publicaciones**: columnas A–Q de la BD con métricas + NOTA, de la más antigua a la más reciente (naranja = sin lectura de métricas).
- **Comentarios**: FECHA = fecha de la **publicación** (para asociarlos), ID_EMPRESA, ID_TÍTULO, NOMBRE, COMENTARIO (con emojis, `[Sticker]`, `[Imagen]`, `[GIF]`, respuestas), SENTIMIENTO y PALABRA CLAVE vacíos, Enlace y FUENTE.
- **Revisión**: una fila por publicación con cuántos comentarios se leyeron y por qué faltan (ocultos o eliminados por la red, video no disponible, etc.).

Opciones útiles:

| Opción | Para qué |
|---|---|
| `--regiones SUR` | Solo una región |
| `--rss-crudo ruta\rss_crudo.json` | Repite una corrida con lo que RSS.app devolvió antes (sin llamarlo) |
| `--publicaciones X.xlsx` | Salta RSS.app y usa un Excel de publicaciones ya armado |
| `--sin-tiktok-comentarios` | No lee comentarios de TikTok (cero intervención) |
| `--espera-captcha 10` | Minutos de espera por cada captcha de TikTok (5 por defecto) |
| `--no-registrar` | Prueba: no marca lo entregado, así la próxima corrida lo vuelve a traer |
| `--completar RSS_Final_...xlsx` | Lee de nuevo los comentarios de TikTok que quedaron PENDIENTES |

Lo entregado se registra en `data\vistos.json` **solo al terminar bien**, para no repetirlo en la siguiente corrida.

## TikTok y el captcha

TikTok pide un captcha de "arrastra el deslizador" para entregar los comentarios, incluso con sesión. El programa **no lo salta**:
- Todo lo demás (Facebook, Instagram, LinkedIn y las métricas) corre solo; **TikTok se deja para el final**.
- Se abre una ventana visible; si aparece el captcha, una persona lo resuelve y el programa continúa solo (espera `--espera-captcha` minutos).
- Si nadie lo resuelve, esas publicaciones quedan como **PENDIENTE** en Revisión y la corrida avisa. Se completan después con
  `ejecutar.cmd --completar "<Excel final>"`. Si TikTok niega un video con la sesión ("no disponible en tu país"), se reintenta
  sin sesión, donde sí se ve.

## Primera vez en un equipo

1. Python 3.11+ con `pip install playwright openpyxl` (usa el Chrome instalado; no hace falta `playwright install`).
2. **Llaves de RSS.app** como variables de entorno (nunca se guardan en archivos): `RSS_API_KEY_PRUEBA` y `RSS_API_SECRET_PRUEBA`.
3. **Sesiones** (una sola vez; abre un Chrome normal, inicias sesión con una cuenta secundaria y lo cierras):
   ```
   python scripts\iniciar_sesion.py instagram
   python scripts\iniciar_sesion.py facebook
   python scripts\iniciar_sesion.py tiktok
   python scripts\iniciar_sesion.py linkedin
   ```
   Cada red tiene su perfil en `data\` (`perfil-navegador` = Instagram y las métricas, `-fb`, `-tt`, `-li`). Facebook va aparte porque con
   sesión de Facebook las métricas salen mal.
4. `BD_Empresas Agroindustriales.xlsx` se espera en la carpeta superior (`..\`). Para otra ruta, define la variable `RSS_BD`. Solo se lee.

Instagram necesita sesión sí o sí (sin ella devuelve cifras viejas): el programa se detiene con un aviso claro si falta.

## Qué se copió de dónde

- `src\agro_rss`: de `agro-rss` (captación), con la salida por función, BD configurable y fechas como fecha real.
- `src\metricas_redes`: de `metricas-redes\201226` (métricas y comentarios), con `--plataformas` y `--espera-captcha` en `comentarios`.
- `src\flujo`: nuevo; encadena todo. `scripts\armar_excel.py` usa el mismo armado.
- Las carpetas originales no se tocaron.

## Pruebas

```
set PYTHONPATH=src
python -m pytest -q
```
