"""Incorpora una copia de AgendaDAM sin sobrescribir cambios hechos en EstudioDAM."""
import argparse
import json
import sys
from contextlib import closing
from pathlib import Path

from . import config, panel


def importar(origen, db_path):
    contenido = sys.stdin.read() if str(origen) == "-" else Path(origen).read_text(encoding="utf-8-sig")
    tareas = json.loads(contenido.lstrip("\ufeff"))["tareas"]
    modulos = {m.lower(): m for m in panel.MODULOS_VALIDOS}
    modulos["sos"] = "Sostenibilidad"
    incorporadas = 0
    with closing(panel.abrir(db_path)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("""
            CREATE TABLE IF NOT EXISTS agenda_importada (
                origen_id TEXT PRIMARY KEY, manual_id INTEGER NOT NULL, original TEXT NOT NULL
            )
        """)
        for tarea in tareas:
            origen_id = tarea["id"]
            if not isinstance(origen_id, str) or not origen_id:
                raise ValueError("Falta el identificador de una tarea de AgendaDAM")
            if con.execute("SELECT 1 FROM agenda_importada WHERE origen_id = ?", (origen_id,)).fetchone():
                continue
            tipo = tarea["tipo"]  # el servidor ya admite tarea y apunte como AgendaDAM
            datos = panel._validar({
                "titulo": tarea["titulo"],
                "modulo": modulos.get(tarea["modulo"].lower(), "Otros"),
                "tipo": tipo,
                "fecha": tarea.get("fecha") or "1970-01-02",
                "notas": (tarea.get("notas") or "")[:1000],
                "hecho": tarea.get("hecha", False),
                "importante": bool(tarea.get("importante", False)),
            }, completo=True)
            fecha = datos["fecha"] if tarea.get("fecha") else 0
            manual = con.execute(
                "INSERT INTO manual(titulo, modulo, tipo, fecha, notas, hecho, importante) VALUES(?,?,?,?,?,?,?)",
                (datos["titulo"], datos["modulo"], datos["tipo"], fecha, datos["notas"], datos["hecho"],
                 datos["importante"]),
            )
            con.execute(
                "INSERT INTO agenda_importada(origen_id, manual_id, original) VALUES(?,?,?)",
                (origen_id, manual.lastrowid, json.dumps(tarea, ensure_ascii=False)),
            )
            incorporadas += 1
    return incorporadas


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origen", type=Path)
    parser.add_argument("--db", default=config.DB)
    argumentos = parser.parse_args()
    print(f"Entradas incorporadas: {importar(argumentos.origen, argumentos.db)}")
