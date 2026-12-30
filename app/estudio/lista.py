"""«Pegar lista» del Calendario: convierte líneas como «lunes 14 teoria PSP» en entradas manuales.

Sin IA: reglas sencillas y una vista previa que Diego corrige antes de guardar.
"""
import re
import unicodedata
from datetime import date, datetime, timedelta

from . import panel

MAX_LINEAS = 50
MAX_TEXTO = 5000

DIAS = {"lunes": 0, "lun": 0, "martes": 1, "mar": 1, "miercoles": 2, "mie": 2, "mier": 2,
        "jueves": 3, "jue": 3, "viernes": 4, "vie": 4, "sabado": 5, "sab": 5, "domingo": 6, "dom": 6}
NOMBRE_DIA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = {"enero": 1, "ene": 1, "febrero": 2, "feb": 2, "marzo": 3, "abril": 4, "abr": 4, "mayo": 5,
         "may": 5, "junio": 6, "jun": 6, "julio": 7, "jul": 7, "agosto": 8, "ago": 8,
         "septiembre": 9, "setiembre": 9, "sep": 9, "sept": 9, "octubre": 10, "oct": 10,
         "noviembre": 11, "nov": 11, "diciembre": 12, "dic": 12}
# Palabra (sin tildes, en minúsculas) -> módulo de la app. DIN es otra forma de escribir DI.
MODULOS = {"ad": "AD", "di": "DI", "din": "DI", "interfaces": "DI", "psp": "PSP", "pmdm": "PMDM",
           "moviles": "PMDM", "android": "PMDM", "sge": "SGE", "odoo": "SGE", "ippe": "IPPE",
           "ipe": "IPPE", "ipeii": "IPPE", "bigdata": "BigData", "bd": "BigData",
           "sostenibilidad": "Sostenibilidad", "sos": "Sostenibilidad"}
# Palabra -> (tipo, texto bonito que se deja en el título)
TIPOS = {"examen": ("examen", None), "teoria": ("examen", "teoría"), "practica": ("examen", "práctica"),
         "recuperacion": ("examen", "recuperación"), "parcial": ("examen", "parcial"),
         "control": ("examen", "control"), "prueba": ("examen", "prueba"),
         "entrega": ("entrega", None), "entregar": ("entrega", None),
         "tarea": ("tarea", None), "deberes": ("tarea", "deberes"), "hoja": ("tarea", "hoja"),
         "ejercicio": ("ejercicio", "ejercicio"), "ejercicios": ("ejercicio", "ejercicios")}
RELLENO = {"el", "la", "de", "del", "para", "a", "las", "en", "y", "-"}
NOMBRE_TIPO = {"examen": "Examen", "entrega": "Entrega", "tarea": "Tarea", "evento": "Evento", "apunte": "Apunte",
               "ejercicio": "Ejercicio de clase"}


def _plano(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _palabras(linea):
    """Lista de (original, plano) por palabra, sin viñetas ni signos alrededor."""
    linea = re.sub(r"^\s*(?:[-*•·>]+|\d{1,2}[.)])\s+", "", linea)
    res = []
    for w in linea.split():
        w2 = w.strip(",;:()[]«»\"'")
        if w2:
            res.append((w2, _plano(w2)))
    return res


def _fecha_dia(dia, dia_semana, mes, anio, hoy):
    """Fecha para «[día de la semana] N [de mes] [año]». Sin mes: la primera ≥ hoy que encaje."""
    if mes:
        a = anio or hoy.year
        try:
            f = date(a, mes, dia)
        except ValueError:
            return None
        if not anio and f < hoy - timedelta(days=7):
            try:
                f = date(a + 1, mes, dia)
            except ValueError:
                return None
        return f
    # Sin mes: las dos próximas veces que hay un día N (este mes o el siguiente…). Con día de
    # la semana se queda con la que coincida; si ninguna coincide, la primera (y se avisa).
    y, m = hoy.year, hoy.month
    candidatas = []
    for _ in range(4):
        try:
            f = date(y, m, dia)
            if f >= hoy:
                candidatas.append(f)
        except ValueError:
            pass
        m += 1
        if m == 13:
            y, m = y + 1, 1
        if len(candidatas) == 2:
            break
    if not candidatas:
        return None
    for f in candidatas:
        if dia_semana is None or f.weekday() == dia_semana:
            return f
    return candidatas[0]


def interpretar_linea(linea, hoy):
    avisos = []
    pal = _palabras(linea)
    usadas = set()
    dia_semana = dia = mes = anio = None
    hora = None
    fecha = None
    for i, (orig, p) in enumerate(pal):
        if p in ("hoy", "manana") and fecha is None and dia is None:
            fecha = hoy + timedelta(days=0 if p == "hoy" else 1)
            usadas.add(i)
        elif p in DIAS and dia_semana is None:
            dia_semana = DIAS[p]
            usadas.add(i)
        elif dia is None and (m := re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?", p)):
            dia, mes = int(m.group(1)), int(m.group(2))
            if m.group(3):
                anio = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
            usadas.add(i)
        elif dia is None and re.fullmatch(r"\d{1,2}", p) and 1 <= int(p) <= 31 and (
                i == 0 or pal[i - 1][1] in DIAS or pal[i - 1][1] == "el"
                or (i + 1 < len(pal) and pal[i + 1][1] in MESES)
                or (i + 2 < len(pal) and pal[i + 1][1] == "de" and pal[i + 2][1] in MESES)):
            dia = int(p)
            usadas.add(i)
        elif p in MESES and dia is not None and mes is None:
            mes = MESES[p]
            usadas.add(i)
            if i > 0 and pal[i - 1][1] == "de":
                usadas.add(i - 1)
        elif re.fullmatch(r"\d{1,2}", p) and i > 0 and pal[i - 1][1] == "las" and int(p) < 24:
            hora = f"{int(p):02d}:00"
            usadas.update({i, i - 1} | ({i - 2} if i > 1 and pal[i - 2][1] == "a" else set()))
        elif m := re.fullmatch(r"(\d{1,2})(?::(\d{2})|h(\d{2})?|h)", p):
            hh, mm = int(m.group(1)), int(m.group(2) or m.group(3) or 0)
            if hh < 24 and mm < 60:
                hora = f"{hh:02d}:{mm:02d}"
                usadas.add(i)
                if i > 0 and pal[i - 1][1] in ("a", "las"):
                    usadas.add(i - 1)
                    if i > 1 and pal[i - 2][1] == "a":
                        usadas.add(i - 2)
    for i in sorted(usadas):
        j = i - 1
        while j >= 0 and j not in usadas and pal[j][1] in ("el", "para", "del", "de") and (
                j == 0 or pal[j][1] != "de" or (j - 1) in usadas):
            usadas.add(j)
            j -= 1
    if fecha is None and dia is not None:
        fecha = _fecha_dia(dia, dia_semana, mes, anio, hoy)
        if fecha is None:
            avisos.append("No entiendo la fecha")
    elif fecha is None and dia_semana is not None:
        # Solo «viernes»: el próximo (hoy incluido).
        fecha = hoy + timedelta(days=(dia_semana - hoy.weekday()) % 7)
    if fecha and dia_semana is not None and fecha.weekday() != dia_semana:
        avisos.append(f"El {fecha.day}/{fecha.month} es {NOMBRE_DIA[fecha.weekday()]}, no {NOMBRE_DIA[dia_semana]}")
    if fecha and fecha < hoy:
        avisos.append("Es una fecha pasada")
    elif fecha and mes and not anio and fecha.year > hoy.year and fecha.month >= hoy.month:
        # Revisión v3: «3 de diciembre» escrito el 11-12 se pasa al año que viene; antes sin decir nada.
        avisos.append(f"Ya ha pasado este año: lo pongo en {fecha.year}")

    modulo = None
    tipo = None
    resto = []
    for i, (orig, p) in enumerate(pal):
        if i in usadas:
            continue
        if p in MODULOS and modulo is None:
            modulo = MODULOS[p]
            resto.append(orig.upper() if p in ("din", "psp", "sge", "pmdm", "ad", "di", "ippe") else orig)
            continue
        if p in TIPOS:
            t, bonito = TIPOS[p]
            tipo = tipo or t
            if bonito:
                resto.append(bonito)
            continue
        resto.append(orig)
    if tipo is None:
        tipo = "examen" if fecha else "apunte"
    if not modulo:
        modulo = "Otros"
        if fecha:
            avisos.append("No reconozco la asignatura")
    # Fuera palabras de relleno que quedan en los bordes («para el», «de»…).
    while resto and _plano(resto[-1]) in RELLENO:
        resto.pop()
    while resto and _plano(resto[0]) in RELLENO:
        resto.pop(0)
    titulo = " ".join(resto).strip() or (modulo if modulo != "Otros" else linea.strip())
    if tipo in ("examen", "entrega") and not _plano(titulo).startswith(_plano(NOMBRE_TIPO[tipo])):
        titulo = f"{NOMBRE_TIPO[tipo]} {titulo}"
    titulo = titulo[:1].upper() + titulo[1:]
    return {"linea": linea.strip()[:300], "titulo": titulo[:200], "modulo": modulo, "tipo": tipo,
            "fecha": fecha.isoformat() if fecha else None, "hora": hora, "avisos": avisos}


def interpretar(db_path, texto, hoy=None):
    if not isinstance(texto, str) or not texto.strip():
        raise panel.ErrorValidacion("Pega al menos una línea")
    if len(texto) > MAX_TEXTO:
        raise panel.ErrorValidacion(f"Como mucho {MAX_TEXTO} caracteres")
    lineas = [l for l in texto.splitlines() if l.strip()]
    if len(lineas) > MAX_LINEAS:
        raise panel.ErrorValidacion(f"Como mucho {MAX_LINEAS} líneas")
    hoy = hoy or date.today()
    filas = [interpretar_linea(l, hoy) for l in lineas]
    # Avisa si ya hay una entrada igual (mismo día, módulo y tipo).
    con = panel.abrir(db_path)
    try:
        for f in filas:
            if not f["fecha"]:
                continue
            d = datetime.fromisoformat(f["fecha"])
            ini, fin = int(d.timestamp()), int((d + timedelta(days=1)).timestamp())
            ya = con.execute("SELECT titulo FROM manual WHERE modulo=? AND tipo=? AND fecha>=? AND fecha<? LIMIT 1",
                             (f["modulo"], f["tipo"], ini, fin)).fetchone()
            if ya:
                f["avisos"].append(f"Ya tienes «{ya[0]}» ese día")
    finally:
        con.close()
    return filas


def crear_lote(db_path, entradas):
    """Crea varias entradas a la vez: o todas o ninguna."""
    if not isinstance(entradas, list) or not entradas:
        raise panel.ErrorValidacion("No hay entradas que guardar")
    if len(entradas) > MAX_LINEAS:
        raise panel.ErrorValidacion(f"Como mucho {MAX_LINEAS} entradas")
    validas = []
    for n, e in enumerate(entradas, 1):
        try:
            validas.append(panel._validar(e, completo=True))
        except panel.ErrorValidacion as err:
            raise panel.ErrorValidacion(f"Línea {n}: {err}") from None
    con = panel.abrir(db_path)
    try:
        if con.execute("SELECT COUNT(*) FROM manual").fetchone()[0] + len(validas) > panel.MAX_MANUALES:
            raise panel.ErrorValidacion("Demasiadas entradas manuales")
        ids = []
        with con:
            for v in validas:
                cur = con.execute(
                    "INSERT INTO manual(titulo, modulo, tipo, fecha, notas, hecho, importante) VALUES(?,?,?,?,?,?,?)",
                    (v["titulo"], v["modulo"], v["tipo"], v["fecha"], v["notas"], v.get("hecho", 0),
                     v.get("importante", 0)))
                ids.append(cur.lastrowid)
        return ids
    finally:
        con.close()
