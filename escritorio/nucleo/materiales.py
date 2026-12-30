"""Apertura de materiales desde el protocolo estudiodam://, sin ejecutar código."""

import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from urllib.parse import parse_qs, urlsplit

from . import api

# Las extensiones de código siempre van al editor, nunca a ShellExecute.
CODIGO = {".py", ".pyw", ".ps1", ".bat", ".cmd", ".sh", ".java", ".cs", ".xaml",
          ".xml", ".xsd", ".xsl", ".xslt", ".sql", ".kt", ".kts", ".js", ".mjs",
          ".cjs", ".ts", ".tsx", ".jsx", ".css", ".php", ".json", ".yaml", ".yml",
          ".txt", ".md", ".csv", ".log", ".ini", ".properties", ".code-workspace"}
DOCUMENTOS = {".pdf", ".docx", ".pptx", ".xlsx", ".odt", ".ods", ".odp", ".rtf",
              ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".html", ".htm", ".zip"}


def interpretar(enlace):
    if not isinstance(enlace, str) or len(enlace) > 10000 or any(c in enlace for c in "\r\n\0"):
        raise ValueError("Enlace de material no válido")
    u = urlsplit(enlace)
    if u.scheme != "estudiodam" or u.netloc != "archivo" or u.path not in ("", "/") or u.fragment:
        raise ValueError("Enlace de material no válido")
    q = parse_qs(u.query, keep_blank_values=True)
    if any(len(v) != 1 for v in q.values()):
        raise ValueError("Enlace de material ambiguo")
    if set(q) == {"api"}:
        return "api", api.validar_ruta_descarga(q["api"][0])
    if set(q) <= {"origen", "ruta", "modulo"} and q.get("origen") == ["repo"] and q.get("ruta"):
        return "repo", q["ruta"][0]
    raise ValueError("Enlace de material no válido")


def ruta_local(relativa, raiz=r"D:\ModulosDAM"):
    if not isinstance(relativa, str) or any(c in relativa for c in ':\0\r\n'):
        raise ValueError("Ruta de material no válida")
    partes = PurePosixPath(relativa.replace("\\", "/"))
    if partes.is_absolute() or not partes.parts or any(
            p in (".", "..") or p.startswith(".") or p.endswith((" ", ".")) or
            re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", p, re.I)
            for p in partes.parts):
        raise ValueError("Ruta de material no válida")
    base = Path(raiz).resolve()
    destino = base.joinpath(*partes.parts).resolve()
    if not destino.is_relative_to(base) or not destino.is_file():
        raise FileNotFoundError("El archivo no está disponible en tus apuntes locales")
    _extension_permitida(destino)
    return destino


def _extension_permitida(ruta):
    if Path(ruta).suffix.lower() not in CODIGO | DOCUMENTOS:
        raise ValueError("Este formato no se abre automáticamente; descárgalo desde la web")


def guardar_descarga(datos, nombre, carpeta, identidad):
    # Nunca se confía en la ruta ni en la extensión entregada por una cabecera.
    nombre = re.sub(r"[^\w. -]", "_", str(nombre).replace("\\", "/").split("/")[-1])
    nombre = nombre.strip(" .")[-140:]
    _extension_permitida(nombre)
    base = Path(carpeta).resolve()
    base.mkdir(parents=True, exist_ok=True)
    destino = base / (hashlib.sha256(identidad.encode("utf-8")).hexdigest()[:16] + "_" + nombre)
    if not destino.resolve().is_relative_to(base):
        raise ValueError("Destino de material no válido")
    fd, temporal = tempfile.mkstemp(prefix="material_", suffix=".tmp", dir=base)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(datos)
        os.replace(temporal, destino)
    finally:
        if os.path.exists(temporal):
            os.unlink(temporal)
    return destino


def _editor():
    for carpeta in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", ""),
                    os.environ.get("ProgramFiles(x86)", "")):
        if not carpeta:
            continue
        for relativa in ("Programs/Microsoft VS Code/Code.exe", "Microsoft VS Code/Code.exe"):
            candidato = Path(carpeta) / relativa
            if candidato.is_file():
                return str(candidato)
    return str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32/notepad.exe")


def abrir_archivo(ruta):
    ruta = Path(ruta).resolve()
    if not ruta.is_file():
        raise FileNotFoundError("No se encuentra el material")
    _extension_permitida(ruta)
    if ruta.suffix.lower() in CODIGO:
        editor = _editor()
        args = [editor, "--reuse-window", str(ruta)] if Path(editor).name.lower() == "code.exe" else [editor, str(ruta)]
        subprocess.Popen(args, shell=False)
    else:
        os.startfile(str(ruta))


def abrir(enlace, config, datos, servicio):
    """Resuelve un enlace validado y abre el material. Devuelve False si se cancela el acceso."""
    origen, ruta = interpretar(enlace)
    if origen == "repo":
        destino = ruta_local(ruta, config.get("carpeta_apuntes", r"D:\ModulosDAM"))
    else:
        descargado = servicio._con_acceso("material", "escritorio", lambda cliente: cliente.descargar(ruta))
        if descargado is None:
            return False
        contenido, nombre, _tipo = descargado
        destino = guardar_descarga(contenido, nombre, Path(datos) / "materiales", ruta)
    abrir_archivo(destino)
    return True
