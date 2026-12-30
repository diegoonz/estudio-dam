"""Comprueba rutas reales, descargas y aislamiento de materiales en HTTP."""
import os
from unittest import mock
from estudio import config, servidor
try:
    from base_http import Base
except ImportError:
    from tests.base_http import Base


class PruebaMaterialesHTTP(Base):
    def test_rutas_de_studio_retiradas(self):
        for ruta in ("/api/studio/1/archivo", "/api/studio/1/grafico.svg", "/api/cuadernos", "/graficos.css"):
            self.assertEqual(self.pedir("GET", ruta)[0], 404, ruta)

    def test_biblioteca_rutas_estaticos_y_aislamiento_html(self):
        with mock.patch.object(config, "REPO_LOCAL", self.repo):
            codigo, listado, _ = self.pedir("GET", "/api/biblioteca")
            self.assertEqual(codigo, 200, listado)
            self.assertIn("entradas", listado)
            for css in ("biblioteca.css",):
                self.assertEqual(self.pedir("GET", "/" + css)[0], 200)
            ruta = os.path.join(self.repo, "AccesoDatos", "vista.html")
            with open(ruta, "w", encoding="utf-8") as f:
                f.write("<!doctype html><h1>Apuntes</h1><script>fetch('/api/memoria')</script>")
            codigo, contenido, respuesta = self.pedir("GET", "/api/biblioteca/archivo?modulo=AD&origen=repo&ruta=AccesoDatos%2Fvista.html")
            self.assertEqual(codigo, 200, contenido)
            self.assertIn("sandbox", respuesta.getheader("Content-Security-Policy", ""))
            self.assertNotIn("allow-same-origin", respuesta.getheader("Content-Security-Policy", ""))
            self.assertEqual(respuesta.getheader("X-Content-Type-Options"), "nosniff")
            codigo, _, _ = self.pedir("GET", "/api/biblioteca/archivo?modulo=AD&origen=repo&ruta=..%2F..%2Fsecreto.txt")
            self.assertIn(codigo, (400, 404))
