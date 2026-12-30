"""Aviso al apagar el equipo.

Windows, antes de apagar o reiniciar, pregunta a cada ventana con WM_QUERYENDSESSION si puede cerrar.
Una ventana oculta de la app contesta "todavía no" (y explica el motivo con ShutdownBlockReasonCreate)
cuando es más tarde de la hora configurada. Windows muestra entonces su pantalla de sistema:

    Estudio DAM — ¿Tienes tareas que apuntar?      [Apagar de todos modos]  [Cancelar]

- "Apagar de todos modos": se apaga sin más.
- "Cancelar": Windows avisa con WM_ENDSESSION(FALSE) y se abre la ventanita para apuntar;
  desde ella se puede apagar después (esa vez ya no se bloquea).

La ventana tiene su propio hilo con su bucle de mensajes: si nadie atendiera sus mensajes,
Windows daría la app por colgada.
"""

import ctypes
import threading
import time
from ctypes import wintypes

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_DESTROY = 0x0002
ENDSESSION_CRITICAL = 0x40000000
ENDSESSION_LOGOFF = 0x80000000
MOTIVO = "¿Tienes tareas que apuntar? Pulsa Cancelar para apuntarlas antes de apagar."

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class VigilanteApagado:
    """`debe_avisar()` decide si toca bloquear; `al_cancelar()` se llama cuando el usuario pulsa Cancelar."""

    def __init__(self, debe_avisar, al_cancelar, log):
        self.debe_avisar = debe_avisar
        self.al_cancelar = al_cancelar
        self.log = log
        self.hwnd = None
        self._bloqueado = False
        self._permitir_hasta = 0.0
        self._proc = WNDPROC(self._wndproc)  # referencia viva: si se libera, Windows llamaría a basura

    def permitir_apagado(self, segundos=120):
        """El siguiente apagado (en los próximos `segundos`) no se bloquea: lo ha pedido el usuario."""
        self._permitir_hasta = time.time() + segundos

    def iniciar(self):
        hilo = threading.Thread(target=self._bucle, name="vigilante-apagado", daemon=True)
        hilo.start()
        return hilo

    # ------------------------------------------------------------------------
    def _wndproc(self, hwnd, msg, wparam, lparam):
        user32 = ctypes.windll.user32
        try:
            if msg == WM_QUERYENDSESSION:
                return 0 if self._consulta(hwnd, lparam) else 1
            if msg == WM_ENDSESSION:
                if self._bloqueado:
                    self._bloqueado = False
                    user32.ShutdownBlockReasonDestroy(hwnd)
                    if not wparam:
                        self.log("Apagado cancelado: abriendo la ventana para apuntar tareas")
                        threading.Thread(target=self.al_cancelar, daemon=True).start()
                return 0
        except Exception as e:  # noqa: BLE001 - una excepción aquí no puede llegar a Windows
            self.log(f"Error en el vigilante de apagado: {e!r}")
            return 1 if msg == WM_QUERYENDSESSION else 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _consulta(self, hwnd, lparam):
        """True si hay que pedir a Windows que espere."""
        flags = lparam & 0xFFFFFFFF
        if flags & (ENDSESSION_CRITICAL | ENDSESSION_LOGOFF):
            return False
        if time.time() < self._permitir_hasta or not self.debe_avisar():
            return False
        if not self._bloqueado:
            ctypes.windll.user32.ShutdownBlockReasonCreate(hwnd, MOTIVO)
            self._bloqueado = True
            self.log("Apagado detectado: pidiendo a Windows que espere (¿tareas que apuntar?)")
            threading.Thread(target=self._reserva, daemon=True).start()
        return True

    def _reserva(self):
        """Por si Windows no manda WM_ENDSESSION al cancelar: pasado un rato, si seguimos vivos,
        es que el apagado no siguió adelante."""
        time.sleep(60)
        if self._bloqueado:
            self._bloqueado = False
            ctypes.windll.user32.ShutdownBlockReasonDestroy(self.hwnd)
            self.al_cancelar()

    def _bucle(self):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                           wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.ShutdownBlockReasonCreate.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
        user32.ShutdownBlockReasonDestroy.argtypes = [wintypes.HWND]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        # Que nos pregunten antes que al resto de apps (Edge, etc.): 0x3FF es el nivel más alto para apps.
        kernel32.SetProcessShutdownParameters(0x3FF, 0)

        instancia = kernel32.GetModuleHandleW(None)
        clase = WNDCLASSW()
        clase.lpfnWndProc = self._proc
        clase.hInstance = instancia
        clase.lpszClassName = "EstudioDAMVigilanteApagado"
        user32.RegisterClassW(ctypes.byref(clase))
        # Ventana normal de nivel superior pero nunca visible: las ventanas "solo mensajes"
        # (HWND_MESSAGE) no reciben WM_QUERYENDSESSION.
        self.hwnd = user32.CreateWindowExW(0, clase.lpszClassName, "Estudio DAM", 0, 0, 0, 0, 0,
                                           None, None, instancia, None)
        if not self.hwnd:
            self.log("No se pudo crear la ventana del vigilante de apagado")
            return
        self.log("Vigilante de apagado activo")
        mensaje = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(mensaje), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(mensaje))
            user32.DispatchMessageW(ctypes.byref(mensaje))
