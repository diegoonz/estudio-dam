"""Métricas en memoria (se pierden al reiniciar). Etiquetas de conjuntos fijos: sin ids ni query."""
import threading
from collections import deque
from datetime import datetime, timezone

VENTANA = 500
_candado = threading.Lock()
_inicio = datetime.now(timezone.utc)
_http = {}     # (método, ruta plantilla, clase de estado) -> {"cuenta", "ms": deque}
_moodle = {}   # función -> {"llamadas", "errores", "ms": deque}
_ia = {}       # modelo -> {"llamadas", "errores", "tokens_entrada", "tokens_salida", "ms": deque}

METODOS = ("GET", "POST")


def clase_estado(codigo):
    return f"{int(codigo) // 100}xx"


def percentil(valores, p):
    """Percentil por rango más cercano sobre una lista de números."""
    if not valores:
        return 0.0
    orden = sorted(valores)
    k = max(1, -(-len(orden) * p // 100))  # ceil(n * p / 100)
    return round(orden[int(k) - 1], 1)


def registrar_http(metodo, ruta, codigo, ms):
    clave = (metodo if metodo in METODOS else "OTRO", ruta, clase_estado(codigo))
    with _candado:
        m = _http.setdefault(clave, {"cuenta": 0, "ms": deque(maxlen=VENTANA)})
        m["cuenta"] += 1
        m["ms"].append(ms)


def registrar_moodle(funcion, ok, ms):
    with _candado:
        m = _moodle.setdefault(funcion, {"llamadas": 0, "errores": 0, "ms": deque(maxlen=VENTANA)})
        m["llamadas"] += 1
        if not ok:
            m["errores"] += 1
        m["ms"].append(ms)


def registrar_ia(modelo, ok, ms, entrada=0, salida=0):
    with _candado:
        m = _ia.setdefault(modelo, {"llamadas": 0, "errores": 0, "tokens_entrada": 0,
                                    "tokens_salida": 0, "ms": deque(maxlen=VENTANA)})
        m["llamadas"] += 1
        if not ok:
            m["errores"] += 1
        m["tokens_entrada"] += int(entrada or 0)
        m["tokens_salida"] += int(salida or 0)
        m["ms"].append(ms)


def instantanea():
    with _candado:
        http = [{"metodo": k[0], "ruta": k[1], "estado": k[2], "cuenta": v["cuenta"],
                 "ventana": len(v["ms"]), "p50_ms": percentil(v["ms"], 50),
                 "p95_ms": percentil(v["ms"], 95), "p99_ms": percentil(v["ms"], 99)}
                for k, v in sorted(_http.items())]
        moodle = [{"funcion": f, "llamadas": v["llamadas"], "errores": v["errores"],
                   "p95_ms": percentil(v["ms"], 95)}
                  for f, v in sorted(_moodle.items())]
        ia = [{"modelo": f, "llamadas": v["llamadas"], "errores": v["errores"],
               "tokens_entrada": v["tokens_entrada"], "tokens_salida": v["tokens_salida"],
               "p95_ms": percentil(v["ms"], 95)}
              for f, v in sorted(_ia.items())]
    return {"desde": _inicio.isoformat(timespec="seconds"), "ventana": VENTANA,
            "http": http, "moodle": moodle, "ia": ia}


def reiniciar():
    """Solo para pruebas."""
    with _candado:
        _http.clear()
        _moodle.clear()
        _ia.clear()
