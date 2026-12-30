"""Pruebas del bloc de notas (/api/bloc): CRUD, validación, idempotencia, papelera y etiquetas.

v3: sin cuadernos; «fuente» ya no hace nada (se acepta y se devuelve siempre falso)."""
import unittest

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base


class PruebaBloc(Base):
    def crear(self, **d):
        c, r, _ = self.pedir("POST", "/api/bloc", d)
        self.assertEqual(c, 201, r)
        return r["nota"]

    def test_crud_basico(self):
        n = self.crear(titulo=" Hilos ", texto="synchronized bloquea", modulo="PSP")
        self.assertEqual((n["titulo"], n["modulo"], n["fijada"], n["fuente"]), ("Hilos", "PSP", False, False))
        c, r, _ = self.pedir("GET", f"/api/bloc/{n['id']}")
        self.assertEqual(r["nota"]["texto"], "synchronized bloquea")
        c, r, _ = self.pedir("POST", f"/api/bloc/{n['id']}/guardar", {"fijada": True, "texto": "otro"})
        self.assertTrue(r["cambiado"])
        self.assertEqual((r["nota"]["fijada"], r["nota"]["texto"], r["nota"]["titulo"]), (True, "otro", "Hilos"))
        lista = self.pedir("GET", "/api/bloc?tipo=bloc")[1]["notas"]
        self.assertEqual([x["id"] for x in lista], [n["id"]])
        self.assertIn("extracto", lista[0])
        self.assertNotIn("texto", lista[0])

    def test_busqueda_sin_tildes_ni_mayusculas(self):
        # Revisión v3: «camb» no encontraba «Cámbialo» (LIKE de SQLite no quita tildes).
        n = self.crear(titulo="Árbol de HERENCIA", texto="Usa súper y Cámbialo. Año.", etiquetas=["programación"])
        for q in ("camb", "CÁMB", "super", "arbol", "herencia", "programacion", "año"):
            ids = [x["id"] for x in self.pedir("GET", "/api/bloc?q=" + __import__("urllib.parse").parse.quote(q))[1]["notas"]]
            self.assertEqual(ids, [n["id"]], q)
        self.assertEqual(self.pedir("GET", "/api/bloc?q=ano")[1]["notas"], [])  # la ñ no se pliega a n

    def test_guardado_idempotente(self):
        n = self.crear(titulo="A", texto="b")
        _, r1, _ = self.pedir("POST", f"/api/bloc/{n['id']}/guardar", {"titulo": "A", "texto": "b"})
        self.assertFalse(r1["cambiado"])
        self.assertEqual(r1["nota"]["actualizado"], n["actualizado"])

    def test_validacion(self):
        p = self.pedir
        self.assertEqual(p("POST", "/api/bloc", {"titulo": 5})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", {"modulo": "XX"})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", {"titulo": "x" * 201})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", {"texto": "x" * 50001})[0], 413)
        self.assertEqual(p("POST", "/api/bloc", {"etiquetas": 5})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", {"etiquetas": [1]})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", {"etiquetas": [f"e{i}" for i in range(13)]})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", {"fijada": "si"})[0], 400)
        self.assertEqual(p("POST", "/api/bloc", [1])[0], 400)
        self.assertEqual(p("GET", "/api/bloc/999")[0], 404)
        self.assertEqual(p("POST", "/api/bloc/999/guardar", {})[0], 404)
        self.assertEqual(p("GET", "/api/bloc?modulo=XX")[0], 400)
        self.assertEqual(p("GET", "/api/bloc?limite=abc")[0], 400)

    def test_busqueda_y_filtros(self):
        self.crear(titulo="Hilos", texto="wait y notify", modulo="PSP")
        self.crear(titulo="Menús", texto="while y switch")
        self.crear(titulo="Cien%", texto="porcentaje", modulo="AD")
        g = lambda q: [x["titulo"] for x in self.pedir("GET", "/api/bloc?tipo=bloc" + q)[1]["notas"]]
        self.assertEqual(sorted(g("")), ["Cien%", "Hilos", "Menús"])
        self.assertEqual(g("&q=notify"), ["Hilos"])
        self.assertEqual(g("&modulo=-"), ["Menús"])
        self.assertEqual(g("&modulo=AD"), ["Cien%"])
        self.assertEqual(g("&q=%25"), ["Cien%"])  # el % se busca literal
        self.assertEqual(g("&q=nada"), [])

    def test_fijadas_y_limite(self):
        a = self.crear(titulo="a")
        self.crear(titulo="b")
        self.pedir("POST", f"/api/bloc/{a['id']}/guardar", {"fijada": True})
        r = self.pedir("GET", "/api/bloc?fijadas=1&limite=4")[1]["notas"]
        self.assertEqual([x["id"] for x in r], [a["id"]])
        self.assertEqual(len(self.pedir("GET", "/api/bloc?tipo=bloc&limite=1")[1]["notas"]), 1)

    def test_papelera_y_deshacer(self):
        n = self.crear(titulo="x")
        self.assertEqual(self.pedir("POST", f"/api/bloc/{n['id']}/borrar", {})[0], 200)
        self.assertEqual(self.pedir("POST", f"/api/bloc/{n['id']}/borrar", {})[0], 200)  # repetir no falla
        self.assertEqual(self.pedir("GET", f"/api/bloc/{n['id']}")[0], 404)
        self.assertEqual(self.pedir("GET", "/api/bloc?tipo=bloc")[1]["notas"], [])
        self.assertEqual(self.pedir("POST", f"/api/bloc/{n['id']}/restaurar", {})[0], 200)
        self.assertEqual(self.pedir("GET", f"/api/bloc/{n['id']}")[0], 200)

    def test_fuente_ya_no_hace_nada(self):
        n = self.crear(titulo="Hilos", texto="t", modulo="PSP", fuente=True)
        self.assertFalse(n["fuente"])
        lista = self.pedir("GET", "/api/bloc")[1]["notas"]
        self.assertEqual([x["tipo"] for x in lista], ["bloc"])

    def test_etiquetas(self):
        a = self.crear(titulo="Hilos", texto="t", modulo="PSP", etiquetas=["#Examen", " repaso rápido ", "examen"])
        self.assertEqual(a["etiquetas"], ["examen", "repaso-rápido"])
        b = self.crear(titulo="Ficheros", texto="t", modulo="AD", etiquetas="examen, java")
        self.assertEqual(b["etiquetas"], ["examen", "java"])
        self.crear(titulo="Suelta", texto="nada")
        ids = lambda q: sorted(x["id"] for x in self.pedir("GET", "/api/bloc" + q)[1]["notas"])
        self.assertEqual(ids("?etiqueta=examen"), sorted([a["id"], b["id"]]))
        self.assertEqual(ids("?etiqueta=%23Java"), [b["id"]])
        self.assertEqual(ids("?etiqueta=exam"), [])  # etiqueta exacta, no prefijo
        self.assertEqual(ids("?q=java"), [b["id"]])  # la búsqueda también mira las etiquetas
        self.assertEqual(ids("?etiqueta=examen&modulo=AD"), [b["id"]])
        r = self.pedir("GET", "/api/bloc/etiquetas")[1]["etiquetas"]
        self.assertEqual(r, [{"etiqueta": "examen", "n": 2}, {"etiqueta": "java", "n": 1},
                             {"etiqueta": "repaso-rápido", "n": 1}])
        # cambiar y quitar
        c, g, _ = self.pedir("POST", f"/api/bloc/{a['id']}/guardar", {"etiquetas": []})
        self.assertEqual((c, g["nota"]["etiquetas"], g["cambiado"]), (200, [], True))
        self.pedir("POST", f"/api/bloc/{b['id']}/borrar")
        self.assertEqual(self.pedir("GET", "/api/bloc/etiquetas")[1]["etiquetas"], [])

    def test_metodo_no_permitido(self):
        self.assertEqual(self.pedir("GET", "/api/bloc/1/guardar")[0], 405)


if __name__ == "__main__":
    unittest.main()
