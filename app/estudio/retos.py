"""Retos: integración de Reto Diario (#/retos), progreso, XP y racha. Rutas bajo /api/retos.

Dueño: agente de Retos (ver rediseno_css/CONTRATO_MODULOS.md §8). El servidor NUNCA ejecuta código:
es un espejo de solo lectura del clon de ModulosDAM (retos_motor.py). Corregir, marcar hecho y el profe
los hace el motor local del PC de Diego (127.0.0.1:8772), al que llama la web, nunca este módulo.

Lo único que este módulo escribe es `retos_ayudas`: pistas y soluciones vistas sin el motor (por
ejemplo desde el móvil), para que retos.js las aplique al motor cuando lo vea (por nivel, sin duplicar).
"""
import re
from datetime import date, datetime

from . import registro, retos_motor
from .rutas import ErrorApi, abrir_bd, ruta

SQL = """
CREATE TABLE IF NOT EXISTS retos_ayudas (
    curso TEXT NOT NULL,
    ejercicio TEXT NOT NULL,
    pistas INTEGER NOT NULL DEFAULT 0,
    solucion INTEGER NOT NULL DEFAULT 0,
    actualizado TEXT NOT NULL,
    aplicado TEXT,
    PRIMARY KEY (curso, ejercicio)
);
"""

ID = re.compile(r"[A-Za-z0-9._:-]{1,120}")
MAX_CUERPO = 2048
MAX_DIAS_CALENDARIO = 400


def _ahora():
    return datetime.now().replace(microsecond=0).isoformat()


def _leer(fn, *args):
    """Llama al espejo y traduce sus fallos a errores de la API."""
    try:
        return fn(*args)
    except retos_motor.SinRetos as e:
        registro.warn("retos_sin_carpeta", motivo=str(e)[:80])
        raise ErrorApi("No encuentro Reto Diario en el repositorio. Pulsa «Actualizar ahora» o revisa el clon.", 503)


def _ids(datos):
    if not isinstance(datos, dict):
        raise ErrorApi("Cuerpo no válido", 400)
    curso, eid = datos.get("curso"), datos.get("id")
    if not isinstance(curso, str) or not isinstance(eid, str) or not ID.fullmatch(curso) or not ID.fullmatch(eid):
        raise ErrorApi("Falta el curso o el ejercicio", 400)
    return curso, eid


def _ayuda_vigente(con, curso, eid):
    """La fila de ayudas de ese ejercicio si aún cuenta (no se completó el ejercicio después)."""
    fila = con.execute("SELECT pistas, solucion, actualizado, aplicado FROM retos_ayudas WHERE curso = ? AND ejercicio = ?",
                       (curso, eid)).fetchone()
    if not fila:
        return None
    ultima = retos_motor.progreso_de(curso, eid).get("ultima") or ""
    if ultima and ultima >= fila["actualizado"]:
        return None
    return dict(fila)


# ---------------------------------------------------------------------- lectura (como el motor)

@ruta("GET", "/api/retos/resumen")
def resumen(p):
    datos = _leer(retos_motor.resumen)
    registro.debug("retos_resumen", reto=bool(datos.get("reto")))
    return datos


@ruta("GET", "/api/retos/cursos")
def lista_cursos(p):
    return _leer(retos_motor.lista_cursos)


@ruta("GET", "/api/retos/curso/{clave}")
def detalle_curso(p):
    datos = _leer(retos_motor.detalle_curso, p.params["clave"])
    if not datos:
        raise ErrorApi("Ese curso no existe", 404)
    return datos


@ruta("GET", "/api/retos/ejercicio/{clave}/{clave2}")
def detalle_ejercicio(p):
    curso, eid = p.params["clave"], p.params["clave2"]
    con = abrir_bd("retos", SQL)
    try:
        ayuda = _leer(_ayuda_vigente, con, curso, eid)
    finally:
        con.close()
    datos = _leer(retos_motor.detalle_ejercicio, curso, eid, ayuda)
    if not datos:
        raise ErrorApi("Ese ejercicio no existe", 404)
    return datos


@ruta("GET", "/api/retos/calendario")
def calendario(p):
    try:
        desde = date.fromisoformat(p.query.get("desde", ""))
        hasta = date.fromisoformat(p.query.get("hasta", ""))
    except ValueError:
        raise ErrorApi("Fechas no válidas (aaaa-mm-dd)", 400)
    if hasta < desde or (hasta - desde).days > MAX_DIAS_CALENDARIO:
        raise ErrorApi("Rango de fechas no válido", 400)
    return _leer(retos_motor.calendario, desde, hasta)


# ---------------------------------------------------------------------- ayudas sin motor

def _apuntar(curso, eid, pistas=None, solucion=False):
    con = abrir_bd("retos", SQL)
    try:
        vigente = _ayuda_vigente(con, curso, eid)
        previas = vigente["pistas"] if vigente else 0
        vista = bool(vigente and vigente["solucion"])
        ahora = _ahora()
        con.execute(
            "INSERT INTO retos_ayudas(curso, ejercicio, pistas, solucion, actualizado, aplicado) VALUES(?,?,?,?,?,NULL) "
            "ON CONFLICT(curso, ejercicio) DO UPDATE SET pistas = excluded.pistas, solucion = excluded.solucion, "
            "actualizado = excluded.actualizado, aplicado = NULL",
            (curso, eid, previas if pistas is None else pistas, 1 if (solucion or vista) else 0, ahora))
        con.commit()
    finally:
        con.close()


@ruta("POST", "/api/retos/pista", maximo=MAX_CUERPO)
def pista(p):
    curso, eid = _ids(p.datos)
    todas = _leer(retos_motor.pistas_de, curso, eid)
    if todas is None:
        raise ErrorApi("Ese ejercicio no existe", 404)
    if not todas:
        return {"ok": True, "pistas": [], "total": 0, "pendiente_motor": False}
    con = abrir_bd("retos", SQL)
    try:
        vigente = _ayuda_vigente(con, curso, eid)
    finally:
        con.close()
    usadas = int(retos_motor.progreso_de(curso, eid).get("pistas_usadas", 0) or 0)
    if vigente:
        usadas = max(usadas, int(vigente["pistas"]))
    usadas = min(len(todas), usadas + 1)
    _apuntar(curso, eid, pistas=usadas)
    registro.info("retos_pista_sin_motor", n=usadas)
    return {"ok": True, "pistas": todas[:usadas], "total": len(todas), "pendiente_motor": True}


@ruta("POST", "/api/retos/solucion", maximo=MAX_CUERPO)
def solucion(p):
    curso, eid = _ids(p.datos)
    texto = _leer(retos_motor.solucion_de, curso, eid)
    if texto is None:
        raise ErrorApi("Ese ejercicio no existe", 404)
    _apuntar(curso, eid, solucion=True)
    registro.info("retos_solucion_sin_motor")
    return {"ok": True, "solucion": texto, "pendiente_motor": True}


@ruta("GET", "/api/retos/pendientes")
def pendientes(p):
    con = abrir_bd("retos", SQL)
    try:
        filas = con.execute("SELECT curso, ejercicio, pistas, solucion, actualizado FROM retos_ayudas "
                            "WHERE aplicado IS NULL ORDER BY actualizado LIMIT 200").fetchall()
    finally:
        con.close()
    return {"pendientes": [{"curso": f["curso"], "id": f["ejercicio"], "pistas": f["pistas"],
                            "solucion": bool(f["solucion"]), "actualizado": f["actualizado"]} for f in filas]}


@ruta("POST", "/api/retos/pendientes/aplicado", maximo=MAX_CUERPO)
def aplicado(p):
    curso, eid = _ids(p.datos)
    cuando = p.datos.get("actualizado")
    if not isinstance(cuando, str) or len(cuando) > 40:
        raise ErrorApi("Falta la hora de la ayuda", 400)
    con = abrir_bd("retos", SQL)
    try:
        # Solo si no ha cambiado desde que la web la leyó: una pista nueva del móvil no se pierde.
        cur = con.execute("UPDATE retos_ayudas SET aplicado = ? WHERE curso = ? AND ejercicio = ? AND actualizado = ?",
                          (_ahora(), curso, eid, cuando))
        con.commit()
    finally:
        con.close()
    registro.info("retos_ayuda_aplicada", ok=cur.rowcount == 1)
    return {"ok": cur.rowcount == 1}
