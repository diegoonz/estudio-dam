"""Usuario y contraseña de la API, cifrados con DPAPI de Windows (solo los descifra este usuario de Windows).

Se guardan en `datos\\acceso.bin`. Nunca en claro, ni en logs ni en config.json.
"""

import ctypes
import json
import os
from ctypes import wintypes

ES_WINDOWS = os.name == "nt"
ENTROPIA = b"EstudioDAM.acceso.v1"


if ES_WINDOWS:
    class _BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_BLOB), wintypes.LPCWSTR, ctypes.POINTER(_BLOB),
                                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD,
                                          ctypes.POINTER(_BLOB)]
    _crypt32.CryptProtectData.restype = wintypes.BOOL
    _crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_BLOB), ctypes.POINTER(wintypes.LPWSTR),
                                            ctypes.POINTER(_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                                            wintypes.DWORD, ctypes.POINTER(_BLOB)]
    _crypt32.CryptUnprotectData.restype = wintypes.BOOL
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    def _blob(datos):
        buffer = ctypes.create_string_buffer(datos, len(datos))
        return _BLOB(len(datos), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), buffer

    def proteger(datos):
        """Cifra bytes con DPAPI (ámbito: usuario actual)."""
        entrada, _b1 = _blob(datos)
        entropia, _b2 = _blob(ENTROPIA)
        salida = _BLOB()
        if not _crypt32.CryptProtectData(ctypes.byref(entrada), "Estudio DAM", ctypes.byref(entropia),
                                         None, None, 0, ctypes.byref(salida)):
            raise OSError(f"CryptProtectData falló ({ctypes.get_last_error()})")
        try:
            return ctypes.string_at(salida.pbData, salida.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(salida.pbData, ctypes.c_void_p))

    def desproteger(cifrado):
        entrada, _b1 = _blob(cifrado)
        entropia, _b2 = _blob(ENTROPIA)
        salida = _BLOB()
        if not _crypt32.CryptUnprotectData(ctypes.byref(entrada), None, ctypes.byref(entropia),
                                           None, None, 0, ctypes.byref(salida)):
            raise OSError(f"CryptUnprotectData falló ({ctypes.get_last_error()})")
        try:
            return ctypes.string_at(salida.pbData, salida.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(salida.pbData, ctypes.c_void_p))
else:
    def proteger(datos):
        raise OSError("DPAPI solo existe en Windows")

    def desproteger(cifrado):
        raise OSError("DPAPI solo existe en Windows")


def guardar(ruta, usuario, clave):
    cifrado = proteger(json.dumps({"u": usuario, "c": clave}).encode("utf-8"))
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    temporal = ruta + ".tmp"
    with open(temporal, "wb") as f:
        f.write(cifrado)
    os.replace(temporal, ruta)


def cargar(ruta):
    """Devuelve (usuario, clave) o None si no hay fichero, está roto o es de otro usuario de Windows."""
    try:
        with open(ruta, "rb") as f:
            cifrado = f.read()
        datos = json.loads(desproteger(cifrado).decode("utf-8"))
        usuario, clave = datos["u"], datos["c"]
        if isinstance(usuario, str) and isinstance(clave, str) and usuario and clave:
            return usuario, clave
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def borrar(ruta):
    try:
        os.remove(ruta)
    except OSError:
        pass
