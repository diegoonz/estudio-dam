"""Pruebas de los carteles de exámenes por evaluación (pestaña Calendario)."""
import os

from estudio import carteles, servidor

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 64


class PruebaCarteles(Base):
    def subir(self, n, datos, cabeceras=None):
        return self.pedir("POST", f"/api/carteles/{n}", binario=datos,
                          cabeceras=cabeceras or {"Content-Type": "application/octet-stream"})

    def test_lista_vacia_al_principio(self):
        codigo, r, _ = self.pedir("GET", "/api/carteles")
        self.assertEqual(codigo, 200)
        self.assertEqual([c["evaluacion"] for c in r["carteles"]], [1, 2, 3])
        self.assertFalse(any(c["hay"] for c in r["carteles"]))
        self.assertEqual(self.pedir("GET", "/api/carteles/1")[0], 404)

    def test_subir_ver_y_borrar(self):
        codigo, r, _ = self.subir(2, PNG)
        self.assertEqual(codigo, 200, r)
        self.assertTrue(r["hay"])
        self.assertEqual(r["evaluacion"], 2)
        codigo, cuerpo, resp = self.pedir("GET", "/api/carteles/2")
        self.assertEqual(codigo, 200)
        self.assertEqual(cuerpo, PNG)
        self.assertEqual(resp.getheader("Content-Type"), "image/png")
        self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
        lista = self.pedir("GET", "/api/carteles")[1]["carteles"]
        self.assertEqual([c["hay"] for c in lista], [False, True, False])
        self.assertEqual(self.pedir("POST", "/api/carteles/2/borrar")[0], 200)
        self.assertEqual(self.pedir("GET", "/api/carteles/2")[0], 404)
        self.assertEqual(self.pedir("POST", "/api/carteles/2/borrar")[0], 404)

    def test_cambiar_de_formato_quita_el_viejo(self):
        self.subir(1, JPG)
        self.subir(1, WEBP)
        codigo, cuerpo, resp = self.pedir("GET", "/api/carteles/1")
        self.assertEqual(resp.getheader("Content-Type"), "image/webp")
        self.assertEqual(sorted(os.listdir(carteles.carpeta())), ["evaluacion1.webp"])

    def test_rechaza_lo_que_no_es_imagen(self):
        for malo in (b"<svg onload=alert(1)></svg>", b"<html><script>x</script></html>", b"GIF89a" + b"\0" * 20):
            codigo, r, _ = self.subir(3, malo, {"Content-Type": "image/png"})
            self.assertEqual(codigo, 400)
            self.assertIn("PNG, JPG o WebP", r["error"])
        self.assertFalse(os.path.exists(os.path.join(carteles.carpeta(), "evaluacion3.png")))

    def test_evaluacion_fuera_de_rango(self):
        for n in (0, 4, 99):
            self.assertEqual(self.subir(n, PNG)[0], 404)
            self.assertEqual(self.pedir("GET", f"/api/carteles/{n}")[0], 404)

    def test_vacia_y_demasiado_grande(self):
        self.assertEqual(self.subir(1, b"")[0], 400)
        codigo, r, _ = self.subir(1, PNG + b"\0" * carteles.MAX_BYTES)
        self.assertEqual(codigo, 413)
        self.assertIn("10 MB", r["error"])

    def test_otro_origen_no_puede_subir(self):
        codigo, r, _ = self.subir(1, PNG, {"Origin": "https://malo.example", "Content-Type": "image/png"})
        self.assertEqual(codigo, 403)
        self.assertEqual(self.pedir("GET", "/api/carteles/1")[0], 404)

    def test_metricas_con_plantilla(self):
        self.assertEqual(servidor.plantilla("/api/carteles"), "/api/carteles")
        self.assertEqual(servidor.plantilla("/api/carteles/2"), "/api/carteles/{id}")
        self.assertEqual(servidor.plantilla("/api/carteles/3/borrar"), "/api/carteles/{id}/borrar")
        self.assertEqual(servidor.plantilla("/api/carteles/7"), "otra")
