# Copiado de Reto Diario (nucleo/motor.py, proyecto propio) el 10-12-2026
# para Estudio DAM v3: así el servidor no importa código de fuera de la app. Cambios marcados con «v3».
"""Lógica de Reto Diario: activaciones, plazo, repasos (cajas Leitner), XP y rachas."""

import json
import os
import threading
from datetime import date, datetime, time as dtime, timedelta

from . import cursos as cursos_mod
from . import ayuda as ayuda_mod
from . import corrector
from . import java_runner

INTERVALOS_LEITNER = [1, 3, 7, 14, 30]
TITULOS = [(1, "Hola Mundo"), (3, "Aprendiz"), (5, "Becario"), (8, "Junior"), (12, "Mid"),
           (16, "Senior"), (20, "Arquitecto"), (25, "Leyenda")]

CONFIG_POR_DEFECTO = {
    "nombre": "Diego",
    "puerto": 8772,
    "curso_activo": "java-recuperacion",
    "ejercicios_por_dia": 2,
    "intervalo_horas": 24,
    "hora_reto": "08:05",
    "dias_sin_reto": [5, 6],          # sábado y domingo (0 = lunes)
    "limite_horas": 6,
    "recordatorio_minutos": 0,
    "avisos_minutos_restantes": [60],
    "notificar_extra": False,
    "sincronizar_git": False,  # v3: sin git ni red
    "inactividad_max_segundos": 300,
    "fecha_examen": "2027-06-01",
    "java_home": "",
    "bonus_reto_xp": 40,
    "cursos_futuros": [
        {"nombre": "PHP", "icono": "<?php", "color": "lavanda"},
        {"nombre": "Python", "icono": ">>>", "color": "amarillo"},
        {"nombre": "C#", "icono": "C#", "color": "lima"},
    ],
}


def _ahora():
    return datetime.now().replace(microsecond=0)


def _dt(texto):
    return datetime.fromisoformat(texto)


def info_nivel(xp):
    nivel, acumulado, necesario = 1, 0, 100
    while xp >= acumulado + necesario:
        acumulado += necesario
        nivel += 1
        necesario = 100 + 50 * (nivel - 1)
    titulo = [t for n, t in TITULOS if nivel >= n][-1]
    return {"nivel": nivel, "xp_nivel": xp - acumulado, "xp_siguiente": necesario, "titulo": titulo}


class Motor:
    def __init__(self, base, dir_datos=None):
        # v3: `base` es la carpeta de Reto Diario (solo se LEEN cursos/, conocimiento/ y java/); el progreso,
        # la configuración y la BD de ayuda van en `dir_datos` (carpeta de datos de Estudio DAM).
        self.base = base
        self.dir_cursos = os.path.join(base, "cursos")
        self.dir_datos = dir_datos or os.path.join(base, "datos")
        self.ruta_config = os.path.join(self.dir_datos, "config.json")
        self.ruta_estado = os.path.join(self.dir_datos, "estado.json")
        self.lock = threading.RLock()
        self.tests_superados = {}
        self.al_guardar = None  # lo usa el sincronizador de Git
        self.info_sync = None
        os.makedirs(self.dir_datos, exist_ok=True)
        self.ayuda = ayuda_mod.Ayuda(base, self.dir_datos)
        self.ultimas_pruebas = {}  # clave del ejercicio -> {codigo, resultado}: lo usa el profe

    # ------------------------------------------------------------------ datos
    def config(self):
        cfg = dict(CONFIG_POR_DEFECTO)
        try:
            with open(self.ruta_config, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except FileNotFoundError:
            self._escribir(self.ruta_config, cfg)
        except ValueError:
            pass
        return cfg

    def guardar_config(self, cambios):
        with self.lock:
            cfg = self.config()
            cfg.update(cambios)
            self._escribir(self.ruta_config, cfg)

    def _escribir(self, ruta, datos):
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        os.replace(tmp, ruta)

    def estado(self):
        try:
            with open(self.ruta_estado, encoding="utf-8") as f:
                est = json.load(f)
        except (FileNotFoundError, ValueError):
            est = {}
        est.setdefault("xp", 0)
        est.setdefault("activaciones", [])
        est.setdefault("progreso", {})
        est.setdefault("historial", [])
        return est

    def guardar(self, est, notificar=True):
        self._escribir(self.ruta_estado, est)
        if notificar and self.al_guardar:
            self.al_guardar()

    def cursos(self):
        return cursos_mod.cargar_cursos(self.dir_cursos)

    def curso(self, cid):
        return next((c for c in self.cursos() if c["id"] == cid), None)

    def ejercicio(self, cid, eid):
        """Busca un ejercicio por id: sirve tanto para temas como para sus sub-ejercicios."""
        curso = self.curso(cid)
        if not curso:
            return None
        return curso["por_id"].get(eid)

    # ------------------------------------------------------- temas y sub-ejercicios
    @staticmethod
    def _hecho(est, cid, eid):
        return est["progreso"].get(f"{cid}/{eid}", {}).get("veces", 0) > 0

    def estado_temas(self, est, curso):
        """Para cada tema: cuántos sub-ejercicios lleva hechos, si está completo y si está desbloqueado.

        Un tema se desbloquea si es el primero, si el anterior está completo o si ya se había empezado.
        """
        estados, anterior_completo = [], True
        for tema in curso["ejercicios"]:
            hechos = [s for s in tema["subs"] if self._hecho(est, curso["id"], s)]
            completo = len(hechos) == len(tema["subs"])
            desbloqueado = anterior_completo or bool(hechos)
            siguiente = next((s for s in tema["subs"] if s not in hechos), None)
            estados.append({"tema": tema, "hechos": len(hechos), "total": len(tema["subs"]),
                            "completo": completo, "desbloqueado": desbloqueado, "siguiente": siguiente,
                            "hechos_ids": hechos})
            anterior_completo = completo
        return estados

    def pendientes_ordenados(self, est, curso):
        """Sub-ejercicios sin hacer de los temas desbloqueados, en orden de estudio."""
        orden = []
        for e in self.estado_temas(est, curso):
            if e["desbloqueado"] and not e["completo"]:
                orden.extend(s for s in e["tema"]["subs"] if s not in e["hechos_ids"])
        return [curso["por_id"][s] for s in orden]

    def jdk(self):
        return java_runner.buscar_jdk(self.config().get("java_home", ""))

    # ------------------------------------------------------------ activación
    @staticmethod
    def actual(est):
        return est["activaciones"][-1] if est["activaciones"] else None

    def _elegir(self, est, curso, n, hoy):
        prog = est["progreso"]
        clave = lambda e: f"{curso['id']}/{e['id']}"
        nuevos = self.pendientes_ordenados(est, curso)
        hechos = [e for e in curso["subejercicios"] if prog.get(clave(e), {}).get("veces")]
        pendientes = sorted((e for e in hechos if prog[clave(e)].get("proximo", "") <= hoy.isoformat()),
                            key=lambda e: (prog[clave(e)].get("proximo", ""), prog[clave(e)].get("caja", 1)))
        elegidos = []
        if nuevos:
            elegidos.append((nuevos.pop(0), "nuevo"))
        if pendientes and len(elegidos) < n:
            elegidos.append((pendientes.pop(0), "repaso"))
        while len(elegidos) < n and nuevos:
            elegidos.append((nuevos.pop(0), "nuevo"))
        while len(elegidos) < n and pendientes:
            elegidos.append((pendientes.pop(0), "repaso"))
        if len(elegidos) < n:
            usados = {e["id"] for e, _ in elegidos}
            resto = sorted((e for e in hechos if e["id"] not in usados),
                           key=lambda e: prog[clave(e)].get("ultima", ""))
            elegidos.extend((e, "repaso") for e in resto[:n - len(elegidos)])
        return elegidos

    @staticmethod
    def _hora_reto(cfg):
        """Hora a partir de la cual se abre el reto de cada día (config «hora_reto», por defecto 08:05)."""
        try:
            h, m = (int(x) for x in str(cfg.get("hora_reto", "08:05")).split(":"))
            return dtime(h, m)
        except ValueError:
            return dtime(8, 5)

    @staticmethod
    def _dia_libre(cfg, dia):
        """Días sin reto (por defecto sábado y domingo: weekday 5 y 6). No cortan la racha porque no hay reto."""
        return dia.weekday() in cfg.get("dias_sin_reto", [5, 6])

    def _proximo_reto(self, cfg, act, ahora):
        """Cuándo se abre el siguiente reto: el siguiente día con reto después del último, a la hora del reto.
        Nunca antes de hoy: si la app ha estado parada varios días, el último reto puede ser de hace una semana."""
        dia = max(_dt(act["inicio"]).date() + timedelta(days=1), ahora.date())
        for _ in range(7):
            if not self._dia_libre(cfg, dia):
                break
            dia += timedelta(days=1)
        return datetime.combine(dia, self._hora_reto(cfg))

    def _puede_activar(self, est, cfg, ahora):
        # Un reto por día, a partir de la hora del reto (08:05), y nunca en fin de semana.
        if self._dia_libre(cfg, ahora.date()) or ahora.time() < self._hora_reto(cfg):
            return False
        act = self.actual(est)
        if not act:
            return True
        if act["estado"] == "en_curso":
            return False
        return _dt(act["inicio"]).date() < ahora.date()

    @staticmethod
    def _reto_del_dia(est, dia):
        """El reto que se abrió ese día (el último, si hubiera varios)."""
        return next((a for a in reversed(est["activaciones"]) if a["inicio"][:10] == dia.isoformat()), None)

    @staticmethod
    def _cumple_dia(est, cfg, act):
        """¿Se hicieron ese día al menos tantos ejercicios distintos como pide el reto?"""
        dia = act["inicio"][:10]
        hechos = {h["ejercicio"] for h in est["historial"]
                  if h["fecha"][:10] == dia and h.get("modo") != "correccion"}
        return len(hechos) >= max(1, int(cfg["ejercicios_por_dia"]))

    def _cerrar_reto(self, est, cfg, act, ahora):
        """Marca el reto como completado y suma el bonus (más cuanto más larga sea la racha). Devuelve el bonus."""
        if act["estado"] == "completado":
            return 0
        act["estado"] = "completado"
        act["completado_en"] = ahora.isoformat()
        racha = self.rachas(est)["actual"]
        bonus = int(cfg["bonus_reto_xp"]) + 5 * min(racha, 10)
        act["bonus"] = bonus
        est["xp"] += bonus
        return bonus

    def _crear_activacion(self, est, cfg, ahora):
        curso = self.curso(cfg["curso_activo"]) or (self.cursos() or [None])[0]
        if not curso or not curso["subejercicios"]:
            return None
        elegidos = self._elegir(est, curso, max(1, int(cfg["ejercicios_por_dia"])), ahora.date())
        act = {
            "id": ahora.isoformat(), "inicio": ahora.isoformat(),
            "limite": (ahora + timedelta(hours=cfg["limite_horas"])).isoformat(),
            "curso": curso["id"], "estado": "en_curso", "avisos": [],
            "ultimo_recordatorio": ahora.isoformat(),
            "ejercicios": [{"id": e["id"], "tipo": t, "completado": None, "modo": None, "xp": 0}
                           for e, t in elegidos],
        }
        est["activaciones"].append(act)
        return act

    def tick(self, segundos_inactivo=0, desperto=False, arranque=False):
        """Se llama periódicamente. Devuelve acciones para la capa de sistema."""
        acciones = []
        with self.lock:
            est, cfg, ahora = self.estado(), self.config(), _ahora()
            activo = segundos_inactivo < cfg["inactividad_max_segundos"]
            act = self.actual(est)
            cambios = False

            if act and act["estado"] == "en_curso" and ahora >= _dt(act["limite"]) and self._cumple_dia(est, cfg, act):
                self._cerrar_reto(est, cfg, act, ahora)
                cambios = True
            elif act and act["estado"] == "en_curso" and ahora >= _dt(act["limite"]):
                act["estado"] = "no_finalizado"
                cambios = True
                hechos = sum(1 for e in act["ejercicios"] if e["completado"])
                if cfg["notificar_extra"]:
                    acciones.append(("notificar", "Reto diario NO FINALIZADO",
                                     f"Se acabaron las {cfg['limite_horas']} h. Hiciste {hechos}/{len(act['ejercicios'])}. "
                                     "Mañana más y mejor."))

            if activo and self._puede_activar(est, cfg, ahora):
                act = self._crear_activacion(est, cfg, ahora)
                if act:
                    cambios = True
                    acciones.append(("notificar", "¡Nuevo reto diario!",
                                     f"{len(act['ejercicios'])} ejercicios esperándote. "
                                     f"Tienes {cfg['limite_horas']} h para terminarlos."))
                    acciones.append(("abrir",))
            elif act and act["estado"] == "en_curso":
                restante = _dt(act["limite"]) - ahora
                pendientes = sum(1 for e in act["ejercicios"] if not e["completado"])
                texto = f"Te quedan {self._formato(restante)} y {pendientes} ejercicio(s) por hacer."
                if (desperto or arranque) and activo:
                    if cfg["notificar_extra"]:
                        acciones.append(("notificar", "Tienes el reto diario a medias", texto))
                    acciones.append(("abrir",))
                    act["ultimo_recordatorio"] = ahora.isoformat()
                    cambios = True
                elif activo:
                    for minutos in sorted(cfg["avisos_minutos_restantes"]):
                        marca = f"r{minutos}"
                        if restante <= timedelta(minutes=minutos) and marca not in act["avisos"]:
                            act["avisos"].extend(f"r{m}" for m in cfg["avisos_minutos_restantes"] if m >= minutos)
                            act["ultimo_recordatorio"] = ahora.isoformat()
                            acciones.append(("notificar", f"¡Quedan {self._formato(restante)}!", texto))
                            acciones.append(("abrir",))
                            cambios = True
                            break
                    else:
                        ultimo = _dt(act.get("ultimo_recordatorio", act["inicio"]))
                        if cfg["recordatorio_minutos"] > 0 and ahora - ultimo >= timedelta(minutes=cfg["recordatorio_minutos"]):
                            act["ultimo_recordatorio"] = ahora.isoformat()
                            acciones.append(("notificar", "Recordatorio: reto diario", texto))
                            cambios = True
            if cambios:
                self.guardar(est)
        return acciones

    def empezar_ahora(self):
        with self.lock:
            est, cfg, ahora = self.estado(), self.config(), _ahora()
            act = self.actual(est)
            if act and act["estado"] == "en_curso" and ahora >= _dt(act["limite"]):
                if self._cumple_dia(est, cfg, act):
                    self._cerrar_reto(est, cfg, act, ahora)
                else:
                    act["estado"] = "no_finalizado"
            if not self._puede_activar(est, cfg, ahora):
                return {"ok": False, "mensaje": "Todavía no toca un reto nuevo."}
            act = self._crear_activacion(est, cfg, ahora)
            self.guardar(est)
            return {"ok": bool(act)}

    @staticmethod
    def _formato(delta):
        minutos = max(0, int(delta.total_seconds() // 60))
        h, m = divmod(minutos, 60)
        return f"{h} h {m:02d} min" if h else f"{m} min"

    # ---------------------------------------------------------- ejercicios
    def _clave(self, cid, eid):
        return f"{cid}/{eid}"

    def _en_reto(self, est, cid, eid, ahora):
        act = self.actual(est)
        if not act or act["estado"] != "en_curso" or act["curso"] != cid or ahora >= _dt(act["limite"]):
            return None, None
        entrada = next((e for e in act["ejercicios"] if e["id"] == eid), None)
        return act, entrada

    def detalle_ejercicio(self, cid, eid):
        ej = self.ejercicio(cid, eid)
        if not ej:
            return None
        with self.lock:
            est, ahora = self.estado(), _ahora()
            prog = est["progreso"].get(self._clave(cid, eid), {})
            act, entrada = self._en_reto(est, cid, eid, ahora)
            pistas = prog.get("pistas_usadas", 0)
            datos = {k: v for k, v in ej.items() if k not in ("solucion", "arnes", "tests", "pistas")}
            datos.update({
                "pistas_total": len(ej["pistas"]), "pistas": ej["pistas"][:pistas],
                "tests": [{"nombre": t["nombre"], "entrada": t["entrada"]} for t in ej["tests"]],
                "tiene_tests": bool(ej["tests"]), "progreso": prog,
                "en_reto": bool(entrada), "completado_hoy": bool(entrada and entrada["completado"]),
                "tipo_reto": entrada["tipo"] if entrada else None,
                "solucion": ej["solucion"] if prog.get("veces") or prog.get("solucion_vista_intento") else None,
                "limite": act["limite"] if act else None,
                "tests_superados": self.tests_superados.get(self._clave(cid, eid), False),
                "tema_info": self._info_tema(est, cid, ej["tema_id"]),
            })
            return datos

    def _info_tema(self, est, cid, tema_id):
        """Resumen de un tema: sus sub-ejercicios con su estado y a dónde seguir."""
        curso = self.curso(cid)
        estado = next((e for e in self.estado_temas(est, curso) if e["tema"]["id"] == tema_id), None)
        if not estado:
            return None
        tema = estado["tema"]
        pendientes = self.pendientes_ordenados(est, curso)
        subs = []
        for s in tema["subs"]:
            sub = curso["por_id"][s]
            subs.append({"id": s, "indice": sub["indice"], "titulo": sub["titulo"], "dificultad": sub["dificultad"],
                         "xp": sub["xp"], "hecho": s in estado["hechos_ids"]})
        return {"id": tema["id"], "titulo": tema["titulo"], "numero": tema["numero"],
                "capitulo_titulo": tema["capitulo_titulo"], "dificultad": tema["dificultad"],
                "hechos": estado["hechos"], "total": estado["total"], "completo": estado["completo"],
                "desbloqueado": estado["desbloqueado"], "siguiente": estado["siguiente"], "subs": subs,
                "siguiente_global": pendientes[0]["id"] if pendientes else None}

    def detalle_tema(self, cid, tema_id):
        with self.lock:
            return self._info_tema(self.estado(), cid, tema_id)

    def pista(self, cid, eid):
        ej = self.ejercicio(cid, eid)
        if not ej:
            return {"ok": False, "mensaje": "Ejercicio no encontrado"}
        with self.lock:
            est = self.estado()
            prog = est["progreso"].setdefault(self._clave(cid, eid), {})
            usadas = min(len(ej["pistas"]), prog.get("pistas_usadas", 0) + 1)
            prog["pistas_usadas"] = usadas
            self.guardar(est)
            return {"ok": True, "pistas": ej["pistas"][:usadas], "total": len(ej["pistas"])}

    def solucion(self, cid, eid):
        ej = self.ejercicio(cid, eid)
        if not ej:
            return {"ok": False, "mensaje": "Ejercicio no encontrado"}
        with self.lock:
            est = self.estado()
            prog = est["progreso"].setdefault(self._clave(cid, eid), {})
            if not prog.get("veces"):
                prog["solucion_vista_intento"] = True
            self.guardar(est)
            return {"ok": True, "solucion": ej["solucion"]}

    def comprobar(self, cid, eid, codigo="", ruta=""):
        ej = self.ejercicio(cid, eid)
        if not ej:
            return {"ok": False, "fase": "error", "mensaje": "Ejercicio no encontrado"}
        try:
            fuentes = java_runner.leer_fuentes(codigo, ruta)
        except ValueError as e:
            return {"ok": False, "fase": "entrada", "mensaje": str(e)}
        resultado = java_runner.ejecutar_tests(fuentes, ej, self.jdk(), os.path.join(self.base, "java"))
        if resultado.get("ok"):
            self.tests_superados[self._clave(cid, eid)] = True
        # Explicación de profesor de lo que falla (si todo está bien, no hace falta).
        limpio = resultado.get("ok") and not resultado.get("erratas")
        resultado["diagnostico"] = [] if limpio else self.ayuda.diagnosticar(fuentes, resultado)
        self.ayuda.registrar(cid, eid, resultado["diagnostico"])
        self.ultimas_pruebas[self._clave(cid, eid)] = {"codigo": "\n\n".join(c for _, c in fuentes), "resultado": resultado}
        return resultado

    # v3: «preguntar» (el profe con Claude) se ha quitado: Estudio DAM no usa IA.

    def corregir(self, cid, eid, codigo="", ruta=""):
        """Gasta XP para ver tu código hasta el primer fallo y ese trozo ya corregido."""
        ej = self.ejercicio(cid, eid)
        if not ej:
            return {"ok": False, "mensaje": "Ejercicio no encontrado"}
        try:
            fuentes = java_runner.leer_fuentes(codigo, ruta)
        except ValueError as e:
            return {"ok": False, "mensaje": str(e)}
        resultado = java_runner.ejecutar_tests(fuentes, ej, self.jdk(), os.path.join(self.base, "java"))
        if resultado.get("ok") and not resultado.get("erratas"):
            return {"ok": False, "mensaje": "Tu código ya pasa todos los tests: no hay nada que corregir."}
        propuesta = corrector.corregir(fuentes, ej, resultado)
        if not propuesta:
            return {"ok": False, "mensaje": "No he sabido localizar el fallo con precisión, así que no te cobro nada. "
                                            "Prueba con una pista o mira la solución."}
        with self.lock:
            est, cfg = self.estado(), self.config()
            coste = int(cfg.get("coste_correccion_xp", 15))
            if est["xp"] < coste:
                return {"ok": False, "mensaje": f"Necesitas {coste} XP para usar la corrección y tienes {est['xp']}."}
            est["xp"] -= coste
            prog = est["progreso"].setdefault(self._clave(cid, eid), {})
            prog["correcciones"] = prog.get("correcciones", 0) + 1
            est["historial"].append({"fecha": _ahora().isoformat(), "curso": cid, "ejercicio": eid,
                                     "titulo": f"Corrección · {ej['titulo']}", "xp": -coste, "modo": "correccion",
                                     "en_reto": False})
            self.guardar(est)
            propuesta.update(ok=True, coste=coste, xp=est["xp"], nivel=info_nivel(est["xp"]))
            return propuesta

    def completar(self, cid, eid, modo="manual", ayuda=False, extra=False):
        ej = self.ejercicio(cid, eid)
        if not ej:
            return {"ok": False, "mensaje": "Ejercicio no encontrado"}
        clave = self._clave(cid, eid)
        if modo == "tests" and not self.tests_superados.get(clave):
            return {"ok": False, "mensaje": "Primero tienes que pasar todos los tests."}
        with self.lock:
            est, cfg, ahora = self.estado(), self.config(), _ahora()
            hoy = ahora.date()
            curso = self.curso(cid)
            tema_antes = next(e for e in self.estado_temas(est, curso) if e["tema"]["id"] == ej["tema_id"])
            prog = est["progreso"].setdefault(clave, {})
            act, entrada = self._en_reto(est, cid, eid, ahora)
            en_reto = bool(entrada and not entrada["completado"])

            pistas = prog.get("pistas_usadas", 0)
            vio_solucion = prog.get("solucion_vista_intento", False)
            xp = ej["xp"] * (1.0 if modo == "tests" else 0.6) * max(0.4, 1 - 0.15 * pistas)
            if vio_solucion:
                xp *= 0.2
            if not en_reto:
                xp *= 0.5
                if prog.get("ultima", "")[:10] == hoy.isoformat():
                    xp = 0
            if extra:
                xp += 15
            xp = int(round(xp))

            con_ayuda = ayuda or vio_solucion or pistas >= 2 or bool(prog.get("correcciones"))
            caja = 1 if con_ayuda else min(prog.get("caja", 0) + 1, len(INTERVALOS_LEITNER))
            prog.update({
                "caja": caja, "proximo": (hoy + timedelta(days=INTERVALOS_LEITNER[caja - 1])).isoformat(),
                "veces": prog.get("veces", 0) + 1, "ultima": ahora.isoformat(),
                "mejor_modo": "tests" if modo == "tests" or prog.get("mejor_modo") == "tests" else "manual",
                "pistas_usadas": 0, "solucion_vista_intento": False, "correcciones": 0,
                "extra": prog.get("extra", False) or bool(extra),
            })
            self.tests_superados.pop(clave, None)
            est["xp"] += xp

            bonus, reto_completado = 0, False
            if en_reto:
                entrada.update(completado=ahora.isoformat(), modo=modo, xp=xp)
                if all(e["completado"] for e in act["ejercicios"]):
                    bonus = self._cerrar_reto(est, cfg, act, ahora)
                    reto_completado = True

            # ¿Con este sub-ejercicio se completa el tema? → bonus y se desbloquea el siguiente.
            tema_completado = None
            if (not tema_antes["completo"] and eid not in tema_antes["hechos_ids"]
                    and tema_antes["hechos"] + 1 == tema_antes["total"]):
                bonus_tema = int(cfg.get("bonus_tema_xp", 25))
                bonus += bonus_tema
                est["xp"] += bonus_tema
                temas = curso["ejercicios"]
                i = next(k for k, t in enumerate(temas) if t["id"] == ej["tema_id"])
                sig = temas[i + 1] if i + 1 < len(temas) else None
                tema_completado = {"titulo": ej["tema_titulo"], "numero": ej["numero"], "bonus": bonus_tema,
                                   "siguiente_tema": {"id": sig["id"], "titulo": sig["titulo"], "numero": sig["numero"]}
                                   if sig else None}

            est["historial"].append({"fecha": ahora.isoformat(), "curso": cid, "ejercicio": eid,
                                     "titulo": f"{ej['tema_titulo']} · {ej['indice']}/{ej['total_subs']}"
                                     if ej.get("total_subs", 1) > 1 else ej["titulo"],
                                     "xp": xp + bonus, "modo": modo, "en_reto": en_reto})
            # Con N ejercicios cualesquiera hechos ese día, el reto del día cuenta como hecho
            # (aunque no sean los dos que tocaban y aunque ya hayan pasado las horas del reto).
            del_dia = self._reto_del_dia(est, hoy)
            if not reto_completado and del_dia and self._cumple_dia(est, cfg, del_dia):
                extra = self._cerrar_reto(est, cfg, del_dia, ahora)
                bonus += extra
                est["historial"][-1]["xp"] += extra
                reto_completado = True
            self.guardar(est)
            pendientes = self.pendientes_ordenados(est, curso)
            return {"ok": True, "xp": xp, "bonus": bonus, "reto_completado": reto_completado,
                    "en_reto": en_reto, "caja": caja, "nivel": info_nivel(est["xp"]),
                    "tema_completado": tema_completado, "tema_id": ej["tema_id"],
                    "siguiente": pendientes[0]["id"] if pendientes else None}

    # ----------------------------------------------------------- resúmenes
    @staticmethod
    def rachas(est):
        actual = mejor = seguidos = 0
        terminadas = [a for a in est["activaciones"] if a["estado"] != "en_curso"]
        for a in terminadas:
            seguidos = seguidos + 1 if a["estado"] == "completado" else 0
            mejor = max(mejor, seguidos)
        for a in reversed(terminadas):
            if a["estado"] != "completado":
                break
            actual += 1
        return {"actual": actual, "mejor": mejor}

    def _resumen_ejercicio(self, cid, eid):
        ej = self.ejercicio(cid, eid)
        if not ej:
            return {"id": eid, "titulo": eid, "numero": 0, "dificultad": "", "tema": "", "indice": 1, "total_subs": 1}
        return {k: ej.get(k) for k in ("id", "titulo", "numero", "dificultad", "tema", "capitulo_titulo", "xp", "ra",
                                       "indice", "total_subs", "tema_id", "tema_titulo")}

    def _resumen_activacion(self, act):
        if not act:
            return None
        datos = {k: act[k] for k in ("id", "inicio", "limite", "curso", "estado")}
        datos["completado_en"] = act.get("completado_en")
        datos["bonus"] = act.get("bonus", 0)
        datos["ejercicios"] = []
        for e in act["ejercicios"]:
            r = self._resumen_ejercicio(act["curso"], e["id"])
            r.update(tipo=e["tipo"], completado=e["completado"], modo=e["modo"], xp_ganado=e["xp"])
            datos["ejercicios"].append(r)
        return datos

    def _progreso_curso(self, est, curso):
        # El progreso se cuenta en sub-ejercicios (cada tema tiene varios).
        hecho = lambda s: self._hecho(est, curso["id"], s)
        capitulos = []
        for cap in curso["capitulos"]:
            subs = [s for tema in cap["ejercicios"] for s in tema["subs"]]
            capitulos.append({"titulo": cap["titulo"], "ra": cap.get("ra", ""), "total": len(subs),
                              "hechos": sum(1 for s in subs if hecho(s))})
        todos = [s["id"] for s in curso["subejercicios"]]
        temas = self.estado_temas(est, curso)
        return {"id": curso["id"], "nombre": curso["nombre"], "total": len(todos),
                "hechos": sum(1 for s in todos if hecho(s)), "capitulos": capitulos,
                "temas_total": len(temas), "temas_completos": sum(1 for t in temas if t["completo"])}

    def siguiente(self, est, cfg, ahora):
        """El ejercicio al que lleva el botón «¡Al lío!» del dashboard."""
        prog = est["progreso"]


        def tocado(cid, eid):
            p = prog.get(f"{cid}/{eid}", {})
            return bool(p.get("pistas_usadas") or p.get("solucion_vista_intento"))

        def resultado(cid, eid, origen, empezado):
            datos = self._resumen_ejercicio(cid, eid)
            datos.update(curso=cid, origen=origen, empezado=empezado or tocado(cid, eid))
            return datos

        act = self.actual(est)
        # 1) Lo que queda del reto de hoy.
        if act and act["estado"] == "en_curso" and ahora < _dt(act["limite"]):
            for e in act["ejercicios"]:
                if not e["completado"]:
                    hecho_alguno = any(x["completado"] for x in act["ejercicios"])
                    # ¿Ya salió en un día que no se terminó? Entonces es "continuar".
                    arrastrado = any(a["estado"] == "no_finalizado" and any(x["id"] == e["id"] for x in a["ejercicios"])
                                     for a in est["activaciones"] if a is not act)
                    return resultado(act["curso"], e["id"], "reto", hecho_alguno or arrastrado)
        # 2) El siguiente sub-ejercicio pendiente, en orden: termina el tema empezado antes de pasar al siguiente.
        curso = self.curso(cfg["curso_activo"]) or (self.cursos() or [None])[0]
        if not curso:
            return None
        pendientes = self.pendientes_ordenados(est, curso)
        if pendientes:
            sub = pendientes[0]
            tema = curso["por_id"][sub["tema_id"]]
            # "Continuar" si el tema ya está empezado o si este ejercicio salió en un día sin terminar.
            empezado = any(self._hecho(est, curso["id"], s) for s in tema["subs"]) or any(
                a["estado"] == "no_finalizado" and any(x["id"] == sub["id"] for x in a["ejercicios"])
                for a in est["activaciones"])
            return resultado(curso["id"], sub["id"], "pendiente" if empezado else "nuevo", empezado)
        # 3) Todo hecho: el repaso más urgente.
        hechos = sorted(curso["subejercicios"], key=lambda e: prog.get(f"{curso['id']}/{e['id']}", {}).get("proximo", ""))
        return resultado(curso["id"], hechos[0]["id"], "repaso", False) if hechos else None

    def resumen(self):
        with self.lock:
            est, cfg, ahora = self.estado(), self.config(), _ahora()
            act = self.actual(est)
            reto = self._resumen_activacion(act)
            proximo = None
            if act and act["estado"] != "en_curso":
                proximo = self._proximo_reto(cfg, act, ahora).isoformat()
            terminadas = [a for a in est["activaciones"] if a["estado"] != "en_curso"]
            completadas = sum(1 for a in terminadas if a["estado"] == "completado")
            semana = []
            for i in range(6, -1, -1):
                dia = (ahora.date() - timedelta(days=i)).isoformat()
                estados = [a["estado"] for a in est["activaciones"] if a["inicio"][:10] == dia]
                semana.append({"fecha": dia, "estado": self._estado_dia(estados)})
            curso = self.curso(cfg["curso_activo"]) or (self.cursos() or [None])[0]
            hoy = ahora.date().isoformat()
            repasos = sum(1 for k, p in est["progreso"].items()
                          if curso and k.startswith(curso["id"] + "/") and p.get("veces")
                          and p.get("proximo", "9") <= hoy)
            try:
                dias_examen = (date.fromisoformat(cfg["fecha_examen"]) - ahora.date()).days
            except ValueError:
                dias_examen = None
            jdk = self.jdk()
            return {
                "nombre": cfg["nombre"], "ahora": ahora.isoformat(), "xp": est["xp"],
                "nivel": info_nivel(est["xp"]), "racha": self.rachas(est), "reto": reto,
                "proximo_reto": proximo, "puede_empezar": self._puede_activar(est, cfg, ahora),
                "fecha_examen": cfg["fecha_examen"], "dias_examen": dias_examen,
                "stats": {"retos_completados": completadas, "retos_fallidos": len(terminadas) - completadas,
                          "ejercicios_hechos": sum(1 for h in est["historial"] if h.get("modo") != "correccion"),
                          "cumplimiento": round(100 * completadas / len(terminadas)) if terminadas else None},
                "semana": semana,
                "curso": self._progreso_curso(est, curso) if curso else None,
                "repasos_pendientes": repasos,
                "siguiente": self.siguiente(est, cfg, ahora),
                "historial": list(reversed(est["historial"][-6:])),
                "jdk": {"ok": bool(jdk), "version": jdk["version"] if jdk else None},
                "sync": self.info_sync() if self.info_sync else None,
                "config": {k: cfg[k] for k in ("limite_horas", "intervalo_horas", "ejercicios_por_dia",
                                               "recordatorio_minutos", "curso_activo", "hora_reto")}
                          | {"coste_correccion_xp": int(cfg.get("coste_correccion_xp", 15))},
            }

    @staticmethod
    def _estado_dia(estados):
        if "completado" in estados:
            return "completado"
        if "en_curso" in estados:
            return "en_curso"
        if "no_finalizado" in estados:
            return "no_finalizado"
        return "vacio"

    def calendario(self, anio, mes):
        with self.lock:
            est = self.estado()
            prefijo = f"{anio:04d}-{mes:02d}"
            dias = {}
            for a in est["activaciones"]:
                if not a["inicio"].startswith(prefijo):
                    continue
                dia = a["inicio"][:10]
                dias.setdefault(dia, []).append(self._resumen_activacion(a))
            resultado = {dia: {"estado": self._estado_dia([x["estado"] for x in acts]), "retos": acts}
                         for dia, acts in dias.items()}
            return {"anio": anio, "mes": mes, "dias": resultado, "racha": self.rachas(est)}

    def lista_cursos(self):
        with self.lock:
            est, cfg = self.estado(), self.config()
            lista = []
            for c in self.cursos():
                p = self._progreso_curso(est, c)
                lista.append({"id": c["id"], "nombre": c["nombre"], "lenguaje": c["lenguaje"],
                              "descripcion": c["descripcion"], "icono": c["icono"], "color": c["color"],
                              "capitulos": len(c["capitulos"]), "total": p["total"], "hechos": p["hechos"],
                              "activo": c["id"] == cfg["curso_activo"]})
            return {"cursos": lista, "futuros": cfg.get("cursos_futuros", [])}

    def detalle_curso(self, cid):
        curso = self.curso(cid)
        if not curso:
            return None
        with self.lock:
            est, cfg = self.estado(), self.config()
            capitulos = []
            estados = {e["tema"]["id"]: e for e in self.estado_temas(est, curso)}
            for cap in curso["capitulos"]:
                ejercicios = []
                for e in cap["ejercicios"]:
                    t = estados[e["id"]]
                    r = self._resumen_ejercicio(cid, e["id"])
                    r.update(hechos=t["hechos"], total=t["total"], completo=t["completo"],
                             desbloqueado=t["desbloqueado"], siguiente=t["siguiente"],
                             veces=t["hechos"], subs=[{"id": s, "hecho": s in t["hechos_ids"]} for s in e["subs"]])
                    ejercicios.append(r)
                capitulos.append({"titulo": cap["titulo"], "ra": cap.get("ra", ""),
                                  "descripcion": cap.get("descripcion", ""), "ejercicios": ejercicios})
            meta = {k: curso[k] for k in ("id", "nombre", "lenguaje", "descripcion", "icono", "color")}
            meta.update(capitulos=capitulos, activo=cid == cfg["curso_activo"],
                        progreso=self._progreso_curso(est, curso))
            return meta

    def activar_curso(self, cid):
        if not self.curso(cid):
            return {"ok": False, "mensaje": "Curso no encontrado"}
        self.guardar_config({"curso_activo": cid})
        return {"ok": True}
