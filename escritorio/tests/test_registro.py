import json
import os
import tempfile
import unittest

import ayudas  # noqa: F401
from nucleo.registro import Registro


class PruebasRegistro(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.ruta = os.path.join(self.carpeta.name, "datos", "estudio-escritorio.log")

    def tearDown(self):
        self.carpeta.cleanup()

    def lineas(self):
        with open(self.ruta, encoding="utf-8") as f:
            return [json.loads(x) for x in f]

    def test_cada_linea_es_json_con_los_campos_base(self):
        r = Registro(self.ruta)
        r.evento("panel_ok", entrada="programado", ciclo="abc123", estado=200, ms=42)
        (linea,) = self.lineas()
        for campo in ("ts", "nivel", "evento", "ciclo", "entrada"):
            self.assertIn(campo, linea)
        self.assertEqual((linea["evento"], linea["estado"], linea["ms"]), ("panel_ok", 200, 42))

    def test_no_escribe_la_contrasena_ni_cabeceras(self):
        r = Registro(self.ruta)
        r.ocultar("diego-real", "contraseña-ñ-secreta")
        r.evento("acceso_ok", usuario="diego-real", clave="contraseña-ñ-secreta",
                 cabeceras={"Authorization": "Basic xxx"},
                 motivo="fallo con contraseña-ñ-secreta de diego-real")
        with open(self.ruta, encoding="utf-8") as f:
            texto = f.read()
        for prohibido in ("contraseña-ñ-secreta", "diego-real", "Basic xxx", "Authorization"):
            self.assertNotIn(prohibido, texto)

    def test_rotacion_con_tres_copias(self):
        r = Registro(self.ruta, max_bytes=300, copias=3)
        for i in range(60):
            r.evento("aviso_enviado", numero=i, relleno="x" * 40)
        nombres = sorted(os.listdir(os.path.dirname(self.ruta)))
        self.assertEqual(nombres, ["estudio-escritorio.log", "estudio-escritorio.log.1",
                                   "estudio-escritorio.log.2", "estudio-escritorio.log.3"])


if __name__ == "__main__":
    unittest.main()
