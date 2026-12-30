"""herramientas/migrar_datos_v3.py con una BD de prueba con la forma de la v2 (manual, bloc_notas, cuadernos,
notas de cuaderno y Sallenet). Comprueba que copia, no toca el origen, no duplica y hace copia previa."""
import hashlib
import importlib.util
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(RAIZ, "herramientas", "migrar_datos_v3.py")

V2 = """
CREATE TABLE manual (id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL, modulo TEXT NOT NULL,
    tipo TEXT NOT NULL, fecha INTEGER NOT NULL, notas TEXT NOT NULL DEFAULT '', hecho INTEGER NOT NULL DEFAULT 0,
    importante INTEGER NOT NULL DEFAULT 0);
CREATE TABLE cuadernos (id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL, modulo TEXT,
    icono TEXT NOT NULL DEFAULT 'libro', auto INTEGER NOT NULL DEFAULT 0, oculto INTEGER NOT NULL DEFAULT 0,
    creado TEXT NOT NULL, actualizado TEXT NOT NULL);
CREATE TABLE notas (id INTEGER PRIMARY KEY AUTOINCREMENT, cuaderno_id INTEGER NOT NULL, titulo TEXT NOT NULL,
    contenido TEXT NOT NULL DEFAULT '', origen TEXT NOT NULL DEFAULT 'manual', creada TEXT NOT NULL,
    actualizada TEXT NOT NULL);
CREATE TABLE bloc_notas (id INTEGER PRIMARY KEY AUTOINCREMENT, titulo TEXT NOT NULL DEFAULT '',
    texto TEXT NOT NULL DEFAULT '', modulo TEXT NOT NULL DEFAULT '', fijada INTEGER NOT NULL DEFAULT 0,
    fuente INTEGER NOT NULL DEFAULT 0, nota_id INTEGER, borrada TEXT, creado TEXT NOT NULL, actualizado TEXT NOT NULL);
CREATE TABLE sallenet_eventos (clave TEXT PRIMARY KEY, curso_id INTEGER, modulo TEXT, titulo TEXT, tipo TEXT,
    fecha INTEGER, primera_vez INTEGER);
CREATE TABLE sallenet_entregas (clave TEXT PRIMARY KEY, estado TEXT);
CREATE TABLE mensajes (id INTEGER PRIMARY KEY, texto TEXT);
"""


def cargar():
    spec = importlib.util.spec_from_file_location("migrar_datos_v3", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def huella(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class PruebaMigracion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.origen = os.path.join(self.tmp.name, "vps", "estudio.db")
        self.destino = os.path.join(self.tmp.name, "datos", "estudio.db")
        os.makedirs(os.path.dirname(self.origen))
        con = sqlite3.connect(self.origen)
        con.executescript(V2)
        t = "2026-11-20T10:00:00+00:00"
        con.executemany("INSERT INTO manual(titulo, modulo, tipo, fecha, notas, hecho, importante) VALUES(?,?,?,?,?,?,?)", [
            ("Examen AD", "AD", "examen", 1795500000, "Profe", 0, 1),
            ("Entrega WPF", "DI", "entrega", 1795600000, "", 1, 0),
            ("Idea", "Raro", "aviso", 0, "", 0, 0),  # módulo y tipo desconocidos
        ])
        con.executemany("INSERT INTO cuadernos(id, titulo, modulo, auto, creado, actualizado) VALUES(?,?,?,?,?,?)", [
            (1, "Acceso a Datos", "AD", 1, t, t), (2, "Repaso hilos", "PSP", 0, t, t)])
        con.executemany("INSERT INTO notas(cuaderno_id, titulo, contenido, origen, creada, actualizada) VALUES(?,?,?,?,?,?)", [
            (1, "JDBC", "PreparedStatement", "manual", t, t),
            (2, "Semáforos", "acquire/release", "chat", t, t),
            (1, "Espejo", "texto del bloc", "bloc", t, t),  # espejo de una nota del bloc: no se duplica
        ])
        con.executemany("INSERT INTO bloc_notas(titulo, texto, modulo, fijada, creado, actualizado, borrada) VALUES(?,?,?,?,?,?,?)", [
            ("Espejo", "texto del bloc", "AD", 1, t, t, None),
            ("Borrada", "x", "", 0, t, t, t),
        ])
        con.execute("INSERT INTO sallenet_eventos VALUES('assign:1', 1, 'PSP', 'Hoja 3', 'entrega', 1795700000, 0)")
        con.execute("INSERT INTO sallenet_entregas VALUES('assign:1', 'entregada')")
        con.commit()
        con.close()
        self.m = cargar()

    def correr(self, *args):
        with redirect_stdout(StringIO()) as salida:
            cuenta = self.m.main(["--destino", self.destino, *args])
        return cuenta, salida.getvalue()

    def filas(self, sql):
        con = sqlite3.connect(self.destino)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def test_copia_calendario_y_notas_sin_tocar_el_origen(self):
        antes = huella(self.origen)
        cuenta, _ = self.correr("--origen", self.origen, "--sin-sallenet")
        self.assertEqual(huella(self.origen), antes)
        self.assertFalse(os.path.exists(self.origen + "-wal"))
        self.assertEqual((cuenta["calendario"], cuenta["notas"]), (3, 3))
        self.assertEqual(self.filas("SELECT titulo, modulo, tipo, hecho, importante FROM manual ORDER BY id"), [
            ("Examen AD", "AD", "examen", 0, 1), ("Entrega WPF", "DI", "entrega", 1, 0), ("Idea", "Otros", "evento", 0, 0)])
        notas = {t: (m, f, json.loads(e)) for t, m, f, e in self.filas("SELECT titulo, modulo, fijada, etiquetas FROM bloc_notas")}
        self.assertEqual(notas["Espejo"], ("AD", 1, []))
        self.assertEqual(notas["JDBC"], ("AD", 0, ["cuaderno"]))  # cuaderno automático: sin su título
        self.assertEqual(notas["Semáforos"], ("PSP", 0, ["cuaderno", "repaso-hilos"]))
        self.assertNotIn("Borrada", notas)
        self.assertEqual(self.filas("SELECT COUNT(*) FROM manual WHERE notas='Venía de Sallenet'"), [(0,)])

    def test_repetir_no_duplica_y_hace_copia_previa(self):
        self.correr("--origen", self.origen, "--sin-sallenet")
        cuenta, salida = self.correr("--origen", self.origen, "--sin-sallenet")
        self.assertEqual((cuenta["calendario"], cuenta["notas"]), (0, 0))
        self.assertEqual((cuenta["calendario_repetidas"], cuenta["notas_repetidas"]), (3, 3))
        self.assertIn("Copia previa", salida)
        self.assertTrue(os.listdir(os.path.join(os.path.dirname(self.destino), "copias")))

    def test_simular_no_escribe(self):
        cuenta, salida = self.correr("--origen", self.origen, "--sin-sallenet", "--simular")
        self.assertEqual(cuenta["calendario"], 3)
        self.assertIn("SIMULACIÓN", salida)
        self.assertFalse(os.path.exists(self.destino))

    def test_sallenet_va_por_defecto(self):
        self.correr("--origen", self.origen)
        self.assertEqual(self.filas("SELECT titulo, modulo, tipo, hecho FROM manual WHERE notas='Venía de Sallenet'"),
                         [("Hoja 3", "PSP", "entrega", 1)])

    def test_panel_cache_del_escritorio(self):
        cache = os.path.join(self.tmp.name, "panel_cache.json")
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"guardado": "x", "panel": {"eventos": [
                {"manual": True, "titulo": "Examen SGE", "modulo": "SGE", "tipo": "examen",
                 "fecha": "2027-02-08T08:00:00+00:00", "notas": "", "hecho": False, "importante": True},
                {"manual": True, "titulo": "Sin fecha", "modulo": "AD", "tipo": "tarea", "fecha": None},
                {"manual": False, "titulo": "De Sallenet", "modulo": "PSP", "tipo": "entrega", "fecha": "2027-01-01"},
            ]}}, f)
        cuenta, _ = self.correr("--panel-cache", cache)
        self.assertEqual(cuenta["calendario"], 2)
        self.assertEqual(self.filas("SELECT titulo, importante, fecha > 0 FROM manual ORDER BY id"),
                         [("Examen SGE", 1, 1), ("Sin fecha", 0, 0)])

    def test_mismo_archivo_es_error(self):
        with self.assertRaises(SystemExit), redirect_stdout(StringIO()):
            import contextlib
            with contextlib.redirect_stderr(StringIO()):
                self.m.main(["--origen", self.origen, "--destino", self.origen])


if __name__ == "__main__":
    unittest.main()
