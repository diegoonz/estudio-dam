"""Base de las pruebas HTTP de Estudio DAM v3: BD, apuntes y datos de Retos temporales y servidor real en un
puerto libre. Sustituye a la Base de test_cuadernos.py (retirado a legacy/ con los cuadernos).

Nunca toca los datos reales: config.DATOS, DB, REPO_LOCAL, RETOS_DIR y RETOS_DATOS apuntan a la carpeta
temporal y el hilo de ticks del motor no se arranca."""
import http.client
import json
import os
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from estudio import config, indexar, metricas, motor, registro, servidor

ARCHIVOS = {
    "AccesoDatos/jdbc.md": "PreparedStatement evita la inyección SQL. Las transacciones usan commit y rollback.",
    "AccesoDatos/hibernate.md": "Hibernate es un ORM que mapea entidades a tablas.",
    "DesarrolloInterfaces/wpf.md": "WPF usa XAML y enlaces de datos con MVVM.",
    "SistemaGestionEmpresarial/odoo.md": "Odoo 19 tiene modelos, vistas y menús.",
    "Varios/suelto.md": "Apunte suelto de otra materia.",
}


class Base(unittest.TestCase):
    ARCHIVOS = ARCHIVOS

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "estudio.db")
        self.repo = os.path.join(self.tmp.name, "repo")
        for ruta, texto in self.ARCHIVOS.items():
            completa = os.path.join(self.repo, *ruta.split("/"))
            os.makedirs(os.path.dirname(completa), exist_ok=True)
            with open(completa, "w", encoding="utf-8") as f:
                f.write(texto)
        self.logs = []
        self.parches = [
            mock.patch.object(config, "DB", self.db),
            mock.patch.object(config, "DATOS", self.tmp.name),
            mock.patch.object(config, "REPO_LOCAL", self.repo),
            mock.patch.object(config, "REPO_DIR", self.repo),
            mock.patch.object(config, "RETOS_DIR", os.path.join(self.tmp.name, "RetosProgramacion")),
            mock.patch.object(config, "RETOS_DATOS", os.path.join(self.tmp.name, "retos")),
            mock.patch.object(registro, "escribir", self.logs.append),
        ]
        for p in self.parches:
            p.start()
        motor.olvidar()
        metricas.reiniciar()
        indexar.indexar_carpeta(self.repo, self.db)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), servidor.Manejador)
        self.puerto = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        motor.olvidar()
        for p in self.parches:
            p.stop()
        self.tmp.cleanup()

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None, binario=None):
        c = http.client.HTTPConnection("127.0.0.1", self.puerto, timeout=60)
        h = dict(cabeceras or {})
        if binario is not None:
            datos = binario
        elif cuerpo is not None:
            datos = json.dumps(cuerpo).encode()
            h.setdefault("Content-Type", "application/json")
        else:
            datos = None
        c.request(metodo, ruta, body=datos, headers=h)
        r = c.getresponse()
        crudo = r.read()
        c.close()
        if r.getheader("Content-Type", "").startswith("application/json"):
            return r.status, json.loads(crudo.decode()), r
        return r.status, crudo, r

    def eventos(self, nombre=None):
        todos = [json.loads(linea) for linea in self.logs]
        return [e for e in todos if nombre is None or e["evento"] == nombre]
