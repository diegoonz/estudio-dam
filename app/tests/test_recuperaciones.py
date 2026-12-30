"""Recuperaciones: espejo de solo lectura de Reto Diario (estudio/recuperaciones.py, rutas /api/recup).
Contrato: rediseno_css/CONTRATO_MODULOS.md §11."""
import importlib.util
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from estudio import recuperaciones, retos_motor

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

MOTOR_REAL = r"D:\ModulosDAM\RetosProgramacion\nucleo\recuperaciones.py"

ASIG_AD = {
    "nombre": "Acceso a Datos", "descripcion": "Ficheros y JDBC", "icono": "AD", "color": "lavanda", "orden": 1,
    "enlace_curso": "java-curso",
    "temas": [
        {"id": "t1", "titulo": "Ficheros", "resumen": "| A | B |\n|---|---|\n| `x` | y |",
         "ejercicios": [
             {"id": "e1", "tipo": "test", "enunciado": "¿?", "opciones": ["a", "b"], "correcta": 1, "explicacion": "b"},
             {"id": "e2", "tipo": "rellenar", "enunciado": "Completa", "codigo": "br.___();", "huecos": ["close"]},
         ]},
        {"id": "t2", "titulo": "JDBC", "resumen": "texto", "ejercicios": [
            {"id": "e1", "tipo": "test", "enunciado": "¿?", "opciones": ["a", "b"], "correcta": 0}]},
    ],
}
ASIG_DI = {"nombre": "Desarrollo de Interfaces", "icono": "DI", "orden": 2, "temas": [
    {"id": "t1", "titulo": "WPF", "resumen": "r", "ejercicios": []}]}
CASOS_AD = {"casos": [
    {"id": "c1", "titulo": "Gimnasio", "tiempo": "90 min", "enunciado": "## Enunciado", "pasos": [{"titulo": "P1", "texto": "t"}], "solucion": "```java\nx\n```"},
    {"id": "c2", "titulo": "Tienda", "enunciado": "e", "pasos": [], "solucion": "s"},
    {"titulo": "sin id"},
]}
ESTADO = {
    "progreso": {"acceso-datos": {"t1/e1": {"ok": True, "intentos": 2}, "t1/e2": {"ok": False, "intentos": 1}, "t2/e1": {"ok": True}}},
    "fechas": {"acceso-datos": "2027-01-20"},
    "casos": {"acceso-datos": {"c1": "2026-12-09T10:00:00"}},
}


def escribir(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(datos if isinstance(datos, str) else json.dumps(datos, ensure_ascii=False))


class Datos:
    """Carpeta falsa de Reto Diario con recuperaciones/ y datos/recuperaciones.json."""

    def __init__(self, raiz, contenido=True, progreso=True):
        self.base = os.path.join(raiz, "RetosProgramacion")
        os.makedirs(self.base, exist_ok=True)
        if contenido:
            escribir(os.path.join(self.base, "recuperaciones", "acceso-datos", "asignatura.json"), ASIG_AD)
            escribir(os.path.join(self.base, "recuperaciones", "acceso-datos", "casos.json"), CASOS_AD)
            escribir(os.path.join(self.base, "recuperaciones", "desarrollo-interfaces", "asignatura.json"), ASIG_DI)
            escribir(os.path.join(self.base, "recuperaciones", "rota", "asignatura.json"), "{no es json")
            os.makedirs(os.path.join(self.base, "recuperaciones", "vacia"), exist_ok=True)
        if progreso:
            escribir(os.path.join(self.base, "datos", "recuperaciones.json"), ESTADO)


class PruebaLectura(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Datos(self.tmp.name)
        self.p = mock.patch.object(recuperaciones, "CARPETA", self.d.base)
        self.p.start()
        recuperaciones.olvidar_cache()

    def tearDown(self):
        self.p.stop()
        recuperaciones.olvidar_cache()
        self.tmp.cleanup()

    def test_lista_con_progreso_fecha_y_casos(self):
        r = recuperaciones.lista()
        self.assertEqual([a["id"] for a in r["asignaturas"]], ["acceso-datos", "desarrollo-interfaces"])  # rota y vacía fuera
        ad = r["asignaturas"][0]
        self.assertEqual((ad["temas"], ad["hechos"], ad["total"], ad["casos"], ad["fecha"]), (2, 2, 3, 2, "2027-01-20"))
        self.assertEqual(r["asignaturas"][1]["fecha"], "")
        self.assertTrue(r["espejo"]["disponible"])
        self.assertTrue(r["espejo"]["progreso"])
        self.assertTrue(r["espejo"]["actualizado"])

    def test_detalle_marca_ejercicios_y_casos(self):
        a = recuperaciones.detalle("acceso-datos")
        t1 = a["temas"][0]
        self.assertEqual([e["hecho"] for e in t1["ejercicios"]], [True, False])
        self.assertEqual((t1["hechos"], t1["total"]), (1, 2))
        self.assertEqual([c["hecho"] for c in a["casos"]], [True, False])  # el caso sin id se descarta
        self.assertEqual(a["enlace_curso"], "java-curso")
        self.assertEqual(t1["ejercicios"][0]["correcta"], 1)  # mismo contenido que el motor
        self.assertIsNone(recuperaciones.detalle("no-existe"))

    def test_nunca_sale_del_directorio(self):
        escribir(os.path.join(self.d.base, "asignatura.json"), ASIG_DI)  # «..» apuntaría aquí
        for malo in ("..", ".", "../recuperaciones", "acceso-datos/../desarrollo-interfaces"):
            self.assertIsNone(recuperaciones.detalle(malo), malo)

    def test_sin_progreso(self):
        os.remove(os.path.join(self.d.base, "datos", "recuperaciones.json"))
        r = recuperaciones.lista()
        self.assertEqual(r["asignaturas"][0]["hechos"], 0)
        self.assertEqual(r["espejo"], {"disponible": True, "progreso": False, "actualizado": None})

    def test_progreso_con_tipos_raros_no_rompe(self):
        escribir(os.path.join(self.d.base, "datos", "recuperaciones.json"),
                 {"progreso": {"acceso-datos": ["x"]}, "fechas": {"acceso-datos": 5}, "casos": "no"})
        r = recuperaciones.lista()
        self.assertEqual((r["asignaturas"][0]["hechos"], r["asignaturas"][0]["fecha"]), (0, ""))
        self.assertEqual([c["hecho"] for c in recuperaciones.detalle("acceso-datos")["casos"]], [False, False])

    def test_fichero_demasiado_grande_se_ignora(self):
        tope = len(json.dumps(ASIG_DI, ensure_ascii=False).encode("utf-8")) + 10  # cabe DI, no AD
        with mock.patch.object(recuperaciones, "MAX_ASIGNATURA", tope):
            recuperaciones.olvidar_cache()
            self.assertEqual([a["id"] for a in recuperaciones.lista()["asignaturas"]], ["desarrollo-interfaces"])

    def test_cache_se_renueva_al_cambiar_el_fichero(self):
        self.assertEqual(recuperaciones.lista()["asignaturas"][0]["hechos"], 2)
        ruta = os.path.join(self.d.base, "datos", "recuperaciones.json")
        escribir(ruta, {"progreso": {}})
        os.utime(ruta, (time.time() + 5, time.time() + 5))
        self.assertEqual(recuperaciones.lista()["asignaturas"][0]["hechos"], 0)

    def test_sin_carpeta_responde_vacio(self):
        with mock.patch.object(recuperaciones, "CARPETA", os.path.join(self.tmp.name, "nada")):
            r = recuperaciones.lista()
        self.assertEqual(r["asignaturas"], [])
        self.assertFalse(r["espejo"]["disponible"])

    def test_carpeta_por_defecto_es_la_de_retos(self):
        with mock.patch.object(recuperaciones, "CARPETA", None), mock.patch.object(retos_motor, "CARPETA", self.d.base):
            self.assertEqual(len(recuperaciones.lista()["asignaturas"]), 2)

    @unittest.skipUnless(os.path.isfile(MOTOR_REAL), "Reto Diario no está en este PC")
    def test_mismas_respuestas_que_el_motor(self):
        """Paridad con nucleo/recuperaciones.py (se lee como fichero, solo en la prueba; el servidor no lo importa)."""
        spec = importlib.util.spec_from_file_location("recup_motor_prueba", MOTOR_REAL)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        motor = mod.Recuperaciones(self.d.base)
        propio = recuperaciones.lista()
        propio.pop("espejo")
        self.assertEqual(propio, motor.lista())
        for asig in ("acceso-datos", "desarrollo-interfaces"):
            d = recuperaciones.detalle(asig)
            d.pop("espejo")
            self.assertEqual(d, motor.detalle(asig), asig)


class PruebaHttp(Base):
    def setUp(self):
        super().setUp()
        self.d = Datos(self.tmp.name)
        self.p = mock.patch.object(recuperaciones, "CARPETA", self.d.base)
        self.p.start()
        recuperaciones.olvidar_cache()

    def tearDown(self):
        self.p.stop()
        recuperaciones.olvidar_cache()
        super().tearDown()

    def test_lista_y_detalle(self):
        c, r, _ = self.pedir("GET", "/api/recup/asignaturas")
        self.assertEqual(c, 200)
        self.assertEqual(len(r["asignaturas"]), 2)
        c, r, _ = self.pedir("GET", "/api/recup/asignatura/acceso-datos")
        self.assertEqual(c, 200)
        self.assertEqual(r["nombre"], "Acceso a Datos")
        self.assertIn("espejo", r)

    def test_no_existe_y_nombres_raros(self):
        self.assertEqual(self.pedir("GET", "/api/recup/asignatura/no-existe")[0], 404)
        self.assertEqual(self.pedir("GET", "/api/recup/asignatura/..")[0], 404)
        self.assertEqual(self.pedir("GET", "/api/recup/asignatura/a%2F..%2Fb")[0], 404)

    def test_solo_lectura(self):
        self.assertEqual(self.pedir("POST", "/api/recup/asignaturas", {})[0], 405)
        self.assertEqual(self.pedir("POST", "/api/recup/asignatura/acceso-datos", {"hecho": True})[0], 405)
        self.assertEqual(self.pedir("GET", "/api/recup/comprobar")[0], 404)

    def test_sin_carpeta_es_200_vacio(self):
        with mock.patch.object(recuperaciones, "CARPETA", os.path.join(self.tmp.name, "nada")):
            c, r, _ = self.pedir("GET", "/api/recup/asignaturas")
        self.assertEqual(c, 200)
        self.assertEqual(r["asignaturas"], [])
        self.assertFalse(r["espejo"]["disponible"])

    def test_estatico_del_modulo(self):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        c.request("GET", "/recuperaciones.js")
        r = c.getresponse()
        cuerpo = r.read()
        c.close()
        self.assertEqual(r.status, 200)
        self.assertIn(b"EstudioApp", cuerpo)


if __name__ == "__main__":
    unittest.main()
