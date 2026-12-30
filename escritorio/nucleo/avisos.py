"""Cálculo de los avisos (24 h y 2 h antes) a partir del panel. Sin red ni disco: solo lógica."""

from datetime import datetime, timedelta, timezone

RETENCION = timedelta(days=30)  # cuánto se recuerda un aviso ya enviado


def parsear_fecha(texto):
    """ISO 8601 a datetime con zona horaria. Sin zona se toma la hora local. None si no hay fecha válida."""
    if not isinstance(texto, str) or not texto:
        return None
    try:
        d = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.astimezone()


def _numero(h):
    return int(h) if float(h).is_integer() else h


def clave_aviso(evento, fecha, horas):
    """Incluye la fecha: si la entrega se mueve, vuelve a avisar."""
    return f"{evento.get('clave', '')}|{fecha.isoformat()}|{_numero(horas)}"


def calcular(eventos, avisados, ahora, horas_antes=(24, 2)):
    """Devuelve (a_enviar, avisados_nuevo).

    - Ignora lo hecho, lo sin fecha, los apuntes y lo ya vencido.
    - Con cada umbral cruzado (quedan ≤ 24 h, ≤ 2 h) se avisa una vez. Si se cruzan varios de golpe
      (el PC estaba apagado), solo se manda el más urgente, pero todos quedan como enviados.
    - `avisados` es {clave: marca_de_tiempo}; se devuelve una copia sin los antiguos.
    """
    umbrales = sorted({float(h) for h in horas_antes if float(h) > 0}, reverse=True)
    nuevo = {k: v for k, v in avisados.items() if ahora.timestamp() - float(v) < RETENCION.total_seconds()}
    a_enviar = []
    for evento in eventos or []:
        if evento.get("hecho") or evento.get("tipo") in ("apunte", "aviso"):
            continue
        fecha = parsear_fecha(evento.get("fecha"))
        if fecha is None:
            continue
        faltan = fecha - ahora
        if faltan <= timedelta(0):
            continue
        cruzados = [h for h in umbrales if faltan <= timedelta(hours=h)]
        pendientes = [h for h in cruzados if clave_aviso(evento, fecha, h) not in nuevo]
        if not pendientes:
            continue
        for h in cruzados:
            nuevo.setdefault(clave_aviso(evento, fecha, h), ahora.timestamp())
        urgente = min(pendientes)
        a_enviar.append({"clave": evento.get("clave", ""), "umbral": _numero(urgente), "faltan": faltan,
                         "fecha": fecha, "titulo": evento.get("titulo", "(sin título)"),
                         "modulo": evento.get("modulo", ""), "tipo": evento.get("tipo", "")})
    a_enviar.sort(key=lambda a: a["fecha"])
    return a_enviar, nuevo


def texto_aviso(aviso, ahora=None):
    """(título, texto) para la notificación."""
    ahora = ahora or datetime.now(timezone.utc)
    local = aviso["fecha"].astimezone()
    hoy = ahora.astimezone().date()
    if local.date() == hoy:
        cuando = f"hoy a las {local:%H:%M}"
    elif local.date() == hoy + timedelta(days=1):
        cuando = f"mañana a las {local:%H:%M}"
    else:
        cuando = f"el {local:%d/%m} a las {local:%H:%M}"
    minutos = int(aviso["faltan"].total_seconds() // 60)
    resto = f"{minutos} min" if minutos < 60 else f"{minutos // 60} h"
    etiqueta = " · ".join(p for p in (aviso["modulo"], aviso["tipo"]) if p)
    return aviso["titulo"], f"{etiqueta}\nQuedan {resto}: vence {cuando}"
