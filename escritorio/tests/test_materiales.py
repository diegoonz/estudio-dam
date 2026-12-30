import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from urllib.parse import urlencode

import ayudas  # noqa: F401
from nucleo import api, materiales


class PruebasMateriales(unittest.TestCase):
    def test_protocolo_solo_admite_rutas_de_material(self):
        ruta = "api/studio/23/archivo?tipo=pdf"
        self.assertEqual(materiales.interpretar("estudiodam://archivo?" + urlencode({"api": ruta})), ("api", ruta))
        for ruta in ("https://otro.test/a.pdf", "//otro.test", "/api/studio/1/archivo", "api/memoria", "api/studio/1/borrar", "api/../archivo"):
            with self.subTest(ruta=ruta), self.assertRaises(ValueError):
                materiales.interpretar("estudiodam://archivo?" + urlencode({"api": ruta}))
        for enlace in ("estudiodam://archivo?api=api/studio/1/archivo&api=api/studio/2/archivo", "estudiodam://archivo?origen=repo&ruta=x.pdf&api=x", "otro://archivo?origen=repo&ruta=x.pdf"):
            with self.subTest(enlace=enlace), self.assertRaises(ValueError):
                materiales.interpretar(enlace)

    def test_repo_coteja_contencion_y_archivo_real(self):
        with tempfile.TemporaryDirectory() as carpeta:
            base = Path(carpeta)
            (base / "DI").mkdir()
            archivo = base / "DI" / "tema.pdf"
            archivo.write_bytes(b"pdf")
            self.assertEqual(materiales.ruta_local("DI/tema.pdf", base), archivo.resolve())
            for ruta in ("../fuera.pdf", "DI/../../fuera.pdf", "C:/archivo.pdf", "/tema.pdf", ".git/config", "DI/tema.pdf:ejecutable", "DI/COM1.pdf"):
                with self.subTest(ruta=ruta), self.assertRaises((ValueError, FileNotFoundError)):
                    materiales.ruta_local(ruta, base)
            with self.assertRaises(FileNotFoundError):
                materiales.ruta_local("DI/no.pdf", base)

    def test_descargas_no_usan_nombre_como_ruta_y_rechazan_ejecutables(self):
        with tempfile.TemporaryDirectory() as carpeta:
            destino = materiales.guardar_descarga(b"pdf", "../../teoria.pdf", carpeta, "id")
            self.assertEqual(destino.parent, Path(carpeta).resolve())
            self.assertTrue(destino.name.endswith("_teoria.pdf"))
            self.assertEqual(destino.read_bytes(), b"pdf")
            with self.assertRaises(ValueError):
                materiales.guardar_descarga(b"exe", "resumen.pdf.exe", carpeta, "id2")

    def test_codigo_se_abre_en_editor_sin_ejecutar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / "ejercicio.py"
            archivo.write_text("raise RuntimeError('nunca ejecutar')", encoding="utf-8")
            with patch.object(materiales, "_editor", return_value=r"C:\Windows\System32\notepad.exe"), patch.object(materiales.subprocess, "Popen") as popen, patch.object(materiales.os, "startfile", create=True) as abrir:
                materiales.abrir_archivo(archivo)
            abrir.assert_not_called()
            self.assertEqual(popen.call_args.kwargs, {"shell": False})
            self.assertEqual(popen.call_args.args[0][-1], str(archivo.resolve()))

    def test_pdf_se_abre_con_predeterminada(self):
        with tempfile.TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / "teoria.pdf"
            archivo.write_bytes(b"pdf")
            with patch.object(materiales.os, "startfile", create=True) as abrir:
                materiales.abrir_archivo(archivo)
            abrir.assert_called_once_with(str(archivo.resolve()))

    def test_acceso_cancelado_no_abre_nada(self):
        servicio = Mock()
        servicio._con_acceso.return_value = None
        with patch.object(materiales, "abrir_archivo") as abrir:
            self.assertFalse(materiales.abrir("estudiodam://archivo?api=api/studio/1/archivo", {}, "datos", servicio))
        abrir.assert_not_called()


class PruebasDescargas(unittest.TestCase):
    def test_cliente_descarga_binario_sin_permitir_redireccion(self):
        respuesta = Mock()
        respuesta.__enter__ = Mock(return_value=respuesta)
        respuesta.__exit__ = Mock(return_value=None)
        respuesta.headers = {"Content-Length": "3", "Content-Disposition": 'attachment; filename="teoria.pdf"', "Content-Type": "application/pdf"}
        respuesta.read.return_value = b"pdf"
        opener = Mock()
        opener.open.return_value = respuesta
        with patch.object(api.urllib.request, "build_opener", return_value=opener) as construir:
            datos = api.Cliente("https://servidor.test/estudio/", "u", "p").descargar("api/studio/1/archivo")
        self.assertEqual(datos, (b"pdf", "teoria.pdf", "application/pdf"))
        self.assertIsInstance(construir.call_args.args[0], api._SinRedirecciones)
        self.assertEqual(opener.open.call_args.args[0].full_url, "https://servidor.test/estudio/api/studio/1/archivo")
        self.assertIsNone(api._SinRedirecciones().redirect_request(None, None, 302, "Found", {}, "https://otro.test"))

    def test_cliente_limita_bytes_antes_y_despues_de_leer(self):
        for cabecera, contenido in (("100", b"abc"), ("", b"abcde")):
            respuesta = Mock()
            respuesta.__enter__ = Mock(return_value=respuesta)
            respuesta.__exit__ = Mock(return_value=None)
            respuesta.headers = {"Content-Length": cabecera}
            respuesta.read.return_value = contenido
            opener = Mock()
            opener.open.return_value = respuesta
            with patch.object(api.urllib.request, "build_opener", return_value=opener), self.assertRaises(api.ErrorHTTP):
                api.Cliente("https://servidor.test/", "u", "p").descargar("api/studio/1/archivo", max_bytes=4)


if __name__ == "__main__":
    unittest.main()
