"use strict";
// Estudio DAM · módulo «Retos» (#/retos, /training, /cursos, /curso/<id>, /reto/<curso>/<id>):
// Reto Diario integrado (panel, training, cursos y ficha del reto), racha y motor de retos del propio servidor.
// Dueño: agente de Retos. Contrato: rediseno_css/CONTRATO_MODULOS.md (§3 y §9: arquitectura).
// Marcado: rediseno_css/NOTAS_MAQUETADOR_V2.md, apartado F. Servidor: estudio/retos.py (/api/retos).
//
// Arquitectura (v3): el servidor de Estudio DAM trae el motor de Reto Diario integrado bajo «api/motor/…»
// (mismas rutas y respuestas que la API de Reto Diario, mismo origen, sin CORS). Esta web lee de él, le
// manda las acciones (tests, pistas, solución, completar) y, si no está disponible (falta la carpeta de
// retos), lee del espejo de solo lectura «api/retos/…». No hay chat con IA.

(() => {
  const A = window.EstudioApp;
  const { $, h, api, toast, textoError, md, bloqueCodigo, confirmar, pref } = A;

  const MOTOR = "api/motor";                        // motor integrado, mismo origen
  const MAX_CODIGO = 200 * 1024;                    // caracteres de código que se mandan al motor
  const CACHE_MS = 20000;
  const reducido = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---------- iconos (SVG en línea, constantes del código; nunca datos) ----------
  const ICO = {
    reloj: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    check: '<path d="M4.5 12.5l5 5L19.5 7"/>',
    aspa: '<path d="M6 6l12 12M18 6L6 18"/>',
    triangulo: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
    luna: '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    pc: '<rect x="3" y="4" width="18" height="12" rx="1"/><path d="M8 20h8M12 16v4"/>',
    enchufe: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>',
    guion: '<path d="M7 12h10"/>',
    flecha: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    repetir: '<path d="M4 12a8 8 0 0 1 14-5.3L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.3L4 15M4 20v-5h5"/>',
    play: '<path d="M8 5l11 7-11 7z"/>',
    llama: '<path d="M12 2.5s5.5 4.2 5.5 10.2a5.5 5.5 0 0 1-11 0c0-2.2 1-3.8 2.2-5 .1 1.8.8 2.8 1.8 3.2C10 7.5 11.4 5 12 2.5z"/>',
    bandera: '<path d="M5 21V4h13l-3 4.5 3 4.5H5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>',
    matraz: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4A2 2 0 0 0 19 18l-5-9V3M8 14h8"/>',
    ondas: '<path d="M4 9c3-3 5 3 8 0s5 3 8 0M4 15c3-3 5 3 8 0s5 3 8 0"/>',
    llaves: '<path d="M8 4c-2 0-3 1-3 3v2c0 1-1 3-2 3 1 0 2 2 2 3v2c0 2 1 3 3 3M16 4c2 0 3 1 3 3v2c0 1 1 3 2 3-1 0-2 2-2 3v2c0 2-1 3-3 3"/><path d="M12 8v5M12 16.5v.5"/>',
    ojo: '<path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  };
  function svg(nombre, tam = 18) {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: tam, height: tam, fill: "none", stroke: "currentColor",
      "stroke-width": "1.75", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" })) s.setAttribute(k, v);
    s.classList.add("ico");
    s.innerHTML = ICO[nombre] || ICO.info; // constante del código
    return s;
  }

  // ---------- utilidades ----------
  const dos = (n) => String(n).padStart(2, "0");
  const claveDia = (d) => `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}`;
  const fechaDe = (iso) => { const d = iso ? new Date(iso) : null; return d && !isNaN(d) ? d : null; };
  const hrefReto = (curso, id) => `#/retos/reto/${encodeURIComponent(curso)}/${encodeURIComponent(id)}`;
  const hrefCurso = (curso) => `#/retos/curso/${encodeURIComponent(curso)}`;

  // «Volver» de la ficha: a donde se venía dentro de la app (Hoy, Panel, Training, curso) y, si se entró por
  // enlace directo, al curso. No usa history.back() a ciegas.
  let rutaPrevia = "";
  window.addEventListener("hashchange", (ev) => {
    try { const p = new URL(ev.oldURL).hash; if (!/^#\/retos\/reto\//.test(p)) rutaPrevia = p; } catch (e) { rutaPrevia = ""; }
  });
  function ponerVolverFicha(curso, nombreCurso) {
    const a = $("reto-volver");
    if (!a) return;
    let href = hrefCurso(curso), txt = "Curso", nombre = nombreCurso ? `al curso ${nombreCurso}` : "al curso";
    if (rutaPrevia === "#/retos/training") { href = rutaPrevia; txt = "Training"; nombre = "a Training"; }
    else if (rutaPrevia === "#/retos") { href = rutaPrevia; txt = "Panel"; nombre = "al panel de Retos"; }
    else if (rutaPrevia === "" || rutaPrevia === "#/") { href = "#/"; txt = "Hoy"; nombre = "a Hoy"; }
    else if (rutaPrevia === "#/retos/cursos") { href = rutaPrevia; txt = "Cursos"; nombre = "a los cursos"; }
    a.setAttribute("href", href);
    a.setAttribute("aria-label", `Volver ${nombre}`);
    a.querySelector("span").textContent = txt;
  }
  const DIF = { facil: "Fácil", media: "Media", dificil: "Difícil" };
  const difDe = (t) => { const k = String(t || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); return DIF[k] ? k : "media"; };
  const pct = (a, b) => (b > 0 ? Math.max(0, Math.min(100, Math.round((100 * a) / b))) : 0);

  function duracion(ms) {
    const min = Math.max(0, Math.floor(ms / 60000));
    const hh = Math.floor(min / 60), mm = min % 60;
    if (hh >= 36) return `${Math.round(hh / 24)} días`;
    return hh ? `${hh} h ${dos(mm)} min` : `${mm} min`;
  }
  function textoP(nodo, texto) { // Markdown en línea dentro de un <p> (pistas, notas)
    const frag = md(texto);
    const unico = frag.childNodes.length === 1 && frag.firstChild.tagName === "P";
    nodo.append(...(unico ? [...frag.firstChild.childNodes] : [...frag.childNodes]));
    return nodo;
  }
  function vacio(texto) { return h("p", { class: "vacio-panel" }, texto); }

  // ---------- estado del módulo ----------
  const S = {
    motor: "off", motivo: "apagado", jdk: null, ultimoPing: 0, ping: null,
    resumen: null, fuente: null, error: null, tResumen: 0, cargando: null,
    cursos: null, tCursos: 0, curso: new Map(), calendario: new Map(),
    primeros: null, sincronizando: false,
  };
  let resolverPrimeros;
  S.primeros = new Promise((r) => { resolverPrimeros = r; });

  // ---------- red: motor local y servidor ----------
  function conTiempo(ms) { const c = new AbortController(); const t = setTimeout(() => c.abort(), ms); return { signal: c.signal, fin: () => clearTimeout(t) }; }

  async function motorPedir(ruta, { metodo = "GET", cuerpo = null, ms = 10000 } = {}) {
    const t = conTiempo(ms);
    const opciones = { method: metodo, cache: "no-store", credentials: "same-origin", signal: t.signal };
    if (metodo === "POST") {
      opciones.headers = { "Content-Type": "application/json", "X-Reto-Diario": "1" };
      opciones.body = JSON.stringify(cuerpo || {});
    }
    let r;
    try { r = await fetch(MOTOR + ruta.replace(/^\/api/, ""), opciones); }
    catch (e) {
      const err = new Error(e && e.name === "AbortError" ? "El motor de retos ha tardado demasiado en responder." : "No puedo hablar con el servidor de Estudio DAM. ¿Sigue en marcha?");
      err.motor = true;
      throw err;
    } finally { t.fin(); }
    let d = null;
    try { d = await r.json(); } catch (e) { /* sin JSON */ }
    if (!r.ok) {
      const err = new Error((d && (d.error || d.mensaje)) || `El motor de retos respondió ${r.status}`);
      err.status = r.status;
      throw err;
    }
    return d;
  }
  const motorGet = (ruta, ms) => motorPedir(ruta, { ms });
  const motorPost = (ruta, cuerpo, ms) => motorPedir(ruta, { metodo: "POST", cuerpo, ms });

  // Lee del motor si está en marcha (datos al segundo); si falla o no está, del espejo del servidor.
  async function leer(rutaMotor, rutaServidor) {
    if (S.motor === "on") {
      try { return { datos: await motorGet(rutaMotor), fuente: "motor" }; }
      catch (e) { if (e.motor) ponerMotor("off", "apagado"); else throw e; }
    }
    return { datos: await api.get(rutaServidor), fuente: "servidor" };
  }

  // ---------- detección del motor ----------
  // GET api/motor/ping → {ok, retos, jdk: {ok, version, mensaje}|null}. Motor «on» si encuentra la carpeta de retos.
  async function sondear() {
    const t = conTiempo(3000);
    try {
      const r = await fetch(MOTOR + "/ping", { cache: "no-store", credentials: "same-origin", signal: t.signal });
      if (!r.ok) return ["off", "apagado", null];
      const d = await r.json();
      if (!d || !d.retos) return ["off", "sin-retos", null];
      return ["on", "", d.jdk || null];
    } catch (e) { return ["off", "apagado", null]; }
    finally { t.fin(); }
  }

  function comprobarMotor(forzar = false) {
    if (S.ping) return S.ping;
    if (!forzar && Date.now() - S.ultimoPing < 15000) return Promise.resolve(S.motor);
    S.ping = sondear().then(([m, motivo, jdk]) => { S.ultimoPing = Date.now(); S.jdk = jdk; ponerMotor(m, motivo); return m; })
      .finally(() => { S.ping = null; });
    return S.ping;
  }

  // Aviso de #aviso-motor: sin carpeta de retos, sin servidor o sin JDK. Con jdk sin comprobar (null) no avisa.
  function textoAviso() {
    if (S.motor === "off") {
      return S.motivo === "sin-retos"
        ? "No encuentro la carpeta de Reto Diario; cámbiala en Ajustes / datos\\ajustes.json (clave carpeta_retos)."
        : "No puedo hablar con el motor de retos. Comprueba que Estudio DAM sigue en marcha.";
    }
    if (S.jdk && S.jdk.ok === false) return S.jdk.mensaje || "No encuentro un JDK con javac y java: no se pueden ejecutar los tests.";
    return "";
  }
  function pintarAviso() {
    const caja = $("aviso-motor");
    if (!caja) return;
    const txt = textoAviso();
    caja.hidden = !txt;
    const span = caja.querySelector("span");
    if (span) span.textContent = txt;
  }

  function ponerMotor(m, motivo = "") {
    const antes = S.motor;
    S.motor = m;
    S.motivo = m === "on" ? "" : motivo;
    document.body.dataset.motor = m;
    if (S.motivo) document.body.dataset.motorMotivo = S.motivo; else delete document.body.dataset.motorMotivo;
    for (const b of document.querySelectorAll("[data-necesita-motor]")) {
      if (m === "on") { b.removeAttribute("aria-disabled"); if (b.dataset.titleOff && b.title === b.dataset.titleOff) b.removeAttribute("title"); }
      else { b.setAttribute("aria-disabled", "true"); b.title = b.dataset.titleOff || "No encuentro la carpeta de Reto Diario"; }
    }
    pintarAviso();
    if (antes !== m) {
      A.emitir("retos:motor", { motor: m });
      S.calendario.clear();
      if (m === "on") { sincronizarAyudas(); cargarResumen(true); }
    }
  }

  // Pistas y soluciones vistas sin motor (móvil): se aplican al motor por nivel y se marcan aplicadas.
  async function sincronizarAyudas() {
    if (S.sincronizando || S.motor !== "on") return;
    S.sincronizando = true;
    try {
      const { pendientes = [] } = await api.get("api/retos/pendientes");
      for (const p of pendientes.slice(0, 50)) {
        const q = `?curso=${encodeURIComponent(p.curso)}&id=${encodeURIComponent(p.id)}`;
        let d;
        try { d = await motorGet("/api/ejercicio" + q); }
        catch (e) { if (e.status === 404) { await api.post("api/retos/pendientes/aplicado", { curso: p.curso, id: p.id, actualizado: p.actualizado }); } continue; }
        const prog = d.progreso || {};
        const posterior = prog.ultima && prog.ultima >= p.actualizado; // se completó después: ya no cuenta
        if (!posterior) {
          let usadas = Number(prog.pistas_usadas) || 0;
          const objetivo = Math.min(Number(p.pistas) || 0, Number(d.pistas_total) || 0);
          for (let i = 0; usadas < objetivo && i < 10; i++) usadas = ((await motorPost("/api/pista", { curso: p.curso, id: p.id })).pistas || []).length;
          if (p.solucion && !prog.solucion_vista_intento && !prog.veces) await motorPost("/api/solucion", { curso: p.curso, id: p.id });
        }
        await api.post("api/retos/pendientes/aplicado", { curso: p.curso, id: p.id, actualizado: p.actualizado });
      }
    } catch (e) { console.warn("[retos] no se pudieron aplicar las ayudas pendientes", e); }
    finally { S.sincronizando = false; }
  }

  // ---------- datos ----------
  function cargarResumen(forzar = false) {
    if (!forzar && S.resumen && Date.now() - S.tResumen < CACHE_MS) return Promise.resolve(S.resumen);
    if (S.cargando) return S.cargando;
    S.cargando = leer("/api/resumen", "api/retos/resumen")
      .then(({ datos, fuente }) => {
        S.resumen = datos; S.fuente = fuente; S.error = null; S.tResumen = Date.now();
        pintarComun();
        resolverPrimeros(datos);
        return datos;
      })
      .catch((e) => { S.error = e; resolverPrimeros(null); pintarComun(); throw e; })
      .finally(() => { S.cargando = null; });
    return S.cargando;
  }

  async function cargarCursos(forzar = false) {
    if (!forzar && S.cursos && Date.now() - S.tCursos < CACHE_MS) return S.cursos;
    S.cursos = (await leer("/api/cursos", "api/retos/cursos")).datos;
    S.tCursos = Date.now();
    return S.cursos;
  }

  async function cargarCurso(id, forzar = false) {
    const ya = S.curso.get(id);
    if (!forzar && ya && Date.now() - ya.t < CACHE_MS) return ya.datos;
    const { datos } = await leer(`/api/curso?id=${encodeURIComponent(id)}`, `api/retos/curso/${encodeURIComponent(id)}`);
    S.curso.set(id, { t: Date.now(), datos });
    return datos;
  }

  // Ficha: el catálogo (enunciado, ejemplos) sale del servidor; el estado (pistas, reto, solución), del motor si está.
  async function cargarEjercicio(curso, id) {
    const q = `?curso=${encodeURIComponent(curso)}&id=${encodeURIComponent(id)}`;
    const [srv, mot] = await Promise.allSettled([
      api.get(`api/retos/ejercicio/${encodeURIComponent(curso)}/${encodeURIComponent(id)}`),
      S.motor === "on" ? motorGet("/api/ejercicio" + q) : Promise.reject(new Error("sin motor")),
    ]);
    if (mot.status === "rejected" && mot.reason && mot.reason.motor) ponerMotor("off", "apagado");
    if (srv.status === "rejected" && mot.status === "rejected") throw srv.reason;
    const base = srv.status === "fulfilled" ? srv.value : {};
    if (mot.status !== "fulfilled") return { ...base, fuente: "servidor" };
    const m = mot.value;
    const out = { ...m, ...base, fuente: "motor" };
    for (const k of ["pistas", "pistas_total", "progreso", "en_reto", "completado_hoy", "tipo_reto", "solucion", "limite", "tests_superados", "tema_info"]) {
      if (k in m) out[k] = m[k];
    }
    if (!base.tests) out.tests = m.tests;
    return out;
  }

  function invalidar() { S.tResumen = 0; S.tCursos = 0; S.curso.clear(); S.calendario.clear(); }

  // ---------- estados derivados ----------
  function retoDeHoy(res = S.resumen) {
    const ahora = new Date();
    const reto = res && res.reto;
    const proximo = fechaDe(res && res.proximo_reto);
    if (!reto) return { estado: "sin-reto", reto: null, proximo };
    const inicio = fechaDe(reto.inicio), limite = fechaDe(reto.limite);
    const deHoy = inicio && claveDia(inicio) === claveDia(ahora);
    if (reto.estado === "en_curso" && limite && ahora < limite) return { estado: "activo", reto, limite, proximo };
    if (deHoy && reto.estado === "completado") return { estado: "completado", reto, proximo };
    if (deHoy && (reto.estado === "no_finalizado" || reto.estado === "en_curso")) return { estado: "no-finalizado", reto, proximo };
    return { estado: "sin-reto", reto: null, proximo };
  }

  function racha() {
    if (!S.resumen || !S.resumen.racha) return null;
    const dias = Number(S.resumen.racha.actual) || 0;
    const hoy = retoDeHoy();
    const pendiente = hoy.estado === "activo" && hoy.reto.ejercicios.some((e) => !e.completado);
    return { dias, mejor: Number(S.resumen.racha.mejor) || 0, estado: dias === 0 ? "rota" : pendiente ? "en-riesgo" : "viva" };
  }

  function nivel() {
    const n = S.resumen && S.resumen.nivel;
    if (!n) return null;
    return { nivel: n.nivel, xp: n.xp_nivel, xpSiguiente: n.xp_siguiente, xpTotal: S.resumen.xp, titulo: n.titulo };
  }

  // ---------- pintado común: chip de racha, HUD de Hoy y tarjetas de «Reto de hoy» ----------
  function pintarComun() {
    const r = racha();
    const chip = $("chip-racha");
    if (chip && r) {
      chip.hidden = false;
      chip.dataset.estado = r.estado;
      chip.querySelector(".racha-num").textContent = String(r.dias);
      const oculto = chip.querySelector(".visualmente-oculto");
      const extra = r.estado === "en-riesgo" ? ", en riesgo: haz el reto de hoy" : r.estado === "rota" ? ", sin racha" : "";
      if (oculto) oculto.textContent = ` días de racha${extra}`;
      chip.title = `Racha: ${r.dias} ${r.dias === 1 ? "día" : "días"}${extra}`;
    }
    for (const art of tarjetasHoy) if (art.isConnected) pintarRetoHoy(art);
    if (A.vista === "retos" && rutaActual && rutaActual.sub === "panel") pintarPanel();
    A.emitir("retos:datos", { racha: r, nivel: nivel() });
    A.emitir("retos:cambiado", { racha: r, nivel: nivel() });
  }

  function pintarHud(caja) {
    if (!caja) return;
    const r = racha(), n = nivel();
    const itR = caja.querySelector('.hud-item[data-hud="racha"]');
    if (itR && r) {
      itR.dataset.estado = r.estado;
      const sub = r.estado === "rota" ? "empieza hoy" : r.estado === "en-riesgo" ? "hoy se pierde" : "sigue así";
      itR.querySelector(".hud-val").replaceChildren(h("strong", { class: "hud-num" }, `${r.dias} ${r.dias === 1 ? "día" : "días"}`), h("span", { class: "hud-sub" }, sub));
      const a = itR.querySelector(".hud-enlace");
      if (a) a.setAttribute("aria-label", `Racha: ${r.dias} ${r.dias === 1 ? "día" : "días"}, ${sub}. Ir a Retos`);
    }
    const itN = caja.querySelector('.hud-item[data-hud="nivel"]');
    if (itN && n) {
      itN.querySelector(".hud-etq").textContent = `Nivel ${n.nivel}`;
      itN.querySelector(".hud-val").replaceChildren(
        h("span", { class: "hud-xp", role: "progressbar", "aria-label": "Experiencia del nivel", "aria-valuemin": "0", "aria-valuemax": String(n.xpSiguiente), "aria-valuenow": String(n.xp) },
          h("i", { style: `width:${pct(n.xp, n.xpSiguiente)}%` })),
        h("strong", { class: "hud-num" }, `${n.xp}/${n.xpSiguiente}`), h("span", { class: "hud-sub" }, "XP"));
    }
  }

  // Reto de hoy: el mismo componente en Hoy (#hoy-reto) y en el panel (#retos-hoy).
  const tarjetasHoy = new Set();
  let relojTarjetas = null;

  function asegurarReloj() {
    if (relojTarjetas) return;
    relojTarjetas = setInterval(() => {
      let alguna = false;
      for (const art of [...tarjetasHoy]) {
        if (!art.isConnected) { tarjetasHoy.delete(art); continue; }
        if (art.closest("[hidden]")) continue;
        if (art.dataset.estado === "activo") { alguna = true; actualizarCuenta(art); }
        else if (art.dataset.estado === "sin-reto") { alguna = true; if (!art.contains(document.activeElement)) pintarRetoHoy(art); }
      }
      const cuenta = document.querySelector(".retos-training .tr-cuenta");
      if (cuenta && A.vista === "retos" && rutaActual && rutaActual.sub === "training") { alguna = true; pintarCuentaTraining(); }
      const hoy = retoDeHoy();
      if (hoy.estado === "activo" && hoy.limite && new Date() >= hoy.limite) cargarResumen(true).catch(() => {});
      if (hoy.estado === "sin-reto" && hoy.proximo && new Date() >= hoy.proximo && Date.now() - S.tResumen > 60000) cargarResumen(true).catch(() => {});
      if (!alguna) { clearInterval(relojTarjetas); relojTarjetas = null; }
    }, 30000);
  }

  // Cada 30 s solo cambian el texto de «Quedan» y la barra (sin repintar: no se pierde el foco).
  // El lector de pantalla solo oye el aviso al cruzar 1 h y 10 min.
  function actualizarCuenta(art) {
    const hoy = retoDeHoy();
    if (hoy.estado !== "activo") { pintarRetoHoy(art); return; }
    const queda = Math.max(0, hoy.limite - new Date());
    const total = Math.max(1, fechaDe(hoy.reto.limite) - fechaDe(hoy.reto.inicio));
    const grande = art.querySelector(".hoy-grande");
    if (grande) grande.textContent = duracion(queda);
    const barra = art.querySelector(".hoy-barra");
    if (barra) {
      barra.setAttribute("aria-valuenow", String(Math.round(queda / 60000)));
      barra.setAttribute("aria-valuetext", `Quedan ${duracion(queda)} de ${duracion(total)}`);
      barra.firstElementChild.style.width = pct(queda, total) + "%";
    }
    const umbral = queda < 600000 ? "10min" : queda < 3600000 ? "1h" : "";
    if (queda < 3600000) art.dataset.quedan = "poco"; else delete art.dataset.quedan;
    if (umbral && art.dataset.umbral !== umbral) {
      art.dataset.umbral = umbral;
      let voz = art.querySelector(".retos-voz");
      if (!voz) art.append(voz = h("span", { class: "visualmente-oculto retos-voz", role: "status" }));
      voz.textContent = `Reto de hoy: quedan ${duracion(queda)}`;
    }
  }

  function barraTiempo(limite, total) {
    const queda = Math.max(0, limite - new Date());
    const minTotal = Math.round(total / 60000), minQueda = Math.round(queda / 60000);
    return h("div", { class: "hoy-barra", role: "progressbar", "aria-label": "Tiempo restante del reto", "aria-valuemin": "0",
      "aria-valuemax": String(minTotal), "aria-valuenow": String(minQueda), "aria-valuetext": `Quedan ${duracion(queda)} de ${duracion(total)}` },
    h("i", { style: `width:${pct(queda, total)}%` }));
  }

  function filaEjercicio(e, estadoReto) {
    const hecho = !!e.completado;
    const est = hecho ? "hecho" : estadoReto === "no-finalizado" ? "perdido" : "pendiente";
    const marca = hecho ? svg("check") : est === "perdido" ? svg("aspa") : null;
    const xp = hecho ? (e.xp_ganado || e.xp || 0) : (e.xp || 0);
    const textoEstado = { hecho: "(hecho)", perdido: "(no se hizo)", pendiente: "(pendiente)" }[est];
    return h("li", { class: "hoy-ej", "data-estado": est },
      h("a", { class: "hoy-ej-enlace", href: hrefReto(e.curso || S.retoCurso || "", e.id) },
        h("span", { class: "hoy-ej-marca", "aria-hidden": "true" }, marca || String(e.n)),
        h("span", { class: "hoy-ej-txt" },
          h("span", { class: "hoy-ej-titulo" }, e.titulo || e.id, " ", h("span", { class: "visualmente-oculto" }, textoEstado)),
          h("span", { class: "hoy-ej-meta" },
            h("span", { class: "hoy-ej-cap" }, capituloCorto(e)),
            e.tipo ? h("span", { class: "tipo-reto", "data-tipo": e.tipo === "repaso" ? "repaso" : "nuevo" }, e.tipo === "repaso" ? "REPASO" : "NUEVO") : null,
            e.dificultad ? h("span", { class: "dif", "data-dif": difDe(e.dificultad) }, DIF[difDe(e.dificultad)]) : null)),
        h("span", { class: "hoy-ej-xp" }, `+${xp} XP`)));
  }

  function capituloCorto(e) {
    const tema = e.tema_titulo && e.total_subs > 1 ? `${e.tema_titulo} · ${e.indice}/${e.total_subs}` : (e.tema_titulo || "");
    return tema || e.capitulo_titulo || "";
  }

  function pintarRetoHoy(art) {
    if (!art) return;
    tarjetasHoy.add(art);
    const idT = (art.getAttribute("aria-labelledby") || `${art.id}-t`);
    const cab = (texto, icono) => h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo", id: idT }, "Reto de hoy"), h("span", { class: "estado-chip" }, icono ? svg(icono, 12) : null, texto));
    const notaMotor = h("p", { class: "hoy-nota-motor" }, svg("enchufe"), "Sin motor de retos no se puede corregir");
    if (!S.resumen) {
      art.dataset.estado = "sin-reto";
      delete art.dataset.quedan;
      const txt = S.error ? "No se ha podido leer tu progreso de retos." : "Cargando tu reto…";
      art.replaceChildren(cab("Sin reto", "luna"), h("div", { class: "hoy-vacio" }, svg("pc", 40), h("div", null, h("h3", null, txt),
        h("p", null, S.error ? textoError(S.error) : "Un momento."))), notaMotor);
      return;
    }
    const hoy = retoDeHoy();
    art.dataset.estado = hoy.estado;
    delete art.dataset.quedan;
    if (hoy.estado === "sin-reto") {
      const futuro = hoy.proximo && hoy.proximo > new Date();
      art.replaceChildren(cab("Sin reto", "luna"), h("div", { class: "hoy-vacio" }, svg("pc", 40), h("div", null,
        h("h3", null, futuro ? `Próximo reto en ${duracion(hoy.proximo - new Date())}` : "Se activa en cuanto abras Retos"),
        h("p", null, futuro ? `Cada día se activan dos ejercicios, uno nuevo y uno de repaso. Tendrás ${limiteHoras()} h para hacerlos.`
          : "Los retos del día arrancan la primera vez que abres Retos cada día."))), notaMotor);
      asegurarReloj();
      return;
    }
    const reto = hoy.reto;
    S.retoCurso = reto.curso;
    const ejercicios = reto.ejercicios.map((e, i) => ({ ...e, n: i + 1, curso: reto.curso }));
    const hechos = ejercicios.filter((e) => e.completado).length;
    const lista = h("ul", { class: "hoy-ejercicios" }, ejercicios.map((e) => filaEjercicio(e, hoy.estado)));
    let lado;
    if (hoy.estado === "activo") {
      const total = Math.max(1, fechaDe(reto.limite) - fechaDe(reto.inicio));
      const queda = hoy.limite - new Date();
      if (queda < 3600000) art.dataset.quedan = "poco";
      const pendiente = ejercicios.find((e) => !e.completado);
      lado = h("div", { class: "hoy-lado" },
        h("p", null, h("span", { class: "hoy-etq" }, "Quedan"), " ", h("strong", { class: "hoy-grande" }, duracion(queda))),
        barraTiempo(hoy.limite, total),
        h("p", { class: "hoy-nota" }, `${hechos} de ${ejercicios.length} hechos · ${duracion(total)} en total`),
        h("a", { class: "btn primario grande", href: pendiente ? hrefReto(reto.curso, pendiente.id) : "#/retos/training" }, hechos ? "Continuar" : "¡Al lío!"));
      art.replaceChildren(cab("En curso", "reloj"), h("div", { class: "hoy-cuerpo" }, lista, lado), notaMotor);
      asegurarReloj();
      return;
    }
    if (hoy.estado === "completado") {
      const xp = ejercicios.reduce((s, e) => s + (Number(e.xp_ganado) || 0), 0) + (Number(reto.bonus) || 0);
      const futuro = hoy.proximo && hoy.proximo > new Date();
      lado = h("div", { class: "hoy-lado" },
        h("p", { class: "hoy-resultado" }, svg("check"), "¡Reto completado!"),
        h("p", null, h("span", { class: "hoy-xp" }, `+${xp} XP`)),
        futuro ? h("p", { class: "hoy-nota" }, `Próximo reto en ${duracion(hoy.proximo - new Date())}`) : null,
        h("a", { class: "btn", href: "#/retos" }, "Ver mi panel"));
      art.replaceChildren(cab("Completado", "check"), h("div", { class: "hoy-cuerpo" }, lista, lado), notaMotor);
      return;
    }
    lado = h("div", { class: "hoy-lado" },
      h("p", { class: "hoy-resultado" }, svg("triangulo"), "El reto de hoy no se terminó a tiempo"),
      h("p", { class: "hoy-nota" }, `Hechos ${hechos} de ${ejercicios.length}. Mañana se activa uno nuevo.`),
      h("a", { class: "btn", href: "#/retos/training" }, "Ver los ejercicios"));
    art.replaceChildren(cab("No finalizado", "triangulo"), h("div", { class: "hoy-cuerpo" }, lista, lado), notaMotor);
  }

  const limiteHoras = () => (S.resumen && S.resumen.config && S.resumen.config.limite_horas) || 6;

  // ---------- vista: panel ----------
  const SEM = { completado: ["hecho", "Hecho", "check"], no_finalizado: ["no-finalizado", "No finalizado", "aspa"], en_curso: ["en-curso", "En curso", "reloj"], vacio: ["libre", "Libre", "guion"] };

  function pintarPanel() {
    const pant = document.querySelector(".retos-panel");
    pintarRetoHoy($("retos-hoy"));
    const res = S.resumen;
    const semana = pant.querySelector(".semana-retos");
    const caja = pant.querySelector(".rp-caja");
    const stats = pant.querySelector(".stats-par");
    const cuenta = pant.querySelector(".cuenta-recu");
    const caps = pant.querySelector(".capitulos");
    if (!res) {
      const t = S.error ? "No se ha podido leer tu progreso: " + textoError(S.error) : "Cargando…";
      semana.replaceChildren(h("li", { "data-estado": "libre" }, h("span", { class: "sem-txt" }, t)));
      caps.replaceChildren(h("li", null, vacio(t)));
      return;
    }
    const hoyClave = claveDia(new Date());
    semana.replaceChildren(...(res.semana || []).map((d) => {
      const [est, txt, ico] = SEM[d.estado] || SEM.vacio;
      const f = new Date(d.fecha + "T12:00");
      const dia = f.toLocaleDateString("es-ES", { weekday: "short" }).replace(".", "");
      return h("li", { "data-estado": est, "aria-current": d.fecha === hoyClave ? "date" : null },
        h("span", { class: "sem-dia" }, dia.charAt(0).toUpperCase() + dia.slice(1), " ", h("b", null, String(f.getDate()))),
        h("span", { class: "sem-marca", "aria-hidden": "true" }, svg(ico)),
        h("span", { class: "sem-txt" }, txt));
    }));

    const n = nivel();
    caja.querySelector(".nivel").replaceChildren(
      h("span", { class: "nivel-num", "aria-hidden": "true" }, String(n.nivel)),
      h("div", { class: "nivel-txt" }, h("strong", null, `Nivel ${n.nivel} · ${n.titulo}`),
        h("span", null, `${n.xp} / ${n.xpSiguiente} XP · faltan ${n.xpSiguiente - n.xp} para el ${n.nivel + 1}`)));
    const barra = caja.querySelector(".barra-xp");
    barra.setAttribute("aria-label", `Experiencia del nivel ${n.nivel}`);
    barra.setAttribute("aria-valuemax", String(n.xpSiguiente));
    barra.setAttribute("aria-valuenow", String(n.xp));
    barra.firstElementChild.style.width = pct(n.xp, n.xpSiguiente) + "%";

    const r = racha();
    const sR = stats.querySelector('[data-stat="racha"]');
    sR.dataset.estado = r.estado;
    sR.replaceChildren(h("span", { class: "stat-etq" }, h("span", { class: "stat-ico" }, svg("llama")), "Racha"),
      h("strong", { class: "stat-num" }, String(r.dias)),
      h("span", { class: "stat-sub" }, r.estado === "rota" ? `Empieza hoy · mejor: ${r.mejor}` : r.estado === "en-riesgo" ? "Haz el reto de hoy para no perderla" : `${r.dias === 1 ? "día" : "días"} seguidos · mejor: ${r.mejor}`));
    const rep = Number(res.repasos_pendientes) || 0;
    stats.querySelector('[data-stat="repasos"]').replaceChildren(
      h("span", { class: "stat-etq" }, h("span", { class: "stat-ico" }, svg("repetir")), "Repasos"),
      h("strong", { class: "stat-num" }, String(rep)),
      h("span", { class: "stat-sub" }, rep ? "Te tocan hoy o antes" : "Todo al día"),
      h("a", { class: "hud-enlace", href: "#/retos/training", "aria-label": `Repasos pendientes: ${rep}. Ir a Training` }));

    const curso = res.curso || { hechos: 0, total: 0, capitulos: [] };
    const fExamen = new Date((res.fecha_examen || "2027-06-01") + "T00:00");
    const dias = Number.isFinite(res.dias_examen) ? res.dias_examen : Math.max(0, A.diasHasta(res.fecha_examen + "T00:00"));
    cuenta.replaceChildren(
      h("h2", { class: "rp-etq", id: "rp-cuenta-t", style: "font-size:var(--t12)" }, svg("bandera", 16), "Recuperación de Programación"),
      h("p", { class: "cuenta-linea" }, h("strong", { class: "cuenta-num" }, String(Math.max(0, dias))), " ", h("span", { class: "cuenta-unid" }, dias === 1 ? "día" : "días")),
      h("p", { class: "cuenta-fecha" }, "hasta el " + fExamen.toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" })),
      h("div", { class: "cuenta-barra", role: "progressbar", "aria-label": "Ejercicios del curso hechos", "aria-valuemin": "0", "aria-valuemax": String(curso.total), "aria-valuenow": String(curso.hechos) },
        h("i", { style: `width:${pct(curso.hechos, curso.total)}%` })),
      h("p", { class: "cuenta-nota" }, `${curso.hechos} de ${curso.total} ejercicios hechos`));

    const actual = res.siguiente && res.siguiente.capitulo_titulo;
    caps.replaceChildren(...(curso.capitulos || []).map((c, i) => {
      const est = c.total && c.hechos >= c.total ? "hecho" : c.titulo === actual ? "actual" : "pendiente";
      return h("li", { class: "capitulo", "data-estado": est },
        h("a", { class: "cap-enlace", href: hrefCurso(curso.id || "") },
          h("span", { class: "cap-n", "aria-hidden": "true" }, est === "hecho" ? svg("check") : dos(i + 1)),
          h("span", { class: "cap-nombre" }, `${dos(i + 1)} · ${c.titulo}`, h("span", { class: "visualmente-oculto" }, est === "hecho" ? ", completo" : est === "actual" ? ", el que estás haciendo" : "")),
          h("span", { class: "cap-cnt" }, `${c.hechos}/${c.total}`),
          h("span", { class: "cap-barra", role: "progressbar", "aria-label": `Capítulo ${c.titulo}`, "aria-valuemin": "0", "aria-valuemax": String(c.total), "aria-valuenow": String(c.hechos) },
            h("i", { style: `width:${pct(c.hechos, c.total)}%` }))));
    }));
  }

  // ---------- vista: training ----------
  function pintarCuentaTraining() {
    const caja = document.querySelector(".retos-training .tr-cuenta");
    const hoy = retoDeHoy();
    if (hoy.estado !== "activo") {
      caja.replaceChildren(h("span", { class: "rp-etq" }, hoy.estado === "completado" ? "Hecho" : hoy.estado === "no-finalizado" ? "No finalizado" : "Sin reto"));
      return;
    }
    const total = Math.max(1, fechaDe(hoy.reto.limite) - fechaDe(hoy.reto.inicio));
    caja.replaceChildren(h("span", { class: "rp-etq" }, "Quedan"), " ", h("strong", null, duracion(hoy.limite - new Date())), barraTiempo(hoy.limite, total));
  }

  async function pintarTraining(token) {
    const pant = document.querySelector(".retos-training");
    const tarjetas = pant.querySelector(".reto-cards");
    const temas = pant.querySelector(".tr-temas");
    let res;
    try { res = await cargarResumen(); } catch (e) { tarjetas.replaceChildren(h("li", null, vacio("No se ha podido leer tu progreso: " + textoError(e)))); return; }
    if (token !== tokenVista) return;
    pintarCuentaTraining();
    asegurarReloj();
    const hoy = retoDeHoy(res);
    if (hoy.reto) {
      tarjetas.replaceChildren(...hoy.reto.ejercicios.map((e) => {
        const hecho = !!e.completado;
        const dif = difDe(e.dificultad);
        return h("li", null, h("article", { class: "reto-card", "data-estado": hecho ? "hecho" : "pendiente" },
          h("div", { class: "reto-meta" },
            h("span", { class: "tipo-reto", "data-tipo": e.tipo === "repaso" ? "repaso" : "nuevo" }, e.tipo === "repaso" ? "REPASO" : "NUEVO"),
            h("span", { class: "dif", "data-dif": dif }, DIF[dif]),
            hecho ? h("span", { class: "estado-chip ok reto-estado" }, svg("check", 12), "Hecho") : h("span", { class: "estado-chip reto-estado" }, hoy.estado === "no-finalizado" ? "No se hizo" : "Pendiente")),
          h("h3", { class: "reto-titulo" }, h("a", { href: hrefReto(hoy.reto.curso, e.id) }, e.titulo || e.id)),
          h("p", { class: "reto-cap" }, [capituloCorto(e), e.capitulo_titulo].filter(Boolean).join(" · ")),
          h("div", { class: "reto-pie" },
            h("span", { class: "reto-xp" }, `+${hecho ? (e.xp_ganado || 0) : (e.xp || 0)}`, h("small", null, "XP")),
            h("span", { class: "reto-cta" }, hecho ? svg("repetir", 16) : null,
              h("span", { class: "txt-on" }, hecho ? "Repetir" : "Empezar"), h("span", { class: "txt-off" }, hecho ? "Leer" : "Leer enunciado"),
              hecho ? null : svg("flecha", 16)))));
      }));
    } else {
      const futuro = hoy.proximo && hoy.proximo > new Date();
      tarjetas.replaceChildren(h("li", null, vacio(futuro ? `Hoy no hay reto activo. El próximo llega en ${duracion(hoy.proximo - new Date())}.` : "Hoy no hay reto activo: se activa cuando abras Retos.")));
    }
    const cursoId = (res.curso && res.curso.id) || (res.config && res.config.curso_activo);
    if (!cursoId) { temas.replaceChildren(vacio("No hay ningún curso activo.")); return; }
    let det;
    try { det = await cargarCurso(cursoId); } catch (e) { temas.replaceChildren(vacio("No se ha podido cargar el curso: " + textoError(e))); return; }
    if (token !== tokenVista) return;
    temas.replaceChildren(...gruposPractica(det));
  }

  function siguienteTema(det) {
    for (const cap of det.capitulos) for (const t of cap.ejercicios) if (t.desbloqueado && !t.completo) return t.id;
    return null;
  }

  function gruposPractica(det) {
    const sig = siguienteTema(det);
    return det.capitulos.map((cap, i) => {
      const subsHechos = cap.ejercicios.reduce((s, t) => s + (t.hechos || 0), 0);
      const subsTotal = cap.ejercicios.reduce((s, t) => s + (t.total || 0), 0);
      const abierto = cap.ejercicios.some((t) => t.id === sig);
      return h("details", { class: "tema-grupo", open: abierto },
        h("summary", null,
          h("span", { class: "cap-n", "aria-hidden": "true" }, dos(i + 1)),
          h("span", { class: "tema-nombre" }, cap.titulo),
          h("span", { class: "tema-barra", "aria-hidden": "true" }, h("i", { style: `width:${pct(subsHechos, subsTotal)}%` })),
          h("span", { class: "tema-cnt" }, `${subsHechos}/${subsTotal}`, h("span", { class: "visualmente-oculto" }, " hechos"))),
        h("ul", { class: "minis" }, cap.ejercicios.map((t) => {
          const est = t.completo ? "hecho" : t.id === sig ? "siguiente" : "pendiente";
          const txt = t.completo ? "Hecho" : t.id === sig ? "Siguiente" : t.desbloqueado ? `${t.hechos}/${t.total}` : "Bloqueado";
          const destino = t.completo ? t.id : (t.siguiente || t.id);
          return h("li", { class: "mini", "data-estado": est },
            h("a", { href: hrefReto(det.id, destino), title: t.desbloqueado ? null : "Se desbloquea al terminar el tema anterior" },
              h("span", { class: "mini-cab" }, h("span", { class: "mini-marca", "aria-hidden": "true" }, est === "hecho" ? svg("check", 14) : est === "siguiente" ? svg("play", 14) : String(t.numero || "")), txt),
              h("span", { class: "mini-t" }, t.titulo)));
        })));
    });
  }

  // ---------- vista: cursos y curso ----------
  async function pintarCursos(token) {
    const caja = document.querySelector(".retos-cursos .cursos-rejilla");
    let datos;
    try { datos = await cargarCursos(); } catch (e) { caja.replaceChildren(vacio("No se han podido cargar los cursos: " + textoError(e))); return; }
    if (token !== tokenVista) return;
    const res = S.resumen;
    const capActual = res && res.siguiente && res.curso && res.curso.capitulos
      ? res.curso.capitulos.findIndex((c) => c.titulo === res.siguiente.capitulo_titulo) + 1 : 0;
    const tarjetas = (datos.cursos || []).map((c) => {
      const idT = `curso-${c.id}-t`;
      return h("article", { class: "curso-card tarjeta-ventana", "aria-labelledby": idT },
        h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo" }, c.lenguaje || c.nombre), h("span", { class: "estado-chip" + (c.activo ? " ok" : "") }, c.activo ? "En marcha" : "Disponible")),
        h("div", { class: "curso-cuerpo" },
          h("span", { class: "curso-ico" + (String(c.icono || "").length > 3 ? " peq" : ""), "aria-hidden": "true" }, c.icono || "{ }"),
          h("div", { class: "curso-txt" },
            h("h3", { class: "curso-titulo", id: idT }, h("a", { href: hrefCurso(c.id) }, c.nombre)),
            h("p", { class: "curso-meta" }, `${c.lenguaje} · ${c.capitulos} capítulos · ${c.total} ejercicios`)),
          h("div", { class: "curso-prog" },
            h("div", { class: "barra-curso", role: "progressbar", "aria-label": "Progreso del curso", "aria-valuemin": "0", "aria-valuemax": String(c.total), "aria-valuenow": String(c.hechos) },
              h("i", { style: `width:${pct(c.hechos, c.total)}%` })),
            h("span", null, `${c.hechos} de ${c.total} ejercicios · ${pct(c.hechos, c.total)} %`))),
        h("div", { class: "curso-pie" }, h("span", { class: "btn primario grande" },
          h("span", { class: "txt-on" }, c.activo && capActual > 0 ? `Seguir con el capítulo ${capActual}` : "Ver el curso"),
          h("span", { class: "txt-off" }, "Ver el curso"))));
    });
    const futuros = (datos.futuros || []).map((f) => h("article", { class: "curso-card tarjeta-ventana", "aria-disabled": "true" },
      h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo" }, f.nombre), h("span", { class: "estado-chip" }, "Próximamente")),
      h("div", { class: "curso-cuerpo" },
        h("span", { class: "curso-ico" + (String(f.icono || "").length > 3 ? " peq" : ""), "aria-hidden": "true" }, f.icono || "{ }"),
        h("div", { class: "curso-txt" }, h("h3", { class: "curso-titulo" }, `Curso de ${f.nombre}`), h("p", { class: "curso-meta" }, "Aún sin ejercicios")))));
    caja.replaceChildren(...tarjetas, ...futuros);
    if (!tarjetas.length && !futuros.length) caja.replaceChildren(vacio("No hay cursos de retos."));
  }

  async function pintarCurso(token, id) {
    const pant = document.querySelector(".retos-curso");
    const cab = pant.querySelector(".curso-cab");
    const ruta = pant.querySelector(".ruta");
    let det;
    try { det = await cargarCurso(id); }
    catch (e) {
      cab.replaceChildren(h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo" }, "Curso")), h("div", { class: "curso-cab-cuerpo" }, h("div", { class: "curso-cab-txt" }, h("h1", { id: "curso-cab-t" }, "No encuentro ese curso"), h("p", { class: "curso-meta" }, textoError(e)))));
      ruta.replaceChildren();
      return;
    }
    if (token !== tokenVista) return;
    const p = det.progreso || { hechos: 0, total: 0, capitulos: [] };
    const capsHechos = det.capitulos.filter((c) => c.ejercicios.every((t) => t.completo)).length;
    const repasos = S.resumen && S.resumen.curso && S.resumen.curso.id === det.id ? Number(S.resumen.repasos_pendientes) || 0 : null;
    document.title = `${det.nombre} · Retos · Estudio DAM`;
    cab.replaceChildren(
      h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo" }, `Curso · ${det.lenguaje || ""}`), h("span", { class: "estado-chip" + (det.activo ? " ok" : "") }, det.activo ? "En marcha" : "Disponible")),
      h("div", { class: "curso-cab-cuerpo" },
        h("div", { class: "curso-cab-txt" },
          h("h1", { id: "curso-cab-t" }, det.nombre),
          det.descripcion ? h("p", { class: "curso-meta" }, det.descripcion) : null,
          h("div", { class: "curso-prog" },
            h("div", { class: "barra-curso", role: "progressbar", "aria-label": "Progreso del curso", "aria-valuemin": "0", "aria-valuemax": String(p.total), "aria-valuenow": String(p.hechos) },
              h("i", { style: `width:${pct(p.hechos, p.total)}%` })),
            h("span", null, `${p.hechos} de ${p.total} ejercicios · ${pct(p.hechos, p.total)} %`))),
        h("div", { class: "curso-stats" },
          h("div", { class: "stat" }, h("span", { class: "stat-etq" }, "Capítulos"), h("strong", { class: "stat-num" }, `${capsHechos}/${det.capitulos.length}`)),
          h("div", { class: "stat" }, h("span", { class: "stat-etq" }, "Ejercicios"), h("strong", { class: "stat-num" }, `${p.hechos}/${p.total}`)),
          repasos === null ? null : h("div", { class: "stat" }, h("span", { class: "stat-etq" }, "Repasos"), h("strong", { class: "stat-num" }, String(repasos))))));
    const sig = siguienteTema(det);
    ruta.replaceChildren(...det.capitulos.map((cap, i) => {
      const hechos = cap.ejercicios.reduce((s, t) => s + (t.hechos || 0), 0);
      const total = cap.ejercicios.reduce((s, t) => s + (t.total || 0), 0);
      const est = total && hechos >= total ? "hecho" : cap.ejercicios.some((t) => t.id === sig) ? "actual" : "pendiente";
      const primero = cap.ejercicios.find((t) => !t.completo) || cap.ejercicios[0];
      const destino = primero ? hrefReto(det.id, primero.completo ? primero.id : (primero.siguiente || primero.id)) : "#/retos/training";
      return h("li", { class: "ruta-paso", "data-estado": est },
        h("span", { class: "ruta-nodo", "aria-hidden": "true" }, est === "hecho" ? svg("check") : est === "actual" ? svg("play") : String(i + 1)),
        h("a", { class: "ruta-enlace", href: destino },
          h("span", { class: "ruta-t" }, `${dos(i + 1)} · ${cap.titulo}`),
          h("span", { class: "estado-chip" }, est === "hecho" ? svg("check", 12) : est === "actual" ? svg("play", 12) : null, est === "hecho" ? "Hecho" : est === "actual" ? "Estás aquí" : hechos ? "Empezado" : "Pendiente"),
          cap.descripcion ? h("span", { class: "ruta-d" }, cap.descripcion) : null,
          h("span", { class: "ruta-barra", role: "progressbar", "aria-label": `Capítulo ${cap.titulo}`, "aria-valuemin": "0", "aria-valuemax": String(total), "aria-valuenow": String(hechos) },
            h("i", { style: `width:${pct(hechos, total)}%` })),
          h("span", { class: "ruta-cnt" }, `${hechos}/${total}`)));
    }));
  }

  // ---------- vista: ficha del reto ----------
  const F = { curso: null, id: null, datos: null, ultimo: null, marcas: {}, guardarT: null, quitar: [] };
  const clavePref = () => `retos.codigo.${F.curso}/${F.id}`;

  function iniciarFicha() { // una vez: los oyentes de la ficha viven en elementos fijos del index.html
    const ta = $("reto-codigo"), ol = document.querySelector(".editor-codigo .lineas");
    const sincronizar = () => { ol.scrollTop = ta.scrollTop; };
    ta.addEventListener("scroll", sincronizar, { passive: true });
    ta.addEventListener("input", () => {
      pintarLineas();
      clearTimeout(F.guardarT);
      F.guardarT = setTimeout(guardarCodigo, 600);
    });
    ta.addEventListener("keydown", (ev) => {
      if (ev.key === "Tab" && !ev.shiftKey && !ev.ctrlKey && !ev.altKey && !ev.metaKey) {
        ev.preventDefault();
        ta.setRangeText("    ", ta.selectionStart, ta.selectionEnd, "end");
        ta.dispatchEvent(new Event("input"));
      } else if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); ejecutarTests(); }
    });
    $("reto-ruta").addEventListener("input", () => pref.guardar("retos.ruta", $("reto-ruta").value.slice(0, 500)));
    $("modo-codigo").addEventListener("click", () => ponerModo("codigo"));
    $("modo-ruta").addEventListener("click", () => ponerModo("ruta"));
    $("btn-tests").addEventListener("click", ejecutarTests);
    $("btn-mano").addEventListener("click", marcarAMano);
    $("btn-pista").addEventListener("click", pedirPista);
    $("btn-solucion").addEventListener("click", verSolucion);
    for (const id of ["enunciado", "codigo", "resultado"]) $("rt-" + id).addEventListener("click", () => ponerPestana(id));
    $("reto-resultado").addEventListener("click", (ev) => {
      const b = ev.target.closest(".test-linea");
      if (b) irALinea(Number(b.dataset.linea));
    });
    btnTestsOriginal = [...$("btn-tests").childNodes].map((n) => n.cloneNode(true));
  }
  let btnTestsOriginal = null;

  function guardarCodigo() {
    if (!F.id) return;
    const v = $("reto-codigo").value;
    if (v.length <= 100000) pref.guardar(clavePref(), v);
  }

  function ponerModo(modo) {
    document.querySelector(".reto-editor").dataset.modo = modo;
    $("modo-codigo").setAttribute("aria-selected", String(modo === "codigo"));
    $("modo-ruta").setAttribute("aria-selected", String(modo === "ruta"));
    pref.guardar("retos.modo", modo);
  }

  function ponerPestana(p) {
    document.querySelector(".retos-reto").dataset.pestana = p;
    for (const id of ["enunciado", "codigo", "resultado"]) $("rt-" + id).setAttribute("aria-selected", String(id === p));
  }

  function pintarLineas() {
    const ta = $("reto-codigo"), ol = document.querySelector(".editor-codigo .lineas");
    const n = Math.max(1, ta.value.split("\n").length);
    const lis = [];
    for (let i = 1; i <= n; i++) lis.push(h("li", F.marcas[i] ? { "data-fallo": F.marcas[i] } : null));
    ol.replaceChildren(...lis);
    ol.scrollTop = ta.scrollTop;
  }

  function irALinea(n) {
    if (!n) return;
    ponerPestana("codigo");
    if (document.querySelector(".reto-editor").dataset.modo !== "codigo") return;
    const ta = $("reto-codigo");
    const lineas = ta.value.split("\n");
    const inicio = lineas.slice(0, n - 1).reduce((s, l) => s + l.length + 1, 0);
    ta.focus();
    ta.setSelectionRange(inicio, inicio + (lineas[n - 1] || "").length);
    ta.scrollTop = Math.max(0, (n - 4) * 22);
    pintarLineas();
  }

  async function montarFicha(token, curso, id) {
    F.curso = curso; F.id = id; F.ultimo = null; F.marcas = {};
    ponerPestana("enunciado");
    ponerModo(pref.leer("retos.modo", "codigo") === "ruta" ? "ruta" : "codigo");
    $("reto-ruta").value = pref.leer("retos.ruta", "");
    $("reto-t").textContent = "Cargando…";
    document.querySelector(".reto-chips").replaceChildren();
    $("reto-enunciado-md").replaceChildren();
    document.querySelector(".reto-miga ol").replaceChildren();
    resultadoVacio();
    let d;
    try { d = await cargarEjercicio(curso, id); }
    catch (e) {
      if (token !== tokenVista) return;
      $("reto-t").textContent = e.status === 404 ? "No encuentro ese ejercicio" : "No se ha podido cargar el ejercicio";
      $("reto-enunciado-md").replaceChildren(vacio(textoError(e)), h("p", null, h("a", { href: "#/retos/training" }, "Volver a Training")));
      return;
    }
    if (token !== tokenVista) return;
    F.datos = d;
    document.title = `${d.titulo} · Retos · Estudio DAM`;
    pintarEnunciado(d);
    pintarPistas(d.pistas || [], d.pistas_total || 0);
    pintarSolucion(d);
    const ta = $("reto-codigo");
    const guardado = pref.leer(clavePref(), null);
    ta.value = guardado !== null ? guardado : (d.plantilla || "");
    ta.scrollTop = 0;
    pintarLineas();
  }

  function pintarEnunciado(d) {
    let cursoNombre = d.curso;
    if (S.cursos) { const c = (S.cursos.cursos || []).find((x) => x.id === d.curso); if (c) cursoNombre = c.nombre; }
    else if (S.resumen && S.resumen.curso && S.resumen.curso.id === d.curso) cursoNombre = S.resumen.curso.nombre;
    const capN = Number.isFinite(d.capitulo) ? `${d.capitulo + 1} · ` : "";
    ponerVolverFicha(d.curso, cursoNombre);
    document.querySelector(".reto-miga ol").replaceChildren(
      h("li", null, h("a", { href: "#/retos/cursos" }, "Cursos")),
      h("li", null, h("a", { href: hrefCurso(d.curso) }, cursoNombre || "Curso")),
      d.capitulo_titulo ? h("li", null, h("a", { href: hrefCurso(d.curso) }, capN + d.capitulo_titulo)) : null,
      h("li", null, h("span", { "aria-current": "page" }, d.total_subs > 1 ? `${d.tema_titulo} · ejercicio ${d.indice} de ${d.total_subs}` : "Ejercicio")));
    // Revisión v3: al abrir el reto directamente (F5) de un curso que no es el activo, la miga enseñaba el id
    // («java-curso»). Se piden los cursos y se pone el nombre.
    if (cursoNombre === d.curso && !S.cursos) {
      cargarCursos().then((cs) => {
        const c = ((cs && cs.cursos) || []).find((x) => x.id === d.curso);
        const enlace = document.querySelector(`.reto-miga ol li:nth-child(2) a`);
        if (c && enlace && enlace.textContent === d.curso) { enlace.textContent = c.nombre; ponerVolverFicha(d.curso, c.nombre); }
      }).catch(() => {});
    }
    $("reto-t").textContent = d.titulo || d.id;
    const dif = difDe(d.dificultad);
    const xp = Number(d.xp) || 0;
    // replaceChildren() convierte un null suelto en el texto «null»: se filtra
    document.querySelector(".reto-chips").replaceChildren(...[
      d.en_reto && d.tipo_reto ? h("span", { class: "tipo-reto", "data-tipo": d.tipo_reto === "repaso" ? "repaso" : "nuevo" }, d.tipo_reto === "repaso" ? "Repaso" : "Nuevo") : null,
      h("span", { class: "dif", "data-dif": dif }, DIF[dif]),
      h("span", { class: "reto-chip-xp", title: d.en_reto ? "XP si pasas los tests sin ayuda" : "Fuera del reto de hoy da la mitad" }, d.en_reto ? `${xp} XP` : `${Math.round(xp / 2)} XP · práctica`)].filter(Boolean));
    const caja = $("reto-enunciado-md");
    const partes = [];
    if (d.teoria) partes.push(h("details", { class: "reto-teoria" }, h("summary", null, "Teoría del tema"), md(d.teoria)));
    partes.push(h("h3", { class: "reto-sub" }, "EJERCICIO"), md(d.enunciado || ""));
    if (d.ejemplo) partes.push(h("p", null, h("strong", null, "Ejemplo")), md(d.ejemplo));
    (d.tests || []).slice(0, 2).forEach((t, i) => {
      const fig = [];
      if (t.entrada && t.entrada.trim()) fig.push(bloqueCodigo(t.entrada.replace(/\n$/, ""), `Entrada ${i + 1}`));
      if (t.esperado && t.esperado.length) fig.push(bloqueCodigo(t.esperado.join("\n"), `Salida ${i + 1} (debe contener)`));
      if (fig.length) partes.push(h("div", { class: "reto-ejemplos" }, fig));
    });
    if (d.extra) partes.push(h("h3", { class: "reto-sub extra" }, "DIFICULTAD EXTRA"), md(d.extra));
    caja.replaceChildren(...partes);
    for (const pre of caja.querySelectorAll(".reto-ejemplos pre")) pre.tabIndex = 0;
  }

  function pintarPistas(pistas, total) {
    const lista = $("pistas-lista");
    lista.replaceChildren(...pistas.map((p, i) => h("li", { class: "pista" }, h("span", { class: "pista-n" }, String(i + 1)), textoP(h("p"), p))));
    $("pistas-cuenta").textContent = total ? `${pistas.length} de ${total} usadas` : "Este ejercicio no tiene pistas";
    const b = $("btn-pista");
    const quedan = pistas.length < total;
    b.disabled = !quedan;
    $("btn-pista-txt").textContent = !total ? "Sin pistas" : quedan ? `Pista ${pistas.length + 1}/${total} (−15 % XP)` : "Sin más pistas";
  }

  function pintarSolucion(d, mostrar = false) {
    const caja = document.querySelector(".pistas .solucion");
    caja.querySelector(".solucion-codigo")?.remove();
    const yaHecho = d.progreso && d.progreso.veces > 0;
    const aviso = caja.querySelector(".solucion-aviso");
    aviso.hidden = yaHecho;
    const b = $("btn-solucion");
    b.disabled = false;
    if (mostrar && d.solucion) {
      const fig = bloqueCodigo(d.solucion, "Solución");
      fig.classList.add("solucion-codigo");
      caja.append(fig);
      b.disabled = true;
    }
  }

  async function pedirPista() {
    const b = $("btn-pista");
    if (b.disabled) return;
    b.disabled = true;
    try {
      await comprobarMotor();
      const r = S.motor === "on" ? await motorPost("/api/pista", { curso: F.curso, id: F.id })
        : await api.post("api/retos/pista", { curso: F.curso, id: F.id });
      if (r && r.ok === false) throw new Error(r.mensaje || "No se pudo dar la pista");
      F.datos.pistas = r.pistas || [];
      pintarPistas(F.datos.pistas, r.total || F.datos.pistas_total || 0);
      const ult = $("pistas-lista").lastElementChild;
      if (ult) ult.scrollIntoView({ block: "nearest", behavior: reducido() ? "auto" : "smooth" });
      if (r.pendiente_motor) toast("Pista apuntada: la penalización se aplicará en cuanto el motor de retos vuelva a estar disponible.", "info", 6000);
    } catch (e) { toast(textoError(e), "error"); pintarPistas(F.datos.pistas || [], F.datos.pistas_total || 0); }
  }

  async function verSolucion() {
    const d = F.datos;
    if (!d) return;
    const yaHecho = d.progreso && d.progreso.veces > 0;
    if (yaHecho && d.solucion) { pintarSolucion(d, true); return; }
    const ok = await confirmar({ titulo: "¿Ver la solución?", texto: "Si la ves antes de completar el ejercicio, solo te dará el 20 % de la XP. Inténtalo antes con una pista.", boton: "Ver la solución" });
    if (!ok) return;
    try {
      await comprobarMotor();
      const r = S.motor === "on" ? await motorPost("/api/solucion", { curso: F.curso, id: F.id })
        : await api.post("api/retos/solucion", { curso: F.curso, id: F.id });
      if (r && r.ok === false) throw new Error(r.mensaje || "No se pudo abrir la solución");
      d.solucion = r.solucion;
      d.progreso = { ...(d.progreso || {}), solucion_vista_intento: true };
      pintarSolucion(d, true);
      if (r.pendiente_motor) toast("Apuntado: la penalización se aplicará en cuanto el motor de retos vuelva a estar disponible.", "info", 6000);
    } catch (e) { toast(textoError(e), "error"); }
  }

  function necesitaMotor(ev) {
    if (S.motor === "on") return false;
    toast(textoAviso() || "El motor de retos no está disponible.", "info", 6000);
    if (ev && ev.currentTarget) ev.currentTarget.focus();
    return true;
  }

  // ---- resultado ----
  function resultadoVacio() {
    const caja = $("reto-resultado");
    caja.dataset.estado = "vacio";
    caja.removeAttribute("aria-busy");
    delete caja.dataset.linea; delete caja.dataset.fallo;
    caja.replaceChildren(h("div", { class: "res-cab" }, h("span", { class: "res-ico" }, svg("matraz", 32)), h("div", null,
      h("p", { class: "res-titulo" }, h("span", { class: "txt-on" }, "Aún no has ejecutado los tests"), h("span", { class: "txt-off" }, "Los tests no están disponibles")),
      h("p", { class: "res-sub" }, h("span", { class: "txt-on" }, "Cuando los ejecutes verás aquí qué pasa y qué falla."), h("span", { class: "txt-off" }, "Aquí puedes leer el enunciado y escribir; para corregir hace falta el motor de retos (mira el aviso de arriba).")))));
    ponerBadge("", "");
  }

  function ponerBadge(texto, estado) {
    const b = $("rt-badge");
    b.textContent = texto;
    if (estado) b.dataset.estado = estado; else delete b.dataset.estado;
  }

  function cabRes(ico, num, titulo, sub) {
    return h("div", { class: "res-cab" }, h("span", { class: "res-ico" }, ico), h("div", null,
      num ? h("span", { class: "res-num" }, num + " ", h("small", null, "tests")) : null,
      h("p", { class: "res-titulo" }, titulo), sub ? h("p", { class: "res-sub" }, sub) : null));
  }

  function resultadoCargando() {
    const caja = $("reto-resultado");
    const n = (F.datos && F.datos.tests && F.datos.tests.length) || 3;
    caja.dataset.estado = "cargando";
    caja.setAttribute("aria-busy", "true");
    caja.replaceChildren(cabRes(h("span", { class: "giro grande", "aria-hidden": "true" }), "", "Ejecutando los tests…", `Compilando tu código y probando ${n === 1 ? "el caso" : `los ${n} casos`}.`),
      h("div", { class: "res-cuerpo" }, h("ul", { class: "res-fantasma", "aria-hidden": "true" }, Array.from({ length: Math.min(n, 6) }, () => h("li")))));
    ponerBadge("…", "cargando");
  }

  // Del texto del corrector («Debería salir «X» y sale «Y»») saca lo esperado y lo obtenido.
  function parDiff(texto) {
    const m = String(texto || "").match(/(?:Debería salir|debería poner)\s+«(.+?)»(?:\s+y\s+(?:sale|pone)\s+«(.+)»)?/i);
    return m ? { esperado: m[1], obtenido: m[2] || null } : null;
  }

  function marcarDiferencias(esperado, obtenido) { // resalta lo que cambia (por prefijo y sufijo comunes)
    let i = 0;
    while (i < esperado.length && i < obtenido.length && esperado[i] === obtenido[i]) i++;
    let j = 0;
    while (j < esperado.length - i && j < obtenido.length - i && esperado[esperado.length - 1 - j] === obtenido[obtenido.length - 1 - j]) j++;
    const medio = obtenido.slice(i, obtenido.length - j);
    return [obtenido.slice(0, i), medio ? h("span", { class: "dif-x" }, medio) : null, obtenido.slice(obtenido.length - j)];
  }

  function itemTest(t) {
    const est = t.estado || (t.ok ? "ok" : "fallo");
    const nombre = { ok: "Correcto", errata: "Errata", fallo: "Fallo" }[est] || "Fallo";
    const hijos = [h("span", { class: "test-marca" }, svg(est === "ok" ? "check" : est === "errata" ? "ondas" : "aspa", 16)),
      h("span", { class: "test-nombre" }, t.nombre || "Test"), h("span", { class: "test-estado" }, nombre)];
    if (est !== "ok") {
      for (const f of (t.fallos || []).slice(0, 4)) {
        hijos.push(h("p", { class: "test-nota" }, f.texto || ""));
        const par = parDiff(f.texto);
        if (par && par.obtenido) {
          hijos.push(h("div", { class: "diff" },
            h("div", { class: "diff-col esperado" }, h("p", { class: "diff-etq" }, "Esperado"), h("pre", null, par.esperado)),
            h("div", { class: "diff-col obtenido" }, h("p", { class: "diff-etq" }, "Obtenido"), h("pre", null, marcarDiferencias(par.esperado, par.obtenido)))));
        }
        if (f.linea) hijos.push(h("button", { type: "button", class: "test-linea", "data-linea": String(f.linea) }, `Ir a la línea ${f.linea}`));
      }
      if (t.salida || t.errores) {
        hijos.push(h("details", { class: "test-salida", style: "grid-column:1/-1" }, h("summary", null, "Ver la salida de tu programa"),
          h("div", { class: "diff" },
            t.entrada ? h("div", { class: "diff-col esperado" }, h("p", { class: "diff-etq" }, "Entrada"), h("pre", null, t.entrada)) : null,
            h("div", { class: "diff-col obtenido" }, h("p", { class: "diff-etq" }, "Tu salida"), h("pre", null, [t.salida || "(vacía)", t.errores ? "\n" + t.errores : ""].join(""))))));
      }
    }
    return h("li", { class: "test", "data-estado": est }, hijos);
  }

  function diagnosticos(lista) {
    return (lista || []).slice(0, 3).map((d) => h("div", { class: "diagnostico" }, svg("info", 20),
      h("h4", null, d.titulo || "Diagnóstico"),
      d.explicacion ? textoP(h("p"), d.explicacion + (d.linea ? ` (línea ${d.linea})` : "")) : null,
      d.arreglo ? textoP(h("p"), d.arreglo) : null));
  }

  function marcarLineas(fallos) {
    F.marcas = {};
    for (const f of fallos) {
      if (!f || !f.linea) continue;
      const tipo = f.tipo === "errata" ? "errata" : "error";
      if (F.marcas[f.linea] !== "error") F.marcas[f.linea] = tipo;
    }
    pintarLineas();
    const primera = Object.keys(F.marcas).map(Number).sort((a, b) => a - b)[0];
    const caja = $("reto-resultado");
    if (primera) { caja.dataset.linea = String(primera); caja.dataset.fallo = F.marcas[primera]; }
    else { delete caja.dataset.linea; delete caja.dataset.fallo; }
  }

  const TITULO_FASE = { jdk: "Sin JDK", sin_tests: "Sin tests automáticos", entrada: "Falta el código", error: "No se ha podido comprobar" };

  function pintarResultado(r) {
    const caja = $("reto-resultado");
    caja.removeAttribute("aria-busy");
    const nTests = (F.datos && F.datos.tests && F.datos.tests.length) || 0;
    if (r.fase !== "tests") {
      const errores = r.errores || [];
      marcarLineas(errores.concat(r.diagnostico || []));
      caja.dataset.estado = "compila-mal";
      const titulo = r.fase === "compilacion" ? (r.tipo === "errata" ? "No compila por una errata" : "No compila") : (TITULO_FASE[r.fase] || "No se ha podido comprobar");
      const sub = r.fase === "compilacion" ? (r.tipo === "errata" ? "Algo está mal escrito: corrígelo y vuelve a probar." : "Los tests no se han podido ejecutar.") : null;
      const cuerpo = [];
      for (const e of errores.slice(0, 6)) cuerpo.push(h("p", { class: "test-nota" }, e.texto || ""), e.linea ? h("button", { type: "button", class: "test-linea", "data-linea": String(e.linea) }, `Ir a la línea ${e.linea}`) : null);
      if (r.mensaje) cuerpo.push(h("pre", { class: "compila-salida", tabindex: "0", "aria-label": r.fase === "compilacion" ? "Salida del compilador" : "Mensaje" }, r.mensaje));
      cuerpo.push(...diagnosticos(r.diagnostico));
      if (r.fase === "sin_tests") cuerpo.push(h("p", { class: "res-sub" }, "Márcalo como hecho a mano cuando lo tengas."));
      caja.replaceChildren(cabRes(svg("llaves", 32), r.fase === "compilacion" ? `0/${nTests}` : "", titulo, sub), h("div", { class: "res-cuerpo" }, cuerpo));
      ponerBadge(r.fase === "compilacion" ? `0/${nTests}` : "!", "fallo");
      return "compila-mal";
    }
    const tests = r.tests || [];
    marcarLineas(tests.flatMap((t) => t.fallos || []).concat(r.diagnostico || []));
    const estado = r.ok ? (r.erratas ? "errata" : "ok") : "fallo";
    caja.dataset.estado = estado;
    const num = `${r.superados}/${r.total}`;
    const fallan = r.total - r.superados;
    const cab = estado === "ok" ? cabRes(svg("check", 32), num, "Todo correcto")
      : estado === "errata" ? cabRes(svg("ondas", 32), num, r.erratas === 1 ? "Correcto, con una errata" : `Correcto, con ${r.erratas} erratas`, "Los valores están bien. Puedes completar el reto.")
        : cabRes(svg("aspa", 32), num, fallan === 1 ? "Un test falla" : `Fallan ${fallan} tests`, "El valor, la lógica o la estructura no son los esperados.");
    const cuerpo = [h("ul", { class: "tests" }, tests.map(itemTest)), ...diagnosticos(r.diagnostico)];
    if (estado === "errata") {
      cuerpo.push(h("div", { class: "celebra" },
        h("p", { class: "celebra-txt" }, h("strong", null, "¿Lo damos por hecho?"), "Puedes completarlo ahora o arreglar la errata y volver a ejecutar."),
        h("button", { type: "button", id: "btn-completar", class: "btn primario", onclick: () => completar("tests") }, "Completar el reto")));
    }
    caja.replaceChildren(cab, h("div", { class: "res-cuerpo" }, cuerpo));
    ponerBadge(num, estado);
    return estado;
  }

  function codigoActual() {
    const modo = document.querySelector(".reto-editor").dataset.modo;
    if (modo === "ruta") {
      const ruta = $("reto-ruta").value.trim();
      if (!ruta) throw new Error("Escribe la ruta del fichero o de la carpeta.");
      if (ruta.length > 500) throw new Error("La ruta es demasiado larga.");
      return { ruta };
    }
    const codigo = $("reto-codigo").value;
    if (!codigo.trim()) throw new Error("Pega tu código antes de ejecutar los tests.");
    if (codigo.length > MAX_CODIGO) throw new Error("El código es demasiado largo.");
    return { codigo };
  }

  let ejecutando = false;
  async function ejecutarTests(ev) {
    if (ejecutando) return;
    if (necesitaMotor(ev)) return;
    let fuente;
    try { fuente = codigoActual(); } catch (e) { toast(e.message, "error"); return; }
    const b = $("btn-tests");
    ejecutando = true;
    b.setAttribute("aria-busy", "true");
    b.replaceChildren(h("span", { class: "giro", "aria-hidden": "true" }), "Ejecutando…");
    resultadoCargando();
    if (matchMedia("(max-width: 899px)").matches) ponerPestana("resultado");
    try {
      const r = await motorPost("/api/comprobar", { curso: F.curso, id: F.id, ...fuente }, 90000);
      F.ultimo = fuente;
      const est = pintarResultado(r);
      if (est === "ok") await completar("tests");
    } catch (e) {
      if (e.motor) ponerMotor("off", "apagado");
      $("reto-resultado").removeAttribute("aria-busy");
      pintarResultado({ fase: "error", mensaje: textoError(e) });
    } finally {
      ejecutando = false;
      b.removeAttribute("aria-busy");
      b.replaceChildren(...btnTestsOriginal.map((n) => n.cloneNode(true)));
    }
  }

  async function marcarAMano(ev) {
    if (necesitaMotor(ev)) return;
    const ok = await confirmar({ titulo: "¿Marcar hecho a mano?", texto: "Úsalo si lo has resuelto pero los tests no te sirven (por ejemplo, otro formato de salida). Da el 60 % de la XP.", boton: "Marcar hecho" });
    if (ok) await completar("manual");
  }

  async function completar(modo) {
    try {
      const r = await motorPost("/api/completar", { curso: F.curso, id: F.id, modo, ayuda: false, extra: false });
      if (!r || r.ok === false) throw new Error((r && r.mensaje) || "No se pudo completar");
      celebrar(r, modo);
      invalidar();
      cargarResumen(true).catch(() => {});
    } catch (e) {
      if (e.motor) ponerMotor("off", "apagado");
      toast(textoError(e), "error", 7000);
    }
  }

  function celebrar(r, modo) {
    const caja = $("reto-resultado");
    const cuerpo = caja.querySelector(".res-cuerpo") || caja.appendChild(h("div", { class: "res-cuerpo" }));
    cuerpo.querySelector(".celebra")?.remove();
    if (modo === "manual") {
      caja.dataset.estado = "ok";
      caja.querySelector(".res-cab")?.replaceWith(cabRes(svg("check", 32), "", "Marcado como hecho", "Lo has dado por bueno a mano (60 % de la XP)."));
      ponerBadge("OK", "ok");
    }
    const xp = (Number(r.xp) || 0) + (Number(r.bonus) || 0);
    const res = S.resumen;
    const hechos = res && res.curso ? res.curso.hechos + 1 : null;
    const total = res && res.curso ? res.curso.total : null;
    let titulo = r.reto_completado ? "Reto completado" : r.en_reto ? "Ejercicio del reto hecho" : "Práctica registrada";
    let texto = hechos ? `Llevas ${Math.min(hechos, total)} de ${total} ejercicios.` : "";
    if (r.tema_completado) texto += ` Has terminado el tema «${r.tema_completado.titulo}».`;
    if (!xp && !r.en_reto) texto = "Ya lo habías hecho hoy: esta vez no suma XP. " + texto;
    const sig = siguienteDestino(r);
    cuerpo.append(h("div", { class: "celebra" },
      h("span", { class: "xp-chip" }, `+${xp} XP`),
      h("p", { class: "celebra-txt" }, h("strong", null, titulo), texto.trim()),
      sig ? h("a", { id: "btn-siguiente", class: "btn primario grande", href: sig }, "Siguiente ejercicio ", svg("flecha", 16)) : h("a", { id: "btn-siguiente", class: "btn primario grande", href: "#/retos" }, "Ver mi panel")));
    F.marcas = {}; pintarLineas();
  }

  function siguienteDestino(r) {
    const hoy = retoDeHoy();
    if (hoy.estado === "activo") {
      const pend = hoy.reto.ejercicios.find((e) => !e.completado && e.id !== F.id);
      if (pend) return hrefReto(hoy.reto.curso, pend.id);
    }
    return r && r.siguiente ? hrefReto(F.curso, r.siguiente) : null;
  }

  // ---------- montar y desmontar ----------
  let tokenVista = 0;
  let rutaActual = null;
  let relojMotor = null;

  async function montar(ruta) {
    const token = ++tokenVista;
    const antes = rutaActual;
    rutaActual = ruta;
    if (!relojMotor) relojMotor = setInterval(() => comprobarMotor(), 60000);
    if (antes && antes.sub === "reto" && ruta.sub !== "reto") guardarCodigo();
    comprobarMotor();
    if (ruta.sub === "panel") {
      pintarPanel();
      cargarResumen().catch(() => {});
    } else if (ruta.sub === "training") {
      await pintarTraining(token);
    } else if (ruta.sub === "cursos") {
      cargarResumen().catch(() => {});
      await pintarCursos(token);
    } else if (ruta.sub === "curso") {
      await cargarResumen().catch(() => {});
      await pintarCurso(token, ruta.curso);
    } else if (ruta.sub === "reto") {
      cargarResumen().catch(() => {});
      if (S.motor === "on") sincronizarAyudas();
      await montarFicha(token, ruta.curso, ruta.ej);
    }
  }

  function desmontar() {
    tokenVista++;
    if (rutaActual && rutaActual.sub === "reto") { clearTimeout(F.guardarT); guardarCodigo(); }
    rutaActual = null;
    clearInterval(relojMotor);
    relojMotor = null;
  }

  // ---------- servicio para Hoy y el Calendario ----------
  const ESTADO_CAL = { completado: "hecho", no_finalizado: "no-finalizado", en_curso: "en-curso" };

  function meses(desde, hasta) {
    const out = [];
    const d = new Date(desde + "T12:00"), fin = new Date(hasta + "T12:00");
    d.setDate(1);
    while (d <= fin && out.length < 14) { out.push([d.getFullYear(), d.getMonth() + 1]); d.setMonth(d.getMonth() + 1); }
    return out;
  }

  async function diasCalendario(desde, hasta) {
    const clave = `${S.motor}|${desde}|${hasta}`;
    const ya = S.calendario.get(clave);
    if (ya && Date.now() - ya.t < CACHE_MS) return ya.promesa;
    const promesa = (async () => {
      if (S.motor === "on") {
        try {
          const dias = {};
          for (const [anio, mes] of meses(desde, hasta)) {
            const d = await motorGet(`/api/calendario?anio=${anio}&mes=${mes}`);
            for (const [dia, info] of Object.entries(d.dias || {})) {
              const estado = ESTADO_CAL[info.estado];
              if (!estado || dia < desde || dia > hasta) continue;
              const ejercicios = [];
              for (const act of info.retos || []) for (const e of act.ejercicios || []) ejercicios.push({ id: e.id, curso: act.curso, titulo: e.titulo, capitulo: e.capitulo_titulo || "", hecho: !!e.completado });
              dias[dia] = { estado, ejercicios };
            }
          }
          return dias;
        } catch (e) { if (e.motor) ponerMotor("off", "apagado"); else throw e; }
      }
      return (await api.get(`api/retos/calendario?desde=${desde}&hasta=${hasta}`)).dias || {};
    })();
    S.calendario.set(clave, { t: Date.now(), promesa });
    promesa.catch(() => S.calendario.delete(clave));
    return promesa;
  }

  async function marcasMes(desde, hasta) {
    const dias = await diasCalendario(desde, hasta);
    return new Map(Object.entries(dias).map(([k, v]) => [k, v.estado]));
  }

  async function retosDia(iso) {
    const d = new Date(iso + "T12:00");
    const desde = `${d.getFullYear()}-${dos(d.getMonth() + 1)}-01`;
    const ultimo = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
    const dias = await diasCalendario(desde, `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(ultimo)}`);
    const info = dias[iso];
    if (!info) return null;
    return { estado: info.estado, ejercicios: info.ejercicios.map((e) => ({ titulo: e.hecho ? `${e.titulo} (hecho)` : e.titulo, capitulo: e.capitulo, href: hrefReto(e.curso, e.id) })) };
  }

  A.exponer("retos", Object.freeze({
    pintarRetoHoy, pintarHud, racha, nivel, marcasMes, retosDia,
    motor: () => S.motor,
    listo: () => S.primeros,
  }));

  A.registrarVista("retos", { montar, desmontar });

  A.alIniciar(() => {
    document.body.dataset.motor = "off";
    ponerMotor("off", S.motivo);
    iniciarFicha();
    comprobarMotor(true).finally(() => cargarResumen().catch((e) => console.warn("[retos] sin datos de retos:", textoError(e))));
    const alVolver = () => { if (document.visibilityState === "visible") comprobarMotor().then(() => { if (Date.now() - S.tResumen > 60000) cargarResumen(true).catch(() => {}); }); };
    document.addEventListener("visibilitychange", alVolver);
    window.addEventListener("focus", alVolver);
    window.addEventListener("pagehide", () => { clearInterval(relojMotor); clearInterval(relojTarjetas); guardarCodigo(); });
  });
})();
