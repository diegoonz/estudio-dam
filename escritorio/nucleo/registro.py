"""Registro en JSON, una línea por evento, con rotación (1 MB y 3 copias).

Nunca se escribe usuario, contraseña ni cabeceras: los campos con esos nombres se descartan y,
además, cualquier texto registrado con `ocultar()` se borra de la línea antes de escribirla.
"""

import json
import os
import sys
import threading
from datetime import datetime

MAX_BYTES = 1_000_000
COPIAS = 3
PROHIBIDOS = {"usuario", "user", "clave", "contrasena", "contraseña", "password", "passwd",
              "authorization", "autorizacion", "cabeceras", "headers", "cookie", "token"}


class Registro:
    def __init__(self, ruta, consola=False, max_bytes=MAX_BYTES, copias=COPIAS):
        self.ruta = ruta
        self.consola = consola
        self.max_bytes = max_bytes
        self.copias = copias
        self._secretos = set()
        self._candado = threading.Lock()

    def ocultar(self, *textos):
        """Textos que jamás deben salir en el log (contraseñas, usuario...)."""
        for t in textos:
            if isinstance(t, str) and len(t) >= 3:
                self._secretos.add(t)

    def evento(self, evento, nivel="info", entrada="programado", ciclo=None, **campos):
        linea = {"ts": datetime.now().isoformat(timespec="seconds"), "nivel": nivel,
                 "evento": evento, "ciclo": ciclo, "entrada": entrada}
        for k, v in campos.items():
            if k.lower() not in PROHIBIDOS:
                linea[k] = v
        texto = json.dumps(linea, ensure_ascii=False, default=str)
        for secreto in self._secretos:
            texto = texto.replace(secreto, "***")
            # también la versión escapada que json.dumps habría escrito
            texto = texto.replace(json.dumps(secreto, ensure_ascii=False)[1:-1], "***")
        if self.consola:
            try:
                print(texto, flush=True)
            except (OSError, ValueError, UnicodeError):
                pass
        with self._candado:
            try:
                os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
                self._rotar()
                with open(self.ruta, "a", encoding="utf-8") as f:
                    f.write(texto + "\n")
            except OSError as e:
                if self.consola:
                    print(f"(no se pudo escribir el log: {e!r})", file=sys.stderr)

    def _rotar(self):
        try:
            if os.path.getsize(self.ruta) < self.max_bytes:
                return
        except OSError:
            return
        for n in range(self.copias, 0, -1):
            origen = self.ruta if n == 1 else f"{self.ruta}.{n - 1}"
            destino = f"{self.ruta}.{n}"
            if os.path.exists(origen):
                os.replace(origen, destino)  # la más vieja (.3) se pisa y desaparece
