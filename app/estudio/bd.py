"""Base de datos de Estudio DAM v3 (SQLite en la carpeta de datos de la app).

Sustituye a la parte de BD de cuadernos.py (retirado a legacy/): una conexión con WAL, filas tipo dict
(sqlite3.Row) y las tablas comunes preparadas una sola vez por proceso y ruta. Cada módulo de la API crea
sus propias tablas con `rutas.abrir_bd` (bloc_, retos_...).

Tablas comunes:
  - las del buscador (archivos, errores, estado, fragmentos FTS5), en indexar.abrir_db;
  - manual: entradas del Calendario (exámenes, entregas, tareas, ejercicios de clase, eventos y apuntes).
"""
import os
import sqlite3
import threading

from . import config, indexar

# Asignaturas (módulo, nombre largo). «Otros» se admite en el Calendario pero no tiene nombre propio.
MODULOS_AUTO = [
    ("AD", "Acceso a Datos"),
    ("DI", "Desarrollo de Interfaces"),
    ("PSP", "Programación de Servicios y Procesos"),
    ("PMDM", "Dispositivos Móviles"),
    ("SGE", "Sistemas de Gestión Empresarial"),
    ("IPPE", "IPPE"),
    ("BigData", "Big Data"),
    ("Sostenibilidad", "Sostenibilidad"),
]
MODULOS = tuple(m for m, _ in MODULOS_AUTO)

SQL = """
CREATE TABLE IF NOT EXISTS manual (
    id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL, modulo TEXT NOT NULL,
    tipo TEXT NOT NULL, fecha INTEGER NOT NULL, notas TEXT NOT NULL DEFAULT '',
    hecho INTEGER NOT NULL DEFAULT 0, importante INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_manual_fecha ON manual(fecha);
"""

_preparadas = set()
_candado = threading.Lock()


class ErrorApi(Exception):
    """Error que la API devuelve como {error} con ese código (400, 404, 409, 413...)."""

    def __init__(self, mensaje, codigo=400):
        super().__init__(mensaje)
        self.codigo = codigo


def _conectar(ruta):
    con = sqlite3.connect(ruta, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    con.row_factory = sqlite3.Row
    return con


def preparar(con):
    """Crea las tablas comunes si faltan (idempotente). La usa también la migración."""
    con.executescript(SQL)
    columnas = {f[1] for f in con.execute("PRAGMA table_info(manual)")}
    if "importante" not in columnas:  # tablas de versiones muy antiguas
        try:
            con.execute("ALTER TABLE manual ADD COLUMN importante INTEGER NOT NULL DEFAULT 0")
        except sqlite3.OperationalError:
            pass


def abrir(ruta=None):
    """Conexión a la BD (config.DB por defecto). Cierra la conexión tú (try/finally)."""
    ruta = ruta or config.DB
    if ruta in _preparadas and os.path.exists(ruta):
        return _conectar(ruta)
    with _candado:
        if ruta in _preparadas and os.path.exists(ruta):
            return _conectar(ruta)
        con = indexar.abrir_db(ruta)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA busy_timeout=30000")
            preparar(con)
            con.commit()
        except Exception:
            con.close()
            raise
        _preparadas.add(ruta)
    return con


def ahora():
    """Marca de tiempo ISO en UTC (la misma que usaban los cuadernos; la usan notas y retos)."""
    return indexar.ahora()
