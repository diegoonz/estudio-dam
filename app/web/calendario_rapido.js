"use strict";
// Estudio DAM · módulo «Calendario rápido»: barra rápida encima del mes («17 noviembre examen SGE»
// + Intro) con interpretación en vivo y Deshacer, más las marcas de retos en las celdas, el chip
// «Retos», la línea del reto en el día y la leyenda.
// Dueño: agente del Calendario rápido. Contrato: rediseno_css/CONTRATO_MODULOS.md (§3 y §7).
// Marcado: rediseno_css/NOTAS_MAQUETADOR_V2.md, apartado D. Solo edita este archivo y sus pruebas.
// No es una vista propia: el Calendario sigue en app.js y este módulo se engancha con
// EstudioApp.alIniciar y los eventos «calendario:mes», «calendario:dia», «calendario:chips» y «ruta».
//
// Retos (servicio «retos», lo expone retos.js; si no existe, chip y leyenda no salen):
//  - marcasMes(desde, hasta) -> Promise<Map<"aaaa-mm-dd", "hecho"|"no-finalizado"|"en-curso">>
//    (desde y hasta son «aaaa-mm-dd», ambos incluidos).
//  - opcional retosDia(iso) -> Promise<{estado, ejercicios:[{titulo, capitulo?, href?}]}|null>
//    para listar los ejercicios del día; sin él, la línea del día enseña el estado y un enlace a Retos.

(() => {
  const A = window.EstudioApp;
  const { $, h, api, toast, textoError, colorModulo, pref } = A;

  const ESTADOS_RETO = { "hecho": "hecho", "no-finalizado": "no finalizado", "en-curso": "en curso" };
  const CACHE_RETOS_MS = 20000;

  let crFila = null;      // lo que ha entendido el servidor de la línea escrita
  let crPeticion = 0;     // para descartar respuestas viejas
  let crTemporizador = null;
  let guardando = false;
  let retosOn = true;     // interruptor del chip «Retos» (encendido por defecto)
  let cajaChips = null;
  let tokenDia = 0;
  const cacheRetos = new Map(); // "aaaa-mm" -> {t, promesa}
  const quitar = [];      // funciones que desmontan oyentes

  const fechaLarga = (iso) => new Date(iso + "T12:00").toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
  const servicioRetos = () => { const s = A.usar("retos"); return s && typeof s.marcasMes === "function" ? s : null; };
  const dosCifras = (n) => String(n).padStart(2, "0");

  // ---------- barra rápida ----------

  function crPintar(estado, fila, mensaje) {
    const caja = $("cr-previa");
    caja.dataset.estado = estado;
    const hijos = [h("span", { class: "cr-marca", "aria-hidden": "true" })];
    if (fila && estado !== "error") {
      hijos.push(h("span", { class: "cr-chip", style: `--mc:${colorModulo(fila.modulo)}` }, fila.modulo));
      hijos.push(h("span", { class: "cr-frase" }, `${fila.titulo} · ${fechaLarga(fila.fecha)}${fila.hora ? " a las " + fila.hora : ""}`));
      for (const a of fila.avisos || []) hijos.push(h("span", { class: "cr-aviso" }, a));
    } else {
      hijos.push(h("span", { class: "cr-frase" }, mensaje));
    }
    caja.replaceChildren(...hijos);
    $("cr-anadir").disabled = guardando || !(estado === "ok" || estado === "aviso");
    $("cr-texto").setAttribute("aria-invalid", estado === "error" ? "true" : "false");
  }

  function crVacio() {
    crPeticion++;
    crFila = null;
    crPintar("vacio", null, "Pulsa Intro para añadir. Si pegas varias líneas, las revisas antes.");
  }

  async function crInterpretar() {
    const texto = $("cr-texto").value.trim();
    if (!texto) { crVacio(); return; }
    const n = ++crPeticion;
    let r;
    try { r = await api.post("api/manual/interpretar", { texto }); }
    catch (err) { if (n === crPeticion) { crFila = null; crPintar("error", null, textoError(err)); } return; }
    if (n !== crPeticion) return;
    const f = r && r.filas && r.filas[0];
    if (!f || !f.fecha) {
      crFila = null;
      crPintar("error", null, "No encuentro la fecha. Prueba: «17 diciembre examen SGE»");
      return;
    }
    crFila = f;
    crPintar(f.avisos && f.avisos.length ? "aviso" : "ok", f);
  }

  async function crAnadir(ev) {
    if (ev) ev.preventDefault();
    if (guardando) return;
    clearTimeout(crTemporizador);
    await crInterpretar();
    const f = crFila;
    if (!f) { $("cr-texto").focus(); return; } // vacío o error: no se guarda nada
    guardando = true;
    $("cr-anadir").disabled = true;
    let ids;
    try {
      ids = (await api.post("api/manual/lote", { entradas: [{
        titulo: f.titulo, modulo: f.modulo, tipo: f.tipo, fecha: f.fecha + (f.hora ? "T" + f.hora : ""), notas: "",
      }] })).ids;
    } catch (err) {
      guardando = false;
      crPintar("error", null, textoError(err));
      return;
    }
    guardando = false;
    $("cr-texto").value = "";
    crVacio();
    const d = new Date(f.fecha + "T12:00");
    const corta = d.toLocaleDateString("es-ES", { day: "numeric", month: "short" }).replace(".", "").replace(" ", "-");
    const filtro = A.calendario.modulo;
    const oculto = filtro && filtro !== f.modulo ? ` · oculto por el filtro ${filtro}` : "";
    toast(`Añadido: ${f.titulo} (${corta})${oculto}`, "ok", 8000, { texto: "Deshacer", alPulsar: () => crDeshacer(ids) });
    await A.calendario.recargar(false);
    A.calendario.marcarRecien(A.calendario.claveDia(d));
    A.calendario.irADia(f.fecha + "T12:00");
  }

  async function crDeshacer(ids) {
    try {
      for (const id of ids) await api.post(`api/manual/${id}/borrar`);
      toast("Deshecho", "info", 2500);
    } catch (err) { toast(textoError(err), "error"); }
    A.calendario.recargar(false);
  }

  function crCerrarAyuda(devolverFoco) {
    $("cr-ejemplos").hidden = true;
    $("cr-ayuda").setAttribute("aria-expanded", "false");
    if (devolverFoco) $("cr-ayuda").focus();
  }

  function crAbrirAyuda() {
    $("cr-ejemplos").hidden = false;
    $("cr-ayuda").setAttribute("aria-expanded", "true");
    const primero = $("cr-ejemplos").querySelector(".cr-ejemplo");
    if (primero) primero.focus();
  }

  function oyente(destino, tipo, fn, opciones) {
    destino.addEventListener(tipo, fn, opciones);
    quitar.push(() => destino.removeEventListener(tipo, fn, opciones));
  }

  function iniciarBarraRapida() {
    const form = $("cal-rapida");
    form.hidden = false;
    oyente(form, "submit", crAnadir);
    // Revisión v3: con el botón «Añadir» desactivado (aún no ha llegado la vista previa) el navegador no
    // envía el formulario al pulsar Intro, y la entrada se perdía sin aviso. Intro llama a crAnadir directamente.
    oyente($("cr-texto"), "keydown", (ev) => {
      if (ev.key === "Enter" && !ev.isComposing && !ev.shiftKey) { ev.preventDefault(); crAnadir(); }
    });
    oyente($("cr-texto"), "input", () => {
      clearTimeout(crTemporizador);
      if (!$("cr-texto").value.trim()) { crVacio(); return; }
      crTemporizador = setTimeout(crInterpretar, 300);
    });
    // Varias líneas pegadas: van a «Apuntar algo › Pegar lista», con su vista previa.
    oyente($("cr-texto"), "paste", (ev) => {
      const texto = ev.clipboardData ? ev.clipboardData.getData("text") : "";
      if (!/\n\s*\S/.test(texto.trim())) return;
      ev.preventDefault();
      A.calendario.abrirPegarLista(texto);
    });
    oyente($("cr-ayuda"), "click", () => { if ($("cr-ejemplos").hidden) crAbrirAyuda(); else crCerrarAyuda(true); });
    for (const b of form.querySelectorAll(".cr-ejemplo")) {
      oyente(b, "click", () => {
        $("cr-texto").value = b.textContent;
        crCerrarAyuda(false);
        $("cr-texto").focus();
        crInterpretar();
      });
    }
    // Escape cierra y devuelve el foco; salir con Tab o hacer clic fuera también lo cierra.
    oyente(document, "keydown", (ev) => {
      if (ev.key === "Escape" && !$("cr-ejemplos").hidden) { ev.preventDefault(); crCerrarAyuda(true); }
    });
    oyente(document, "click", (ev) => {
      if (!$("cr-ejemplos").hidden && !ev.target.closest("#cr-ejemplos, #cr-ayuda")) crCerrarAyuda(false);
    });
    oyente($("cr-ejemplos"), "focusout", (ev) => {
      const a = ev.relatedTarget;
      if (a && !a.closest("#cr-ejemplos, #cr-ayuda")) crCerrarAyuda(false);
    });
  }

  // ---------- retos en el calendario ----------

  // Marcas de un mes (con una pequeña caché); nunca lanza: si falla, mes sin marcas.
  function marcasDe(mes) {
    const clave = `${mes.getFullYear()}-${dosCifras(mes.getMonth() + 1)}`;
    const ya = cacheRetos.get(clave);
    if (ya && Date.now() - ya.t < CACHE_RETOS_MS) return ya.promesa;
    const s = servicioRetos();
    if (!s) return Promise.resolve(new Map());
    const desde = `${clave}-01`;
    const hasta = `${clave}-${dosCifras(new Date(mes.getFullYear(), mes.getMonth() + 1, 0).getDate())}`;
    const promesa = Promise.resolve()
      .then(() => s.marcasMes(desde, hasta))
      .then((r) => {
        const m = new Map();
        const pares = r instanceof Map ? r.entries() : r && typeof r === "object" ? Object.entries(r) : [];
        for (const [k, v] of pares) if (ESTADOS_RETO[v]) m.set(k, v);
        return m;
      })
      .catch(() => { cacheRetos.delete(clave); return new Map(); });
    cacheRetos.set(clave, { t: Date.now(), promesa });
    return promesa;
  }

  function ponerLeyenda() {
    const ley = $("ley-retos");
    if (ley) ley.hidden = !(retosOn && servicioRetos());
  }

  async function pintarMarcasMes({ celdas, mes }) {
    ponerLeyenda();
    if (!retosOn || !servicioRetos()) return;
    const marcas = await marcasDe(mes);
    for (const [clave, estado] of marcas) {
      const celda = celdas.get(clave);
      if (!celda || !celda.isConnected || celda.querySelector(".cal-reto")) continue;
      const num = celda.querySelector(".cal-num");
      const marca = h("span", { class: "cal-reto", "data-estado": estado, "aria-hidden": "true" });
      if (num) num.after(marca); else celda.prepend(marca);
      celda.setAttribute("aria-label", `${celda.getAttribute("aria-label")}, reto ${ESTADOS_RETO[estado]}`);
    }
  }

  async function pintarRetoDia({ clave }) {
    const caja = $("dia-reto");
    const mi = ++tokenDia;
    const s = servicioRetos();
    if (!retosOn || !s) { caja.hidden = true; caja.replaceChildren(); return; }
    const marcas = await marcasDe(new Date(clave + "T12:00"));
    if (mi !== tokenDia) return;
    let datos = null;
    const estado = marcas.get(clave);
    if (estado && typeof s.retosDia === "function") {
      try { datos = await s.retosDia(clave); } catch (e) { datos = null; }
      if (mi !== tokenDia) return;
    }
    const est = estado || (datos && ESTADOS_RETO[datos.estado] ? datos.estado : null);
    if (!est) { caja.hidden = true; caja.replaceChildren(); return; }
    const lista = datos && Array.isArray(datos.ejercicios) && datos.ejercicios.length
      ? datos.ejercicios.map((e) => h("li", null, h("a", { href: e.href || "#/retos" }, h("span", null, e.titulo), e.capitulo ? h("small", null, e.capitulo) : null)))
      : [h("li", null, h("a", { href: "#/retos" }, h("span", null, "Ver en Retos")))];
    caja.replaceChildren(
      h("p", { class: "dia-reto-cab" }, h("span", { class: "cal-reto", "data-estado": est, "aria-hidden": "true" }), `Reto del día: ${ESTADOS_RETO[est]}`),
      h("ul", null, ...lista));
    caja.hidden = false;
  }

  function crearChipRetos(caja) {
    if (!caja || !servicioRetos() || caja.querySelector('[data-filtro="retos"]')) return;
    const b = h("button", { type: "button", class: "chip", "data-filtro": "retos", "aria-pressed": String(retosOn) }, "Retos");
    b.addEventListener("click", () => {
      retosOn = !retosOn;
      pref.guardar("calRetos", retosOn ? "1" : "0");
      b.setAttribute("aria-pressed", String(retosOn));
      A.calendario.repintar(); // vuelve a emitir calendario:mes y calendario:dia
    });
    caja.append(b);
  }

  function alSalirDelCalendario(ruta) {
    if (ruta && ruta.vista === "calendario") return;
    clearTimeout(crTemporizador);
    crPeticion++;
    tokenDia++;
    if ($("cr-ejemplos")) crCerrarAyuda(false);
  }

  A.alIniciar(() => {
    retosOn = pref.leer("calRetos", "1") !== "0";
    iniciarBarraRapida();
    quitar.push(A.on("calendario:mes", pintarMarcasMes));
    quitar.push(A.on("calendario:dia", pintarRetoDia));
    quitar.push(A.on("calendario:chips", ({ caja }) => { cajaChips = caja; crearChipRetos(caja); }));
    quitar.push(A.on("servicio", ({ nombre }) => {
      // retos.js puede llegar después: sale el chip y se repinta lo que haga falta.
      if (nombre === "retos" && cajaChips && cajaChips.isConnected) { crearChipRetos(cajaChips); ponerLeyenda(); A.calendario.repintar(); }
    }));
    quitar.push(A.on("tareas:cambiadas", () => cacheRetos.clear()));
    quitar.push(A.on("ruta", alSalirDelCalendario));
  });

  // Al cerrar la página se sueltan los oyentes y el temporizador.
  window.addEventListener("pagehide", () => { for (const q of quitar.splice(0)) q(); clearTimeout(crTemporizador); });
})();
