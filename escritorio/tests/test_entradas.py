import unittest

import ayudas  # noqa: F401
from nucleo import entradas

MODULOS = ["AD", "DI", "Otros"]
TIPOS = ["tarea", "entrega", "examen", "apunte", "evento"]


class PruebasEntradas(unittest.TestCase):
    def test_formatos_de_fecha(self):
        n = entradas.normalizar_fecha
        self.assertIsNone(n("  "))
        self.assertEqual(n("2026-11-20"), "2026-11-20")
        self.assertEqual(n("20/11/2026"), "2026-11-20")
        self.assertEqual(n("20/11/2026 18:30"), "2026-11-20T18:30")
        self.assertEqual(n("2026-11-20 8:05"), "2026-11-20T08:05")

    def test_fechas_malas(self):
        for mala in ("mañana", "31/02/2026", "2026-13-01", "20/11/26"):
            with self.assertRaises(ValueError):
                entradas.normalizar_fecha(mala)

    def test_construir_apunte(self):
        d = entradas.construir(" Memoria ", "AD", "entrega", "20/11/2026", " notas ", MODULOS, TIPOS)
        self.assertEqual(d, {"titulo": "Memoria", "modulo": "AD", "tipo": "entrega",
                             "fecha": "2026-11-20", "notas": "notas"})

    def test_fecha_y_notas_son_opcionales(self):
        d = entradas.construir("Apunte", "DI", "apunte", "", "", MODULOS, TIPOS)
        self.assertEqual(d, {"titulo": "Apunte", "modulo": "DI", "tipo": "apunte"})

    def test_titulo_obligatorio_y_listas_cerradas(self):
        with self.assertRaises(ValueError):
            entradas.construir("  ", "AD", "tarea", "", "", MODULOS, TIPOS)
        with self.assertRaises(ValueError):
            entradas.construir("x", "Inventado", "tarea", "", "", MODULOS, TIPOS)
        with self.assertRaises(ValueError):
            entradas.construir("x", "AD", "inventado", "", "", MODULOS, TIPOS)


if __name__ == "__main__":
    unittest.main()
