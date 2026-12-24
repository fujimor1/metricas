# RSS-Metricas-Final

Automatización completa para las publicaciones de las empresas agroindustriales (Norte y Sur). Con **un solo comando**:

```
RSS.app  ──►  publicaciones nuevas  ──►  métricas  ──►  comentarios  ──►  Excel final por región
(Agro - Norte         (17 columnas             (Facebook, Instagram,    (Facebook, Instagram,   (Publicaciones,
 y Agro - Sur)         de la BD)                TikTok, LinkedIn)        LinkedIn y, al final,    Comentarios y
                                                                         TikTok)                 Revisión)
```

1. **Capta** las publicaciones de los paquetes "Agro - Norte" y "Agro - Sur" de RSS.app, las asocia a su `ID_EMPRESA` y redacta título, resumen, categoría y etiqueta con las reglas locales de siempre. Omite lo ya registrado.
2. **Mide** me gusta, comentarios, compartidos y vistas de cada publicación.
3. **Lee el texto de los comentarios** (con emojis, stickers, imágenes y respuestas).
4. **Arma un Excel final por región** listo para revisar.

> Las bases `BD_Empresas Agroindustriales.xlsx` solo se **leen**; el programa nunca las modifica.

---

## Índice

1. [Qué necesitas](#1-qué-necesitas)
2. [Instalación (solo la primera vez)](#2-instalación-solo-la-primera-vez)
3. [Iniciar sesión en las redes (solo la primera vez)](#3-iniciar-sesión-en-las-redes-solo-la-primera-vez)
4. [Ejecutar el flujo, paso a paso](#4-ejecutar-el-flujo-paso-a-paso)
5. [El captcha de TikTok](#5-el-captcha-de-tiktok)
6. [Qué se genera y cómo leerlo](#6-qué-se-genera-y-cómo-leerlo)
7. [Todas las opciones](#7-todas-las-opciones)
8. [Qué pasa con lo ya entregado](#8-qué-pasa-con-lo-ya-entregado)
9. [Problemas frecuentes](#9-problemas-frecuentes)
10. [Cómo está organizado el código](#10-cómo-está-organizado-el-código)
11. [Pruebas](#11-pruebas)
12. [Privacidad y seguridad](#12-privacidad-y-seguridad)

---

## 1. Qué necesitas

| Requisito | Detalle |
|---|---|
| Windows 10 u 11 | Probado en Windows 10 |
| Python 3.11 o superior | Probado con 3.14. Marca "Add Python to PATH" al instalarlo |
| Google Chrome instalado | El programa usa tu Chrome; **no** hace falta `playwright install` |
| Git | Solo para descargar el proyecto |
| Llaves de RSS.app | Para captar las publicaciones (se explican abajo) |
| `BD_Empresas Agroindustriales.xlsx` | Catálogo de cuentas (hoja `Seguidores`) y publicaciones ya registradas (hoja `Publicaciones`) |
| Cuentas secundarias de Instagram, Facebook, TikTok y LinkedIn | Para iniciar sesión. **Usa cuentas secundarias, no las personales** |

## 2. Instalación (solo la primera vez)

Abre **PowerShell** y sigue en orden.

**Paso 1. Descargar el proyecto**

```powershell
cd D:\protecta\ec4SOA
git clone https://github.com/fujimor1/metricas.git RSS-Metricas-Final
cd RSS-Metricas-Final
```

**Paso 2. Instalar las dos librerías de Python**

```powershell
python -m pip install playwright openpyxl
```

**Paso 3. Guardar las llaves de RSS.app** (se guardan en Windows, nunca en un archivo del proyecto)

```powershell
setx RSS_API_KEY_PRUEBA "TU_LLAVE"
setx RSS_API_SECRET_PRUEBA "TU_SECRETO"
```

Después de `setx` **cierra la ventana de PowerShell y abre una nueva**; si no, no verá las llaves. Para comprobarlo:

```powershell
echo $env:RSS_API_KEY_PRUEBA
```

Si imprime la llave, está bien.

**Paso 4. Indicar dónde está la base**

El programa busca `BD_Empresas Agroindustriales.xlsx` en la carpeta superior a la del proyecto (`D:\protecta\ec4SOA\`). Si la tienes en otra ruta:

```powershell
setx RSS_BD "D:\ruta\BD_Empresas Agroindustriales.xlsx"
```

(también en una ventana nueva después). En esa misma carpeta superior, el programa lee las planillas `Publicaciones_*.xlsx` que hayas entregado antes, para no repetir publicaciones.

**Paso 5. Comprobar que todo está bien**

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q
```

Debe terminar con `... passed`. (Si falta pytest: `python -m pip install pytest`.)

## 3. Iniciar sesión en las redes (solo la primera vez)

Las redes muestran muchos más comentarios con una sesión iniciada. Cada red tiene **su propio perfil** dentro de `data\`, así una sesión no estropea a las otras:

| Red | Perfil | Se usa para |
|---|---|---|
| Instagram | `data\perfil-navegador` | Métricas y comentarios de Instagram. **Instagram exige sesión**: sin ella devuelve cifras viejas |
| Facebook | `data\perfil-navegador-fb` | Solo comentarios. Con sesión de Facebook las métricas salen mal, por eso va separado |
| TikTok | `data\perfil-navegador-tt` | Comentarios de TikTok |
| LinkedIn | `data\perfil-navegador-li` | Comentarios de LinkedIn |

Para cada red, ejecuta (una a la vez):

```powershell
python scripts\iniciar_sesion.py instagram
python scripts\iniciar_sesion.py facebook
python scripts\iniciar_sesion.py tiktok
python scripts\iniciar_sesion.py linkedin
```

Cada comando:
1. Abre una ventana de **Chrome normal** en la página de inicio de sesión.
2. **Tú** escribes usuario y contraseña (el programa nunca los ve).
3. Cuando ya estés dentro, **cierra la ventana**. La sesión queda guardada.

Si una red dice que el navegador "no es seguro", repite el comando: se abre con tu Chrome normal precisamente para evitarlo. Si hay verificación en dos pasos, complétala en la misma ventana.

> No abras dos ventanas de inicio de sesión a la vez, ni lances el flujo mientras hay una abierta: comparten el perfil.

## 4. Ejecutar el flujo, paso a paso

**Paso 1.** Abre PowerShell en la carpeta del proyecto:

```powershell
cd D:\protecta\ec4SOA\RSS-Metricas-Final
```

**Paso 2.** Lanza el flujo con el rango de fechas de **publicación** que quieres (hora de Lima):

```powershell
.\ejecutar.cmd --desde 2026-12-20 --hasta 2026-12-23
```

Sin `--desde`/`--hasta` toma de hace 2 días a hoy:

```powershell
.\ejecutar.cmd
```

**Paso 3.** Mira cómo avanza. Verás cuatro etapas por región:

```
1/4 Captando publicaciones de RSS.app del 20/12/2026 al 23/12/2026...
   NORTE: 12 publicaciones nuevas
   SUR: 31 publicaciones nuevas
[NORTE] 2/4 Métricas de 12 publicaciones (Facebook, Instagram, TikTok, LinkedIn)...
[NORTE] 3/4 Comentarios de Facebook, Instagram y LinkedIn...
[NORTE]     Comentarios de TikTok (ventana visible: si pide el captcha, resuélvelo; se espera 5 min).
[NORTE] 4/4 Excel final...
[SUR] ... (lo mismo)
```

- Las **métricas** tardan unos 6 a 10 segundos por publicación.
- Los **comentarios** de Facebook, Instagram y LinkedIn corren solos.
- **TikTok va al final** y abre una ventana visible (ver la sección 5). Si no vas a estar, usa `--sin-tiktok-comentarios`.
- No uses el equipo para abrir otras sesiones de esas redes mientras corre, y no cierres las ventanas que abra el programa.

**Paso 4.** Al terminar, el programa imprime un resumen con la ruta de cada Excel final:

```
=== RESUMEN ===
SUR: 31 publicaciones (3 sin métricas), 240 comentarios -> ...\salida\2026-12-23_1500_20-12_al_23-12\RSS_Final_Sur_20-12_al_23-12_2026.xlsx
Carpeta de la corrida: ...\salida\2026-12-23_1500_20-12_al_23-12
```

**Paso 5.** Abre el Excel final de cada región y revisa (sección 6).

**Paso 6.** Si el resumen dice que hay publicaciones de TikTok **PENDIENTES**, complétalas (sección 5).

### Probar sin gastar nada (recomendado la primera vez)

```powershell
.\ejecutar.cmd --desde 2026-12-22 --hasta 2026-12-23 --regiones SUR --no-registrar --sin-tiktok-comentarios
```

Solo el Sur, sin pedir captcha y **sin marcar nada como entregado**, así que si algo sale mal puedes repetirlo.

## 5. El captcha de TikTok

TikTok pide un captcha de "arrastra el deslizador" para entregar los comentarios, **incluso con sesión**. El programa **no lo salta ni lo resuelve**: lo resuelves tú.

Cómo funciona:
1. Todo lo demás (métricas, Facebook, Instagram, LinkedIn) corre sin intervención. **TikTok se deja para el final.**
2. Se abre una ventana de Chrome visible que va leyendo los videos.
3. Cuando aparezca el captcha, **arrastra el deslizador** hasta encajar la pieza. El programa detecta que lo resolviste y sigue solo.
4. **No cierres la ventana**: se cierra sola al terminar. Si la cierras, esa lectura se pierde.
5. Si pasan 5 minutos sin resolverlo (se cambia con `--espera-captcha 10`), esa publicación queda **PENDIENTE** en la hoja Revisión y la corrida continúa.

Puede aparecer **más de una vez** en la misma corrida (por ejemplo, otra vez en el reintento de un video que TikTok niega con la sesión).

### Completar lo pendiente

Cuando estés frente a la pantalla, usa el comando que imprime el resumen:

```powershell
.\ejecutar.cmd --completar "salida\2026-12-23_1500_20-12_al_23-12\RSS_Final_Sur_20-12_al_23-12_2026.xlsx"
```

Solo vuelve a leer los videos pendientes y actualiza ese Excel (lo ya leído no se pierde). Si el Excel está abierto, guarda una copia con `_completado` en el nombre. Cierra el Excel antes para evitarlo.

### Videos que TikTok niega con la sesión

A veces TikTok responde "Este vídeo no está disponible en tu país o región" con la cuenta iniciada, pero el video **sí se ve sin sesión**. El programa lo detecta y lo reintenta sin sesión (también con captcha).

## 6. Qué se genera y cómo leerlo

Cada corrida crea su carpeta en `salida\<fecha>_<hora>_<desde>_al_<hasta>\`:

| Archivo | Qué es |
|---|---|
| `RSS_Final_Norte_....xlsx` y `RSS_Final_Sur_....xlsx` | **El resultado.** Un Excel por región |
| `Publicaciones_Norte_....xlsx` y `Publicaciones_Sur_....xlsx` | Lo captado de RSS.app, sin métricas |
| `intermedios\` | Excel de métricas y de comentarios sueltos, `rss_crudo.json` (lo que devolvió RSS.app) y el reporte de métricas |
| `resumen.json` | Cifras de la corrida |

### Hoja `Publicaciones`

Las columnas A a Q de la hoja `Publicaciones` de la BD (FECHA, ID_EMPRESA, ID_TÍTULO, RESUMEN, CATEGORÍA, ETIQUETA, ME GUSTA, COMENTARIOS, COMPARTIDOS, REPRODUCCIÓN, reacciones de Facebook y LINK) más una columna **NOTA**.
- Ordenada de la publicación **más antigua a la más reciente**.
- Fila en **naranja** = no se pudieron leer las métricas (contenido no disponible o restringido).
- `NOTA` explica el motivo y avisa si faltan comentarios.

### Hoja `Comentarios`

| Columna | Contenido |
|---|---|
| FECHA | Fecha de la **publicación** (no del comentario), para asociarlos |
| ID_EMPRESA, ID_TÍTULO | De la publicación |
| NOMBRE | Quien comentó |
| COMENTARIO | El texto, con emojis. Los adjuntos van como `[Sticker]`, `[Imagen]`, `[GIF]`, `[Video]`. Las respuestas a comentarios también son filas |
| SENTIMIENTO, PALABRA CLAVE | Vacías (falta el analizador de sentimiento) |
| Enlace, FUENTE | Link de la publicación y red (Facebook, Instagram, TikTok, LinkedIn) |

Ordenada por fecha de publicación; dentro de cada publicación, del comentario más antiguo al más reciente.

### Hoja `Revisión`

Una fila por publicación con cuántos comentarios se leyeron y **por qué faltan**. Estados frecuentes:

| Estado | Significa |
|---|---|
| Comentarios visibles recuperados | Se leyeron todos los visibles |
| Comentarios visibles recuperados (50 de 57 que indica Facebook; …) | La red cuenta 57, pero solo muestra 50: el resto está **oculto, filtrado o eliminado**. No se pueden traer |
| Sin comentarios visibles en LinkedIn / Sin comentarios disponibles en TikTok | La publicación no muestra comentarios |
| Comentarios limitados por la cuenta | Instagram: la cuenta restringió los comentarios |
| Sin comentarios propios de Instagram | Todo lo que ve Instagram son comentarios de Facebook republicados |
| Video no disponible en TikTok / Contenido no disponible en Facebook | Borrado, privado o restringido |
| **PENDIENTE: TikTok pidió un captcha que no se resolvió a tiempo** | Falta leerlo: usa `--completar` |

## 7. Todas las opciones

```powershell
.\ejecutar.cmd [opciones]
```

| Opción | Para qué |
|---|---|
| `--desde AAAA-MM-DD` / `--hasta AAAA-MM-DD` | Rango de fechas de publicación (por defecto: hace 2 días hasta hoy) |
| `--regiones SUR` (o `NORTE`) | Procesa solo una región (por defecto, las dos) |
| `--sin-tiktok-comentarios` | No lee comentarios de TikTok (no pide captcha; las métricas de TikTok sí se miden) |
| `--espera-captcha 10` | Minutos de espera por cada captcha (por defecto 5) |
| `--no-registrar` | Prueba: no marca lo entregado, la próxima corrida lo vuelve a traer |
| `--rss-crudo ruta\rss_crudo.json` | Repite una corrida con lo que RSS.app devolvió antes, **sin llamar a RSS.app** |
| `--publicaciones archivo.xlsx` | Salta RSS.app y usa un Excel de publicaciones ya armado (17 columnas de la BD) |
| `--completar RSS_Final_....xlsx` | Lee de nuevo los comentarios de TikTok PENDIENTES de ese Excel |

Ejemplos:

```powershell
# Corrida normal de los últimos tres días
.\ejecutar.cmd

# Solo el Norte, sin TikTok
.\ejecutar.cmd --desde 2026-12-20 --hasta 2026-12-23 --regiones NORTE --sin-tiktok-comentarios

# Repetir una corrida sin volver a llamar a RSS.app
.\ejecutar.cmd --rss-crudo "salida\2026-12-23_1500_20-12_al_23-12\intermedios\rss_crudo.json" --desde 2026-12-20 --hasta 2026-12-23 --no-registrar

# Medir un Excel de publicaciones que ya tienes
.\ejecutar.cmd --publicaciones "C:\ruta\Publicaciones_Sur.xlsx"
```

También funcionan las piezas por separado (desde la carpeta del proyecto, con `$env:PYTHONPATH="src"`):

```powershell
python -X utf8 -m metricas_redes recolectar --excel archivo.xlsx           # solo métricas
python -X utf8 -m metricas_redes comentarios --excel archivo.xlsx          # solo comentarios
python -X utf8 -m metricas_redes comentarios --excel archivo.xlsx --plataformas facebook linkedin
python -X utf8 scripts\armar_excel.py --metricas M.xlsx --comentarios C1.xlsx C2.xlsx --salida Final.xlsx
```

## 8. Qué pasa con lo ya entregado

- El programa **no repite** publicaciones que ya estén en la BD, en tus planillas `Publicaciones_*.xlsx` de la carpeta superior o que él mismo ya haya entregado (`data\vistos.json`).
- Lo entregado se registra **solo al terminar bien** todo el flujo. Si la corrida falla a la mitad, no se registra nada y puedes repetirla.
- Con `--no-registrar` nunca se registra (útil para pruebas).
- Cada feed de RSS.app entrega solo sus 5 a 50 publicaciones más recientes. Si una cuenta publica mucho entre dos corridas, las más antiguas pueden perderse: corre con frecuencia.

## 9. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `KeyError: 'RSS_API_KEY_PRUEBA'` | Falta la llave. Repite el paso 3 de la instalación y **abre una PowerShell nueva** |
| `No hay un paquete que contenga 'Agro - Norte'` | La llave no corresponde a la cuenta de RSS.app que tiene los paquetes |
| Instagram devuelve error de sesión (`session_required`) | Falta o venció la sesión: `python scripts\iniciar_sesion.py instagram` |
| Instagram da `Comentarios limitados por la cuenta` | La cuenta de la empresa limitó los comentarios. No es un error del programa |
| Facebook: muchas publicaciones `no disponible` | Normal para algunas (por ejemplo enlaces `m.facebook.com` de ciertas páginas). Si son todas, revisa que la sesión de Facebook siga activa |
| TikTok pide captcha siempre | Es normal; ver sección 5 |
| `TikTok pidió un captcha que no se resolvió a tiempo` | Nadie lo resolvió. Usa `--completar` cuando estés frente a la pantalla |
| Error `Target page, context or browser has been closed` | Se cerró una ventana que abrió el programa. Repite; no la cierres |
| `PermissionError` al guardar un Excel | El Excel está abierto. Ciérralo y repite |
| Una red dice "navegador no seguro" al iniciar sesión | Usa `scripts\iniciar_sesion.py` (abre tu Chrome normal), no un navegador automatizado |
| Las sesiones dejaron de funcionar | Caducan cada cierto tiempo. Repite el paso 3 para esa red |
| Comentarios de LinkedIn con pocos resultados | Sin sesión LinkedIn solo muestra unos pocos; con sesión se leen todos. Revisa que `perfil-navegador-li` esté iniciado |

Los registros detallados de cada corrida quedan en `logs\`.

## 10. Cómo está organizado el código

```
RSS-Metricas-Final/
├── ejecutar.cmd            ← lanzador (el comando de siempre)
├── config/config.toml      ← navegador, perfiles, esperas, reintentos
├── scripts/
│   ├── iniciar_sesion.py   ← inicia sesión en una red (Chrome normal)
│   └── armar_excel.py      ← une métricas y comentarios en un Excel final
├── src/
│   ├── flujo/              ← el orquestador (python -m flujo)
│   │   ├── pipeline.py     ←   encadena captación → métricas → comentarios → Excel
│   │   └── excel_final.py  ←   arma el Excel final y completa pendientes
│   ├── agro_rss/           ← captación desde RSS.app (cuentas, redacción, duplicados)
│   └── metricas_redes/     ← métricas y comentarios (domain ← application ← infrastructure ← interface)
├── tests/                  ← pruebas automáticas
└── data/                   ← perfiles con sesión y vistos.json (NO se suben a Git)
```

Notas de diseño:
- Playwright admite **un solo navegador por proceso**, por eso cada etapa pesada corre en su propio proceso y las redes se abren una tras otra.
- Los comentarios de TikTok se obtienen de las respuestas de red de TikTok (`/api/comment/list`) y los de Facebook, Instagram y LinkedIn desde la página (abriendo respuestas y "ver más").
- Los textos de título, resumen, categoría y etiqueta salen de reglas locales, sin IA externa: **revísalos antes de pegarlos en la BD**.

## 11. Pruebas

```powershell
$env:PYTHONPATH = "src"
python -m pytest -q
```

Cubren los lectores de cada red, el armado del Excel, los perfiles y la robustez ante errores. No abren navegadores ni llaman a las redes.

## 12. Privacidad y seguridad

- `data\` (perfiles con **cookies de tus cuentas**), `salida\` (comentarios de personas reales), `logs\` y `artifacts\` están en `.gitignore`: **nunca se suben a Git**. No los compartas.
- Las llaves de RSS.app viven en variables de entorno de Windows, nunca en el código ni en archivos.
- Usa **cuentas secundarias** para iniciar sesión.
- El programa **no resuelve ni esquiva captchas**: los resuelve una persona.
- La base `BD_Empresas Agroindustriales.xlsx` solo se lee.
