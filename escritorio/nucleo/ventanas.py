"""Ventanitas de tkinter: pedir el acceso y apuntar tareas. Cada una se ejecuta en su propio proceso
(`--acceso` y `--apuntar`), así la app principal no carga tkinter ni mezcla hilos con él."""

import os
import subprocess
import sys
import tkinter as tk
from tkinter import ttk

from . import acceso, api, entradas, sistema

FUENTE = ("Segoe UI", 10)


def _base(titulo, icono):
    raiz = tk.Tk()
    raiz.title(titulo)
    raiz.resizable(False, False)
    raiz.option_add("*Font", FUENTE)
    try:
        raiz.iconbitmap(icono)
    except tk.TclError:
        pass
    estilo = ttk.Style(raiz)
    if "vista" in estilo.theme_names():
        estilo.theme_use("vista")
    marco = ttk.Frame(raiz, padding=16)
    marco.grid(sticky="nsew")
    return raiz, marco


def _centrar(raiz):
    raiz.update_idletasks()
    x = (raiz.winfo_screenwidth() - raiz.winfo_width()) // 2
    y = (raiz.winfo_screenheight() - raiz.winfo_height()) // 3
    raiz.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    raiz.attributes("-topmost", True)
    raiz.after(300, lambda: raiz.attributes("-topmost", False))
    raiz.focus_force()


# ---------------------------------------------------------------------------
def ventana_acceso(config, ruta_acceso, icono):
    """Pide usuario y contraseña, los comprueba con GET api/estado y los guarda cifrados.
    Devuelve True si quedaron guardados."""
    sistema.identidad_proceso()
    raiz, marco = _base("Estudio DAM — Acceso", icono)
    resultado = {"ok": False}
    previo = acceso.cargar(ruta_acceso)

    ttk.Label(marco, text="Acceso a Estudio DAM", font=("Segoe UI Semibold", 13)).grid(
        row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(marco, text="Para que la app pueda leer tus entregas y avisarte.\n"
                          "Se guardan cifrados con tu usuario de Windows.",
              foreground="#555").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 12))
    ttk.Label(marco, text="Usuario").grid(row=2, column=0, sticky="w", pady=4)
    usuario = ttk.Entry(marco, width=32)
    usuario.grid(row=2, column=1, pady=4, padx=(10, 0))
    ttk.Label(marco, text="Contraseña").grid(row=3, column=0, sticky="w", pady=4)
    clave = ttk.Entry(marco, width=32, show="•")
    clave.grid(row=3, column=1, pady=4, padx=(10, 0))
    mensaje = ttk.Label(marco, text="", foreground="#b00020", wraplength=360, justify="left")
    mensaje.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
    if previo:
        usuario.insert(0, previo[0])

    def entrar(_evento=None):
        u, c = usuario.get().strip(), clave.get()
        if not u or not c:
            mensaje.config(text="Escribe usuario y contraseña.")
            return
        boton.state(["disabled"])
        mensaje.config(text="Comprobando...", foreground="#555")
        raiz.update()
        try:
            api.Cliente(config["url"], u, c, config["timeout_segundos"]).estado()
        except api.ErrorAcceso:
            mensaje.config(text="Usuario o contraseña incorrectos.", foreground="#b00020")
        except api.ErrorApi as e:
            mensaje.config(text=f"No se ha podido comprobar ({e.motivo}). Mira la conexión e inténtalo de nuevo.",
                           foreground="#b00020")
        else:
            try:
                acceso.guardar(ruta_acceso, u, c)
            except OSError as e:
                mensaje.config(text=f"No se pudo guardar: {e}", foreground="#b00020")
            else:
                resultado["ok"] = True
                raiz.destroy()
                return
        boton.state(["!disabled"])

    botones = ttk.Frame(marco)
    botones.grid(row=5, column=0, columnspan=2, sticky="e", pady=(14, 0))
    boton = ttk.Button(botones, text="Entrar", command=entrar)
    boton.grid(row=0, column=0, padx=(0, 8))
    ttk.Button(botones, text="Ahora no", command=raiz.destroy).grid(row=0, column=1)
    raiz.bind("<Return>", entrar)
    raiz.bind("<Escape>", lambda _e: raiz.destroy())
    _centrar(raiz)
    (clave if previo else usuario).focus_set()
    raiz.mainloop()
    return resultado["ok"]


# ---------------------------------------------------------------------------
def ventana_apuntar(servicio, config, icono, modo_apagado, apagar):
    """Ventanita para apuntar tareas. En `modo_apagado` ofrece además «Apagar ahora» (`apagar()`)."""
    sistema.identidad_proceso()
    raiz, marco = _base("Estudio DAM — Apuntar", icono)
    entrada = "apagado" if modo_apagado else "manual"

    ttk.Label(marco, text="¿Tienes algo que apuntar?" if modo_apagado else "Apuntar en Estudio DAM",
              font=("Segoe UI Semibold", 13)).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

    filas = {}

    def fila(n, texto, widget):
        ttk.Label(marco, text=texto).grid(row=n, column=0, sticky="nw", pady=4)
        widget.grid(row=n, column=1, sticky="w", pady=4, padx=(10, 0))
        filas[texto] = widget
        return widget

    titulo = fila(1, "Título", ttk.Entry(marco, width=46))
    modulo = fila(2, "Módulo", ttk.Combobox(marco, values=config["modulos"], state="readonly", width=20))
    tipo = fila(3, "Tipo", ttk.Combobox(marco, values=config["tipos"], state="readonly", width=20))
    modulo.set(config["modulos"][0])
    tipo.set(config["tipos"][0])
    fecha = fila(4, "Fecha", ttk.Entry(marco, width=22))
    ttk.Label(marco, text="opcional · 20/11/2026 o 20/11/2026 18:30", foreground="#666").grid(
        row=4, column=1, sticky="e")
    notas = tk.Text(marco, width=46, height=4, wrap="word", relief="solid", borderwidth=1, font=FUENTE)
    fila(5, "Notas", notas)

    mensaje = ttk.Label(marco, text="", wraplength=420, justify="left")
    mensaje.grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def decir(texto, error=False):
        mensaje.config(text=texto, foreground="#b00020" if error else "#1b6e2d")

    def limpiar():
        titulo.delete(0, "end")
        fecha.delete(0, "end")
        notas.delete("1.0", "end")
        titulo.focus_set()

    def guardar():
        """True si el apunte queda guardado (enviado o en cola) o no había nada que guardar."""
        if not titulo.get().strip():
            return None
        try:
            apunte = entradas.construir(titulo.get(), modulo.get(), tipo.get(), fecha.get(),
                                        notas.get("1.0", "end"), config["modulos"], config["tipos"])
        except ValueError as e:
            decir(str(e), error=True)
            return False
        for b in botones.winfo_children():
            b.state(["disabled"])
        decir("Guardando...")
        raiz.update()
        resultado, texto = servicio.apuntar(apunte, entrada)
        for b in botones.winfo_children():
            b.state(["!disabled"])
        if resultado == "rechazado":
            decir(texto, error=True)
            return False
        decir(texto)
        limpiar()
        return True

    def apuntar_otro(_evento=None):
        guardar()

    def apagar_ya():
        if guardar() is False:
            return  # había algo escrito que no se pudo guardar: no se apaga
        raiz.destroy()
        apagar()

    botones = ttk.Frame(marco)
    botones.grid(row=7, column=0, columnspan=2, sticky="e", pady=(14, 0))
    columna = 0
    ttk.Button(botones, text="Apuntar", command=apuntar_otro).grid(row=0, column=columna, padx=(0, 8))
    if modo_apagado:
        columna += 1
        ttk.Button(botones, text="Apagar ahora", command=apagar_ya).grid(row=0, column=columna, padx=(0, 8))
    columna += 1
    ttk.Button(botones, text="No apagar" if modo_apagado else "Cerrar",
               command=raiz.destroy).grid(row=0, column=columna)
    raiz.bind("<Control-Return>", apuntar_otro)
    raiz.bind("<Escape>", lambda _e: raiz.destroy())
    _centrar(raiz)
    titulo.focus_set()
    raiz.mainloop()


def lanzar_subproceso(argumentos):
    """Ejecuta este mismo programa en otro modo (--acceso / --apuntar) y espera a que acabe."""
    if getattr(sys, "frozen", False):  # EstudioDAM.exe: el propio .exe hace de programa
        orden = [sys.executable, *argumentos]
    else:
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        orden = [sys.executable, os.path.join(raiz, "estudio_escritorio.pyw"), *argumentos]
    return subprocess.run(orden, creationflags=sistema.SIN_VENTANA).returncode
