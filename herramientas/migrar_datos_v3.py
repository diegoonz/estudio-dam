"""Pasa los datos de Estudio DAM v2 (la BD del VPS) a la v3 local, sin tocar el origen.

Qué copia:
  - Calendario: las entradas apuntadas a mano (tabla `manual`), con su tipo, fecha, notas, hecho e importante.
  - Notas: las del bloc (`bloc_notas`, sin las de la papelera) y las notas de los CUADERNOS (`notas`), que pasan
    a ser notas normales de la pestaña Notas con la asignatura del cuaderno y la etiqueta «cuaderno».
  - Por defecto (se quita con --sin-sallenet): las entregas y exámenes que venían de Sallenet, como entradas a mano.
  - Opcional (--panel-cache): si no tienes la BD, las entradas a mano que guardó la app de escritorio en
    escritorio\\datos\\panel_cache.json (solo trae lo de los próximos 60 días y lo pendiente; sin notas).

No copia: chats, Studio, fuentes de cuadernos, gasto de IA ni la caché de Sallenet (se retiraron en la v3).
Los carteles de exámenes son archivos: cópialos aparte a app\\datos\\carteles\\ (ver el Resumen).

Es idempotente: lo que ya está (mismo título, asignatura, tipo y fecha; o mismo título y texto) no se repite.
Antes de escribir hace una copia de la BD de destino en app\\datos\\copias\\.

Uso (desde C:\\EstudioDAM, con la app CERRADA):
    py -3 herramientas\\migrar_datos_v3.py --origen <estudio.db del VPS> [--destino <db>] [--simular]
    py -3 herramientas\\migrar_datos_v3.py --panel-cache escritorio\\datos\\panel_cache.json
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from datetime import datetime

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")
sys.path.insert(0, APP)

from estudio import bd, config, notas  # noqa: E402

TIPOS = {"entrega", "examen", "evento", "tarea", "apunte", "ejercicio"}
MODULOS = set(bd.MODULOS) | {"Otros"}
# Título de los cuadernos automáticos de cada asignatura: esas notas no necesitan la etiqueta del título.
TITULOS_AUTO = {nombre for _, nombre in bd.MODULOS_AUTO} | set(bd.MODULOS)


def abrir_origen(ruta):
    """Solo lectura de verdad: el origen no se modifica ni se crean -wal/-shm a su lado."""
    if not os.path.isfile(ruta):
        raise SystemExit(f"No existe el origen: {ruta}")
    uri = "file:" + os.path.abspath(ruta).replace("\\", "/") + "?mode=ro&immutable=1"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    return con


def tablas(con):
    return {f[0] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def columnas(con, tabla):
    return {f[1] for f in con.execute(f"PRAGMA table_info({tabla})")}


def _modulo(m):
    return m if m in MODULOS else "Otros"


def _tipo(t):
    return t if t in TIPOS else "evento"


def _fecha_epoch(iso):
    if not iso:
        return 0
    try:
        return int(datetime.fromisoformat(iso).timestamp())
    except ValueError:
        return 0


class Destino:
    def __init__(self, ruta, simular):
        self.ruta, self.simular = ruta, simular
        os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
        self.copia = None
        if os.path.exists(ruta) and not simular:
            carpeta = os.path.join(os.path.dirname(os.path.abspath(ruta)), "copias")
            os.makedirs(carpeta, exist_ok=True)
            self.copia = os.path.join(carpeta, f"antes_de_migrar_{time.strftime('%Y%m%d_%H%M%S')}.db")
            antes = sqlite3.connect(ruta)
            dst = sqlite3.connect(self.copia)
            antes.backup(dst)
            dst.close()
            antes.close()
        if simular:
            self.con = sqlite3.connect(":memory:")
            if os.path.exists(ruta):
                sqlite3.connect(ruta).backup(self.con)
        else:
            self.con = sqlite3.connect(ruta, timeout=30)
        self.con.row_factory = sqlite3.Row
        bd.preparar(self.con)
        self.con.executescript(notas.SQL)
        if "etiquetas" not in columnas(self.con, "bloc_notas"):
            self.con.execute("ALTER TABLE bloc_notas ADD COLUMN etiquetas TEXT NOT NULL DEFAULT '[]'")
        self.cuenta = {"calendario": 0, "calendario_repetidas": 0, "notas": 0, "notas_repetidas": 0}

    def entrada(self, titulo, modulo, tipo, fecha, notas_txt="", hecho=0, importante=0):
        titulo = (titulo or "").strip()[:200] or "(sin título)"
        clave = (titulo, _modulo(modulo), _tipo(tipo), int(fecha or 0))
        if self.con.execute("SELECT 1 FROM manual WHERE titulo=? AND modulo=? AND tipo=? AND fecha=?", clave).fetchone():
            self.cuenta["calendario_repetidas"] += 1
            return
        self.con.execute("INSERT INTO manual(titulo, modulo, tipo, fecha, notas, hecho, importante) VALUES(?,?,?,?,?,?,?)",
                         (*clave, (notas_txt or "")[:2000], int(bool(hecho)), int(bool(importante))))
        self.cuenta["calendario"] += 1

    def nota(self, titulo, texto, modulo, fijada, etiquetas, creado, actualizado):
        titulo = (titulo or "").strip()[:200]
        texto = texto or ""
        if self.con.execute("SELECT 1 FROM bloc_notas WHERE titulo=? AND texto=? AND borrada IS NULL",
                            (titulo, texto)).fetchone():
            self.cuenta["notas_repetidas"] += 1
            return
        ahora = bd.ahora()
        self.con.execute("INSERT INTO bloc_notas(titulo, texto, modulo, fijada, fuente, etiquetas, creado, actualizado) "
                         "VALUES(?,?,?,?,0,?,?,?)",
                         (titulo, texto, modulo if modulo in bd.MODULOS else "", int(bool(fijada)),
                          json.dumps(etiquetas, ensure_ascii=False), creado or ahora, actualizado or creado or ahora))
        self.cuenta["notas"] += 1

    def cerrar(self):
        if self.simular:
            self.con.rollback()
        else:
            self.con.commit()
        self.con.close()


def migrar_bd(origen, dst, incluir_sallenet=False):
    con = abrir_origen(origen)
    try:
        t = tablas(con)
        if "manual" in t:
            imp = "importante" in columnas(con, "manual")
            for f in con.execute("SELECT * FROM manual ORDER BY id"):
                dst.entrada(f["titulo"], f["modulo"], f["tipo"], f["fecha"], f["notas"], f["hecho"],
                            f["importante"] if imp else 0)
        if "bloc_notas" in t:
            cols = columnas(con, "bloc_notas")
            for f in con.execute("SELECT * FROM bloc_notas WHERE borrada IS NULL ORDER BY id"):
                etiq = []
                if "etiquetas" in cols:
                    try:
                        etiq = [x for x in json.loads(f["etiquetas"] or "[]") if isinstance(x, str)]
                    except ValueError:
                        etiq = []
                dst.nota(f["titulo"], f["texto"], f["modulo"], f["fijada"], etiq, f["creado"], f["actualizado"])
        if "notas" in t and "cuadernos" in t:
            # Las de origen «bloc» eran el espejo de una nota del bloc: ya se han copiado arriba.
            for f in con.execute("SELECT n.titulo, n.contenido, n.creada, n.actualizada, c.titulo AS cuaderno, "
                                 "COALESCE(c.modulo,'') AS modulo FROM notas n JOIN cuadernos c ON c.id=n.cuaderno_id "
                                 "WHERE n.origen != 'bloc' ORDER BY n.id"):
                etiq = ["cuaderno"]
                propia = notas.limpiar_etiqueta(f["cuaderno"] or "")
                if f["cuaderno"] not in TITULOS_AUTO and propia and propia not in etiq:
                    etiq.append(propia)
                dst.nota(f["titulo"], f["contenido"], f["modulo"], 0, etiq, f["creada"], f["actualizada"])
        if incluir_sallenet and "sallenet_eventos" in t:
            entregadas = set()
            if "sallenet_entregas" in t:
                entregadas = {c for c, e in con.execute("SELECT clave, estado FROM sallenet_entregas")
                              if e in ("entregada", "submitted", "calificada")}
            if "hechos_locales" in t:
                entregadas |= {c for (c,) in con.execute("SELECT clave FROM hechos_locales")}
            for f in con.execute("SELECT clave, modulo, titulo, tipo, fecha FROM sallenet_eventos WHERE fecha > 0"):
                tipo = f["tipo"] if f["tipo"] in TIPOS else "entrega"
                dst.entrada(f["titulo"], f["modulo"], tipo, f["fecha"], "Venía de Sallenet", f["clave"] in entregadas)
    finally:
        con.close()


def migrar_panel_cache(ruta, dst):
    with open(ruta, encoding="utf-8") as f:
        datos = json.load(f)
    eventos = (datos.get("panel") or {}).get("eventos") or []
    for e in eventos:
        if not e.get("manual"):
            continue
        dst.entrada(e.get("titulo"), e.get("modulo"), e.get("tipo"), _fecha_epoch(e.get("fecha")),
                    e.get("notas") or e.get("descripcion") or "", e.get("hecho"), e.get("importante"))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Migra los datos de Estudio DAM v2 a la v3 local.")
    ap.add_argument("--origen", help="estudio.db de la v2 (la del VPS, bajada con scp)")
    ap.add_argument("--panel-cache", help="escritorio\\datos\\panel_cache.json si no tienes la BD")
    ap.add_argument("--destino", default=config.DB, help=f"BD de la v3 (por defecto {config.DB})")
    ap.add_argument("--incluir-sallenet", action="store_true", help=argparse.SUPPRESS)  # ya es el valor por defecto
    ap.add_argument("--sin-sallenet", action="store_true", help="no copiar las entregas que venían de Sallenet")
    ap.add_argument("--simular", action="store_true", help="enseña lo que haría sin escribir nada")
    a = ap.parse_args(argv)
    if not a.origen and not a.panel_cache:
        ap.error("indica --origen o --panel-cache")
    if a.origen and os.path.abspath(a.origen) == os.path.abspath(a.destino):
        ap.error("el origen y el destino son el mismo archivo")
    dst = Destino(a.destino, a.simular)
    try:
        if a.origen:
            migrar_bd(a.origen, dst, not a.sin_sallenet)
        if a.panel_cache:
            migrar_panel_cache(a.panel_cache, dst)
    except BaseException:
        dst.con.rollback()
        dst.con.close()
        raise
    dst.cerrar()
    c = dst.cuenta
    print(("SIMULACIÓN (no se ha escrito nada)\n" if a.simular else "") +
          f"Calendario: {c['calendario']} entradas nuevas ({c['calendario_repetidas']} ya estaban)\n"
          f"Notas: {c['notas']} nuevas ({c['notas_repetidas']} ya estaban)\n"
          f"Destino: {a.destino}" + (f"\nCopia previa: {dst.copia}" if dst.copia else ""))
    return c


if __name__ == "__main__":
    main()
