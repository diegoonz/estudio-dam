"""Retos (espejo de solo lectura de Reto Diario y cola de ayudas sin motor). Datos falsos en una carpeta
temporal con la misma forma que D:\\ModulosDAM\\RetosProgramacion; no hace falta Java ni el motor."""
import json
import os
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from estudio import retos_motor

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

CAPITULO = """# Estructuras repetitivas
ra: RA3
descripcion: for y while

## t1 | Tabla de multiplicar
dificultad: Fácil
tema: for

### teoria
Partes del `for`.

### enunciado
Lee `n` y muestra su tabla.

### extra
Hazlo en cuadrícula.

### pistas
- Pista uno
- Pista dos

### solucion
```java
public class Tabla { public static void main(String[] a) {} }
```

### arnes
```java
class Arnes { /* secreto del corrector */ }
```

### test Tabla del 7
entrada:
```
7
```
contiene:
- 7 x 1 = 7
- 7 x 10 = 70
no_contiene:
- 7 x 11
patrones:
- \\d+

## t2 | Suma hasta el cero
dificultad: Difícil

### enunciado
Suma hasta el 0.

### test Uno
entrada:
```
1
0
```
contiene:
- Suma: 1
"""

SUBS = """# Sub-ejercicios

## t1-2 | Cuenta atrás
padre: t1
dificultad: Media

### enunciado
Cuenta atrás.

### pistas
- Usa un for que resta
"""


def iso(d):
    return d.replace(microsecond=0).isoformat()


class Datos:
    """Carpeta RetosProgramacion falsa."""

    def __init__(self, raiz, estado):
        self.base = os.path.join(raiz, "RetosProgramacion")
        car = os.path.join(self.base, "cursos", "java-x")
        os.makedirs(os.path.join(car, "capitulos"))
        os.makedirs(os.path.join(car, "subejercicios"))
        os.makedirs(os.path.join(self.base, "datos"))
        self.escribir(os.path.join(car, "curso.json"), json.dumps(
            {"id": "java-x", "nombre": "Recuperación", "lenguaje": "Java", "icono": "Java", "ejecutor": "java"}))
        self.escribir(os.path.join(car, "capitulos", "01-bucles.md"), CAPITULO)
        self.escribir(os.path.join(car, "subejercicios", "01-bucles.md"), SUBS)
        self.escribir(os.path.join(self.base, "config.json"), json.dumps(
            {"curso_activo": "java-x", "dias_sin_reto": [], "hora_reto": "00:00", "fecha_examen": "2027-06-01",
             "java_home": "C:\\algo", "puerto": 8772}))
        self.poner_estado(estado)

    @staticmethod
    def escribir(ruta, texto):
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(texto)

    def poner_estado(self, estado):
        self.escribir(os.path.join(self.base, "datos", "estado.json"), json.dumps(estado))

    def firmas(self):
        out = {}
        for raiz, _, fichs in os.walk(self.base):
            for f in fichs:
                r = os.path.join(raiz, f)
                out[r] = (os.path.getmtime(r), os.path.getsize(r))
        return out


def estado_base(ahora):
    ayer = ahora - timedelta(days=1)
    return {
        "xp": 200,
        "activaciones": [
            {"id": iso(ayer), "inicio": iso(ayer), "limite": iso(ayer + timedelta(hours=6)), "curso": "java-x",
             "estado": "completado", "ejercicios": [{"id": "t1", "tipo": "nuevo", "completado": iso(ayer), "xp": 30}]},
            {"id": iso(ahora), "inicio": iso(ahora - timedelta(hours=1)), "limite": iso(ahora + timedelta(hours=5)),
             "curso": "java-x", "estado": "en_curso",
             "ejercicios": [{"id": "t1-2", "tipo": "nuevo", "completado": None, "xp": 0},
                            {"id": "t1", "tipo": "repaso", "completado": None, "xp": 0}]},
        ],
        "progreso": {"java-x/t1": {"caja": 1, "proximo": ahora.date().isoformat(), "veces": 1, "ultima": iso(ayer)}},
        "historial": [{"fecha": iso(ayer), "curso": "java-x", "ejercicio": "t1", "xp": 30, "modo": "tests"}],
    }


class PruebaEspejo(unittest.TestCase):
    """retos_motor sin HTTP."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ahora = datetime.now().replace(microsecond=0)
        self.d = Datos(self.tmp.name, estado_base(self.ahora))
        self.p = mock.patch.object(retos_motor, "CARPETA", self.d.base)
        self.p.start()
        retos_motor.olvidar_cache()

    def tearDown(self):
        self.p.stop()
        retos_motor.olvidar_cache()
        self.tmp.cleanup()

    def test_cursos_con_temas_y_subejercicios_y_xp_por_dificultad(self):
        c = retos_motor.curso("java-x")
        self.assertEqual([e["id"] for e in c["subejercicios"]], ["t1", "t1-2", "t2"])
        self.assertEqual(c["por_id"]["t1"]["xp"], 30)
        self.assertEqual(c["por_id"]["t1-2"]["xp"], 50)
        self.assertEqual(c["por_id"]["t2"]["xp"], 80)
        self.assertEqual(c["por_id"]["t1-2"]["teoria"], "Partes del `for`.")  # hereda la del tema

    def test_resumen_como_el_motor(self):
        r = retos_motor.resumen(self.ahora)
        self.assertEqual(r["nivel"]["nivel"], 2)               # 200 XP: 100 para el 2 y 150 más para el 3
        self.assertEqual((r["nivel"]["xp_nivel"], r["nivel"]["xp_siguiente"]), (100, 150))
        self.assertEqual(r["racha"], {"actual": 1, "mejor": 1})
        self.assertEqual(r["reto"]["estado"], "en_curso")
        self.assertEqual([e["id"] for e in r["reto"]["ejercicios"]], ["t1-2", "t1"])
        self.assertEqual(r["curso"]["total"], 3)
        self.assertEqual(r["curso"]["hechos"], 1)
        self.assertEqual(r["repasos_pendientes"], 1)
        self.assertEqual(r["siguiente"]["id"], "t1-2")
        self.assertEqual(r["semana"][-1]["estado"], "en_curso")
        self.assertTrue(r["espejo"]["disponible"])

    def test_reto_vencido_se_ve_cerrado_sin_escribir(self):
        antes = self.d.firmas()
        tarde = self.ahora + timedelta(hours=7)
        self.assertEqual(retos_motor.resumen(tarde)["reto"]["estado"], "no_finalizado")
        est = estado_base(self.ahora)
        hoy = est["activaciones"][-1]["inicio"]
        est["historial"] += [{"fecha": hoy, "ejercicio": "t1-2", "modo": "tests"}, {"fecha": hoy, "ejercicio": "t2", "modo": "manual"}]
        self.d.poner_estado(est)
        antes = self.d.firmas()
        self.assertEqual(retos_motor.resumen(tarde)["reto"]["estado"], "completado")
        self.assertEqual(self.d.firmas(), antes, "el espejo no debe escribir en el clon")

    def test_ejercicio_sin_arnes_ni_comprobaciones_ocultas(self):
        e = retos_motor.detalle_ejercicio("java-x", "t1", None, self.ahora)
        texto = json.dumps(e)
        self.assertNotIn("secreto del corrector", texto)
        self.assertNotIn("7 x 11", texto)
        self.assertNotIn("arnes", e)
        self.assertEqual(e["tests"][0]["esperado"], ["7 x 1 = 7", "7 x 10 = 70"])
        self.assertTrue(e["en_reto"])
        self.assertEqual(e["tipo_reto"], "repaso")
        self.assertIn("class Tabla", e["solucion"])            # ya hecho: la solución se puede ver
        e2 = retos_motor.detalle_ejercicio("java-x", "t2", None, self.ahora)
        self.assertIsNone(e2["solucion"])                      # sin hacer ni ver: no sale
        self.assertEqual(e2["pistas"], [])

    def test_calendario_con_vocabulario_del_calendario(self):
        hoy = self.ahora.date()
        r = retos_motor.calendario(hoy - timedelta(days=3), hoy, self.ahora)
        self.assertEqual(r["dias"][hoy.isoformat()]["estado"], "en-curso")
        self.assertEqual(r["dias"][(hoy - timedelta(days=1)).isoformat()]["estado"], "hecho")
        self.assertEqual(r["dias"][hoy.isoformat()]["ejercicios"][0]["titulo"], "Cuenta atrás")

    def test_sin_carpeta(self):
        with mock.patch.object(retos_motor, "CARPETA", os.path.join(self.tmp.name, "no")):
            retos_motor.olvidar_cache()
            with self.assertRaises(retos_motor.SinRetos):
                retos_motor.resumen()

    def test_estado_roto_no_tumba_nada(self):
        Datos.escribir(os.path.join(self.d.base, "datos", "estado.json"), "{no es json")
        r = retos_motor.resumen(self.ahora)
        self.assertEqual(r["xp"], 0)
        self.assertIsNone(r["reto"])

    def test_no_ejecuta_ni_importa_reto_diario(self):
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for nombre in ("retos.py", "retos_motor.py"):
            with open(os.path.join(raiz, "estudio", nombre), encoding="utf-8") as f:
                codigo = f.read()
            importa = " ".join(re.findall(r"^\s*(?:import|from)\s+([\w.]+)", codigo, re.M))
            for prohibido in ("subprocess", "nucleo", "urllib", "http", "socket", "importlib"):
                self.assertNotIn(prohibido, importa, f"{nombre} no debe importar {prohibido}")
            for llamada in ("os.system(", "os.popen(", "exec(", "eval("):
                self.assertNotIn(llamada, codigo, f"{nombre} no debe usar {llamada}")


class PruebaRetosHttp(Base):
    def setUp(self):
        super().setUp()
        self.ahora = datetime.now().replace(microsecond=0)
        self.d = Datos(self.tmp.name, estado_base(self.ahora))
        self.p = mock.patch.object(retos_motor, "CARPETA", self.d.base)
        self.p.start()
        retos_motor.olvidar_cache()

    def tearDown(self):
        self.p.stop()
        retos_motor.olvidar_cache()
        super().tearDown()

    def test_lecturas(self):
        c, r, _ = self.pedir("GET", "/api/retos/resumen")
        self.assertEqual(c, 200)
        self.assertEqual(r["racha"]["actual"], 1)
        c, r, _ = self.pedir("GET", "/api/retos/cursos")
        self.assertEqual((c, r["cursos"][0]["id"], r["cursos"][0]["total"]), (200, "java-x", 3))
        c, r, _ = self.pedir("GET", "/api/retos/curso/java-x")
        self.assertEqual((c, r["capitulos"][0]["titulo"]), (200, "Estructuras repetitivas"))
        self.assertEqual(self.pedir("GET", "/api/retos/curso/nada")[0], 404)
        c, r, _ = self.pedir("GET", "/api/retos/ejercicio/java-x/t1-2")
        self.assertEqual((c, r["titulo"], r["tema_info"]["total"]), (200, "Cuenta atrás", 2))
        self.assertEqual(self.pedir("GET", "/api/retos/ejercicio/java-x/nada")[0], 404)

    def test_calendario_y_rangos(self):
        hoy = self.ahora.date()
        c, r, _ = self.pedir("GET", f"/api/retos/calendario?desde={hoy - timedelta(days=5)}&hasta={hoy}")
        self.assertEqual(c, 200)
        self.assertEqual(r["dias"][hoy.isoformat()]["estado"], "en-curso")
        self.assertEqual(self.pedir("GET", "/api/retos/calendario?desde=ayer&hasta=hoy")[0], 400)
        self.assertEqual(self.pedir("GET", f"/api/retos/calendario?desde={hoy}&hasta={hoy - timedelta(days=1)}")[0], 400)
        self.assertEqual(self.pedir("GET", "/api/retos/calendario?desde=2020-01-01&hasta=2026-01-01")[0], 400)

    def test_pistas_y_solucion_sin_motor_quedan_en_la_cola(self):
        c, r, _ = self.pedir("POST", "/api/retos/pista", {"curso": "java-x", "id": "t2"})
        self.assertEqual((c, r["pistas"], r["total"]), (200, [], 0))  # sin pistas: no se apunta nada
        for esperado in (["Pista uno"], ["Pista uno", "Pista dos"], ["Pista uno", "Pista dos"]):
            c, r, _ = self.pedir("POST", "/api/retos/pista", {"curso": "java-x", "id": "t1"})
            self.assertEqual((c, r["pistas"]), (200, esperado))
        _, e, _ = self.pedir("GET", "/api/retos/ejercicio/java-x/t1")
        self.assertEqual(e["pistas"], ["Pista uno", "Pista dos"])
        _, r, _ = self.pedir("GET", "/api/retos/pendientes")
        self.assertEqual(len(r["pendientes"]), 1)
        fila = r["pendientes"][0]
        self.assertEqual((fila["id"], fila["pistas"], fila["solucion"]), ("t1", 2, False))

        c, r, _ = self.pedir("POST", "/api/retos/solucion", {"curso": "java-x", "id": "t2"})
        self.assertEqual(c, 200)
        self.assertIsInstance(r["solucion"], str)
        self.assertTrue(r["pendiente_motor"])
        _, e, _ = self.pedir("GET", "/api/retos/ejercicio/java-x/t2")
        self.assertTrue(e["progreso"]["solucion_vista_intento"])
        self.assertIsNotNone(e["solucion"])

        # Aplicar con una hora vieja no marca nada (llegó otra ayuda entre medias); con la buena, sí.
        c, r, _ = self.pedir("POST", "/api/retos/pendientes/aplicado", {"curso": "java-x", "id": "t1", "actualizado": "2000-01-01T00:00:00"})
        self.assertEqual((c, r["ok"]), (200, False))
        c, r, _ = self.pedir("POST", "/api/retos/pendientes/aplicado", {"curso": "java-x", "id": "t1", "actualizado": fila["actualizado"]})
        self.assertEqual((c, r["ok"]), (200, True))
        _, r, _ = self.pedir("GET", "/api/retos/pendientes")
        self.assertEqual([p["id"] for p in r["pendientes"]], ["t2"])

    def test_ayuda_anterior_a_completar_no_cuenta(self):
        self.pedir("POST", "/api/retos/pista", {"curso": "java-x", "id": "t2"})
        self.pedir("POST", "/api/retos/solucion", {"curso": "java-x", "id": "t2"})
        est = estado_base(self.ahora)
        est["progreso"]["java-x/t2"] = {"veces": 1, "ultima": iso(self.ahora + timedelta(minutes=5))}
        self.d.poner_estado(est)
        _, e, _ = self.pedir("GET", "/api/retos/ejercicio/java-x/t2")
        self.assertFalse(e["progreso"]["solucion_vista_intento"])

    def test_validacion_de_cuerpos(self):
        for cuerpo in ({}, {"curso": "java-x"}, {"curso": "../x", "id": "t1"}, {"curso": 1, "id": "t1"}, ["x"]):
            self.assertEqual(self.pedir("POST", "/api/retos/pista", cuerpo)[0], 400, cuerpo)
        self.assertEqual(self.pedir("POST", "/api/retos/pista", {"curso": "java-x", "id": "nada"})[0], 404)
        self.assertEqual(self.pedir("POST", "/api/retos/solucion", {"curso": "java-x", "id": "t1", "relleno": "x" * 3000})[0], 413)
        self.assertEqual(self.pedir("POST", "/api/retos/pendientes/aplicado", {"curso": "java-x", "id": "t1"})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/retos/resumen", {})[0], 405)

    def test_sin_reto_diario_en_el_repo(self):
        with mock.patch.object(retos_motor, "CARPETA", os.path.join(self.tmp.name, "nada")):
            retos_motor.olvidar_cache()
            c, r, _ = self.pedir("GET", "/api/retos/resumen")
        self.assertEqual(c, 503)
        self.assertIn("Reto Diario", r["error"])

    def test_no_escribe_en_el_clon(self):
        antes = self.d.firmas()
        for ruta in ("/api/retos/resumen", "/api/retos/cursos", "/api/retos/curso/java-x", "/api/retos/ejercicio/java-x/t1"):
            self.pedir("GET", ruta)
        self.pedir("POST", "/api/retos/pista", {"curso": "java-x", "id": "t1"})
        self.assertEqual(self.d.firmas(), antes)


class PruebaCarpeta(unittest.TestCase):
    def test_carpeta_por_defecto_en_el_clon(self):
        from estudio import config
        # v3: la carpeta sale de config.RETOS_DIR (ajustes.json o RETOS_DIR) y el progreso de config.RETOS_DATOS
        with mock.patch.object(retos_motor, "CARPETA", None), mock.patch.object(config, "RETOS_DIR", "/x"), \
                mock.patch.object(config, "RETOS_DATOS", "/datos/retos"):
            self.assertEqual(retos_motor.carpeta(), "/x")
            self.assertEqual(retos_motor.dir_datos(), "/datos/retos")
        with mock.patch.object(retos_motor, "CARPETA", "/c"):
            self.assertEqual(retos_motor.dir_datos(), os.path.join("/c", "datos"))


if __name__ == "__main__":
    unittest.main()
