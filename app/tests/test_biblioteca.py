"""La biblioteca conserva carpetas y no permite salir de los materiales.

v3: solo el origen «repo» (la carpeta local de apuntes); Sallenet, subidas, notas y Studio se retiraron."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from estudio import biblioteca, config, indexar
from estudio.bd import ErrorApi


class BibliotecaTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / 'repo'
        (self.repo / 'DesarrolloInterfaces' / 'TEORIA' / 'Vacia').mkdir(parents=True)
        (self.repo / 'DesarrolloInterfaces' / 'TEORIA' / 'apuntes.md').write_text('Apuntes', encoding='utf-8')
        (self.repo / 'DesarrolloInterfaces' / '.env').write_text('no', encoding='utf-8')
        (self.repo / 'DesarrolloInterfaces' / 'lanzar.exe').write_bytes(b'no')
        (self.repo / 'AccesoDatos').mkdir()
        self.con = indexar.abrir_db(str(self.base / 'bd.sqlite'))
        self.addCleanup(self.con.close)
        self.parches = patch.multiple(config, REPO_LOCAL=str(self.repo))
        self.parches.start()
        self.addCleanup(self.parches.stop)

    def test_materias_y_jerarquia_real_incluyen_carpetas_vacias(self):
        materias = biblioteca.listar(self.con)['entradas']
        self.assertIn('DI', [m['modulo'] for m in materias])
        modulo = biblioteca.listar(self.con, 'DI')['entradas']
        self.assertEqual([x['nombre'] for x in modulo], ['TEORIA'])
        interiores = biblioteca.listar(self.con, 'DI', 'repo', 'DesarrolloInterfaces/TEORIA')['entradas']
        self.assertEqual([x['nombre'] for x in interiores], ['Vacia', 'apuntes.md'])

    def test_descarga_y_aislamiento_materia(self):
        contenido, mime, nombre, inline = biblioteca.archivo(self.con, 'DI', 'repo', 'DesarrolloInterfaces/TEORIA/apuntes.md')
        self.assertEqual(contenido, b'Apuntes')
        self.assertEqual(nombre, 'apuntes.md')
        self.assertTrue(inline)
        with self.assertRaises(ErrorApi):
            biblioteca.archivo(self.con, 'AD', 'repo', 'DesarrolloInterfaces/TEORIA/apuntes.md')

    def test_rutas_y_archivos_no_permitidos(self):
        for ruta in ['../secreto.txt', '/tmp/a', 'C:/a', 'DesarrolloInterfaces/../a',
                     'DesarrolloInterfaces/.env', 'DesarrolloInterfaces/lanzar.exe', 'a\\b']:
            with self.subTest(ruta=ruta), self.assertRaises(ErrorApi):
                biblioteca.archivo(self.con, 'DI', 'repo', ruta)

    def test_origenes_retirados_no_se_aceptan(self):
        for origen in ('sallenet', 'subidas', 'notas', 'studio'):
            with self.subTest(origen=origen):
                with self.assertRaises(ErrorApi):
                    biblioteca.listar(self.con, 'DI', origen)
                with self.assertRaises(ErrorApi):
                    biblioteca.archivo(self.con, 'DI', origen, 'Clase/tema.pdf')

    def test_materias_fijas_aunque_no_haya_carpeta(self):
        materias = {m['modulo']: m['nombre'] for m in biblioteca.listar(self.con)['entradas']}
        self.assertEqual(materias['SGE'], 'Sistemas de Gestión Empresarial')

    def test_enlaces_fuera_del_repo_no_se_descargan(self):
        destino = self.base/'privado.txt'
        destino.write_text('fuera', encoding='utf-8')
        enlace = self.repo/'DesarrolloInterfaces'/'enlace.txt'
        try:
            enlace.symlink_to(destino)
        except OSError:
            self.skipTest('El sistema no permite crear symlinks en esta sesión.')
        with self.assertRaises(ErrorApi):
            biblioteca.archivo(self.con, 'DI', 'repo', 'DesarrolloInterfaces/enlace.txt')


if __name__ == '__main__':
    unittest.main()
