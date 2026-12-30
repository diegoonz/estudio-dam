"""Hoy: datos agregados para el panel de inicio (#/), en una sola petición y sin gastar IA.

Dueño: agente de Hoy (ver rediseno_css/CONTRATO_MODULOS.md). Solo ese agente edita este archivo y
tests/test_hoy.py. Rutas permitidas: solo bajo /api/hoy (rutas.py lo comprueba al registrar).

GET /api/hoy -> {
    "ahora": ISO UTC,
    "recuperacion": {"fecha": "2027-06-01", "dias": n},
    "examenes": [...],          # próximos exámenes (el cliente enseña 5 y decide lo de «hoy»)
    "tareas": [...],            # máx. 5: las 2 vencidas más recientes y después las pendientes
    "tareas_resto": n,          # cuántas pendientes o vencidas quedan fuera de la lista
    "errores": {bloque: "mensaje"}   # un bloque que falla no tira el resto
}
Cada bloque se calcula por separado: si uno falla, su clave va vacía (None) y el motivo en `errores`.
"""
import time
from datetime import date

from . import config, panel, registro
from .rutas import ruta

# Fecha de la recuperación de Programación (la misma que usa la configuración de Reto Diario).
RECUPERACION = "2027-06-01"
MAX_EXAMENES = 8
MAX_TAREAS = 5
MAX_VENCIDAS = 2


def _recuperacion(hoy=None):
    hoy = hoy or date.today()
    dias = (date.fromisoformat(RECUPERACION) - hoy).days
    return {"fecha": RECUPERACION, "dias": max(0, dias)}


def _examenes(ahora):
    # El panel arranca un día antes de `ahora`: así sigue saliendo el examen de hoy aunque ya haya empezado.
    eventos = panel.datos_panel(config.DB, 120, ahora)["eventos"]
    desde = panel.iso(ahora - panel.DIA)
    ex = [e for e in eventos if e.get("tipo") == "examen" and e.get("fecha") and e["fecha"] >= desde]
    ex.sort(key=lambda e: (e["fecha"], e.get("titulo", "")))
    return ex[:MAX_EXAMENES]


def _tareas(ahora):
    todas = panel.datos_tareas(config.DB, ahora)["tareas"]
    marca = panel.iso(ahora)
    pendientes = [t for t in todas if not t["hecho"] and t["fecha"] >= marca]
    vencidas = [t for t in todas if not t["hecho"] and t["fecha"] < marca][::-1]  # la más reciente primero
    lista = (vencidas[:MAX_VENCIDAS] + pendientes)[:MAX_TAREAS]
    # Si faltan pendientes, se completa con más vencidas.
    if len(lista) < MAX_TAREAS:
        lista += vencidas[MAX_VENCIDAS:MAX_VENCIDAS + MAX_TAREAS - len(lista)]
    return lista, len(vencidas) + len(pendientes) - len(lista)


def resumen(ahora=None, hoy=None):
    """Arma el resumen de Hoy. `ahora` (epoch) y `hoy` (date) se pueden fijar en las pruebas."""
    ahora = int(ahora or time.time())
    salida = {"ahora": panel.iso(ahora), "recuperacion": _recuperacion(hoy),
              "examenes": None, "tareas": None, "tareas_resto": 0, "errores": {}}
    bloques = {
        "examenes": lambda: salida.__setitem__("examenes", _examenes(ahora)),
        "tareas": lambda: salida.update(zip(("tareas", "tareas_resto"), _tareas(ahora))),
    }
    for nombre, calcular in bloques.items():
        try:
            calcular()
        except Exception as e:  # un bloque roto no debe tirar el resto (BD a medias...)
            registro.warn("hoy_bloque_error", bloque=nombre, error=type(e).__name__)
            salida["errores"][nombre] = "No disponible ahora mismo"
    return salida


@ruta("GET", "/api/hoy")
def datos_hoy(p):
    return resumen()
