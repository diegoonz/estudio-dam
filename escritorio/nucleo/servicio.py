"""Lógica de la app sin ventanas: ciclo del panel, avisos, cola de apuntes y acceso."""

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone

from . import acceso, api, avisos
from .cola import Cola


class Servicio:
    def __init__(self, config, datos, registro, notificar=None, pedir_acceso=None, ahora=None):
        """
        config:       diccionario de config.json (nucleo.config.cargar)
        datos:        carpeta de datos (acceso.bin, avisados.json, panel_cache.json, pendientes.json...)
        notificar:    función (titulo, texto); None = no se muestran notificaciones
        pedir_acceso: función () -> bool; abre la ventanita de usuario/contraseña y guarda acceso.bin
        ahora:        función () -> datetime con zona (se sustituye en las pruebas)
        """
        self.config = config
        self.datos = datos
        self.registro = registro
        self.notificar = notificar
        self.pedir_acceso = pedir_acceso
        self.ahora = ahora or (lambda: datetime.now(timezone.utc))
        self.ruta_acceso = os.path.join(datos, "acceso.bin")
        self.ruta_avisados = os.path.join(datos, "avisados.json")
        self.ruta_cache = os.path.join(datos, "panel_cache.json")
        self.cola = Cola(os.path.join(datos, "pendientes.json"))
        self._cliente = None
        self._no_molestar_hasta = 0.0
        self._candado = threading.Lock()  # un ciclo a la vez

    # ------------------------------------------------------------------ acceso
    def _cargar_cliente(self):
        if self.config.get("sin_acceso"):  # servidor local: sin usuario ni contraseña
            return api.Cliente(self.config["url"], timeout=self.config["timeout_segundos"])
        credenciales = acceso.cargar(self.ruta_acceso)
        if not credenciales:
            return None
        usuario, clave = credenciales
        self.registro.ocultar(usuario, clave)
        return api.Cliente(self.config["url"], usuario, clave, self.config["timeout_segundos"])

    def _obtener_cliente(self, cid, entrada, pedir):
        if self._cliente is None:
            self._cliente = self._cargar_cliente()
        if self._cliente is not None and not pedir:
            return self._cliente
        if not pedir:
            return None
        if self.pedir_acceso is None or time.time() < self._no_molestar_hasta:
            return None
        self.registro.evento("acceso_pedido", ciclo=cid, entrada=entrada)
        if self.pedir_acceso():
            self._cliente = self._cargar_cliente()
            if self._cliente is not None:
                self.registro.evento("acceso_ok", ciclo=cid, entrada=entrada)
                return self._cliente
        self._cliente = None
        self._no_molestar_hasta = time.time() + 3600  # si cancela, no se le insiste en una hora
        return None

    def _con_acceso(self, cid, entrada, trabajo):
        """Ejecuta `trabajo(cliente)`. Sin credenciales, o con un 401, pide el acceso y reintenta una vez."""
        cliente = self._obtener_cliente(cid, entrada, pedir=False) or self._obtener_cliente(cid, entrada, pedir=True)
        if cliente is None:
            return None
        try:
            return trabajo(cliente)
        except api.ErrorAcceso:
            if self.config.get("sin_acceso"):
                raise  # el servidor local no pide credenciales: no hay nada que pedir
            self._cliente = None
            cliente = self._obtener_cliente(cid, entrada, pedir=True)
            if cliente is None:
                return None
            return trabajo(cliente)  # un segundo 401 sube hasta quien llama

    # ------------------------------------------------------------------ panel y avisos
    def _leer_panel(self, cliente, cid, entrada):
        try:
            estado, panel, ms = cliente.panel()
        except api.ErrorApi as e:
            self.registro.evento("panel_error", "error", entrada, cid, estado=e.estado, ms=e.ms, motivo=e.motivo)
            raise
        if not isinstance(panel, dict) or not isinstance(panel.get("eventos"), list):
            self.registro.evento("panel_error", "error", entrada, cid, estado=estado, ms=ms,
                                 motivo="formato inesperado")
            raise api.ErrorHTTP("formato inesperado", estado, ms)
        self.registro.evento("panel_ok", entrada=entrada, ciclo=cid, estado=estado, ms=ms,
                             eventos=len(panel["eventos"]))
        self._guardar_json(self.ruta_cache, {"guardado": int(time.time()), "panel": panel})
        return panel

    def _panel_guardado(self):
        datos = self._leer_json(self.ruta_cache, {})
        panel = datos.get("panel") if isinstance(datos, dict) else None
        return panel if isinstance(panel, dict) else None

    def ciclo(self, entrada="programado"):
        """Un ciclo completo: vaciar cola, leer panel (o el guardado) y avisar. Devuelve un resumen."""
        with self._candado:
            cid = uuid.uuid4().hex[:8]

            def trabajo(cliente):
                self._vaciar_cola(cliente, cid, entrada)
                return self._leer_panel(cliente, cid, entrada)

            try:
                panel = self._con_acceso(cid, entrada, trabajo)
            except api.ErrorApi:
                panel = None  # ya registrado en panel_error
            desde_cache = panel is None
            if desde_cache:
                panel = self._panel_guardado()
            enviados = self._avisar(panel, cid, entrada) if panel else 0
            return {"ciclo": cid, "panel_ok": not desde_cache, "avisos": enviados}

    def _avisar(self, panel, cid, entrada):
        guardados = self._leer_json(self.ruta_avisados, {})
        guardados = guardados if isinstance(guardados, dict) else {}
        ahora = self.ahora()
        a_enviar, nuevo = avisos.calcular(panel.get("eventos", []), guardados, ahora,
                                          self.config["avisos_horas_antes"])
        for aviso in a_enviar:
            titulo, texto = avisos.texto_aviso(aviso, ahora)
            if self.notificar:
                try:
                    self.notificar(titulo, texto)
                except Exception as e:  # noqa: BLE001 - un fallo al notificar no para el ciclo
                    self.registro.evento("aviso_error", "error", entrada, cid, motivo=type(e).__name__)
            self.registro.evento("aviso_enviado", entrada=entrada, ciclo=cid, clave=aviso["clave"],
                                 horas=aviso["umbral"], silencioso=self.notificar is None)
        if nuevo != guardados:
            self._guardar_json(self.ruta_avisados, nuevo)
        return len(a_enviar)

    # ------------------------------------------------------------------ apuntes
    def _enviar_uno(self, cliente, apunte):
        """Envía un apunte. ValueError si el servidor lo rechaza por inválido (4xx)."""
        try:
            _estado, respuesta, _ms = cliente.crear_manual(apunte)
        except api.ErrorHTTP as e:
            if e.estado is not None and 400 <= e.estado < 500:
                raise ValueError(e.motivo) from None
            raise
        return respuesta.get("id") if isinstance(respuesta, dict) else None

    def _vaciar_cola(self, cliente, cid, entrada):
        if not self.cola.listar():
            return
        try:
            enviados, rechazados, quedan = self.cola.vaciar(lambda apunte: self._enviar_uno(cliente, apunte))
        except api.ErrorAcceso:
            raise
        except api.ErrorApi:
            return  # sin conexión o el servidor falla: se reintenta en el siguiente ciclo
        self.registro.evento("cola_vaciada", entrada=entrada, ciclo=cid, enviados=enviados,
                             rechazados=rechazados, quedan=quedan)

    def apuntar(self, apunte, entrada="manual"):
        """Envía un apunte o, si no se puede, lo deja en cola.

        Devuelve (resultado, mensaje): resultado = 'enviado' | 'en_cola' | 'rechazado'.
        """
        cid = uuid.uuid4().hex[:8]
        with self._candado:
            cliente = self._obtener_cliente(cid, entrada, pedir=False)
            sin_acceso = cliente is None
            if cliente is not None:
                try:
                    id_ = self._enviar_uno(cliente, apunte)
                    self.registro.evento("apunte_enviado", entrada=entrada, ciclo=cid, id=id_)
                    return "enviado", "Apuntado en Estudio DAM."
                except ValueError as e:
                    self.registro.evento("apunte_rechazado", "aviso", entrada, cid, motivo=str(e)[:200])
                    return "rechazado", f"El servidor no lo acepta: {e}"
                except api.ErrorAcceso:
                    self._cliente = None
                    sin_acceso = not self.config.get("sin_acceso")
                    if not sin_acceso:
                        self.registro.evento("apunte_error", "aviso", entrada, cid, motivo="401 en servidor local")
                except api.ErrorApi:
                    pass  # sin conexión o servidor caído: a la cola
            pendientes = self.cola.anadir(apunte, entrada)
            self.registro.evento("apunte_en_cola", entrada=entrada, ciclo=cid, pendientes=pendientes)
            if sin_acceso:
                return "en_cola", "Guardado. Se enviará cuando haya acceso a Estudio DAM."
            return "en_cola", "Sin conexión con el servidor: guardado, se enviará cuando vuelva."

    # ------------------------------------------------------------------ ficheros
    @staticmethod
    def _leer_json(ruta, defecto):
        try:
            with open(ruta, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return defecto

    @staticmethod
    def _guardar_json(ruta, datos):
        try:
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            temporal = ruta + ".tmp"
            with open(temporal, "w", encoding="utf-8") as f:
                json.dump(datos, f, ensure_ascii=False)
            os.replace(temporal, ruta)
        except OSError:
            pass
