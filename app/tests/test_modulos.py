"""Cimientos del rediseño v2: estáticos de la web, scripts de los módulos y registro de rutas
por módulo (estudio/rutas.py). Contrato: rediseno_css/CONTRATO_MODULOS.md."""
import os
import re
import time
import unittest

from estudio import config, metricas, rutas, servidor

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

MODULOS_WEB = ["hoy.js", "calendario_rapido.js", "notas.js", "retos.js", "recuperaciones.js"]


# Rutas de prueba: este archivo no es un módulo de PREFIJOS, así que puede usar /api/prueba.
@rutas.ruta("GET", "/api/prueba/eco/{id}")
def _eco(p):
    return {"id": p.params["id"], "q": p.query.get("q", "")}


@rutas.ruta("POST", "/api/prueba/guardar")
def _guardar(p):
    if not p.datos.get("texto"):
        raise rutas.ErrorApi("Falta el texto", 400)
    con = rutas.abrir_bd("prueba", "CREATE TABLE IF NOT EXISTS prueba_cosas (id INTEGER PRIMARY KEY, texto TEXT);")
    try:
        cur = con.execute("INSERT INTO prueba_cosas(texto) VALUES(?)", (p.datos["texto"],))
        con.commit()
        return {"id": cur.lastrowid}, 201
    finally:
        con.close()


@rutas.ruta("GET", "/api/prueba/archivo")
def _archivo(p):
    return rutas.Archivo(b"hola", "text/plain; charset=utf-8", "hola.txt")


class PruebaEstaticos(unittest.TestCase):
    def test_todos_los_estaticos_existen(self):
        for ruta, (nombre, _) in servidor.ESTATICOS.items():
            self.assertTrue(os.path.isfile(os.path.join(config.WEB_DIR, nombre)), f"{ruta} -> falta web/{nombre}")

    def test_index_solo_enlaza_estaticos_servidos(self):
        with open(os.path.join(config.WEB_DIR, "index.html"), encoding="utf-8") as f:
            html = f.read()
        locales = re.findall(r'<(?:script|link)[^>]+(?:src|href)="([^"#:]+)"', html)
        self.assertTrue(locales)
        for r in locales:
            self.assertIn("/" + r.lstrip("./"), servidor.ESTATICOS, f"index.html enlaza {r}, que no está en ESTATICOS")

    def test_modulos_cargados_con_defer_despues_de_app(self):
        with open(os.path.join(config.WEB_DIR, "index.html"), encoding="utf-8") as f:
            html = f.read()
        scripts = re.findall(r"<script([^>]*)>", html)
        orden = [re.search(r'src="([^"]+)"', s).group(1) for s in scripts if "src=" in s]
        self.assertEqual(orden, ["app.js"] + MODULOS_WEB)
        for s in scripts:
            self.assertIn("defer", s)

    def test_cada_modulo_web_se_registra(self):
        for nombre in MODULOS_WEB:
            with open(os.path.join(config.WEB_DIR, nombre), encoding="utf-8") as f:
                js = f.read()
            self.assertIn("EstudioApp", js, nombre)
            self.assertTrue(js.lstrip().startswith(("\"use strict\"", "//", "/*")), nombre)

    def test_la_maqueta_no_se_sirve(self):
        self.assertNotIn("/maqueta_v2.html", servidor.ESTATICOS)
        self.assertFalse(os.path.exists(os.path.join(config.WEB_DIR, "maqueta_v2.html")))


class PruebaRegistro(unittest.TestCase):
    def test_prefijo_obligatorio_por_modulo(self):
        def falsa(p):
            return {}
        falsa.__module__ = "estudio.notas"
        with self.assertRaises(ValueError):
            rutas.ruta("GET", "/api/retos/robado")(falsa)
        with self.assertRaises(ValueError):
            rutas.ruta("GET", "/api/notas/{id}")(falsa)  # /api/notas no es de ningún módulo

    def test_patrones_no_validos(self):
        with self.assertRaises(ValueError):
            rutas.ruta("GET", "/fuera/de/api")(lambda p: {})
        with self.assertRaises(ValueError):
            rutas.ruta("GET", "/api/prueba/{raro}")(lambda p: {})
        with self.assertRaises(ValueError):
            rutas.ruta("PUT", "/api/prueba/x")(lambda p: {})
        with self.assertRaises(ValueError):
            rutas.ruta("GET", "/api/prueba/eco/{id}")(lambda p: {})  # repetida

    def test_modulos_del_servidor_importados(self):
        import sys
        for m in rutas.MODULOS:
            self.assertIn(f"estudio.{m}", sys.modules)


class PruebaRutasHttp(Base):
    def test_get_con_parametros_y_query(self):
        codigo, r, _ = self.pedir("GET", "/api/prueba/eco/42?q=hola")
        self.assertEqual(codigo, 200)
        self.assertEqual(r, {"id": 42, "q": "hola"})

    def test_post_json_error_y_migracion_idempotente(self):
        self.assertEqual(self.pedir("POST", "/api/prueba/guardar", {})[0], 400)
        c1, r1, _ = self.pedir("POST", "/api/prueba/guardar", {"texto": "uno"})
        c2, r2, _ = self.pedir("POST", "/api/prueba/guardar", {"texto": "dos"})
        self.assertEqual((c1, c2), (201, 201))
        self.assertEqual(r2["id"], r1["id"] + 1)

    def test_error_devuelve_json_con_mensaje(self):
        codigo, r, _ = self.pedir("POST", "/api/prueba/guardar", {"texto": ""})
        self.assertEqual(codigo, 400)
        self.assertEqual(r, {"error": "Falta el texto"})

    def test_metodo_equivocado_y_ruta_desconocida(self):
        self.assertEqual(self.pedir("POST", "/api/prueba/eco/1", {})[0], 405)
        self.assertEqual(self.pedir("GET", "/api/prueba/guardar")[0], 405)
        self.assertEqual(self.pedir("GET", "/api/prueba/nada")[0], 404)

    def test_post_de_otro_origen_rechazado(self):
        codigo, _, _ = self.pedir("POST", "/api/prueba/guardar", {"texto": "x"}, cabeceras={"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(codigo, 403)

    def test_archivo(self):
        c = __import__("http.client").client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
        c.request("GET", "/api/prueba/archivo")
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.read(), b"hola")
        self.assertIn("attachment", r.getheader("Content-Disposition"))
        c.close()

    def test_metrica_con_plantilla_sin_ids(self):
        self.pedir("GET", "/api/prueba/eco/7")
        self.assertEqual(servidor.plantilla("/api/prueba/eco/7"), "/api/prueba/eco/{id}")
        # la métrica se apunta justo después de enviar la respuesta: se espera un poco
        rutas_http = []
        for _ in range(40):
            rutas_http = [x["ruta"] for x in metricas.instantanea()["http"]]
            if "/api/prueba/eco/{id}" in rutas_http:
                break
            time.sleep(0.05)
        self.assertIn("/api/prueba/eco/{id}", rutas_http)
        self.assertNotIn("/api/prueba/eco/7", rutas_http)

    def test_las_rutas_de_siempre_mandan(self):
        codigo, r, _ = self.pedir("GET", "/api/tareas")
        self.assertEqual(codigo, 200)
        self.assertIn("tareas", r)

    def test_estaticos_de_modulos_servidos(self):
        for nombre in MODULOS_WEB + ["styles.css", "biblioteca.css"]:
            c = __import__("http.client").client.HTTPConnection("127.0.0.1", self.puerto, timeout=10)
            c.request("GET", "/" + nombre)
            r = c.getresponse()
            r.read()
            self.assertEqual(r.status, 200, nombre)
            tipo = "javascript" if nombre.endswith(".js") else "text/css"
            self.assertIn(tipo, r.getheader("Content-Type"), nombre)
            c.close()


if __name__ == "__main__":
    unittest.main()
