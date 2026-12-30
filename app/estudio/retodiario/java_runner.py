# Copiado de Reto Diario (nucleo/java_runner.py, proyecto propio) el 10-12-2026
# para Estudio DAM v3: así el servidor no importa código de fuera de la app. Cambios marcados con «v3».
"""Compila y ejecuta código Java contra los tests de un ejercicio.

No usa nada fuera de la librería estándar: lanza `javac` y `java` como subprocesos,
cada test en una carpeta temporal propia y con límite de tiempo y memoria.
"""

import glob
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata

ES_WINDOWS = os.name == "nt"
SIN_VENTANA = 0x08000000 if ES_WINDOWS else 0
TIMEOUT_COMPILAR = 60
TIMEOUT_TEST = 10
MAX_SALIDA = 6000

_jdk_cache = {}


def _exe(nombre):
    return nombre + ".exe" if ES_WINDOWS else nombre


def buscar_jdk(java_home=""):
    """Busca un JDK con javac. Incluye el JDK que trae Eclipse (JustJ)."""
    if java_home in _jdk_cache:
        return _jdk_cache[java_home]
    candidatos = []
    if java_home:
        candidatos.append(java_home)
    if os.environ.get("JAVA_HOME"):
        candidatos.append(os.environ["JAVA_HOME"])
    javac = shutil.which("javac")
    if javac:
        candidatos.append(os.path.dirname(os.path.dirname(os.path.realpath(javac))))
    casa = os.path.expanduser("~")
    patrones = [
        os.path.join(casa, ".p2", "pool", "plugins", "org.eclipse.justj.openjdk.hotspot.jre.full*", "jre"),
        os.path.join(casa, ".jdks", "*"),
        r"C:\Program Files\Java\*",
        r"C:\Program Files\Eclipse Adoptium\*",
        r"C:\Program Files\Microsoft\jdk*",
        r"C:\Program Files\Zulu\*",
        r"C:\Program Files\Amazon Corretto\*",
        os.path.join(casa, "eclipse", "*", "eclipse", "plugins", "org.eclipse.justj.openjdk.hotspot.jre.full*", "jre"),
    ]
    for patron in patrones:
        candidatos.extend(sorted(glob.glob(patron), reverse=True))

    encontrado = None
    for home in candidatos:
        javac = os.path.join(home, "bin", _exe("javac"))
        java = os.path.join(home, "bin", _exe("java"))
        if os.path.isfile(javac) and os.path.isfile(java):
            encontrado = {"home": home, "javac": javac, "java": java, "version": _version(java)}
            break
    _jdk_cache[java_home] = encontrado
    return encontrado


def _version(java):
    try:
        r = subprocess.run([java, "-version"], capture_output=True, timeout=15, creationflags=SIN_VENTANA)
        texto = (r.stderr or r.stdout).decode("utf-8", "replace")
        m = re.search(r'version "([^"]+)"', texto)
        return m.group(1) if m else texto.splitlines()[0] if texto else "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


_TOKENS = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|/\*.*?\*/|//[^\n]*', re.S)


def _sin_comentarios(codigo):
    def reemplazo(m):
        t = m.group(0)
        return '""' if t.startswith('"') else "' '" if t.startswith("'") else " "
    return _TOKENS.sub(reemplazo, codigo)


def _paquete(codigo):
    m = re.search(r"^\s*package\s+([\w.]+)\s*;", _sin_comentarios(codigo), re.M)
    return m.group(1) if m else None


def _clase_main(codigo):
    limpio = _sin_comentarios(codigo)
    m = re.search(r"\bstatic\s+(?:final\s+)?void\s+main\s*\(", limpio)
    if not m:
        return None
    clases = list(re.finditer(r"\b(?:class|record|enum)\s+(\w+)", limpio[:m.start()]))
    return clases[-1].group(1) if clases else None


def nombre_fichero(codigo):
    limpio = _sin_comentarios(codigo)
    m = re.search(r"\bpublic\s+(?:(?:final|abstract|sealed)\s+)*(?:class|interface|enum|record)\s+(\w+)", limpio)
    if not m:
        m = re.search(r"\b(?:class|interface|enum|record)\s+(\w+)", limpio)
    return (m.group(1) if m else "Main") + ".java"


def leer_fuentes(codigo="", ruta=""):
    """Devuelve [(nombre_fichero, codigo)] a partir de código pegado o de una ruta."""
    if ruta:
        ruta = ruta.strip().strip('"')
        if os.path.isdir(ruta):
            ficheros = sorted(glob.glob(os.path.join(ruta, "*.java")))
            if not ficheros:
                raise ValueError("La carpeta no contiene ningún fichero .java")
        elif os.path.isfile(ruta) and ruta.lower().endswith(".java"):
            ficheros = [ruta]
        else:
            raise ValueError("No encuentro ese fichero .java o carpeta. Revisa la ruta.")
        fuentes = []
        for f in ficheros:
            with open(f, "rb") as fh:
                crudo = fh.read()
            try:
                texto = crudo.decode("utf-8-sig")
            except UnicodeDecodeError:
                # Eclipse en Windows a veces guarda en Cp1252.
                texto = crudo.decode("cp1252", errors="replace")
            fuentes.append((os.path.basename(f), texto))
        return fuentes
    if not codigo.strip():
        raise ValueError("Pega tu código o indica la ruta de tu fichero .java")
    return [(nombre_fichero(codigo), codigo)]


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto or "")
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    texto = re.sub(r"\s+", " ", texto.lower()).strip()
    # printf/String.format usan el idioma del sistema (12,5) y println usa punto (12.5): valen los dos.
    texto = re.sub(r"(?<=\d),(?=\d)", ".", texto)
    # Tampoco importa si hay espacio antes de € o %.
    return re.sub(r" (?=[€%])", "", texto)


# Unidades escritas de varias formas: todas valen lo mismo («4 minutos 17 segundos» == «4 min 17 s»).
_UNIDADES = [
    (r"\b(?:minutos|minuto|mins)\b", "min"),
    (r"\b(?:segundos|segundo|segs|seg|secs|sec)\b", "s"),
    (r"\b(?:horas|hora|hrs|hr)\b", "h"),
    (r"\b(?:kilometros|kilometro|kms)\b", "km"),
    (r"\b(?:metros|metro)\b", "m"),
    (r"\b(?:euros|euro|eur)\b", "€"),
    (r"\bcentimo\b", "centimos"),
    (r"\b(?:por ciento|porciento)\b", "%"),
]


def normalizar_flexible(texto):
    """Como normalizar(), pero sin tener en cuenta los espacios alrededor de los signos («a = 3 , b» == «a=3,b»)
    ni cómo se escriben las unidades («minutos» == «min»)."""
    texto = normalizar(texto)
    for patron, unidad in _UNIDADES:
        texto = re.sub(patron, unidad, texto)
    texto = re.sub(r" (?=[€%])", "", texto)
    return re.sub(r" ?([,;:=()\[\]{}|]) ?", r"\1", texto)


def _recortar(texto):
    return texto if len(texto) <= MAX_SALIDA else texto[:MAX_SALIDA] + "\n… (salida recortada)"


# ------------------------------------------------------------------ clasificación de fallos
# Cada fallo es {"texto", "tipo", "linea", "fichero"}:
#   tipo "errata" (naranja, no impide completar): escrito de otra forma (una letra, un signo, otra palabra
#       en el texto…) pero con los mismos resultados.
#   tipo "logica" (rojo): el programa hace otra cosa (otro número o valor, otra estructura, una excepción…)

def _fallo(texto, tipo="logica", linea=None, fichero=None, detalle=None):
    return {"texto": texto, "tipo": tipo, "linea": linea, "fichero": fichero, "detalle": detalle}


# Un número pegado a letras («4x4», «x2») es una palabra, no un resultado.
_TOKEN = re.compile(r"-?\d+(?:\.\d+)?(?![\w])|\w+|[^\w\s]")
_NEGACIONES = {"no", "ni", "not", "sin", "non"}


def _tokens(texto):
    return _TOKEN.findall(normalizar_flexible(texto))


def _es_valor(t):
    # Números, booleanos y letras sueltas (una letra distinta es otro resultado, no una errata).
    return bool(re.fullmatch(r"-?\d+(?:\.\d+)?", t)) or t in ("true", "false", "null") or len(t) == 1 and t.isalnum()


def _distancia(a, b):
    """Distancia de edición contando como 1 el intercambio de dos letras seguidas (Damerau)."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


# Palabras de relleno que pueden sobrar o faltar sin cambiar el resultado.
_RELLENO = {"de", "del", "la", "el", "los", "las", "lo", "un", "una", "unos", "unas", "y", "e", "o", "u", "a", "al",
            "en", "por", "para", "con", "es", "son", "que", "se", "su", "sus", "le", "total", "tu", "mi", "the", "of"}


def _token_suelto_es_errata(t):
    """Un token que sobra o falta: los signos y las palabras de relleno son erratas; el resto, no."""
    return not t[0].isalnum() and t[0] != "-" or t in _RELLENO


def _comparar_linea(esperado, linea):
    """Compara lo esperado con una línea de la salida. Devuelve (iguales, "ok"|"errata"|"logica")."""
    import difflib
    a, b = _tokens(esperado), _tokens(linea)
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    # Lo que sobra al principio o al final de la línea no importa (lo esperado puede ser solo una parte).
    while ops and ops[0][0] == "insert":
        ops.pop(0)
    while ops and ops[-1][0] == "insert":
        ops.pop()
    iguales = sum(i2 - i1 for op, i1, i2, _, _ in ops if op == "equal")
    # Si la línea tiene números o true/false, lo que manda son esos valores: si coinciden, que el texto de
    # alrededor esté escrito de otra forma («Ritmo: 4 minutos y 17 seg» frente a «Ritmo: 4 min 17 s») es una errata.
    con_valores = any(_es_valor(t) and not (len(t) == 1 and t.isalpha()) for t in a)
    tipo = "ok"
    for op, i1, i2, j1, j2 in ops:
        if op == "equal":
            continue
        ta, tb = a[i1:i2], b[j1:j2]
        pares = list(zip(ta, tb)) if op == "replace" else []
        sueltos = ta[len(pares):] + tb[len(pares):]
        for x, y in pares:
            # Una letra suelta solo es un «resultado» frente a otra letra suelta («b» frente a «l»);
            # frente a una palabra («m» frente a «min») es una forma distinta de escribir lo mismo.
            letra_contra_palabra = (len(x) == 1) != (len(y) == 1) and x.isalpha() and y.isalpha()
            if not letra_contra_palabra and (_es_valor(x) or _es_valor(y)) or x in _NEGACIONES or y in _NEGACIONES:
                return iguales, "logica"
            parecidas = (x[0].isalnum() == y[0].isalnum() and
                         (not x[0].isalnum() or _distancia(x, y) <= (1 if max(len(x), len(y)) <= 5 else 2)))
            if not parecidas and not con_valores:
                return iguales, "logica"
        for t in sueltos:
            # Una letra que sobra o falta («y», «a», «o») es texto; un número o true/false, no.
            if (_es_valor(t) and not (len(t) == 1 and t.isalpha())) or t in _NEGACIONES:
                return iguales, "logica"
            if not _token_suelto_es_errata(t) and not con_valores:
                return iguales, "logica"
        tipo = "errata"
    return iguales, tipo


def _analizar_ausente(esperado, salida):
    """Lo esperado no está en la salida: ¿es una errata o un fallo? Devuelve (tipo, línea más parecida)."""
    compacto = lambda s: re.sub(r"\W+", "", normalizar(s))
    if compacto(esperado) and compacto(esperado) in compacto(salida):
        return "errata", None
    minimo = max(1, len(_tokens(esperado)) // 2)
    mejor, parecida = None, None
    for linea in salida.splitlines():
        iguales, tipo = _comparar_linea(esperado, linea)
        if iguales < minimo:
            continue
        if tipo in ("ok", "errata"):
            return "errata", linea.strip()
        if mejor is None or iguales > mejor:
            mejor, parecida = iguales, linea.strip()
    # Última oportunidad: si una línea tiene los mismos números (y true/false) en el mismo orden, el texto de
    # alrededor da igual («Horas: 1, minutos: 2, segundos: 5» vale por «1 h 2 min 5 s»).
    esperados = _valores(esperado)
    if esperados:
        for linea in salida.splitlines():
            obtenidos = _valores(linea)
            if any(obtenidos[i:i + len(esperados)] == esperados for i in range(len(obtenidos) - len(esperados) + 1)):
                return "errata", linea.strip()
    return "logica", parecida


def _valores(texto):
    """Los números y true/false de un texto, en orden."""
    return [t for t in _tokens(texto) if _es_valor(t) and not (len(t) == 1 and t.isalpha())]


def _linea_del_texto(texto, fuentes):
    """Busca en el código del alumno el println/printf que escribe ese texto. Devuelve (fichero, línea)."""
    compacto = lambda s: re.sub(r"\W+", "", normalizar(re.sub(r"%[-\d.]*[a-zA-Z]", "", s)))
    etiqueta = compacto(re.match(r"[^\d]*", texto).group(0))
    if len(etiqueta) < 3:
        return None, None
    # Gana el texto que más se parece: «Código del siguiente: » antes que «Código: ».
    mejor, donde = 0, (None, None)
    for nombre, codigo in fuentes:
        for n, linea in enumerate(codigo.splitlines(), 1):
            for literal in re.findall(r'"((?:\\.|[^"\\])*)"', linea):
                lit = compacto(literal)
                if len(lit) >= 3 and (etiqueta.startswith(lit) or lit.startswith(etiqueta)):
                    largo = min(len(lit), len(etiqueta))
                    if largo > mejor:
                        mejor, donde = largo, (nombre, n)
    return donde


def _excepcion(errores, fuentes):
    """Si el programa terminó con una excepción, devuelve un fallo con el tipo y la línea de tu código."""
    m = re.search(r"Exception in thread \"\w+\" ([\w.$]+)(?::\s*(.*))?", errores)
    if not m:
        return None
    tipo = m.group(1).rsplit(".", 1)[-1]
    propios = {n for n, _ in fuentes}
    linea = fichero = None
    for f, n in re.findall(r"\(([\w$]+\.java):(\d+)\)", errores):
        if f in propios:
            fichero, linea = f, int(n)
            break
    explicacion = {
        "InputMismatchException": "leíste un dato de un tipo distinto al que llega (por ejemplo nextInt() con un decimal)",
        "NoSuchElementException": "pides más datos por teclado de los que hay",
        "ArrayIndexOutOfBoundsException": "accedes a una posición del array que no existe",
        "StringIndexOutOfBoundsException": "accedes a una posición del String que no existe",
        "IndexOutOfBoundsException": "accedes a una posición de la lista que no existe",
        "NullPointerException": "usas un objeto que vale null",
        "ArithmeticException": "divides un entero entre cero",
        "NumberFormatException": "conviertes a número un texto que no lo es",
        "ClassCastException": "conviertes un objeto a una clase que no le corresponde",
        "ConcurrentModificationException": "modificas una lista mientras la recorres con for-each",
        "StackOverflowError": "la recursividad no termina nunca (falta el caso base)",
    }.get(tipo, "")
    texto = f"El programa se ha parado con {tipo}" + (f": {explicacion}" if explicacion else "")
    return _fallo(texto, "logica", linea, fichero, (m.group(2) or "").strip() or None)


# Errores de compilación que suelen ser de escribir mal (amarillo); el resto son de estructura (rojo).
_ERRATAS_COMPILACION = ("';' expected", "')' expected", "']' expected", "'(' expected", "unclosed string literal",
                        "unclosed character literal", "unclosed comment", "illegal character", "cannot find symbol",
                        "reached end of file while parsing", "not a statement", "illegal start of expression")
_TRADUCCION = {
    "';' expected": "Falta un punto y coma ';'",
    "')' expected": "Falta cerrar un paréntesis ')'",
    "']' expected": "Falta cerrar un corchete ']'",
    "'(' expected": "Falta abrir un paréntesis '('",
    "unclosed string literal": "Un texto entre comillas no está cerrado",
    "unclosed character literal": "Un carácter entre comillas simples no está cerrado",
    "cannot find symbol": "Java no reconoce este nombre (¿está mal escrito o sin declarar?)",
    "reached end of file while parsing": "Falta cerrar alguna llave '}' al final",
    "not a statement": "Esta línea no es una instrucción válida",
    "illegal start of expression": "Hay algo fuera de lugar (¿una llave o un paréntesis de más?)",
    "<identifier> expected": "Hay instrucciones fuera de un método: van dentro de main o de otro método",
    "class, interface, enum, or record expected": "Hay código fuera de la clase (¿una llave '}' de más?)",
    "missing return statement": "Al método le falta el return",
    "incompatible types": "Tipos incompatibles",
    "might not have been initialized": "Usas una variable sin darle valor antes",
    "non-static": "Llamas a algo no static desde un método static",
    "is already defined": "Esa variable o método ya está declarado",
    "unreachable statement": "Esta línea no se ejecutará nunca (va después de un return/break)",
    "unreported exception": "Esta excepción hay que capturarla con try-catch o declararla con throws",
}


def _errores_compilacion(texto, fuentes):
    propios = {n for n, _ in fuentes}
    errores = []
    bloques = re.split(r"(?m)^(?=[^\s].*?\.java:\d+: error: )", texto)
    for bloque in bloques:
        m = re.match(r"(?:.*[\\/])?([^\\/\s]+\.java):(\d+): error: (.+)", bloque)
        if not m:
            continue
        fichero, linea, mensaje = m.group(1), int(m.group(2)), m.group(3).strip()
        tipo = "errata" if any(e in mensaje for e in _ERRATAS_COMPILACION) else "logica"
        traduccion = next((v for k, v in _TRADUCCION.items() if k in mensaje), "")
        simbolo = re.search(r"symbol:\s+(.+)", bloque)
        if simbolo:
            traduccion += f" → {simbolo.group(1).strip()}"
        if fichero not in propios:
            # Error en el código del corrector: casi siempre, un método o clase que no se llama como pide el enunciado.
            texto_fallo = "El corrector no encuentra lo que pide el enunciado: revisa que las clases y métodos se llamen exactamente así"
            errores.append(_fallo(texto_fallo, "errata" if "cannot find symbol" in mensaje else "logica",
                                  None, None, mensaje + (f" ({simbolo.group(1).strip()})" if simbolo else "")))
        else:
            errores.append(_fallo(traduccion or mensaje, tipo, linea, fichero, mensaje))
    return errores


def _legible(patron):
    """Convierte un patrón de test en un texto que entienda una persona."""
    texto = re.sub(r"\(\?<?[!=][^)]*\)", "", patron)
    for regex, humano in ((r"\d+[.,]\d+", "<decimal>"), (r"-?\d+", "<entero>"), (r"\d+", "<entero>"),
                          (r"[.,]", "."), (r"\S+", "<texto>"), (r"\S", "<letra>"), (r"\w", "<letra>"),
                          ("(true|false)", "true/false"), (r"\(", "("), (r"\)", ")"), (".*", " … ")):
        texto = texto.replace(regex, humano)
    return texto.replace("\\", "") + "»" + (" (vale coma o punto decimal)" if "[.,]" in patron else "")


def _sin_mensajes(linea, fuentes, esperado):
    """Quita de una línea de la salida los mensajes de Teclado.leerX("...") que van delante del resultado."""
    if not linea:
        return linea
    mensajes = [m for _, c in fuentes for m in re.findall(r'Teclado\.\w+\("((?:\\.|[^"\\])*)"\)', c)]
    mensajes = sorted({m.replace("\\n", "").strip() for m in mensajes if m.strip()}, key=len, reverse=True)
    quitado = True
    while quitado:
        quitado = False
        for m in mensajes:
            if m and linea.startswith(m) and not normalizar(esperado).startswith(normalizar(m)):
                linea, quitado = linea[len(m):].strip(), True
                break
    return linea


def _patron_flexible(patron):
    """Quita del patrón los espacios pegados a signos, igual que normalizar_flexible() hace con la salida."""
    return re.sub(r" ?(\\[()\[\]{}|]|[,;:=]) ?", r"\1", patron)


def _comprobar(test, salida, carpeta, fuentes, con_arnes):
    fallos = []
    norm, flex = normalizar(salida), normalizar_flexible(salida)
    # Con arnés, lo que se imprime lo escribe el corrector: no tiene sentido buscar la línea en tu código.
    donde = (lambda texto: (None, None)) if con_arnes else (lambda texto: _linea_del_texto(texto, fuentes))
    for esperado in test.get("contiene", []):
        if normalizar_flexible(esperado) in flex:
            continue
        tipo, parecida = _analizar_ausente(esperado, salida)
        parecida = _sin_mensajes(parecida, fuentes, esperado)
        fichero, linea = donde(esperado)
        if linea is None and parecida:
            fichero, linea = donde(parecida)
        if tipo == "errata":
            texto = f"Casi: debería poner «{esperado}»" + (f" y pone «{parecida}»" if parecida else " (revisa espacios y signos)")
        else:
            texto = f"Debería salir «{esperado}»" + (f" y sale «{parecida}»" if parecida else " y no sale")
        fallos.append(_fallo(texto, tipo, linea, fichero))
    for prohibido in test.get("no_contiene", []):
        if normalizar_flexible(prohibido) in flex:
            fichero, linea = donde(prohibido)
            fallos.append(_fallo(f"No debería aparecer: «{prohibido}»", "logica", linea, fichero))
    for patron in test.get("patrones", []):
        try:
            if not re.search(patron, norm) and not re.search(_patron_flexible(patron), flex):
                fallos.append(_fallo(f"Falta en la salida algo como «{_legible(patron)}", "logica"))
        except re.error:
            fallos.append(_fallo(f"Patrón mal escrito en el ejercicio: {patron}", "logica"))
    for nombre, items in test.get("ficheros", {}).items():
        ruta = os.path.join(carpeta, nombre)
        if not os.path.isfile(ruta):
            fallos.append(_fallo(f"No se ha creado el fichero «{nombre}»", "logica"))
            continue
        with open(ruta, encoding="utf-8", errors="replace") as f:
            contenido = f.read()
        for esperado in items:
            if normalizar_flexible(esperado) in normalizar_flexible(contenido):
                continue
            tipo, parecida = _analizar_ausente(esperado, contenido)
            fallos.append(_fallo(f"Falta en «{nombre}»: «{esperado}»" + (f" (pone «{parecida}»)" if parecida else ""), tipo))
    return fallos


def _estado(fallos):
    if any(f["tipo"] == "logica" for f in fallos):
        return "fallo"
    return "errata" if fallos else "ok"


def _usa_teclado(fuentes):
    return any(re.search(r"\bimport\s+entrada\.(Teclado|\*)\s*;|\bentrada\.Teclado\.", _sin_comentarios(c))
               for _, c in fuentes)


def ejecutar_tests(fuentes, ejercicio, jdk, dir_bibliotecas=None):
    """Compila las fuentes (+ arnés del ejercicio, si tiene) y ejecuta todos sus tests.

    Si el código usa `entrada.Teclado` (el teclado.jar de clase), se añade la versión
    compatible de `dir_bibliotecas/entrada/Teclado.java`.
    """
    # Si viene la propia clase Teclado del alumno (paquete entrada), se usa la nuestra.
    fuentes = [(n, c) for n, c in fuentes if not (n == "Teclado.java" and _paquete(c) == "entrada")]
    if not jdk:
        return {"ok": False, "fase": "jdk",
                # v3 (revisión): el mensaje antiguo no decía qué config.json (podía tocarse el de Reto Diario).
                "mensaje": "No encuentro un JDK (javac y java) en este PC. Instala uno, por ejemplo Temurin 21, "
                           "o pon su carpeta en «java_home» de datos\\retos\\config.json de Estudio DAM y reinicia "
                           "la app. Mientras, puedes leer el reto y marcarlo hecho a mano."}
    tests = ejercicio.get("tests") or []
    if not tests:
        return {"ok": False, "fase": "sin_tests",
                "mensaje": "Este ejercicio no tiene tests automáticos: márcalo como hecho a mano."}

    tmp = tempfile.mkdtemp(prefix="retodiario_")
    try:
        src = os.path.join(tmp, "src")
        out = os.path.join(tmp, "out")
        os.makedirs(src)
        os.makedirs(out)

        paquetes = {_paquete(c) for _, c in fuentes}
        if len(paquetes) > 1:
            return {"ok": False, "fase": "compilacion",
                    "mensaje": "Tus ficheros tienen paquetes distintos. Ponlos todos en el mismo paquete."}
        paquete = paquetes.pop() if paquetes else None

        rutas = []
        for nombre, codigo in fuentes:
            ruta = os.path.join(src, nombre)
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(codigo)
            rutas.append(ruta)

        teclado = os.path.join(dir_bibliotecas or "", "entrada", "Teclado.java")
        if dir_bibliotecas and _usa_teclado(fuentes) and os.path.isfile(teclado):
            os.makedirs(os.path.join(src, "entrada"))
            rutas.append(shutil.copy(teclado, os.path.join(src, "entrada", "Teclado.java")))

        if ejercicio.get("arnes"):
            arnes = ejercicio["arnes"]
            if paquete:
                arnes = f"package {paquete};\n\n{arnes}"
            ruta = os.path.join(src, nombre_fichero(arnes))
            if any(os.path.normcase(ruta) == os.path.normcase(r) for r in rutas):
                return {"ok": False, "fase": "compilacion",
                        "mensaje": f"No llames a ninguna clase {os.path.basename(ruta)[:-5]}: la usa el corrector."}
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(arnes)
            rutas.append(ruta)
            clase = _clase_main(arnes)
        else:
            clase = None
            for _, codigo in fuentes:
                clase = _clase_main(codigo)
                if clase:
                    break
            if not clase:
                return {"ok": False, "fase": "compilacion",
                        "mensaje": "No encuentro ningún método public static void main(String[] args).", "tipo": "logica",
                        "errores": [_fallo("No encuentro el método main: todo el código tiene que ir dentro de public static void main(String[] args) { ... }")]}
        if paquete:
            clase = f"{paquete}.{clase}"

        try:
            r = subprocess.run([jdk["javac"], "-J-Duser.language=en", "-encoding", "UTF-8", "-nowarn", "-Xlint:none",
                                "-d", out] + rutas,
                               capture_output=True, timeout=TIMEOUT_COMPILAR, creationflags=SIN_VENTANA)
        except subprocess.TimeoutExpired:
            return {"ok": False, "fase": "compilacion", "mensaje": "La compilación ha tardado demasiado."}
        if r.returncode != 0:
            mensaje = (r.stderr + r.stdout).decode("utf-8", "replace").replace(src + os.sep, "")
            errores = _errores_compilacion(mensaje, fuentes)
            return {"ok": False, "fase": "compilacion", "mensaje": _recortar(mensaje), "errores": errores,
                    "tipo": "logica" if not errores or any(e["tipo"] == "logica" for e in errores) else "errata"}

        resultados = []
        for test in tests:
            trabajo = os.path.join(tmp, "trabajo")
            shutil.rmtree(trabajo, ignore_errors=True)
            os.makedirs(trabajo)
            for nombre, contenido in test.get("crear", {}).items():
                with open(os.path.join(trabajo, nombre), "w", encoding="utf-8", newline="\n") as f:
                    f.write(contenido)
            cmd = [jdk["java"], "-Xmx256m", "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8",
                   "-Dstderr.encoding=UTF-8", "-cp", out, clase]
            resultado = {"nombre": test["nombre"], "entrada": test.get("entrada", ""),
                         "esperado": test.get("contiene", [])}
            try:
                r = subprocess.run(cmd, input=test.get("entrada", "").encode("utf-8"), capture_output=True,
                                   timeout=TIMEOUT_TEST, cwd=trabajo, creationflags=SIN_VENTANA)
                salida = r.stdout.decode("utf-8", "replace")
                errores = r.stderr.decode("utf-8", "replace")
                fallos = _comprobar(test, salida, trabajo, fuentes, bool(ejercicio.get("arnes")))
                if r.returncode != 0:
                    excepcion = _excepcion(errores, fuentes)
                    if excepcion:
                        fallos.insert(0, excepcion)
                    elif not fallos:
                        fallos.append(_fallo(f"El programa terminó con error (código {r.returncode})."))
                estado = _estado(fallos)
                resultado.update(salida=_recortar(salida), errores=_recortar(errores), fallos=fallos,
                                 estado=estado, ok=estado != "fallo")
            except subprocess.TimeoutExpired:
                resultado.update(salida="", errores="", ok=False, estado="fallo", fallos=[
                    _fallo(f"Tiempo agotado ({TIMEOUT_TEST}s). ¿Bucle infinito o pide más datos de los que hay?")])
            resultados.append(resultado)

        # Las erratas (amarillo) no impiden completar el ejercicio; los fallos (rojo) sí.
        return {"ok": all(t["ok"] for t in resultados), "fase": "tests", "tests": resultados,
                "erratas": sum(1 for t in resultados if t["estado"] == "errata"),
                "superados": sum(1 for t in resultados if t["ok"]), "total": len(resultados)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
