"""Explorador de los apuntes (carpeta local configurable, config.REPO_LOCAL).

v3: solo queda el origen «repo» (Apuntes); Sallenet, subidas, notas de cuaderno y Studio se retiraron.
Las rutas públicas son relativas a un origen; nunca se acepta una ruta absoluta.
"""
import mimetypes
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode

from . import bd, config, indexar
from .bd import ErrorApi

EXTENSIONES = ({".pdf", ".docx", ".pptx", ".txt", ".md"} | set(indexar.EXT_TEXTO) | {
    ".js", ".ts", ".json", ".css", ".c", ".cpp", ".h", ".gradle", ".yml", ".yaml", ".sh", ".ps1",
    '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.csv', '.xlsx', '.ods',
    '.odt', '.odp', '.zip', '.code-workspace', '.sln', '.csproj', '.htm', '.ipynb',
}) - {'.exe', '.dll', '.bat', '.cmd', '.com', '.msi'}
ORIGENES = {'repo': 'Apuntes'}


def _partes(ruta):
    if not isinstance(ruta, str) or len(ruta) > 2000 or '\\' in ruta or ':' in ruta or '\x00' in ruta:
        raise ErrorApi('Ruta de material no válida.')
    p = PurePosixPath(ruta)
    if p.is_absolute() or any(x in ('.', '..') or x.startswith('.') or x in indexar.EXCLUIDAS
                              for x in ruta.split('/') if x):
        raise ErrorApi('Ruta de material no válida.')
    return p.parts if ruta else ()


def _segura(base, ruta):
    raiz = Path(base).resolve()
    partes = _partes(ruta)
    actual = raiz
    for parte in partes:
        actual = actual / parte
        if actual.is_symlink():
            raise ErrorApi('No se permiten enlaces de archivos en el explorador.', 404)
    final = actual.resolve()
    if not final.is_relative_to(raiz):
        raise ErrorApi('Ruta fuera de los materiales.', 404)
    return final


def _url(modulo, origen, ruta):
    return 'api/biblioteca/archivo?' + urlencode(dict(modulo=modulo, origen=origen, ruta=ruta))


def _carpeta(nombre, modulo, origen, ruta):
    return dict(nombre=nombre, tipo='carpeta', modulo=modulo, origen=origen, ruta=ruta)


def _fisico(nombre, modulo, origen, ruta):
    return dict(nombre=nombre, tipo='archivo', modulo=modulo, origen=origen, ruta=ruta,
                extension=Path(nombre).suffix.lower(), url=_url(modulo, origen, ruta))


def _raices_repo(modulo):
    base = Path(config.REPO_LOCAL or config.REPO_DIR)
    if not base.is_dir():
        return []
    return sorted([p.name for p in base.iterdir() if not p.name.startswith('.')
                   and p.name not in indexar.EXCLUIDAS and not p.is_symlink()
                   and p.is_dir() and indexar.modulo_de(p.name + '/x') == modulo], key=str.casefold)


def _listar_repo(modulo, ruta):
    base = Path(config.REPO_LOCAL or config.REPO_DIR)
    raices = _raices_repo(modulo)
    if not ruta:
        if len(raices) == 1:
            ruta = raices[0]
        else:
            return [_carpeta(n, modulo, 'repo', n) for n in raices], ''
    partes = _partes(ruta)
    if not partes or partes[0] not in raices:
        raise ErrorApi('Esta carpeta no pertenece a la materia.', 404)
    carpeta = _segura(base, ruta)
    if not carpeta.is_dir():
        raise ErrorApi('La carpeta ya no está disponible.', 404)
    entradas = []
    for p in carpeta.iterdir():
        if p.name.startswith('.') or p.name in indexar.EXCLUIDAS or p.is_symlink():
            continue
        rel = '/'.join((*partes, p.name))
        if p.is_dir():
            entradas.append(_carpeta(p.name, modulo, 'repo', rel))
        elif p.is_file() and p.suffix.lower() in EXTENSIONES:
            entradas.append(_fisico(p.name, modulo, 'repo', rel))
    return entradas, ruta


def listar(con, modulo='', origen='', ruta=''):
    _partes(ruta)
    if origen and origen not in ORIGENES:
        raise ErrorApi('Origen de materiales no válido.')
    if not modulo:
        if origen or ruta:
            raise ErrorApi('Elige una materia antes de abrir una carpeta.')
        nombres = dict(bd.MODULOS_AUTO)
        nombres.update({m: nombres.get(m, m) for m, in con.execute('SELECT DISTINCT modulo FROM archivos') if m})
        base = Path(config.REPO_LOCAL or config.REPO_DIR)
        if base.is_dir():
            for p in base.iterdir():
                if p.is_dir() and not p.is_symlink() and not p.name.startswith('.') and p.name not in indexar.EXCLUIDAS:
                    m = indexar.modulo_de(p.name+'/x')
                    nombres.setdefault(m, m)
        cantidades = dict(con.execute('SELECT modulo,COUNT(*) FROM archivos GROUP BY modulo'))
        entradas = [dict(_carpeta(n, m, '', ''), cantidad=cantidades.get(m, 0))
                    for m, n in sorted(nombres.items(), key=lambda x: x[1].casefold())]
        return dict(modulo='', origen='', ruta='', entradas=entradas)
    entradas, ruta_real = _listar_repo(modulo, ruta if origen else '')
    entradas.sort(key=lambda e: (e['tipo'] != 'carpeta', e['nombre'].casefold()))
    return dict(modulo=modulo, origen=origen, ruta=ruta_real, entradas=entradas)


def archivo(con, modulo, origen, ruta):
    partes = _partes(ruta)
    if not partes or origen not in ORIGENES:
        raise ErrorApi('Archivo no disponible.', 404)
    if Path(ruta).suffix.lower() not in EXTENSIONES:
        raise ErrorApi('Este tipo de archivo no está disponible en el explorador.', 404)
    if partes[0] not in _raices_repo(modulo):
        raise ErrorApi('El archivo no pertenece a esta materia.', 404)
    p = _segura(config.REPO_LOCAL or config.REPO_DIR, ruta)
    if not p.is_file():
        raise ErrorApi('El archivo ya no está disponible; actualiza los materiales.', 404)
    if p.stat().st_size > 50 * 1024 * 1024:
        raise ErrorApi('El archivo supera el límite de descarga de 50 MB.', 413)
    ext = p.suffix.lower()
    inline = ext in {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg', '.html', '.htm', '.txt', '.md'}
    mime = mimetypes.guess_type(p.name)[0] or 'application/octet-stream'
    return p.read_bytes(), mime, p.name, inline
