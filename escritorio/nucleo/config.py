"""Configuración de Estudio DAM escritorio: config.json mezclado con valores por defecto."""

import json
import os
from urllib.parse import urlsplit

VERSION = "1.0.0"

DEFECTO = {
    "url": "http://127.0.0.1:8790/",
    "intervalo_minutos": 5,
    "avisos_horas_antes": [24, 2],
    "aviso_apagado": {"activo": True, "desde": "14:05"},
    "puerto_instancia": 48767,
    "timeout_segundos": 15,
    "modulos": ["AD", "DI", "PSP", "PMDM", "SGE", "IPPE", "BigData", "Sostenibilidad", "Otros"],
    "tipos": ["tarea", "entrega", "examen", "apunte", "evento", "ejercicio"],
    # Servidor local de Estudio DAM (C:\EstudioDAM\app). Por defecto no se arranca: lo activa config.json.
    "servidor": {"arrancar": False, "carpeta_app": "..\\app", "python": "", "puerto": 8790, "espera_segundos": 20},
}


def es_local(url):
    """True si la URL apunta a este mismo equipo (127.0.0.1, localhost o ::1)."""
    try:
        return (urlsplit(url).hostname or "").lower() in ("127.0.0.1", "localhost", "::1")
    except ValueError:
        return False


def cargar(base, url=None):
    """Lee `config.json` de `base`. Si `url` viene dada (pruebas), pisa la del fichero."""
    config = json.loads(json.dumps(DEFECTO))  # copia profunda
    ruta = os.path.join(base, "config.json")
    try:
        with open(ruta, encoding="utf-8") as f:
            leido = json.load(f)
        if isinstance(leido, dict):
            for clave, valor in leido.items():
                if isinstance(valor, dict) and isinstance(config.get(clave), dict):
                    config[clave].update(valor)
                else:
                    config[clave] = valor
    except (OSError, ValueError):
        pass  # sin fichero o roto: valen los valores por defecto
    if url:
        config["url"] = url
        config["servidor"]["arrancar"] = False  # --url (pruebas): nunca se lanza el servidor propio
    config["url"] = str(config["url"]).strip().rstrip("/") + "/"
    # Sin usuario ni contraseña solo cuando es el servidor local que gestiona esta app.
    config["sin_acceso"] = bool(config["servidor"].get("arrancar")) and es_local(config["url"])
    horas = []
    for h in config.get("avisos_horas_antes", []):
        try:
            if float(h) > 0:
                horas.append(float(h))
        except (TypeError, ValueError):
            pass
    config["avisos_horas_antes"] = sorted(set(horas), reverse=True) or [24.0, 2.0]
    return config
