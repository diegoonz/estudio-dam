import os
import tempfile
import unittest

import ayudas  # noqa: F401
from nucleo import acceso


@unittest.skipUnless(os.name == "nt", "DPAPI solo existe en Windows")
class PruebasAcceso(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.ruta = os.path.join(self.carpeta.name, "datos", "acceso.bin")

    def tearDown(self):
        self.carpeta.cleanup()

    def test_ida_y_vuelta_de_dpapi(self):
        original = "contraseña con ñ y símbolos €!"
        cifrado = acceso.proteger(original.encode("utf-8"))
        self.assertNotIn(b"contrase", cifrado)
        self.assertEqual(acceso.desproteger(cifrado).decode("utf-8"), original)

    def test_guardar_y_cargar(self):
        acceso.guardar(self.ruta, "diego", "clave-ñ-123")
        self.assertEqual(acceso.cargar(self.ruta), ("diego", "clave-ñ-123"))

    def test_el_fichero_no_tiene_nada_en_claro(self):
        acceso.guardar(self.ruta, "diego-usuario", "clave-muy-secreta")
        with open(self.ruta, "rb") as f:
            contenido = f.read()
        self.assertNotIn(b"diego-usuario", contenido)
        self.assertNotIn(b"clave-muy-secreta", contenido)

    def test_sin_fichero_o_roto_devuelve_none(self):
        self.assertIsNone(acceso.cargar(self.ruta))
        os.makedirs(os.path.dirname(self.ruta))
        with open(self.ruta, "wb") as f:
            f.write(b"basura")
        self.assertIsNone(acceso.cargar(self.ruta))


if __name__ == "__main__":
    unittest.main()
