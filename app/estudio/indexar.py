"""Clona/actualiza el repo, extrae el texto de los archivos y lo indexa en SQLite FTS5."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone

from . import config, registro

MODULOS = {
    "AccesoDatos": "AD",
    "DesarrolloInterfaces": "DI",
    "PSP": "PSP",
    "DispositivosMoviles": "PMDM",
    "AppPilares": "PMDM",
    "SistemaGestionEmpresarial": "SGE",
    "IPPE": "IPPE",
    "Optativa_BigData": "BigData",
    "Sostenibilidad": "Sostenibilidad",
    "RetosProgramacion": "Retos",
    "Proyecto_Santander_5x8": "Proyectos",
}
EXCLUIDAS = {
    "Carteles_Vaticano", "Utilidades", "ClaudeSkills", ".claude", ".git",
    "AndroidStudio_DispMov_NO_USADO", "build", "bin", "obj", "node_modules",
    ".gradle", ".idea", ".vs", "__pycache__", "venv",
}
EXT_TEXTO = {".md", ".txt", ".java", ".cs", ".xaml", ".py", ".xml", ".php", ".html", ".sql", ".kt"}
EXT_DOC = {".pdf", ".docx", ".pptx"}
MAX_BYTES = 20 * 1024 * 1024
MAX_XML = 300 * 1024
TAM_FRAGMENTO = 1500
PREFIJO_SALLENET = "Sallenet/"
# Rutas que el indexado no gestiona ni borra (de versiones antiguas: Sallenet, subidas y notas de cuaderno).
PREFIJOS_PROPIOS = (PREFIJO_SALLENET, "Subidas/", "nota:")


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def modulo_de(ruta):
    partes = ruta.split("/")
    if len(partes) < 2:
        return "Otros"
    return MODULOS.get(partes[0], "Otros")


# ---------- base de datos ----------

def abrir_db(ruta_db):
    carpeta = os.path.dirname(os.path.abspath(ruta_db))
    os.makedirs(carpeta, exist_ok=True)
    con = sqlite3.connect(ruta_db, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
        CREATE TABLE IF NOT EXISTS archivos (
            ruta TEXT PRIMARY KEY, hash TEXT NOT NULL, modulo TEXT NOT NULL, nombre TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS errores (ruta TEXT PRIMARY KEY, mensaje TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS estado (clave TEXT PRIMARY KEY, valor TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS fragmentos USING fts5(
            texto, ruta UNINDEXED, modulo UNINDEXED, nombre UNINDEXED, n UNINDEXED,
            tokenize="unicode61 remove_diacritics 2");
    """)
    return con


def poner_estado(con, clave, valor):
    if not isinstance(valor, str):
        valor = json.dumps(valor, ensure_ascii=False)
    con.execute("INSERT INTO estado(clave, valor) VALUES(?, ?) "
                "ON CONFLICT(clave) DO UPDATE SET valor=excluded.valor", (clave, valor))


def leer_estado(con):
    return dict(con.execute("SELECT clave, valor FROM estado"))


# ---------- listados (git solo para listar un clon existente; nunca hay red) ----------

def _listar_git(repo):
    """Ruta -> hash de blob de git (git ls-files -s)."""
    salida = subprocess.run(["git", "-c", "safe.directory=*", "-C", repo, "ls-files", "-s", "-z"],
                            capture_output=True, check=True).stdout
    res = {}
    for ent in salida.split(b"\0"):
        if not ent:
            continue
        meta, _, ruta = ent.partition(b"\t")
        res[ruta.decode("utf-8", "replace")] = meta.split()[1].decode()
    return res


def _listar_local(repo):
    """Sin git: el 'hash' es tamaño + fecha de modificación."""
    res = {}
    for base, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d not in EXCLUIDAS]
        for f in files:
            completa = os.path.join(base, f)
            ruta = os.path.relpath(completa, repo).replace(os.sep, "/")
            try:
                st = os.stat(completa)
            except OSError:
                continue
            res[ruta] = hashlib.sha1(f"{st.st_size}-{st.st_mtime_ns}".encode()).hexdigest()
    return res


# ---------- extracción de texto ----------

def _leer_texto(ruta):
    with open(ruta, "rb") as f:
        datos = f.read()
    try:
        return datos.decode("utf-8")
    except UnicodeDecodeError:
        return datos.decode("latin-1")


def comprobar_zip(origen):
    """Rechaza un .docx/.pptx que se descomprima a demasiado (bomba de descompresión).
    `origen` es una ruta o un archivo abierto. Si no es un zip válido, ya lo dirá el lector."""
    try:
        with zipfile.ZipFile(origen) as z:
            infos = z.infolist()
    except zipfile.BadZipFile:
        return
    total = sum(i.file_size for i in infos)
    comprimido = sum(i.compress_size for i in infos)
    if total > config.MAX_DESCOMPRIMIDO:
        raise ValueError("El archivo se descomprime a más de 100 MB")
    if total / max(1, comprimido) > config.MAX_RATIO_ZIP:
        raise ValueError("El archivo tiene una proporción de compresión sospechosa")


def _leer_pdf(ruta):
    from pypdf import PdfReader
    lector = PdfReader(ruta)
    if len(lector.pages) > config.MAX_PAGINAS_PDF:
        raise ValueError(f"El PDF tiene más de {config.MAX_PAGINAS_PDF} páginas")
    return "\n\n".join((p.extract_text() or "") for p in lector.pages)


def _leer_docx(ruta):
    from docx import Document
    doc = Document(ruta)
    trozos = [p.text for p in doc.paragraphs if p.text.strip()]
    for tabla in doc.tables:
        for fila in tabla.rows:
            celdas = [c.text.strip() for c in fila.cells if c.text.strip()]
            if celdas:
                trozos.append(" | ".join(celdas))
    return "\n\n".join(trozos)


def _texto_forma(forma, trozos):
    if forma.has_text_frame and forma.text_frame.text.strip():
        trozos.append(forma.text_frame.text)
    if getattr(forma, "has_table", False) and forma.has_table:
        for fila in forma.table.rows:
            celdas = [c.text.strip() for c in fila.cells if c.text.strip()]
            if celdas:
                trozos.append(" | ".join(celdas))
    if hasattr(forma, "shapes"):  # grupo de formas
        for sub in forma.shapes:
            _texto_forma(sub, trozos)


def _leer_pptx(ruta):
    from pptx import Presentation
    pres = Presentation(ruta)
    trozos = []
    for diap in pres.slides:
        for forma in diap.shapes:
            _texto_forma(forma, trozos)
        if diap.has_notes_slide and diap.notes_slide.notes_text_frame is not None:
            nota = diap.notes_slide.notes_text_frame.text
            if nota.strip():
                trozos.append(nota)
    return "\n\n".join(trozos)


def extraer(completa, ext):
    if ext in (".docx", ".pptx"):
        comprobar_zip(completa)
    if ext == ".pdf":
        return _leer_pdf(completa)
    if ext == ".docx":
        return _leer_docx(completa)
    if ext == ".pptx":
        return _leer_pptx(completa)
    return _leer_texto(completa)


def trocear(texto, tam=TAM_FRAGMENTO):
    """Parte el texto en fragmentos de ~tam caracteres, cortando por párrafo si se puede."""
    texto = texto.replace("\x00", " ").replace("\r\n", "\n")
    parrafos = [p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()]
    piezas = []
    for p in parrafos:
        while len(p) > tam:  # párrafo gigante: cortar por salto de línea o espacio
            corte = max(p.rfind("\n", 0, tam), p.rfind(" ", 0, tam))
            if corte < tam // 2:
                corte = tam
            piezas.append(p[:corte].strip())
            p = p[corte:].strip()
        if p:
            piezas.append(p)
    fragmentos, actual = [], ""
    for p in piezas:
        if actual and len(actual) + len(p) + 2 > tam:
            fragmentos.append(actual)
            actual = p
        else:
            actual = f"{actual}\n\n{p}" if actual else p
    if actual:
        fragmentos.append(actual)
    return fragmentos


def _admitido(ruta, repo):
    """True si el archivo se indexa (extensión, carpeta y tamaño)."""
    partes = ruta.split("/")
    if any(p in EXCLUIDAS for p in partes[:-1]):
        return False
    # Revisión v3: lo oculto (.carpeta, .archivo) no se puede abrir desde el explorador (biblioteca lo
    # rechaza), así que tampoco se indexa; y «~$algo.docx» es el bloqueo temporal de Word, no un documento.
    if any(p.startswith(".") for p in partes) or partes[-1].startswith("~$"):
        return False
    ext = os.path.splitext(ruta)[1].lower()
    if ext not in EXT_TEXTO and ext not in EXT_DOC:
        return False
    try:
        tam = os.path.getsize(os.path.join(repo, ruta))
    except OSError:
        return False
    if tam > MAX_BYTES or (ext == ".xml" and tam > MAX_XML):
        return False
    return True


# ---------- indexado ----------

def indexar_uno(con, ruta, completa, modulo, h, existia=False):
    """Extrae, trocea e indexa un archivo (lo usan git y Sallenet)."""
    nombre = ruta.rsplit("/", 1)[-1]
    # Revisión v3: primero se lee el archivo (un PDF grande tarda segundos) y DESPUÉS se escribe en la BD;
    # antes el DELETE abría la transacción y la BD quedaba bloqueada mientras se extraía el texto.
    fragmentos, error = [], None
    try:
        ext = os.path.splitext(ruta)[1].lower()
        fragmentos = list(trocear(extraer(completa, ext)))
    except Exception as e:  # un archivo roto no para el indexado
        error = f"{type(e).__name__}: {e}"[:300]
    if existia:
        con.execute("DELETE FROM fragmentos WHERE ruta = ?", (ruta,))
    con.execute("DELETE FROM errores WHERE ruta = ?", (ruta,))
    if error is None:
        con.executemany("INSERT INTO fragmentos(texto, ruta, modulo, nombre, n) VALUES(?,?,?,?,?)",
                        [(frag, ruta, modulo, nombre, n) for n, frag in enumerate(fragmentos, 1)])
    else:
        con.execute("INSERT OR REPLACE INTO errores(ruta, mensaje) VALUES(?, ?)", (ruta, error))
    con.execute("INSERT OR REPLACE INTO archivos(ruta, hash, modulo, nombre) VALUES(?,?,?,?)",
                (ruta, h, modulo, nombre))


def indexar_carpeta(repo, db_path, usar_git=False):
    """Indexa de forma incremental. Devuelve (procesados, borrados, errores)."""
    t0 = time.monotonic()
    con = abrir_db(db_path)
    listado = _listar_git(repo) if usar_git else _listar_local(repo)
    actuales = {r: h for r, h in listado.items()
                if not r.startswith(PREFIJOS_PROPIOS) and _admitido(r, repo)}
    previos = {r: h for r, h in con.execute("SELECT ruta, hash FROM archivos")
               if not r.startswith(PREFIJOS_PROPIOS)}

    borrados = [r for r in previos if r not in actuales]
    for r in borrados:
        con.execute("DELETE FROM fragmentos WHERE ruta = ?", (r,))
        con.execute("DELETE FROM archivos WHERE ruta = ?", (r,))
        con.execute("DELETE FROM errores WHERE ruta = ?", (r,))

    procesados = 0
    for ruta, h in sorted(actuales.items()):
        if previos.get(ruta) == h:
            continue
        procesados += 1
        indexar_uno(con, ruta, os.path.join(repo, ruta), modulo_de(ruta), h, ruta in previos)
        # Revisión v3: antes se confirmaba cada 200 archivos (hasta ~30 s con PDFs) con la BD bloqueada para
        # escribir: crear una nota o una entrada del Calendario esperaba y podía acabar en 503. Ahora cada
        # archivo es una transacción corta (la lectura del archivo va fuera, en indexar_uno).
        con.commit()

    modulos = dict(con.execute("SELECT modulo, COUNT(*) FROM archivos GROUP BY modulo ORDER BY modulo"))
    poner_estado(con, "modulos", modulos)
    poner_estado(con, "archivos", str(sum(modulos.values())))
    poner_estado(con, "fragmentos", str(con.execute("SELECT COUNT(*) FROM fragmentos").fetchone()[0]))
    poner_estado(con, "ultimo_repaso", ahora())
    n_err = con.execute("SELECT COUNT(*) FROM errores").fetchone()[0]
    ms = round((time.monotonic() - t0) * 1000)
    poner_estado(con, "indexado_ms", str(ms))
    n_archivos, n_frag = sum(modulos.values()), int(con.execute(
        "SELECT COUNT(*) FROM fragmentos").fetchone()[0])
    con.commit()
    con.close()
    registro.info("indexado_fin", archivos=n_archivos, fragmentos=n_frag, errores=n_err,
                  procesados=procesados, borrados=len(borrados), duracion_ms=ms)
    return procesados, len(borrados), n_err


def ciclo_completo():
    """Lo que hace el servidor: indexar la carpeta local de apuntes (sin git ni red)."""
    carpeta = config.REPO_LOCAL
    if not carpeta or not os.path.isdir(carpeta):
        raise RuntimeError(f"No encuentro la carpeta de apuntes: {carpeta}")
    return indexar_carpeta(carpeta, config.DB, usar_git=False)


# ---------- búsqueda ----------

def _consulta_fts(q):
    """Cada palabra va entre comillas (con prefijo): la entrada del usuario nunca es sintaxis FTS5."""
    palabras = re.findall(r"\w+", q, re.UNICODE)
    return " ".join(f'"{p}"*' for p in palabras)


def _escapar(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def buscar(db_path, q, modulo="", limite=20):
    consulta = _consulta_fts(q)
    if not consulta:
        return []
    limite = max(1, min(int(limite), 100))
    sql = ("SELECT ruta, modulo, nombre, n, snippet(fragmentos, 0, char(2), char(3), '…', 28) "
           "FROM fragmentos WHERE fragmentos MATCH ?")
    args = [consulta]
    if modulo:
        sql += " AND modulo = ?"
        args.append(modulo)
    sql += " ORDER BY rank LIMIT ?"
    args.append(limite)
    con = sqlite3.connect(db_path, timeout=30)
    try:
        filas = con.execute(sql, args).fetchall()
    finally:
        con.close()
    resultados = []
    for ruta, mod, nombre, n, frag in filas:
        html = _escapar(frag).replace("\x02", "<mark>").replace("\x03", "</mark>")
        resultados.append({"ruta": ruta, "modulo": mod, "nombre": nombre, "n": n, "fragmento": html})
    return resultados


def main():
    ap = argparse.ArgumentParser(description="Indexa una carpeta local sin git (para pruebas).")
    ap.add_argument("--repo", required=True, help="Carpeta local a indexar")
    ap.add_argument("--db", default=config.DB, help="Ruta de la base de datos")
    a = ap.parse_args()
    proc, borr, err = indexar_carpeta(a.repo, a.db, usar_git=False)
    print(f"Procesados: {proc} - borrados: {borr} - con error: {err}")


if __name__ == "__main__":
    sys.exit(main())
