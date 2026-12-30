"""Arranque del servidor local de Estudio DAM (C:\\EstudioDAM\\app), sin ventanas.

Solo habla con 127.0.0.1. Si ya hay un servidor respondiendo en `api/salud` (por ejemplo, uno lanzado con
`arrancar_dev.cmd`) lo reutiliza y no lo para al salir; si no, lo lanza como subproceso y, al salir, lo para.
"""

import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

from .config import es_local

ES_WINDOWS = os.name == "nt"
SIN_VENTANA = 0x08000000 if ES_WINDOWS else 0
MAX_LOG = 1_000_000

# Resultados de `asegurar()`
NO_APLICA, REUTILIZADO, LANZADO, ERROR = "no_aplica", "reutilizado", "lanzado", "error"


def responde(url, timeout=1.5):
    """True si GET api/salud contesta 200."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/salud", timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


class ServidorLocal:
    def __init__(self, config, base, datos, registro, notificar=None, reloj=time.monotonic, dormir=time.sleep):
        """
        config:  diccionario de nucleo.config.cargar
        base:    carpeta del escritorio (para resolver `carpeta_app` relativa)
        datos:   carpeta de datos (aquí va servidor.log)
        """
        self.config = config
        self.base = base
        self.datos = datos
        self.registro = registro
        self.notificar = notificar
        self._reloj, self._dormir = reloj, dormir
        self.proceso = None
        self.lanzado_por_nosotros = False
        self.ajustes = config.get("servidor", {})
        self.ruta_log = os.path.join(datos, "servidor.log")

    # ------------------------------------------------------------------ resolución
    def aplica(self):
        return bool(self.ajustes.get("arrancar")) and es_local(self.config["url"])

    def carpeta_app(self):
        return os.path.abspath(os.path.join(self.base, str(self.ajustes.get("carpeta_app") or "..\\app")))

    def comando_python(self):
        """Python que lanzará el servidor: el de config, o pyw -3, pythonw, py -3, python."""
        elegido = str(self.ajustes.get("python") or "").strip()
        if elegido:
            return [elegido]
        for nombre, extra in (("pyw", ["-3"]), ("pythonw", []), ("py", ["-3"]), ("python", []), ("python3", [])):
            ruta = shutil.which(nombre)
            if ruta:
                return [ruta, *extra]
        return None

    # ------------------------------------------------------------------ arranque
    def _abrir_log(self):
        os.makedirs(self.datos, exist_ok=True)
        try:
            modo = "wb" if os.path.getsize(self.ruta_log) > MAX_LOG else "ab"
        except OSError:
            modo = "ab"
        return open(self.ruta_log, modo)

    def _ultima_linea_log(self):
        try:
            with open(self.ruta_log, "rb") as f:
                f.seek(0, os.SEEK_END)
                f.seek(max(0, f.tell() - 600))
                lineas = [x.strip() for x in f.read().decode("utf-8", "replace").splitlines() if x.strip()]
            return lineas[-1][:160] if lineas else ""
        except OSError:
            return ""

    def asegurar(self):
        """Deja el servidor local en marcha. Devuelve (estado, mensaje)."""
        if not self.aplica():
            return NO_APLICA, ""
        url = self.config["url"]
        if responde(url):
            self.registro.evento("servidor_reutilizado", entrada="arranque")
            return REUTILIZADO, ""
        error = self._lanzar()
        if error:
            return self._fallo(error)
        limite = self._reloj() + max(1.0, float(self.ajustes.get("espera_segundos", 20)))
        while True:
            if responde(url):
                self.lanzado_por_nosotros = True
                self.registro.evento("servidor_lanzado", entrada="arranque", pid=self.proceso.pid)
                return LANZADO, ""
            if self.proceso.poll() is not None:
                detalle = self._ultima_linea_log()
                self.proceso = None
                return self._fallo(f"el servidor se ha cerrado nada más arrancar ({detalle})" if detalle
                                   else "el servidor se ha cerrado nada más arrancar")
            if self._reloj() >= limite:
                self.parar_proceso()
                return self._fallo("no responde a tiempo")
            self._dormir(0.25)

    def _lanzar(self):
        carpeta = self.carpeta_app()
        if not os.path.isdir(carpeta):
            return f"no existe la carpeta {carpeta}"
        python = self.comando_python()
        if not python:
            return "no se ha encontrado Python en el PC"
        entorno = dict(os.environ)
        entorno["PUERTO"] = str(self.ajustes.get("puerto", 8790))
        try:
            with self._abrir_log() as salida:
                self.proceso = subprocess.Popen(
                    [*python, "-m", "estudio.servidor"], cwd=carpeta, env=entorno,
                    stdin=subprocess.DEVNULL, stdout=salida, stderr=subprocess.STDOUT,
                    creationflags=SIN_VENTANA)
        except OSError as e:
            return f"no se pudo ejecutar Python ({type(e).__name__})"
        return None

    def _fallo(self, motivo):
        self.registro.evento("servidor_error", "error", "arranque", motivo=motivo)
        if self.notificar:
            try:
                self.notificar("Estudio DAM", f"No se pudo arrancar Estudio DAM: {motivo}")
            except Exception:  # noqa: BLE001 - un fallo al notificar no debe romper el arranque
                pass
        return ERROR, motivo

    # ------------------------------------------------------------------ parada
    def parar_proceso(self):
        proceso, self.proceso = self.proceso, None
        if proceso is None or proceso.poll() is not None:
            return
        try:
            if ES_WINDOWS:  # py/pyw son lanzadores: se para el árbol entero
                subprocess.run(["taskkill", "/PID", str(proceso.pid), "/T", "/F"], creationflags=SIN_VENTANA,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            else:
                proceso.terminate()
            proceso.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            try:
                proceso.kill()
            except OSError:
                pass

    def parar(self):
        """Al salir: solo se para lo que lanzó esta app."""
        if self.lanzado_por_nosotros:
            self.parar_proceso()
            self.lanzado_por_nosotros = False
            self.registro.evento("servidor_parado", entrada="salida")
