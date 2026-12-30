"""Cola de apuntes pendientes de enviar (datos\\pendientes.json), por si no hay conexión."""

import contextlib
import json
import os
import time


class Cola:
    def __init__(self, ruta, ruta_rechazados=None):
        self.ruta = ruta
        self.ruta_rechazados = ruta_rechazados or os.path.splitext(ruta)[0] + "_rechazados.json"

    # --- acceso a disco, con un bloqueo sencillo entre procesos (la app y la ventanita de apuntar) ---
    @contextlib.contextmanager
    def _bloqueo(self):
        candado = self.ruta + ".lock"
        os.makedirs(os.path.dirname(candado), exist_ok=True)
        limite = time.time() + 5
        while True:
            try:
                descriptor = os.open(candado, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(descriptor)
                break
            except FileExistsError:
                try:  # un bloqueo de más de 10 s es de un proceso muerto
                    if time.time() - os.path.getmtime(candado) > 10:
                        os.remove(candado)
                        continue
                except OSError:
                    pass
                if time.time() > limite:
                    break  # mejor seguir sin bloqueo que perder el apunte
                time.sleep(0.05)
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                os.remove(candado)

    @staticmethod
    def _leer(ruta):
        try:
            with open(ruta, encoding="utf-8") as f:
                datos = json.load(f)
            return datos if isinstance(datos, list) else []
        except (OSError, ValueError):
            return []

    @staticmethod
    def _escribir(ruta, datos):
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        temporal = ruta + ".tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=1)
        os.replace(temporal, ruta)

    # --- operaciones ---
    def listar(self):
        return self._leer(self.ruta)

    def anadir(self, apunte, entrada="manual"):
        """Guarda el apunte al final de la cola. Devuelve cuántos hay pendientes."""
        with self._bloqueo():
            pendientes = self._leer(self.ruta)
            pendientes.append({"datos": apunte, "entrada": entrada, "creado": int(time.time())})
            self._escribir(self.ruta, pendientes)
            return len(pendientes)

    def vaciar(self, enviar):
        """Intenta enviar cada pendiente en orden con `enviar(apunte) -> id | None`.

        `enviar` puede lanzar:
        - `ValueError`: el servidor lo rechaza por no ser válido; se aparta en el fichero de rechazados.
        - cualquier otra excepción: se para y lo que quede se conserva (sin conexión, 401...).
        Devuelve (enviados, rechazados, quedan).
        """
        enviados = rechazados = 0
        with self._bloqueo():
            pendientes = self._leer(self.ruta)
            while pendientes:
                elemento = pendientes[0]
                try:
                    enviar(elemento["datos"])
                    enviados += 1
                except ValueError as e:
                    apartados = self._leer(self.ruta_rechazados)
                    apartados.append({**elemento, "motivo": str(e)[:200]})
                    self._escribir(self.ruta_rechazados, apartados)
                    rechazados += 1
                except Exception:
                    self._escribir(self.ruta, pendientes)
                    raise
                pendientes.pop(0)
                self._escribir(self.ruta, pendientes)
        return enviados, rechazados, len(pendientes)
