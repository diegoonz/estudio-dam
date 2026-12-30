"""Hoy: el resumen agregado (/api/hoy) del panel de inicio."""
import sqlite3
import time
import unittest
from datetime import date, datetime
from unittest import mock

from estudio import config, hoy, panel

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

AHORA = int(datetime(2026, 12, 9, 12, 0).timestamp())


def apuntar(titulo, tipo, fecha, modulo="PSP", hecho=0):
    return panel.crear_manual(config.DB, {"titulo": titulo, "tipo": tipo, "fecha": fecha, "modulo": modulo, "hecho": hecho})


class PruebaResumen(Base):
    def test_estructura_con_la_bd_vacia(self):
        r = hoy.resumen(AHORA, date(2026, 12, 9))
        self.assertEqual(r["errores"], {})
        self.assertEqual(r["examenes"], [])
        self.assertEqual(r["tareas"], [])
        self.assertEqual(r["tareas_resto"], 0)
        self.assertNotIn("cuadernos", r)  # v3: sin cuadernos ni gasto de IA
        self.assertNotIn("uso", r)

    def test_cuenta_atras_de_la_recuperacion(self):
        self.assertEqual(hoy.resumen(AHORA, date(2026, 12, 9))["recuperacion"], {"fecha": "2027-06-01", "dias": 174})
        self.assertEqual(hoy.resumen(AHORA, date(2027, 6, 1))["recuperacion"]["dias"], 0)
        self.assertEqual(hoy.resumen(AHORA, date(2027, 7, 1))["recuperacion"]["dias"], 0)  # nunca negativo

    def test_examenes_futuros_ordenados_y_sin_pasados(self):
        apuntar("Examen viejo", "examen", "2026-11-01")
        apuntar("Examen lejano", "examen", "2027-01-20", "SGE")
        apuntar("Examen cercano", "examen", "2026-12-14T09:00", "AD")
        apuntar("Entrega que no es examen", "entrega", "2026-12-12")
        r = hoy.resumen(AHORA)
        self.assertEqual([e["titulo"] for e in r["examenes"]], ["Examen cercano", "Examen lejano"])

    def test_tareas_vencidas_pendientes_y_hechas(self):
        apuntar("Vencida 1", "entrega", "2026-12-01")
        apuntar("Vencida 2", "entrega", "2026-12-05")
        apuntar("Vencida 3", "tarea", "2026-12-08")
        apuntar("Hecha", "entrega", "2026-12-10", hecho=1)
        for i in range(1, 6):
            apuntar(f"Pendiente {i}", "tarea", f"2026-12-{10 + i}")
        r = hoy.resumen(AHORA)
        titulos = [t["titulo"] for t in r["tareas"]]
        self.assertEqual(len(titulos), 5)
        # primero las dos vencidas más recientes, después las pendientes por fecha
        self.assertEqual(titulos, ["Vencida 3", "Vencida 2", "Pendiente 1", "Pendiente 2", "Pendiente 3"])
        self.assertNotIn("Hecha", titulos)
        self.assertEqual(r["tareas_resto"], 3)  # Vencida 1, Pendiente 4 y 5

    def test_tareas_completa_con_vencidas_si_faltan_pendientes(self):
        for i in range(1, 5):
            apuntar(f"Vencida {i}", "entrega", f"2026-12-0{i}")
        titulos = [t["titulo"] for t in hoy.resumen(AHORA)["tareas"]]
        self.assertEqual(titulos, ["Vencida 4", "Vencida 3", "Vencida 2", "Vencida 1"])

    def test_ejercicio_de_clase_cuenta_como_tarea(self):
        apuntar("Ejercicios de hilos", "ejercicio", "2026-12-11")
        self.assertEqual([t["titulo"] for t in hoy.resumen(AHORA)["tareas"]], ["Ejercicios de hilos"])

    def test_un_bloque_roto_no_tira_el_resto(self):
        apuntar("Examen cercano", "examen", "2026-12-14T09:00")
        with mock.patch.object(panel, "datos_tareas", side_effect=sqlite3.OperationalError("boom")):
            r = hoy.resumen(AHORA)
        self.assertIn("tareas", r["errores"])
        self.assertIsNone(r["tareas"])
        self.assertEqual(r["tareas_resto"], 0)
        self.assertEqual(len(r["examenes"]), 1)
        self.assertNotIn("boom", str(r["errores"]))  # no se filtran detalles internos
        self.assertTrue(any(e["evento"] == "hoy_bloque_error" for e in self.eventos()))


class PruebaHttp(Base):
    def test_get_hoy(self):
        apuntar("Examen cercano", "examen", time.strftime("%Y-%m-%d", time.localtime(time.time() + 3 * 86400)))
        codigo, r, _ = self.pedir("GET", "/api/hoy")
        self.assertEqual(codigo, 200)
        for clave in ("ahora", "recuperacion", "examenes", "tareas", "tareas_resto", "errores"):
            self.assertIn(clave, r)
        self.assertEqual(len(r["examenes"]), 1)
        self.assertEqual(r["errores"], {})

    def test_post_no_permitido(self):
        self.assertEqual(self.pedir("POST", "/api/hoy", {})[0], 405)

    def test_no_llama_a_la_red(self):
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("sin red")):
            self.assertEqual(self.pedir("GET", "/api/hoy")[0], 200)


if __name__ == "__main__":
    unittest.main()
