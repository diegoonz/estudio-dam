"""Configuración de Estudio DAM v3 (app local, sin IA ni red saliente).

Todo tiene un valor por defecto pensado para el PC de Diego. Se puede cambiar de dos formas (manda la
variable de entorno si existen las dos):
  - variables de entorno (PUERTO, DATOS, MODULOS_DIR, RETOS_DIR...), útil para pruebas;
  - el archivo `ajustes.json` dentro de la carpeta de datos, por ejemplo:
        {"puerto": 8790, "carpeta_apuntes": "D:\\\\ModulosDAM",
         "carpeta_retos": "D:\\\\ModulosDAM\\\\RetosProgramacion", "intervalo_min": 60}
"""
import json
import os

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(APP_DIR, "web")

# Carpeta de datos: BD, carteles, progreso de Retos y ajustes. Dentro de la app y fuera de git.
DATOS = os.path.abspath(os.environ.get("DATOS") or os.path.join(APP_DIR, "datos"))


def _ajustes():
    try:
        with open(os.path.join(DATOS, "ajustes.json"), encoding="utf-8-sig") as f:
            datos = json.load(f)
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


AJUSTES = _ajustes()


def _valor(entorno, clave, defecto):
    v = os.environ.get(entorno)
    if v not in (None, ""):
        return v
    v = AJUSTES.get(clave)
    return defecto if v in (None, "") else v


# Servidor: solo en este PC (127.0.0.1). Puerto fijo para que la app de escritorio lo encuentre.
HOST = str(_valor("HOST", "host", "127.0.0.1"))
PUERTO = int(_valor("PUERTO", "puerto", 8790))
INTERVALO_MIN = int(_valor("INTERVALO_MIN", "intervalo_min", 60))   # minutos entre indexados de los apuntes

DB = os.environ.get("DB") or os.path.join(DATOS, "estudio.db")

# Apuntes que indexa el buscador (carpeta local; ya no hay git pull).
MODULOS_DIR = os.path.abspath(str(_valor("MODULOS_DIR", "carpeta_apuntes", r"D:\ModulosDAM")))
REPO_LOCAL = os.environ.get("REPO_LOCAL") or MODULOS_DIR   # compatibilidad: indexar/biblioteca usan este nombre
REPO_DIR = REPO_LOCAL

# Retos: contenido (cursos, recuperaciones, java/) de Reto Diario, solo lectura.
RETOS_DIR = os.path.abspath(str(_valor("RETOS_DIR", "carpeta_retos", os.path.join(MODULOS_DIR, "RetosProgramacion"))))
# Progreso propio de Retos en Estudio DAM (estado.json, recuperaciones.json, config.json, ayuda.db).
RETOS_DATOS = os.environ.get("RETOS_DATOS") or os.path.join(DATOS, "retos")
RETOS_MOTOR = str(_valor("RETOS_MOTOR", "retos_motor", "1")) not in ("0", "false", "no")  # ticks del reto diario

# Observabilidad
NIVEL_LOG = os.environ.get("NIVEL_LOG", "info").strip().lower()   # debug, info, warn o error
UMBRAL_SALUD_MIN = int(os.environ.get("UMBRAL_SALUD_MIN", "150"))  # minutos sin indexado correcto = degradado
UMBRAL_LENTO_MS = int(os.environ.get("UMBRAL_LENTO_MS", "1000"))   # petición lenta

# Topes
MAX_SUBIDA = 20 * 1024 * 1024                                      # bytes de un cuerpo binario (carteles)
# Contra bombas de descompresión: un .docx/.pptx es un zip y un PDF puede tener miles de páginas.
MAX_DESCOMPRIMIDO = 100 * 1024 * 1024                              # suma de tamaños descomprimidos
MAX_RATIO_ZIP = 100                                                # descomprimido / comprimido
MAX_PAGINAS_PDF = 500
