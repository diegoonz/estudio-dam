"""«Pegar lista» del Calendario: reglas que convierten líneas en entradas y la API por lotes."""
import unittest
from datetime import date

from estudio import lista

try:
    from test_observabilidad import ApiBase
except ImportError:  # si se descubre como paquete
    from tests.test_observabilidad import ApiBase

HOY = date(2026, 12, 2)  # miércoles


def leer(linea):
    return lista.interpretar_linea(linea, HOY)


class PruebaReglas(unittest.TestCase):
    def test_ejemplo_de_diego(self):
        a, b, c = leer("lunes 14 teoria PSP"), leer("jueves 17 practica PSP"), leer("viernes 18 DIN")
        self.assertEqual((a["titulo"], a["modulo"], a["tipo"], a["fecha"]), ("Examen teoría PSP", "PSP", "examen", "2026-12-14"))
        self.assertEqual((b["titulo"], b["fecha"]), ("Examen práctica PSP", "2026-12-17"))
        self.assertEqual((c["titulo"], c["modulo"], c["fecha"]), ("Examen DIN", "DI", "2026-12-18"))
        for r in (a, b, c):
            self.assertEqual(r["avisos"], [])

    def test_formatos_de_fecha_y_hora(self):
        self.assertEqual(leer("12/01 examen AD 9:30")["fecha"], "2027-01-12")
        self.assertEqual(leer("12/01 examen AD 9:30")["hora"], "09:30")
        self.assertEqual(leer("20 de enero recuperación PMDM")["fecha"], "2027-01-20")
        r = leer("examen de SGE el 14 de enero a las 9")
        self.assertEqual((r["titulo"], r["fecha"], r["hora"]), ("Examen SGE", "2027-01-14", "09:00"))
        self.assertEqual(leer("mañana ippe")["fecha"], "2026-12-03")
        self.assertEqual(leer("viernes BigData")["fecha"], "2026-12-04")

    def test_dia_pasado_de_este_mes_avisa_del_cambio_de_anio(self):
        # Revisión v3: «3 de diciembre» escrito el 11-12 iba a 2027 sin avisar.
        r = lista.interpretar_linea("3 de diciembre entrega DI", date(2026, 12, 11))
        self.assertEqual(r["fecha"], "2027-12-03")
        self.assertIn("Ya ha pasado este año: lo pongo en 2027", r["avisos"])
        self.assertEqual(leer("20 de enero recuperación PMDM")["avisos"], [])  # enero del año que viene: normal

    def test_tipos(self):
        self.assertEqual(leer("el 22 entrega AD")["tipo"], "entrega")
        self.assertEqual(leer("hoja 4 PSP para el viernes 11")["titulo"], "Hoja 4 PSP")
        self.assertEqual(leer("hoja 4 PSP para el viernes 11")["tipo"], "tarea")

    def test_sin_fecha_es_apunte_y_los_numeros_sueltos_no_son_dias(self):
        r = leer("repasar tema 3 de SGE")
        self.assertEqual((r["tipo"], r["fecha"], r["titulo"]), ("apunte", None, "Repasar tema 3 de SGE"))
        r = leer("Traer el portátil")
        self.assertEqual((r["tipo"], r["modulo"]), ("apunte", "Otros"))

    def test_avisos(self):
        self.assertIn("El 14/12 es lunes, no martes", leer("martes 14 PSP")["avisos"])
        self.assertIn("No reconozco la asignatura", leer("lunes 14 examen de baile")["avisos"])
        self.assertIn("Es una fecha pasada", leer("1/12/2026 AD")["avisos"])

    def test_limites(self):
        with self.assertRaises(lista.panel.ErrorValidacion):
            lista.interpretar(":memory:", "  \n ")
        with self.assertRaises(lista.panel.ErrorValidacion):
            lista.interpretar(":memory:", "\n".join(["x"] * (lista.MAX_LINEAS + 1)))


class PruebaApiLista(ApiBase):
    def test_interpretar_y_guardar_lote(self):
        st, r, _ = self.pedir("POST", "/api/manual/interpretar", {"texto": "lunes 14 teoria PSP\nviernes 18 DIN\n\n"})
        self.assertEqual(st, 200)
        self.assertEqual([f["titulo"] for f in r["filas"]][0][:7], "Examen ")
        self.assertEqual(len(r["filas"]), 2)
        entradas = [{"titulo": f["titulo"], "modulo": f["modulo"], "tipo": f["tipo"],
                     "fecha": self.fecha(3 + i)} for i, f in enumerate(r["filas"])]
        st, r, _ = self.pedir("POST", "/api/manual/lote", {"entradas": entradas})
        self.assertEqual(st, 201)
        self.assertEqual(len(r["ids"]), 2)
        titulos = {e["titulo"] for e in self.panel_manuales().values()}
        self.assertTrue({"Examen teoría PSP", "Examen DIN"} <= titulos)
        # Volver a pegar lo mismo avisa de que ya existe.
        a, m, d = self.fecha(3).split("-")
        st, r, _ = self.pedir("POST", "/api/manual/interpretar", {"texto": f"{d}/{m}/{a} teoria PSP"})
        self.assertEqual(st, 200)
        self.assertTrue(any(x.startswith("Ya tienes") for x in r["filas"][0]["avisos"]), r)

    def test_lote_es_todo_o_nada(self):
        antes = len(self.panel_manuales())
        malas = [{"titulo": "Bien", "modulo": "AD", "tipo": "examen", "fecha": self.fecha(2)},
                 {"titulo": "", "modulo": "AD", "tipo": "examen", "fecha": self.fecha(2)}]
        st, r, _ = self.pedir("POST", "/api/manual/lote", {"entradas": malas})
        self.assertEqual(st, 400)
        self.assertIn("Línea 2", r["error"])
        self.assertEqual(len(self.panel_manuales()), antes)
        self.assertEqual(self.pedir("POST", "/api/manual/lote", {"entradas": []})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/manual/interpretar", {"texto": 5})[0], 400)


if __name__ == "__main__":
    unittest.main()
