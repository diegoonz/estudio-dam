"""Comprobaciones de salud para GET /api/salud (estado de cada pieza y antigüedad del último éxito)."""
import time
from datetime import datetime, timezone

from . import config, indexar

ARRANQUE = time.time()


def _edad_min(iso, ahora):
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return max(0, int((ahora - d.timestamp()) // 60))


def _por_edad(edad, texto, sin_datos, ahora):
    """ok si el último éxito es reciente; degradado si es viejo; sin datos aún = aviso al arrancar."""
    if edad is None:
        pasado = ahora - ARRANQUE > config.UMBRAL_SALUD_MIN * 60
        return {"estado": "degradado" if pasado else "aviso", "detalle": sin_datos, "edad_min": None}
    estado = "degradado" if edad > config.UMBRAL_SALUD_MIN else "ok"
    return {"estado": estado, "detalle": texto.format(edad=edad), "edad_min": edad}


def _apuntes():
    import os
    if os.path.isdir(config.REPO_LOCAL):
        return {"estado": "ok", "detalle": f"carpeta de apuntes: {config.REPO_LOCAL}", "edad_min": None}
    return {"estado": "degradado", "detalle": f"no encuentro la carpeta de apuntes {config.REPO_LOCAL}",
            "edad_min": None}


def _retos():
    """Compiladores para corregir retos (sin lanzar procesos: usa lo que ya averiguó el motor)."""
    try:
        from . import motor
        info = motor.jdk_info(lanzar=False)
    except Exception as e:  # el motor no debe tumbar la salud
        return {"estado": "aviso", "detalle": f"motor de retos no disponible: {type(e).__name__}", "edad_min": None}
    if info is None:
        return {"estado": "aviso", "detalle": "aún sin comprobar el JDK", "edad_min": None}
    if info.get("ok"):
        return {"estado": "ok", "detalle": f"JDK {info.get('version') or ''}".strip(), "edad_min": None}
    return {"estado": "aviso", "detalle": info.get("mensaje") or "falta el JDK (javac y java)", "edad_min": None}


def _indexado(est, ahora):
    return _por_edad(_edad_min(est.get("ultimo_repaso"), ahora),
                     "último indexado correcto hace {edad} min", "aún sin indexado correcto", ahora)


def comprobar(db_path=None, ahora=None):
    """Devuelve (cuerpo, código HTTP)."""
    ahora = ahora or time.time()
    try:
        con = indexar.abrir_db(db_path or config.DB)
        try:
            con.execute("SELECT 1 FROM estado LIMIT 1").fetchall()
            est = indexar.leer_estado(con)
        finally:
            con.close()
    except Exception as e:
        sin = {"estado": "aviso", "detalle": "sin base de datos", "edad_min": None}
        return ({"estado": "error", "ok": False, "comprobaciones": {
            "bd": {"estado": "error", "detalle": f"no abre: {type(e).__name__}", "edad_min": None},
            "apuntes": _apuntes(), "indexado": dict(sin), "retos": _retos()}}, 503)
    comp = {"bd": {"estado": "ok", "detalle": "abre y responde", "edad_min": None},
            "apuntes": _apuntes(), "indexado": _indexado(est, ahora), "retos": _retos()}
    estado = "degradado" if any(c["estado"] == "degradado" for c in comp.values()) else "ok"
    return {"estado": estado, "ok": True, "comprobaciones": comp}, 200
