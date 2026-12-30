import unittest
import pathlib
import tempfile
from unittest.mock import patch

import ayudas  # noqa: F401
from nucleo import sistema


class PruebasIdentidad(unittest.TestCase):
    def test_ventana_y_acceso_usan_el_mismo_icono_versionado(self):
        with tempfile.TemporaryDirectory() as carpeta:
            original = pathlib.Path(carpeta) / "icono.ico"
            original.write_bytes(b"primer icono")
            primero = sistema.icono_actual(str(original))
            self.assertNotEqual(primero, str(original))
            self.assertEqual(pathlib.Path(primero).read_bytes(), b"primer icono")
            self.assertEqual(sistema.icono_actual(str(original)), primero)
            original.write_bytes(b"otro icono")
            segundo = sistema.icono_actual(str(original))
            self.assertNotEqual(primero, segundo)
            self.assertEqual(pathlib.Path(segundo).read_bytes(), b"otro icono")

    def test_icono_ausente_no_impide_abrir_la_app(self):
        self.assertEqual(sistema.icono_actual("no-existe/icono.ico"), "no-existe/icono.ico")

    @unittest.skipUnless(sistema.ES_WINDOWS, "API Win32")
    def test_vigilancia_no_duplica_hilos_y_se_detiene(self):
        import threading
        detectada = threading.Event()
        with patch.object(sistema, "adoptar_ventanas", side_effect=detectada.set):
            try:
                sistema.vigilar_ventanas()
                self.assertTrue(detectada.wait(2))
                primero = sistema._vigilancia
                sistema.vigilar_ventanas()
                self.assertIs(sistema._vigilancia, primero)
            finally:
                sistema.dejar_de_vigilar()
            self.assertFalse(primero.is_alive())

    def test_reconoce_paginas_pero_no_titulos_ajenos(self):
        for titulo in ("Estudio DAM", "Buscar · Estudio DAM", "SGE · Estudio DAM"):
            self.assertTrue(sistema._titulo_de_app(titulo))
        for titulo in ("Estudio DAM - Bloc de notas", "Estudio DAM malicioso", "Buscar"):
            self.assertFalse(sistema._titulo_de_app(titulo))

    def test_apertura_conserva_ruta_parametros_y_fragmento(self):
        with patch.object(sistema, "_navegador_app", return_value="edge.exe"), \
             patch.object(sistema.subprocess, "Popen") as abrir, \
             patch.object(sistema.threading, "Thread"):
            sistema.abrir_ventana("https://ejemplo.test/estudio/?x=dos+palabras&escritorio=0#/c/7")
        self.assertIn("--app=https://ejemplo.test/estudio/?x=dos+palabras&escritorio=1#/c/7",
                      abrir.call_args.args[0])

    @unittest.skipUnless(sistema.ES_WINDOWS, "API Win32")
    def test_solo_adopta_clase_de_ventana_del_navegador(self):
        def clase(hwnd, destino, largo):
            destino.value = "Notepad"
        with patch.object(sistema, "_user32") as user32:
            user32.GetClassNameW.side_effect = clase
            self.assertFalse(sistema._es_navegador(0x123456789))
            user32.GetWindowThreadProcessId.assert_not_called()

    @unittest.skipUnless(sistema.ES_WINDOWS, "API Win32")
    def test_iconos_no_truncan_handle_y_se_aplican_sin_cambiar_clase(self):
        with patch.dict(sistema._identidad, {"icono": "icono.ico"}), \
             patch.dict(sistema._iconos, {}, clear=True), \
             patch.object(sistema.os.path, "isfile", return_value=True), \
             patch.object(sistema, "_user32") as user32:
            user32.LoadImageW.return_value = 0x123456789
            sistema._poner_icono(0x987654321)
            self.assertEqual(user32.SendMessageTimeoutW.call_count, 2)
            for llamada in user32.SendMessageTimeoutW.call_args_list:
                self.assertEqual(llamada.args[0], 0x987654321)
                self.assertEqual(llamada.args[3], 0x123456789)


if __name__ == "__main__":
    unittest.main()
