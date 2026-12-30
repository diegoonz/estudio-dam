"""Cliente HTTP de la API de Estudio DAM (basic auth). Solo librería estándar."""

import base64
import json
import time
import urllib.error
import urllib.request
import urllib.parse
import re
from email.message import Message


def validar_ruta_descarga(ruta):
    """Solo materiales de la API propia; nunca URLs externas ni rutas libres."""
    if not isinstance(ruta, str) or len(ruta) > 6000 or any(c in ruta for c in "\\\r\n\0"):
        raise ValueError("Enlace de material no válido")
    url = urllib.parse.urlsplit(ruta)
    if url.scheme or url.netloc or url.fragment or ruta.startswith("/"):
        raise ValueError("Enlace de material no válido")
    permitida = (url.path == "api/biblioteca/archivo" or
                 re.fullmatch(r"api/studio/[1-9][0-9]{0,8}/(?:archivo|zip)", url.path) or
                 re.fullmatch(r"api/cuadernos/[1-9][0-9]{0,8}/paquete\.md", url.path))
    if not permitida:
        raise ValueError("Este enlace no corresponde a un material")
    return ruta


class _SinRedirecciones(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ErrorApi(Exception):
    def __init__(self, motivo, estado=None, ms=None):
        super().__init__(motivo)
        self.motivo = motivo
        self.estado = estado
        self.ms = ms


class ErrorAcceso(ErrorApi):
    """El servidor ha respondido 401: usuario o contraseña no válidos."""


class ErrorHTTP(ErrorApi):
    """Respuesta de error del servidor (4xx o 5xx), con el mensaje si lo trae."""


class ErrorRed(ErrorApi):
    """Sin conexión, tiempo agotado o servidor caído."""


class Cliente:
    def __init__(self, url, usuario=None, clave=None, timeout=15):
        """Sin usuario ni clave (servidor local) no se envía cabecera de acceso."""
        self.base = url if url.endswith("/") else url + "/"
        self.timeout = timeout
        self._autorizacion = None
        if usuario is not None:
            credencial = base64.b64encode(f"{usuario}:{clave}".encode("utf-8")).decode("ascii")
            self._autorizacion = "Basic " + credencial

    def _pedir(self, metodo, ruta, cuerpo=None, cabeceras=None):
        """Devuelve (estado, datos, ms). Lanza ErrorAcceso, ErrorHTTP o ErrorRed."""
        datos = None if cuerpo is None else json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        peticion = urllib.request.Request(self.base + ruta, data=datos, method=metodo)
        if self._autorizacion:
            peticion.add_header("Authorization", self._autorizacion)
        peticion.add_header("Accept", "application/json")
        if datos is not None:
            peticion.add_header("Content-Type", "application/json; charset=utf-8")
        for nombre, valor in (cabeceras or {}).items():
            peticion.add_header(nombre, valor)
        inicio = time.perf_counter()
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as r:
                crudo = r.read()
                estado = r.status
        except urllib.error.HTTPError as e:
            ms = round((time.perf_counter() - inicio) * 1000)
            if e.code == 401:
                e.close()
                raise ErrorAcceso("usuario o contraseña no válidos", 401, ms) from None
            try:
                mensaje = json.loads(e.read().decode("utf-8")).get("error", "")
            except (ValueError, AttributeError, OSError):
                mensaje = ""
            e.close()
            raise ErrorHTTP(str(mensaje)[:200] or f"HTTP {e.code}", e.code, ms) from None
        except (urllib.error.URLError, OSError, ValueError) as e:
            ms = round((time.perf_counter() - inicio) * 1000)
            raise ErrorRed(type(e).__name__, None, ms) from None
        ms = round((time.perf_counter() - inicio) * 1000)
        try:
            return estado, json.loads(crudo.decode("utf-8")), ms
        except ValueError:
            raise ErrorHTTP("la respuesta no es JSON", estado, ms) from None

    def estado(self):
        return self._pedir("GET", "api/estado")

    def descargar(self, ruta, max_bytes=32 * 1024 * 1024):
        """Descarga acotada sin redirigir la cabecera de acceso a otros destinos."""
        validar_ruta_descarga(ruta)
        base = urllib.parse.urlsplit(self.base)
        if base.scheme not in ("http", "https") or not base.netloc or base.username or base.password:
            raise ValueError("Dirección del servidor no válida")
        peticion = urllib.request.Request(self.base + ruta, method="GET")
        if self._autorizacion:
            peticion.add_header("Authorization", self._autorizacion)
        peticion.add_header("X-Estudio-Entrada", "escritorio")
        try:
            with urllib.request.build_opener(_SinRedirecciones()).open(peticion, timeout=self.timeout) as r:
                largo = r.headers.get("Content-Length", "")
                if largo and (not largo.isdecimal() or int(largo) > max_bytes):
                    raise ErrorHTTP("El material supera el límite de descarga")
                contenido = r.read(max_bytes + 1)
                if len(contenido) > max_bytes:
                    raise ErrorHTTP("El material supera el límite de descarga")
                cabecera = Message()
                cabecera["Content-Disposition"] = r.headers.get("Content-Disposition", "")
                nombre = cabecera.get_filename() or "material"
                return contenido, nombre, r.headers.get("Content-Type", "application/octet-stream")
        except urllib.error.HTTPError as e:
            codigo = e.code
            e.close()
            if codigo == 401:
                raise ErrorAcceso("usuario o contraseña no válidos", 401) from None
            raise ErrorHTTP(f"No se ha podido descargar el material (HTTP {codigo})", codigo) from None
        except (urllib.error.URLError, OSError) as e:
            raise ErrorRed(type(e).__name__) from None

    def salud(self):
        return self._pedir("GET", "api/salud")

    def panel(self, dias=60):
        return self._pedir("GET", f"api/panel?dias={int(dias)}")

    def crear_manual(self, datos):
        return self._pedir("POST", "api/manual", datos, {"X-Estudio-Entrada": "escritorio"})
