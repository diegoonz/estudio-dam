"use strict";
// Estudio DAM · módulo «Hoy» (#/): saludo, tira de estado (HUD), reto de hoy, próximos exámenes,
// tareas y notas fijadas.
// Dueño: agente de Hoy. Contrato: rediseno_css/CONTRATO_MODULOS.md (API de window.EstudioApp).
// Marcado: rediseno_css/NOTAS_MAQUETADOR_V2.md, apartado C. Solo edita este archivo y sus pruebas.
//
// Datos propios: una sola llamada a api/hoy (estudio/hoy.py: exámenes y tareas). Cada bloque falla por separado: si uno no carga, enseña su aviso con «Reintentar» y
// los demás siguen. Los datos de Retos y Notas vienen de sus módulos (EstudioApp.usar("retos"/"notas")):
// sin ellos, el reto sale en «sin-reto» y las notas fijadas en vacío.

(() => {
  const A = window.EstudioApp;
  const { $, h, api, textoError, colorModulo, diasHasta } = A;

  const RECUPERACION = "2027-06-01"; // por si el servidor no contesta; manda `recuperacion` de api/hoy
  const REFRESCO_MIN = 5 * 60 * 1000; // al volver a la pestaña se recarga si han pasado más de 5 min
  const NS = "http://www.w3.org/2000/svg";

  let datos = null;        // última respuesta de api/hoy
  let cargadoEn = 0;
  let secuencia = 0;       // descarta respuestas viejas si se pide dos veces seguidas
  let reloj = null;        // un solo temporizador (cambio de día); se limpia en desmontar()
  let diaPintado = "";
  let quitarVisibilidad = null;

  // ---------- utilidades ----------

  function saludoHora(d = new Date()) {
    const hh = d.getHours();
    return hh < 6 ? "Buenas noches" : hh < 14 ? "Buenos días" : hh < 21 ? "Buenas tardes" : "Buenas noches";
  }

  function faltanTexto(iso) {
    const n = diasHasta(iso);
    return n <= 0 ? "hoy" : n === 1 ? "mañana" : `en ${n} días`;
  }

  function icono(trazo, tam = 18) {
    const s = document.createElementNS(NS, "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 24 24", width: tam, height: tam, fill: "none", stroke: "currentColor",
      "stroke-width": "1.75", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true", focusable: "false" })) s.setAttribute(k, v);
    s.classList.add("ico");
    const p = document.createElementNS(NS, "path");
    p.setAttribute("d", trazo);
    s.append(p);
    return s;
  }

  function hudValor(item, num, sub, barra) {
    const v = item.querySelector(".hud-val");
    v.replaceChildren(...[
      h("strong", { class: "hud-num" }, num),
      barra ? h("span", { class: "hud-xp", role: "progressbar", "aria-label": barra.etq, "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": barra.pc },
        h("i", { style: `width:${barra.pc}%` })) : null,
      sub ? h("span", { class: "hud-sub" }, sub) : null,
    ].filter(Boolean));
  }

  function vacioBloque(texto) { return h("p", { class: "vacio-panel hoy-vacio-bloque" }, texto); }

  function avisoError(texto, reintentar) {
    return h("div", { class: "hoy-error", style: "display:flex;flex-direction:column;align-items:flex-start;gap:var(--e2)" },
      h("p", { class: "vacio-panel hoy-vacio-bloque", style: "align-self:stretch" }, texto),
      h("button", { type: "button", class: "btn peq", onclick: reintentar }, "Reintentar"));
  }

  // Cambia el contenido de un contenedor sin perder el foco si estaba dentro (p. ej. al marcar una tarea).
  function repintar(contenedor, hijos, bloque) {
    const teniaFoco = contenedor.contains(document.activeElement) && document.activeElement !== document.body;
    contenedor.replaceChildren(...hijos);
    if (bloque) bloque.removeAttribute("aria-busy");
    if (teniaFoco) {
      const destino = contenedor.querySelector("input, button, a") || bloque;
      if (destino) { if (!destino.matches("input, button, a")) destino.tabIndex = -1; destino.focus({ preventScroll: true }); }
    }
  }

  function ocupado(bloque, contenedor, vacio) {
    bloque.setAttribute("aria-busy", "true");
    if (!contenedor.children.length) contenedor.replaceChildren(vacio("Cargando…"));
  }

  // ---------- cabecera ----------

  function pintarCabecera() {
    const ahora = new Date();
    const caja = $("vista-hoy");
    caja.querySelector(".hoy-saludo h1").textContent = `${saludoHora(ahora)}, Diego`;
    const fecha = ahora.toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    caja.querySelector(".hoy-fecha").textContent = fecha.charAt(0).toUpperCase() + fecha.slice(1);
    diaPintado = ahora.toDateString();
  }

  // ---------- tira de estado (HUD) ----------

  function pintarRecuperacion() {
    const item = $("vista-hoy").querySelector('.hud-item[data-hud="recuperacion"]');
    const fecha = (datos && datos.recuperacion && datos.recuperacion.fecha) || RECUPERACION;
    const n = datos && datos.recuperacion ? datos.recuperacion.dias : Math.max(0, diasHasta(fecha + "T00:00"));
    hudValor(item, n === 0 ? "es hoy" : `faltan ${n} ${n === 1 ? "día" : "días"}`, null);
    item.title = "Recuperación de Programación: " + new Date(fecha + "T12:00").toLocaleDateString("es-ES", { day: "numeric", month: "long", year: "numeric" });
  }

  // Racha y nivel los da el módulo de Retos (retos.racha() / retos.nivel(), síncronos o con promesa).
  async function pintarRachaNivel() {
    const caja = $("vista-hoy");
    const retos = A.usar("retos");
    const itemRacha = caja.querySelector('.hud-item[data-hud="racha"]');
    const itemNivel = caja.querySelector('.hud-item[data-hud="nivel"]');
    itemRacha.hidden = !(retos && retos.racha);
    itemNivel.hidden = !(retos && retos.nivel);
    if (retos && retos.racha) {
      try {
        const r = await retos.racha();
        const dias = Number(r && r.dias) || 0;
        const estado = r && ["viva", "en-riesgo", "rota"].includes(r.estado) ? r.estado : "viva";
        itemRacha.dataset.estado = estado;
        hudValor(itemRacha, String(dias), estado === "en-riesgo" ? "en riesgo" : estado === "rota" ? "perdida" : dias === 1 ? "día" : "días");
      } catch (e) { itemRacha.hidden = true; }
    }
    if (retos && retos.nivel) {
      try {
        const n = await retos.nivel();
        const xp = Number(n && n.xp) || 0;
        const sig = Number(n && n.xpSiguiente) || 0;
        const pc = sig > 0 ? Math.max(0, Math.min(100, Math.round((xp / sig) * 100))) : 0;
        hudValor(itemNivel, `Nivel ${(n && n.nivel) || 1}`, sig > 0 ? `${xp} / ${sig} XP` : null, { pc, etq: "Experiencia del nivel" });
      } catch (e) { itemNivel.hidden = true; }
    }
  }

  // ---------- reto de hoy ----------
  // Lo pinta retos.pintarRetoHoy (sus 4 estados y la cuenta atrás son cosa de retos.js). Si el módulo no
  // está o falla, se enseña la tarjeta en «sin-reto» con el mismo marcado.

  function retoSinDatos(art, titulo, texto) {
    art.dataset.estado = "sin-reto";
    art.removeAttribute("data-quedan");
    art.replaceChildren(
      h("div", { class: "tv-cab" }, h("h2", { class: "tv-titulo", id: "hoy-reto-t" }, "Reto de hoy"),
        h("span", { class: "estado-chip" }, icono("M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z", 12), "Sin reto")),
      h("div", { class: "hoy-vacio" }, icono("M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z", 40),
        h("div", null, h("h3", null, titulo), h("p", null, texto))),
      h("p", { class: "hoy-nota-motor" }, "Sin motor de retos no se puede corregir."));
  }

  async function pintarReto() {
    const art = $("hoy-reto");
    const retos = A.usar("retos");
    art.hidden = false;
    if (retos && typeof retos.pintarRetoHoy === "function") {
      try { await retos.pintarRetoHoy(art); return; }
      catch (e) { console.error("Hoy: no se pudo pintar el reto de hoy", e); retoSinDatos(art, "No se pudo cargar el reto", "Inténtalo de nuevo en un rato."); return; }
    }
    retoSinDatos(art, "Aún no hay reto de hoy", "Los retos del día arrancan la primera vez que abres Retos cada día.");
  }

  // ---------- notas fijadas ----------

  async function pintarNotas() {
    const sec = $("hoy-notas");
    const rejilla = sec.querySelector(".hoy-notas-rejilla");
    const notas = A.usar("notas");
    sec.querySelector("#hoy-nueva-nota").hidden = !(notas && notas.abrirRapida);
    const mio = rejilla.querySelector(":scope > .hoy-vacio-bloque");
    if (mio) mio.remove(); // el vacío propio de una pasada anterior no debe quedarse junto a las tarjetas
    if (notas && typeof notas.pintarFijadas === "function") {
      try { await notas.pintarFijadas(sec); }
      catch (e) { console.error("Hoy: no se pudieron pintar las notas fijadas", e); rejilla.replaceChildren(vacioBloque("No se pudieron cargar las notas.")); return; }
    }
    // Sin módulo, o si no ha pintado nada: estado vacío propio.
    if (!rejilla.children.length) rejilla.replaceChildren(vacioBloque("Aún no tienes notas fijadas."));
  }

  // ---------- bloques con datos de api/hoy ----------

  function pintarExamenes(error) {
    const bloque = $("hoy-examenes");
    const ul = bloque.querySelector(".hoy-examenes-lista");
    if (!datos || !datos.examenes) { repintar(ul, [h("li", null, avisoError("No se pudieron cargar los exámenes" + (error ? ": " + error : "."), () => cargar(true)))], bloque); return; }
    const ex = datos.examenes.filter((x) => x.fecha && diasHasta(x.fecha) >= 0).slice(0, 5);
    if (!ex.length) { repintar(ul, [h("li", null, vacioBloque("Sin exámenes a la vista. Apúntalos en el Calendario."))], bloque); return; }
    repintar(ul, ex.map((x) => {
      const d = new Date(x.fecha);
      // Sin hora: las entradas sin hora se guardan a las 23:59 (o a las 0:00 si son de día entero)
      const sinHora = (d.getHours() === 23 && d.getMinutes() === 59) || (!d.getHours() && !d.getMinutes());
      const hora = sinHora ? null : d.toLocaleTimeString("es-ES", { hour: "numeric", minute: "2-digit" });
      const semana = diasHasta(x.fecha) <= 7 ? "1" : "0";
      return h("li", null, h("button", {
        type: "button", class: "examen-fila", style: `--mc:${colorModulo(x.modulo)}`, "data-semana": semana,
        onclick: () => irAlCalendario(x.fecha),
      },
        h("span", { class: "examen-dia" }, h("b", null, d.getDate()), d.toLocaleDateString("es-ES", { month: "short" }).replace(".", "")),
        h("span", { class: "examen-texto" }, h("span", { class: "examen-titulo" }, x.titulo),
          h("span", { class: "examen-meta" }, ...[h("span", { class: "examen-mod" }, x.modulo), hora].filter(Boolean))),
        h("span", { class: "examen-faltan" }, faltanTexto(x.fecha))));
    }), bloque);
  }

  // Abre el Calendario en el día del examen: se espera a que la ruta esté montada para no perder el salto.
  function irAlCalendario(iso) {
    let quitar = null;
    const ir = () => { if (quitar) quitar(); quitar = null; clearTimeout(plazo); if (A.calendario) A.calendario.irADia(iso); };
    const plazo = setTimeout(ir, 1200);
    quitar = A.on("ruta", (r) => { if (r && r.vista === "calendario") ir(); });
    A.navegar("#/calendario");
  }

  function pintarTareas(error) {
    const bloque = $("hoy-tareas");
    const ul = bloque.querySelector(".lista-tareas");
    if (!datos || !datos.tareas) { repintar(ul, [h("li", null, avisoError("No se pudieron cargar las tareas" + (error ? ": " + error : "."), () => cargar(true)))], bloque); return; }
    if (!datos.tareas.length) { repintar(ul, [h("li", null, vacioBloque("Nada pendiente. ¡Bien!"))], bloque); return; }
    const filas = datos.tareas.map(A.tareaFila);
    const resto = datos.tareas_resto || 0;
    if (resto > 0) filas.push(h("li", { class: "hoy-mas", style: "padding: var(--e2) var(--e3)" }, h("a", { class: "hoy-enlace", href: "#/calendario" }, `Y ${resto} más en el Calendario`)));
    repintar(ul, filas, bloque);
  }

  function pintarDatos(errorGlobal) {
    pintarRecuperacion();
    pintarExamenes(errorGlobal);
    pintarTareas(errorGlobal);
  }

  async function cargar(conAviso) {
    const mia = ++secuencia;
    if (conAviso || !datos) {
      ocupado($("hoy-examenes"), $("hoy-examenes").querySelector(".hoy-examenes-lista"), (t) => h("li", null, vacioBloque(t)));
      ocupado($("hoy-tareas"), $("hoy-tareas").querySelector(".lista-tareas"), (t) => h("li", null, vacioBloque(t)));
    }
    let error = null;
    try {
      const r = await api.get("api/hoy");
      if (mia !== secuencia) return;
      datos = r;
      cargadoEn = Date.now();
    } catch (err) {
      if (mia !== secuencia) return;
      datos = null;
      error = textoError(err);
    }
    if (A.vista === "hoy") pintarDatos(error);
  }

  // ---------- ciclo de vida ----------

  // Cambio de día con la pestaña abierta: se actualiza el saludo y la fecha (un único temporizador por minuto).
  function vigilarDia() {
    clearInterval(reloj);
    reloj = setInterval(() => {
      if (new Date().toDateString() !== diaPintado) { pintarCabecera(); cargar(false); }
    }, 60000);
  }

  function alVolver() {
    if (document.visibilityState === "visible" && A.vista === "hoy" && Date.now() - cargadoEn > REFRESCO_MIN) {
      pintarCabecera();
      cargar(false);
      pintarRachaNivel();
    }
  }

  async function montar() {
    pintarCabecera();
    pintarRecuperacion();
    vigilarDia();
    if (!quitarVisibilidad) {
      document.addEventListener("visibilitychange", alVolver);
      quitarVisibilidad = () => document.removeEventListener("visibilitychange", alVolver);
    }
    // Lo de otros módulos y lo del servidor van en paralelo: ninguno espera al otro.
    pintarRachaNivel();
    pintarReto();
    pintarNotas();
    await cargar(false);
  }

  function desmontar() {
    clearInterval(reloj);
    reloj = null;
    if (quitarVisibilidad) { quitarVisibilidad(); quitarVisibilidad = null; }
    secuencia++; // lo que esté en vuelo ya no pinta
  }

  // Marcar una tarea (aquí o en el Calendario): se vuelve a pedir el resumen y se repintan las tareas.
  A.on("tareas:cambiadas", () => { if (A.vista === "hoy") cargar(false); });
  // Si Retos o Notas se exponen después de montar Hoy (o avisan de cambios), se repintan sus bloques.
  A.on("servicio", ({ nombre }) => {
    if (A.vista !== "hoy") return;
    if (nombre === "retos") { pintarRachaNivel(); pintarReto(); }
    if (nombre === "notas") pintarNotas();
  });
  A.on("retos:cambiado", () => { if (A.vista === "hoy") { pintarRachaNivel(); pintarReto(); } });
  A.on("notas:cambiadas", () => { if (A.vista === "hoy") pintarNotas(); });

  A.alIniciar(() => {
    // «Nueva nota» abre la nota rápida del módulo de Notas (el botón solo se ve si el servicio existe).
    $("hoy-nueva-nota").addEventListener("click", () => {
      const notas = A.usar("notas");
      if (notas && notas.abrirRapida) notas.abrirRapida();
    });
  });

  A.registrarVista("hoy", { montar, desmontar });
})();
