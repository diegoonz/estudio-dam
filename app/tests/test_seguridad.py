"""Pruebas de los arreglos de la revisión de seguridad que siguen en la v3: Content-Length, chunked, timeout,
escucha solo en local, BD preparada una vez y ninguna llamada de red saliente.

Las pruebas del tope de gasto, el zip de ejercicios, las subidas y los errores de n8n se retiraron con los
cuadernos y Studio (copia en legacy/tests/test_seguridad.py)."""
import os
import socket
import sqlite3
import threading
import time
import urllib.request
from unittest import mock

from estudio import bd, config, indexar, servidor

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base


class PruebaContentLength(Base):
    def crudo(self, peticion):
        s = socket.create_connection(("127.0.0.1", self.puerto), timeout=10)
        s.sendall(peticion.encode())
        datos = s.recv(4096)
        s.close()
        return int(datos.split(b" ")[1]) if datos else 0

    def cabecera(self, ruta, extra):
        return f"POST {ruta} HTTP/1.1\r\nHost: 127.0.0.1:{self.puerto}\r\n{extra}\r\n\r\n"

    def test_negativo_o_no_numerico_es_400_en_json_y_en_binario(self):
        for valor in ("-5", "abc", "1.5"):
            self.assertEqual(self.crudo(self.cabecera("/api/manual", f"Content-Length: {valor}")), 400, valor)
            self.assertEqual(self.crudo(self.cabecera("/api/bloc", f"Content-Length: {valor}")), 400, valor)
            self.assertEqual(self.crudo(self.cabecera("/api/carteles/1", f"Content-Length: {valor}")), 400, valor)

    def test_con_origen_ajeno_y_content_length_negativo_sigue_siendo_403(self):
        self.assertEqual(self.crudo(self.cabecera("/api/manual",
                                                  "Origin: http://malo.example\r\nContent-Length: -5")), 403)

    def test_chunked_es_411(self):
        peticion = self.cabecera("/api/manual", "Transfer-Encoding: chunked") + "\r\n0\r\n\r\n"
        self.assertEqual(self.crudo(peticion), 411)

    def test_escucha_solo_en_local_por_defecto(self):
        self.assertEqual(config.HOST, os.environ.get("HOST", "127.0.0.1"))


class PruebaHost(Base):
    """Revisión v3: contra DNS rebinding solo se atiende un Host de este equipo con el puerto del servidor."""

    def test_host_ajeno_es_403_en_get_y_post(self):
        for host in ("malo.example:%d" % self.puerto, "127.0.0.1.nip.io:%d" % self.puerto,
                     "127.0.0.1:1", "malo.example"):
            self.assertEqual(self.pedir("GET", "/api/bloc", cabeceras={"Host": host})[0], 403, host)
            st = self.pedir("POST", "/api/bloc", {"titulo": "x"},
                            cabeceras={"Host": host, "Origin": "http://" + host})[0]
            self.assertEqual(st, 403, host)
        self.assertEqual(self.pedir("GET", "/api/bloc")[1]["notas"], [])

    def test_hosts_locales_validos(self):
        for host in ("127.0.0.1:%d" % self.puerto, "localhost:%d" % self.puerto, "[::1]:%d" % self.puerto,
                     "LOCALHOST:%d" % self.puerto):
            self.assertEqual(self.pedir("GET", "/api/salud", cabeceras={"Host": host})[0] in (200, 503), True, host)
            self.assertEqual(self.pedir("GET", "/", cabeceras={"Host": host})[0], 200, host)


class PruebaTimeout(Base):
    def test_timeout_de_30_s_y_corta_las_conexiones_mudas(self):
        self.assertEqual(servidor.Manejador.timeout, 30)
        with mock.patch.object(servidor.Manejador, "timeout", 0.5):
            s = socket.create_connection(("127.0.0.1", self.puerto), timeout=5)
            s.sendall(b"POST /api/manual HTTP/1.1\r\nHost: x\r\n")  # cabeceras sin terminar
            t0 = time.time()
            try:
                s.recv(4096)  # el servidor cierra la conexión (b"") o la reinicia
            except OSError:
                pass
            self.assertLess(time.time() - t0, 4)
            s.close()


class PruebaBaseDeDatos(Base):
    def test_las_tablas_se_preparan_una_sola_vez_por_proceso_y_ruta(self):
        bd._preparadas.discard(self.db)
        with mock.patch.object(indexar, "abrir_db", wraps=indexar.abrir_db) as espia:
            def abrir_y_cerrar():
                bd.abrir().close()
            hilos = [threading.Thread(target=abrir_y_cerrar) for _ in range(8)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
            for _ in range(5):
                abrir_y_cerrar()
            self.assertEqual(espia.call_count, 1)
        con = bd.abrir()
        try:
            self.assertEqual(con.execute("PRAGMA busy_timeout").fetchone()[0], 30000)
            self.assertIsNotNone(con.execute("SELECT 1 FROM sqlite_master WHERE name='manual'").fetchone())
        finally:
            con.close()

    def test_tablas_de_notas_y_retos_se_crean_al_arrancar(self):
        # Revisión v3: si se creaban en la primera petición, esperaban al primer indexado (~30 s).
        otra = os.path.join(self.tmp.name, "arranque", "estudio.db")
        os.makedirs(os.path.dirname(otra))
        with mock.patch.object(config, "DB", otra):
            bd.abrir().close()
            servidor.preparar_tablas()
        con = sqlite3.connect(otra)
        try:
            nombres = {n for n, in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            columnas = {c[1] for c in con.execute("PRAGMA table_info(bloc_notas)")}
        finally:
            con.close()
        self.assertTrue({"bloc_notas", "retos_ayudas", "manual"} <= nombres, nombres)
        self.assertIn("etiquetas", columnas)

    def test_el_indexado_suelta_el_cerrojo_a_menudo(self):
        # Revisión v3: mientras indexa, una escritura no debe esperar más de ~1 s.
        for i in range(10):
            with open(os.path.join(self.repo, "AccesoDatos", f"lento{i}.md"), "w", encoding="utf-8") as f:
                f.write("texto")
        real = indexar.extraer

        def lento_extraer(*a, **k):  # como un PDF grande: leerlo tarda
            time.sleep(0.3)
            return real(*a, **k)

        esperas = []

        def escribir():
            time.sleep(0.4)
            t0 = time.monotonic()
            con = sqlite3.connect(self.db, timeout=30)
            try:
                con.execute("CREATE TABLE IF NOT EXISTS prueba_cerrojo(x)")
                con.execute("INSERT INTO prueba_cerrojo VALUES (1)")
                con.commit()
            finally:
                con.close()
            esperas.append(time.monotonic() - t0)

        with mock.patch.object(indexar, "extraer", lento_extraer):
            h = threading.Thread(target=escribir)
            h.start()
            indexar.indexar_carpeta(self.repo, self.db)
            h.join()
        self.assertLess(esperas[0], 0.6, esperas)

    def test_otra_ruta_de_bd_se_prepara_aparte(self):
        otra = os.path.join(self.tmp.name, "otra", "estudio.db")
        os.makedirs(os.path.dirname(otra))
        with mock.patch.object(config, "DB", otra):
            bd.abrir().close()
        self.assertIn(otra, bd._preparadas)


class PruebaSinRed(Base):
    def test_ninguna_ruta_llama_a_la_red(self):
        """Recorre las pantallas principales con urlopen y create_connection a sitios externos prohibidos."""
        real = socket.create_connection

        def solo_local(direccion, *a, **k):
            if direccion[0] not in ("127.0.0.1", "localhost"):
                raise AssertionError(f"conexión saliente a {direccion[0]}")
            return real(direccion, *a, **k)

        with mock.patch.object(urllib.request, "urlopen", side_effect=AssertionError("urlopen")), \
                mock.patch.object(socket, "create_connection", solo_local):
            for ruta in ("/api/hoy", "/api/panel", "/api/tareas", "/api/bloc", "/api/estado", "/api/salud",
                         "/api/buscar?q=xaml", "/api/biblioteca", "/api/retos/resumen", "/api/recup",
                         "/api/motor/ping"):
                codigo = self.pedir("GET", ruta)[0]
                self.assertNotEqual(codigo, 500, ruta)  # 503 = falta Reto Diario en la carpeta temporal

    def test_el_codigo_no_tiene_direcciones_de_ia_ni_de_sallenet(self):
        carpeta = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "estudio")
        prohibidas = ("api.anthropic.com", "api.openai.com", "sallenet.org", "webhook/estudio", "claude -p")
        for raiz, _, archivos in os.walk(carpeta):
            for nombre in archivos:
                if nombre.endswith(".py"):
                    with open(os.path.join(raiz, nombre), encoding="utf-8") as f:
                        texto = f.read()
                    for p in prohibidas:
                        self.assertNotIn(p, texto, f"{nombre}: {p}")
