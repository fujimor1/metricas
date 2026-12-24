"""Titulo, resumen, etiqueta y categoria con reglas locales (sin IA externa), segun PROMT_BD-AGRO y CATEGORIAS."""
import re
import unicodedata

FILLER = {"hoy","sabías","sabias","atención","atencion","conoce","mira","descubre","recuerda","importante","urgente","feliz"}

EMOJI = re.compile("[\U0001F000-\U0001FFFF☀-➿️‍⭐⬆⏩-⏺▪-◾]+")
URL = re.compile(r"https?://\S+|www\.\S+")
ETIQUETAS_SOCIALES = re.compile(r"[#@]\w+")
PARO = {"de", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "e", "o", "u", "a", "en", "con", "por", "para",
        "que", "del", "al", "se", "su", "sus", "lo", "le", "les", "es", "son", "fue", "como", "mas", "más", "este", "esta",
        "estos", "estas", "nuestro", "nuestra", "nuestros", "nuestras", "hoy", "ya", "muy", "te", "tu", "tus", "mi", "nos",
        "ha", "han", "hemos", "ser", "estar", "más", "sobre", "entre", "desde", "hasta", "también", "tambien", "así", "asi",
        "cada", "todo", "toda", "todos", "todas", "qué", "que", "cuando", "donde", "dónde", "gracias", "vamos", "ven",
        "seguimos", "juntos", "somos", "durante", "esta", "semana", "ese", "esa", "eso", "otro", "otra", "tras", "ante"}

# Orden = prioridad (el manual manda: Convocatoria antes que Laboral, Homenaje antes que Actividad con colaboradores).
CATEGORIAS = [
    ("Social", r"notiadas|felicitamos al club|ascenso a la primera"),
    ("Homenaje a colaboradores", r"esfuerzo se reconoce|asistencia perfecta|ganadores? (de|por)"),
    ("Laboral", r"clima laboral|encuesta de clima|espacios de trabajo|ambiente (de trabajo|laboral)|great place|reprogramaci[oó]n|conectados"),
    ("Actividad con colaboradores", r"engre[ií]mos|familia (hass|[a-z]+).{0,20}premi|celebramos y premiamos|seguimos celebrando a nuestra familia"),
    ("Convocatoria", r"convoc|postula|postul[ae]|vacante|buscamos|ficha de inscripci|unete a|únete a|se[ée] parte de nuestro equipo|"
                     r"oportunidad laboral|ofertas? laborales?|reclutamiento|ingres[ao] a laborar|requerimos|te esperamos para (laborar|trabajar)|"
                     r"personal (nuevo|para)|contratamos|trabaja con nosotros|trabaja en|puestos? de trabajo"),
    ("Homenaje a colaboradores", r"homenaje|reconoc.{0,40}(colaborador|trabajador|equipo|años|trayectoria)|felicit.{0,30}(colaborador|trabajador)|"
                                 r"años de servicio|trayectoria|destacad[oa]s? (colaborador|trabajador)|gracias a (cada )?(colaborador|trabajador)"),
    ("Mujeres", r"mujer(es)?|femenin|liderazgo femenino|d[ií]a de la madre|madres\b|ellas\b"),
    ("Medioambiente", r"medio ?ambiente|sostenib|reciclaj|residuos|reforest|biodiversidad|huella de carbono|energ[ií]a (solar|renovable)|"
                      r"cuidado del agua|ahorro de agua|eficiencia h[ií]drica|conservaci[oó]n|econom[ií]a circular|planta de árboles|compostaje"),
    ("Social", r"donaci|donamos|comunidad(es)?|campa[ñn]a (de )?(salud|solidar)|solidari|ni[ñn]os|colegio|escuela|anemia|apoyo a|"
               r"ayuda humanitaria|damnificad|responsabilidad social|voluntari|bienestar de (la poblaci|las familias)|navidad (solidaria|para)|chocolatada|"
               r"canasta|vecinos|beneficiari|asociad[oa]s (a )?adas|adas\b"),
    ("Laboral", r"capacitaci|seguridad (y salud|laboral)|pago de|gratificaci|cts\b|utilidades|beneficio[s]? (laboral|para (los )?trabajador)|"
                r"salud ocupacional|inducci|comunicado (a|para) (los )?(trabajador|colaborador)|charla|taller|brigada|simulacro|epp\b|prevenci[oó]n de riesgos|"
                r"talleres?|capacit"),
    ("Campaña", r"campa[ñn]a (agr[ií]cola|de (cosecha|exportaci|ar[aá]ndano|palta|uva|mango)|20\d\d)|inicio de (la )?(campa|cosecha)|"
                r"cierre de (la )?campa|cosecha de (la )?campa|cosecha\b.{0,30}campa|campa[ñn]a\b.{0,20}(arranca|inicia|cierra|culmina)|"
                r"primer (embarque|contenedor)|zarpa|embarque|temporada (20|de)"),
    ("Efemérides", r"feliz (navidad|a[ñn]o|d[ií]a)|d[ií]a (de|del|mundial|internacional|nacional)|aniversario|feliz\b|saludamos|"
                   r"fiestas patrias|navidad|a[ñn]o nuevo|conmemor|inmaculada|santa rosa|d[ií]a de la"),
    ("Actividad con colaboradores", r"integraci[oó]n|confraternidad|celebr[ao]mos con|compartimos con (nuestros )?(colaborador|trabajador|equipo)|"
                                    r"chocolatada|sorteo|premiaci[oó]n|paseo|cumplea[ñn]|torneo|olimpiada|campeonato|bingo|dinámica|bailoterapia|"
                                    r"pausas activas|show navide|almuerzo (de|con)|cena de (fin|navidad)|nuestros (colaboradores|trabajadores|equipo)|"
                                    r"jornada deportiva|fulbito|gym ?kana|d[ií]a del trabajador|aguinaldo|canasta navide"),
    ("Imagen corporativa", r"nuevo logo|nueva imagen|foto de perfil|foto de portada|identidad (visual|corporativa)|actualizamos nuestro perfil"),
    ("Productos", r"ar[aá]ndano|palta|uva|mango|esp[aá]rrago|cítrico|c[ií]trico|mandarina|granada|variedad|fruta|berries|"
                  r"producto|exportaci|calidad|empaque|packing|proceso de|cultivo|cosecha|fresh|snack|jugo|hass|blueberr|ar[aá]ndanos|"
                  r"pimiento|alcachofa|mercado|clientes|tecnolog[ií]a|innovaci"),
]


def limpiar(texto):
    t = unicodedata.normalize("NFKC", texto or "")   # convierte letras "decorativas" (𝗦𝗘𝗚𝗨𝗜𝗠𝗢𝗦) en texto normal
    t = URL.sub(" ", t)
    t = EMOJI.sub(" ", t)
    t = re.sub(r"[“”\"«»]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def sin_etiquetas(texto):
    return re.sub(r"\s+", " ", ETIQUETAS_SOCIALES.sub(" ", texto)).strip()


def categoria(texto):
    t = limpiar(texto).lower()
    for nombre, patron in CATEGORIAS:
        if re.search(patron, t):
            return nombre
    return "Otros"


def _oraciones(texto):
    return [o.strip(" -–—•·|:;,.¡!¿?") for o in re.split(r"(?<=[.!?])\s+|\s[-–—|•]\s|\n", texto) if len(o.strip()) > 3]


def _palabras(texto):
    return re.findall(r"[\wáéíóúüñÁÉÍÓÚÜÑ][\wáéíóúüñÁÉÍÓÚÜÑ'-]*", texto)


def _natural(palabras):
    """Si el texto viene TODO EN MAYUSCULAS lo pasa a formato oracion."""
    if palabras and sum(p.isupper() for p in palabras if len(p) > 2) > 0.6 * max(len(palabras), 1):
        palabras = [p.lower() for p in palabras]
        palabras[0] = palabras[0].capitalize()
    return palabras


COLA = PARO | {"no", "hay", "qué", "que", "cómo", "como", "sin", "tu", "ahora", "nos", "mejores"}


def _sin_cola(palabras):
    while palabras and palabras[-1].lower() in COLA:
        palabras = palabras[:-1]
    return palabras


def resumen(texto, empresa, maximo=16):
    base = sin_etiquetas(limpiar(texto))
    oraciones = _oraciones(base)
    if not oraciones:
        return f"Publicación de {empresa}."
    palabras = _palabras(oraciones[0])
    if len(palabras) < 6 and len(oraciones) > 1:
        palabras += _palabras(oraciones[1])
    palabras = _natural(palabras)
    return " ".join(_sin_cola(palabras[:maximo]) if len(palabras) > maximo else palabras)


def titulo(texto, maximo=4):
    base = sin_etiquetas(limpiar(texto))
    for oracion in _oraciones(base) or [base]:
        palabras = _natural(_palabras(oracion))
        while palabras and (palabras[0].lower() in FILLER or palabras[0].lower() in {"de", "la", "el", "en", "y", "los", "las", "un", "una", "que"}):
            palabras = palabras[1:]
        palabras = _sin_cola(palabras[:maximo])
        if palabras:
            return " ".join(palabras[:1] and [palabras[0][:1].upper() + palabras[0][1:]] + palabras[1:])
    return "Publicación general"


def etiqueta(titulo_, texto):
    # Prefiere el hashtag mas especifico del propio texto; si no hay, usa el titulo en CamelCase.
    generales = {"agroindustria", "peru", "perú", "agro", "ica", "lalibertad", "ancash", "áncash", "trabajoenequipo", "somosagroindustria", "transformandoelpaís", "transformandoelpais", "noticias", "agroindustria", "somos", "navidad", "feliznavidad"}
    for h in re.findall(r"#(\w{5,})", texto or ""):
        if h.lower() not in generales and not re.fullmatch(r"(hass|mission|danper|camposol|hortifrut|agrokasa|vanguard|safco|athos|chapi|adas|agualima)\w*", h.lower()):
            return h[0].upper() + h[1:]
    palabras = [re.sub(r"[^\wáéíóúüñÁÉÍÓÚÜÑ]", "", p) for p in titulo_.split() if p.lower() not in PARO][:3]
    return "".join(p[:1].upper() + (p[1:].lower() if p.isupper() else p[1:]) for p in palabras if p)
