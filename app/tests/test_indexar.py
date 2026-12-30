import os
import tempfile
import unittest

from docx import Document

from unittest import mock

from estudio import indexar, registro


class PruebaIndexar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = os.path.join(self.tmp.name, "repo")
        self.db = os.path.join(self.tmp.name, "estudio.db")
        self._archivo("AccesoDatos/notas.md", "# Persistencia\n\nConfiguración de la conexión con JDBC.")
        self._archivo("DispositivosMoviles/Main.java", "public class Main extends Activity { }")
        self._archivo("Utilidades/secreto.md", "Configuración secreta de utilidades.")
        ruta_docx = os.path.join(self.repo, "DesarrolloInterfaces", "tabla.docx")
        os.makedirs(os.path.dirname(ruta_docx))
        doc = Document()
        doc.add_paragraph("Introducción a WPF")
        tabla = doc.add_table(rows=1, cols=2)
        tabla.cell(0, 0).text = "Control"
        tabla.cell(0, 1).text = "Botonera"
        doc.save(ruta_docx)
        self.logs = []
        self.parche_log = mock.patch.object(registro, "escribir", self.logs.append)
        self.parche_log.start()
        indexar.indexar_carpeta(self.repo, self.db)

    def tearDown(self):
        self.parche_log.stop()
        self.tmp.cleanup()

    def _archivo(self, ruta, texto):
        completa = os.path.join(self.repo, *ruta.split("/"))
        os.makedirs(os.path.dirname(completa), exist_ok=True)
        with open(completa, "w", encoding="utf-8") as f:
            f.write(texto)

    def rutas(self, q, modulo=""):
        return {r["ruta"] for r in indexar.buscar(self.db, q, modulo)}

    def test_busca_con_y_sin_tildes(self):
        self.assertIn("AccesoDatos/notas.md", self.rutas("configuracion"))
        self.assertIn("AccesoDatos/notas.md", self.rutas("configuración"))

    def test_docx_con_tablas(self):
        self.assertIn("DesarrolloInterfaces/tabla.docx", self.rutas("wpf"))
        self.assertIn("DesarrolloInterfaces/tabla.docx", self.rutas("botonera"))

    def test_filtro_por_modulo(self):
        self.assertIn("DispositivosMoviles/Main.java", self.rutas("activity"))
        self.assertEqual(self.rutas("activity", "AD"), set())
        self.assertEqual(self.rutas("activity", "PMDM"), {"DispositivosMoviles/Main.java"})

    def test_excluidos_no_salen(self):
        self.assertFalse(any(r.startswith("Utilidades/") for r in self.rutas("secreta")))
        self.assertFalse(any(r.startswith("Utilidades/") for r in self.rutas("configuracion")))

    def test_ocultos_y_bloqueos_de_word_no_se_indexan(self):
        # Revisión v3: salían en Buscar pero el explorador los rechaza (400) al abrirlos.
        self._archivo("SistemaGestionEmpresarial/.sge_work/web.py", "palabraoculta = 1")
        self._archivo("IPPE/~$Plan.docx", "no es un docx")
        indexar.indexar_carpeta(self.repo, self.db)
        self.assertEqual(self.rutas("palabraoculta"), set())
        con = indexar.abrir_db(self.db)
        try:
            rutas = {r for r, in con.execute("SELECT ruta FROM archivos")}
            errores = {r for r, in con.execute("SELECT ruta FROM errores")}
        finally:
            con.close()
        self.assertNotIn("IPPE/~$Plan.docx", rutas | errores)
        self.assertNotIn("SistemaGestionEmpresarial/.sge_work/web.py", rutas)

    def test_entrada_rara_no_rompe(self):
        self.assertEqual(indexar.buscar(self.db, '"" OR ( NEAR *'), [])

    def test_incremental_y_borrado(self):
        os.remove(os.path.join(self.repo, "AccesoDatos", "notas.md"))
        proc, borr, _ = indexar.indexar_carpeta(self.repo, self.db)
        self.assertEqual((proc, borr), (0, 1))
        self.assertNotIn("AccesoDatos/notas.md", self.rutas("configuracion"))


if __name__ == "__main__":
    unittest.main()
