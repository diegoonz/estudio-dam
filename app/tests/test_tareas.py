"""Pruebas de la barra de tareas del Calendario: /api/tareas y marcar como hecha.

v3: sin Sallenet; las tareas son las entradas apuntadas a mano de tipo entrega, tarea o ejercicio de clase."""
import time

try:
    from base_http import Base
except ImportError:  # si se descubre como paquete
    from tests.base_http import Base

DIA = 86400


class PruebaTareas(Base):
    def setUp(self):
        super().setUp()
        self.ahora = int(time.time())

    def apuntar(self, titulo, tipo, dias, modulo="PSP"):
        fecha = time.strftime("%Y-%m-%d", time.localtime(self.ahora + dias * DIA)) if dias is not None else ""
        codigo, r, _ = self.pedir("POST", "/api/manual", {"titulo": titulo, "modulo": modulo, "tipo": tipo, "fecha": fecha})
        self.assertEqual(codigo, 201, r)
        return f"manual:{r['id']}"

    def tareas(self):
        codigo, r, _ = self.pedir("GET", "/api/tareas")
        self.assertEqual(codigo, 200)
        return {t["clave"]: t for t in r["tareas"]}

    def test_lista_entregas_tareas_y_ejercicios_sin_examenes_ni_viejas(self):
        e = self.apuntar("Hoja 3 de procesos", "entrega", 3)
        t = self.apuntar("Repasar hilos", "tarea", 2)
        j = self.apuntar("Ejercicios de ficheros", "ejercicio", -2, "AD")
        self.apuntar("Examen de Odoo", "examen", 10, "SGE")
        self.apuntar("Muy vieja", "entrega", -200)
        self.apuntar("Idea suelta", "apunte", None, "Otros")
        lista = self.tareas()
        self.assertEqual(sorted(lista), sorted([e, t, j]))
        self.assertEqual(lista[j]["tipo"], "ejercicio")
        self.assertFalse(lista[j]["hecho"])

    def test_marcar_y_desmarcar(self):
        clave = self.apuntar("Práctica 2 WPF", "entrega", -2, "DI")
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"clave": clave, "hecho": True})[0], 200)
        self.assertTrue(self.tareas()[clave]["hecho"])
        # ya no sale como vencida en el panel
        self.assertNotIn(clave, [x["clave"] for x in self.pedir("GET", "/api/panel")[1]["eventos"]])
        self.pedir("POST", "/api/tareas/hecho", {"clave": clave, "hecho": False})
        self.assertFalse(self.tareas()[clave]["hecho"])
        self.assertIn(clave, [x["clave"] for x in self.pedir("GET", "/api/panel")[1]["eventos"]])

    def test_panel_sin_avisos_de_sallenet(self):
        r = self.pedir("GET", "/api/panel")[1]
        self.assertEqual(r["avisos"], [])

    def test_errores(self):
        clave = self.apuntar("Subir PDF", "entrega", 0, "IPPE")
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"clave": "assign:999", "hecho": True})[0], 404)
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"clave": "manual:999", "hecho": True})[0], 404)
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"clave": "manual:x", "hecho": True})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"clave": clave, "hecho": "sí"})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"hecho": True})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/tareas/hecho", {"clave": clave, "hecho": True},
                                    {"Origin": "https://malo.example"})[0], 403)
