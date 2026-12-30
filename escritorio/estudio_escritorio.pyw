"""Estudio DAM (escritorio): ventana de la web, avisos de entregas y aviso al apagar.

Uso:
    pythonw estudio_escritorio.pyw            -> arranca (si no lo está) y abre la ventana
    pythonw estudio_escritorio.pyw --inicio   -> arranque de Windows: en segundo plano, sin ventana
    pythonw estudio_escritorio.pyw --abrir    -> solo abre la ventana (también lo usan las notificaciones)
    python  estudio_escritorio.pyw --consola  -> igual, mostrando el log por pantalla
    python  estudio_escritorio.pyw --consola --silencio -> pruebas: sin notificaciones, ventana ni vigilante de apagado
    pythonw estudio_escritorio.pyw --apuntar  -> ventanita para apuntar una tarea

Uso interno / pruebas: --acceso (ventana de usuario y contraseña), --apagar (con --apuntar),
--una-vez (un solo ciclo y salir), --url y --datos (otro servidor u otra carpeta de datos; con --url no se
arranca el servidor local).
"""

import argparse
import atexit
import os
import socket
import sys
import threading
import time
from datetime import datetime

EMPAQUETADO = getattr(sys, "frozen", False)  # True cuando corre como EstudioDAM.exe
# Con el .exe, config.json, icono.ico y datos\ están junto al ejecutable, no en la carpeta temporal.
BASE = os.path.dirname(sys.executable) if EMPAQUETADO else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

from nucleo import config as ajustes, sistema  # noqa: E402
from nucleo.servidor_local import ServidorLocal  # noqa: E402
from nucleo.registro import Registro  # noqa: E402
from nucleo.servicio import Servicio  # noqa: E402


def leer_argumentos(argv=None):
    p = argparse.ArgumentParser(description="Estudio DAM (escritorio)")
    p.add_argument("--consola", action="store_true", help="muestra el log por pantalla")
    p.add_argument("--silencio", action="store_true", help="sin notificaciones, ventana ni vigilante de apagado")
    p.add_argument("--abrir", nargs="?", const="", default=None, help="solo abre la ventana")
    p.add_argument("--inicio", action="store_true", help="arranque de Windows: sin abrir ventana")
    p.add_argument("--apuntar", action="store_true", help="ventanita para apuntar")
    p.add_argument("--apagar", action="store_true", help="con --apuntar: ofrece apagar el equipo")
    p.add_argument("--acceso", action="store_true", help="ventana de usuario y contraseña")
    p.add_argument("--una-vez", action="store_true", help="un solo ciclo y salir")
    p.add_argument("--url", help="otra URL del servidor (pruebas)")
    p.add_argument("--datos", help="otra carpeta de datos (pruebas)")
    p.add_argument("--identificar-accesos", nargs="+", metavar="LNK", help=argparse.SUPPRESS)
    return p.parse_known_args(argv)[0]  # ignora lo que añada Windows al abrir estudiodam://


def tomar_instancia(puerto):
    """Una sola copia en marcha: quien consigue el puerto local es la principal."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(("127.0.0.1", puerto))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def comando_relanzar():
    if EMPAQUETADO:  # la barra de tareas fija el .exe, con su icono
        return f'"{sys.executable}"'
    pythonw =os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    ejecutable = pythonw if os.path.isfile(pythonw) else sys.executable
    return f'"{ejecutable}" "{os.path.abspath(__file__)}"'


def main():
    a = leer_argumentos()
    if a.identificar_accesos:
        return 0 if sistema.identificar_accesos(a.identificar_accesos) else 1
    datos = os.path.abspath(a.datos) if a.datos else os.path.join(BASE, "datos")
    config = ajustes.cargar(BASE, a.url)
    icono = os.path.join(BASE, "icono.ico")
    comunes = (["--url", a.url] if a.url else []) + (["--datos", datos] if a.datos else [])
    registro = Registro(os.path.join(datos, "estudio-escritorio.log"), consola=a.consola)
    ruta_acceso = os.path.join(datos, "acceso.bin")
    permiso_apagado = os.path.join(datos, "permitir_apagado")

    # --- modos de una sola ventana (se ejecutan en su propio proceso) ---
    if a.acceso:
        from nucleo import ventanas
        return 0 if ventanas.ventana_acceso(config, ruta_acceso, icono) else 1
    if a.apuntar:
        from nucleo import ventanas

        def apagar():
            try:  # avisa a la app principal de que este apagado lo ha pedido el usuario
                os.makedirs(datos, exist_ok=True)
                with open(permiso_apagado, "w", encoding="utf-8") as f:
                    f.write(str(time.time()))
            except OSError:
                pass
            sistema.apagar_equipo()

        servicio = Servicio(config, datos, registro)
        ventanas.ventana_apuntar(servicio, config, icono, a.apagar, apagar)
        return 0

    if not a.silencio:
        sistema.configurar_identidad(comando_relanzar(), icono)
    if a.abrir is not None:
        if not a.silencio:
            if a.abrir.startswith("estudiodam://archivo"):
                from nucleo import materiales, ventanas

                def pedir_material():
                    return ventanas.lanzar_subproceso(["--acceso", *comunes]) == 0

                servicio_material = Servicio(config, datos, registro, pedir_acceso=pedir_material)
                try:
                    return 0 if materiales.abrir(a.abrir, config, datos, servicio_material) else 1
                except Exception as e:
                    # El log no incluye enlaces, rutas, cabeceras ni credenciales.
                    registro.evento("material_error", "error", entrada="escritorio", motivo=type(e).__name__)
                    import tkinter as tk
                    from tkinter import messagebox
                    raiz = tk.Tk()
                    raiz.withdraw()
                    try:
                        raiz.iconbitmap(icono)
                    except tk.TclError:
                        pass
                    mensaje = (str(e) if isinstance(e, (ValueError, FileNotFoundError)) else
                               "No se ha podido abrir el material. Comprueba la conexión y el acceso a Estudio DAM.")
                    messagebox.showerror("Estudio DAM · Abrir material", mensaje, parent=raiz)
                    raiz.destroy()
                    return 1
            hilo = sistema.abrir_ventana(config["url"])
            if hilo:
                hilo.join()  # espera a etiquetar la ventana antes de salir
        return 0

    # --- servicio principal ---
    instancia = None
    if not a.silencio:
        instancia = tomar_instancia(int(config["puerto_instancia"]))
        if instancia is None:  # ya hay otra copia: como mucho, abre su ventana
            if not a.inicio:
                hilo = sistema.abrir_ventana(config["url"])
                if hilo:
                    hilo.join()
            return 0

    registro.evento("arranque", entrada="arranque", version=ajustes.VERSION, url=config["url"],
                    silencio=a.silencio, inicio=a.inicio)
    if not a.silencio:
        sistema.vigilar_ventanas()

    def pedir_acceso():
        if a.silencio:
            return False
        from nucleo import ventanas
        return ventanas.lanzar_subproceso(["--acceso", *comunes]) == 0

    notificar = None if a.silencio else sistema.notificar
    servicio = Servicio(config, datos, registro, notificar, pedir_acceso)

    # Servidor local (solo si la URL es local y `servidor.arrancar` está activo): antes de la ventana y los avisos.
    servidor = ServidorLocal(config, BASE, datos, registro, notificar)
    servidor.asegurar()
    atexit.register(servidor.parar)

    vigilante = None
    abierta = threading.Lock()  # una sola ventanita de apuntar a la vez

    def al_cancelar_apagado():
        if not abierta.acquire(blocking=False):
            return
        try:
            from nucleo import ventanas
            ventanas.lanzar_subproceso(["--apuntar", "--apagar", *comunes])
        finally:
            abierta.release()

    def debe_avisar_al_apagar():
        aviso = config.get("aviso_apagado", {})
        if not aviso.get("activo", True):
            return False
        try:  # «Apagar ahora» de la ventanita: esa vez no se bloquea
            if time.time() - os.path.getmtime(permiso_apagado) < 120:
                return False
        except OSError:
            pass
        return datetime.now().strftime("%H:%M") >= aviso.get("desde", "14:05")

    def log_apagado(texto):
        registro.evento("apagado", entrada="apagado", detalle=texto)

    if sistema.ES_WINDOWS and not a.silencio:
        from nucleo.apagado import VigilanteApagado
        vigilante = VigilanteApagado(debe_avisar_al_apagar, al_cancelar_apagado, log_apagado)
        vigilante.iniciar()
    if not a.inicio and not a.silencio and not a.una_vez:
        threading.Timer(0.8, sistema.abrir_ventana, args=(config["url"],)).start()

    entrada = "arranque"
    intervalo = max(1, float(config["intervalo_minutos"])) * 60
    try:
        while True:
            try:
                servicio.ciclo(entrada)
            except Exception as e:  # noqa: BLE001 - el bucle nunca debe morir
                registro.evento("error", "error", entrada, motivo=f"{type(e).__name__}: {e}"[:200])
            if a.una_vez:
                break
            entrada = "programado"
            time.sleep(intervalo)
    except KeyboardInterrupt:
        pass
    if instancia:
        sistema.dejar_de_vigilar()
        instancia.close()
    servidor.parar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
