"""Motor de Retos integrado en Estudio DAM v3 (rutas bajo /api/motor).

Antes la web hablaba con Reto Diario abierto como programa aparte (http://127.0.0.1:8772). Ahora el mismo
servidor de Estudio DAM hace de motor con una copia del núcleo de Reto Diario (estudio/retodiario/):
mismas rutas y mismas respuestas que la API de Reto Diario, pero con el prefijo /api/motor
(/api/resumen -> /api/motor/resumen).

DECISIÓN (un solo escritor por archivo):
  - Del contenido de Reto Diario (config.RETOS_DIR: cursos/, recuperaciones/, conocimiento/, java/) solo se LEE.
  - El progreso de Estudio DAM va en su propia carpeta (config.RETOS_DATOS = datos/retos/): estado.json,
    recuperaciones.json, config.json y ayuda.db, con el mismo formato que Reto Diario. Solo lo escribe este
    proceso (un único servidor por puerto) y con el cerrojo del motor.
  - La primera vez se COPIA el progreso de Reto Diario (datos/estado.json, datos/recuperaciones.json y
    config.json) para no empezar de cero. Nunca se escribe en la carpeta de Reto Diario ni se hace git.
  - Si se sigue usando Reto Diario a la vez, cada app lleva su progreso: no se fusionan (pregunta abierta
    para Diego en revision/Resumen_agente1.md).

Sin IA: el «profe» de Reto Diario (que usaba Claude) no existe aquí; /preguntar responde 410.
"""
import json
import os
import shutil
import threading
import time
from datetime import datetime

from . import config, registro
from .retodiario import java_runner
from .retodiario.motor import Motor
from .retodiario.recuperaciones import Recuperaciones
from .rutas import ErrorApi, ruta

MAX_CODIGO = 256 * 1024
TICK_SEG = 60
CLAVES_FUERA = ("puerto", "origenes_web", "sincronizar_git")   # no aplican dentro de Estudio DAM

_candado = threading.Lock()
_estado = {"motor": None, "recup": None, "base": None, "datos": None, "ultimo_tick": 0.0,
           "actividad": None}   # monotonic de la última petición de la web (Reto Diario medía el ratón)
_jdk = {"info": None}
_comprobando = threading.BoundedSemaphore(2)   # como mucho dos compilaciones a la vez


# ---------------------------------------------------------------- preparación

def _importar_progreso(base, datos):
    """Primera vez: copia el progreso de Reto Diario a la carpeta propia. No toca el origen."""
    os.makedirs(datos, exist_ok=True)
    copiados = []
    for origen, destino in ((os.path.join(base, "datos", "estado.json"), "estado.json"),
                            (os.path.join(base, "datos", "recuperaciones.json"), "recuperaciones.json")):
        dst = os.path.join(datos, destino)
        if not os.path.exists(dst) and os.path.isfile(origen):
            shutil.copy2(origen, dst)
            copiados.append(destino)
    cfg_dst = os.path.join(datos, "config.json")
    cfg_src = os.path.join(base, "config.json")
    if not os.path.exists(cfg_dst) and os.path.isfile(cfg_src):
        try:
            with open(cfg_src, encoding="utf-8") as f:
                cfg = json.load(f)
            if isinstance(cfg, dict):
                cfg = {k: v for k, v in cfg.items() if k not in CLAVES_FUERA}
                cfg["sincronizar_git"] = False
                tmp = cfg_dst + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(cfg, f, ensure_ascii=False, indent=2)
                os.replace(tmp, cfg_dst)
                copiados.append("config.json")
        except (OSError, ValueError):
            pass
    if copiados:
        with open(os.path.join(datos, "importado.json"), "w", encoding="utf-8") as f:
            json.dump({"desde": base, "archivos": copiados,
                       "fecha": datetime.now().replace(microsecond=0).isoformat()}, f, ensure_ascii=False, indent=2)
        registro.info("motor_progreso_importado", archivos=",".join(copiados))


def _motor():
    """El motor (y las recuperaciones) para las carpetas de la configuración actual."""
    base, datos = config.RETOS_DIR, config.RETOS_DATOS
    with _candado:
        if _estado["motor"] is not None and _estado["base"] == base and _estado["datos"] == datos:
            return _estado["motor"], _estado["recup"]
        if not os.path.isdir(os.path.join(base, "cursos")):
            raise ErrorApi(f"No encuentro Reto Diario en {base} (falta la carpeta cursos). "
                           "Cambia «carpeta_retos» en datos/ajustes.json.", 503)
        _importar_progreso(base, datos)
        m = Motor(base, datos)
        _estado.update(motor=m, recup=Recuperaciones(base, datos), base=base, datos=datos, ultimo_tick=0.0)
        return m, _estado["recup"]


def olvidar():
    """Para las pruebas: la próxima llamada vuelve a crear el motor."""
    with _candado:
        _estado.update(motor=None, recup=None, base=None, datos=None, ultimo_tick=0.0)
    _jdk["info"] = None


def jdk_info(lanzar=True):
    """{ok, version, javac, java, mensaje}. Con lanzar=False no busca (devuelve None si aún no se sabe)."""
    if _jdk["info"] is not None or not lanzar:
        return _jdk["info"]
    try:
        m, _ = _motor()
        jdk = m.jdk()
    except ErrorApi:
        jdk = java_runner.buscar_jdk("")
    if jdk:
        info = {"ok": True, "version": jdk.get("version"), "javac": jdk.get("javac"), "java": jdk.get("java"),
                "mensaje": ""}
    else:
        info = {"ok": False, "version": None, "javac": None, "java": None,
                "mensaje": "No encuentro un JDK con javac y java. Instala un JDK (por ejemplo Temurin 21) o pon "
                           "su carpeta en «java_home» de datos/retos/config.json. Sin él puedes leer los retos, "
                           "pero no ejecutar los tests."}
    _jdk["info"] = info
    registro.info("motor_jdk", ok=info["ok"], version=info["version"])
    return info


def marcar_actividad():
    """La web está abierta y en uso (cada petición a /api/motor/* o /api/hoy)."""
    _estado["actividad"] = time.monotonic()


def _segundos_inactivo():
    # Reto Diario solo abre el reto del día si Diego está delante del PC. Aquí el equivalente es que la web
    # haya pedido algo hace poco; si nunca lo ha hecho, se considera inactivo (no se abre nada a escondidas).
    if _estado["actividad"] is None:
        return 10 ** 9
    return time.monotonic() - _estado["actividad"]


def tick(forzar=False):
    """Abre el reto del día y cierra los vencidos (lo que hacía el bucle de Reto Diario)."""
    if not config.RETOS_MOTOR:
        return
    if not forzar and time.monotonic() - _estado["ultimo_tick"] < 30:
        return
    try:
        m, _ = _motor()
    except ErrorApi:
        return
    _estado["ultimo_tick"] = time.monotonic()
    try:
        acciones = m.tick(segundos_inactivo=_segundos_inactivo())
        if acciones:
            registro.info("motor_tick", acciones=",".join(a[0] for a in acciones))
    except Exception as e:  # un fallo del tick no debe tumbar nada
        registro.warn("motor_tick_error", tipo=type(e).__name__)


def iniciar():
    """La llama servidor.main(): busca el JDK y hace ticks periódicos en segundo plano."""
    def bucle():
        try:
            jdk_info()
        except Exception as e:
            registro.warn("motor_jdk_error", tipo=type(e).__name__)
        pausa = threading.Event()
        while True:
            tick(forzar=True)
            pausa.wait(TICK_SEG)
    threading.Thread(target=bucle, daemon=True, name="motor-retos").start()


# ---------------------------------------------------------------- utilidades

def _dict(datos):
    if not isinstance(datos, dict):
        raise ErrorApi("El cuerpo debe ser un objeto JSON", 400)
    return datos


def _texto(d, clave, maximo=200):
    v = d.get(clave, "")
    if v is None:
        v = ""
    if not isinstance(v, str) or len(v) > maximo:
        raise ErrorApi(f"«{clave}» no es válido", 400)
    return v


def _o404(datos, que):
    if not datos:
        raise ErrorApi(f"{que} no encontrado", 404)
    return datos


# ---------------------------------------------------------------- lectura

@ruta("GET", "/api/motor/ping")
def ping(p):
    info = jdk_info(lanzar=False)
    try:
        _motor()
        retos = True
    except ErrorApi:
        retos = False
    return {"ok": True, "app": "estudio-dam", "version": 3, "retos": retos,
            "jdk": info, "profe": False}


@ruta("GET", "/api/motor/resumen")
def resumen(p):
    m, _ = _motor()
    marcar_actividad()
    tick()
    return m.resumen()


@ruta("GET", "/api/motor/cursos")
def cursos(p):
    m, _ = _motor()
    return m.lista_cursos()


@ruta("GET", "/api/motor/curso")
def curso(p):
    m, _ = _motor()
    return _o404(m.detalle_curso(p.query.get("id", "")), "Curso")


@ruta("GET", "/api/motor/ejercicio")
def ejercicio(p):
    m, _ = _motor()
    return _o404(m.detalle_ejercicio(p.query.get("curso", ""), p.query.get("id", "")), "Ejercicio")


@ruta("GET", "/api/motor/tema")
def tema(p):
    m, _ = _motor()
    return _o404(m.detalle_tema(p.query.get("curso", ""), p.query.get("id", "")), "Tema")


@ruta("GET", "/api/motor/recuperaciones")
def recuperaciones(p):
    _, r = _motor()
    return r.lista()


@ruta("GET", "/api/motor/recuperacion")
def recuperacion(p):
    _, r = _motor()
    return _o404(r.detalle(p.query.get("id", "")), "Asignatura")


@ruta("GET", "/api/motor/calendario")
def calendario(p):
    m, _ = _motor()
    try:
        anio, mes = int(p.query.get("anio", 0)), int(p.query.get("mes", 0))
    except ValueError:
        raise ErrorApi("Año o mes no válidos", 400)
    if not (2000 <= anio <= 2100 and 1 <= mes <= 12):
        raise ErrorApi("Año o mes no válidos", 400)
    return m.calendario(anio, mes)


@ruta("GET", "/api/motor/tutor")
def tutor(p):
    return {"configurado": False, "desactivado": True,
            "mensaje": "El profe con IA no está en Estudio DAM: usa las pistas y el diagnóstico de los tests."}


@ruta("GET", "/api/motor/tutor-historial")
def tutor_historial(p):
    return {"mensajes": []}


# ---------------------------------------------------------------- acciones

@ruta("POST", "/api/motor/pista")
def pista(p):
    d = _dict(p.datos)
    m, _ = _motor()
    return m.pista(_texto(d, "curso"), _texto(d, "id"))


@ruta("POST", "/api/motor/solucion")
def solucion(p):
    d = _dict(p.datos)
    m, _ = _motor()
    return m.solucion(_texto(d, "curso"), _texto(d, "id"))


def _fuentes(d):
    return _texto(d, "codigo", MAX_CODIGO), _texto(d, "ruta", 500)


@ruta("POST", "/api/motor/comprobar", maximo=MAX_CODIGO + 8192)
def comprobar(p):
    d = _dict(p.datos)
    m, _ = _motor()
    codigo, ruta_ = _fuentes(d)
    if not _comprobando.acquire(timeout=120):
        raise ErrorApi("Hay otras comprobaciones en marcha; prueba en unos segundos.", 409)
    try:
        t0 = time.monotonic()
        r = m.comprobar(_texto(d, "curso"), _texto(d, "id"), codigo, ruta_)
    finally:
        _comprobando.release()
    registro.info("motor_comprobar", ok=bool(r.get("ok")), fase=r.get("fase"),
                  ms=round((time.monotonic() - t0) * 1000))
    return r


@ruta("POST", "/api/motor/corregir", maximo=MAX_CODIGO + 8192)
def corregir(p):
    d = _dict(p.datos)
    m, _ = _motor()
    codigo, ruta_ = _fuentes(d)
    if not _comprobando.acquire(timeout=120):
        raise ErrorApi("Hay otras comprobaciones en marcha; prueba en unos segundos.", 409)
    try:
        return m.corregir(_texto(d, "curso"), _texto(d, "id"), codigo, ruta_)
    finally:
        _comprobando.release()


@ruta("POST", "/api/motor/completar")
def completar(p):
    d = _dict(p.datos)
    m, _ = _motor()
    modo = d.get("modo", "manual")
    if modo not in ("manual", "tests"):
        raise ErrorApi("«modo» no válido", 400)
    r = m.completar(_texto(d, "curso"), _texto(d, "id"), modo, bool(d.get("ayuda")), bool(d.get("extra")))
    registro.info("motor_completar", ok=bool(r.get("ok")), modo=modo, xp=r.get("xp"))
    return r


@ruta("POST", "/api/motor/empezar")
def empezar(p):
    m, _ = _motor()
    return m.empezar_ahora()


@ruta("POST", "/api/motor/curso-activo")
def curso_activo(p):
    d = _dict(p.datos)
    m, _ = _motor()
    return m.activar_curso(_texto(d, "curso"))


@ruta("POST", "/api/motor/recuperacion-comprobar")
def recup_comprobar(p):
    d = _dict(p.datos)
    _, r = _motor()
    return r.comprobar(_texto(d, "asignatura"), _texto(d, "tema"), _texto(d, "id"), d.get("respuesta"))


@ruta("POST", "/api/motor/recuperacion-caso")
def recup_caso(p):
    d = _dict(p.datos)
    _, r = _motor()
    return r.marcar_caso(_texto(d, "asignatura"), _texto(d, "caso"), bool(d.get("hecho")))


@ruta("POST", "/api/motor/recuperacion-fecha")
def recup_fecha(p):
    d = _dict(p.datos)
    _, r = _motor()
    return r.poner_fecha(_texto(d, "asignatura"), _texto(d, "fecha", 20))


@ruta("POST", "/api/motor/preguntar")
def preguntar(p):
    raise ErrorApi("El profe con IA no está en Estudio DAM (sin IA).", 410)


@ruta("POST", "/api/motor/tutor-borrar")
def tutor_borrar(p):
    return {"ok": True}
