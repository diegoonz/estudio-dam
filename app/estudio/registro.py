"""Registro estructurado: una línea JSON por evento a stdout (la consola del servidor local).

Campos fijos: ts (ISO local), nivel, evento (nombre estable), id (correlación) y entrada
(arranque|programado|boton|escritorio). El resto son campos propios de cada evento.
Nunca se escriben cuerpos de petición, ni la query de las URLs, ni el texto de las búsquedas,
ni el código del alumno.
"""
import contextlib
import contextvars
import json
import sys
import threading
import uuid
from datetime import datetime

from . import config

NIVELES = {"debug": 10, "info": 20, "warn": 30, "error": 40}
ENTRADAS = ("arranque", "programado", "boton", "n8n", "escritorio")
MAX_TEXTO = 500

_id = contextvars.ContextVar("registro_id", default="-")
_entrada = contextvars.ContextVar("registro_entrada", default="-")
_candado = threading.Lock()


def nuevo_id():
    return uuid.uuid4().hex[:8]


@contextlib.contextmanager
def contexto(id_, entrada):
    """Todo evento emitido dentro (en este hilo) lleva ese id y esa entrada."""
    t1, t2 = _id.set(id_), _entrada.set(entrada)
    try:
        yield
    finally:
        _id.reset(t1)
        _entrada.reset(t2)


def contexto_actual():
    """(id, entrada) de la petición en curso en este hilo."""
    return _id.get(), _entrada.get()


def escribir(linea):
    """Punto único de salida (los tests lo sustituyen)."""
    with _candado:
        sys.stdout.write(linea + "\n")
        sys.stdout.flush()


def _recortar(valor):
    if isinstance(valor, str) and len(valor) > MAX_TEXTO:
        return valor[:MAX_TEXTO] + "…"
    return valor


def emitir(nivel, evento, **campos):
    """Escribe un evento. Nunca lanza: un fallo del registro no puede tumbar la app."""
    try:
        minimo = NIVELES.get(config.NIVEL_LOG, NIVELES["info"])
        if NIVELES[nivel] < minimo:
            return
        linea = {"ts": datetime.now().astimezone().isoformat(timespec="milliseconds"),
                 "nivel": nivel, "evento": evento, "id": _id.get(), "entrada": _entrada.get()}
        for k, v in campos.items():
            linea.setdefault(k, _recortar(v))
        texto = json.dumps(linea, ensure_ascii=False, default=str)
        escribir(texto)
    except Exception:
        pass


def debug(evento, **campos):
    emitir("debug", evento, **campos)


def info(evento, **campos):
    emitir("info", evento, **campos)


def warn(evento, **campos):
    emitir("warn", evento, **campos)


def error(evento, **campos):
    emitir("error", evento, **campos)
