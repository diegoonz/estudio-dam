import os
import tempfile
import unittest

import ayudas  # noqa: F401
from nucleo.cola import Cola


class PruebasCola(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.cola = Cola(os.path.join(self.carpeta.name, "pendientes.json"))

    def tearDown(self):
        self.carpeta.cleanup()

    def test_anadir_y_listar_conserva_el_orden(self):
        self.cola.anadir({"titulo": "uno"})
        self.assertEqual(self.cola.anadir({"titulo": "dos"}, "apagado"), 2)
        self.assertEqual([e["datos"]["titulo"] for e in self.cola.listar()], ["uno", "dos"])
        self.assertEqual(self.cola.listar()[1]["entrada"], "apagado")

    def test_vaciar_envia_todo_en_orden(self):
        for t in ("a", "b", "c"):
            self.cola.anadir({"titulo": t})
        enviados = []
        resultado = self.cola.vaciar(lambda d: enviados.append(d["titulo"]))
        self.assertEqual(enviados, ["a", "b", "c"])
        self.assertEqual(resultado, (3, 0, 0))
        self.assertEqual(self.cola.listar(), [])

    def test_si_falla_la_red_se_conserva_lo_que_queda(self):
        for t in ("a", "b", "c"):
            self.cola.anadir({"titulo": t})

        def enviar(d):
            if d["titulo"] == "b":
                raise ConnectionError("sin red")

        with self.assertRaises(ConnectionError):
            self.cola.vaciar(enviar)
        self.assertEqual([e["datos"]["titulo"] for e in self.cola.listar()], ["b", "c"])

    def test_un_rechazo_se_aparta_y_sigue(self):
        for t in ("a", "malo", "c"):
            self.cola.anadir({"titulo": t})

        def enviar(d):
            if d["titulo"] == "malo":
                raise ValueError("tipo no válido")

        self.assertEqual(self.cola.vaciar(enviar), (2, 1, 0))
        self.assertEqual(self.cola.listar(), [])
        self.assertEqual(len(Cola._leer(self.cola.ruta_rechazados)), 1)

    def test_fichero_roto_se_trata_como_vacio(self):
        with open(self.cola.ruta, "w", encoding="utf-8") as f:
            f.write("{no es json")
        self.assertEqual(self.cola.listar(), [])
        self.assertEqual(self.cola.anadir({"titulo": "x"}), 1)


if __name__ == "__main__":
    unittest.main()
