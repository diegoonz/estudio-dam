"""Carteles de exámenes por evaluación (1.ª, 2.ª y 3.ª): una imagen por evaluación en /datos/carteles.

Solo se aceptan PNG, JPG y WebP, reconocidos por sus primeros bytes (nunca por el nombre ni por la
cabecera Content-Type), así que no se puede colar un SVG con script ni un HTML.
"""
import os
import time

from . import config

EVALUACIONES = (1, 2, 3)
MAX_BYTES = 10 * 1024 * 1024
TIPOS = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


class ErrorCartel(ValueError):
    """Error que la API devuelve como {error} con ese código (400, 404 o 413)."""

    def __init__(self, mensaje, codigo=400):
        super().__init__(mensaje)
        self.codigo = codigo


def carpeta():
    return os.path.join(config.DATOS, "carteles")


def tipo_de(datos):
    """Extensión según la firma del archivo, o None si no es una imagen admitida."""
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if datos.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(datos) >= 12 and datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "webp"
    return None


def _evaluacion(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        n = 0
    if n not in EVALUACIONES:
        raise ErrorCartel("La evaluación tiene que ser 1, 2 o 3", 404)
    return n


def _actual(n):
    """Ruta del cartel guardado de esa evaluación, o None."""
    for ext in TIPOS:
        ruta = os.path.join(carpeta(), f"evaluacion{n}.{ext}")
        if os.path.isfile(ruta):
            return ruta
    return None


def listar():
    salida = []
    for n in EVALUACIONES:
        ruta = _actual(n)
        if ruta:
            st = os.stat(ruta)
            salida.append({"evaluacion": n, "hay": True, "bytes": st.st_size, "version": int(st.st_mtime),
                           "actualizado": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(st.st_mtime))})
        else:
            salida.append({"evaluacion": n, "hay": False})
    return salida


def leer(n):
    """(bytes, tipo MIME) del cartel; ErrorCartel 404 si no hay."""
    n = _evaluacion(n)
    ruta = _actual(n)
    if not ruta:
        raise ErrorCartel("Todavía no hay cartel de esta evaluación", 404)
    with open(ruta, "rb") as f:
        datos = f.read(MAX_BYTES + 1)
    return datos, TIPOS[ruta.rsplit(".", 1)[1]]


def guardar(n, datos):
    n = _evaluacion(n)
    if not datos:
        raise ErrorCartel("La imagen está vacía")
    if len(datos) > MAX_BYTES:
        raise ErrorCartel("La imagen es demasiado grande (máximo 10 MB)", 413)
    ext = tipo_de(datos)
    if not ext:
        raise ErrorCartel("Formato no admitido: sube una imagen PNG, JPG o WebP")
    os.makedirs(carpeta(), exist_ok=True)
    destino = os.path.join(carpeta(), f"evaluacion{n}.{ext}")
    temporal = destino + ".subiendo"
    with open(temporal, "wb") as f:
        f.write(datos)
    os.replace(temporal, destino)  # o se ve la imagen nueva entera o la vieja, nunca media
    for otra in TIPOS:  # si antes era un JPG y ahora un PNG, se quita el viejo
        if otra != ext:
            try:
                os.remove(os.path.join(carpeta(), f"evaluacion{n}.{otra}"))
            except FileNotFoundError:
                pass
    return next(x for x in listar() if x["evaluacion"] == n)


def borrar(n):
    n = _evaluacion(n)
    ruta = _actual(n)
    if not ruta:
        raise ErrorCartel("Todavía no hay cartel de esta evaluación", 404)
    os.remove(ruta)
