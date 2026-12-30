"""Retos: lectura de cursos y progreso sin lanzar nada (la parte que escribe y corrige está en motor.py).

v3 (10-12-2026): el progreso que se lee es el propio de Estudio DAM (config.RETOS_DATOS); el contenido
(cursos/) sigue siendo el de Reto Diario. Texto original de la v2:

Reto Diario (D:\\ModulosDAM\\RetosProgramacion) es el único que escribe el progreso (datos/estado.json) y
lo sube a ModulosDAM; el VPS ya baja ese repositorio con git pull. Este módulo lee el clon y calcula las
mismas respuestas que el motor local (nucleo/motor.py y nucleo/cursos.py) para verlas sin el PC.

Reglas: no ejecuta ni compila nada, no importa código de Reto Diario (es un puerto propio, solo de la
parte de lectura), no escribe en el clon y tiene topes de tamaño. Contrato: CONTRATO_MODULOS.md §8.
"""
import json
import os
import re
import threading
import time
from datetime import date, datetime, time as dtime, timedelta

from . import config

CARPETA = None                      # para las pruebas; si no, RETOS_DIR o <repo>/RetosProgramacion
MAX_ESTADO = 5 * 1024 * 1024        # bytes de datos/estado.json
MAX_MD = 1024 * 1024                # bytes de cada capítulo .md
MAX_FICHEROS = 400                  # .md por curso (hay 24)

INTERVALOS_LEITNER = [1, 3, 7, 14, 30]
TITULOS = [(1, "Hola Mundo"), (3, "Aprendiz"), (5, "Becario"), (8, "Junior"), (12, "Mid"),
           (16, "Senior"), (20, "Arquitecto"), (25, "Leyenda")]
XP_DIFICULTAD = {"facil": 30, "media": 50, "dificil": 80}
CAMPOS_TEXTO = {"teoria", "enunciado", "extra", "ejemplo"}
CAMPOS_CODIGO = {"plantilla", "solucion", "arnes"}

CONFIG_POR_DEFECTO = {
    "nombre": "Diego", "curso_activo": "java-recuperacion", "ejercicios_por_dia": 2, "limite_horas": 6,
    "hora_reto": "08:05", "dias_sin_reto": [5, 6], "fecha_examen": "2027-06-01", "bonus_reto_xp": 40,
    "cursos_futuros": [{"nombre": "PHP", "icono": "<?php"}, {"nombre": "Python", "icono": ">>>"},
                       {"nombre": "C#", "icono": "C#"}],
}


class SinRetos(Exception):
    """No está la carpeta de Reto Diario en el clon (o no se puede leer)."""


def carpeta():
    if CARPETA:
        return CARPETA
    return config.RETOS_DIR


def dir_datos():
    """v3: el progreso es el propio de Estudio DAM (config.RETOS_DATOS), no el de Reto Diario. En las
    pruebas que fijan CARPETA se sigue leyendo <CARPETA>/datos, como antes."""
    if CARPETA:
        return os.path.join(CARPETA, "datos")
    return config.RETOS_DATOS


def _ahora():
    return datetime.now().replace(microsecond=0)


def _dt(texto):
    return datetime.fromisoformat(texto)


def _leer(ruta, maximo):
    if os.path.getsize(ruta) > maximo:
        raise SinRetos(f"{os.path.basename(ruta)} es demasiado grande")
    with open(ruta, encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ cursos (puerto de cursos.py)

def _sin_tildes(texto):
    return (texto.lower().replace("á", "a").replace("é", "e").replace("í", "i")
            .replace("ó", "o").replace("ú", "u"))


def _es_fence(linea):
    return linea.strip().startswith("```")


def _leer_fence(lineas, i):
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
    test = {"nombre": nombre or "Test", "entrada": "", "contiene": []}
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
            continue
        m = re.match(r"^(contiene|no_contiene|patrones|fichero\s+(\S+)\s+contiene):\s*$", linea)
        if m:
            items, i = _leer_lista(lineas, i + 1)
            if m.group(1) == "contiene":
                test["contiene"].extend(items)     # lo demás (no_contiene, patrones...) no se expone
            continue
        i += 1
    return test


def _primer_codigo(lineas):
    for i, linea in enumerate(lineas):
        if _es_fence(linea):
            return _leer_fence(lineas, i)[0]
    return "\n".join(lineas).strip()


def _cerrar_campo(ej, campo, lineas):
    if campo is None or ej is None or not campo.split():
        return
    clave = _sin_tildes(campo.split()[0])
    if clave == "test":
        ej["tests"].append(_parsear_test(campo[len(campo.split()[0]):].strip(), lineas))
    elif clave == "pistas":
        ej["pistas"] = [l.strip()[2:] for l in lineas if l.strip().startswith("- ")]
    elif clave in CAMPOS_CODIGO:
        ej[clave] = _primer_codigo(lineas)
    elif clave in CAMPOS_TEXTO:
        ej[clave] = "\n".join(lineas).strip()


def parsear_capitulo(texto):
    lineas = texto.replace("\r\n", "\n").split("\n")
    cap = {"titulo": "", "ra": "", "descripcion": "", "ejercicios": []}
    ej, campo, buffer, en_fence, en_meta = None, None, [], False, False
    for linea in lineas:
        if _es_fence(linea):
            en_fence = not en_fence
        if not en_fence and not _es_fence(linea):
            if linea.startswith("## "):
                _cerrar_campo(ej, campo, buffer)
                ident, _, titulo = linea[3:].strip().partition("|")
                ej = {"id": ident.strip(), "titulo": titulo.strip() or ident.strip(), "dificultad": "Media",
                      "tema": "", "ra": cap["ra"], "teoria": "", "enunciado": "", "extra": "", "ejemplo": "",
                      "pistas": [], "plantilla": "", "solucion": "", "arnes": "", "tests": []}
                cap["ejercicios"].append(ej)
                campo, buffer, en_meta = None, [], True
                continue
            if linea.startswith("### ") and ej is not None:
                _cerrar_campo(ej, campo, buffer)
                campo, buffer, en_meta = linea[4:].strip(), [], False
                continue
            if linea.startswith("# ") and ej is None:
                cap["titulo"] = linea[2:].strip()
                continue
            m = re.match(r"^([a-zA-Z_]+):\s*(.*)$", linea)
            if m and (ej is None or en_meta):
                destino = cap if ej is None else ej
                clave = _sin_tildes(m.group(1))
                if clave not in ("tests", "pistas", "subs"):
                    destino[clave] = m.group(2).strip()
                continue
        if campo is not None:
            buffer.append(linea)
    _cerrar_campo(ej, campo, buffer)
    return cap


def _xp(ej):
    try:
        return int(ej.get("xp") or XP_DIFICULTAD.get(_sin_tildes(ej["dificultad"]), 50))
    except (TypeError, ValueError):
        return XP_DIFICULTAD.get(_sin_tildes(ej["dificultad"]), 50)


def _mds(carpeta_):
    if not os.path.isdir(carpeta_):
        return []
    return sorted(f for f in os.listdir(carpeta_) if f.endswith(".md"))[:MAX_FICHEROS]


def _cargar_subejercicios(curso, carpeta_):
    por_tema = {}
    for fichero in _mds(carpeta_):
        for ej in parsear_capitulo(_leer(os.path.join(carpeta_, fichero), MAX_MD))["ejercicios"]:
            por_tema.setdefault(ej.get("padre", ""), []).append(ej)
    curso["subejercicios"], curso["por_id"] = [], {}
    for tema in curso["ejercicios"]:
        subs = [tema] + por_tema.pop(tema["id"], [])
        tema["subs"] = [s["id"] for s in subs]
        for indice, sub in enumerate(subs, 1):
            if sub is not tema:
                for clave in ("numero", "curso", "capitulo", "capitulo_titulo", "ra"):
                    sub[clave] = tema[clave]
                sub["teoria"] = sub["teoria"] or tema["teoria"]
                sub["tema"] = sub.get("tema") or tema.get("tema", "")
                sub["xp"] = _xp(sub)
            sub["tema_id"], sub["tema_titulo"] = tema["id"], tema["titulo"]
            sub["indice"], sub["total_subs"] = indice, len(subs)
            curso["subejercicios"].append(sub)
            curso["por_id"][sub["id"]] = sub


_cache = {"firma": None, "cursos": []}
_candado = threading.Lock()


def _firma(directorio):
    partes = []
    for raiz, _, ficheros in os.walk(directorio):
        for f in ficheros:
            ruta = os.path.join(raiz, f)
            try:
                partes.append((ruta, os.path.getmtime(ruta), os.path.getsize(ruta)))
            except OSError:
                pass
    return tuple(sorted(partes))


def cursos():
    directorio = os.path.join(carpeta(), "cursos")
    with _candado:  # la firma (recorrer la carpeta) se mira como mucho cada 5 s
        if _cache.get("dir") == directorio and time.monotonic() - _cache.get("t", 0) < 5:
            return _cache["cursos"]
    if not os.path.isdir(directorio):
        raise SinRetos("No encuentro Reto Diario en el repositorio")
    firma = (directorio, _firma(directorio))
    with _candado:
        if firma == _cache["firma"]:
            _cache["t"] = time.monotonic()
            return _cache["cursos"]
    lista = []
    for nombre in sorted(os.listdir(directorio)):
        car = os.path.join(directorio, nombre)
        meta_ruta = os.path.join(car, "curso.json")
        if not os.path.isfile(meta_ruta):
            continue
        try:
            meta = json.loads(_leer(meta_ruta, MAX_MD))
        except (OSError, ValueError):
            continue
        curso = {"id": str(meta.get("id", nombre)), "nombre": meta.get("nombre", nombre),
                 "lenguaje": meta.get("lenguaje", ""), "descripcion": meta.get("descripcion", ""),
                 "icono": meta.get("icono", "{ }"), "color": meta.get("color", ""),
                 "ejecutor": meta.get("ejecutor", ""), "capitulos": [], "ejercicios": []}
        numero = 0
        caps = os.path.join(car, "capitulos")
        for indice, fichero in enumerate(_mds(caps)):
            cap = parsear_capitulo(_leer(os.path.join(caps, fichero), MAX_MD))
            cap["indice"], cap["id"] = indice, os.path.splitext(fichero)[0]
            for ej in cap["ejercicios"]:
                numero += 1
                ej.update(numero=numero, curso=curso["id"], capitulo=indice, capitulo_titulo=cap["titulo"])
                ej["ra"] = ej.get("ra") or cap.get("ra", "")
                ej["xp"] = _xp(ej)
                curso["ejercicios"].append(ej)
            curso["capitulos"].append(cap)
        _cargar_subejercicios(curso, os.path.join(car, "subejercicios"))
        lista.append(curso)
    with _candado:
        _cache.update(firma=firma, cursos=lista, dir=directorio, t=time.monotonic())
    return lista


def olvidar_cache():
    with _candado:
        _cache.update(firma=None, cursos=[], dir=None, t=0)


def curso(cid):
    return next((c for c in cursos() if c["id"] == cid), None)


# ------------------------------------------------------------------ progreso (puerto de motor.py)

def _ruta_config():
    propia = os.path.join(dir_datos(), "config.json")
    return propia if CARPETA is None and os.path.isfile(propia) else os.path.join(carpeta(), "config.json")


def leer_config():
    cfg = dict(CONFIG_POR_DEFECTO)
    try:
        datos = json.loads(_leer(_ruta_config(), MAX_MD))
        if isinstance(datos, dict):
            cfg.update({k: v for k, v in datos.items() if k in CONFIG_POR_DEFECTO})
    except (OSError, ValueError, SinRetos):
        pass
    return cfg


def leer_estado():
    ruta = os.path.join(dir_datos(), "estado.json")
    try:
        est = json.loads(_leer(ruta, MAX_ESTADO))
        if not isinstance(est, dict):
            est = {}
    except (OSError, ValueError):
        est = {}
    est.setdefault("xp", 0)
    est.setdefault("activaciones", [])
    est.setdefault("progreso", {})
    est.setdefault("historial", [])
    return est


def actualizado():
    """Hora (ISO) del estado.json del clon: lo viejo que puede estar el espejo."""
    try:
        return datetime.fromtimestamp(os.path.getmtime(os.path.join(dir_datos(), "estado.json"))) \
            .replace(microsecond=0).isoformat()
    except OSError:
        return None


def info_nivel(xp):
    nivel, acumulado, necesario = 1, 0, 100
    while xp >= acumulado + necesario:
        acumulado += necesario
        nivel += 1
        necesario = 100 + 50 * (nivel - 1)
    titulo = [t for n, t in TITULOS if nivel >= n][-1]
    return {"nivel": nivel, "xp_nivel": xp - acumulado, "xp_siguiente": necesario, "titulo": titulo}


def _hecho(est, cid, eid):
    return est["progreso"].get(f"{cid}/{eid}", {}).get("veces", 0) > 0


def estado_temas(est, c):
    estados, anterior_completo = [], True
    for tema in c["ejercicios"]:
        hechos = [s for s in tema["subs"] if _hecho(est, c["id"], s)]
        completo = len(hechos) == len(tema["subs"])
        estados.append({"tema": tema, "hechos": len(hechos), "total": len(tema["subs"]), "completo": completo,
                        "desbloqueado": anterior_completo or bool(hechos),
                        "siguiente": next((s for s in tema["subs"] if s not in hechos), None),
                        "hechos_ids": hechos})
        anterior_completo = completo
    return estados


def pendientes_ordenados(est, c):
    orden = []
    for e in estado_temas(est, c):
        if e["desbloqueado"] and not e["completo"]:
            orden.extend(s for s in e["tema"]["subs"] if s not in e["hechos_ids"])
    return [c["por_id"][s] for s in orden]


def _dia_libre(cfg, dia):
    return dia.weekday() in (cfg.get("dias_sin_reto") or [])


def _hora_reto(cfg):
    try:
        h, m = (int(x) for x in str(cfg.get("hora_reto", "08:05")).split(":"))
        return dtime(h, m)
    except ValueError:
        return dtime(8, 5)


def _proximo_reto(cfg, act, ahora):
    dia = max(_dt(act["inicio"]).date() + timedelta(days=1), ahora.date())
    for _ in range(7):
        if not _dia_libre(cfg, dia):
            break
        dia += timedelta(days=1)
    return datetime.combine(dia, _hora_reto(cfg))


def _puede_activar(est, cfg, ahora):
    if _dia_libre(cfg, ahora.date()) or ahora.time() < _hora_reto(cfg):
        return False
    act = est["activaciones"][-1] if est["activaciones"] else None
    if not act:
        return True
    if act["estado"] == "en_curso":
        return False
    return _dt(act["inicio"]).date() < ahora.date()


def _cumple_dia(est, cfg, act):
    dia = act["inicio"][:10]
    hechos = {h.get("ejercicio") for h in est["historial"]
              if str(h.get("fecha", ""))[:10] == dia and h.get("modo") != "correccion"}
    return len(hechos) >= max(1, int(cfg.get("ejercicios_por_dia", 2)))


def _cerrar_vencidos(est, cfg, ahora):
    """Lo que haría el tick del motor (sin guardar): un reto en curso con el plazo pasado se ve cerrado."""
    for act in est["activaciones"]:
        try:
            vencido = act.get("estado") == "en_curso" and ahora >= _dt(act["limite"])
        except (KeyError, ValueError, TypeError):
            vencido = False
        if vencido:
            act["estado"] = "completado" if _cumple_dia(est, cfg, act) else "no_finalizado"


def rachas(est):
    actual = mejor = seguidos = 0
    terminadas = [a for a in est["activaciones"] if a.get("estado") != "en_curso"]
    for a in terminadas:
        seguidos = seguidos + 1 if a.get("estado") == "completado" else 0
        mejor = max(mejor, seguidos)
    for a in reversed(terminadas):
        if a.get("estado") != "completado":
            break
        actual += 1
    return {"actual": actual, "mejor": mejor}


_CAMPOS_RESUMEN = ("id", "titulo", "numero", "dificultad", "tema", "capitulo_titulo", "xp", "ra",
                   "indice", "total_subs", "tema_id", "tema_titulo")


def _resumen_ejercicio(cid, eid):
    c = curso(cid)
    ej = c["por_id"].get(eid) if c else None
    if not ej:
        return {"id": eid, "titulo": eid, "numero": 0, "dificultad": "", "tema": "", "indice": 1, "total_subs": 1}
    return {k: ej.get(k) for k in _CAMPOS_RESUMEN}


def _resumen_activacion(act):
    if not act:
        return None
    datos = {k: act.get(k) for k in ("id", "inicio", "limite", "curso", "estado")}
    datos["completado_en"] = act.get("completado_en")
    datos["bonus"] = act.get("bonus", 0)
    datos["ejercicios"] = []
    for e in act.get("ejercicios", []):
        r = _resumen_ejercicio(act.get("curso"), e.get("id"))
        r.update(tipo=e.get("tipo"), completado=e.get("completado"), modo=e.get("modo"), xp_ganado=e.get("xp", 0))
        datos["ejercicios"].append(r)
    return datos


def _progreso_curso(est, c):
    capitulos = []
    for cap in c["capitulos"]:
        subs = [s for tema in cap["ejercicios"] for s in tema["subs"]]
        capitulos.append({"titulo": cap["titulo"], "ra": cap.get("ra", ""), "total": len(subs),
                          "hechos": sum(1 for s in subs if _hecho(est, c["id"], s))})
    todos = [s["id"] for s in c["subejercicios"]]
    temas = estado_temas(est, c)
    return {"id": c["id"], "nombre": c["nombre"], "total": len(todos),
            "hechos": sum(1 for s in todos if _hecho(est, c["id"], s)), "capitulos": capitulos,
            "temas_total": len(temas), "temas_completos": sum(1 for t in temas if t["completo"])}


def _estado_dia(estados):
    for e in ("completado", "en_curso", "no_finalizado"):
        if e in estados:
            return e
    return "vacio"


def _curso_activo(cfg):
    c = curso(cfg["curso_activo"])
    if c:
        return c
    todos = cursos()
    return todos[0] if todos else None


def _siguiente(est, cfg, ahora):
    prog = est["progreso"]

    def tocado(cid, eid):
        p = prog.get(f"{cid}/{eid}", {})
        return bool(p.get("pistas_usadas") or p.get("solucion_vista_intento"))

    def resultado(cid, eid, origen, empezado):
        datos = _resumen_ejercicio(cid, eid)
        datos.update(curso=cid, origen=origen, empezado=empezado or tocado(cid, eid))
        return datos

    act = est["activaciones"][-1] if est["activaciones"] else None
    if act and act.get("estado") == "en_curso" and ahora < _dt(act["limite"]):
        for e in act["ejercicios"]:
            if not e.get("completado"):
                hecho_alguno = any(x.get("completado") for x in act["ejercicios"])
                arrastrado = any(a.get("estado") == "no_finalizado" and any(x.get("id") == e["id"] for x in a["ejercicios"])
                                 for a in est["activaciones"] if a is not act)
                return resultado(act["curso"], e["id"], "reto", hecho_alguno or arrastrado)
    c = _curso_activo(cfg)
    if not c:
        return None
    pendientes = pendientes_ordenados(est, c)
    if pendientes:
        sub = pendientes[0]
        tema = c["por_id"][sub["tema_id"]]
        empezado = any(_hecho(est, c["id"], s) for s in tema["subs"]) or any(
            a.get("estado") == "no_finalizado" and any(x.get("id") == sub["id"] for x in a["ejercicios"])
            for a in est["activaciones"])
        return resultado(c["id"], sub["id"], "pendiente" if empezado else "nuevo", empezado)
    hechos = sorted(c["subejercicios"], key=lambda e: prog.get(f"{c['id']}/{e['id']}", {}).get("proximo", ""))
    return resultado(c["id"], hechos[0]["id"], "repaso", False) if hechos else None


def resumen(ahora=None):
    ahora = ahora or _ahora()
    est, cfg = leer_estado(), leer_config()
    cursos()  # falla con SinRetos si no está la carpeta
    _cerrar_vencidos(est, cfg, ahora)
    act = est["activaciones"][-1] if est["activaciones"] else None
    proximo = _proximo_reto(cfg, act, ahora).isoformat() if act and act.get("estado") != "en_curso" else None
    terminadas = [a for a in est["activaciones"] if a.get("estado") != "en_curso"]
    completadas = sum(1 for a in terminadas if a.get("estado") == "completado")
    semana = []
    for i in range(6, -1, -1):
        dia = (ahora.date() - timedelta(days=i)).isoformat()
        semana.append({"fecha": dia, "estado": _estado_dia(
            [a.get("estado") for a in est["activaciones"] if str(a.get("inicio", ""))[:10] == dia])})
    c = _curso_activo(cfg)
    hoy = ahora.date().isoformat()
    repasos = sum(1 for k, p in est["progreso"].items()
                  if c and k.startswith(c["id"] + "/") and p.get("veces") and p.get("proximo", "9") <= hoy)
    try:
        dias_examen = (date.fromisoformat(cfg["fecha_examen"]) - ahora.date()).days
    except (ValueError, TypeError):
        dias_examen = None
    return {
        "nombre": cfg["nombre"], "ahora": ahora.isoformat(), "xp": est["xp"], "nivel": info_nivel(est["xp"]),
        "racha": rachas(est), "reto": _resumen_activacion(act), "proximo_reto": proximo,
        "puede_empezar": _puede_activar(est, cfg, ahora), "fecha_examen": cfg["fecha_examen"],
        "dias_examen": dias_examen,
        "stats": {"retos_completados": completadas, "retos_fallidos": len(terminadas) - completadas,
                  "ejercicios_hechos": sum(1 for h in est["historial"] if h.get("modo") != "correccion"),
                  "cumplimiento": round(100 * completadas / len(terminadas)) if terminadas else None},
        "semana": semana, "curso": _progreso_curso(est, c) if c else None, "repasos_pendientes": repasos,
        "siguiente": _siguiente(est, cfg, ahora),
        "config": {"limite_horas": cfg["limite_horas"], "ejercicios_por_dia": cfg["ejercicios_por_dia"],
                   "curso_activo": cfg["curso_activo"], "hora_reto": cfg["hora_reto"]},
        "espejo": {"disponible": True, "actualizado": actualizado()},
    }


def lista_cursos():
    est, cfg = leer_estado(), leer_config()
    lista = []
    for c in cursos():
        p = _progreso_curso(est, c)
        lista.append({"id": c["id"], "nombre": c["nombre"], "lenguaje": c["lenguaje"], "descripcion": c["descripcion"],
                      "icono": c["icono"], "color": c["color"], "capitulos": len(c["capitulos"]),
                      "total": p["total"], "hechos": p["hechos"], "activo": c["id"] == cfg["curso_activo"]})
    return {"cursos": lista, "futuros": cfg.get("cursos_futuros", [])}


def detalle_curso(cid):
    c = curso(cid)
    if not c:
        return None
    est, cfg = leer_estado(), leer_config()
    estados = {e["tema"]["id"]: e for e in estado_temas(est, c)}
    capitulos = []
    for cap in c["capitulos"]:
        ejercicios = []
        for e in cap["ejercicios"]:
            t = estados[e["id"]]
            r = _resumen_ejercicio(cid, e["id"])
            r.update(hechos=t["hechos"], total=t["total"], completo=t["completo"], desbloqueado=t["desbloqueado"],
                     siguiente=t["siguiente"], veces=t["hechos"],
                     subs=[{"id": s, "hecho": s in t["hechos_ids"]} for s in e["subs"]])
            ejercicios.append(r)
        capitulos.append({"titulo": cap["titulo"], "ra": cap.get("ra", ""), "descripcion": cap.get("descripcion", ""),
                          "ejercicios": ejercicios})
    meta = {k: c[k] for k in ("id", "nombre", "lenguaje", "descripcion", "icono", "color", "ejecutor")}
    meta.update(capitulos=capitulos, activo=cid == cfg["curso_activo"], progreso=_progreso_curso(est, c))
    return meta


def _info_tema(est, c, tema_id):
    estado = next((e for e in estado_temas(est, c) if e["tema"]["id"] == tema_id), None)
    if not estado:
        return None
    tema = estado["tema"]
    pendientes = pendientes_ordenados(est, c)
    subs = [{"id": s, "indice": c["por_id"][s]["indice"], "titulo": c["por_id"][s]["titulo"],
             "dificultad": c["por_id"][s]["dificultad"], "xp": c["por_id"][s]["xp"],
             "hecho": s in estado["hechos_ids"]} for s in tema["subs"]]
    return {"id": tema["id"], "titulo": tema["titulo"], "numero": tema["numero"],
            "capitulo_titulo": tema["capitulo_titulo"], "dificultad": tema["dificultad"],
            "hechos": estado["hechos"], "total": estado["total"], "completo": estado["completo"],
            "desbloqueado": estado["desbloqueado"], "siguiente": estado["siguiente"], "subs": subs,
            "siguiente_global": pendientes[0]["id"] if pendientes else None}


_PUBLICOS = ("id", "titulo", "dificultad", "tema", "ra", "teoria", "enunciado", "extra", "ejemplo", "plantilla",
             "numero", "curso", "capitulo", "capitulo_titulo", "xp", "tema_id", "tema_titulo", "indice", "total_subs")


def detalle_ejercicio(cid, eid, ayuda=None, ahora=None):
    """Como /api/ejercicio del motor, sin arnés ni comprobaciones ocultas. `ayuda` = fila de retos_ayudas
    (pistas o solución vistas sin motor) que aún vale."""
    c = curso(cid)
    ej = c["por_id"].get(eid) if c else None
    if not ej:
        return None
    ahora = ahora or _ahora()
    est, cfg = leer_estado(), leer_config()
    _cerrar_vencidos(est, cfg, ahora)
    prog = dict(est["progreso"].get(f"{cid}/{eid}", {}))
    act = est["activaciones"][-1] if est["activaciones"] else None
    entrada = None
    if act and act.get("estado") == "en_curso" and act.get("curso") == cid:
        entrada = next((e for e in act["ejercicios"] if e.get("id") == eid), None)
    pistas = int(prog.get("pistas_usadas", 0) or 0)
    vista = bool(prog.get("solucion_vista_intento"))
    if ayuda:
        pistas = max(pistas, int(ayuda.get("pistas") or 0))
        vista = vista or bool(ayuda.get("solucion"))
    pistas = min(pistas, len(ej["pistas"]))
    datos = {k: ej.get(k) for k in _PUBLICOS}
    datos.update({
        "ejecutor": c.get("ejecutor", ""), "pistas_total": len(ej["pistas"]), "pistas": ej["pistas"][:pistas],
        "tests": [{"nombre": t["nombre"], "entrada": t["entrada"], "esperado": t["contiene"][:12]} for t in ej["tests"]],
        "tiene_tests": bool(ej["tests"]),
        "progreso": {k: prog.get(k) for k in ("veces", "ultima", "caja", "proximo", "mejor_modo", "extra")}
        | {"pistas_usadas": pistas, "solucion_vista_intento": vista},
        "en_reto": bool(entrada), "completado_hoy": bool(entrada and entrada.get("completado")),
        "tipo_reto": entrada.get("tipo") if entrada else None,
        "solucion": ej["solucion"] if prog.get("veces") or vista else None,
        "limite": act.get("limite") if act and act.get("estado") == "en_curso" else None, "tests_superados": False,
        "tema_info": _info_tema(est, c, ej["tema_id"]),
    })
    return datos


def pistas_de(cid, eid):
    c = curso(cid)
    ej = c["por_id"].get(eid) if c else None
    return None if not ej else ej["pistas"]


def solucion_de(cid, eid):
    c = curso(cid)
    ej = c["por_id"].get(eid) if c else None
    return None if not ej else ej["solucion"]


def progreso_de(cid, eid):
    return leer_estado()["progreso"].get(f"{cid}/{eid}", {})


_MAPA_DIA = {"completado": "hecho", "no_finalizado": "no-finalizado", "en_curso": "en-curso"}


def calendario(desde, hasta, ahora=None):
    """Días con reto entre dos fechas (date, ambas incluidas), con el vocabulario del Calendario."""
    ahora = ahora or _ahora()
    est, cfg = leer_estado(), leer_config()
    _cerrar_vencidos(est, cfg, ahora)
    por_dia = {}
    for a in est["activaciones"]:
        try:
            dia = date.fromisoformat(str(a.get("inicio", ""))[:10])
        except ValueError:
            continue
        if desde <= dia <= hasta:
            por_dia.setdefault(dia.isoformat(), []).append(a)
    dias = {}
    for dia, acts in sorted(por_dia.items()):
        estado = _MAPA_DIA.get(_estado_dia([a.get("estado") for a in acts]))
        if not estado:
            continue
        ejercicios = []
        for a in acts:
            for e in a.get("ejercicios", []):
                r = _resumen_ejercicio(a.get("curso"), e.get("id"))
                ejercicios.append({"id": e.get("id"), "curso": a.get("curso"), "titulo": r.get("titulo"),
                                   "capitulo": r.get("capitulo_titulo") or "", "hecho": bool(e.get("completado"))})
        dias[dia] = {"estado": estado, "ejercicios": ejercicios}
    return {"dias": dias}
