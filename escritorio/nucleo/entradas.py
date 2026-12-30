"""Preparar y validar lo que se escribe en la ventanita de apuntar."""

import re
from datetime import datetime


def normalizar_fecha(texto):
    """Acepta 'AAAA-MM-DD', 'DD/MM/AAAA' y, opcional, una hora ('HH:MM'), separada por espacio.

    Devuelve el formato de la API ('AAAA-MM-DD' o 'AAAA-MM-DDTHH:MM'), None si está vacío.
    Lanza ValueError con un mensaje claro si no se entiende.
    """
    texto = (texto or "").strip()
    if not texto:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2}))?", texto)
    if m:
        a, mes, d, h, mi = m.groups()
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:[ T](\d{1,2}):(\d{2}))?", texto)
        if not m:
            raise ValueError("La fecha no se entiende. Usa 2026-11-20, 20/11/2026 o 20/11/2026 18:30")
        d, mes, a, h, mi = m.groups()
    try:
        fecha = datetime(int(a), int(mes), int(d), int(h or 0), int(mi or 0))
    except ValueError:
        raise ValueError("Esa fecha no existe") from None
    if h is None:
        return fecha.strftime("%Y-%m-%d")
    return fecha.strftime("%Y-%m-%dT%H:%M")


def construir(titulo, modulo, tipo, fecha, notas, modulos, tipos):
    """Devuelve el JSON para POST api/manual. Lanza ValueError si algo no vale."""
    titulo = (titulo or "").strip()
    if not titulo:
        raise ValueError("Escribe un título")
    if len(titulo) > 200:
        raise ValueError("El título es demasiado largo (máximo 200 caracteres)")
    if modulo not in modulos:
        raise ValueError("Elige un módulo")
    if tipo not in tipos:
        raise ValueError("Elige un tipo")
    datos = {"titulo": titulo, "modulo": modulo, "tipo": tipo}
    normalizada = normalizar_fecha(fecha)
    if normalizada:
        datos["fecha"] = normalizada
    notas = (notas or "").strip()
    if len(notas) > 1000:
        raise ValueError("Las notas son demasiado largas (máximo 1000 caracteres)")
    if notas:
        datos["notas"] = notas
    return datos
