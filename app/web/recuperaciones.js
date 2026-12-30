"use strict";
// Estudio DAM · módulo «Recuperaciones» (cuarta subpestaña de Retos):
//   #/retos/recuperaciones                         lista de asignaturas
//   #/retos/recuperacion/<asig>                    temario, casos y fecha del examen
//   #/retos/recuperacion/<asig>/<tema>             resumen del tema y ejercicios (test y huecos)
//   #/retos/recuperacion/<asig>/caso/<caso>        caso práctico: enunciado, pasos y solución
// Contrato: rediseno_css/CONTRATO_MODULOS.md §11. Servidor: estudio/recuperaciones.py (/api/recup).
//
// Arquitectura (v3, igual que Retos): el motor está integrado en el servidor (api/motor/…, mismo origen)
// y es el único que escribe (comprobar, marcar caso, poner fecha). Si no está disponible (falta la carpeta
// de retos), se lee del espejo de solo lectura (api/recup/…) y los botones de acción quedan desactivados.
// La vista «retos» la registra retos.js; este módulo pinta .retos-recup al recibir el evento «ruta».

(() => {
  const A = window.EstudioApp;
  const { $, h, api, toast, textoError, md, colorModulo } = A;

  const MOTOR = "api/motor";               // motor integrado, mismo origen (igual que retos.js)
  const CACHE_MS = 20000;
  const TITULO_OFF = "Necesita el motor de retos (no encuentro la carpeta de Reto Diario)";

  // ---------- iconos (SVG en línea, constantes del código; nunca datos) ----------
  const ICO = {
    check: '<path d="M4.5 12.5l5 5L19.5 7"/>',
    aspa: '<path d="M6 6l12 12M18 6L6 18"/>',
    reloj: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    enchufe: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>',
    calendario: '<rect x="3.5" y="5" width="17" height="15.5"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
    atras: '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    derecha: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    maletin: '<rect x="3" y="7" width="18" height="13"/><path d="M9 7V4h6v3M3 12h18"/>',
    libro: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z"/><path d="M4 20.5A2.5 2.5 0 0 0 6.5 23H20v-5"/>',
    test: '<rect x="4" y="4" width="16" height="16"/><path d="M8 9l1.5 1.5L12 8M8 15h.5M14 9h2M14 15h2"/>',
    huecos: '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5"/><path d="M10 15h4"/>',
    ojo: '<path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    triangulo: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18v.5"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>',
    java: '<path d="M8 7l-4 5 4 5M16 7l4 5-4 5M13.5 5l-3 14"/>',
  };
  function svg(nombre, tam = 18, clase = "") {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: tam, height: tam, fill: "none", stroke: "currentColor",
      "stroke-width": "1.75", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" })) s.setAttribute(k, v);
    s.setAttribute("class", ("ico " + clase).trim());
    s.innerHTML = ICO[nombre] || ICO.info; // constante del código
    return s;
  }

  // ---------- utilidades ----------
  const pct = (a, b) => (b > 0 ? Math.max(0, Math.min(100, Math.round((100 * a) / b))) : 0);
  const motorOn = () => document.body.dataset.motor === "on";
  const hrefLista = "#/retos/recuperaciones";
  const hrefAsig = (a) => `#/retos/recuperacion/${encodeURIComponent(a)}`;
  const hrefTema = (a, t) => `${hrefAsig(a)}/${encodeURIComponent(t)}`;
  const hrefCaso = (a, c) => `${hrefAsig(a)}/caso/${encodeURIComponent(c)}`;
  const LETRAS = "ABCDEFGHIJ";

  // Color de asignatura (--mc): por carpeta o por el icono de Reto Diario; si no, el coral de Retos.
  const MODULO_DE = { "acceso-datos": "AD", "desarrollo-interfaces": "DI", "dispositivos-moviles": "PMDM",
    "programacion-servicios": "PSP", "sistemas-gestion": "SGE", AD: "AD", DI: "DI", DM: "PMDM", PMDM: "PMDM", PSP: "PSP", SGE: "SGE" };
  function colorDe(a) {
    const mod = MODULO_DE[a.id] || MODULO_DE[String(a.icono || "").toUpperCase()];
    return mod ? colorModulo(mod) : "var(--m-retos)";
  }

  function diasA(fechaIso) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(fechaIso || "")) return null;
    const hoy = new Date(); hoy.setHours(0, 0, 0, 0);
    return Math.round((new Date(fechaIso + "T00:00:00") - hoy) / 86400000);
  }
  function fechaLarga(fechaIso) {
    return new Date(fechaIso + "T00:00:00").toLocaleDateString("es-ES", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  }
  function textoFalta(fechaIso) {
    const n = diasA(fechaIso);
    if (n === null) return "";
    if (n < 0) return "Ya pasó";
    if (n === 0) return "¡Es hoy!";
    if (n === 1) return "Mañana";
    return `Faltan ${n} días`;
  }

  // Markdown seguro de app.js, con las tablas y el código desplazables también con el teclado.
  function bloqueMd(texto, clase = "") {
    const caja = h("div", { class: ("md rc-md " + clase).trim() }, md(texto));
    for (const t of caja.querySelectorAll(".tabla-md")) {
      t.setAttribute("tabindex", "0");
      t.setAttribute("role", "region");
      t.setAttribute("aria-label", "Tabla (se puede desplazar)");
    }
    for (const p of caja.querySelectorAll("figure.codigo pre")) p.setAttribute("tabindex", "0");
    return caja;
  }
  function enLinea(texto) { // Markdown en línea (opciones del test): sin el <p> de fuera
    const frag = md(texto);
    const unico = frag.childNodes.length === 1 && frag.firstChild.tagName === "P";
    return unico ? [...frag.firstChild.childNodes] : [...frag.childNodes];
  }
  function barra(hechos, total, etiqueta, clase = "barra-curso") {
    return h("div", { class: clase, role: "progressbar", "aria-label": etiqueta, "aria-valuemin": "0", "aria-valuemax": String(total || 0), "aria-valuenow": String(hechos || 0) },
      h("i", { style: `width:${pct(hechos, total)}%` }));
  }
  // Botón que necesita el motor: mismo patrón que la ficha de Retos (aria-disabled + title, sigue enfocable).
  function botonMotor(texto, icono, { primario = false, titulo = TITULO_OFF, clase = "", mini = false } = {}) {
    const b = h("button", { type: "button", class: `${mini ? "btn-mini" : "btn"} ${primario ? "primario" : ""} btn-motor ${clase}`.replace(/\s+/g, " ").trim(),
      "data-necesita-motor": true, "data-title-off": titulo },
    svg(icono, 16, "ico-normal"), svg("enchufe", 16, "ico-motor"), h("span", { class: "rc-btn-txt" }, texto));
    if (!motorOn()) { b.setAttribute("aria-disabled", "true"); b.title = titulo; }
    return b;
  }
  const desactivado = (b) => b.getAttribute("aria-disabled") === "true" || !motorOn();
  function avisarSinMotor() {
    toast("El motor de retos no está disponible. Aquí puedes leer y repasar.", "info", 6000);
  }

  // ---------- red: motor local y servidor ----------
  async function motorPedir(ruta, metodo = "GET", cuerpo = null, ms = 8000) {
    const c = new AbortController();
    const t = setTimeout(() => c.abort(), ms);
    const opciones = { method: metodo, cache: "no-store", credentials: "same-origin", signal: c.signal };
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
    } finally { clearTimeout(t); }
    let d = null;
    try { d = await r.json(); } catch (e) { /* sin JSON */ }
    if (!r.ok) {
      const err = new Error((d && (d.error || d.mensaje)) || `El motor de retos respondió ${r.status}`);
      err.status = r.status;
      throw err;
    }
    return d;
  }

  // Lee del motor si está encendido; si falla la conexión (o es un Reto Diario sin recuperaciones), del servidor.
  async function leer(rutaMotor, rutaServidor) {
    if (motorOn()) {
      try { return { datos: await motorPedir(rutaMotor), fuente: "motor" }; }
      catch (e) { if (!e.motor && e.status !== 404) throw e; }
    }
    return { datos: await api.get(rutaServidor), fuente: "servidor" };
  }

  const S = { lista: null, detalle: new Map(), token: 0, ruta: null, montado: false };

  async function cargarLista(forzar = false) {
    const fuenteEsperada = motorOn() ? "motor" : "servidor";
    if (!forzar && S.lista && S.lista.fuente === fuenteEsperada && Date.now() - S.lista.t < CACHE_MS) return S.lista;
    const r = await leer("/api/recuperaciones", "api/recup/asignaturas");
    S.lista = { ...r, t: Date.now() };
    return S.lista;
  }
  async function cargarAsig(id, forzar = false) {
    const fuenteEsperada = motorOn() ? "motor" : "servidor";
    const ya = S.detalle.get(id);
    if (!forzar && ya && ya.fuente === fuenteEsperada && Date.now() - ya.t < CACHE_MS) return ya;
    const r = await leer("/api/recuperacion?id=" + encodeURIComponent(id), "api/recup/asignatura/" + encodeURIComponent(id));
    const v = { ...r, t: Date.now() };
    S.detalle.set(id, v);
    return v;
  }
  function olvidar() { S.lista = null; S.detalle.clear(); }

  async function accion(ruta, cuerpo) { // POST al motor; el motor responde {ok:false, mensaje} si algo no cuadra
    const r = await motorPedir(ruta, "POST", cuerpo);
    if (!r || r.ok === false) throw new Error((r && r.mensaje) || "El motor de retos no lo ha aceptado.");
    olvidar();
    A.emitir("recuperaciones:cambiado", {});
    return r;
  }

  // ---------- piezas comunes ----------
  function contenedor() { return document.querySelector("#vista-retos .retos-recup"); }

  function miga(items) {
    return h("nav", { class: "reto-miga rc-miga", "aria-label": "Dónde estás" }, h("ol", null,
      items.map(([texto, href]) => h("li", null, href ? h("a", { href }, texto) : h("span", { "aria-current": "page" }, texto)))));
  }

  function notaFuente(fuente, espejo) {
    if (fuente !== "servidor") return null;
    const partes = [];
    if (espejo && espejo.disponible && !espejo.progreso)
      partes.push("Tu progreso de recuperaciones aún no llega al servidor: aquí ves el temario; lo hecho solo se ve en tu PC.");
    else if (espejo && espejo.actualizado)
      partes.push(`Progreso copiado de tu PC: ${new Date(espejo.actualizado).toLocaleString("es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}.`);
    return partes.length ? h("p", { class: "rc-fuente" }, svg("info", 16), h("span", null, partes.join(" "))) : null;
  }

  function cargando() {
    return h("div", { class: "rc-cargando", role: "status" }, h("span", { class: "giro", "aria-hidden": "true" }), h("span", null, "Cargando las recuperaciones…"));
  }

  function fallo(e, reintentar) {
    const b = h("button", { type: "button", class: "btn", onclick: reintentar }, "Reintentar");
    return h("div", { class: "vacio-panel rc-error", role: "alert" },
      svg("triangulo", 28), h("p", null, "No he podido cargar las recuperaciones."), h("p", null, textoError(e)), b);
  }

  // Fecha del examen: texto siempre; «Cambiar» abre un formulario (solo con motor).
  function editorFecha(asig, { compacto = false } = {}) {
    const caja = h("div", { class: "rc-fecha" + (compacto ? " compacta" : ""), "data-hay": asig.fecha ? "1" : "0" });
    const falta = textoFalta(asig.fecha);
    const txt = h("p", { class: "rc-fecha-txt" }, svg("calendario", 18),
      asig.fecha
        ? h("span", null, h("span", { class: "rc-fecha-etq" }, "Examen: "), h("strong", null, fechaLarga(asig.fecha)), h("span", { class: "rc-fecha-falta", "data-dias": String(diasA(asig.fecha)) }, falta))
        : h("span", { class: "rc-fecha-sin" }, "Sin fecha de examen"));
    const btn = botonMotor(asig.fecha ? "Cambiar" : "Poner fecha", "calendario", { mini: true, titulo: "Cambiar la fecha necesita el motor de retos" });
    btn.setAttribute("aria-expanded", "false");
    const idInput = `rc-fecha-${asig.id}-${compacto ? "c" : "g"}`;
    const input = h("input", { type: "date", id: idInput, value: asig.fecha || "", required: true });
    const guardar = h("button", { type: "submit", class: "btn primario" }, "Guardar");
    const quitar = asig.fecha ? h("button", { type: "button", class: "btn" }, "Quitar fecha") : null;
    const cancelar = h("button", { type: "button", class: "btn-mini" }, "Cancelar");
    const form = h("form", { class: "rc-fecha-form", hidden: true },
      h("label", { for: idInput }, "Fecha del examen"), input, h("div", { class: "rc-fecha-botones" }, guardar, quitar, cancelar));
    btn.id = idInput + "-btn";
    btn.setAttribute("aria-controls", form.id = idInput + "-form");
    const abrir = (si) => { form.hidden = !si; btn.setAttribute("aria-expanded", String(si)); if (si) input.focus(); else btn.focus(); };
    btn.addEventListener("click", () => { if (desactivado(btn)) return avisarSinMotor(); abrir(form.hidden); });
    cancelar.addEventListener("click", () => abrir(false));
    form.addEventListener("keydown", (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); abrir(false); } });
    const enviar = async (fecha) => {
      if (!motorOn()) return avisarSinMotor();
      for (const b of [guardar, quitar]) if (b) b.disabled = true;
      try {
        await accion("/api/recuperacion-fecha", { asignatura: asig.id, fecha });
        toast(fecha ? "Fecha del examen guardada" : "Fecha quitada", "ok");
        repintar();
      } catch (e) {
        toast(textoError(e), "error");
        for (const b of [guardar, quitar]) if (b) b.disabled = false;
      }
    };
    form.addEventListener("submit", (ev) => { ev.preventDefault(); if (input.value) enviar(input.value); else input.focus(); });
    if (quitar) quitar.addEventListener("click", () => enviar(""));
    caja.append(txt, btn, form);
    return caja;
  }

  // ---------- lista de asignaturas ----------
  function tarjetaAsig(a) {
    const estado = a.total && a.hechos >= a.total ? "hecho" : a.hechos ? "empezado" : "pendiente";
    const n = diasA(a.fecha);
    const chip = a.fecha ? h("span", { class: "estado-chip rc-chip-dias", "data-cerca": n !== null && n >= 0 && n <= 14 ? "1" : "0" }, svg("reloj", 12), textoFalta(a.fecha)) : null;
    return h("article", { class: "rc-card tarjeta-ventana", "data-estado": estado, style: `--mc:${colorDe(a)}`, "aria-labelledby": `rc-card-${a.id}` },
      h("div", { class: "tv-cab" }, h("p", { class: "tv-titulo" }, "Recuperación"), chip),
      h("div", { class: "rc-card-cuerpo" },
        h("span", { class: "rc-ico", "aria-hidden": "true" }, String(a.icono || a.nombre || "?").slice(0, 4)),
        h("div", { class: "rc-card-txt" },
          h("h3", { class: "rc-card-titulo", id: `rc-card-${a.id}` }, h("a", { href: hrefAsig(a.id) }, a.nombre)),
          a.descripcion ? h("p", { class: "rc-card-desc" }, a.descripcion) : null,
          h("p", { class: "rc-card-meta" }, [`${a.temas} ${a.temas === 1 ? "tema" : "temas"}`, a.casos ? `${a.casos} ${a.casos === 1 ? "caso" : "casos"} de examen` : null, `${a.total} ejercicios`].filter(Boolean).join(" · "))),
        h("div", { class: "rc-prog" },
          h("p", { class: "rc-prog-txt" }, h("span", null, "Ejercicios hechos"), h("strong", null, `${a.hechos} / ${a.total}`)),
          barra(a.hechos, a.total, `Ejercicios hechos de ${a.nombre}`))),
      h("div", { class: "rc-card-pie" }, editorFecha(a, { compacto: true })));
  }

  async function pintarLista(token) {
    const caja = contenedor();
    let r;
    try { r = await cargarLista(); }
    catch (e) { if (token === S.token) caja.replaceChildren(fallo(e, () => { olvidar(); repintar(); })); return; }
    if (token !== S.token) return;
    const { asignaturas = [], espejo } = r.datos || {};
    const cab = h("div", { class: "rc-intro" },
      h("div", null, h("h2", null, "Tus recuperaciones"),
        h("p", { class: "rc-sub" }, "Temario resumido, ejercicios de test y de rellenar huecos y casos de examen, tema a tema.")));
    if (!asignaturas.length) {
      const sinCarpeta = r.fuente === "servidor" && espejo && !espejo.disponible;
      caja.replaceChildren(cab, h("div", { class: "vacio-grande rc-vacio" }, svg("libro", 40),
        h("p", null, "Aún no hay recuperaciones disponibles"),
        h("p", null, sinCarpeta
          ? "No encuentro la carpeta de recuperaciones de Reto Diario. Cámbiala en app\\datos\\ajustes.json (clave carpeta_retos)."
          : "No hay asignaturas en la carpeta recuperaciones/ de Reto Diario.")));
      return;
    }
    caja.replaceChildren(cab, notaFuente(r.fuente, espejo) || "", h("div", { class: "rc-rejilla" }, asignaturas.map(tarjetaAsig)));
  }

  // ---------- una asignatura ----------
  function estadoTema(t) { return t.total && t.hechos >= t.total ? "hecho" : t.hechos ? "actual" : "pendiente"; }

  async function pintarAsig(token, id) {
    const caja = contenedor();
    let r;
    try { r = await cargarAsig(id); }
    catch (e) {
      if (token !== S.token) return;
      if (e.status === 404) { caja.replaceChildren(noExiste("Esa recuperación no existe", hrefLista, "Ver las recuperaciones")); return; }
      caja.replaceChildren(fallo(e, () => { olvidar(); repintar(); })); return;
    }
    if (token !== S.token) return;
    const a = r.datos;
    document.title = `${a.nombre} · Recuperaciones · Estudio DAM`;
    const total = a.temas.reduce((s, t) => s + (t.total || 0), 0);
    const hechos = a.temas.reduce((s, t) => s + (t.hechos || 0), 0);
    const temasHechos = a.temas.filter((t) => estadoTema(t) === "hecho").length;
    const casos = a.casos || [];
    const casosHechos = casos.filter((c) => c.hecho).length;
    const stat = (etq, num, de) => h("div", { class: "stat" }, h("span", { class: "stat-etq" }, etq), h("strong", { class: "stat-num" }, String(num), h("small", null, ` / ${de}`)));

    const cab = h("section", { class: "rc-cab tarjeta-ventana", style: `--mc:${colorDe(a)}`, "aria-labelledby": "rc-asig-t" },
      h("div", { class: "tv-cab" }, h("p", { class: "tv-titulo" }, "Recuperación")),
      h("div", { class: "rc-cab-cuerpo" },
        h("span", { class: "rc-ico grande", "aria-hidden": "true" }, String(a.icono || a.nombre).slice(0, 4)),
        h("div", { class: "rc-cab-txt" },
          h("h1", { id: "rc-asig-t" }, a.nombre),
          a.descripcion ? h("p", { class: "rc-card-desc" }, a.descripcion) : null,
          h("div", { class: "rc-prog" },
            h("p", { class: "rc-prog-txt" }, h("span", null, "Ejercicios hechos"), h("strong", null, `${hechos} de ${total}`)),
            barra(hechos, total, "Ejercicios hechos"))),
        h("div", { class: "rc-cab-lado" },
          editorFecha(a),
          a.enlace_curso ? h("a", { class: "btn rc-curso", href: `#/retos/curso/${encodeURIComponent(a.enlace_curso)}` }, svg("java", 16), "Practicar con el curso de Java") : null)),
      h("div", { class: "curso-stats rc-stats" }, stat("Temas", temasHechos, a.temas.length), stat("Ejercicios", hechos, total), casos.length ? stat("Casos", casosHechos, casos.length) : null));

    const bloqueCasos = casos.length ? h("section", { class: "rc-seccion", "aria-labelledby": "rc-casos-t" },
      h("div", { class: "rp-cab-h" }, h("h2", { id: "rc-casos-t" }, "Casos prácticos de examen"), h("span", { class: "rc-cnt" }, `${casosHechos} de ${casos.length} hechos`)),
      h("p", { class: "rc-sub" }, "Como en el examen: lee el enunciado e intenta cada paso antes de abrirlo."),
      h("ol", { class: "rc-casos" }, casos.map((c, i) => h("li", { class: "rc-caso", "data-estado": c.hecho ? "hecho" : "pendiente" },
        h("a", { class: "rc-caso-enlace", href: hrefCaso(a.id, c.id) },
          h("span", { class: "rc-caso-n", "aria-hidden": "true" }, c.hecho ? svg("check", 20) : svg("maletin", 20)),
          h("span", { class: "rc-caso-t" }, h("span", { class: "rc-caso-num" }, `Caso ${i + 1}`), c.titulo || `Caso ${i + 1}`),
          c.tiempo ? h("span", { class: "rc-caso-tiempo" }, svg("reloj", 14), c.tiempo) : null,
          h("span", { class: "estado-chip" + (c.hecho ? " ok" : "") }, c.hecho ? "Hecho" : "Pendiente")))))) : null;

    const bloqueTemas = h("section", { class: "rc-seccion", "aria-labelledby": "rc-temas-t" },
      h("div", { class: "rp-cab-h" }, h("h2", { id: "rc-temas-t" }, "Temario y ejercicios"), h("span", { class: "rc-cnt" }, `${temasHechos} de ${a.temas.length} temas completos`)),
      a.temas.length ? h("ul", { class: "capitulos rc-temas" }, a.temas.map((t, i) => {
        const est = estadoTema(t);
        return h("li", { class: "capitulo", "data-estado": est },
          h("a", { class: "cap-enlace", href: hrefTema(a.id, t.id) },
            h("span", { class: "cap-n", "aria-hidden": "true" }, est === "hecho" ? svg("check", 18) : String(i + 1)),
            h("span", { class: "cap-nombre" }, h("span", { class: "visualmente-oculto" }, `Tema ${i + 1}: `), t.titulo,
              h("span", { class: "visualmente-oculto" }, est === "hecho" ? " (completo)" : est === "actual" ? " (empezado)" : "")),
            h("span", { class: "cap-cnt" }, `${t.hechos}/${t.total}`),
            barra(t.hechos, t.total, `Ejercicios hechos del tema ${i + 1}`, "cap-barra")));
      })) : h("p", { class: "vacio-panel" }, "Esta asignatura aún no tiene temas."));

    caja.replaceChildren(
      h("a", { class: "volver rc-volver", href: hrefLista, "aria-label": "Volver a Recuperaciones" }, svg("atras", 18), h("span", null, "Recuperaciones")),
      notaFuente(r.fuente, a.espejo) || "", cab, bloqueCasos || "", bloqueTemas);
  }

  function noExiste(texto, href, enlace) {
    return h("div", { class: "vacio-grande rc-vacio" }, svg("triangulo", 40), h("p", null, texto), h("a", { class: "btn", href }, enlace));
  }

  // ---------- un tema: resumen y ejercicios ----------
  async function pintarTema(token, id, temaId) {
    const caja = contenedor();
    let r;
    try { r = await cargarAsig(id); }
    catch (e) {
      if (token !== S.token) return;
      caja.replaceChildren(e.status === 404 ? noExiste("Esa recuperación no existe", hrefLista, "Ver las recuperaciones") : fallo(e, () => { olvidar(); repintar(); }));
      return;
    }
    if (token !== S.token) return;
    const a = r.datos;
    const idx = a.temas.findIndex((t) => t.id === temaId);
    if (idx < 0) { caja.replaceChildren(noExiste("Ese tema no existe", hrefAsig(a.id), `Volver a ${a.nombre}`)); return; }
    const t = a.temas[idx];
    document.title = `${t.titulo} · ${a.nombre} · Estudio DAM`;
    const prev = a.temas[idx - 1], sig = a.temas[idx + 1];
    const cnt = h("span", { class: "rc-cnt", "aria-live": "polite" }, `${t.hechos} de ${t.total} hechos`);

    const resumen = h("article", { class: "rc-resumen tarjeta-ventana", style: `--mc:${colorDe(a)}`, "aria-labelledby": "rc-res-t" },
      h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo", id: "rc-res-t" }, "Resumen del tema")),
      bloqueMd(t.resumen || "Este tema no tiene resumen.", "rc-resumen-cuerpo"));

    const lista = h("ol", { class: "rc-ejercicios" }, t.ejercicios.map((e, i) => h("li", null, ejercicio(a, t, e, i, () => {
      t.hechos = t.ejercicios.filter((x) => x.hecho).length;
      cnt.textContent = `${t.hechos} de ${t.total} hechos`;
    }))));

    const nav = h("nav", { class: "rc-nav", "aria-label": "Otros temas" },
      prev ? h("a", { class: "btn", href: hrefTema(a.id, prev.id) }, svg("atras", 16), h("span", null, h("span", { class: "rc-nav-etq" }, "Tema anterior"), prev.titulo)) : h("span"),
      sig ? h("a", { class: "btn", href: hrefTema(a.id, sig.id) }, h("span", null, h("span", { class: "rc-nav-etq" }, "Tema siguiente"), sig.titulo), svg("derecha", 16))
        : h("a", { class: "btn", href: hrefAsig(a.id) }, h("span", null, h("span", { class: "rc-nav-etq" }, "Has llegado al final"), `Volver a ${a.nombre}`), svg("derecha", 16)));

    caja.replaceChildren(
      miga([["Recuperaciones", hrefLista], [a.nombre, hrefAsig(a.id)], [`Tema ${idx + 1}`]]),
      h("header", { class: "rc-titulo-cab" },
        h("h1", { class: "rc-h1" }, t.titulo),
        h("p", { class: "rc-chips" }, h("span", { class: "rc-chip" }, `Tema ${idx + 1} de ${a.temas.length}`), h("span", { class: "rc-chip" }, a.nombre))),
      notaFuente(r.fuente, a.espejo) || "",
      resumen,
      h("section", { class: "rc-seccion", "aria-labelledby": "rc-ejs-t" },
        h("div", { class: "rp-cab-h" }, h("h2", { id: "rc-ejs-t" }, "Ejercicios"), cnt),
        h("p", { class: "reto-motor-nota" }, svg("enchufe", 16), "Sin el motor de retos puedes leer los ejercicios, pero no comprobarlos."),
        t.ejercicios.length ? lista : h("p", { class: "vacio-panel" }, "Este tema no tiene ejercicios.")),
      nav);
  }

  // Un ejercicio (test o rellenar huecos). alHacer() se llama cuando pasa a hecho.
  function ejercicio(a, t, e, i, alHacer) {
    const base = `rc-ej-${t.id}-${e.id}`.replace(/[^A-Za-z0-9_-]/g, "_");
    const esTest = e.tipo === "test";
    const chipHecho = h("span", { class: "estado-chip ok rc-hecho" }, svg("check", 12), "Hecho");
    chipHecho.hidden = !e.hecho;
    const art = h("article", { class: "rc-ej", "data-tipo": esTest ? "test" : "rellenar", "data-estado": "pendiente", "aria-labelledby": base + "-t" },
      h("header", { class: "rc-ej-cab" },
        h("span", { class: "rc-ej-n", "aria-hidden": "true" }, String(i + 1)),
        h("h3", { class: "rc-ej-tipo", id: base + "-t" }, svg(esTest ? "test" : "huecos", 16), h("span", { class: "visualmente-oculto" }, `Ejercicio ${i + 1}: `), esTest ? "Test" : "Rellenar huecos"),
        chipHecho),
      bloqueMd(e.enunciado || "", "rc-ej-enun"));
    const res = h("div", { class: "rc-res", "data-estado": "vacio", role: "status", "aria-live": "polite" });
    let opciones = [], huecos = [];

    if (esTest) {
      const fs = h("fieldset", { class: "rc-opciones" }, h("legend", { class: "visualmente-oculto" }, "Elige una respuesta"));
      opciones = (Array.isArray(e.opciones) ? e.opciones : []).map((o, k) => {
        const input = h("input", { type: "radio", name: base, value: String(k), id: `${base}-o${k}` });
        const marca = h("span", { class: "rc-op-marca" });
        const lab = h("label", { class: "rc-opcion", for: input.id }, input, h("span", { class: "rc-letra", "aria-hidden": "true" }, LETRAS[k] || String(k + 1)),
          h("span", { class: "rc-op-txt" }, enLinea(String(o))), marca);
        fs.append(lab);
        return { input, lab, marca };
      });
      art.append(fs);
    } else {
      const partes = String(e.codigo || "").split("___");
      const totalHuecos = partes.length - 1;
      const code = h("code");
      partes.forEach((txt, k) => {
        code.append(txt);
        if (k < totalHuecos) {
          const esperado = [].concat((Array.isArray(e.huecos) ? e.huecos : [])[k] ?? "")[0];
          const input = h("input", { type: "text", class: "rc-hueco", size: String(Math.max(6, String(esperado).length + 2)),
            autocomplete: "off", autocapitalize: "off", spellcheck: "false", "aria-label": `Hueco ${k + 1} de ${totalHuecos}` });
          const marca = h("span", { class: "rc-hueco-marca" });
          code.append(h("span", { class: "rc-hueco-caja" }, input, marca));
          huecos.push({ input, marca });
        }
      });
      art.append(h("div", { class: "rc-codigo" }, h("pre", null, code)));
    }

    const btn = botonMotor("Comprobar", "check", { primario: true, titulo: "Comprobar necesita el motor de retos" });
    art.append(h("div", { class: "rc-ej-acciones" }, btn), res);

    // Icono + texto (el estado no depende solo del color): visible en las opciones, oculto en los huecos.
    const marcar = (nodo, ok, visible = "") => {
      nodo.replaceChildren(svg(ok ? "check" : "aspa", 14),
        visible ? h("span", null, visible) : h("span", { class: "visualmente-oculto" }, ok ? " correcto" : " incorrecto"));
    };
    const limpiar = () => {
      for (const o of opciones) { delete o.lab.dataset.res; o.marca.replaceChildren(); }
      for (const hu of huecos) { delete hu.input.dataset.estado; hu.input.removeAttribute("aria-invalid"); hu.marca.replaceChildren(); }
    };
    // Al cambiar la respuesta, el resultado anterior deja de valer (se puede reintentar).
    art.addEventListener("input", () => { if (art.dataset.estado !== "pendiente") { art.dataset.estado = "pendiente"; limpiar(); res.dataset.estado = "vacio"; res.replaceChildren(); } });
    for (const hu of huecos) hu.input.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); btn.click(); } });

    const pintarRes = (estado, titulo, ...cuerpo) => {
      res.dataset.estado = estado;
      res.replaceChildren(h("div", { class: "rc-res-cab" }, h("span", { class: "rc-res-ico" }, svg(estado === "ok" ? "check" : estado === "mal" ? "aspa" : "triangulo", 20)), h("strong", null, titulo)), ...cuerpo.filter(Boolean));
    };

    btn.addEventListener("click", async () => {
      if (desactivado(btn)) return avisarSinMotor();
      if (btn.getAttribute("aria-busy") === "true") return;
      let respuesta;
      if (esTest) {
        const marcada = opciones.find((o) => o.input.checked);
        if (!marcada) { pintarRes("aviso", "Elige una opción primero"); return; }
        respuesta = Number(marcada.input.value);
      } else {
        respuesta = huecos.map((hu) => hu.input.value);
        if (respuesta.every((v) => !v.trim())) { pintarRes("aviso", "Rellena los huecos primero"); huecos[0] && huecos[0].input.focus(); return; }
      }
      btn.setAttribute("aria-busy", "true");
      btn.querySelector(".rc-btn-txt").textContent = "Comprobando…";
      try {
        const r = await accion("/api/recuperacion-comprobar", { asignatura: a.id, tema: t.id, id: e.id, respuesta });
        limpiar();
        art.dataset.estado = r.correcto ? "ok" : "mal";
        if (esTest) {
          opciones.forEach((o, k) => {
            if (k === e.correcta) { o.lab.dataset.res = "correcta"; marcar(o.marca, true, o.input.checked ? "Correcta" : "Era esta"); }
            else if (o.input.checked) { o.lab.dataset.res = "mal"; marcar(o.marca, false, "Tu respuesta"); }
          });
        } else if (Array.isArray(r.detalle)) {
          r.detalle.forEach((ok, k) => {
            const hu = huecos[k];
            if (!hu) return;
            hu.input.dataset.estado = ok ? "ok" : "mal";
            if (!ok) hu.input.setAttribute("aria-invalid", "true");
            marcar(hu.marca, !!ok);
          });
        }
        const malos = Array.isArray(r.detalle) ? r.detalle.filter((x) => !x).length : 0;
        const explica = r.explicacion && (r.correcto || esTest) ? bloqueMd(r.explicacion, "rc-expl") : null;
        if (r.correcto) pintarRes("ok", "Correcto", explica);
        else pintarRes("mal", "No es correcto", explica,
          esTest ? null : h("p", { class: "rc-pista" }, `${malos === 1 ? "Hay 1 hueco" : `Hay ${malos} huecos`} mal (marcados con ✕). Corrígelos y vuelve a comprobar.`));
        if (r.correcto && !e.hecho) { e.hecho = true; chipHecho.hidden = false; alHacer(); }
      } catch (err) {
        pintarRes("error", "No se ha podido comprobar", h("p", null, textoError(err)));
      } finally {
        btn.removeAttribute("aria-busy");
        btn.querySelector(".rc-btn-txt").textContent = "Comprobar";
      }
    });
    return art;
  }

  // ---------- un caso práctico ----------
  async function pintarCaso(token, id, casoId) {
    const caja = contenedor();
    let r;
    try { r = await cargarAsig(id); }
    catch (e) {
      if (token !== S.token) return;
      caja.replaceChildren(e.status === 404 ? noExiste("Esa recuperación no existe", hrefLista, "Ver las recuperaciones") : fallo(e, () => { olvidar(); repintar(); }));
      return;
    }
    if (token !== S.token) return;
    const a = r.datos;
    const casos = a.casos || [];
    const idx = casos.findIndex((c) => c.id === casoId);
    if (idx < 0) { caja.replaceChildren(noExiste("Ese caso no existe", hrefAsig(a.id), `Volver a ${a.nombre}`)); return; }
    const c = casos[idx];
    document.title = `${c.titulo} · ${a.nombre} · Estudio DAM`;
    const prev = casos[idx - 1], sig = casos[idx + 1];

    const chip = h("span", { class: "estado-chip" + (c.hecho ? " ok" : "") }, c.hecho ? svg("check", 12) : null, c.hecho ? "Hecho" : "Pendiente");
    const btn = botonMotor(c.hecho ? "Quitar «hecho»" : "Marcar como hecho", c.hecho ? "aspa" : "check",
      { primario: !c.hecho, titulo: "Marcar un caso necesita el motor de retos" });
    btn.setAttribute("aria-pressed", String(!!c.hecho));
    btn.addEventListener("click", async () => {
      if (desactivado(btn)) return avisarSinMotor();
      if (btn.getAttribute("aria-busy") === "true") return;
      btn.setAttribute("aria-busy", "true");
      try {
        await accion("/api/recuperacion-caso", { asignatura: a.id, caso: c.id, hecho: !c.hecho });
        toast(c.hecho ? "Caso marcado como pendiente" : "Caso marcado como hecho", "ok");
        repintar();
      } catch (e) { toast(textoError(e), "error"); btn.removeAttribute("aria-busy"); }
    });

    const pasos = (Array.isArray(c.pasos) ? c.pasos : []).map((p, i) => h("details", { class: "rc-paso" },
      h("summary", null, h("span", { class: "rc-paso-n", "aria-hidden": "true" }, String(i + 1)), h("span", { class: "rc-paso-t" }, h("span", { class: "visualmente-oculto" }, `Paso ${i + 1}: `), String((p && p.titulo) || "").replace(/^\s*\d+\s*[.):-]\s*/, "") || `Paso ${i + 1}`)),
      bloqueMd((p && p.texto) || "", "rc-paso-cuerpo")));

    const nav = h("nav", { class: "rc-nav", "aria-label": "Otros casos" },
      prev ? h("a", { class: "btn", href: hrefCaso(a.id, prev.id) }, svg("atras", 16), h("span", null, h("span", { class: "rc-nav-etq" }, "Caso anterior"), prev.titulo)) : h("span"),
      sig ? h("a", { class: "btn", href: hrefCaso(a.id, sig.id) }, h("span", null, h("span", { class: "rc-nav-etq" }, "Caso siguiente"), sig.titulo), svg("derecha", 16))
        : h("a", { class: "btn", href: hrefAsig(a.id) }, h("span", null, h("span", { class: "rc-nav-etq" }, "Has llegado al final"), `Volver a ${a.nombre}`), svg("derecha", 16)));

    caja.replaceChildren(
      miga([["Recuperaciones", hrefLista], [a.nombre, hrefAsig(a.id)], [`Caso ${idx + 1}`]]),
      h("header", { class: "rc-titulo-cab rc-caso-cab" },
        h("div", null,
          h("h1", { class: "rc-h1" }, c.titulo || `Caso ${idx + 1}`),
          h("p", { class: "rc-chips" }, h("span", { class: "rc-chip" }, `Caso ${idx + 1} de ${casos.length}`),
            c.tiempo ? h("span", { class: "rc-chip" }, svg("reloj", 14), `Tiempo de examen: ${c.tiempo}`) : null, chip)),
        h("div", { class: "rc-caso-accion" }, btn, h("p", { class: "reto-motor-nota" }, svg("enchufe", 16), "Para marcarlo hace falta el motor de retos."))),
      notaFuente(r.fuente, a.espejo) || "",
      h("article", { class: "rc-resumen tarjeta-ventana", style: `--mc:${colorDe(a)}`, "aria-labelledby": "rc-enun-t" },
        h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo", id: "rc-enun-t" }, "Enunciado")),
        bloqueMd(c.enunciado || "", "rc-resumen-cuerpo")),
      pasos.length ? h("section", { class: "rc-seccion", "aria-labelledby": "rc-pasos-t" },
        h("div", { class: "rp-cab-h" }, h("h2", { id: "rc-pasos-t" }, "Guía paso a paso")),
        h("p", { class: "rc-sub" }, "Intenta cada paso tú antes de abrirlo."),
        h("div", { class: "rc-pasos" }, pasos)) : "",
      c.solucion ? h("section", { class: "rc-seccion", "aria-labelledby": "rc-sol-t" },
        h("div", { class: "rp-cab-h" }, h("h2", { id: "rc-sol-t" }, "Solución")),
        h("details", { class: "rc-solucion" },
          h("summary", null, svg("ojo", 18), h("span", null, "Ver la solución completa"), h("small", null, "Inténtalo antes con la guía")),
          bloqueMd(c.solucion, "rc-paso-cuerpo"))) : "",
      nav);
  }

  // ---------- montar según la ruta (la vista la registra retos.js) ----------
  const esMia = (r) => r && r.vista === "retos" && (r.sub === "recuperaciones" || r.sub === "recuperacion");

  async function montar(r) {
    const token = ++S.token;
    S.ruta = r;
    S.montado = true;
    const caja = contenedor();
    if (!caja) return;
    const pant = r.sub === "recuperaciones" ? "lista" : r.caso ? "caso" : r.tema ? "tema" : "asig";
    caja.dataset.pant = pant;
    if (!caja.firstChild || caja.dataset.para !== JSON.stringify([r.asig || "", pant])) caja.replaceChildren(cargando());
    caja.dataset.para = JSON.stringify([r.asig || "", pant]);
    try {
      if (pant === "lista") await pintarLista(token);
      else if (pant === "asig") await pintarAsig(token, r.asig);
      else if (pant === "tema") await pintarTema(token, r.asig, r.tema);
      else await pintarCaso(token, r.asig, r.caso);
    } catch (e) {
      console.error("[recuperaciones]", e);
      if (token === S.token) caja.replaceChildren(fallo(e, repintar));
    }
  }
  function repintar() { if (S.ruta && esMia(A.ruta)) montar(A.ruta); }
  function desmontar() { S.token++; S.montado = false; S.ruta = null; }

  A.on("ruta", (r) => { if (esMia(r)) montar(r); else if (S.montado) desmontar(); });
  // El motor se enciende o se apaga: los botones los cambia retos.js ([data-necesita-motor]); aquí se
  // vuelven a leer los datos de la lista y la asignatura (en un tema no, para no borrar lo escrito).
  A.on("retos:motor", () => {
    olvidar();
    if (S.montado && S.ruta && (S.ruta.sub === "recuperaciones" || (!S.ruta.tema && !S.ruta.caso))) repintar();
  });

  // Servicio para otras vistas (por ejemplo, Hoy o el Calendario): lista con progreso y fecha.
  A.exponer("recuperaciones", Object.freeze({
    async lista() { return ((await cargarLista()).datos || {}).asignaturas || []; },
  }));
})();
