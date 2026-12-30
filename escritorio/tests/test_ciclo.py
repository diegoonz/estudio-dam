"""Ciclo completo contra un servidor HTTP falso local con basic auth (incluido un 401 y una caída)."""

import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import ayudas
from nucleo import acceso, config as ajustes
from nucleo.registro import Registro
from nucleo.servicio import Servicio

AHORA = datetime.now(timezone.utc)


def evento_en(horas, clave="manual:1", **extra):
    base = {"clave": clave, "titulo": "Entrega de AD", "modulo": "AD", "tipo": "entrega",
            "fecha": (AHORA + timedelta(hours=horas)).isoformat(timespec="seconds"), "hecho": False,
            "manual": True}
    base.update(extra)
    return base


@unittest.skipUnless(os.name == "nt", "el acceso usa DPAPI de Windows")
class PruebasCiclo(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.datos = os.path.join(self.carpeta.name, "datos")
        self.ruta_log = os.path.join(self.datos, "estudio-escritorio.log")
        self.notificaciones = []
        self.peticiones_acceso = 0

    def tearDown(self):
        self.carpeta.cleanup()

    def servicio(self, servidor, pedir_acceso=None, con_acceso=True):
        config = ajustes.cargar(self.carpeta.name, servidor.url)
        config["timeout_segundos"] = 3
        if con_acceso:
            acceso.guardar(os.path.join(self.datos, "acceso.bin"), ayudas.USUARIO, ayudas.CLAVE)
        registro = Registro(self.ruta_log)
        return Servicio(config, self.datos, registro, lambda t, x: self.notificaciones.append((t, x)),
                        pedir_acceso)

    def log(self):
        with open(self.ruta_log, encoding="utf-8") as f:
            return [json.loads(x) for x in f]

    def eventos_log(self):
        return [x["evento"] for x in self.log()]

    # --- ciclo normal ---
    def test_ciclo_ok_avisa_una_sola_vez(self):
        with ayudas.ServidorFalso() as srv:
            srv.panel = {"eventos": [evento_en(1.5)], "avisos": [], "ahora": ""}
            s = self.servicio(srv)
            r1 = s.ciclo("arranque")
            r2 = s.ciclo("programado")
        self.assertTrue(r1["panel_ok"])
        self.assertEqual((r1["avisos"], r2["avisos"]), (1, 0))
        self.assertEqual(len(self.notificaciones), 1)
        self.assertEqual(self.notificaciones[0][0], "Entrega de AD")
        lineas = self.log()
        ok = [x for x in lineas if x["evento"] == "panel_ok"]
        self.assertEqual(len(ok), 2)
        self.assertEqual((ok[0]["estado"], ok[0]["entrada"]), (200, "arranque"))
        self.assertIn("ms", ok[0])
        self.assertEqual(ok[1]["entrada"], "programado")
        aviso = [x for x in lineas if x["evento"] == "aviso_enviado"]
        self.assertEqual((len(aviso), aviso[0]["horas"]), (1, 2))
        self.assertTrue(os.path.exists(os.path.join(self.datos, "panel_cache.json")))
        self.assertTrue(os.path.exists(os.path.join(self.datos, "avisados.json")))

    def test_el_aviso_no_se_repite_tras_reiniciar_la_app(self):
        with ayudas.ServidorFalso() as srv:
            srv.panel = {"eventos": [evento_en(1.5)], "avisos": [], "ahora": ""}
            self.servicio(srv).ciclo("arranque")
            self.servicio(srv).ciclo("arranque")  # otra instancia de Servicio = app reiniciada
        self.assertEqual(len(self.notificaciones), 1)

    def test_lo_hecho_y_lo_lejano_no_avisan(self):
        with ayudas.ServidorFalso() as srv:
            srv.panel = {"eventos": [evento_en(1, hecho=True), evento_en(100, clave="manual:2")],
                         "avisos": [], "ahora": ""}
            self.servicio(srv).ciclo("programado")
        self.assertEqual(self.notificaciones, [])

    # --- 401 ---
    def test_401_pide_acceso_y_reintenta(self):
        with ayudas.ServidorFalso() as srv:
            srv.panel = {"eventos": [evento_en(1.5)], "avisos": [], "ahora": ""}

            def pedir():
                self.peticiones_acceso += 1
                acceso.guardar(os.path.join(self.datos, "acceso.bin"), ayudas.USUARIO, ayudas.CLAVE)
                return True

            s = self.servicio(srv, pedir, con_acceso=False)
            acceso.guardar(os.path.join(self.datos, "acceso.bin"), "diego", "clave-vieja-equivocada")
            r = s.ciclo("programado")
        self.assertEqual(self.peticiones_acceso, 1)
        self.assertTrue(r["panel_ok"])
        eventos = self.eventos_log()
        for esperado in ("panel_error", "acceso_pedido", "acceso_ok", "panel_ok"):
            self.assertIn(esperado, eventos)
        error = next(x for x in self.log() if x["evento"] == "panel_error")
        self.assertEqual(error["estado"], 401)
        self.assertEqual(len(self.notificaciones), 1)

    def test_primera_vez_sin_credenciales_pide_acceso(self):
        with ayudas.ServidorFalso() as srv:
            def pedir():
                acceso.guardar(os.path.join(self.datos, "acceso.bin"), ayudas.USUARIO, ayudas.CLAVE)
                return True

            r = self.servicio(srv, pedir, con_acceso=False).ciclo("arranque")
        self.assertTrue(r["panel_ok"])
        self.assertEqual(self.eventos_log()[:2], ["acceso_pedido", "acceso_ok"])

    def test_si_cancela_el_acceso_no_se_le_insiste(self):
        with ayudas.ServidorFalso() as srv:
            def pedir():
                self.peticiones_acceso += 1
                return False

            s = self.servicio(srv, pedir, con_acceso=False)
            r1 = s.ciclo("arranque")
            s.ciclo("programado")
        self.assertFalse(r1["panel_ok"])
        self.assertEqual(self.peticiones_acceso, 1)

    # --- sin conexión ---
    def test_servidor_caido_usa_el_panel_guardado(self):
        with ayudas.ServidorFalso() as srv:
            srv.panel = {"eventos": [evento_en(30)], "avisos": [], "ahora": ""}
            s = self.servicio(srv)
            s.ciclo("arranque")           # guarda el panel (aún no toca avisar)
            self.assertEqual(self.notificaciones, [])
            # el tiempo pasa: ahora faltan 1.5 h, pero el servidor está caído
            s.ahora = lambda: AHORA + timedelta(hours=28.5)
            srv.caido = True
            r = s.ciclo("programado")
        self.assertFalse(r["panel_ok"])
        self.assertEqual(r["avisos"], 1)
        error = next(x for x in self.log() if x["evento"] == "panel_error")
        self.assertEqual(error["estado"], 503)
        self.assertIn("ms", error)

    def test_sin_servidor_ni_cache_no_falla(self):
        with ayudas.ServidorFalso() as srv:
            s = self.servicio(srv)
        r = s.ciclo("arranque")  # el servidor ya está parado
        self.assertFalse(r["panel_ok"])
        error = next(x for x in self.log() if x["evento"] == "panel_error")
        self.assertIsNone(error["estado"])

    # --- apuntes ---
    def test_apuntar_con_conexion_envia_con_la_cabecera(self):
        with ayudas.ServidorFalso() as srv:
            s = self.servicio(srv)
            resultado, _ = s.apuntar({"titulo": "Práctica", "modulo": "AD", "tipo": "tarea"}, "apagado")
        self.assertEqual(resultado, "enviado")
        self.assertEqual(srv.manuales[0][0]["titulo"], "Práctica")
        self.assertEqual(srv.manuales[0][1], "escritorio")
        enviado = next(x for x in self.log() if x["evento"] == "apunte_enviado")
        self.assertEqual(enviado["entrada"], "apagado")

    def test_apuntar_sin_conexion_va_a_la_cola_y_se_envia_al_volver(self):
        with ayudas.ServidorFalso() as srv:
            s = self.servicio(srv)
            srv.caido = True
            resultado, mensaje = s.apuntar({"titulo": "Sin red", "modulo": "DI", "tipo": "apunte"})
            self.assertEqual(resultado, "en_cola")
            self.assertIn("Sin conexión", mensaje)
            self.assertEqual(len(s.cola.listar()), 1)
            self.assertEqual(srv.manuales, [])
            srv.caido = False
            s.ciclo("programado")
        self.assertEqual([m[0]["titulo"] for m in srv.manuales], ["Sin red"])
        self.assertEqual(s.cola.listar(), [])
        vaciada = next(x for x in self.log() if x["evento"] == "cola_vaciada")
        self.assertEqual(vaciada["enviados"], 1)
        self.assertIn("apunte_en_cola", self.eventos_log())

    def test_apunte_rechazado_no_bloquea_la_cola(self):
        with ayudas.ServidorFalso() as srv:
            s = self.servicio(srv)
            srv.caido = True
            s.apuntar({"titulo": "Raro", "modulo": "AD", "tipo": "tarea"})
            srv.caido = False
            srv.rechazar_manual = "tipo no válido"
            s.ciclo("programado")
            resultado, mensaje = s.apuntar({"titulo": "Otro", "modulo": "AD", "tipo": "tarea"})
        self.assertEqual(s.cola.listar(), [])  # el primero se apartó en rechazados
        self.assertTrue(os.path.exists(s.cola.ruta_rechazados))
        self.assertEqual(resultado, "rechazado")
        self.assertIn("tipo no válido", mensaje)

    def test_apuntar_sin_acceso_lo_guarda(self):
        with ayudas.ServidorFalso() as srv:
            s = self.servicio(srv, con_acceso=False)
            resultado, mensaje = s.apuntar({"titulo": "x", "modulo": "AD", "tipo": "tarea"})
        self.assertEqual(resultado, "en_cola")
        self.assertIn("acceso", mensaje)

    # --- log ---
    def test_el_log_no_contiene_la_contrasena_ni_el_usuario(self):
        with ayudas.ServidorFalso() as srv:
            srv.panel = {"eventos": [evento_en(1.5)], "avisos": [], "ahora": ""}
            s = self.servicio(srv)
            s.ciclo("arranque")
            srv.usuario = "otro"  # fuerza un 401 con las credenciales guardadas
            s.ciclo("programado")
        with open(self.ruta_log, encoding="utf-8") as f:
            texto = f.read()
        self.assertIn("panel_error", texto)
        self.assertNotIn(ayudas.CLAVE, texto)
        self.assertNotIn("Authorization", texto)
        self.assertNotIn("Basic ", texto)


if __name__ == "__main__":
    unittest.main()
