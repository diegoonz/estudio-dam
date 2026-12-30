"""Lógica del Calendario: exámenes, entregas, tareas, ejercicios de clase, eventos y apuntes.

v3: todo sale de las entradas apuntadas a mano (tabla `manual`); ya no hay Sallenet.
"""
import time
from datetime import datetime, timezone

from . import bd

DIA = 86400
MODULOS_VALIDOS = set(bd.MODULOS) | {"Otros"}
TIPOS_MANUAL = {"entrega", "examen", "evento", "tarea", "apunte", "ejercicio"}
TIPOS_TAREA = ("entrega", "tarea", "ejercicio")  # lo que sale en la barra de tareas del Calendario
MAX_MANUALES = 1000


class ErrorValidacion(ValueError):
    pass


def iso(epoch):
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(timespec="seconds")


def abrir(db_path):
    return bd.abrir(db_path)


def _fila_manual(id_, titulo, modulo, tipo, fecha, notas, hecho, importante):
    return {"clave": f"manual:{id_}", "id": id_, "modulo": modulo, "tipo": tipo,
            "titulo": titulo, "fecha": iso(fecha) if fecha > 0 else None, "_f": fecha, "url": "",
            "nuevo": False, "descripcion": notas, "notas": notas, "manual": True,
            "hecho": bool(hecho), "importante": bool(importante), "sin_fecha": fecha <= 0}


def _eventos(con, inicio, fin, incluir_pendientes=False):
    # Con fecha: las de la ventana y, en el panel, las pendientes ya vencidas. Sin fecha (0 o NULL):
    # solo en el panel (no en el calendario) y mientras no estén hechas.
    eventos = [_fila_manual(*f) for f in con.execute(
        "SELECT id, titulo, modulo, tipo, COALESCE(fecha, 0), notas, hecho, importante FROM manual "
        "WHERE (fecha >= ? AND fecha < ?) OR (? AND hecho = 0 AND fecha > 0 AND fecha < ?) "
        "OR (? AND hecho = 0 AND COALESCE(fecha, 0) <= 0)",
        (inicio, fin, incluir_pendientes, inicio, incluir_pendientes))]
    eventos.sort(key=lambda e: (e["_f"] <= 0, e["_f"], e["titulo"]))
    for evento in eventos:
        del evento["_f"]
    return eventos


def datos_calendario(db_path, inicio, fin):
    if not 0 < inicio < fin < 253402300799 or fin - inicio > 32 * DIA:
        raise ErrorValidacion("El intervalo del calendario no es válido")
    con = abrir(db_path)
    try:
        return {"eventos": _eventos(con, inicio, fin)}
    finally:
        con.close()


def datos_panel(db_path, dias=60, ahora=None):
    ahora = int(ahora or time.time())
    dias = max(1, min(int(dias), 365))
    con = abrir(db_path)
    try:
        eventos = _eventos(con, ahora - DIA, ahora + dias * DIA + 1, incluir_pendientes=True)
    finally:
        con.close()
    return {"eventos": eventos, "avisos": [], "ahora": iso(ahora)}


def datos_tareas(db_path, ahora=None, atras=90, adelante=180):
    """Entregas, tareas y ejercicios de clase con fecha, de hace `atras` días a dentro de `adelante`, hechos
    o no: la web las reparte en Pendientes, Vencidas y Hechas."""
    ahora = int(ahora or time.time())
    inicio, fin = ahora - atras * DIA, ahora + adelante * DIA
    marcas = ",".join("?" * len(TIPOS_TAREA))
    con = abrir(db_path)
    try:
        tareas = [_fila_manual(*f) for f in con.execute(
            "SELECT id, titulo, modulo, tipo, fecha, notas, hecho, importante FROM manual "
            f"WHERE tipo IN ({marcas}) AND fecha > 0 AND fecha >= ? AND fecha < ?", (*TIPOS_TAREA, inicio, fin))]
    finally:
        con.close()
    tareas.sort(key=lambda t: (t["_f"], t["titulo"]))
    for t in tareas:
        del t["_f"]
    return {"tareas": tareas, "ahora": iso(ahora)}


def marcar_hecho(db_path, clave, hecho):
    """Marca o desmarca como hecha una entrada (manual:<id>). False si no existe."""
    if not isinstance(clave, str) or not 0 < len(clave) <= 100:
        raise ErrorValidacion("clave no válida")
    if not isinstance(hecho, bool):
        raise ErrorValidacion("hecho debe ser verdadero o falso")
    if not clave.startswith("manual:"):
        return False
    try:
        id_ = int(clave.split(":", 1)[1])
    except ValueError:
        raise ErrorValidacion("clave no válida") from None
    con = abrir(db_path)
    try:
        cur = con.execute("UPDATE manual SET hecho = ? WHERE id = ?", (int(hecho), id_))
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


# ---------- entradas manuales ----------

def _texto(datos, campo, minimo, maximo, obligatorio):
    v = datos.get(campo)
    if v is None and not obligatorio:
        return None
    if not isinstance(v, str):
        raise ErrorValidacion(f"{campo} debe ser texto")
    v = v.strip()
    if len(v) < minimo or len(v) > maximo:
        raise ErrorValidacion(f"{campo} debe tener entre {minimo} y {maximo} caracteres")
    return v


def _fecha(valor):
    """'AAAA-MM-DD' (se queda a las 23:59) o 'AAAA-MM-DDTHH:MM', en hora local del servidor."""
    if valor is None or valor == "":
        return 0  # sin fecha
    if not isinstance(valor, str) or len(valor) > 40:
        raise ErrorValidacion("fecha no válida")
    try:
        if len(valor) == 10:
            d = datetime.strptime(valor, "%Y-%m-%d").replace(hour=23, minute=59)
        else:
            d = datetime.fromisoformat(valor)
        return int(d.timestamp())
    except ValueError:
        raise ErrorValidacion("fecha no válida") from None


def _validar(datos, completo):
    if not isinstance(datos, dict):
        raise ErrorValidacion("se esperaba un objeto JSON")
    res = {}
    t = _texto(datos, "titulo", 1, 200, completo)
    if t is not None:
        res["titulo"] = t
    if completo or "modulo" in datos:
        m = datos.get("modulo", "Otros") if completo else datos["modulo"]
        if m not in MODULOS_VALIDOS:
            raise ErrorValidacion("módulo no válido")
        res["modulo"] = m
    if completo or "tipo" in datos:
        tp = datos.get("tipo", "evento") if completo else datos["tipo"]
        if tp not in TIPOS_MANUAL:
            raise ErrorValidacion("tipo no válido")
        res["tipo"] = tp
    if "fecha" in datos or completo:
        res["fecha"] = _fecha(datos.get("fecha"))
    if "notas" in datos:
        n = datos["notas"]
        if n is None:
            n = ""
        if not isinstance(n, str) or len(n) > 1000:
            raise ErrorValidacion("notas: texto de hasta 1000 caracteres")
        res["notas"] = n.strip()
    elif completo:
        res["notas"] = ""
    if "hecho" in datos:
        if not isinstance(datos["hecho"], (bool, int)) or datos["hecho"] not in (0, 1, True, False):
            raise ErrorValidacion("hecho debe ser verdadero o falso")
        res["hecho"] = int(datos["hecho"])
    if "importante" in datos:
        if not isinstance(datos["importante"], (bool, int)) or datos["importante"] not in (0, 1, True, False):
            raise ErrorValidacion("importante debe ser verdadero o falso")
        res["importante"] = int(datos["importante"])
    return res


def crear_manual(db_path, datos):
    v = _validar(datos, completo=True)
    con = abrir(db_path)
    try:
        if con.execute("SELECT COUNT(*) FROM manual").fetchone()[0] >= MAX_MANUALES:
            raise ErrorValidacion("Demasiadas entradas manuales")
        cur = con.execute(
            "INSERT INTO manual(titulo, modulo, tipo, fecha, notas, hecho, importante) VALUES(?,?,?,?,?,?,?)",
            (v["titulo"], v["modulo"], v["tipo"], v["fecha"], v["notas"], v.get("hecho", 0),
             v.get("importante", 0)))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def editar_manual(db_path, id_, datos):
    """Devuelve False si no existe."""
    v = _validar(datos, completo=False)
    if not v:
        raise ErrorValidacion("nada que cambiar")
    con = abrir(db_path)
    try:
        sets = ", ".join(f"{k} = ?" for k in v)  # las claves vienen de _validar, no del usuario
        cur = con.execute(f"UPDATE manual SET {sets} WHERE id = ?", [*v.values(), id_])
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


def borrar_manual(db_path, id_):
    con = abrir(db_path)
    try:
        cur = con.execute("DELETE FROM manual WHERE id = ?", (id_,))
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()
