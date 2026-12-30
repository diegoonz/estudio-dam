"""Pruebas del Calendario (agenda fusionada: tipos, importante, sin fecha, edición) y de la observabilidad
(registro JSON, identificadores de petición, entrada del repaso, métricas y salud).

v3: sin Sallenet ni git; la Base es la de base_http.py."""
import http.client
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.parse
from datetime import datetime
from http.server import ThreadingHTTPServer
from unittest import mock

from estudio import config, importar_agenda, indexar, metricas, motor, panel, registro, salud, servidor

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

DIA = 86400
CLAVES_ANTIGUAS = {"clave", "id", "modulo", "tipo", "titulo", "fecha", "url", "nuevo", "descripcion",
                   "manual", "hecho"}


class ApiBase(Base):
    """Servidor HTTP real en un puerto libre, con el registro capturado en self.logs."""

    def setUp(self):
        super().setUp()
        self.srv.shutdown()          # se cambia por uno que cuenta las peticiones en curso
        self.srv.server_close()
        # El servidor escribe la línea "http" justo DESPUÉS de responder. Para que un test no lea
        # (ni cambie el nivel de log) a medias, pedir() espera a que el manejador termine del todo.
        self._en_curso = threading.Condition()
        self._activos = 0
        prueba = self

        class Contado(servidor.Manejador):
            def handle(self):
                with prueba._en_curso:
                    prueba._activos += 1
                try:
                    super().handle()
                finally:
                    with prueba._en_curso:
                        prueba._activos -= 1
                        prueba._en_curso.notify_all()

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Contado)
        self.puerto = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def sql(self, consulta, args=()):
        con = sqlite3.connect(self.db)
        try:
            return con.execute(consulta, args).fetchall()
        finally:
            con.close()

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
        h = {"Content-Type": "application/json"}
        h.update(cabeceras or {})
        c.request(metodo, ruta, body=datos, headers=h)
        r = c.getresponse()
        crudo = r.read()
        c.close()
        with self._en_curso:
            self._en_curso.wait_for(lambda: self._activos == 0, timeout=5)
        tipo = r.getheader("Content-Type", "")
        cuerpo = json.loads(crudo.decode()) if crudo and tipo.startswith("application/json") else crudo
        return r.status, cuerpo, r

    def fecha(self, dias):
        return time.strftime("%Y-%m-%d", time.localtime(time.time() + dias * DIA))

    def panel_manuales(self):
        return {e["id"]: e for e in self.pedir("GET", "/api/panel")[1]["eventos"] if e["manual"]}

    def esperar_repaso(self, rid):
        limite = time.time() + 15
        while time.time() < limite:
            if any(e["evento"] == "repaso_fin" and e["id"] == rid for e in self.eventos()):
                return
            time.sleep(0.05)
        self.fail("el repaso no terminó")


class PruebaRegistro(unittest.TestCase):
    def setUp(self):
        self.logs = []
        p = mock.patch.object(registro, "escribir", self.logs.append)
        p.start()
        self.addCleanup(p.stop)

    def test_formato_y_campos_fijos(self):
        with registro.contexto("abc12345", "n8n"):
            registro.info("prueba_evento", cuantos=3, texto="ñandú")
        self.assertEqual(len(self.logs), 1)
        self.assertIn('"nivel": "info"', self.logs[0])  # el runbook busca con esta forma exacta
        e = json.loads(self.logs[0])
        self.assertEqual((e["nivel"], e["evento"], e["id"], e["entrada"], e["cuantos"], e["texto"]),
                         ("info", "prueba_evento", "abc12345", "n8n", 3, "ñandú"))
        self.assertIsNotNone(datetime.fromisoformat(e["ts"]).utcoffset())  # hora local con desfase

    def test_nivel_minimo(self):
        for nivel_log, esperados in (("info", ["info", "warn", "error"]),
                                     ("warn", ["warn", "error"]),
                                     ("debug", ["debug", "info", "warn", "error"]),
                                     ("rarisimo", ["info", "warn", "error"])):
            self.logs.clear()
            with mock.patch.object(config, "NIVEL_LOG", nivel_log):
                for n in ("debug", "info", "warn", "error"):
                    registro.emitir(n, "x")
            self.assertEqual([json.loads(x)["nivel"] for x in self.logs], esperados, nivel_log)

    def test_un_fallo_del_registro_no_lanza(self):
        with mock.patch.object(registro, "escribir", side_effect=OSError("disco lleno")):
            registro.info("x", dato=object())  # no debe propagar


class PruebaAgendaFusionada(ApiBase):
    def test_tipos_nuevos(self):
        base = {"titulo": "algo", "modulo": "AD", "fecha": self.fecha(2)}
        for tipo in ("entrega", "examen", "evento", "tarea", "apunte", "ejercicio"):
            self.assertEqual(self.pedir("POST", "/api/manual", dict(base, tipo=tipo))[0], 201, tipo)
        self.assertEqual(self.pedir("POST", "/api/manual", dict(base, tipo="aviso"))[0], 400)
        tipos = {e["tipo"] for e in self.panel_manuales().values()}
        self.assertEqual(tipos, {"entrega", "examen", "evento", "tarea", "apunte", "ejercicio"})

    def test_importante(self):
        base = {"titulo": "x", "modulo": "DI", "tipo": "tarea", "fecha": self.fecha(1)}
        a = self.pedir("POST", "/api/manual", base)[1]["id"]
        b = self.pedir("POST", "/api/manual", dict(base, importante=True))[1]["id"]
        m = self.panel_manuales()
        self.assertEqual((m[a]["importante"], m[b]["importante"]), (False, True))
        self.assertEqual(self.pedir("POST", f"/api/manual/{b}", {"importante": False})[0], 200)
        self.assertEqual(self.pedir("POST", f"/api/manual/{a}", {"importante": True})[0], 200)
        m = self.panel_manuales()
        self.assertEqual((m[a]["importante"], m[b]["importante"]), (True, False))
        self.assertEqual(self.pedir("POST", f"/api/manual/{a}", {"importante": "si"})[0], 400)

    def test_bloque_sin_fecha(self):
        base = {"titulo": "sin fecha", "modulo": "AD", "tipo": "tarea"}
        con_fecha = self.pedir("POST", "/api/manual", dict(base, titulo="con fecha", fecha=self.fecha(2)))[1]["id"]
        ids = [self.pedir("POST", "/api/manual", dict(base, fecha=f))[1]["id"] for f in (None, "")]
        ids.append(self.pedir("POST", "/api/manual", base)[1]["id"])  # sin el campo fecha
        cero = panel.crear_manual(self.db, dict(base, fecha=None))
        con = sqlite3.connect(self.db)
        con.execute("UPDATE manual SET fecha = 0 WHERE id = ?", (cero,))
        con.commit()
        con.close()
        ids.append(cero)
        manuales = self.panel_manuales()
        for i in ids:
            self.assertIsNone(manuales[i]["fecha"])
            self.assertTrue(manuales[i]["sin_fecha"])
        self.assertFalse(manuales[con_fecha]["sin_fecha"])
        # van al final de la lista, después de todo lo que tiene fecha
        orden = [e["sin_fecha"] for e in self.pedir("GET", "/api/panel")[1]["eventos"]]
        self.assertEqual(orden, sorted(orden))
        # el calendario solo enseña lo que tiene fecha
        ahora = int(time.time())
        eventos = self.pedir("GET", f"/api/calendario?inicio={ahora - DIA}&fin={ahora + 20 * DIA}")[1]["eventos"]
        self.assertEqual([e["id"] for e in eventos], [con_fecha])
        # al marcarla como hecha deja de salir
        self.pedir("POST", f"/api/manual/{ids[0]}", {"hecho": True})
        self.assertNotIn(ids[0], self.panel_manuales())

    def test_edicion_completa(self):
        i = self.pedir("POST", "/api/manual", {"titulo": "Viejo", "modulo": "AD", "tipo": "evento",
                                               "fecha": self.fecha(1)})[1]["id"]
        cambios = {"titulo": "Nuevo", "modulo": "SGE", "tipo": "apunte", "fecha": self.fecha(3) + "T10:30",
                   "notas": "línea 1\nlínea 2 <b>x</b>", "importante": True}
        self.assertEqual(self.pedir("POST", f"/api/manual/{i}", cambios)[0], 200)
        e = self.panel_manuales()[i]
        self.assertEqual((e["titulo"], e["modulo"], e["tipo"], e["notas"], e["importante"]),
                         ("Nuevo", "SGE", "apunte", cambios["notas"], True))
        self.assertEqual(e["descripcion"], cambios["notas"])
        esperado = datetime.fromisoformat(cambios["fecha"]).timestamp()  # hora local del servidor
        self.assertEqual(datetime.fromisoformat(e["fecha"]).timestamp(), esperado)
        # sin hora: queda a las 23:59; vaciar la fecha la deja sin fecha
        self.pedir("POST", f"/api/manual/{i}", {"fecha": self.fecha(5)})
        self.assertEqual(datetime.fromisoformat(self.panel_manuales()[i]["fecha"]).astimezone().strftime("%H:%M"), "23:59")
        self.pedir("POST", f"/api/manual/{i}", {"fecha": None})
        self.assertTrue(self.panel_manuales()[i]["sin_fecha"])
        self.assertEqual(self.pedir("POST", f"/api/manual/{i}", {"fecha": "mañana"})[0], 400)
        self.assertEqual(self.pedir("POST", f"/api/manual/{i}", {"tipo": "aviso"})[0], 400)

    def test_respuesta_conserva_los_campos_de_siempre(self):
        self.pedir("POST", "/api/manual", {"titulo": "x", "modulo": "AD", "tipo": "evento", "fecha": self.fecha(1)})
        eventos = self.pedir("GET", "/api/panel")[1]["eventos"]
        self.assertTrue(eventos)
        for e in eventos:
            self.assertTrue(CLAVES_ANTIGUAS <= set(e), (CLAVES_ANTIGUAS - set(e), e["clave"]))

    def test_migracion_de_la_tabla_manual(self):
        os.remove(self.db)  # BD nueva con la tabla manual antigua (sin «importante»)
        for extra in ("-wal", "-shm"):
            if os.path.exists(self.db + extra):
                os.remove(self.db + extra)
        from estudio import bd
        bd._preparadas.discard(self.db)
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE manual (id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL, "
                    "modulo TEXT NOT NULL, tipo TEXT NOT NULL, fecha INTEGER NOT NULL, "
                    "notas TEXT NOT NULL DEFAULT '', hecho INTEGER NOT NULL DEFAULT 0)")
        con.execute("INSERT INTO manual(titulo, modulo, tipo, fecha) VALUES('vieja','AD','evento',?)",
                    (int(time.time()) + DIA,))
        con.commit()
        con.close()
        for _ in range(2):  # repetir no falla
            panel.abrir(self.db).close()
        self.assertEqual(self.sql("SELECT titulo, importante FROM manual"), [("vieja", 0)])
        self.assertIn("vieja", [e["titulo"] for e in self.pedir("GET", "/api/panel")[1]["eventos"]])

    def test_importar_agenda_conserva_tipos_e_importante(self):
        origen = os.path.join(self.tmp.name, "agenda.json")
        tareas = [
            {"id": "a1", "tipo": "tarea", "titulo": "Hacer ejercicios", "modulo": "ad", "fecha": "",
             "notas": "n", "hecha": False, "importante": True},
            {"id": "a2", "tipo": "apunte", "titulo": "Idea", "modulo": "sos", "fecha": "2030-01-01"},
        ]
        with open(origen, "w", encoding="utf-8") as f:
            json.dump({"tareas": tareas}, f)
        self.assertEqual(importar_agenda.importar(origen, self.db), 2)
        self.assertEqual(self.sql("SELECT tipo, modulo, fecha, importante FROM manual ORDER BY id"),
                         [("tarea", "AD", 0, 1), ("apunte", "Sostenibilidad", self.sql(
                             "SELECT fecha FROM manual WHERE id = 2")[0][0], 0)])


class PruebaHttpObservable(ApiBase):
    def test_request_id_generado_y_devuelto(self):
        _, _, r = self.pedir("GET", "/api/estado")
        rid = r.getheader("X-Request-Id")
        self.assertRegex(rid, r"^[0-9a-f]{8}$")
        self.assertNotEqual(rid, self.pedir("GET", "/api/estado")[2].getheader("X-Request-Id"))
        e = [x for x in self.eventos("http") if x["ruta"] == "/api/estado"][0]
        self.assertEqual(e["id"], rid)

    def test_request_id_recibido(self):
        _, _, r = self.pedir("GET", "/api/estado", cabeceras={"X-Request-Id": "abc-123_X.9"})
        self.assertEqual(r.getheader("X-Request-Id"), "abc-123_X.9")
        self.assertEqual(self.eventos("http")[-1]["id"], "abc-123_X.9")
        for malo in ("tiene espacios", "x" * 65, "a;b"):
            rid = self.pedir("GET", "/api/estado", cabeceras={"X-Request-Id": malo})[2].getheader("X-Request-Id")
            self.assertRegex(rid, r"^[0-9a-f]{8}$", malo)
        # también en errores y en POST
        _, _, r = self.pedir("GET", "/no/existe", cabeceras={"X-Request-Id": "r404"})
        self.assertEqual(r.getheader("X-Request-Id"), "r404")
        _, _, r = self.pedir("POST", "/api/manual", {"x": 1}, {"X-Request-Id": "r400"})
        self.assertEqual(r.getheader("X-Request-Id"), "r400")

    def test_evento_http_sin_query_ni_texto_de_busqueda(self):
        self.pedir("GET", "/api/buscar?q=secretoBusqueda&modulo=AD")
        e = [x for x in self.eventos("http") if x["ruta"] == "/api/buscar"][0]
        self.assertEqual((e["metodo"], e["estado"], e["q_len"]), ("GET", 200, len("secretoBusqueda")))
        self.assertIsInstance(e["ms"], (int, float))
        self.assertNotIn("secretoBusqueda", "".join(self.logs))
        self.assertNotIn("?", e["ruta"])
        self.pedir("GET", "/api/panel?dias=999")
        self.assertNotIn("dias=999", "".join(self.logs))

    def test_niveles_del_evento_http(self):
        self.pedir("GET", "/styles.css")
        self.pedir("GET", "/api/salud")
        self.assertEqual(self.eventos("http"), [])  # a nivel debug no salen con NIVEL_LOG=info
        with mock.patch.object(config, "NIVEL_LOG", "debug"):
            self.pedir("GET", "/styles.css")
            self.pedir("GET", "/api/salud")
        self.assertEqual([(e["nivel"], e["ruta"]) for e in self.eventos("http")],
                         [("debug", "/styles.css"), ("debug", "/api/salud")])
        self.pedir("GET", "/no/existe")
        self.assertEqual(self.eventos("http")[-1]["nivel"], "warn")
        with mock.patch.object(config, "UMBRAL_LENTO_MS", -1):
            self.pedir("GET", "/api/estado")
        self.assertTrue(self.eventos("http")[-1].get("lento"))

    def test_no_se_registran_cuerpos(self):
        self.pedir("POST", "/api/manual", {"titulo": "tituloUnico123", "modulo": "AD", "tipo": "evento",
                                           "fecha": self.fecha(1), "notas": "notasUnicas456"})
        todo = "".join(self.logs)
        self.assertNotIn("tituloUnico123", todo)
        self.assertNotIn("notasUnicas456", todo)

    def test_entrada_y_id_se_propagan_al_repaso(self):
        repo = os.path.join(self.tmp.name, "repo2")
        os.makedirs(os.path.join(repo, "AccesoDatos"))
        with open(os.path.join(repo, "AccesoDatos", "n.md"), "w", encoding="utf-8") as f:
            f.write("# Hola\nTexto de prueba.")
        casos = [(None, "boton"), ("n8n", "boton"), ("escritorio", "escritorio"), ("otra-cosa", "boton")]
        with mock.patch.object(config, "REPO_LOCAL", repo):
            for cabecera, esperada in casos:
                rid = "rep-" + esperada + str(len(self.logs))
                h = {"X-Request-Id": rid}
                if cabecera:
                    h["X-Estudio-Entrada"] = cabecera
                st, _, r = self.pedir("POST", "/api/actualizar", {}, h)
                self.assertEqual((st, r.getheader("X-Request-Id")), (202, rid))
                self.esperar_repaso(rid)
                propios = [e for e in self.eventos() if e["id"] == rid]
                nombres = [e["evento"] for e in propios]
                for esperado in ("http", "repaso_inicio", "indexado_fin", "repaso_fin"):
                    self.assertIn(esperado, nombres, (cabecera, nombres))
                self.assertEqual({e["entrada"] for e in propios}, {esperada}, cabecera)
                fin = [e for e in propios if e["evento"] == "indexado_fin"][0]
                self.assertGreaterEqual(fin["archivos"], 1)
                self.assertEqual(fin["errores"], 0)
                self.assertIn("duracion_ms", fin)
                self.assertIn("fragmentos", fin)

    def test_entradas_del_hilo_periodico(self):
        llamadas = []

        class Parar(Exception):
            pass

        def falso(id_=None, entrada="boton"):
            llamadas.append(entrada)
            if len(llamadas) == 3:
                raise Parar()

        with mock.patch.object(servidor, "ejecutar_indexado", falso), \
                mock.patch.object(config, "INTERVALO_MIN", 0):
            with self.assertRaises(Parar):
                servidor.bucle_indexado()
        self.assertEqual(llamadas, ["arranque", "programado", "programado"])

    def test_carpeta_de_apuntes_que_no_existe(self):
        with mock.patch.object(config, "REPO_LOCAL", os.path.join(self.tmp.name, "no_existe")):
            self.assertTrue(servidor.ejecutar_indexado("sinrepo"))
        self.assertIn("No encuentro la carpeta de apuntes", servidor.estado_run["error"])
        self.assertTrue(self.eventos("indexado_error"))
        servidor.estado_run["error"] = ""

    def test_estaticos_con_su_tipo(self):
        st, cuerpo, r = self.pedir("GET", "/favicon.svg")
        self.assertEqual((st, r.getheader("Content-Type")), (200, "image/svg+xml"))
        self.assertIn(b"<svg", cuerpo)
        self.assertLess(len(cuerpo), 20_000)          # vectorial: sin PNG incrustado
        self.assertNotIn(b"base64", cuerpo)
        for nombre, ancho in (("icono-192.png", 192), ("icono-512.png", 512), ("icono-maskable-512.png", 512)):
            st, cuerpo, r = self.pedir("GET", "/" + nombre)
            self.assertEqual((st, r.getheader("Content-Type")), (200, "image/png"))
            self.assertEqual(cuerpo[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(int.from_bytes(cuerpo[16:20], "big"), ancho)
        st, cuerpo, r = self.pedir("GET", "/manifest.webmanifest")
        self.assertEqual((st, r.getheader("Content-Type")), (200, "application/manifest+json"))
        m = json.loads(cuerpo)
        self.assertEqual((m["name"], m["short_name"], m["start_url"], m["scope"], m["display"]),
                         ("Estudio DAM", "Estudio", ".", ".", "standalone"))
        self.assertEqual((m["background_color"], m["theme_color"]), ("#1A1A1A", "#EE1515"))
        self.assertEqual([(i["src"], i["sizes"], i["purpose"]) for i in m["icons"]],
                         [("icono-192.png", "192x192", "any"), ("icono-512.png", "512x512", "any"),
                          ("icono-maskable-512.png", "512x512", "maskable")])
        html = self.pedir("GET", "/")[1].decode()
        for enlace in ('rel="icon" type="image/svg+xml" href="favicon.svg"',
                       'rel="apple-touch-icon" href="icono-192.png"', 'rel="manifest" href="manifest.webmanifest"'):
            self.assertIn(enlace, html)


class PruebaMetricas(ApiBase):
    def test_percentiles(self):
        valores = list(range(1, 101))
        self.assertEqual([metricas.percentil(valores, p) for p in (50, 95, 99)], [50, 95, 99])
        self.assertEqual(metricas.percentil([], 95), 0.0)
        self.assertEqual(metricas.percentil([7], 99), 7)

    def test_ventana_de_500(self):
        for i in range(600):
            metricas.registrar_http("GET", "/api/estado", 200, float(i))
        fila = [f for f in metricas.instantanea()["http"] if f["ruta"] == "/api/estado"][0]
        self.assertEqual((fila["cuenta"], fila["ventana"]), (600, 500))
        self.assertEqual(fila["p50_ms"], 349)  # solo cuentan las últimas 500 (100..599)

    def test_endpoint_metricas_con_etiquetas_fijas(self):
        i = self.pedir("POST", "/api/manual", {"titulo": "x", "modulo": "AD", "tipo": "evento",
                                               "fecha": self.fecha(1)})[1]["id"]
        self.pedir("POST", f"/api/manual/{i}", {"hecho": True})
        self.pedir("POST", "/api/manual/999", {"hecho": True})              # 404
        self.pedir("GET", "/api/buscar?q=algo")
        self.pedir("GET", "/api/panel?dias=7")
        self.pedir("GET", "/nada/raro/12345?x=1")
        st, m, _ = self.pedir("GET", "/api/metricas")
        self.assertEqual(st, 200)
        filas = {(f["metodo"], f["ruta"], f["estado"]): f for f in m["http"]}
        self.assertEqual(filas[("POST", "/api/manual", "2xx")]["cuenta"], 1)
        self.assertEqual(filas[("POST", "/api/manual/{id}", "2xx")]["cuenta"], 1)
        self.assertEqual(filas[("POST", "/api/manual/{id}", "4xx")]["cuenta"], 1)
        self.assertEqual(filas[("GET", "otra", "4xx")]["cuenta"], 1)
        for f in m["http"]:
            self.assertTrue({"p50_ms", "p95_ms", "p99_ms", "cuenta", "ventana"} <= set(f))
            self.assertNotIn("?", f["ruta"])
            self.assertNotRegex(f["ruta"], r"\d")  # ni ids ni números en las etiquetas
            self.assertIn(f["estado"], ("2xx", "3xx", "4xx", "5xx"))
        self.assertNotIn("algo", json.dumps(m))

class PruebaSalud(ApiBase):
    def setUp(self):
        super().setUp()
        self.ahora = time.time()
        p = mock.patch.object(salud, "ARRANQUE", self.ahora - 10)
        p.start()
        self.addCleanup(p.stop)

    def hace(self, minutos):
        return datetime.fromtimestamp(self.ahora - minutos * 60, tz=indexar.timezone.utc).isoformat(timespec="seconds")

    def poner(self, **estado):
        con = indexar.abrir_db(self.db)
        for k, v in estado.items():
            indexar.poner_estado(con, k, v)
        con.commit()
        con.close()

    def comprobar(self):
        return salud.comprobar(self.db, self.ahora)

    def test_recien_arrancado_es_ok_con_avisos(self):
        self.poner(ultimo_repaso="")  # la Base ya indexó: se simula que aún no
        cuerpo, codigo = self.comprobar()
        self.assertEqual((codigo, cuerpo["estado"]), (200, "ok"))
        c = cuerpo["comprobaciones"]
        self.assertEqual(set(c), {"bd", "apuntes", "indexado", "retos"})
        self.assertEqual([c[k]["estado"] for k in ("bd", "apuntes", "indexado", "retos")],
                         ["ok", "ok", "aviso", "aviso"])
        for v in c.values():
            self.assertTrue({"estado", "detalle", "edad_min"} <= set(v))

    def test_todo_reciente_es_ok(self):
        self.poner(ultimo_repaso=self.hace(9))
        cuerpo, codigo = self.comprobar()
        self.assertEqual((codigo, cuerpo["estado"]), (200, "ok"))
        self.assertEqual(cuerpo["comprobaciones"]["indexado"]["edad_min"], 9)

    def test_indexado_viejo_degrada(self):
        self.poner(ultimo_repaso=self.hace(150))
        self.assertEqual(self.comprobar()[0]["comprobaciones"]["indexado"]["estado"], "ok")  # 150 aún vale
        self.poner(ultimo_repaso=self.hace(200))
        cuerpo, codigo = self.comprobar()
        self.assertEqual((codigo, cuerpo["estado"]), (200, "degradado"))
        self.assertEqual(cuerpo["comprobaciones"]["indexado"]["estado"], "degradado")

    def test_sin_datos_tras_mucho_tiempo_degrada(self):
        self.poner(ultimo_repaso="")
        with mock.patch.object(salud, "ARRANQUE", self.ahora - 151 * 60):
            cuerpo, _ = self.comprobar()
        self.assertEqual(cuerpo["comprobaciones"]["indexado"]["estado"], "degradado")
        self.assertEqual(cuerpo["estado"], "degradado")

    def test_sin_carpeta_de_apuntes_degrada(self):
        with mock.patch.object(config, "REPO_LOCAL", os.path.join(self.tmp.name, "no_existe")):
            self.assertEqual(self.comprobar()[0]["comprobaciones"]["apuntes"]["estado"], "degradado")

    def test_jdk_ok_o_ausente(self):
        with mock.patch.dict(motor._jdk, {"info": {"ok": True, "version": "21.0.5", "mensaje": ""}}):
            self.assertEqual(self.comprobar()[0]["comprobaciones"]["retos"]["estado"], "ok")
        with mock.patch.dict(motor._jdk, {"info": {"ok": False, "version": None, "mensaje": "No encuentro un JDK"}}):
            r = self.comprobar()[0]
        self.assertEqual((r["comprobaciones"]["retos"]["estado"], r["estado"]), ("aviso", "ok"))  # avisa, no degrada
        self.assertIn("JDK", r["comprobaciones"]["retos"]["detalle"])

    def test_bd_que_no_abre_es_503(self):
        carpeta = os.path.join(self.tmp.name, "esto_es_una_carpeta")
        os.makedirs(carpeta)
        with mock.patch.object(config, "DB", carpeta):
            st, cuerpo, _ = self.pedir("GET", "/api/salud")
        self.assertEqual((st, cuerpo["estado"], cuerpo["comprobaciones"]["bd"]["estado"]), (503, "error", "error"))

    def test_endpoint_salud(self):
        self.poner(ultimo_repaso=self.hace(300))
        st, cuerpo, _ = self.pedir("GET", "/api/salud")
        self.assertEqual((st, cuerpo["estado"]), (200, "degradado"))  # degradado sigue siendo 200
        self.assertIn(cuerpo["comprobaciones"]["retos"]["estado"], ("aviso", "ok"))


if __name__ == "__main__":
    unittest.main()
