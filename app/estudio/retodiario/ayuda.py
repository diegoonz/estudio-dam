# Copiado de Reto Diario (nucleo/ayuda.py, proyecto propio) el 10-12-2026
# para Estudio DAM v3: así el servidor no importa código de fuera de la app. Cambios marcados con «v3».
"""Base de conocimiento del profe: detecta errores típicos en tu código y los explica sin necesidad de Claude.

- conocimiento/problemas.json: el catálogo (título, por qué pasa, cómo se arregla, ejemplo mal/bien).
- datos/ayuda.db (SQLite, solo en este PC): el catálogo cargado, los errores detectados y la conversación con el profe.
"""

import contextlib
import json
import os
import re
import sqlite3
from datetime import datetime

MAX_DIAGNOSTICOS = 5
_LITERAL = r'"(?:\\.|[^"\\])*"'
_FORMATO = re.compile(r"(?:printf|String\.format)\(\s*(" + _LITERAL + r")(.*)$")
_HUECO = re.compile(r"%(?:[-+0,#]*\d*(?:\.\d+)?)([a-zA-Z%])")


def _enmascarar(codigo):
    """El mismo código, línea a línea, sin comentarios y con los textos entre comillas vaciados."""
    salida, i, n = [], 0, len(codigo)
    while i < n:
        c = codigo[i]
        if codigo.startswith("//", i):
            while i < n and codigo[i] != "\n":
                salida.append(" ")
                i += 1
        elif codigo.startswith("/*", i):
            fin = codigo.find("*/", i + 2)
            fin = n if fin < 0 else fin + 2
            salida.append(re.sub(r"[^\n]", " ", codigo[i:fin]))
            i = fin
        elif c in "\"'":
            j = i + 1
            while j < n and codigo[j] != c and codigo[j] != "\n":
                j += 2 if codigo[j] == "\\" else 1
            j = min(j, n - 1)
            salida.append(c + " " * max(0, j - i - 1) + (codigo[j] if codigo[j] == c else ""))
            i = j + 1
        else:
            salida.append(c)
            i += 1
    return "".join(salida).split("\n")


def _partir_argumentos(texto):
    """Separa por comas de primer nivel lo que hay detrás del texto de un printf."""
    args, actual, prof, comillas = [], "", 0, None
    for c in texto:
        if comillas:
            comillas = None if c == comillas else comillas
        elif c in "\"'":
            comillas = c
        elif c in "([{":
            prof += 1
        elif c in ")]}":
            prof -= 1
            if prof < 0:
                break
        elif c == "," and prof == 0:
            args.append(actual.strip())
            actual = ""
            continue
        actual += c
    if actual.strip():
        args.append(actual.strip())
    return args


def _detectar_en_codigo(codigo):
    """Devuelve [(id del problema, línea)] de lo que se ve en el propio código."""
    original = codigo.split("\n")
    lineas = _enmascarar(codigo)
    tipos = {}
    for l in lineas:
        for tipo, nombre in re.findall(r"\b(int|long|short|byte|double|float|String|char|boolean)\s+(\w+)\s*[=;,)]", l):
            tipos[nombre] = tipo
        # Varias en la misma línea: int a = 7, b = 2;
        for tipo, resto in re.findall(r"\b(int|long|short|byte|double|float|String|char|boolean)\s+([^;(){}]+);", l):
            for parte in resto.split(","):
                nombre = re.match(r"\s*(\w+)", parte)
                if nombre:
                    tipos[nombre.group(1)] = tipo
    enteros = {"int", "long", "short", "byte"}
    decimales = {"double", "float"}
    hallados = []

    for n, l in enumerate(lineas, 1):
        cond = re.search(r"\b(?:if|while)\s*\((.*)\)", l)
        if cond and re.search(r"(?<![=!<>+\-*/%])=(?!=)", cond.group(1)):
            hallados.append(("asignacion_en_condicion", n))
        if re.match(r"\s*(?:\}\s*else\s+)?(?:if|for)\s*\(.*\)\s*;\s*$", l):
            hallados.append(("punto_y_coma_condicion", n))
        for op in re.finditer(r"(\w+)?\s*[=!]=\s*(\"|\w+)?", l):
            izq, der = op.group(1), op.group(2)
            if der == '"' or tipos.get(izq) == "String" or tipos.get(der) == "String":
                hallados.append(("comparar_string_con_igual", n))
                break
        asignacion = re.match(r"\s*(?:(double|float)\s+)?(\w+)\s*=\s*(.+);", l)
        if asignacion and (asignacion.group(1) or tipos.get(asignacion.group(2)) in decimales):
            expr = asignacion.group(3)
            sin_decimales = not re.search(r"\d\.\d|\(\s*(?:double|float)\s*\)", expr) and not any(
                tipos.get(v) in decimales for v in re.findall(r"[a-zA-Z_]\w*", expr))
            if sin_decimales:
                for a, b in re.findall(r"(\w+)\s*/\s*(\w+)", expr):
                    if all(x.isdigit() or tipos.get(x) in enteros for x in (a, b)):
                        hallados.append(("division_entera", n))
                        break
        if re.match(r"\s*String\.format\(", l):
            hallados.append(("string_format_ignorado", n))
        if re.match(r"\s*\w+\.(?:toUpperCase|toLowerCase|trim|replace|substring|concat|strip)\(.*\)\s*;\s*$", l):
            hallados.append(("string_inmutable", n))
        if re.search(r"<=\s*\w+\.(?:length\b|size\(\))", l):
            hallados.append(("indice_con_menor_igual", n))

        formato = _FORMATO.search(original[n - 1]) if n <= len(original) else None
        if not formato:
            continue
        texto, resto = formato.group(1), formato.group(2).strip()
        huecos = [h for h in _HUECO.findall(texto) if h not in "%n"]
        if re.search(r"%(?![-+0,#]*\d*(?:\.\d+)?[a-zA-Z%])", texto):
            hallados.append(("printf_porcentaje_suelto", n))
        if resto.startswith("+"):
            hallados.append(("printf_con_mas", n))
            continue
        args = _partir_argumentos(resto.lstrip(","))
        if len(huecos) > len(args):
            hallados.append(("printf_faltan_valores", n))
        elif len(huecos) < len(args):
            hallados.append(("printf_sobran_valores", n))
        for hueco, arg in zip(huecos, args):
            tipo = tipos.get(arg)
            if hueco == "d" and (tipo in decimales or tipo == "String"):
                hallados.append(("printf_d_con_decimal", n))
            elif hueco == "f" and (tipo in enteros or tipo == "String"):
                hallados.append(("printf_f_con_entero", n))

    # case de un switch clásico cuyo código no termina en break/return.
    ultimo_case, con_cuerpo, cerrado = None, False, True
    for n, l in enumerate(lineas, 1):
        if re.match(r"\s*(?:case\b.*|default)\s*:\s*$", l) or re.match(r"\s*(?:case\b[^>]*|default)\s*:", l):
            if ultimo_case and con_cuerpo and not cerrado:
                hallados.append(("switch_sin_break", ultimo_case))
            ultimo_case, con_cuerpo, cerrado = n, False, False
            if re.search(r":\s*\S", l):
                con_cuerpo = True
            cerrado = bool(re.search(r"\b(?:break|return|continue|throw)\b", l))
        elif ultimo_case:
            if l.strip() and l.strip() != "}":
                con_cuerpo = True
            if re.search(r"\b(?:break|return|continue|throw)\b", l):
                cerrado = True
    return hallados


def _etiqueta(linea):
    m = re.match(r"\s*([^:=]{2,40})[:=]", linea)
    return m.group(1).strip().lower() if m else None


class Ayuda:
    def __init__(self, base, dir_datos=None):  # v3: el contenido (conocimiento/) de Reto Diario y la BD aparte
        self.base = base
        dir_datos = dir_datos or os.path.join(base, "datos")
        os.makedirs(dir_datos, exist_ok=True)
        self.ruta_db = os.path.join(dir_datos, "ayuda.db")
        self.catalogo = {}
        try:
            with open(os.path.join(base, "conocimiento", "problemas.json"), encoding="utf-8") as f:
                self.catalogo = {p["id"]: p for p in json.load(f)}
        except (OSError, ValueError):
            pass
        try:
            self._preparar()
        except sqlite3.Error:
            pass

    @contextlib.contextmanager
    def _bd(self):
        # v3: como `with sqlite3.connect(...)` (commit o rollback) pero además CIERRA la conexión: en Windows una
        # conexión abierta bloquea el archivo (copias, pruebas, mover la carpeta de datos).
        con = sqlite3.connect(self.ruta_db, timeout=5)
        try:
            with con:
                yield con
        finally:
            con.close()

    def _preparar(self):
        with self._bd() as bd:
            bd.executescript("""
                CREATE TABLE IF NOT EXISTS problemas (id TEXT PRIMARY KEY, tipo TEXT, titulo TEXT, datos TEXT);
                CREATE TABLE IF NOT EXISTS detecciones (fecha TEXT, curso TEXT, ejercicio TEXT, problema TEXT);
                CREATE TABLE IF NOT EXISTS mensajes (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, curso TEXT,
                                                     ejercicio TEXT, rol TEXT, texto TEXT);
                CREATE INDEX IF NOT EXISTS mensajes_ej ON mensajes (curso, ejercicio);
            """)
            bd.executemany("INSERT OR REPLACE INTO problemas VALUES (?, ?, ?, ?)",
                           [(p["id"], p["tipo"], p["titulo"], json.dumps(p, ensure_ascii=False))
                            for p in self.catalogo.values()])

    # --------------------------------------------------------------- diagnóstico
    def _entrada(self, problema, linea=None, fichero=None):
        p = self.catalogo.get(problema)
        if not p:
            return None
        datos = {k: p.get(k) for k in ("id", "tipo", "titulo", "explicacion", "arreglo", "mal", "bien")}
        datos.update(linea=linea, fichero=fichero)
        return datos

    def diagnosticar(self, fuentes, resultado):
        """Lista de problemas detectados, con explicación de profesor, a partir del código y de los tests."""
        vistos, lista = set(), []

        def anadir(problema, linea=None, fichero=None):
            if (problema, linea) in vistos or len(lista) >= MAX_DIAGNOSTICOS:
                return
            vistos.add((problema, linea))
            entrada = self._entrada(problema, linea, fichero)
            if entrada:
                lista.append(entrada)

        for e in resultado.get("errores") or []:
            mensaje = (e.get("detalle") or "") + " " + e.get("texto", "")
            for p in self.catalogo.values():
                if p.get("compilacion") and re.search(p["compilacion"], mensaje):
                    anadir(p["id"], e.get("linea"), e.get("fichero"))
                    break

        tests = resultado.get("tests") or []
        for t in tests:
            for excepcion in re.findall(r"([A-Z]\w+(?:Exception|Error))\b", t.get("errores") or ""):
                for p in self.catalogo.values():
                    if p.get("excepcion") == excepcion:
                        linea = next((f.get("linea") for f in t.get("fallos", []) if "parado con" in f.get("texto", "")), None)
                        anadir(p["id"], linea)
                        break

        for nombre, codigo in fuentes:
            for problema, linea in _detectar_en_codigo(codigo):
                anadir(problema, linea, nombre)

        for t in tests:
            if t.get("estado") == "ok" or t.get("errores"):
                continue
            salida = t.get("salida") or ""
            if not salida.strip() or all(re.fullmatch(r"[^:]*:\s*", l.strip()) for l in salida.splitlines() if l.strip()):
                anadir("salida_vacia")
            etiquetas = [_etiqueta(re.sub(r"^.*(?:: )(?=[^:]*: )", "", l)) for l in salida.splitlines()]
            esperadas = [_etiqueta(x) for x in t.get("esperado", [])]
            repetidas = {e for e in etiquetas if e and etiquetas.count(e) > 1 and esperadas.count(e) <= 1}
            if repetidas:
                anadir("ifs_independientes")
        return lista

    def registrar(self, curso, ejercicio, diagnostico):
        try:
            with self._bd() as bd:
                ahora = datetime.now().isoformat(timespec="seconds")
                bd.executemany("INSERT INTO detecciones VALUES (?, ?, ?, ?)",
                               [(ahora, curso, ejercicio, d["id"]) for d in diagnostico])
        except sqlite3.Error:
            pass

    def frecuentes(self, limite=5):
        """Los errores en los que más cae el alumno: el profe los tiene en cuenta al explicar."""
        try:
            with self._bd() as bd:
                filas = bd.execute("SELECT p.titulo, COUNT(*) AS n FROM detecciones d JOIN problemas p ON p.id = d.problema "
                                   "GROUP BY d.problema ORDER BY n DESC LIMIT ?", (limite,)).fetchall()
            return [{"titulo": t, "veces": n} for t, n in filas]
        except sqlite3.Error:
            return []

    # --------------------------------------------------------------- conversación
    def mensajes(self, curso, ejercicio, limite=30):
        try:
            with self._bd() as bd:
                filas = bd.execute("SELECT rol, texto FROM mensajes WHERE curso = ? AND ejercicio = ? "
                                   "ORDER BY id DESC LIMIT ?", (curso, ejercicio, limite)).fetchall()
            return [{"rol": r, "texto": t} for r, t in reversed(filas)]
        except sqlite3.Error:
            return []

    def guardar_mensaje(self, curso, ejercicio, rol, texto):
        try:
            with self._bd() as bd:
                bd.execute("INSERT INTO mensajes (fecha, curso, ejercicio, rol, texto) VALUES (?, ?, ?, ?, ?)",
                           (datetime.now().isoformat(timespec="seconds"), curso, ejercicio, rol, texto))
        except sqlite3.Error:
            pass

    def borrar_mensajes(self, curso, ejercicio):
        try:
            with self._bd() as bd:
                bd.execute("DELETE FROM mensajes WHERE curso = ? AND ejercicio = ?", (curso, ejercicio))
        except sqlite3.Error:
            pass
