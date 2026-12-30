"use strict";
// Estudio DAM · módulo «Notas» (#/notas, #/notas/<id>): bloc de notas con guardado automático,
// fijar, asignatura, etiquetas, vista previa Markdown y nota rápida (Ctrl+Alt+N).
// Dueño: agente de Notas. Contrato: rediseno_css/CONTRATO_MODULOS.md (API de window.EstudioApp).
// Marcado: rediseno_css/NOTAS_MAQUETADOR_V2.md, apartado E. Servidor: estudio/notas.py (/api/bloc).
//
// Rutas: #/notas (lista), #/notas/nueva (editor vacío; la nota se crea al escribir),
// #/notas/<id> (editor). Filtros de la lista: texto, asignatura y etiqueta (api/bloc/etiquetas).
// Servicio para otros módulos: EstudioApp.usar("notas") → { fijadas(n), recientes(n), abrirRapida(),
// tarjeta(nota), pintarFijadas(seccion) }. Evento «notas:cambiadas» cuando algo se crea, edita o borra.

(() => {
  const A = window.EstudioApp;
  const { $, h, api, toast, textoError, ico } = A;

  // ---------- iconos locales (constantes del código, nunca datos) ----------
  const TRAZOS = {
    fijar: '<path d="M9 3h6l-1 6 4 4H6l4-4zM12 13v8"/>',
    disco: '<path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6"/>',
    mas: '<circle cx="12" cy="5" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="12" cy="19" r="1.2"/>',
    etiqueta: '<path d="M3 12V4h8l9 9-8 8z"/><path d="M7.5 8h.01"/>',
  };
  function icono(nombre, tam = 16) {
    const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: tam, height: tam, fill: "none", stroke: "currentColor",
      "stroke-width": "1.75", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" })) s.setAttribute(k, v);
    s.classList.add("ico");
    s.innerHTML = TRAZOS[nombre];
    return s;
  }

  // ---------- utilidades ----------
  const ESTADO_IDLE = Object.freeze({});
  const mc = (modulo) => (modulo ? A.colorModulo(modulo) : "var(--acento-suave)");
  const mcSelect = (modulo) => (modulo ? A.colorModulo(modulo) : "var(--linea-control)");
  const tituloDe = (n) => {
    if (n.titulo && n.titulo.trim()) return n.titulo.trim();
    const l = String(n.texto ?? n.extracto ?? "").split("\n").find((x) => x.trim());
    return l ? A.recorta(l.replace(/^#+\s*/, "").trim(), 80) : "Sin título";
  };
  function asegurarOpciones(select) {
    const hay = new Set([...select.options].map((o) => o.value));
    for (const m of A.MODULOS) if (!hay.has(m)) select.append(h("option", { value: m }, m));
  }
  const reducido = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const cambiado = () => A.emitir("notas:cambiadas", {});

  // ======================================================================
  // Lista
  // ======================================================================
  const L = { q: "", modulo: "", etiqueta: "", etiquetas: [], disp: "rejilla", notas: [], seq: 0, temp: null, montada: false, error: false };
  let textosVacio = null;

  function secc() { return $("vista-notas"); }

  function iniciarLista() {
    if (L.montada) return;
    L.montada = true;
    L.disp = A.pref.leer("notas.disp", "rejilla") === "lista" ? "lista" : "rejilla";
    const chips = $("notas-chips");
    chips.append(h("button", { type: "button", class: "chip", "aria-pressed": "true", "data-modulo": "" }, "Todas"));
    for (const m of A.MODULOS) chips.append(h("button", { type: "button", class: "chip", "aria-pressed": "false", "data-modulo": m, style: `--mc:${A.colorModulo(m)}` }, m));
    chips.append(h("button", { type: "button", class: "chip", "aria-pressed": "false", "data-modulo": "-" }, "Sin asignatura"));
    chips.addEventListener("click", (ev) => {
      const b = ev.target.closest("button.chip");
      if (!b) return;
      L.modulo = b.dataset.modulo;
      pintarChips();
      cargarLista();
    });
    $("notas-etiquetas").addEventListener("click", (ev) => {
      const b = ev.target.closest("button.chip");
      if (!b) return;
      L.etiqueta = b.dataset.etiqueta === L.etiqueta ? "" : b.dataset.etiqueta; // pulsar la activa la quita
      pintarEtiquetas();
      cargarLista();
    });
    $("notas-q").addEventListener("input", () => {
      clearTimeout(L.temp);
      L.temp = setTimeout(() => { L.q = $("notas-q").value.trim(); cargarLista(); }, 250);
    });
    for (const b of secc().querySelectorAll(".disp button[data-disp]")) {
      b.addEventListener("click", () => { L.disp = b.dataset.disp; A.pref.guardar("notas.disp", L.disp); pintarDisp(); });
    }
    $("btn-nueva-nota").addEventListener("click", () => A.navegar("#/notas/nueva"));
    const vacio = secc().querySelector(".notas-lista .vacio-grande");
    textosVacio = { t: vacio.querySelector("strong").textContent, p: vacio.querySelectorAll("p")[1].textContent, b: vacio.querySelector("button").textContent };
    vacio.querySelector("button").addEventListener("click", () => {
      if (vacio.dataset.modo === "filtros") quitarFiltros();
      else if (vacio.dataset.modo === "error") cargarLista();
      else A.navegar("#/notas/nueva");
    });
  }

  function quitarFiltros() {
    L.q = ""; L.modulo = ""; L.etiqueta = "";
    $("notas-q").value = "";
    pintarChips();
    pintarEtiquetas();
    cargarLista();
  }
  function pintarChips() {
    for (const b of $("notas-chips").querySelectorAll("button.chip")) b.setAttribute("aria-pressed", b.dataset.modulo === L.modulo ? "true" : "false");
  }
  function pintarEtiquetas() {
    const caja = $("notas-etiquetas");
    // la etiqueta activa se mantiene aunque ya no exista en ninguna nota, para poder quitarla
    const nombres = L.etiquetas.map((e) => e.etiqueta);
    if (L.etiqueta && !nombres.includes(L.etiqueta)) nombres.unshift(L.etiqueta);
    caja.hidden = !nombres.length;
    caja.replaceChildren(...nombres.map((t) => {
      const n = (L.etiquetas.find((e) => e.etiqueta === t) || {}).n;
      return h("button", { type: "button", class: "chip chip-etiqueta", "data-etiqueta": t, "aria-pressed": t === L.etiqueta ? "true" : "false" },
        "#" + t, n ? h("small", null, String(n)) : null);
    }));
  }
  function pintarDisp() {
    secc().dataset.disp = L.disp;
    for (const b of secc().querySelectorAll(".disp button[data-disp]")) b.setAttribute("aria-pressed", b.dataset.disp === L.disp ? "true" : "false");
  }

  async function cargarLista() {
    const mi = ++L.seq;
    const params = new URLSearchParams();
    if (L.q) params.set("q", L.q);
    if (L.modulo) params.set("modulo", L.modulo);
    if (L.etiqueta) params.set("etiqueta", L.etiqueta);
    try {
      const [d, et] = await Promise.all([
        api.get("api/bloc" + (params.toString() ? "?" + params : "")),
        api.get("api/bloc/etiquetas").catch(() => ({ etiquetas: L.etiquetas })),
      ]);
      if (mi !== L.seq) return;
      L.notas = d.notas || [];
      L.etiquetas = et.etiquetas || [];
      L.error = false;
    } catch (e) {
      if (mi !== L.seq) return;
      L.error = textoError(e);
    }
    pintarEtiquetas();
    pintarLista();
  }

  function pintarLista() {
    const raiz = secc().querySelector(".notas-lista");
    const fijadas = L.notas.filter((n) => n.fijada);
    const resto = L.notas.filter((n) => !n.fijada);
    const grupos = { fijadas, todas: resto };
    for (const [g, lista] of Object.entries(grupos)) {
      const caja = raiz.querySelector(`.notas-grupo[data-grupo="${g}"]`);
      caja.hidden = !lista.length || !!L.error;
      caja.querySelector("small").textContent = lista.length ? `(${lista.length})` : "";
      caja.querySelector(".notas-rejilla").replaceChildren(...lista.map(tarjeta));
    }
    const vacio = raiz.querySelector(".vacio-grande");
    const hayFiltro = !!(L.q || L.modulo || L.etiqueta);
    vacio.hidden = !!L.notas.length && !L.error;
    if (!vacio.hidden) {
      const [t, p1] = [vacio.querySelector("strong"), vacio.querySelectorAll("p")[1]];
      const b = vacio.querySelector("button");
      if (L.error) {
        vacio.dataset.modo = "error";
        t.textContent = "No se han podido cargar las notas";
        p1.textContent = L.error;
        b.textContent = "Reintentar";
      } else if (hayFiltro) {
        vacio.dataset.modo = "filtros";
        t.textContent = "Ninguna nota coincide";
        p1.textContent = "Prueba con otras palabras o quita los filtros.";
        b.textContent = "Quitar filtros";
      } else {
        vacio.dataset.modo = "vacio";
        t.textContent = textosVacio.t; p1.textContent = textosVacio.p; b.textContent = textosVacio.b;
      }
    }
  }

  function tarjeta(n) {
    const titulo = tituloDe(n);
    const href = `#/notas/${n.id}`;
    const pie = h("div", { class: "nota-pie" });
    if (n.modulo) pie.append(h("span", { class: "etiqueta-mod" }, n.modulo));
    pie.append(h("span", { class: "nota-fecha" }, A.fechaRel(n.actualizado)));
    const etiquetas = (n.etiquetas || []).length
      ? h("ul", { class: "nota-etiquetas", "aria-label": "Etiquetas" }, n.etiquetas.map((t) => h("li", null, icono("etiqueta", 12), t)))
      : null;
    const acciones = h("div", { class: "nota-acciones" });
    const menu = h("button", { type: "button", class: "btn-icono tarjeta-menu", "aria-label": `Más opciones de ${titulo}`, "aria-haspopup": "menu", "aria-expanded": "false" }, icono("mas"));
    acciones.append(h("button", {
      type: "button", class: "btn-icono nota-fijar", "aria-pressed": n.fijada ? "true" : "false",
      "aria-label": `${n.fijada ? "Fijada" : "Fijar"}: ${titulo}`, title: n.fijada ? "Quitar de fijadas" : "Fijar",
      onclick: () => alternarFijada(n),
    }, icono("fijar")));
    acciones.append(menu);
    menu.addEventListener("click", () => A.abrirMenu(menu, [
      { icono: "ojo", texto: "Abrir", accion: () => A.navegar(href) },
      { icono: "estrella", texto: n.fijada ? "Quitar de fijadas" : "Fijar", accion: () => alternarFijada(n) },
      { icono: "aviso", texto: "Borrar", peligro: true, accion: () => borrarNota(n.id, titulo) }]));
    return h("article", { class: "nota-tarjeta", "data-fijada": n.fijada ? "1" : "0", style: `--mc:${mc(n.modulo)}` },
      h("h3", { class: "nota-titulo" }, h("a", { href }, titulo)),
      h("p", { class: "nota-extracto" }, n.extracto || ""),
      etiquetas, pie, acciones);
  }

  async function alternarFijada(n) {
    try {
      const d = await api.post(`api/bloc/${n.id}/guardar`, { fijada: !n.fijada });
      Object.assign(n, { fijada: d.nota.fijada, actualizado: d.nota.actualizado });
      L.notas.sort((a, b) => String(b.actualizado).localeCompare(String(a.actualizado)));
      if ($("vista-notas").dataset.sub === "lista") pintarLista();
      cambiado();
    } catch (e) { toast(textoError(e), "error"); }
  }

  async function borrarNota(id, titulo, alVolver) {
    try {
      await api.post(`api/bloc/${id}/borrar`, {});
    } catch (e) { toast(textoError(e), "error"); return false; }
    cambiado();
    L.notas = L.notas.filter((x) => x.id !== id);
    toast(`Nota «${A.recorta(titulo, 40)}» borrada`, "ok", 8000, {
      texto: "Deshacer",
      alPulsar: async () => {
        try { await api.post(`api/bloc/${id}/restaurar`, {}); cambiado(); if (A.ruta.vista === "notas") (A.ruta.sub === "lista" ? cargarLista() : A.navegar("#/notas")); if (alVolver) A.navegar(`#/notas/${id}`); }
        catch (e) { toast(textoError(e), "error"); }
      },
    });
    if (A.ruta.sub === "lista" && A.vista === "notas") pintarLista();
    return true;
  }

  // ======================================================================
  // Editor
  // ======================================================================
  let ed = null;          // estado del editor abierto
  let relojEstado = null;
  const CAMPOS = ["titulo", "texto", "modulo", "fijada", "etiquetas"];
  const MAX_ETIQUETAS = 12;
  // «sql, Hilos ,#examen» -> ["sql", "hilos", "examen"] (el servidor las vuelve a normalizar)
  function parsearEtiquetas(txt) {
    const out = [];
    for (const p of String(txt || "").split(/[,;]/)) {
      const t = p.trim().replace(/^#+/, "").trim().toLowerCase().replace(/\s+/g, "-").slice(0, 30);
      if (t && !out.includes(t)) out.push(t);
    }
    return out.slice(0, MAX_ETIQUETAS);
  }
  const igual = (a, b) => (Array.isArray(a) || Array.isArray(b) ? JSON.stringify(a || []) === JSON.stringify(b || []) : a === b);
  const claveBorrador = (e) => "notas.borrador." + (e.id || "nueva");

  function valores() {
    return {
      titulo: $("nota-titulo").value.trim(), texto: $("nota-texto").value,
      modulo: $("nota-modulo").value, fijada: $("nota-fijar").getAttribute("aria-pressed") === "true",
      etiquetas: parsearEtiquetas($("nota-etiquetas").value),
    };
  }
  const vacia = (v) => !v.titulo && !v.texto.trim();

  function pintarControles(v) {
    $("nota-modulo").style.setProperty("--mc", mcSelect(v.modulo));
    const b = $("nota-fijar");
    b.setAttribute("aria-pressed", v.fijada ? "true" : "false");
    b.lastChild.textContent = v.fijada ? "Fijada" : "Fijar";
  }

  // Botón «Guardar»: misma ruta que el autoguardado (guardar(ed)); se apaga (aria-disabled, para no perder
  // el foco) cuando no hay nada que guardar y enseña «Guardando…» / «Guardado».
  function hayCambios(e) {
    if (e.estado === "error" || e.pendiente) return true;
    const v = e.activo ? valores() : e.ultimo;
    return e.id ? CAMPOS.some((k) => !igual(v[k], e.servidor[k])) : !vacia(v);
  }
  function pintarBoton() {
    const b = $("nota-guardar");
    if (!b || !ed) return;
    const guardando = ed.enVuelo || ed.estado === "guardando";
    const sucio = !guardando && hayCambios(ed);
    b.setAttribute("aria-disabled", sucio ? "false" : "true");
    b.setAttribute("aria-busy", guardando ? "true" : "false");
    b.dataset.estado = guardando ? "guardando" : sucio ? "pendiente" : ed.id ? "guardado" : "vacio";
    const txt = guardando ? "Guardando…" : !sucio && ed.id ? "Guardado" : "Guardar";
    b.lastElementChild.textContent = txt;
  }

  function pintarEstado() {
    const el = $("nota-estado");
    if (!ed) return;
    pintarBoton();
    const s = ed.estado;
    if (!s) { el.dataset.estado = ""; el.replaceChildren(); return; }
    el.dataset.estado = s;
    if (s === "guardando") el.replaceChildren("Guardando…");
    else if (s === "guardado") {
      const seg = Math.max(0, Math.round((Date.now() - ed.guardadoEn) / 1000));
      el.replaceChildren("Guardado · " + (seg < 5 ? "ahora mismo" : seg < 60 ? `hace ${seg} s` : seg < 3600 ? `hace ${Math.floor(seg / 60)} min` : A.fechaRel(ed.guardadoEn)));
    } else {
      el.replaceChildren(h("span", null, "No se pudo guardar. "), h("button", { type: "button", class: "btn-mini", onclick: () => guardar(ed) }, "Reintentar"));
      el.title = ed.mensaje || "";
    }
  }

  function programar() {
    if (!ed) return;
    clearTimeout(ed.timer);
    ed.pendiente = true;
    pintarBoton();
    ed.timer = setTimeout(() => guardar(ed), 800);
  }

  async function guardar(e, saliendo = false) {
    if (!e || e.cerrado) return;
    clearTimeout(e.timer);
    if (e.enVuelo) { e.repetir = true; return; }
    const v = e.activo ? valores() : e.ultimo;
    e.ultimo = v;
    let cuerpo, url;
    if (!e.id) {
      if (vacia(v)) { e.pendiente = false; if (e.activo) pintarBoton(); return; }
      cuerpo = { ...v }; url = "api/bloc";
    } else {
      cuerpo = {};
      for (const k of CAMPOS) if (!igual(v[k], e.servidor[k])) cuerpo[k] = v[k];
      if (!Object.keys(cuerpo).length) { e.pendiente = false; if (e.estado === "error") e.estado = "guardado"; if (e.activo) pintarEstado(); return; }
      url = `api/bloc/${e.id}/guardar`;
    }
    e.enVuelo = true; e.estado = "guardando"; e.pendiente = false;
    if (e.activo) pintarEstado();
    try {
      const d = await api.pedir(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo), keepalive: !!saliendo });
      if (!e.id) {
        e.id = d.nota.id;
        if (e.activo) { history.replaceState(null, "", `#/notas/${e.id}`); }
      }
      e.servidor = { titulo: d.nota.titulo, texto: v.texto, modulo: d.nota.modulo, fijada: d.nota.fijada, etiquetas: d.nota.etiquetas || [] };
      // El servidor normaliza las etiquetas (minúsculas, guiones): se refleja en pantalla si no coinciden.
      if (e.activo && !igual(d.nota.etiquetas || [], v.etiquetas) && !e.repetir) { $("nota-etiquetas").value = (d.nota.etiquetas || []).join(", "); }
      e.estado = "guardado"; e.guardadoEn = Date.now();
      A.pref.guardar(claveBorrador(e), "");
      if (!e.id || cuerpo.titulo !== undefined || cuerpo.texto !== undefined || cuerpo.modulo !== undefined || cuerpo.fijada !== undefined || cuerpo.etiquetas !== undefined) cambiado();
    } catch (err) {
      e.estado = "error"; e.mensaje = textoError(err);
      try { A.pref.guardar(claveBorrador(e), JSON.stringify({ ...v, t: Date.now() })); } catch (x) { /* sin almacenamiento */ }
      if (!e.activo) toast(`No se pudo guardar la nota «${A.recorta(tituloDe(v), 30)}». Queda una copia en este navegador.`, "error");
    } finally {
      e.enVuelo = false;
    }
    if (e.activo) pintarEstado();
    if (e.repetir && !e.cerrado) { e.repetir = false; if (e.estado !== "error") guardar(e, saliendo); }
  }

  function limpiarEditor() {
    if (!ed) return;
    const e = ed;
    clearTimeout(e.timer);
    clearInterval(relojEstado); relojEstado = null;
    if (e.activo) {
      e.ultimo = valores();
      e.activo = false;
      if (!e.cerrado && (e.pendiente || e.estado === "error") && (e.id || !vacia(e.ultimo))) guardar(e, true);
    }
    ed = null;
    document.body.classList.remove("notas-guardando");
  }

  function pestana(modo) {
    const previa = modo === "previa";
    $("nota-tab-escribir").setAttribute("aria-selected", previa ? "false" : "true");
    $("nota-tab-previa").setAttribute("aria-selected", previa ? "true" : "false");
    $("nota-tab-escribir").tabIndex = previa ? -1 : 0;
    $("nota-tab-previa").tabIndex = previa ? 0 : -1;
    $("nota-texto").hidden = previa;
    $("nota-previa").hidden = !previa;
    if (previa) {
      const t = $("nota-texto").value;
      $("nota-previa").replaceChildren(t.trim() ? A.md(t) : h("p", { class: "ayuda" }, "Todavía no hay nada que mostrar."));
    } else $("nota-texto").focus();
  }

  let editorListo = false;
  function iniciarEditor() {
    if (editorListo) return;
    editorListo = true;
    asegurarOpciones($("nota-modulo"));
    const cambioCampo = () => { pintarControles(valores()); programar(); };
    $("nota-titulo").addEventListener("input", programar);
    $("nota-texto").addEventListener("input", () => { programar(); });
    $("nota-modulo").addEventListener("change", () => { if (ed) { pintarControles(valores()); guardar(ed); } });
    $("nota-etiquetas").addEventListener("input", programar);
    $("nota-etiquetas").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); if (ed) guardar(ed); } });
    $("nota-fijar").addEventListener("click", () => {
      if (!ed) return;
      const b = $("nota-fijar");
      b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") === "true" ? "false" : "true");
      pintarControles(valores());
      guardar(ed);
    });
    $("nota-borrar").addEventListener("click", async () => {
      if (!ed) return;
      const e = ed, titulo = tituloDe(valores());
      if (!e.id) { e.cerrado = true; A.navegar("#/notas"); return; }
      clearTimeout(e.timer);
      e.cerrado = true;
      if (await borrarNota(e.id, titulo, true)) A.navegar("#/notas");
      else e.cerrado = false;
    });
    $("nota-mas").addEventListener("click", () => {
      const abierto = $("nota-controles").classList.toggle("abierto");
      $("nota-mas").setAttribute("aria-expanded", abierto ? "true" : "false");
    });
    $("nota-tab-escribir").addEventListener("click", () => pestana("escribir"));
    $("nota-tab-previa").addEventListener("click", () => pestana("previa"));
    for (const b of [$("nota-tab-escribir"), $("nota-tab-previa")]) {
      b.addEventListener("keydown", (ev) => {
        if (ev.key === "ArrowLeft" || ev.key === "ArrowRight") { ev.preventDefault(); const p = b.id === "nota-tab-escribir"; pestana(p ? "previa" : "escribir"); (p ? $("nota-tab-previa") : $("nota-tab-escribir")).focus(); }
      });
    }
    $("nota-guardar").addEventListener("click", () => {
      if (!ed || $("nota-guardar").getAttribute("aria-disabled") === "true") return;
      guardar(ed);
    });
    $("nota-titulo").addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); $("nota-texto").focus(); }
    });
    document.querySelector(".notas-editor").addEventListener("keydown", (ev) => {
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") { ev.preventDefault(); if (ed) guardar(ed); }
    });
    void cambioCampo;
  }

  // Al cerrar o recargar la pestaña: guardar lo pendiente (keepalive) y avisar si no se ha podido.
  window.addEventListener("pagehide", () => { if (ed && ed.activo && (ed.pendiente || ed.estado === "error")) guardar(ed, true); });
  document.addEventListener("visibilitychange", () => { if (document.hidden && ed && ed.activo && ed.pendiente) guardar(ed, true); });
  window.addEventListener("beforeunload", (ev) => {
    if (ed && ed.activo && (ed.pendiente || ed.enVuelo || ed.estado === "error")) { ev.preventDefault(); ev.returnValue = ""; }
  });

  async function abrirEditor(id) {
    iniciarEditor();
    $("nota-controles").classList.remove("abierto");
    $("nota-mas").setAttribute("aria-expanded", "false");
    pestana("escribir");
    $("nota-texto").focus({ preventScroll: true });
    const e = { id: null, activo: true, servidor: { titulo: "", texto: "", modulo: "", fijada: false, etiquetas: [] }, estado: "", timer: null, enVuelo: false };
    ed = e;
    let nota = null;
    if (id && id !== "nueva") {
      if (!/^\d{1,9}$/.test(id)) { toast("Esa nota no existe", "error"); A.navegar("#/notas"); e.activo = false; ed = null; return; }
      $("nota-texto").disabled = true; $("nota-titulo").disabled = true;
      try { nota = (await api.get(`api/bloc/${id}`)).nota; }
      catch (x) {
        $("nota-texto").disabled = false; $("nota-titulo").disabled = false;
        if (ed !== e) return;
        toast(x.status === 404 ? "Esa nota no existe o está en la papelera" : textoError(x), "error");
        e.activo = false; ed = null; A.navegar("#/notas"); return;
      }
      $("nota-texto").disabled = false; $("nota-titulo").disabled = false;
      if (ed !== e) return;     // se navegó a otro sitio mientras cargaba
      e.id = nota.id;
      e.servidor = { titulo: nota.titulo, texto: nota.texto, modulo: nota.modulo, fijada: nota.fijada, etiquetas: nota.etiquetas || [] };
    }
    $("nota-titulo").value = e.servidor.titulo;
    $("nota-texto").value = e.servidor.texto;
    $("nota-modulo").value = e.servidor.modulo;
    $("nota-etiquetas").value = e.servidor.etiquetas.join(", ");
    pintarControles(e.servidor);
    e.ultimo = valores();
    // copia sin guardar de una sesión anterior (fallo de red al guardar)
    try {
      const raw = A.pref.leer(claveBorrador(e), "");
      if (raw) {
        const b = JSON.parse(raw);
        if (b && typeof b.texto === "string" && (b.texto !== e.servidor.texto || b.titulo !== e.servidor.titulo)) {
          toast("Hay una copia sin guardar de esta nota.", "info", 12000, { texto: "Recuperar", alPulsar: () => {
            if (ed !== e) return;
            $("nota-titulo").value = String(b.titulo || ""); $("nota-texto").value = b.texto;
            if (A.MODULOS.includes(b.modulo)) $("nota-modulo").value = b.modulo;
            if (Array.isArray(b.etiquetas)) $("nota-etiquetas").value = b.etiquetas.join(", ");
            pintarControles(valores()); programar();
          } });
        }
      }
    } catch (x) { /* copia dañada: se ignora */ }
    pintarEstado();
    relojEstado = setInterval(() => { if (ed && ed.estado === "guardado") pintarEstado(); }, 10000);
    if (!id || id === "nueva") $("nota-titulo").focus(); else $("nota-texto").focus({ preventScroll: true });
  }

  // ======================================================================
  // Vista
  // ======================================================================
  async function montar(ruta) {
    limpiarEditor();
    iniciarLista();
    if (ruta.sub === "editor") { await abrirEditor(ruta.id); return; }
    pintarDisp(); pintarChips();
    $("notas-q").value = L.q;
    pintarEtiquetas();
    if (!L.notas.length) secc().querySelector(".notas-lista .vacio-grande").hidden = true;
    await cargarLista();
  }

  function desmontar() {
    limpiarEditor();
    clearTimeout(L.temp);
    L.seq++;
  }

  A.registrarVista("notas", { montar, desmontar });

  // ======================================================================
  // Nota rápida
  // ======================================================================
  const R = { abierta: false, opener: null, enviando: false, iniciada: false };

  function estadoRapida() {
    const dlg = $("nota-rapida");
    const lleno = !!($("nr-titulo").value.trim() || $("nr-texto").value.trim());
    dlg.dataset.estado = R.enviando ? "guardando" : lleno ? "escribiendo" : "vacio";
    $("nr-guardar").disabled = R.enviando || !lleno;
    $("nr-guardar").setAttribute("aria-busy", R.enviando ? "true" : "false");
    $("nr-guardar").replaceChildren(...(R.enviando ? [h("span", { class: "giro", "aria-hidden": "true" }), "Guardando…"] : [icono("disco"), "Guardar"]));
  }

  function colocarRapida(opener) {
    const dlg = $("nota-rapida");
    delete dlg.dataset.lado;
    if (!opener || !opener.getBoundingClientRect) return;
    const campo = opener.matches && opener.matches("input, textarea, select, [contenteditable]");
    if (!campo) return;
    const r = opener.getBoundingClientRect();
    if (window.innerWidth >= 900) {
      if (r.right > window.innerWidth - 440 && r.width > 0) dlg.dataset.lado = "izq";
    } else if (r.bottom > window.innerHeight * 0.3) {
      window.scrollBy({ top: r.bottom - window.innerHeight * 0.3 + 16, behavior: reducido() ? "auto" : "smooth" });
    }
  }

  function abrirRapida() {
    const dlg = $("nota-rapida");
    if (R.abierta) { $("nr-texto").focus(); return; }
    const activo = document.activeElement;
    R.opener = activo && activo !== document.body && !dlg.contains(activo) ? activo : $("btn-nota-rapida");
    colocarRapida(R.opener);
    R.abierta = true;
    dlg.show();
    estadoRapida();
    $("nr-texto").focus();
  }

  function cerrarRapida() {
    const dlg = $("nota-rapida");
    if (!R.abierta) return;
    R.abierta = false;
    dlg.close();
    const o = R.opener && document.contains(R.opener) && !R.opener.disabled ? R.opener : $("btn-nota-rapida");
    R.opener = null;
    try { o.focus({ preventScroll: true }); } catch (e) { /* sin foco */ }
  }

  async function guardarRapida(abrir = false) {
    if (R.enviando) return;
    const cuerpo = { titulo: $("nr-titulo").value.trim(), texto: $("nr-texto").value, modulo: $("nr-modulo").value };
    if (!cuerpo.titulo && !cuerpo.texto.trim()) return;
    R.enviando = true; estadoRapida();
    try {
      const d = await api.post("api/bloc", cuerpo);
      R.enviando = false;
      $("nr-titulo").value = ""; $("nr-texto").value = ""; $("nr-modulo").value = "";
      $("nr-modulo").style.setProperty("--mc", mcSelect(""));
      estadoRapida();
      cerrarRapida();
      cambiado();
      if (abrir) A.navegar(`#/notas/${d.nota.id}`);
      else toast("Nota guardada", "ok", 6000, { texto: "Abrir en Notas", alPulsar: () => A.navegar(`#/notas/${d.nota.id}`) });
      if (A.ruta.vista === "notas" && A.ruta.sub === "lista") cargarLista();
    } catch (e) {
      R.enviando = false; estadoRapida();
      toast(textoError(e) + " El texto sigue aquí; inténtalo de nuevo.", "error");
    }
  }

  function iniciarRapida() {
    if (R.iniciada) return;
    R.iniciada = true;
    const dlg = $("nota-rapida");
    asegurarOpciones($("nr-modulo"));
    $("nr-modulo").addEventListener("change", () => { $("nr-modulo").style.setProperty("--mc", mcSelect($("nr-modulo").value)); });
    for (const id of ["nr-titulo", "nr-texto"]) $(id).addEventListener("input", estadoRapida);
    dlg.querySelector("form").addEventListener("submit", (ev) => { ev.preventDefault(); guardarRapida(false); });
    dlg.querySelector(".nr-cerrar").addEventListener("click", cerrarRapida);
    dlg.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); cerrarRapida(); }
      else if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); guardarRapida(false); }
    });
    $("nr-abrir").addEventListener("click", (ev) => {
      ev.preventDefault();
      if ($("nr-titulo").value.trim() || $("nr-texto").value.trim()) guardarRapida(true);
      else { cerrarRapida(); A.navegar("#/notas"); }
    });
    $("btn-nota-rapida").hidden = false;
    $("btn-nota-rapida").addEventListener("click", () => (R.abierta ? cerrarRapida() : abrirRapida()));
    document.addEventListener("keydown", (ev) => {
      if (ev.ctrlKey && ev.altKey && !ev.shiftKey && !ev.metaKey && ev.code === "KeyN") { ev.preventDefault(); abrirRapida(); }
    });
    estadoRapida();
  }

  A.alIniciar(iniciarRapida);

  // ======================================================================
  // Servicio para otros módulos (Hoy)
  // ======================================================================
  async function pedirNotas(extra, n) {
    const d = await api.get(`api/bloc?tipo=bloc&limite=${Math.max(1, Math.min(50, Number(n) || 4))}${extra}`);
    return d.notas || [];
  }

  A.exponer("notas", {
    /** Promesa con hasta n notas fijadas (sin texto completo, con `extracto`). */
    fijadas: (n = 4) => pedirNotas("&fijadas=1", n),
    /** Promesa con las n notas del bloc editadas más recientemente. */
    recientes: (n = 4) => pedirNotas("", n),
    abrirRapida,
    /** article.nota-tarjeta listo para insertar (el mismo de la lista). */
    tarjeta,
    /** Rellena `.hoy-notas-rejilla` de la sección con las fijadas (hasta 4); no toca lo demás. */
    async pintarFijadas(seccion) {
      const rejilla = seccion && seccion.querySelector(".hoy-notas-rejilla");
      if (!rejilla) return;
      const lista = await pedirNotas("&fijadas=1", 4);
      for (const t of rejilla.querySelectorAll(":scope > .nota-tarjeta")) t.remove();
      rejilla.prepend(...lista.map(tarjeta));
    },
  });
})();
