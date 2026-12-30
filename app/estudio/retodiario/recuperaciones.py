# Copiado de Reto Diario (nucleo/recuperaciones.py, proyecto propio) el 10-12-2026
# para Estudio DAM v3: así el servidor no importa código de fuera de la app. Cambios marcados con «v3».
"""Recuperaciones: temario y ejercicios de estudio (test y rellenar huecos) por asignatura.

El contenido vive en `recuperaciones/<asignatura>/asignatura.json`. El progreso va aparte, en
`datos/recuperaciones.json`, y no toca el XP ni las rachas de los retos de Java.
"""

import json
import os
import threading
from datetime import datetime

_cerrojo = threading.Lock()


def _normalizar(texto):
    """Compara respuestas de hueco sin importar mayúsculas ni espacios de más."""
    return " ".join(str(texto).split()).lower()


class Recuperaciones:
    def __init__(self, base, dir_datos=None):  # v3: el progreso va en la carpeta de datos de Estudio DAM
        self.dir_contenido = os.path.join(base, "recuperaciones")
        self.ruta_estado = os.path.join(dir_datos or os.path.join(base, "datos"), "recuperaciones.json")

    # ------------------------------------------------------------------ lectura
    def _asignaturas(self):
        salida = []
        if not os.path.isdir(self.dir_contenido):
            return salida
        for nombre in sorted(os.listdir(self.dir_contenido)):
            ruta = os.path.join(self.dir_contenido, nombre, "asignatura.json")
            if not os.path.isfile(ruta):
                continue
            try:
                with open(ruta, encoding="utf-8") as f:
                    datos = json.load(f)
            except (OSError, ValueError):
                continue
            datos["id"] = nombre
            salida.append(datos)
        salida.sort(key=lambda a: a.get("orden", 99))
        return salida

    def _casos(self, asig_id):
        """Casos prácticos de examen de una asignatura (casos.json, opcional)."""
        ruta = os.path.join(self.dir_contenido, asig_id, "casos.json")
        try:
            with open(ruta, encoding="utf-8") as f:
                casos = json.load(f).get("casos", [])
        except (OSError, ValueError, AttributeError):
            return []
        return [c for c in casos if isinstance(c, dict) and c.get("id")]

    def _estado(self):
        try:
            with open(self.ruta_estado, encoding="utf-8") as f:
                datos = json.load(f)
            return datos if isinstance(datos, dict) else {}
        except (OSError, ValueError):
            return {}

    def _guardar(self, estado):
        os.makedirs(os.path.dirname(self.ruta_estado), exist_ok=True)
        temporal = self.ruta_estado + ".tmp"
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False, indent=1)
        os.replace(temporal, self.ruta_estado)

    @staticmethod
    def _hechos(estado, asig_id, tema):
        hechos = estado.get("progreso", {}).get(asig_id, {})
        ids = [e["id"] for e in tema.get("ejercicios", [])]
        return sum(1 for i in ids if hechos.get(f"{tema['id']}/{i}", {}).get("ok")), len(ids)

    # ------------------------------------------------------------------- vistas
    def lista(self):
        estado = self._estado()
        resultado = []
        for a in self._asignaturas():
            hechos = total = 0
            for t in a.get("temas", []):
                h, n = self._hechos(estado, a["id"], t)
                hechos += h
                total += n
            resultado.append({
                "id": a["id"], "nombre": a.get("nombre", a["id"]), "descripcion": a.get("descripcion", ""),
                "icono": a.get("icono", ""), "color": a.get("color", "azul"),
                "temas": len(a.get("temas", [])), "hechos": hechos, "total": total,
                "casos": len(self._casos(a["id"])),
                "fecha": estado.get("fechas", {}).get(a["id"], ""),
            })
        return {"asignaturas": resultado}

    def detalle(self, asig_id):
        estado = self._estado()
        for a in self._asignaturas():
            if a["id"] != asig_id:
                continue
            hechos_asig = estado.get("progreso", {}).get(asig_id, {})
            temas = []
            for t in a.get("temas", []):
                h, n = self._hechos(estado, asig_id, t)
                ejercicios = [dict(e, hecho=bool(hechos_asig.get(f"{t['id']}/{e['id']}", {}).get("ok")))
                              for e in t.get("ejercicios", [])]
                temas.append(dict(t, ejercicios=ejercicios, hechos=h, total=n))
            return {"id": a["id"], "nombre": a.get("nombre", a["id"]), "descripcion": a.get("descripcion", ""),
                    "icono": a.get("icono", ""), "color": a.get("color", "azul"),
                    "enlace_curso": a.get("enlace_curso", ""), "temas": temas,
                    "casos": [dict(c, hecho=bool(estado.get("casos", {}).get(asig_id, {}).get(c["id"])))
                              for c in self._casos(asig_id)],
                    "fecha": estado.get("fechas", {}).get(asig_id, "")}
        return None

    # ----------------------------------------------------------------- escritura
    def comprobar(self, asig_id, tema_id, ej_id, respuesta):
        """Corrige un ejercicio (test o rellenar) y guarda el resultado."""
        ejercicio = None
        for a in self._asignaturas():
            if a["id"] != asig_id:
                continue
            for t in a.get("temas", []):
                if t["id"] == tema_id:
                    ejercicio = next((e for e in t.get("ejercicios", []) if e["id"] == ej_id), None)
        if not ejercicio:
            return {"ok": False, "mensaje": "Ejercicio no encontrado"}

        if ejercicio.get("tipo") == "test":
            correcto = respuesta == ejercicio.get("correcta")
            detalle = None
        else:
            aceptadas = ejercicio.get("huecos", [])
            dadas = respuesta if isinstance(respuesta, list) else []
            detalle = []
            for i, valido in enumerate(aceptadas):
                opciones = valido if isinstance(valido, list) else [valido]
                dado = dadas[i] if i < len(dadas) else ""
                detalle.append(_normalizar(dado) in [_normalizar(o) for o in opciones])
            correcto = bool(detalle) and all(detalle)

        with _cerrojo:
            estado = self._estado()
            clave = f"{tema_id}/{ej_id}"
            registro = estado.setdefault("progreso", {}).setdefault(asig_id, {}).setdefault(clave, {})
            registro["intentos"] = registro.get("intentos", 0) + 1
            registro["ok"] = bool(registro.get("ok")) or correcto
            registro["fecha"] = datetime.now().isoformat(timespec="seconds")
            self._guardar(estado)
        return {"ok": True, "correcto": correcto, "detalle": detalle, "explicacion": ejercicio.get("explicacion", "")}

    def poner_fecha(self, asig_id, fecha):
        if asig_id not in [a["id"] for a in self._asignaturas()]:
            return {"ok": False, "mensaje": "Asignatura no encontrada"}
        try:
            if fecha:
                datetime.strptime(fecha, "%Y-%m-%d")
        except ValueError:
            return {"ok": False, "mensaje": "Fecha no válida"}
        with _cerrojo:
            estado = self._estado()
            fechas = estado.setdefault("fechas", {})
            if fecha:
                fechas[asig_id] = fecha
            else:
                fechas.pop(asig_id, None)
            self._guardar(estado)
        return {"ok": True}

    def marcar_caso(self, asig_id, caso_id, hecho):
        if caso_id not in [c["id"] for c in self._casos(asig_id)]:
            return {"ok": False, "mensaje": "Caso no encontrado"}
        with _cerrojo:
            estado = self._estado()
            casos = estado.setdefault("casos", {}).setdefault(asig_id, {})
            if hecho:
                casos[caso_id] = datetime.now().isoformat(timespec="seconds")
            else:
                casos.pop(caso_id, None)
            self._guardar(estado)
        return {"ok": True}
