"""Servidor local de Estudio DAM v3 (solo librería estándar, sin IA ni red saliente).

Escucha en config.HOST:config.PUERTO (127.0.0.1:8790 por defecto). Sirve la web, el Calendario (entradas
manuales), el buscador de apuntes, los carteles y las rutas de los módulos (Hoy, Notas, Retos y el motor de
retos integrado: ver estudio/rutas.py)."""
import json
import os
import re
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.parse
from urllib.parse import parse_qs, urlparse

from . import bd, biblioteca, carteles, config, indexar, lista, metricas, panel, registro, rutas, salud

rutas.cargar()  # rutas de los módulos (hoy, notas, retos, recuperaciones, motor): ver estudio/rutas.py

# Lista cerrada de estáticos: nada de leer rutas arbitrarias del disco.
ESTATICOS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/biblioteca.css": ("biblioteca.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    # Módulos del rediseño v2: cada uno es de un agente (rediseno_css/CONTRATO_MODULOS.md).
    "/hoy.js": ("hoy.js", "application/javascript; charset=utf-8"),
    "/calendario_rapido.js": ("calendario_rapido.js", "application/javascript; charset=utf-8"),
    "/notas.js": ("notas.js", "application/javascript; charset=utf-8"),
    "/retos.js": ("retos.js", "application/javascript; charset=utf-8"),
    "/recuperaciones.js": ("recuperaciones.js", "application/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/icono-192.png": ("icono-192.png", "image/png"),
    "/icono-512.png": ("icono-512.png", "image/png"),
    "/icono-maskable-512.png": ("icono-maskable-512.png", "image/png"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
}
RUTAS_API = {"/api/buscar", "/api/panel", "/api/calendario", "/api/estado", "/api/salud",
             "/api/metricas", "/api/actualizar", "/api/manual",
             "/api/manual/interpretar", "/api/manual/lote", "/api/carteles",
             "/api/tareas", "/api/tareas/hecho", "/api/biblioteca", "/api/biblioteca/archivo"}
ID_VALIDO = re.compile(r"[A-Za-z0-9._-]{1,64}")
ENTRADAS_EXTERNAS = ("escritorio",)
RE_PLANTILLA = re.compile(r"/api/carteles/[1-3](?:/borrar)?")


def plantilla(ruta):
    """Etiqueta de la ruta para las métricas: conjunto fijo, sin ids ni query."""
    if ruta in ESTATICOS or ruta in RUTAS_API:
        return ruta
    if re.fullmatch(r"/api/manual/\d{1,9}", ruta):
        return "/api/manual/{id}"
    if re.fullmatch(r"/api/manual/\d{1,9}/borrar", ruta):
        return "/api/manual/{id}/borrar"
    if RE_PLANTILLA.fullmatch(ruta):
        return re.sub(r"/\d{1,9}", "/{id}", ruta)
    return rutas.plantilla(ruta) or "otra"

candado = threading.Lock()
MAX_CUERPO = 64 * 1024
estado_run = {"indexando": False, "error": ""}


def ejecutar_indexado(id_=None, entrada="boton"):
    """Lanza un indexado de la carpeta local de apuntes. Devuelve False si ya había uno en marcha."""
    with registro.contexto(id_ or registro.nuevo_id(), entrada):
        if not candado.acquire(blocking=False):
            registro.info("repaso_omitido", motivo="ya_en_marcha")
            return False
        estado_run["indexando"] = True
        t0 = time.monotonic()
        registro.info("repaso_inicio")
        ok = True
        try:
            indexar.ciclo_completo()
            estado_run["error"] = ""
        except Exception as e:
            ok = False
            estado_run["error"] = f"{type(e).__name__}: {e}"[:500]
            registro.error("indexado_error", tipo=type(e).__name__, error=estado_run["error"][:300])
        finally:
            estado_run["indexando"] = False
            candado.release()
            registro.info("repaso_fin", ok=ok, duracion_ms=round((time.monotonic() - t0) * 1000))
    return True


def bucle_indexado():
    pausa = threading.Event()
    entrada = "arranque"
    while True:
        ejecutar_indexado(entrada=entrada)
        entrada = "programado"
        pausa.wait(config.INTERVALO_MIN * 60)


def datos_estado():
    res = {"indexando": estado_run["indexando"], "error": estado_run["error"],
           "archivos": 0, "fragmentos": 0, "modulos": {}, "errores": [], "n_errores": 0,
           "carpeta": config.REPO_LOCAL, "carpeta_ok": os.path.isdir(config.REPO_LOCAL)}
    if not os.path.exists(config.DB):
        return res
    con = indexar.abrir_db(config.DB)
    try:
        est = indexar.leer_estado(con)
        res["ultimo_repaso"] = est.get("ultimo_repaso", "")
        res["archivos"] = int(est.get("archivos", 0))
        res["fragmentos"] = int(est.get("fragmentos", 0))
        res["modulos"] = json.loads(est.get("modulos", "{}"))
        res["n_errores"] = con.execute("SELECT COUNT(*) FROM errores").fetchone()[0]
        res["errores"] = [{"ruta": r, "mensaje": m} for r, m in
                          con.execute("SELECT ruta, mensaje FROM errores ORDER BY ruta LIMIT 50")]
    finally:
        con.close()
    return res


class Manejador(BaseHTTPRequestHandler):
    server_version = "EstudioDAM"
    timeout = 30  # segundos sin datos del cliente: corta las conexiones lentas o abandonadas
    _rid = None
    _estado = 0
    _entrada = "boton"
    _extra = None

    def send_response(self, code, message=None):
        self._estado = int(code)
        super().send_response(code, message)

    def end_headers(self):
        if not self._rid:
            self._rid = registro.nuevo_id()
        self.send_header("X-Request-Id", self._rid)
        super().end_headers()

    def _medido(self, atender):
        """Pone id y entrada de la petición, la atiende y registra el evento `http` y la métrica."""
        pedido = self.headers.get("X-Request-Id", "").strip()
        self._rid = pedido if ID_VALIDO.fullmatch(pedido) else registro.nuevo_id()
        entrada = self.headers.get("X-Estudio-Entrada", "").strip().lower()
        self._entrada = entrada if entrada in ENTRADAS_EXTERNAS else "boton"
        self._estado, self._extra = 0, {}
        ruta = urlparse(self.path).path  # nunca la query
        t0 = time.monotonic()
        with registro.contexto(self._rid, self._entrada):
            try:
                if not self._host_ok():
                    self._vaciar()
                    self.close_connection = True
                    self._json({"error": "Host no permitido"}, 403)
                else:
                    atender()
            except Exception as e:
                registro.error("http_excepcion", tipo=type(e).__name__)
                if not self._estado:
                    self.close_connection = True
                    self._json({"error": "Error interno"}, 500)
            ms = round((time.monotonic() - t0) * 1000, 1)
            codigo = self._estado or 500
            metricas.registrar_http(self.command, plantilla(ruta), codigo, ms)
            tranquila = ruta in ESTATICOS or ruta == "/api/salud"
            lento = ms > config.UMBRAL_LENTO_MS
            if codigo >= 500:
                nivel = "error"
            elif codigo >= 400 or lento:
                nivel = "warn"
            else:
                nivel = "debug" if tranquila else "info"
            campos = dict(self._extra, metodo=self.command, ruta=ruta[:200], estado=codigo, ms=ms)
            if lento:
                campos["lento"] = True
            registro.emitir(nivel, "http", **campos)

    def do_GET(self):
        self._medido(self._get)

    def do_POST(self):
        self._medido(self._post)

    def _json(self, datos, codigo=200):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _get(self):
        url = urlparse(self.path)
        ruta = url.path
        if ruta in ESTATICOS:
            nombre, tipo = ESTATICOS[ruta]
            try:
                with open(os.path.join(config.WEB_DIR, nombre), "rb") as f:
                    cuerpo = f.read()
            except OSError:
                return self._json({"error": "no encontrado"}, 404)
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        elif ruta == "/api/buscar":
            p = parse_qs(url.query)
            q = p.get("q", [""])[0][:200]
            self._extra["q_len"] = len(q)  # el texto buscado nunca se registra
            modulo = p.get("modulo", [""])[0][:40]
            try:
                limite = int(p.get("limite", ["20"])[0])
            except ValueError:
                limite = 20
            if not os.path.exists(config.DB):
                return self._json({"resultados": []})
            try:
                res = indexar.buscar(config.DB, q, modulo, limite)
            except sqlite3.Error as e:
                return self._json({"error": f"Búsqueda no disponible: {e}"}, 503)
            self._json({"resultados": res})
        elif ruta == "/api/panel":
            try:
                dias = int(parse_qs(url.query).get("dias", ["60"])[0])
            except ValueError:
                dias = 60
            try:
                self._json(panel.datos_panel(config.DB, dias))
            except sqlite3.Error as e:
                self._json({"error": f"Panel no disponible: {e}"}, 503)
        elif ruta == "/api/calendario":
            parametros = parse_qs(url.query)
            try:
                inicio = int(parametros.get("inicio", [""])[0])
                fin = int(parametros.get("fin", [""])[0])
                self._json(panel.datos_calendario(config.DB, inicio, fin))
            except ValueError:
                self._json({"error": "Intervalo del calendario no válido"}, 400)
            except sqlite3.Error:
                self._json({"error": "Calendario no disponible"}, 503)
        elif ruta == "/api/estado":
            self._json(datos_estado())
        elif ruta == "/api/salud":
            cuerpo, codigo = salud.comprobar()
            self._json(cuerpo, codigo)
        elif ruta == "/api/metricas":
            self._json(metricas.instantanea())
        elif ruta == "/api/tareas":
            try:
                self._json(panel.datos_tareas(config.DB))
            except sqlite3.Error:
                self._json({"error": "Tareas no disponibles"}, 503)
        elif ruta == "/api/carteles":
            self._json({"carteles": carteles.listar()})
        elif re.fullmatch(r"/api/carteles/\d{1,9}", ruta):
            self._cartel(ruta.rsplit("/", 1)[1])
        elif ruta in ("/api/biblioteca", "/api/biblioteca/archivo"):
            self._biblioteca(ruta, parse_qs(url.query))
        elif not self._modulo("GET", ruta, url.query):
            self._json({"error": "no encontrado"}, 404)

    # ---------- rutas de los módulos v2 (estudio/rutas.py) ----------

    def _modulo(self, metodo, ruta, query=""):
        """Atiende una ruta registrada por un módulo. False si no es de ninguno.
        Las rutas de siempre se comprueban antes: un módulo no puede tapar una existente."""
        encontrada = rutas.buscar(metodo, ruta)
        if not encontrada:
            if rutas.existe(ruta):  # la ruta es de un módulo, pero no con este método
                if metodo == "POST":
                    self._vaciar()
                self._json({"error": "Método no permitido"}, 405)
                return True
            return False
        fn, params, opciones, patron = encontrada
        datos = None
        if metodo == "POST":
            datos = self._leer_binario() if opciones["cuerpo"] == "binario" else self._leer_json(opciones["maximo"])
            if datos is None:  # ya se respondió el error
                return True
        q = {k: v[0] for k, v in parse_qs(query).items()}
        p = rutas.peticion(params, q, datos, self._rid, self._entrada, self.headers)
        try:
            res = fn(p)
        except (rutas.ErrorApi, bd.ErrorApi) as e:
            return self._json({"error": str(e)}, e.codigo) or True
        except sqlite3.Error as e:
            registro.error("modulo_bd_error", ruta=patron, tipo=type(e).__name__, detalle=str(e)[:200])
            return self._json({"error": "Base de datos no disponible"}, 503) or True
        if isinstance(res, rutas.Archivo):
            self._archivo(res.cuerpo, res.tipo, res.nombre, inline=res.inline, aislado=res.aislado)
        elif isinstance(res, tuple):
            self._json(res[0], res[1])
        else:
            self._json({"ok": True} if res is None else res)
        return True

    # ---------- carteles de exámenes por evaluación ----------

    def _cartel(self, n):
        try:
            cuerpo, tipo = carteles.leer(n)
        except carteles.ErrorCartel as e:
            return self._json({"error": str(e)}, e.codigo)
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Content-Disposition", "inline")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-cache")  # la web pide ?v=<versión> para ver la nueva
        self.end_headers()
        self.wfile.write(cuerpo)

    def _post_carteles(self, ruta):
        """POST /api/carteles/<n> (cuerpo binario) o /api/carteles/<n>/borrar. False si no es de este grupo."""
        m = re.fullmatch(r"/api/carteles/(\d{1,9})(/borrar)?", ruta)
        if not m:
            return False
        try:
            if m.group(2):
                largo = self._largo()
                if largo is None:  # ya se respondió 400
                    return True
                self._descartar(largo)
                carteles.borrar(m.group(1))
                self._json({"ok": True})
            else:
                datos = self._leer_binario()
                if datos is not None:
                    self._json(carteles.guardar(m.group(1), datos))
        except carteles.ErrorCartel as e:
            self._json({"error": str(e)}, e.codigo)
        except OSError:
            registro.error("cartel_error_disco")
            self._json({"error": "No se pudo guardar la imagen en el servidor"}, 503)
        return True

    # ---------- materiales (explorador de apuntes) ----------

    def _archivo(self, cuerpo, tipo, nombre, inline=False, aislado=False):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        # Los nombres Unicode se conservan sin poder inyectar cabeceras.
        seguro = re.sub(r"[^A-Za-z0-9._-]+", "-", nombre)[:120] or "material"
        disposicion = "inline" if inline else "attachment"
        self.send_header("Content-Disposition", f'{disposicion}; filename="{seguro}"; filename*=UTF-8\'\'{urllib.parse.quote(nombre, safe="")}')
        self.send_header("X-Content-Type-Options", "nosniff")
        if aislado:
            self.send_header("Content-Security-Policy", "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; form-action 'none'")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _biblioteca(self, ruta, q):
        args = [q.get(k, [""])[0] for k in ("modulo", "origen", "ruta")]
        try:
            con = bd.abrir()
            try:
                if ruta == "/api/biblioteca":
                    self._json(biblioteca.listar(con, *args))
                else:
                    cuerpo, tipo, nombre, inline = biblioteca.archivo(con, *args)
                    self._archivo(cuerpo, tipo, nombre, inline=inline,
                                  aislado=tipo.startswith("text/html") or tipo == "image/svg+xml")
            finally:
                con.close()
        except bd.ErrorApi as e:
            self._json({"error": str(e)}, e.codigo)
        except sqlite3.Error as e:
            registro.error("biblioteca_bd_error", tipo=type(e).__name__, detalle=str(e)[:200])
            self._json({"error": "Base de datos no disponible"}, 503)

    def _vaciar(self):
        """Lee y tira el cuerpo (como mucho MAX_CUERPO) antes de un error que no lo usa. Revisión v3: si se
        responde sin leerlo, Windows reinicia la conexión y el cliente ve «conexión anulada» (10053) en vez
        del 403/404/405; era el fallo intermitente de las pruebas HTTP."""
        try:
            self.rfile.read(min(max(0, int(self.headers.get("Content-Length") or 0)), MAX_CUERPO))
        except (ValueError, OSError):
            pass

    def _host_ok(self):
        """Revisión v3 (DNS rebinding): una web ajena cuyo dominio apunte a 127.0.0.1 enviaría su propio
        Host y Origin, que coinciden entre sí, y podría leer las notas o ejecutar Java con /api/motor/corregir.
        Solo se atiende si el Host es este equipo (127.0.0.1, localhost o [::1]) con el puerto del servidor."""
        host = (self.headers.get("Host") or "").strip().lower()
        if not host:
            return False
        nombre, _, puerto = host.rpartition(":") if not host.endswith("]") else (host, "", "")
        if not nombre:
            nombre, puerto = host, ""
        if nombre not in ("127.0.0.1", "localhost", "[::1]"):
            return False
        return puerto in ("", str(self.server.server_address[1]))

    def _origen_ok(self):
        """Rechaza peticiones de otro origen (CSRF): Origin distinto de Host o Sec-Fetch-Site cross-site."""
        if self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
            return False
        origen = self.headers.get("Origin")
        if origen is not None:
            host = (self.headers.get("Host") or "").lower()
            if urlparse(origen).netloc.lower() != host or not host:
                return False
        return True

    def _largo(self):
        """Content-Length como entero (0 si falta), o None tras responder 400 si es negativo o no numérico."""
        try:
            largo = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            largo = -1
        if largo < 0:
            self.close_connection = True
            self._json({"error": "Content-Length no válido"}, 400)
            return None
        return largo

    def _leer_json(self, maximo=MAX_CUERPO):
        """Devuelve el cuerpo como JSON, o None tras responder el error."""
        largo = self._largo()
        if largo is None:
            return None
        if largo > maximo:
            self._descartar(largo)
            self._json({"error": f"Cuerpo demasiado grande (máximo {maximo // 1024} KB)"}, 413)
            self.close_connection = True
            return None
        crudo = self.rfile.read(largo) if largo else b""
        try:
            return json.loads(crudo.decode("utf-8")) if crudo else {}
        except ValueError:
            self._json({"error": "JSON no válido"}, 400)
            return None

    def _post(self):
        ruta = urlparse(self.path).path
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():  # solo se admite Content-Length
            self.close_connection = True
            return self._json({"error": "Se requiere Content-Length (Transfer-Encoding no admitido)"}, 411)
        if not self._origen_ok():
            try:  # se vacía el cuerpo (acotado) para que cerrar la conexión no la reinicie en el cliente
                self.rfile.read(min(max(0, int(self.headers.get("Content-Length") or 0)), MAX_CUERPO))
            except (ValueError, OSError):
                pass
            self.close_connection = True
            return self._json({"error": "Origen no permitido"}, 403)
        if ruta == "/api/actualizar":
            self._vaciar()
            if candado.locked():
                return self._json({"error": "Ya se está actualizando"}, 409)
            threading.Thread(target=ejecutar_indexado, args=(self._rid, self._entrada), daemon=True).start()
            return self._json({"ok": True}, 202)
        if self._post_carteles(ruta) or self._modulo("POST", ruta):
            return
        m = re.fullmatch(r"/api/manual/(\d{1,9})(/borrar)?", ruta)
        if ruta not in ("/api/manual", "/api/tareas/hecho", "/api/manual/interpretar",
                        "/api/manual/lote") and not m:
            self._vaciar()
            return self._json({"error": "no encontrado"}, 404)
        datos = self._leer_json()
        if datos is None:
            return
        try:
            if ruta == "/api/manual":
                return self._json({"ok": True, "id": panel.crear_manual(config.DB, datos)}, 201)
            if ruta == "/api/manual/interpretar":
                texto = datos.get("texto") if isinstance(datos, dict) else None
                return self._json({"filas": lista.interpretar(config.DB, texto)})
            if ruta == "/api/manual/lote":
                entradas = datos.get("entradas") if isinstance(datos, dict) else None
                return self._json({"ok": True, "ids": lista.crear_lote(config.DB, entradas)}, 201)
            if ruta == "/api/tareas/hecho":
                d = datos if isinstance(datos, dict) else {}
                if not panel.marcar_hecho(config.DB, d.get("clave"), d.get("hecho")):
                    return self._json({"error": "no existe esa entrada"}, 404)
                return self._json({"ok": True})
            id_ = int(m.group(1))
            hecho = (panel.borrar_manual(config.DB, id_) if m.group(2)
                     else panel.editar_manual(config.DB, id_, datos))
            if not hecho:
                return self._json({"error": "no existe esa entrada"}, 404)
            self._json({"ok": True})
        except panel.ErrorValidacion as e:
            self._json({"error": str(e)}, 400)
        except sqlite3.Error as e:
            self._json({"error": f"Base de datos no disponible: {e}"}, 503)

    def _descartar(self, largo, tope=1024 * 1024):
        """Antes de un 413, lee y tira el cuerpo si es pequeño (hasta 1 MB): si se cierra sin
        leerlo, Windows reinicia la conexión y el cliente no ve la respuesta. Con cuerpos
        mayores no se lee nada (no vamos a tragarnos 20 MB) y se cierra sin más."""
        if largo > tope:
            return
        restante = largo
        try:
            while restante > 0:
                trozo = self.rfile.read(min(restante, 65536))
                if not trozo:
                    break
                restante -= len(trozo)
        except OSError:
            pass

    def _leer_binario(self):
        """Cuerpo binario de una subida (máximo 20 MB), o None tras responder el error."""
        largo = self._largo()
        if largo is None:
            return None
        if largo <= 0:
            self._json({"error": "El archivo está vacío"}, 400)
            return None
        if largo > config.MAX_SUBIDA:
            self._descartar(largo)
            self._json({"error": "Archivo demasiado grande (máximo 20 MB)"}, 413)
            self.close_connection = True
            return None
        return self.rfile.read(largo)

    def log_message(self, format, *args):
        pass  # lo sustituye el evento `http` (la línea de petición lleva la query)

    def log_error(self, format, *args):
        if args and isinstance(args[0], int):  # petición mal formada: solo el código
            registro.warn("http_malformada", estado=args[0])


def preparar_tablas():
    """Crea las tablas de Notas y Retos ANTES de lanzar el primer indexado.

    Revisión v3: se creaban en la primera petición; si esa petición llegaba durante el primer indexado
    (40 s con 1000 archivos), esperaba el cerrojo de escritura y la pestaña Notas tardaba ~30 s o daba 503."""
    from . import notas, retos
    notas.abrir().close()
    rutas.abrir_bd("retos", retos.SQL).close()


def main():
    with registro.contexto(registro.nuevo_id(), "arranque"):
        registro.info("servidor_inicio", host=config.HOST, puerto=config.PUERTO, intervalo_min=config.INTERVALO_MIN,
                      nivel_log=config.NIVEL_LOG, datos=config.DATOS, apuntes=config.REPO_LOCAL, retos=config.RETOS_DIR)
    os.makedirs(config.DATOS, exist_ok=True)
    try:
        bd.abrir().close()
        preparar_tablas()
    except Exception as e:
        registro.error("bd_inicio_error", tipo=type(e).__name__, error=str(e)[:200])
    # Se reserva el puerto antes de arrancar nada: si ya hay otro Estudio DAM, este se cierra (un solo escritor).
    try:
        srv = Servidor((config.HOST, config.PUERTO), Manejador)
    except OSError as e:
        registro.error("servidor_puerto_ocupado", puerto=config.PUERTO, tipo=type(e).__name__)
        print(f"No puedo usar el puerto {config.PUERTO}: ya hay otro programa (¿otro Estudio DAM abierto?). "
              "Ciérralo o cambia el puerto (variable PUERTO o «puerto» en datos/ajustes.json).", flush=True)
        raise SystemExit(1)
    from . import motor
    motor.iniciar()
    threading.Thread(target=bucle_indexado, daemon=True).start()
    print(f"Estudio DAM en http://{config.HOST}:{config.PUERTO}/  (Ctrl+C para parar)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


class Servidor(ThreadingHTTPServer):
    """En Windows SO_REUSEADDR deja que dos procesos usen el mismo puerto: se pide uso exclusivo para que
    el puerto sirva de «una sola instancia» (dos servidores escribirían a la vez el progreso de Retos)."""
    allow_reuse_address = False
    daemon_threads = True

    def server_bind(self):
        import socket
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__ == "__main__":
    main()
