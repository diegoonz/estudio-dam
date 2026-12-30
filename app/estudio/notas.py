"""Notas: bloc de notas por asignatura (#/notas) y nota rápida. API bajo /api/bloc.

Datos: tabla propia `bloc_notas` (título, texto, asignatura opcional, fijada, etiquetas, fechas y `borrada`
para la papelera). Un borrado es blando: `restaurar` lo deshace y la papelera se vacía sola a los 30 días.

v3 (10-12-2026): sin cuadernos. Se quitan el «espejo» de la nota como fuente de un cuaderno y la mezcla con
las notas de cuaderno (esas se pasan al bloc con herramientas/migrar_datos_v3.py). Se añaden etiquetas
(`?etiqueta=` filtra; GET /api/bloc/etiquetas las lista con su cuenta). El campo `fuente` se conserva en la
BD por compatibilidad, pero ya no hace nada y siempre se devuelve falso.

Patrón de rutas: ver estudio/rutas.py.
"""
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

from . import bd, registro
from .rutas import ErrorApi, abrir_bd, anadir_columna, ruta

SQL = """
CREATE TABLE IF NOT EXISTS bloc_notas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    titulo TEXT NOT NULL DEFAULT '', texto TEXT NOT NULL DEFAULT '',
    modulo TEXT NOT NULL DEFAULT '', fijada INTEGER NOT NULL DEFAULT 0, fuente INTEGER NOT NULL DEFAULT 0,
    nota_id INTEGER, borrada TEXT, creado TEXT NOT NULL, actualizado TEXT NOT NULL,
    etiquetas TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS ix_bloc_notas_act ON bloc_notas(borrada, actualizado);
"""
MAX_ETIQUETAS = 12
MAX_ETIQUETA = 30

MAX_TITULO = 200
MAX_TEXTO = 50000
MAX_LISTA = 300
DIAS_PAPELERA = 30
EXTRACTO = 260
CUERPO_MAX = 256 * 1024          # 50 000 caracteres con tildes caben de sobra
MODULOS = bd.MODULOS


# ---------- utilidades ----------

def _ahora():
    return bd.ahora()


def abrir():
    """Conexión con la tabla del bloc lista (también la columna `etiquetas` en BD de la v2)."""
    con = abrir_bd("bloc", SQL)
    try:
        con.create_function("pliega", 1, pliega, deterministic=True)
        anadir_columna(con, "bloc_notas", "etiquetas", "TEXT NOT NULL DEFAULT '[]'")
    except Exception:
        con.close()
        raise
    return con


def pliega(texto):
    """Texto para comparar sin mayúsculas ni tildes («Cámbialo» -> «cambialo»; la ñ se queda).
    Revisión v3: LIKE de SQLite no quita tildes, así que «camb» no encontraba «Cámbialo»."""
    if not isinstance(texto, str):
        return texto
    salida = []
    for c in unicodedata.normalize("NFD", texto.casefold()):
        if unicodedata.combining(c):
            if c == "̃" and salida and salida[-1] == "n":  # la tilde de la ñ sí cuenta
                salida[-1] = "ñ"
            continue
        salida.append(c)
    return "".join(salida)


def limpiar_etiqueta(v):
    """Etiqueta normalizada: minúsculas, sin # ni espacios en los bordes, espacios -> guion."""
    if not isinstance(v, str):
        raise ErrorApi("Cada etiqueta debe ser un texto", 400)
    t = re.sub(r"\s+", "-", v.strip().lstrip("#").strip().lower())
    t = re.sub(r"[^\w\-.+]", "", t)[:MAX_ETIQUETA]
    return t


def _etiquetas(v):
    if v is None or v == "":
        return []
    if isinstance(v, str):
        v = [x for x in re.split(r"[,;]", v)]
    if not isinstance(v, list):
        raise ErrorApi("«etiquetas» debe ser una lista de textos", 400)
    salida = []
    for x in v:
        t = limpiar_etiqueta(x)
        if t and t not in salida:
            salida.append(t)
    if len(salida) > MAX_ETIQUETAS:
        raise ErrorApi(f"Como mucho {MAX_ETIQUETAS} etiquetas por nota", 400)
    return salida


def _leer_etiquetas(texto):
    try:
        v = json.loads(texto or "[]")
        return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []
    except ValueError:
        return []


def _dict(datos):
    if not isinstance(datos, dict):
        raise ErrorApi("El cuerpo debe ser un objeto JSON", 400)
    return datos


def _titulo(v):
    if not isinstance(v, str):
        raise ErrorApi("El título debe ser un texto", 400)
    v = v.strip()
    if len(v) > MAX_TITULO:
        raise ErrorApi(f"El título es demasiado largo (máximo {MAX_TITULO} caracteres)", 400)
    return v


def _texto(v):
    if not isinstance(v, str):
        raise ErrorApi("El texto debe ser un texto", 400)
    if len(v) > MAX_TEXTO:
        raise ErrorApi(f"La nota es demasiado larga (máximo {MAX_TEXTO} caracteres)", 413)
    return v.replace("\r\n", "\n").replace("\r", "\n")


def _modulo(v):
    if v is None or v == "":
        return ""
    if not isinstance(v, str) or v not in MODULOS:
        raise ErrorApi("Esa asignatura no existe", 400)
    return v


def _booleano(v, nombre):
    if isinstance(v, bool) or v in (0, 1):
        return 1 if v else 0
    raise ErrorApi(f"«{nombre}» debe ser verdadero o falso", 400)


def _id_nota(p):
    return p.params["id"]


def _extracto(texto):
    plano = " ".join((texto or "").split())
    return plano if len(plano) <= EXTRACTO else plano[:EXTRACTO - 1].rstrip() + "…"


def _titulo_espejo(titulo, texto):
    if titulo:
        return titulo
    for linea in (texto or "").splitlines():
        if linea.strip():
            return linea.strip().lstrip("#").strip()[:80] or "Nota sin título"
    return "Nota sin título"


def _nota_json(f, completa=True):
    d = {"id": f["id"], "tipo": "bloc", "titulo": f["titulo"], "modulo": f["modulo"],
         "fijada": bool(f["fijada"]), "fuente": False, "etiquetas": _leer_etiquetas(f["etiquetas"]),
         "creado": f["creado"], "actualizado": f["actualizado"]}
    if completa:
        d["texto"] = f["texto"]
    else:
        d["extracto"] = _extracto(f["texto"])
    return d


def _leer(con, nid, incluir_borradas=False):
    f = con.execute("SELECT * FROM bloc_notas WHERE id=?", (nid,)).fetchone()
    if not f or (f["borrada"] and not incluir_borradas):
        raise ErrorApi("No existe esa nota", 404)
    return f


def _purgar_papelera(con):
    limite = (datetime.now(timezone.utc) - timedelta(days=DIAS_PAPELERA)).isoformat(timespec="seconds")
    # Revisión v3: solo se escribe si hay algo que purgar (un DELETE sin filas también pide el cerrojo de
    # escritura, y así abrir la lista de notas nunca espera a otra escritura).
    if con.execute("SELECT 1 FROM bloc_notas WHERE borrada IS NOT NULL AND borrada < ? LIMIT 1", (limite,)).fetchone():
        con.execute("DELETE FROM bloc_notas WHERE borrada IS NOT NULL AND borrada < ?", (limite,))


# ---------- rutas ----------

def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@ruta("GET", "/api/bloc")
def listar(p):
    """Notas del bloc. Query: q (texto, también busca en etiquetas), modulo ("" todas, "-" sin asignatura,
    o una asignatura), etiqueta, fijadas=1, limite (1-300). `tipo=bloc` se acepta por compatibilidad."""
    q = (p.query.get("q") or "").strip()[:100]
    modulo = p.query.get("modulo") or ""
    if modulo not in ("", "-") and modulo not in MODULOS:
        raise ErrorApi("Esa asignatura no existe", 400)
    etiqueta = limpiar_etiqueta(p.query.get("etiqueta") or "")
    try:
        limite = max(1, min(MAX_LISTA, int(p.query.get("limite") or MAX_LISTA)))
    except ValueError:
        raise ErrorApi("«limite» debe ser un número", 400)
    solo_fijadas = p.query.get("fijadas") == "1"
    con = abrir()
    try:
        _purgar_papelera(con)
        con.commit()
        cond, arg = ["borrada IS NULL"], []
        if modulo == "-":
            cond.append("modulo=''")
        elif modulo:
            cond.append("modulo=?")
            arg.append(modulo)
        if solo_fijadas:
            cond.append("fijada=1")
        if etiqueta:
            cond.append("etiquetas LIKE ? ESCAPE '\\'")
            arg.append(_like(json.dumps(etiqueta, ensure_ascii=False)))
        if q:
            cond.append("(pliega(titulo) LIKE ? ESCAPE '\\' OR pliega(texto) LIKE ? ESCAPE '\\' "
                        "OR pliega(etiquetas) LIKE ? ESCAPE '\\')")
            arg += [_like(pliega(q))] * 3
        filas = [_nota_json(f, completa=False) for f in con.execute(
            f"SELECT * FROM bloc_notas WHERE {' AND '.join(cond)} ORDER BY actualizado DESC, id DESC LIMIT ?",
            (*arg, limite))]
        registro.info("bloc_listado", n=len(filas), con_q=bool(q), modulo=modulo or None, con_etiqueta=bool(etiqueta))
        return {"notas": filas, "total": len(filas)}
    finally:
        con.close()


@ruta("GET", "/api/bloc/etiquetas")
def etiquetas(p):
    """Todas las etiquetas en uso con su número de notas (sin las de la papelera)."""
    con = abrir()
    try:
        cuenta = {}
        for (texto,) in con.execute("SELECT etiquetas FROM bloc_notas WHERE borrada IS NULL"):
            for t in _leer_etiquetas(texto):
                cuenta[t] = cuenta.get(t, 0) + 1
        return {"etiquetas": [{"etiqueta": t, "n": n} for t, n in sorted(cuenta.items(), key=lambda x: (-x[1], x[0]))]}
    finally:
        con.close()


@ruta("GET", "/api/bloc/{id}")
def leer(p):
    con = abrir()
    try:
        return {"nota": _nota_json(_leer(con, _id_nota(p)))}
    finally:
        con.close()


@ruta("POST", "/api/bloc", maximo=CUERPO_MAX)
def crear(p):
    d = _dict(p.datos)
    titulo = _titulo(d.get("titulo", ""))
    texto = _texto(d.get("texto", ""))
    modulo = _modulo(d.get("modulo"))
    fijada = _booleano(d.get("fijada", False), "fijada")
    etiq = _etiquetas(d.get("etiquetas"))
    con = abrir()
    try:
        ts = _ahora()
        nid = con.execute("INSERT INTO bloc_notas(titulo, texto, modulo, fijada, fuente, etiquetas, creado, actualizado) "
                          "VALUES(?,?,?,?,0,?,?,?)",
                          (titulo, texto, modulo, fijada, json.dumps(etiq, ensure_ascii=False), ts, ts)).lastrowid
        con.commit()
        registro.info("bloc_creada", id=nid, modulo=modulo or None, etiquetas=len(etiq), chars=len(texto))
        return {"nota": _nota_json(_leer(con, nid))}, 201
    finally:
        con.close()


@ruta("POST", "/api/bloc/{id}/guardar", maximo=CUERPO_MAX)
def guardar(p):
    """Actualización parcial: solo cambian las claves que llegan. Idempotente: si nada cambia no se toca
    `actualizado` (el guardado automático puede repetirse sin efectos)."""
    d = _dict(p.datos)
    con = abrir()
    try:
        f = _leer(con, _id_nota(p))
        actual = {"titulo": f["titulo"], "texto": f["texto"], "modulo": f["modulo"], "fijada": f["fijada"],
                  "etiquetas": _leer_etiquetas(f["etiquetas"])}
        nuevo = dict(actual)
        if "titulo" in d:
            nuevo["titulo"] = _titulo(d["titulo"])
        if "texto" in d:
            nuevo["texto"] = _texto(d["texto"])
        if "modulo" in d:
            nuevo["modulo"] = _modulo(d["modulo"])
        if "fijada" in d:
            nuevo["fijada"] = _booleano(d["fijada"], "fijada")
        if "etiquetas" in d:
            nuevo["etiquetas"] = _etiquetas(d["etiquetas"])
        cambios = [k for k in nuevo if nuevo[k] != actual[k]]
        if cambios:
            con.execute("UPDATE bloc_notas SET titulo=?, texto=?, modulo=?, fijada=?, etiquetas=?, actualizado=? "
                        "WHERE id=?", (nuevo["titulo"], nuevo["texto"], nuevo["modulo"], nuevo["fijada"],
                                       json.dumps(nuevo["etiquetas"], ensure_ascii=False), _ahora(), f["id"]))
            con.commit()
            registro.info("bloc_guardada", id=f["id"], campos=",".join(cambios))
        return {"nota": _nota_json(_leer(con, f["id"])), "cambiado": bool(cambios)}
    finally:
        con.close()


@ruta("POST", "/api/bloc/{id}/borrar")
def borrar(p):
    """Borrado blando (papelera de 30 días). Se deshace con /restaurar. Repetirlo no falla."""
    con = abrir()
    try:
        f = _leer(con, _id_nota(p), incluir_borradas=True)
        if not f["borrada"]:
            con.execute("UPDATE bloc_notas SET borrada=? WHERE id=?", (_ahora(), f["id"]))
            con.commit()
            registro.info("bloc_borrada", id=f["id"])
        return {"ok": True, "id": f["id"]}
    finally:
        con.close()


@ruta("POST", "/api/bloc/{id}/restaurar")
def restaurar(p):
    con = abrir()
    try:
        f = _leer(con, _id_nota(p), incluir_borradas=True)
        if f["borrada"]:
            con.execute("UPDATE bloc_notas SET borrada=NULL WHERE id=?", (f["id"],))
            con.commit()
            registro.info("bloc_restaurada", id=f["id"])
        return {"nota": _nota_json(_leer(con, f["id"]))}
    finally:
        con.close()
