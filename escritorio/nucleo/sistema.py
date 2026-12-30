"""Integración con Windows: notificaciones, registro de la app y ventana (adaptado de Estudio DAM)."""

import base64
import ctypes
import hashlib
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.sax.saxutils import escape

ES_WINDOWS = os.name == "nt"
SIN_VENTANA = 0x08000000 if ES_WINDOWS else 0
# AppID de PowerShell: de reserva si no se pudo registrar el nuestro (la notificación diría "Windows PowerShell").
APP_ID_POWERSHELL = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
PROTOCOLO = "estudiodam"
TITULO_VENTANA = "Estudio DAM"
APP_ID = "Diego.EstudioDAM"
_identidad = {"comando": None, "icono": None, "registrada": False}
_adoptadas = set()
_iconos = {}  # LR_SHARED conserva los HICON mientras vivan las ventanas de Edge.
_vigilancia = None
_cerrar_vigilancia = threading.Event()


def icono_actual(ruta):
    """Comparte con los accesos un recurso nuevo al cambiar la imagen."""
    try:
        with open(ruta, "rb") as archivo:
            huella = hashlib.sha256(archivo.read()).hexdigest()[:12].upper()
        destino = os.path.join(os.path.dirname(ruta), f"icono-birrete-{huella}.ico")
        if not os.path.isfile(destino):
            shutil.copyfile(ruta, destino)
        return destino
    except OSError:
        return ruta


def notificar(titulo, texto, url=None):
    """Muestra una notificación de Windows. Al pulsarla se abre `url` (estudiodam://...)."""
    if not ES_WINDOWS:
        return
    destino = escape(url or f"{PROTOCOLO}://abrir", {'"': "&quot;"})
    lineas = "".join(f"<text>{escape(t)}</text>" for t in [titulo, *texto.split("\n")][:3])
    xml = (f'<toast activationType="protocol" launch="{destino}" scenario="reminder"><visual>'
           f'<binding template="ToastGeneric">{lineas}</binding></visual>'
           f'<actions><action content="Abrir Estudio DAM" activationType="protocol" arguments="{destino}"/>'
           '<action content="Vale" activationType="system" arguments="dismiss"/></actions>'
           '<audio src="ms-winsoundevent:Notification.Reminder"/></toast>').replace("'", "&apos;")
    app_id = APP_ID if _identidad["registrada"] else APP_ID_POWERSHELL
    script = (
        "$ErrorActionPreference='Stop';"
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml('{xml}');"
        "$t = New-Object Windows.UI.Notifications.ToastNotification $x;"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app_id}').Show($t)"
    )
    codificado = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-EncodedCommand", codificado], creationflags=SIN_VENTANA,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def configurar_identidad(comando, icono):
    identidad_proceso()
    icono = icono_actual(icono)
    _identidad["comando"] = comando
    _identidad["icono"] = icono
    _identidad["registrada"] = _registrar(comando, icono)


def _registrar(comando, icono):
    """Registra la app para el usuario actual (HKCU, sin admin):
    - AppUserModelId: las notificaciones salen con el nombre "Estudio DAM" y su icono.
    - Protocolo estudiodam://: al pulsar una notificación se abre la ventana de la app."""
    if not ES_WINDOWS:
        return False
    import winreg
    clases = r"Software\Classes"
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{clases}\AppUserModelId\{APP_ID}") as k:
            winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, TITULO_VENTANA)
            if icono and os.path.isfile(icono):
                winreg.SetValueEx(k, "IconUri", 0, winreg.REG_SZ, icono)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{clases}\{PROTOCOLO}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Estudio DAM")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{clases}\{PROTOCOLO}\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, f'{comando} --abrir "%1"')
        return True
    except OSError:
        return False


def _navegador_app():
    candidatos = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        shutil.which("msedge") or "",
    ]
    return next((c for c in candidatos if c and os.path.isfile(c)), None)


def abrir_ventana(url, tam="1320,880"):
    """Abre la app en una ventana propia (modo app de Edge/Chrome) o en el navegador.

    Devuelve el hilo que "adopta" la ventana para la barra de tareas (o None).
    """
    partes = urlsplit(url)
    parametros = [(k, v) for k, v in parse_qsl(partes.query, keep_blank_values=True) if k != "escritorio"]
    parametros.append(("escritorio", "1"))
    url = urlunsplit(partes._replace(query=urlencode(parametros)))
    navegador = _navegador_app()
    if navegador:
        try:
            subprocess.Popen([navegador, f"--app={url}", f"--window-size={tam}"],
                             creationflags=SIN_VENTANA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            hilo = threading.Thread(target=_adoptar_durante, args=(15,), daemon=True)
            hilo.start()
            return hilo
        except OSError:
            pass
    webbrowser.open(url)
    return None


def apagar_equipo(reiniciar=False):
    subprocess.Popen(["shutdown", "/r" if reiniciar else "/s", "/t", "0"], creationflags=SIN_VENTANA)


# ---------------------------------------------------------------------------
# Identidad en la barra de tareas
#
# La ventana es de Edge, así que Windows la agrupa con Edge y, si la fijas, fija Edge.
# Etiquetándola con un AppUserModelID propio y un RelaunchCommand, la barra de tareas
# la trata como "Estudio DAM": su propio icono y, al fijarla, vuelve a lanzar la app.
# ---------------------------------------------------------------------------
if ES_WINDOWS:
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                    ("Data4", ctypes.c_ubyte * 8)]

    class _PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]

    class _PROPVARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                    ("r3", ctypes.c_ushort), ("valor", ctypes.c_wchar_p), ("relleno", ctypes.c_void_p)]

    def _guid(texto):
        g = _GUID()
        ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(texto), ctypes.byref(g))
        return g

    _FMTID_APPUSERMODEL = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"
    _IID_IPROPERTYSTORE = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
    _VT_LPWSTR = 31
    _SetValue = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, ctypes.POINTER(_PROPERTYKEY),
                                   ctypes.POINTER(_PROPVARIANT))
    _Simple = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p)
    _Release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)
    _EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    # Sin firmas explícitas ctypes trunca HWND/HICON en Windows de 64 bits.
    _user32 = ctypes.windll.user32
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _user32.LoadImageW.restype = wintypes.HANDLE
    _user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                           wintypes.LPARAM, wintypes.UINT, wintypes.UINT,
                                           ctypes.POINTER(ctypes.c_size_t)]
    _user32.SendMessageTimeoutW.restype = wintypes.LPARAM
    ctypes.windll.kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    ctypes.windll.kernel32.OpenProcess.restype = wintypes.HANDLE
    ctypes.windll.kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    ctypes.windll.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    ctypes.windll.shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND,
        ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]


def _titulo_de_app(titulo):
    return titulo == TITULO_VENTANA or titulo.endswith(" · " + TITULO_VENTANA)


def _es_navegador(hwnd):
    """No adopta un editor u otra aplicación solo porque use el mismo título."""
    clase = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, clase, len(clase))
    if clase.value != "Chrome_WidgetWin_1":
        return False
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proceso = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid.value)
    if not proceso:
        return False
    try:
        nombre = ctypes.create_unicode_buffer(32768)
        largo = wintypes.DWORD(len(nombre))
        if not ctypes.windll.kernel32.QueryFullProcessImageNameW(proceso, 0, nombre, ctypes.byref(largo)):
            return False
        return os.path.basename(nombre.value).lower() in {"msedge.exe", "chrome.exe"}
    finally:
        ctypes.windll.kernel32.CloseHandle(proceso)


def _poner_icono(hwnd):
    ruta = _identidad["icono"]
    if not ruta or not os.path.isfile(ruta):
        return
    for tipo, tam in ((0, 16), (1, 32)):
        clave = (ruta, tam)
        if clave not in _iconos:
            # IMAGE_ICON, LR_LOADFROMFILE | LR_SHARED. No cambiar la clase global de Edge.
            _iconos[clave] = _user32.LoadImageW(None, ruta, 1, tam, tam, 0x10 | 0x8000)
        icono = _iconos[clave]
        if icono:
            resultado = ctypes.c_size_t()
            _user32.SendMessageTimeoutW(hwnd, 0x80, tipo, icono, 0x2, 250, ctypes.byref(resultado))


def _etiquetar(hwnd):
    """Pone a la ventana el AppUserModelID y el comando de relanzamiento de Estudio DAM."""
    store = ctypes.c_void_p()
    iid = _guid(_IID_IPROPERTYSTORE)
    if ctypes.windll.shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid), ctypes.byref(store)) != 0:
        return False
    vtabla = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    set_value = _SetValue(vtabla[6])
    try:
        # Las propiedades de relanzamiento van antes que el ID, como pide la documentación.
        recurso = _identidad["icono"] + ",0" if _identidad["icono"] else None
        propiedades = [(2, _identidad["comando"]), (3, recurso), (4, TITULO_VENTANA), (5, APP_ID)]
        for pid, valor in propiedades:
            if not valor:
                continue
            clave = _PROPERTYKEY(_guid(_FMTID_APPUSERMODEL), pid)
            var = _PROPVARIANT(vt=_VT_LPWSTR, valor=valor)
            if set_value(store, ctypes.byref(clave), ctypes.byref(var)) < 0:
                return False
        # El almacén de una ventana aplica SetValue inmediatamente: no necesita Commit.
    finally:
        _Release(vtabla[2])(store)
    return True


def adoptar_ventanas():
    """Etiqueta todas las ventanas visibles de Estudio DAM que aún no lo estén."""
    if not ES_WINDOWS or not _identidad["comando"]:
        return 0
    encontradas = []

    def visitar(hwnd, _):
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            buffer = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(hwnd, buffer, 256)
            if _titulo_de_app(buffer.value) and _es_navegador(hwnd):
                encontradas.append(hwnd)
        return True

    ctypes.windll.user32.EnumWindows(_EnumProc(visitar), 0)
    _adoptadas.intersection_update(encontradas)  # olvida ventanas cerradas (Windows reutiliza los HWND)
    nuevas = 0
    for hwnd in encontradas:
        _poner_icono(hwnd)  # Edge puede sustituirlo al terminar de cargar el favicon.
        if hwnd not in _adoptadas:
            try:
                if _etiquetar(hwnd):
                    _adoptadas.add(hwnd)
                    nuevas += 1
            except OSError:
                pass
    return nuevas


def iniciar_com():
    """COM en modo multihilo (MTA): a diferencia de CoInitialize (STA), no crea una ventana oculta
    que habría que atender; si no se atiende, Windows da la app por colgada y la cierra."""
    if ES_WINDOWS:
        ctypes.windll.ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED


def _adoptar_durante(segundos):
    iniciar_com()
    try:
        fin = time.monotonic() + segundos
        while time.monotonic() < fin:
            adoptar_ventanas()
            time.sleep(0.5)
    finally:
        if ES_WINDOWS:
            ctypes.windll.ole32.CoUninitialize()


def vigilar_ventanas():
    """Mantiene el icono si Edge lo reemplaza después de cargar o navegar."""
    global _vigilancia
    if not ES_WINDOWS or (_vigilancia and _vigilancia.is_alive()):
        return
    _cerrar_vigilancia.clear()

    def vigilar():
        iniciar_com()
        try:
            while not _cerrar_vigilancia.is_set():
                adoptar_ventanas()
                _cerrar_vigilancia.wait(2)
        finally:
            ctypes.windll.ole32.CoUninitialize()

    _vigilancia = threading.Thread(target=vigilar, name="icono-estudio", daemon=True)
    _vigilancia.start()


def dejar_de_vigilar():
    _cerrar_vigilancia.set()
    if _vigilancia:
        _vigilancia.join(timeout=2)


def identidad_proceso():
    """Pone al proceso actual el AppUserModelID de la app (para que sus ventanas de tkinter
    salgan agrupadas con su icono en la barra de tareas)."""
    if ES_WINDOWS:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_ID))
        except (OSError, AttributeError):
            pass


def identificar_accesos(rutas):
    """Asigna al .lnk el mismo AppID que a la ventana; evita dos grupos al anclar."""
    if not ES_WINDOWS:
        return False
    iniciar_com()
    try:
        obtener = ctypes.windll.shell32.SHGetPropertyStoreFromParsingName
        obtener.argtypes = [wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD,
                            ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        for ruta in rutas:
            if not os.path.isfile(ruta) or not ruta.lower().endswith(".lnk"):
                return False
            store = ctypes.c_void_p()
            iid = _guid(_IID_IPROPERTYSTORE)
            if obtener(ruta, None, 2, ctypes.byref(iid), ctypes.byref(store)) != 0:
                return False
            vtabla = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
            try:
                clave = _PROPERTYKEY(_guid(_FMTID_APPUSERMODEL), 5)
                var = _PROPVARIANT(vt=_VT_LPWSTR, valor=APP_ID)
                if _SetValue(vtabla[6])(store, ctypes.byref(clave), ctypes.byref(var)) < 0:
                    return False
                if _Simple(vtabla[7])(store) < 0:
                    return False
            finally:
                _Release(vtabla[2])(store)
        return True
    finally:
        ctypes.windll.ole32.CoUninitialize()
