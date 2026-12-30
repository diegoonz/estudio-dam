"""Recuperaciones: espejo de SOLO LECTURA de las recuperaciones de Reto Diario. Rutas bajo /api/recup.

Reto Diario (D:\\ModulosDAM\\RetosProgramacion, motor local 127.0.0.1:8772) guarda el contenido en
`recuperaciones/<asignatura>/asignatura.json` (+ `casos.json`) y el progreso en
`datos/recuperaciones.json`; es el ÚNICO que escribe (comprobar, marcar caso, poner fecha). Este
módulo lee esos ficheros del clon de ModulosDAM que el VPS ya baja con git pull (la misma carpeta que
Retos: `retos_motor.carpeta()`) y devuelve las MISMAS respuestas que el motor
(`GET /api/recuperaciones` y `GET /api/recuperacion?id=`), más `espejo`.

Reglas: no ejecuta nada, no importa código de Reto Diario, no escribe en el clon, nunca construye
rutas con datos de la petición (el id se busca entre las carpetas que existen), topes de tamaño.
Si la carpeta no existe (aún sin subir al repositorio) responde vacío con `espejo.disponible=false`
en vez de un error. Contrato: rediseno_css/CONTRATO_MODULOS.md §11.
"""
import json
import os
import re
import threading
from datetime import datetime

from . import registro, retos_motor
from .rutas import ErrorApi, ruta

CARPETA = None                    # para las pruebas; si no, <carpeta de Reto Diario>/recuperaciones
MAX_ASIGNATURA = 2 * 1024 * 1024  # bytes de asignatura.json (hoy ~25 KB)
MAX_CASOS = 2 * 1024 * 1024       # bytes de casos.json (hoy ~60 KB)
MAX_ESTADO = 2 * 1024 * 1024      # bytes de datos/recuperaciones.json
MAX_ASIGNATURAS = 40
ID_CARPETA = re.compile(r"[A-Za-z0-9_-]{1,80}")

_cache = {}                       # ruta -> (mtime, tamaño, datos)
_candado = threading.Lock()


def _base():
    return CARPETA or retos_motor.carpeta()


def _dir_contenido():
    return os.path.join(_base(), "recuperaciones")


def _ruta_estado():
    # v3: el progreso es el de Estudio DAM (retos_motor.dir_datos()); con CARPETA (pruebas), el de esa carpeta.
    if CARPETA:
        return os.path.join(CARPETA, "datos", "recuperaciones.json")
    return os.path.join(retos_motor.dir_datos(), "recuperaciones.json")


def _leer_json(ruta_, maximo):
    """JSON del fichero (cacheado por fecha y tamaño) o None si falta, es enorme o está roto."""
    try:
        st = os.stat(ruta_)
    except OSError:
        return None
    if st.st_size > maximo:
        registro.warn("recup_fichero_grande", fichero=os.path.basename(ruta_), bytes=st.st_size)
        return None
    with _candado:
        ya = _cache.get(ruta_)
        if ya and ya[0] == st.st_mtime_ns and ya[1] == st.st_size:
            return ya[2]
    try:
        with open(ruta_, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        registro.warn("recup_json_roto", fichero=os.path.basename(ruta_))
        return None
    with _candado:
        _cache[ruta_] = (st.st_mtime_ns, st.st_size, datos)
    return datos


def olvidar_cache():
    with _candado:
        _cache.clear()


# ------------------------------------------------------------- lectura (puerto de recuperaciones.py)

def _asignaturas():
    directorio = _dir_contenido()
    if not os.path.isdir(directorio):
        return []
    salida = []
    for nombre in sorted(os.listdir(directorio))[:200]:
        if not ID_CARPETA.fullmatch(nombre):
            continue
        datos = _leer_json(os.path.join(directorio, nombre, "asignatura.json"), MAX_ASIGNATURA)
        if not isinstance(datos, dict):
            continue
        datos = dict(datos, id=nombre)
        datos["temas"] = [t for t in datos.get("temas", []) if isinstance(t, dict) and t.get("id")] \
            if isinstance(datos.get("temas"), list) else []
        for t in datos["temas"]:
            t["ejercicios"] = [e for e in t.get("ejercicios", []) if isinstance(e, dict) and e.get("id")] \
                if isinstance(t.get("ejercicios"), list) else []
        salida.append(datos)
        if len(salida) >= MAX_ASIGNATURAS:
            break
    salida.sort(key=lambda a: a.get("orden", 99) if isinstance(a.get("orden"), (int, float)) else 99)
    return salida


def _casos(asig_id):
    datos = _leer_json(os.path.join(_dir_contenido(), asig_id, "casos.json"), MAX_CASOS)
    casos = datos.get("casos", []) if isinstance(datos, dict) else []
    return [c for c in casos if isinstance(c, dict) and c.get("id")] if isinstance(casos, list) else []


def _estado():
    datos = _leer_json(_ruta_estado(), MAX_ESTADO)
    return datos if isinstance(datos, dict) else {}


def _dict(d):
    return d if isinstance(d, dict) else {}


def _hechos(estado, asig_id, tema):
    hechos = _dict(_dict(estado.get("progreso")).get(asig_id))
    ids = [e["id"] for e in tema.get("ejercicios", [])]
    return sum(1 for i in ids if _dict(hechos.get(f"{tema['id']}/{i}")).get("ok")), len(ids)


def _fecha(estado, asig_id):
    f = _dict(estado.get("fechas")).get(asig_id, "")
    return f if isinstance(f, str) else ""


def espejo():
    """Qué tiene el clon: contenido, progreso y la hora del progreso (lo viejo que puede estar)."""
    disponible = os.path.isdir(_dir_contenido())
    try:
        actualizado = datetime.fromtimestamp(os.path.getmtime(_ruta_estado())).replace(microsecond=0).isoformat()
    except OSError:
        actualizado = None
    return {"disponible": disponible, "progreso": actualizado is not None, "actualizado": actualizado}


def lista():
    estado = _estado()
    resultado = []
    for a in _asignaturas():
        hechos = total = 0
        for t in a["temas"]:
            h, n = _hechos(estado, a["id"], t)
            hechos += h
            total += n
        resultado.append({
            "id": a["id"], "nombre": a.get("nombre", a["id"]), "descripcion": a.get("descripcion", ""),
            "icono": a.get("icono", ""), "color": a.get("color", "azul"),
            "temas": len(a["temas"]), "hechos": hechos, "total": total,
            "casos": len(_casos(a["id"])), "fecha": _fecha(estado, a["id"]),
        })
    return {"asignaturas": resultado, "espejo": espejo()}


def detalle(asig_id):
    estado = _estado()
    for a in _asignaturas():
        if a["id"] != asig_id:
            continue
        hechos_asig = _dict(_dict(estado.get("progreso")).get(asig_id))
        casos_hechos = _dict(_dict(estado.get("casos")).get(asig_id))
        temas = []
        for t in a["temas"]:
            h, n = _hechos(estado, asig_id, t)
            ejercicios = [dict(e, hecho=bool(_dict(hechos_asig.get(f"{t['id']}/{e['id']}")).get("ok")))
                          for e in t["ejercicios"]]
            temas.append(dict(t, ejercicios=ejercicios, hechos=h, total=n))
        return {"id": a["id"], "nombre": a.get("nombre", a["id"]), "descripcion": a.get("descripcion", ""),
                "icono": a.get("icono", ""), "color": a.get("color", "azul"),
                "enlace_curso": a.get("enlace_curso", ""), "temas": temas,
                "casos": [dict(c, hecho=bool(casos_hechos.get(c["id"]))) for c in _casos(asig_id)],
                "fecha": _fecha(estado, asig_id), "espejo": espejo()}
    return None


# ---------------------------------------------------------------------------------------- rutas

@ruta("GET", "/api/recup/asignaturas")
def ruta_lista(p):
    datos = lista()
    registro.debug("recup_lista", n=len(datos["asignaturas"]), disponible=datos["espejo"]["disponible"])
    return datos


@ruta("GET", "/api/recup/asignatura/{clave}")
def ruta_detalle(p):
    datos = detalle(p.params["clave"])
    if datos is None:
        raise ErrorApi("Esa recuperación no existe", 404)
    return datos
