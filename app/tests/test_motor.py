"""Motor de Retos integrado (/api/motor/*): importación del progreso, un solo escritor, mismas respuestas que
Reto Diario y sin IA. Usa la carpeta falsa de test_retos.Datos; la corrección con Java solo se prueba si hay
un JDK en el PC."""
import json
import os
import unittest
from datetime import datetime
from unittest import mock

from estudio import config, motor
from estudio.retodiario import java_runner

try:
    from base_http import Base
    from test_retos import Datos, estado_base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base
    from tests.test_retos import Datos, estado_base

CABECERA = {"X-Reto-Diario": "1"}


class PruebaMotor(Base):
    def setUp(self):
        super().setUp()
        estado = estado_base(datetime.now())
        for act in estado["activaciones"]:  # el estado real de Reto Diario guarda «modo» en cada ejercicio
            for e in act["ejercicios"]:
                e.setdefault("modo", "tests" if e["completado"] else None)
        self.d = Datos(self.tmp.name, estado)
        self.datos = os.path.join(self.tmp.name, "retos")
        self.p = [mock.patch.object(config, "RETOS_DIR", self.d.base),
                  mock.patch.object(config, "RETOS_DATOS", self.datos)]
        for p in self.p:
            p.start()
        motor.olvidar()

    def tearDown(self):
        motor.olvidar()
        for p in self.p:
            p.stop()
        super().tearDown()

    def get(self, ruta):
        return self.pedir("GET", "/api/motor/" + ruta)

    def post(self, ruta, cuerpo):
        return self.pedir("POST", "/api/motor/" + ruta, cuerpo, CABECERA)

    def test_importa_el_progreso_una_vez_y_no_toca_el_origen(self):
        antes = self.d.firmas()
        codigo, r, _ = self.get("resumen")
        self.assertEqual(codigo, 200, r)
        self.assertEqual(r["xp"], 200)
        for nombre in ("estado.json", "config.json", "importado.json"):
            self.assertTrue(os.path.isfile(os.path.join(self.datos, nombre)), nombre)
        with open(os.path.join(self.datos, "config.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        self.assertNotIn("puerto", cfg)
        self.assertFalse(cfg["sincronizar_git"])
        self.assertEqual(cfg["curso_activo"], "java-x")
        # ninguna escritura en Reto Diario, ni ahora ni al completar
        self.post("completar", {"curso": "java-x", "id": "t1-2", "modo": "manual"})
        self.assertEqual(self.d.firmas(), antes)
        # una segunda importación no pisa el progreso propio
        with open(os.path.join(self.datos, "estado.json"), encoding="utf-8") as f:
            propio = json.load(f)
        self.d.poner_estado({"xp": 99999})
        motor.olvidar()
        self.assertEqual(self.get("resumen")[1]["xp"], propio["xp"])

    def test_completar_suma_xp_en_el_estado_propio(self):
        xp0 = self.get("resumen")[1]["xp"]
        codigo, r, _ = self.post("completar", {"curso": "java-x", "id": "t1-2", "modo": "manual"})
        self.assertEqual(codigo, 200, r)
        self.assertGreater(self.get("resumen")[1]["xp"], xp0)
        with open(os.path.join(self.datos, "estado.json"), encoding="utf-8") as f:
            self.assertIn("java-x/t1-2", json.load(f)["progreso"])

    def test_lectura_cursos_ejercicio_y_calendario(self):
        self.assertEqual(self.get("cursos")[0], 200)
        c, e, _ = self.get("ejercicio?curso=java-x&id=t1")
        self.assertEqual(c, 200)
        self.assertIn("enunciado", json.dumps(e))
        self.assertNotIn("secreto del corrector", json.dumps(e))  # el arnés no sale
        self.assertEqual(self.get("ejercicio?curso=java-x&id=nada")[0], 404)
        hoy = datetime.now()
        self.assertEqual(self.get(f"calendario?anio={hoy.year}&mes={hoy.month}")[0], 200)
        self.assertEqual(self.get("calendario?anio=x&mes=1")[0], 400)

    def test_sin_ia(self):
        self.assertEqual(self.post("preguntar", {"curso": "java-x", "id": "t1", "pregunta": "¿?"})[0], 410)
        r = self.get("tutor")[1]
        self.assertFalse(r["configurado"])
        self.assertEqual(self.get("tutor-historial")[1], {"mensajes": []})
        self.assertFalse(self.get("ping")[1]["profe"])

    def test_sin_carpeta_de_retos_avisa(self):
        with mock.patch.object(config, "RETOS_DIR", os.path.join(self.tmp.name, "no_existe")):
            motor.olvidar()
            codigo, r, _ = self.get("resumen")
            self.assertEqual(codigo, 503)
            self.assertIn("No encuentro Reto Diario", r["error"])
            self.assertFalse(self.get("ping")[1]["retos"])

    def test_post_con_origen_ajeno_es_403(self):
        codigo = self.pedir("POST", "/api/motor/completar", {"curso": "java-x", "id": "t1"},
                            {"Origin": "https://malo.example"})[0]
        self.assertEqual(codigo, 403)

    def test_tick_no_abre_reto_sin_actividad(self):
        with mock.patch.object(config, "RETOS_MOTOR", True):
            motor._estado["actividad"] = None
            self.assertGreater(motor._segundos_inactivo(), 10 ** 6)
            motor.marcar_actividad()
            self.assertLess(motor._segundos_inactivo(), 5)

    def test_jdk_ausente_da_mensaje_claro(self):
        with mock.patch.object(java_runner, "buscar_jdk", return_value=None):
            motor._jdk["info"] = None
            with mock.patch("estudio.retodiario.motor.java_runner.buscar_jdk", return_value=None):
                info = motor.jdk_info()
        self.assertFalse(info["ok"])
        self.assertIn("JDK", info["mensaje"])
        self.assertEqual(self.get("ping")[1]["jdk"]["ok"], False)
        r = self.post("comprobar", {"curso": "java-x", "id": "t1", "codigo": "class X {}"})[1]
        self.assertFalse(r.get("ok"))

    def test_comprobar_sin_jdk_explica_que_hacer(self):
        # Revisión v3: antes decía «config.json → java_home» sin aclarar cuál (podía tocarse el de Reto Diario).
        motor.olvidar()
        with mock.patch("estudio.retodiario.motor.java_runner.buscar_jdk", return_value=None):
            r = self.post("comprobar", {"curso": "java-x", "id": "t1", "codigo": "class X {}"})[1]
        self.assertEqual((r.get("ok"), r.get("fase")), (False, "jdk"), r)
        self.assertIn("Temurin", r["mensaje"])
        self.assertIn("datos\\retos\\config.json de Estudio DAM", r["mensaje"])

    @unittest.skipUnless(java_runner.buscar_jdk(""), "No hay JDK en este PC")
    def test_comprobar_con_java_real(self):
        # t2 (sin arnés): el arnés falso de t1 no tiene main, igual que en las pruebas de Reto Diario
        bien = ("import java.util.Scanner;\npublic class Suma { public static void main(String[] a) {"
                " Scanner t = new Scanner(System.in); int s = 0, n;"
                " while ((n = t.nextInt()) != 0) s += n; System.out.println(\"Suma: \" + s); } }")
        c, r, _ = self.post("comprobar", {"curso": "java-x", "id": "t2", "codigo": bien})
        self.assertEqual(c, 200, r)
        self.assertTrue(r["ok"], r)
        c, r, _ = self.post("comprobar", {"curso": "java-x", "id": "t2", "codigo": "public class Suma { int x = ; }"})
        self.assertEqual((c, r["ok"], r["fase"]), (200, False, "compilacion"))


if __name__ == "__main__":
    unittest.main()
