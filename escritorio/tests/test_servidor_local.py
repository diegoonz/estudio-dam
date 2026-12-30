"""Arranque del servidor local (con subprocess simulado) y ausencia de credenciales con URL local."""

import os
import tempfile
import unittest
from unittest import mock

import ayudas
from nucleo import config as ajustes, servidor_local
from nucleo.registro import Registro
from nucleo.servicio import Servicio


class ProcesoFalso:
    pid = 4321

    def __init__(self, vivo=True):
        self._vivo = vivo

    def poll(self):
        return None if self._vivo else 1

    def wait(self, timeout=None):
        return 0


class PruebasServidorLocal(unittest.TestCase):
    def setUp(self):
        self.carpeta = tempfile.TemporaryDirectory()
        self.base = self.carpeta.name
        self.datos = os.path.join(self.base, "datos")
        os.makedirs(os.path.join(self.base, "app"))
        self.registro = Registro(os.path.join(self.datos, "estudio-escritorio.log"))
        self.avisos = []

    def tearDown(self):
        self.carpeta.cleanup()

    def config(self, url, arrancar=True, **extra):
        c = ajustes.cargar(self.base)
        c["url"] = url
        c["servidor"].update({"arrancar": arrancar, "carpeta_app": "app", "python": "python-falso",
                              "espera_segundos": 2, **extra})
        return c

    def servidor(self, config):
        return servidor_local.ServidorLocal(config, self.base, self.datos, self.registro,
                                            lambda t, x: self.avisos.append((t, x)), dormir=lambda s: None)

    def test_por_defecto_no_arranca_y_con_url_tampoco(self):
        self.assertFalse(ajustes.cargar(self.base)["servidor"]["arrancar"])
        archivo = os.path.join(self.base, "config.json")
        with open(archivo, "w", encoding="utf-8") as f:
            f.write('{"servidor": {"arrancar": true}}')
        self.assertTrue(ajustes.cargar(self.base)["sin_acceso"])
        self.assertFalse(ajustes.cargar(self.base, "http://127.0.0.1:9/x/")["sin_acceso"])

    def test_reutiliza_el_que_ya_responde(self):
        with ayudas.ServidorFalso(requiere_acceso=False) as srv:
            s = self.servidor(self.config(srv.url))
            with mock.patch("subprocess.Popen") as popen:
                estado, _ = s.asegurar()
            popen.assert_not_called()
            s.parar()  # no lo lanzó él: no toca nada
        self.assertEqual(estado, servidor_local.REUTILIZADO)

    def test_no_aplica_con_url_remota_o_desactivado(self):
        for config in (self.config("https://ejemplo.invalid/estudio/"), self.config("http://127.0.0.1:1/", False)):
            with mock.patch("subprocess.Popen") as popen:
                self.assertEqual(self.servidor(config).asegurar()[0], servidor_local.NO_APLICA)
            popen.assert_not_called()

    def test_lanza_con_cwd_puerto_y_sin_consola_y_lo_para(self):
        with ayudas.ServidorFalso(requiere_acceso=False) as srv:
            config = self.config("http://127.0.0.1:1/", puerto=8790)  # nada escucha aún
            s = self.servidor(config)
            llamadas = iter([False, True])  # salud: no responde -> responde tras lanzar
            with mock.patch("nucleo.servidor_local.responde", side_effect=lambda u, t=1.5: next(llamadas)), \
                 mock.patch("subprocess.Popen", return_value=ProcesoFalso()) as popen, \
                 mock.patch("subprocess.run") as ejecutar:
                estado, _ = s.asegurar()
                args, kw = popen.call_args
                self.assertEqual(args[0], ["python-falso", "-m", "estudio.servidor"])
                self.assertEqual(kw["cwd"], os.path.abspath(os.path.join(self.base, "app")))
                self.assertEqual(kw["env"]["PUERTO"], "8790")
                self.assertEqual(kw["creationflags"], servidor_local.SIN_VENTANA)
                self.assertEqual(estado, servidor_local.LANZADO)
                s.parar()
                if servidor_local.ES_WINDOWS:
                    self.assertIn("/T", ejecutar.call_args[0][0])
            self.assertIsNone(s.proceso)
        self.assertTrue(os.path.isfile(os.path.join(self.datos, "servidor.log")))

    def test_fallo_si_se_cierra_y_avisa(self):
        s = self.servidor(self.config("http://127.0.0.1:1/"))
        with mock.patch("nucleo.servidor_local.responde", return_value=False), \
             mock.patch("subprocess.Popen", return_value=ProcesoFalso(vivo=False)):
            estado, motivo = s.asegurar()
        self.assertEqual(estado, servidor_local.ERROR)
        self.assertTrue(self.avisos[0][1].startswith("No se pudo arrancar Estudio DAM:"))
        self.assertIn("nada más arrancar", motivo)

    def test_fallo_por_timeout_y_por_carpeta_inexistente(self):
        tiempos = iter(range(0, 100))
        s = servidor_local.ServidorLocal(self.config("http://127.0.0.1:1/"), self.base, self.datos, self.registro,
                                         lambda t, x: self.avisos.append((t, x)), reloj=lambda: next(tiempos),
                                         dormir=lambda s: None)
        with mock.patch("nucleo.servidor_local.responde", return_value=False), \
             mock.patch("subprocess.Popen", return_value=ProcesoFalso()), mock.patch("subprocess.run"):
            self.assertEqual(s.asegurar()[0], servidor_local.ERROR)
        s2 = self.servidor(self.config("http://127.0.0.1:1/", carpeta_app="no-existe"))
        with mock.patch("nucleo.servidor_local.responde", return_value=False):
            self.assertEqual(s2.asegurar()[0], servidor_local.ERROR)

    def test_log_grande_se_trunca(self):
        os.makedirs(self.datos, exist_ok=True)
        ruta = os.path.join(self.datos, "servidor.log")
        with open(ruta, "wb") as f:
            f.write(b"x" * (servidor_local.MAX_LOG + 10))
        self.servidor(self.config("http://127.0.0.1:1/"))._abrir_log().close()
        self.assertEqual(os.path.getsize(ruta), 0)

    def test_python_automatico_prefiere_pyw(self):
        s = self.servidor(self.config("http://127.0.0.1:1/", python=""))
        busca = {"pyw": "C:/py/pyw.exe", "py": "C:/py/py.exe"}
        with mock.patch("shutil.which", side_effect=lambda n: busca.get(n)):
            self.assertEqual(s.comando_python(), ["C:/py/pyw.exe", "-3"])
        busca.pop("pyw")
        with mock.patch("shutil.which", side_effect=lambda n: busca.get(n)):
            self.assertEqual(s.comando_python(), ["C:/py/py.exe", "-3"])


class PruebasSinCredenciales(unittest.TestCase):
    def test_url_local_no_pide_acceso_ni_envia_cabecera(self):
        with tempfile.TemporaryDirectory() as t, ayudas.ServidorFalso(requiere_acceso=False) as srv:
            datos = os.path.join(t, "datos")
            config = ajustes.cargar(t, srv.url)
            config["sin_acceso"] = True  # como con el servidor propio de config.json
            pidio = []
            s = Servicio(config, datos, Registro(os.path.join(datos, "l.log")), None, lambda: pidio.append(1) or False)
            r = s.ciclo("arranque")
            res, _ = s.apuntar({"titulo": "x", "modulo": "AD", "tipo": "ejercicio"})
        self.assertTrue(r["panel_ok"])
        self.assertEqual(res, "enviado")
        self.assertEqual(pidio, [])
        self.assertEqual(set(srv.cabeceras_acceso), {None})
        self.assertEqual(srv.manuales[0][1], "escritorio")

    def test_401_en_local_no_abre_la_ventana_de_acceso(self):
        with tempfile.TemporaryDirectory() as t, ayudas.ServidorFalso() as srv:  # exige basic auth
            datos = os.path.join(t, "datos")
            config = ajustes.cargar(t, srv.url)
            config["sin_acceso"] = True
            pidio = []
            s = Servicio(config, datos, Registro(os.path.join(datos, "l.log")), None, lambda: pidio.append(1) or False)
            r = s.ciclo("arranque")
        self.assertFalse(r["panel_ok"])
        self.assertEqual(pidio, [])


if __name__ == "__main__":
    unittest.main()
