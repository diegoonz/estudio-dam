# Copiado de Reto Diario (nucleo/corrector.py, proyecto propio) el 10-12-2026
# para Estudio DAM v3: así el servidor no importa código de fuera de la app. Cambios marcados con «v3».
"""Corrección guiada: tu código hasta el primer fallo y esa parte ya corregida.

Se apoya en el resultado del corrector (java_runner) para saber DÓNDE está el primer fallo y en la
solución oficial del ejercicio para saber CÓMO debería ser esa parte. No reescribe todo tu programa:
solo te enseña lo justo para que puedas seguir tú.
"""

import difflib
import re

from . import java_runner

# Palabras que aparecen en el código pero no son variables del alumno.
_NO_VARIABLES = {
    "System", "out", "println", "print", "printf", "String", "format", "Math", "Integer", "Double", "Character",
    "Teclado", "Locale", "US", "new", "int", "double", "char", "long", "boolean", "float", "var", "true", "false",
    "null", "this", "return", "if", "else", "for", "while", "do", "switch", "case", "length", "charAt", "equals",
    "toUpperCase", "toLowerCase", "substring", "valueOf", "parseInt", "parseDouble", "trim", "split", "size", "get",
    "add", "put", "contains", "isEmpty", "repeat", "abs", "max", "min", "pow", "sqrt", "round", "join",
}
_LITERALES = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


def _norm(linea):
    """Línea de código comparable: sin espacios de sobra y sin los mensajes de Teclado."""
    linea = re.sub(r'Teclado\.(\w+)\("[^"]*"\)', r'Teclado.\1("")', linea.strip())
    linea = re.sub(r"\s+", " ", linea)
    return re.sub(r" ?([(){};,=+\-*/<>!&|]) ?", r"\1", linea).lower()


def _parecido(a, b):
    a, b = _norm(a), _norm(b)
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def _variables(linea):
    """Identificadores usados en una línea (sin los textos entre comillas)."""
    sin_textos = _LITERALES.sub('""', linea)
    sin_textos = re.sub(r"//.*", "", sin_textos)
    return [v for v in re.findall(r"\b[a-zA-Z_]\w*\b", sin_textos)
            if v not in _NO_VARIABLES and not v[0].isupper()]


def _donde_se_define(lineas, variable, hasta):
    """Última línea (índice) antes de `hasta` en la que se declara o asigna esa variable."""
    patron = re.compile(rf"(\b[\w<>\[\],]+\s+{variable}\s*[=;:)]|\b{variable}\s*([+\-*/]?=(?!=)|\+\+|--))")
    for i in range(hasta - 1, -1, -1):
        if patron.search(_LITERALES.sub('""', lineas[i])):
            return i
    return None


def _declaradas(lineas):
    """Nombres de variables declaradas en esas líneas."""
    nombres = set()
    for l in lineas:
        sin = _LITERALES.sub('""', l)
        nombres.update(re.findall(r"\b(?:int|long|double|float|char|boolean|String|var|[A-Z]\w*(?:<[^>]*>)?(?:\[\])*)"
                                  r"(?:\[\])*\s+([a-z_]\w*)\s*[=;:,)]", sin))
    return nombres


def _con_dependencias(sol, s, ya_tiene):
    """La línea `s` de la solución y, delante, las líneas que declaran variables que el alumno no tiene."""
    elegidas, pendientes, vistas = {s}, list(_variables(sol[s])), set()
    while pendientes:
        v = pendientes.pop()
        if v in vistas or v in ya_tiene:
            continue
        vistas.add(v)
        d = _donde_se_define(sol, v, s)
        if d is not None and d not in elegidas:
            elegidas.add(d)
            pendientes.extend(_variables(sol[d]))
    return [sol[i] for i in sorted(elegidas)]


def _mas_parecida(linea, sol, minimo=0.6):
    mejor, idx = 0.0, None
    for i, l in enumerate(sol):
        if not l.strip() or l.strip() in "{}":
            continue
        p = _parecido(linea, l)
        if p > mejor:
            mejor, idx = p, i
    return idx if mejor >= minimo else None


def _primer_fallo(resultado, nombre):
    """(línea 1-based, fallo) del primer fallo de ese fichero que tenga línea."""
    fallos = resultado.get("errores", []) if resultado.get("fase") == "compilacion" else [
        f for t in resultado.get("tests", []) for f in t.get("fallos", [])]
    con_linea = [f for f in fallos if f.get("linea") and (not f.get("fichero") or f.get("fichero") == nombre)]
    if not con_linea:
        return None, None
    primero = min(con_linea, key=lambda f: f["linea"])
    return primero["linea"], primero


def _texto_esperado(fallo):
    m = re.search(r"«([^»]*)»", fallo.get("texto", ""))
    return m.group(1) if m else None


def _por_metodos(codigo, solucion, resultado):
    """Para ejercicios de clases (con arnés): el primer método que no coincide con el de la solución."""
    def metodos(texto):
        lineas = texto.splitlines()
        res = {}
        for i, l in enumerate(lineas):
            m = re.search(r"\b(?:public|private|protected|static)[\w<>\[\],\s]*?\s(\w+)\s*\([^;]*\)\s*(?:throws [\w, ]+)?\{?\s*$", l)
            if m and m.group(1) not in ("if", "for", "while", "switch", "catch"):
                prof, fin = 0, i
                for j in range(i, len(lineas)):
                    prof += lineas[j].count("{") - lineas[j].count("}")
                    if prof <= 0 and "{" in "".join(lineas[i:j + 1]):
                        fin = j
                        break
                res.setdefault(m.group(1), (i, fin))
        return lineas, res

    alu, m_alu = metodos(codigo)
    sol, m_sol = metodos(solucion)
    fallidos = " ".join(t["nombre"].lower() for t in resultado.get("tests", []) if not t.get("ok"))
    orden = sorted(m_alu, key=lambda n: (n.lower() not in fallidos, m_alu[n][0]))
    for nombre in orden:
        if nombre not in m_sol:
            continue
        (a0, a1), (s0, s1) = m_alu[nombre], m_sol[nombre]
        bloque_a, bloque_s = alu[a0:a1 + 1], sol[s0:s1 + 1]
        ops = difflib.SequenceMatcher(None, [_norm(l) for l in bloque_a], [_norm(l) for l in bloque_s]).get_opcodes()
        for op, i1, i2, j1, j2 in ops:
            if op == "equal":
                continue
            correccion = bloque_s[j1:j2] or bloque_s[j1:j1 + 1]
            return a0 + i1 + 1, correccion, f"El método {nombre} no hace lo que pide el enunciado."
    return None, None, None


def corregir(fuentes, ejercicio, resultado):
    """Devuelve {"fichero", "linea", "antes", "correccion", "codigo", "explicacion"} o None."""
    solucion = ejercicio.get("solucion", "")
    if not solucion or not fuentes:
        return None
    sol = solucion.splitlines()
    nombre, codigo = fuentes[0]
    linea, fallo = None, None
    for n, c in fuentes:
        linea, fallo = _primer_fallo(resultado, n)
        if linea:
            nombre, codigo = n, c
            break
    alu = codigo.splitlines()
    correccion, explicacion = None, ""

    if linea and linea <= len(alu):
        L = linea - 1  # índice
        mensaje = (fallo.get("detalle") or "") + " " + fallo.get("texto", "")
        if resultado.get("fase") == "compilacion" and "';' expected" in mensaje:
            correccion = [alu[L].rstrip() + ";"]
            explicacion = "Faltaba el punto y coma al final de la línea."
        else:
            s = None
            esperado = _texto_esperado(fallo) if resultado.get("fase") == "tests" else None
            if esperado:
                _, s_linea = java_runner._linea_del_texto(esperado, [("solucion", solucion)])
                s = s_linea - 1 if s_linea else None
                # Si el println usa una variable mal calculada antes, el fallo empieza donde se calcula.
                for v in _variables(alu[L]):
                    d = _donde_se_define(alu, v, L)
                    if d is not None and all(_parecido(alu[d], l) < 0.97 for l in sol):
                        L = min(L, d)
            if s is None:
                s = _mas_parecida(alu[L], sol)
            if s is not None:
                correccion = _con_dependencias(sol, s, _declaradas(alu[:L]))
                explicacion = fallo.get("texto", "")
    if correccion is None and ejercicio.get("arnes"):
        numero, correccion, explicacion = _por_metodos(codigo, solucion, resultado)
        L = numero - 1 if numero else None
    if not correccion or L is None:
        return None

    sangria = re.match(r"[ \t]*", alu[L] if L < len(alu) else "").group(0)
    base = min((len(re.match(r"[ \t]*", l).group(0)) for l in correccion if l.strip()), default=0)
    corregidas = [sangria + l[base:] for l in correccion]
    antes = alu[:L]
    return {"fichero": nombre, "linea": L + 1, "antes": antes, "correccion": corregidas,
            "codigo": "\n".join(antes + corregidas), "explicacion": explicacion.strip()}
