"""Registro de rutas de la API por módulo (rediseño v2: Hoy, Notas, Retos...).

Cada módulo (estudio/hoy.py, estudio/notas.py, estudio/retos.py) declara sus rutas con el
decorador `@ruta` y su esquema SQLite con `abrir_bd`. servidor.py importa los módulos una sola
vez (MODULOS) y, si una petición no es de las rutas de siempre, la busca aquí. Así cada agente
añade rutas sin tocar servidor.py. Contrato completo: rediseno_css/CONTRATO_MODULOS.md.

Ejemplo:
    from .rutas import ruta, ErrorApi, abrir_bd

    @ruta("GET", "/api/retos/estado")
    def estado(p):
        return {"racha": 3}

    @ruta("POST", "/api/retos/{id}/hecho")
    def hecho(p):
        ...p.params["id"] (int), p.datos (JSON del cuerpo)...
        return {"ok": True}
"""
import re
import sqlite3
import threading
from types import SimpleNamespace

from . import config

# Módulos que servidor.py importa al arrancar (en este orden). Añadir uno nuevo es una petición
# anotada en CONTRATO_MODULOS.md: el resto del registro no hay que tocarlo.
MODULOS = ("hoy", "notas", "retos", "recuperaciones", "motor")

PREFIJOS = {"hoy": "/api/hoy", "notas": "/api/bloc", "retos": "/api/retos", "recuperaciones": "/api/recup",
            "motor": "/api/motor"}

# Comodines de los patrones: {id} entero, {clave} texto corto seguro para rutas y nombres.
COMODINES = {"id": r"(?P<id>\d{1,9})", "clave": r"(?P<clave>[A-Za-z0-9._:-]{1,120})",
             "id2": r"(?P<id2>\d{1,9})", "clave2": r"(?P<clave2>[A-Za-z0-9._:-]{1,120})"}
MAX_JSON = 64 * 1024

_rutas = []      # (metodo, regex, patron, funcion, opciones)
_candado = threading.Lock()
_migradas = set()  # (ruta de la BD, nombre del esquema)


class ErrorApi(Exception):
    """Error que la API devuelve como {"error": mensaje} con ese código (400, 404, 409, 413...)."""

    def __init__(self, mensaje, codigo=400):
        super().__init__(mensaje)
        self.codigo = codigo


class Archivo:
    """Respuesta binaria (descarga o vista): la devuelve una ruta en vez de un dict."""

    def __init__(self, cuerpo, tipo, nombre, inline=False, aislado=False):
        self.cuerpo, self.tipo, self.nombre, self.inline, self.aislado = cuerpo, tipo, nombre, inline, aislado


def _compilar(patron):
    if not patron.startswith("/api/"):
        raise ValueError(f"Las rutas de módulo empiezan por /api/: {patron}")
    partes = re.split(r"(\{\w+\})", patron)
    trozos = []
    for p in partes:
        m = re.fullmatch(r"\{(\w+)\}", p)
        if m:
            if m.group(1) not in COMODINES:
                raise ValueError(f"Comodín desconocido {p} en {patron}")
            trozos.append(COMODINES[m.group(1)])
        else:
            trozos.append(re.escape(p))
    return re.compile("".join(trozos))


def ruta(metodo, patron, cuerpo="json", maximo=MAX_JSON):
    """Decorador: registra la función para METODO + patrón. cuerpo: "json" o "binario" (solo POST).
    La función recibe la petición `p` (params, query, datos, rid, entrada, cabeceras) y devuelve un
    dict/lista (200), una tupla (dict, código) o un Archivo. Errores: raise ErrorApi(msg, código)."""
    metodo = metodo.upper()
    if metodo not in ("GET", "POST"):
        raise ValueError("Solo GET y POST")
    if cuerpo not in ("json", "binario"):
        raise ValueError("cuerpo debe ser json o binario")

    def registrar(fn):
        regex = _compilar(patron)
        dueno = fn.__module__.rsplit(".", 1)[-1]
        prefijo = PREFIJOS.get(dueno)
        if prefijo and not (patron == prefijo or patron.startswith(prefijo + "/")):
            raise ValueError(f"El módulo {dueno} solo puede registrar rutas bajo {prefijo}: {patron}")
        with _candado:
            if any(m == metodo and p == patron for m, _, p, _, _ in _rutas):
                raise ValueError(f"Ruta repetida: {metodo} {patron}")
            _rutas.append((metodo, regex, patron, fn, {"cuerpo": cuerpo, "maximo": maximo}))
        return fn
    return registrar


def buscar(metodo, ruta_):
    """(funcion, params, opciones, patron) de la ruta registrada, o None."""
    for m, regex, patron, fn, opciones in _rutas:
        if m != metodo:
            continue
        coincide = regex.fullmatch(ruta_)
        if coincide:
            params = {k: (int(v) if k in ("id", "id2") else v) for k, v in coincide.groupdict().items()}
            return fn, params, opciones, patron
    return None


def existe(ruta_):
    """True si la ruta (sin query) es de algún módulo, con cualquier método."""
    return any(regex.fullmatch(ruta_) for _, regex, _, _, _ in _rutas)


def plantilla(ruta_):
    """Etiqueta para las métricas: el patrón registrado ({id}, {clave}), nunca la ruta con datos."""
    for _, regex, patron, _, _ in _rutas:
        if regex.fullmatch(ruta_):
            return patron
    return None


def peticion(params, query, datos, rid, entrada, cabeceras):
    return SimpleNamespace(params=params, query=query, datos=datos, rid=rid, entrada=entrada, cabeceras=cabeceras)


def abrir_bd(esquema, sql):
    """Conexión a la BD de siempre (config.DB) con las tablas del módulo creadas una vez por proceso.
    `sql` debe ser idempotente (CREATE TABLE/INDEX IF NOT EXISTS). Para columnas nuevas usa
    `anadir_columna`. Cierra la conexión tú (try/finally)."""
    from . import bd  # aquí para no crear un ciclo al importar
    con = bd.abrir()
    clave = (config.DB, esquema)
    if clave not in _migradas:
        with _candado:
            if clave not in _migradas:
                try:
                    con.executescript(sql)
                    con.commit()
                except Exception:
                    con.close()
                    raise
                _migradas.add(clave)
    return con


def anadir_columna(con, tabla, columna, definicion):
    """ALTER TABLE ... ADD COLUMN solo si falta (migración idempotente)."""
    if not re.fullmatch(r"\w+", tabla) or not re.fullmatch(r"\w+", columna):
        raise ValueError("Nombre de tabla o columna no válido")
    columnas = {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}
    if columna not in columnas:
        con.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")


def cargar():
    """Importa los módulos de MODULOS (registran sus rutas al importarse). Lo llama servidor.py."""
    import importlib
    for nombre in MODULOS:
        importlib.import_module(f"{__package__}.{nombre}")


__all__ = ["ruta", "ErrorApi", "Archivo", "abrir_bd", "anadir_columna", "MODULOS", "PREFIJOS"]
