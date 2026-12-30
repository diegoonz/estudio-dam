"""Ayudas comunes de las pruebas: ruta de importación y un servidor HTTP falso con basic auth."""

import base64
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

USUARIO = "diego"
CLAVE = "clave-secreta-de-prueba"


class ServidorFalso:
    """Imita /estudio/api/estado, /api/panel y POST /api/manual detrás de basic auth."""

    def __init__(self, usuario=USUARIO, clave=CLAVE, requiere_acceso=True):
        self.usuario, self.clave = usuario, clave
        self.requiere_acceso = requiere_acceso  # False imita el servidor local sin contraseña
        self.cabeceras_acceso = []  # valor de Authorization de cada petición
        self.panel = {"eventos": [], "avisos": [], "ahora": ""}
        self.manuales = []      # (cuerpo, cabecera X-Estudio-Entrada)
        self.peticiones = []    # (metodo, ruta)
        self.caido = False      # responde 503 a todo
        self.rechazar_manual = None  # mensaje -> responde 400
        servidor = self

        class Manejador(BaseHTTPRequestHandler):
            def _autorizado(self):
                servidor.cabeceras_acceso.append(self.headers.get("Authorization"))
                if not servidor.requiere_acceso:
                    return True
                esperado = "Basic " + base64.b64encode(f"{servidor.usuario}:{servidor.clave}".encode()).decode()
                return self.headers.get("Authorization") == esperado

            def _responder(self, codigo, datos):
                cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def _comun(self, metodo):
                servidor.peticiones.append((metodo, self.path))
                if not self._autorizado():
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="Estudio DAM"')
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return False
                if servidor.caido:
                    self._responder(503, {"error": "caído"})
                    return False
                return True

            def do_GET(self):
                if not self._comun("GET"):
                    return
                ruta = self.path.split("?")[0]
                if ruta.endswith("/api/salud"):
                    self._responder(200, {"ok": True})
                elif ruta.endswith("/api/estado"):
                    self._responder(200, {"indexando": False})
                elif ruta.endswith("/api/panel"):
                    self._responder(200, servidor.panel)
                else:
                    self._responder(404, {"error": "no encontrado"})

            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)
                cuerpo = self.rfile.read(largo)
                if not self._comun("POST"):
                    return
                if not self.path.endswith("/api/manual"):
                    return self._responder(404, {"error": "no encontrado"})
                if servidor.rechazar_manual:
                    return self._responder(400, {"error": servidor.rechazar_manual})
                servidor.manuales.append((json.loads(cuerpo.decode("utf-8")),
                                          self.headers.get("X-Estudio-Entrada")))
                self._responder(201, {"ok": True, "id": len(servidor.manuales)})

            def log_message(self, *args):
                pass

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.url = f"http://127.0.0.1:{self._http.server_address[1]}/estudio/"
        self._hilo = threading.Thread(target=lambda: self._http.serve_forever(poll_interval=0.02), daemon=True)

    def __enter__(self):
        self._hilo.start()
        return self

    def __exit__(self, *args):
        self._http.shutdown()
        self._http.server_close()
