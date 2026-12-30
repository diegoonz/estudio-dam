# Copiado de Reto Diario (nucleo/cursos.py, proyecto propio) el 10-12-2026
# para Estudio DAM v3: así el servidor no importa código de fuera de la app. Cambios marcados con «v3».
"""Lectura de cursos.

Cada curso es una carpeta dentro de `cursos/` con:
  - curso.json        -> metadatos (id, nombre, lenguaje, descripcion, icono, color)
  - capitulos/*.md    -> un fichero Markdown por capítulo, en orden alfabético

Formato de un capítulo (ver README.md para el detalle):

    # Título del capítulo
    ra: RA1
    descripcion: Texto corto

    ## id-del-ejercicio | Título
    dificultad: Fácil
    tema: Variables

    ### enunciado
    ...
    ### test Nombre del test
    entrada:
    ```
    5
    ```
    contiene:
    - resultado: 25
"""

import json
import os
import re

CAMPOS_TEXTO = {"teoria", "enunciado", "extra", "ejemplo"}
CAMPOS_CODIGO = {"plantilla", "solucion", "arnes"}
XP_DIFICULTAD = {"facil": 30, "media": 50, "dificil": 80}

_cache = {"firma": None, "cursos": []}


def _sin_tildes(texto):
    return (texto.lower().replace("á", "a").replace("é", "e").replace("í", "i")
            .replace("ó", "o").replace("ú", "u"))


def _es_fence(linea):
    return linea.strip().startswith("```")


def _leer_fence(lineas, i):
    """Busca el siguiente bloque ``` desde i y devuelve (contenido, indice_siguiente)."""
    while i < len(lineas) and not _es_fence(lineas[i]):
        if lineas[i].strip():
            return "", i
        i += 1
    if i >= len(lineas):
        return "", i
    i += 1
    contenido = []
    while i < len(lineas) and not _es_fence(lineas[i]):
        contenido.append(lineas[i])
        i += 1
    return "\n".join(contenido), i + 1


def _leer_lista(lineas, i):
    items = []
    while i < len(lineas):
        linea = lineas[i].strip()
        if not linea.startswith("- "):
            break
        item = linea[2:]
        if len(item) >= 2 and item.startswith("`") and item.endswith("`"):
            item = item[1:-1]
        items.append(item)
        i += 1
    return items, i


def _parsear_test(nombre, lineas):
    test = {"nombre": nombre or "Test", "entrada": "", "contiene": [], "no_contiene": [],
            "patrones": [], "crear": {}, "ficheros": {}}
    i = 0
    while i < len(lineas):
        linea = lineas[i].strip()
        if not linea:
            i += 1
            continue
        m = re.match(r"^(entrada|crear\s+(\S+)):\s*$", linea)
        if m:
            bloque, i = _leer_fence(lineas, i + 1)
            if m.group(1) == "entrada":
                test["entrada"] = bloque + "\n" if bloque else ""
            else:
                test["crear"][m.group(2)] = bloque + "\n"
            continue
        m = re.match(r"^(contiene|no_contiene|patrones|fichero\s+(\S+)\s+contiene):\s*$", linea)
        if m:
            items, i = _leer_lista(lineas, i + 1)
            if m.group(2):
                test["ficheros"].setdefault(m.group(2), []).extend(items)
            else:
                test[m.group(1)].extend(items)
            continue
        i += 1
    return test


def _primer_codigo(lineas):
    for i, linea in enumerate(lineas):
        if _es_fence(linea):
            contenido, _ = _leer_fence(lineas, i)
            return contenido
    return "\n".join(lineas).strip()


def _cerrar_campo(ejercicio, campo, lineas):
    if campo is None or ejercicio is None:
        return
    clave = _sin_tildes(campo.split()[0]) if campo.split() else ""
    if clave == "test":
        nombre = campo[len(campo.split()[0]):].strip()
        ejercicio["tests"].append(_parsear_test(nombre, lineas))
    elif clave == "pistas":
        ejercicio["pistas"] = [l.strip()[2:] for l in lineas if l.strip().startswith("- ")]
    elif clave in CAMPOS_CODIGO:
        ejercicio[clave] = _primer_codigo(lineas)
    elif clave in CAMPOS_TEXTO:
        ejercicio[clave] = "\n".join(lineas).strip()


def parsear_capitulo(texto):
    lineas = texto.replace("\r\n", "\n").split("\n")
    capitulo = {"titulo": "", "ra": "", "descripcion": "", "ejercicios": []}
    ejercicio = None
    campo = None
    buffer = []
    en_fence = False
    en_meta = False

    for linea in lineas:
        if _es_fence(linea):
            en_fence = not en_fence
        if not en_fence and not _es_fence(linea):
            if linea.startswith("## "):
                _cerrar_campo(ejercicio, campo, buffer)
                cabecera = linea[3:].strip()
                ident, _, titulo = cabecera.partition("|")
                ejercicio = {"id": ident.strip(), "titulo": titulo.strip() or ident.strip(),
                             "dificultad": "Media", "tema": "", "ra": capitulo["ra"],
                             "teoria": "", "enunciado": "", "extra": "", "ejemplo": "",
                             "pistas": [], "plantilla": "", "solucion": "", "arnes": "",
                             "tests": []}
                capitulo["ejercicios"].append(ejercicio)
                campo, buffer, en_meta = None, [], True
                continue
            if linea.startswith("### ") and ejercicio is not None:
                _cerrar_campo(ejercicio, campo, buffer)
                campo, buffer, en_meta = linea[4:].strip(), [], False
                continue
            if linea.startswith("# ") and ejercicio is None:
                capitulo["titulo"] = linea[2:].strip()
                continue
            m = re.match(r"^([a-zA-Z_]+):\s*(.*)$", linea)
            if m and (ejercicio is None or en_meta):
                destino = capitulo if ejercicio is None else ejercicio
                destino[_sin_tildes(m.group(1))] = m.group(2).strip()
                continue
        if campo is not None:
            buffer.append(linea)
    _cerrar_campo(ejercicio, campo, buffer)
    return capitulo


def _firma(directorio):
    partes = []
    for raiz, _, ficheros in os.walk(directorio):
        for f in ficheros:
            ruta = os.path.join(raiz, f)
            try:
                partes.append((ruta, os.path.getmtime(ruta)))
            except OSError:
                pass
    return tuple(sorted(partes))


def _cargar_subejercicios(curso, carpeta):
    """Cada ejercicio de `capitulos/` es un TEMA. Su ejercicio es el sub-ejercicio 1 y en `subejercicios/*.md`
    están los demás (2, 3, 4…), enlazados con la línea `padre: <id del tema>`.

    Deja en el curso:
      - curso["ejercicios"]: los temas (como antes), cada uno con `subs` = lista ordenada de ids.
      - curso["subejercicios"]: todos los sub-ejercicios en orden de estudio.
      - curso["por_id"]: id -> ejercicio (temas y sub-ejercicios).
    """
    por_tema = {}
    if os.path.isdir(carpeta):
        for fichero in sorted(f for f in os.listdir(carpeta) if f.endswith(".md")):
            with open(os.path.join(carpeta, fichero), encoding="utf-8") as f:
                for ej in parsear_capitulo(f.read())["ejercicios"]:
                    por_tema.setdefault(ej.get("padre", ""), []).append(ej)

    curso["subejercicios"] = []
    curso["por_id"] = {}
    for tema in curso["ejercicios"]:
        subs = [tema] + por_tema.pop(tema["id"], [])
        tema["subs"] = [s["id"] for s in subs]
        for indice, sub in enumerate(subs, 1):
            if sub is not tema:
                for clave in ("numero", "curso", "capitulo", "capitulo_titulo", "ra"):
                    sub[clave] = tema[clave]
                sub["teoria"] = sub["teoria"] or tema["teoria"]
                sub["tema"] = sub.get("tema") or tema.get("tema", "")
                sub["xp"] = int(sub.get("xp") or XP_DIFICULTAD.get(_sin_tildes(sub["dificultad"]), 50))
            sub["tema_id"] = tema["id"]
            sub["tema_titulo"] = tema["titulo"]
            sub["indice"] = indice
            sub["total_subs"] = len(subs)
            curso["subejercicios"].append(sub)
            curso["por_id"][sub["id"]] = sub
    # Sub-ejercicios cuyo `padre` no existe: no se cargan, pero el validador los avisa.
    curso["huerfanos"] = [e for lista in por_tema.values() for e in lista]


def cargar_cursos(directorio):
    """Devuelve la lista de cursos (con capítulos y ejercicios). Se recarga si cambia algo."""
    if not os.path.isdir(directorio):
        return []
    firma = _firma(directorio)
    if firma == _cache["firma"]:
        return _cache["cursos"]

    cursos = []
    for nombre in sorted(os.listdir(directorio)):
        carpeta = os.path.join(directorio, nombre)
        meta_ruta = os.path.join(carpeta, "curso.json")
        if not os.path.isfile(meta_ruta):
            continue
        try:
            with open(meta_ruta, encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        curso = {"id": meta.get("id", nombre), "nombre": meta.get("nombre", nombre),
                 "lenguaje": meta.get("lenguaje", ""), "descripcion": meta.get("descripcion", ""),
                 "icono": meta.get("icono", "{ }"), "color": meta.get("color", "turquesa"),
                 "ejecutor": meta.get("ejecutor", ""), "capitulos": [], "ejercicios": []}
        carpeta_caps = os.path.join(carpeta, "capitulos")
        ficheros = sorted(f for f in os.listdir(carpeta_caps) if f.endswith(".md")) \
            if os.path.isdir(carpeta_caps) else []
        numero = 0
        for indice, fichero in enumerate(ficheros):
            with open(os.path.join(carpeta_caps, fichero), encoding="utf-8") as f:
                cap = parsear_capitulo(f.read())
            cap["indice"] = indice
            cap["id"] = os.path.splitext(fichero)[0]
            for ej in cap["ejercicios"]:
                numero += 1
                ej["numero"] = numero
                ej["curso"] = curso["id"]
                ej["capitulo"] = indice
                ej["capitulo_titulo"] = cap["titulo"]
                ej["ra"] = ej.get("ra") or cap.get("ra", "")
                ej["xp"] = int(ej.get("xp") or XP_DIFICULTAD.get(_sin_tildes(ej["dificultad"]), 50))
                curso["ejercicios"].append(ej)
            curso["capitulos"].append(cap)
        _cargar_subejercicios(curso, os.path.join(carpeta, "subejercicios"))
        cursos.append(curso)

    _cache["firma"] = firma
    _cache["cursos"] = cursos
    return cursos
