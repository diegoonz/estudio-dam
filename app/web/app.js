"use strict";
// Estudio DAM · interfaz local (Hoy, Calendario, Notas, Buscar y Retos). Sin librerías ni build.
// Todas las URLs son relativas (sin "/" inicial): la app vive detrás de /estudio/ en Caddy.
// Todo texto del usuario, de las fuentes o del modelo entra con textContent o con nodos DOM
// construidos a mano; innerHTML solo se usa con constantes del propio código (iconos SVG).

const $ = (id) => document.getElementById(id);
const MODULOS_BASE = ["AD", "DI", "PSP", "PMDM", "SGE", "IPPE", "BigData", "Sostenibilidad"];
const NOMBRES_MODULO = {
  AD: "Acceso a datos", DI: "Desarrollo de interfaces", PSP: "Servicios y procesos",
  PMDM: "Móviles", SGE: "Gestión empresarial", IPPE: "Proyecto empresarial",
  BigData: "Big Data", Sostenibilidad: "Sostenibilidad",
};
const TIPOS = { entrega: "Entrega", tarea: "Tarea", examen: "Examen", evento: "Evento", apunte: "Apunte", ejercicio: "Ejercicio de clase", aviso: "Aviso" };

// ---------- DOM ----------

// h("div", {class: "x", onclick: fn}, hijos...) -> elemento. Los textos van como nodos de texto.
function h(etiqueta, props, ...hijos) {
  const el = document.createElement(etiqueta);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, "");
      else el.setAttribute(k, v);
    }
  }
  for (const c of hijos.flat(Infinity)) {
    if (c == null || c === false) continue;
    el.append(c.nodeType ? c : document.createTextNode(String(c)));
  }
  return el;
}

// ---------- iconos (SVG en línea, una sola familia: trazo 1,75) ----------

const ICONOS = {
  mas: '<path d="M12 5v14M5 12h14"/>',
  lapiz: '<path d="M4 20h4L19 9a2.8 2.8 0 0 0-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
  atras: '<path d="M15 5l-7 7 7 7"/>',
  volver: '<path d="M19 12H5M11 6l-6 6 6 6"/>',   // flecha de «volver» (la misma que en index.html)
  disco: '<path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6"/>',
  derecha: '<path d="M9 5l7 7-7 7"/>',
  abajo: '<path d="M5 9l7 7 7-7"/>',
  mas_v: '<circle cx="12" cy="5" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="12" cy="19" r="1.4"/>',
  cerrar: '<path d="M6 6l12 12M18 6L6 18"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
  copiar: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
  pulgar: '<path d="M7 11v9H4v-9h3z"/><path d="M7 11l4-7a2 2 0 0 1 2 2v3h5.2a2 2 0 0 1 2 2.3l-1.2 6.4a2 2 0 0 1-2 1.7H7"/>',
  pulgar_abajo: '<g transform="rotate(180 12 12)"><path d="M7 11v9H4v-9h3z"/><path d="M7 11l4-7a2 2 0 0 1 2 2v3h5.2a2 2 0 0 1 2 2.3l-1.2 6.4a2 2 0 0 1-2 1.7H7"/></g>',
  nota: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/>',
  papelera: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  enviar: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  ajustes: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  buscar: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
  subir: '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
  bajar: '<path d="M12 4v12M7 11l5 5 5-5M4 20h16"/>',
  texto: '<path d="M5 6h14M5 11h14M5 16h9"/>',
  plegar: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>',
  refrescar: '<path d="M20 11a8 8 0 0 0-14.5-3.5L4 9M4 4v5h5M4 13a8 8 0 0 0 14.5 3.5L20 15M20 20v-5h-5"/>',
  externo: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
  chispa: '<path d="M12 3l1.9 5.6L19.5 10.5l-5.6 1.9L12 18l-1.9-5.6L4.5 10.5l5.6-1.9z"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>',
  rejilla: '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
  lista: '<path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/>',
  aviso: '<path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/>',
  ojo: '<path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.6"/>',
  ojo_off: '<path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.6"/><path d="M4 4l16 16"/>',
  // tipos de fuente
  pdf: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 14h6M9 17.5h4"/>',
  docx: '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 16.5h7M9 20h4"/>',
  pptx: '<rect x="4" y="5" width="16" height="11" rx="1.6"/><path d="M12 16v4M8 20h8"/>',
  codigo: '<path d="M9 8l-5 4 5 4M15 8l5 4-5 4"/>',
  sallenet: '<path d="M2 9l10-5 10 5-10 5z"/><path d="M6 11.5V16c0 1.5 3 3 6 3s6-1.5 6-3v-4.5"/>',
  subida: '<path d="M21 11l-8.5 8.5a5 5 0 0 1-7-7L14 4a3.3 3.3 0 0 1 4.7 4.7L10 17.4a1.7 1.7 0 0 1-2.4-2.4L15 7.6"/>',
  // Studio
  guia: '<path d="M3 5.5C5.5 4 9 4 12 6c3-2 6.5-2 9-.5V19c-2.5-1.5-6-1.5-9 .5-3-2-6.5-2-9-.5z"/><path d="M12 6v13.5"/>',
  cuestionario: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01"/>',
  tarjetas: '<rect x="3" y="8" width="14" height="11" rx="2"/><path d="M7 8V6.5A2.5 2.5 0 0 1 9.5 4H19a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2"/>',
  mapa: '<circle cx="5" cy="12" r="2"/><circle cx="19" cy="6" r="2"/><circle cx="19" cy="18" r="2"/><path d="M7 12h4c3 0 3-6 6-6M11 12c3 0 3 6 6 6"/>',
  ejercicio: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 10l3 2.5L7 15M12.5 15H17"/>',
  tabla: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
  paquete: '<path d="M12 3l8 4v10l-8 4-8-4V7z"/><path d="M4 7l8 4 8-4M12 11v10"/>',
  // iconos de cuaderno
  libro: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>',
  ventana: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 9h18M6.5 7h.01"/>',
  movil: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><path d="M11 18h2"/>',
  datos: '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
  hilos: '<path d="M4 6h10l3 3M4 12h16M4 18h10l3-3"/>',
  grafico: '<path d="M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-3"/>',
  hoja: '<path d="M5 19c0-8 5-13 14-14 0 9-5 14-13 14z"/><path d="M5 19c3-5 6-8 10-10"/>',
  empresa: '<rect x="4" y="8" width="16" height="12" rx="1.5"/><path d="M9 8V5h6v3M4 13h16"/>',
  engranaje: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
  estrella: '<path d="M12 3.5l2.6 5.5 6 .8-4.4 4.2 1.1 6-5.3-2.9-5.3 2.9 1.1-6L3.4 9.8l6-.8z"/>',
  carpeta: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  rayo: '<path d="M13 3L5 14h6l-1 7 8-11h-6z"/>',
  matraz: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3"/>',
};
// Juego fijo de iconos de cuaderno que acepta el servidor.
ICONOS.interfaz = ICONOS.ventana;
ICONOS.procesos = ICONOS.hilos;
ICONOS.odoo = ICONOS.engranaje;
ICONOS.grafica = ICONOS.grafico;
ICONOS.ciencia = ICONOS.matraz;
ICONOS.idea = '<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.5.4.8 1 .8 1.6V16h5.4v-.5c0-.6.3-1.2.8-1.6A6 6 0 0 0 12 3z"/>';
function ico(nombre, tam = 18) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24");
  s.setAttribute("width", tam);
  s.setAttribute("height", tam);
  s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor");
  s.setAttribute("stroke-width", "1.75");
  s.setAttribute("stroke-linecap", "round");
  s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("aria-hidden", "true");
  s.setAttribute("focusable", "false");
  s.classList.add("ico");
  s.innerHTML = ICONOS[nombre] || ICONOS.libro; // constante del código, nunca datos
  return s;
}

// Botón con solo icono: siempre con aria-label.
function botonIcono(nombre, etiqueta, onclick, clase = "") {
  return h("button", { type: "button", class: "btn-icono " + clase, "aria-label": etiqueta, title: etiqueta, onclick }, ico(nombre));
}

// ---------- fechas y textos ----------

function aFecha(v) {
  if (v == null || v === "") return null;
  if (typeof v === "number") return new Date(v < 1e12 ? v * 1000 : v);
  const d = new Date(v);
  return isNaN(d) ? null : d;
}
function fecha(iso) {
  if (!iso) return "nunca";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("es-ES", { dateStyle: "short", timeStyle: "short" });
}
function fechaRel(v) {
  const d = aFecha(v);
  if (!d) return "";
  const dias = Math.round((inicioDia(new Date()) - inicioDia(d)) / 86400000);
  if (dias === 0) return "hoy";
  if (dias === 1) return "ayer";
  if (dias > 1 && dias < 7) return `hace ${dias} días`;
  return d.toLocaleDateString("es-ES", { day: "numeric", month: "short", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" });
}
function euros(n) { return (Number(n) || 0).toLocaleString("es-ES", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €"; }
function recorta(t, n) { t = String(t || ""); return t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t; }

// ---------- red ----------

async function pedir(url, opciones) {
  const r = await fetch(url, opciones);
  let d = null;
  try { d = await r.json(); } catch (e) { /* respuesta sin cuerpo JSON */ }
  if (!r.ok) {
    const err = new Error((d && d.error) || "Error " + r.status);
    err.status = r.status;
    throw err;
  }
  return d;
}
const get = (url) => pedir(url);
const post = (url, cuerpo) => pedir(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo || {}),
});

// Mensajes de error que dicen qué pasó y qué hacer.
function textoError(e) {
  if (e instanceof TypeError) return "No hay conexión con el servidor. Comprueba la red y vuelve a intentarlo.";
  return (e && e.message) || "Algo ha fallado. Inténtalo de nuevo.";
}

// Preferencias por visitante; pueden no estar disponibles (ventana privada, datos bloqueados).
const pref = {
  leer(k, def) { try { const v = localStorage.getItem("estudio." + k); return v === null ? def : v; } catch (e) { return def; } },
  guardar(k, v) { try { localStorage.setItem("estudio." + k, v); } catch (e) { /* sin almacenamiento */ } },
};

// ---------- markdown propio (seguro: construye nodos, nunca HTML) ----------

function pastilla(n) {
  return document.createTextNode(Number.isFinite(n) ? `[${n}]` : "");
}

function mdInline(txt, ctx) {
  const frag = document.createDocumentFragment();
  const re = /`([^`\n]+)`|\*\*([^*\n]+?)\*\*|(?<![*\w])\*([^*\n]+?)\*(?![*\w])|\[(\d{1,3})\]|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
  let i = 0, m;
  while ((m = re.exec(txt))) {
    if (m.index > i) frag.append(txt.slice(i, m.index));
    if (m[1] !== undefined) frag.append(h("code", null, m[1]));
    else if (m[2] !== undefined) frag.append(h("strong", null, mdInline(m[2], ctx)));
    else if (m[3] !== undefined) frag.append(h("em", null, mdInline(m[3], ctx)));
    else if (m[4] !== undefined) frag.append(pastilla(Number(m[4])));
    else frag.append(h("a", { href: m[6], target: "_blank", rel: "noopener noreferrer" }, m[5]));
    i = re.lastIndex;
  }
  if (i < txt.length) frag.append(txt.slice(i));
  return frag;
}

function bloqueCodigo(codigo, lenguaje) {
  const copiar = h("button", { type: "button", class: "btn-mini", "aria-label": "Copiar el código" }, "Copiar");
  copiar.addEventListener("click", () => copiarTexto(codigo, copiar, "Copiar"));
  return h("figure", { class: "codigo" },
    h("figcaption", null, h("span", null, lenguaje || "código"), copiar),
    h("pre", null, h("code", null, codigo)));
}

function celdas(linea) {
  let t = linea.trim();
  if (t.startsWith("|")) t = t.slice(1);
  if (t.endsWith("|")) t = t.slice(0, -1);
  return t.split("|").map((c) => c.trim());
}
const RE_SEP_TABLA = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
const RE_ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;

function md(texto, ctx = {}) {
  const out = document.createDocumentFragment();
  const L = String(texto || "").replace(/\r\n?/g, "\n").split("\n");
  const inicioBloque = (k) => /^\s*```/.test(L[k]) || /^#{1,6}\s/.test(L[k]) || RE_ITEM.test(L[k]) || /^\s*>/.test(L[k])
    || (L[k].includes("|") && k + 1 < L.length && RE_SEP_TABLA.test(L[k + 1]));
  let i = 0;
  while (i < L.length) {
    const l = L[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^\s*```\s*([\w+#.-]*)\s*$/))) {
      const buf = [];
      i++;
      while (i < L.length && !/^\s*```\s*$/.test(L[i])) buf.push(L[i++]);
      i++;
      out.append(bloqueCodigo(buf.join("\n"), m[1]));
      continue;
    }
    if ((m = l.match(/^(#{1,6})\s+(.*)$/))) {
      out.append(h("h" + Math.min(m[1].length + 2, 6), null, mdInline(m[2].replace(/\s*#+\s*$/, ""), ctx)));
      i++;
      continue;
    }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(l)) { out.append(h("hr")); i++; continue; }
    if (/^\s*>/.test(l)) {
      const buf = [];
      while (i < L.length && /^\s*>/.test(L[i])) buf.push(L[i++].replace(/^\s*>\s?/, ""));
      out.append(h("blockquote", null, md(buf.join("\n"), ctx)));
      continue;
    }
    if (l.includes("|") && i + 1 < L.length && RE_SEP_TABLA.test(L[i + 1])) {
      const cab = celdas(l);
      const alin = celdas(L[i + 1]).map((c) => (c.startsWith(":") && c.endsWith(":") ? "center" : c.endsWith(":") ? "right" : ""));
      i += 2;
      const filas = [];
      while (i < L.length && L[i].trim() && L[i].includes("|")) filas.push(celdas(L[i++]));
      const celda = (tag, t, k) => h(tag, alin[k] ? { style: "text-align:" + alin[k] } : null, mdInline(t, ctx));
      out.append(h("div", { class: "tabla-md" }, h("table", null,
        h("thead", null, h("tr", null, cab.map((c, k) => celda("th", c, k)))),
        h("tbody", null, filas.map((f) => h("tr", null, cab.map((_, k) => celda("td", f[k] || "", k))))))));
      continue;
    }
    if (RE_ITEM.test(l)) {
      const items = [];
      while (i < L.length) {
        const mi = L[i].match(RE_ITEM);
        if (mi) items.push({ sangria: mi[1].replace(/\t/g, "    ").length, ord: /\d/.test(mi[2]), texto: mi[3], hijos: [] });
        else if (!L[i].trim() && i + 1 < L.length && RE_ITEM.test(L[i + 1])) { /* hueco entre elementos */ }
        else if (L[i].trim() && /^\s{2,}\S/.test(L[i]) && items.length) items[items.length - 1].texto += " " + L[i].trim();
        else break;
        i++;
      }
      const raiz = { hijos: [], sangria: -1 };
      const pila = [raiz];
      for (const it of items) {
        while (pila[pila.length - 1].sangria >= it.sangria) pila.pop();
        pila[pila.length - 1].hijos.push(it);
        pila.push(it);
      }
      const pintar = (hijos) => h(hijos[0].ord ? "ol" : "ul", null, hijos.map((it) =>
        h("li", null, mdInline(it.texto, ctx), it.hijos.length ? pintar(it.hijos) : null)));
      out.append(pintar(raiz.hijos));
      continue;
    }
    const lineas = [];
    while (i < L.length && L[i].trim() && (lineas.length === 0 || !inicioBloque(i))) lineas.push(L[i++]);
    const p = h("p");
    lineas.forEach((t, k) => { if (k) p.append(h("br")); p.append(mdInline(t.trim(), ctx)); });
    out.append(p);
  }
  return out;
}

async function copiarTexto(texto, boton, etiquetaOriginal) {
  try {
    await navigator.clipboard.writeText(texto);
    if (boton) { boton.dataset.ok = "1"; if (etiquetaOriginal) boton.textContent = "Copiado"; setTimeout(() => { delete boton.dataset.ok; if (etiquetaOriginal) boton.textContent = etiquetaOriginal; }, 1600); }
    else toast("Copiado al portapapeles", "ok");
  } catch (e) {
    toast("No se pudo copiar. Selecciona el texto y usa Ctrl+C.", "error");
  }
}

// ---------- avisos, diálogos y menús ----------

function toast(msg, tipo = "info", ms = 4500, accion = null) {
  const t = h("div", { class: "toast " + tipo, role: tipo === "error" ? "alert" : "status" }, accion ? h("span", null, msg) : msg);
  if (accion) {
    t.append(h("button", { type: "button", class: "toast-accion", onclick: () => { t.remove(); accion.alPulsar(); } }, accion.texto));
    ms = Math.max(ms, 8000); // tiempo de sobra para pulsar «Deshacer»
  }
  $("toasts").append(t);
  setTimeout(() => t.remove(), ms);
}

// Diálogo nativo (<dialog>): foco atrapado, Esc cierra, clic fuera cierra.
function modal({ titulo, cuerpo, pie, clase = "", alCerrar }) {
  const dlg = h("dialog", { class: "modal " + clase, "aria-label": titulo });
  const cerrar = () => dlg.close();
  dlg.append(
    h("div", { class: "modal-cab" }, h("h2", null, titulo), botonIcono("cerrar", "Cerrar la ventana", cerrar)),
    h("div", { class: "modal-cuerpo" }, cuerpo));
  if (pie) dlg.append(h("div", { class: "modal-pie" }, pie));
  dlg.addEventListener("click", (ev) => { if (ev.target === dlg) cerrar(); });
  dlg.addEventListener("close", () => { dlg.remove(); if (alCerrar) alCerrar(); });
  document.body.append(dlg);
  dlg.showModal();
  return { dlg, cerrar };
}

function confirmar({ titulo, texto, boton = "Aceptar", peligro = false }) {
  return new Promise((resolver) => {
    let resultado = false;
    const m = modal({
      titulo, clase: "pequeno", alCerrar: () => resolver(resultado),
      cuerpo: h("p", null, texto),
      pie: [
        h("button", { type: "button", class: "btn", onclick: () => m.cerrar() }, "Cancelar"),
        h("button", { type: "button", class: "btn " + (peligro ? "peligro" : "primario"), onclick: () => { resultado = true; m.cerrar(); } }, boton),
      ],
    });
  });
}

function preguntar({ titulo, etiqueta, valor = "", boton = "Guardar", max = 120 }) {
  return new Promise((resolver) => {
    let resultado = null;
    const campo = h("input", { type: "text", maxlength: max, required: true, value: valor, id: "preg-campo" });
    const enviar = () => { const v = campo.value.trim(); if (!v) { campo.focus(); return; } resultado = v; m.cerrar(); };
    const m = modal({
      titulo, clase: "pequeno", alCerrar: () => resolver(resultado),
      cuerpo: h("form", { onsubmit: (ev) => { ev.preventDefault(); enviar(); } }, h("label", { for: "preg-campo" }, etiqueta), campo),
      pie: [
        h("button", { type: "button", class: "btn", onclick: () => m.cerrar() }, "Cancelar"),
        h("button", { type: "button", class: "btn primario", onclick: enviar }, boton),
      ],
    });
    campo.select();
  });
}

let menuAbierto = null;
function cerrarMenu() {
  if (!menuAbierto) return;
  menuAbierto.el.remove();
  menuAbierto.ancla.setAttribute("aria-expanded", "false");
  document.removeEventListener("click", menuAbierto.fuera, true);
  menuAbierto = null;
}
function abrirMenu(ancla, items) {
  const estabaAbierto = menuAbierto && menuAbierto.ancla === ancla;
  cerrarMenu();
  if (estabaAbierto) return;
  const el = h("ul", { class: "menu", role: "menu" });
  for (const it of items) {
    const b = h("button", { type: "button", role: "menuitem", class: it.peligro ? "peligro" : "", disabled: it.desactivado }, ico(it.icono, 16), it.texto);
    b.addEventListener("click", () => { cerrarMenu(); it.accion(); });
    el.append(h("li", { role: "none" }, b));
  }
  document.body.append(el);
  const r = ancla.getBoundingClientRect();
  el.style.top = Math.min(r.bottom + 4, window.innerHeight - el.offsetHeight - 8) + "px";
  el.style.left = Math.max(8, Math.min(r.right - el.offsetWidth, window.innerWidth - el.offsetWidth - 8)) + "px";
  ancla.setAttribute("aria-expanded", "true");
  const fuera = (ev) => { if (!el.contains(ev.target) && ev.target !== ancla && !ancla.contains(ev.target)) cerrarMenu(); };
  document.addEventListener("click", fuera, true);
  menuAbierto = { el, ancla, fuera };
  el.addEventListener("keydown", (ev) => {
    const bs = [...el.querySelectorAll("button:not(:disabled)")];
    const k = bs.indexOf(document.activeElement);
    if (ev.key === "ArrowDown") { ev.preventDefault(); bs[(k + 1) % bs.length].focus(); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); bs[(k - 1 + bs.length) % bs.length].focus(); }
    else if (ev.key === "Escape") { ev.preventDefault(); cerrarMenu(); ancla.focus(); }
    else if (ev.key === "Tab") cerrarMenu();
  });
  const primero = el.querySelector("button:not(:disabled)");
  if (primero) primero.focus();
}
window.addEventListener("scroll", () => { if (menuAbierto) cerrarMenu(); }, true);

// ======================================================================
// Estado general, rutas, barra superior y ajustes
// ======================================================================

const E = {
  vista: "hoy",
};

function leerRuta() {
  const [t] = location.hash.replace(/^#/, "").split("?");
  if (t === "" || t === "/") return { vista: "hoy" };
  if (t === "/calendario") return { vista: "calendario" };
  if (t === "/agenda") { history.replaceState(null, "", "#/calendario"); return { vista: "calendario" }; } // enlaces viejos
  if (t === "/buscar") return { vista: "buscar" };
  if (t === "/notas") return { vista: "notas", sub: "lista" };
  const nt = t.match(/^\/notas\/([A-Za-z0-9:_-]{1,40})$/);
  if (nt) return { vista: "notas", sub: "editor", id: nt[1] };
  if (t === "/retos") return { vista: "retos", sub: "panel" };
  if (t === "/retos/training") return { vista: "retos", sub: "training" };
  if (t === "/retos/cursos") return { vista: "retos", sub: "cursos" };
  const rc = t.match(/^\/retos\/curso\/([^/]{1,80})$/);
  if (rc) return { vista: "retos", sub: "curso", curso: decodeURIComponent(rc[1]) };
  const rr = t.match(/^\/retos\/reto\/([^/]{1,80})\/([^/]{1,120})$/);
  if (rr) return { vista: "retos", sub: "reto", curso: decodeURIComponent(rr[1]), ej: decodeURIComponent(rr[2]) };
  // Recuperaciones (recuperaciones.js): lista, asignatura, tema o caso (…/<asig>/caso/<caso>)
  if (t === "/retos/recuperaciones") return { vista: "retos", sub: "recuperaciones" };
  const rp = t.match(/^\/retos\/recuperacion\/([^/]{1,80})(?:\/([^/]{1,80}))?(?:\/([^/]{1,80}))?$/);
  if (rp) {
    const [asig, b, c] = [rp[1], rp[2], rp[3]].map((x) => (x === undefined ? undefined : decodeURIComponent(x)));
    if (b === "caso" && c) return { vista: "retos", sub: "recuperacion", asig, caso: c };
    if (!c) return b ? { vista: "retos", sub: "recuperacion", asig, tema: b } : { vista: "retos", sub: "recuperacion", asig };
  }
  // Rutas antiguas (#/c/..., #/cuadernos, #/practica/...) y cualquier otra desconocida: Hoy.
  return { vista: "hoy" };
}

const VISTAS = ["hoy", "calendario", "retos", "notas", "buscar"];
const TITULO_VISTA = { hoy: "Hoy", calendario: "Calendario", retos: "Retos", notas: "Notas", buscar: "Buscar" };

// ---------- módulos v2 (hoy.js, calendario_rapido.js, notas.js, retos.js) ----------
// Contrato: rediseno_css/CONTRATO_MODULOS.md. Cada módulo registra su vista, escucha eventos
// y expone servicios por window.EstudioApp; app.js solo conoce estos tres registros.

const VISTAS_MODULO = {};   // nombre de vista -> { montar(ruta), desmontar() }
const SERVICIOS = {};       // nombre -> objeto que expone un módulo para los demás
const OYENTES = {};         // evento -> [funciones]
const AL_INICIAR = [];      // funciones de los módulos que se ejecutan una vez al arrancar
let vistaMontada = null;    // vista de módulo montada ahora mismo (para desmontarla al salir)

function registrarVista(nombre, { montar, desmontar } = {}) {
  if (!VISTAS.includes(nombre)) throw new Error(`Vista desconocida: ${nombre}`);
  if (VISTAS_MODULO[nombre]) throw new Error(`La vista ${nombre} ya tiene dueño`);
  if (typeof montar !== "function") throw new Error(`La vista ${nombre} necesita montar(ruta)`);
  VISTAS_MODULO[nombre] = { montar, desmontar };
}
function exponer(nombre, servicio) {
  if (SERVICIOS[nombre]) throw new Error(`El servicio ${nombre} ya existe`);
  SERVICIOS[nombre] = servicio;
  emitir("servicio", { nombre });
}
function usar(nombre) { return SERVICIOS[nombre] || null; }
function on(evento, fn) { (OYENTES[evento] ||= []).push(fn); return () => { OYENTES[evento] = OYENTES[evento].filter((f) => f !== fn); }; }
function emitir(evento, datos) {
  for (const fn of OYENTES[evento] || []) {
    try { fn(datos); } catch (e) { console.error(`[EstudioApp] fallo en un oyente de «${evento}»`, e); }
  }
}
// Un módulo que falla no tumba la app: se avisa y se registra en la consola.
async function llamarModulo(que, fn, ...args) {
  try { return await fn(...args); }
  catch (e) { console.error(`[EstudioApp] ${que}`, e); toast(`Algo ha fallado en ${que}: ${textoError(e)}`, "error"); }
}

async function aplicarRuta() {
  cerrarMenu();
  const r = leerRuta();
  if (vistaMontada && vistaMontada !== r.vista) {
    const nombre = vistaMontada;
    vistaMontada = null;
    if (VISTAS_MODULO[nombre].desmontar) await llamarModulo(`la vista ${TITULO_VISTA[nombre]}`, VISTAS_MODULO[nombre].desmontar);
  }
  E.vista = r.vista;
  E.ruta = r;
  for (const v of VISTAS) $("vista-" + v).hidden = v !== r.vista;
  if (r.sub) $("vista-" + r.vista).dataset.sub = r.sub;
  if (r.vista === "retos") {
    const activa = r.sub === "curso" ? "cursos" : r.sub === "recuperacion" ? "recuperaciones" : r.sub;
    for (const a of document.querySelectorAll(".retos-tabs a")) {
      const sub = (a.getAttribute("href").split("/")[2] || "panel");
      if (sub === activa) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
  }
  const pestana = r.vista;
  for (const a of document.querySelectorAll(".nav-tab")) {
    const activa = a.dataset.vista === pestana;
    a.classList.toggle("activa", activa);
    if (activa) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  }
  $("titulo-vista").textContent = TITULO_VISTA[r.vista] || "";
  $("titulo-vista").hidden = false;
  $("barra-apuntes").hidden = !(r.vista === "calendario" || r.vista === "buscar");
  $("chips").hidden = r.vista !== "calendario";
  document.body.dataset.vista = r.vista;
  const deModulo = VISTAS_MODULO[r.vista];
  if (deModulo) {
    // Hoy, Notas y Retos (y cualquier vista que registre un módulo): el módulo pinta su sección.
    document.title = `${TITULO_VISTA[r.vista]} · Estudio DAM`;
    vistaMontada = r.vista;
    await llamarModulo(`la vista ${TITULO_VISTA[r.vista]}`, deModulo.montar, r);
  }
  else if (r.vista === "hoy" || r.vista === "notas" || r.vista === "retos") {
    // Sin su módulo cargado (por ejemplo, un error al bajar el .js), la vista lo dice en vez de quedarse vacía.
    document.title = `${TITULO_VISTA[r.vista]} · Estudio DAM`;
    const s = $("vista-" + r.vista);
    for (const el of s.children) el.hidden = !el.classList.contains("en-construccion");
    enConstruccion(s, "Esta parte no se ha podido cargar. Recarga la página.");
  }
  else if (r.vista === "calendario") {
    document.title = "Calendario · Estudio DAM";
    pintarChips(); cargarPanel(); cargarTareas(); cargarCarteles();
  }
  else if (r.vista === "buscar") { document.title = "Buscar · Estudio DAM"; abrirBiblioteca(); }
  window.scrollTo(0, 0);
  emitir("ruta", r);
}

// ---------- ajustes ----------

function abrirAjustes() {
  const tema = h("div", { class: "segmentado", role: "radiogroup", "aria-label": "Tema" });
  const actual = pref.leer("tema", "auto");
  for (const [v, t] of [["auto", "Automático"], ["oscuro", "Oscuro"], ["claro", "Claro"]]) {
    tema.append(h("button", { type: "button", role: "radio", "aria-checked": actual === v ? "true" : "false", onclick: (ev) => {
      pref.guardar("tema", v); aplicarTema();
      for (const b of tema.children) b.setAttribute("aria-checked", b === ev.currentTarget ? "true" : "false");
    } }, t));
  }

  const estadoApuntes = h("p", { class: "estado-linea", "aria-live": "polite" }, "Comprobando…");
  const estadoRetos = h("p", { class: "estado-linea", "aria-live": "polite" }, "Comprobando…");
  const linea = (caja, ok, texto) => {
    caja.className = "estado-linea " + (ok ? "ok" : "error");
    caja.replaceChildren(h("span", { class: "punto-estado" }), h("span", null, texto));
  };
  get("api/estado").then((e) => {
    const ruta = e.carpeta || "sin definir";
    linea(estadoApuntes, !!e.carpeta_ok, e.carpeta_ok
      ? `Apuntes: ${ruta} (${e.archivos} archivos indexados).`
      : `No encuentro la carpeta de apuntes: ${ruta}.`);
  }).catch((e) => linea(estadoApuntes, false, textoError(e)));
  get("api/motor/ping").then((p) => {
    if (!p.retos) linea(estadoRetos, false, "No encuentro la carpeta de Reto Diario.");
    else if (p.jdk && !p.jdk.ok) linea(estadoRetos, false, p.jdk.mensaje || "No encuentro un JDK con javac y java.");
    else if (p.jdk) linea(estadoRetos, true, `Retos listos${p.jdk.version ? " (Java " + p.jdk.version + ")" : ""}.`);
    else linea(estadoRetos, true, "Retos disponibles. El JDK se comprueba al ejecutar el primer reto.");
  }).catch((e) => linea(estadoRetos, false, textoError(e)));

  modal({
    titulo: "Ajustes", clase: "ancho",
    cuerpo: [
      h("section", { class: "aj-seccion" }, h("h3", null, "Tema"), tema),
      h("section", { class: "aj-seccion" },
        h("h3", null, "Carpetas y retos"),
        estadoApuntes, estadoRetos,
        h("p", { class: "ayuda" }, "Solo lectura. Las carpetas se cambian en app\\datos\\ajustes.json (claves carpeta_apuntes y carpeta_retos).")),
    ],
  });
}

function aplicarTema() {
  const t = pref.leer("tema", "auto");
  if (t === "auto") document.documentElement.removeAttribute("data-tema");
  else document.documentElement.dataset.tema = t;
}

function colorModulo(modulo) {
  const i = MODULOS_BASE.indexOf(modulo);
  return i >= 0 ? `var(--m${i})` : "var(--acento-suave)";
}

const ENT = { "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&#x27;": "'", "&amp;": "&" };
// El servidor ya escapa el HTML del fragmento y solo añade <mark>: se reconstruye con nodos.
function fragmentoSeguro(html) {
  const frag = document.createDocumentFragment();
  let marca = false;
  for (const p of String(html || "").split(/(<mark>|<\/mark>)/)) {
    if (p === "<mark>") { marca = true; continue; }
    if (p === "</mark>") { marca = false; continue; }
    if (!p) continue;
    const t = p.replace(/&(lt|gt|quot|#39|#x27|amp);/g, (e) => ENT[e]);
    frag.append(marca ? h("mark", null, t) : t);
  }
  return frag;
}


// ======================================================================
// Calendario (antes Agenda: panel, mes, tareas, carteles y entradas manuales) y búsqueda
// ======================================================================

let modulo = "";
let temporizador = null;
let contador = 0;
let panelDatos = null;
let mes = new Date();
let peticionMes = 0;
let modulosEstado = {};
let editando = null; // entrada manual que se está editando (null = apuntando una nueva)

// ---------- estado y filtro por módulo (compartido) ----------

async function cargarEstado() {
  try {
    const e = await get("api/estado");
    let txt = `Último repaso: ${fecha(e.ultimo_repaso)} · ${e.archivos} archivos`;
    if (e.indexando) txt = "Reindexando… · " + txt;
    if (e.n_errores) txt += ` · ${e.n_errores} con error`;
    if (e.error) txt += " · " + e.error;
    if (e.carpeta_ok === false) txt += " · no encuentro la carpeta de apuntes";
    $("estado").textContent = txt;
    $("actualizar").disabled = e.indexando;
    modulosEstado = e.modulos || {};
    if (E.vista === "calendario") pintarChips();
    return e;
  } catch (err) {
    $("estado").textContent = "Sin conexión con el servidor";
  }
}

function pintarChips() {
  const caja = $("chips");
  if (E.vista !== "calendario") { caja.hidden = true; return; }
  // Revisión v3: solo las asignaturas que admite una entrada del Calendario (+ «Otros»). Antes se
  // mezclaban las carpetas indexadas de los apuntes y salía «Retos» (RetosProgramacion) además del
  // interruptor «Retos» de calendario_rapido.js: dos chips iguales.
  const nombres = [...MODULOS_BASE, "Otros"];
  caja.replaceChildren();
  const crear = (valor, texto, n) => {
    const b = h("button", { type: "button", class: "chip" + (modulo === valor ? " activo" : ""), "aria-pressed": modulo === valor ? "true" : "false" }, texto);
    if (n !== undefined && E.vista === "buscar") b.append(h("small", null, n));
    b.addEventListener("click", () => {
      modulo = valor;
      pintarChips();
      pintarPanel();
      pintarTareas();
      pintarMes();
      pintarDia();
    });
    caja.append(b);
  };
  crear("", "Todos");
  nombres.forEach((m) => crear(m, m, modulosEstado[m]));
  emitir("calendario:chips", { caja, modulo });
}

// ---------- materiales: carpetas y búsqueda ----------

const BIB = { modulo: "", origen: "", ruta: "", secuencia: 0, iniciada: false };
const NOMBRE_ORIGEN = { repo: "Apuntes" };

function iconoCarpeta() {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [k, v] of Object.entries({ viewBox: "0 0 48 40", width: "48", height: "40", fill: "none", "aria-hidden": "true" })) s.setAttribute(k, v);
  s.innerHTML = '<path d="M3 11V7a3 3 0 0 1 3-3h11l5 6h20a3 3 0 0 1 3 3v20a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3V11Z" fill="currentColor" fill-opacity=".16" stroke="currentColor" stroke-width="2"/><path d="M3 14h42" stroke="currentColor" stroke-width="2"/>';
  return s;
}

function abrirBiblioteca() {
  const vista = $("vista-buscar");
  if (!BIB.iniciada) {
    const cab = h("header", { class: "biblioteca-cab" },
      h("div", null, h("h1", null, "Tus materiales"), h("p", { class: "ayuda" }, "Apuntes, carpetas y recursos de estudio, por asignatura.")));
    const navegar = h("nav", { id: "biblioteca-migas", class: "biblioteca-migas", "aria-label": "Carpetas de materiales" });
    const carpetas = h("div", { id: "biblioteca-carpetas", class: "biblioteca-rejilla", "aria-live": "polite" });
    vista.querySelector("h1").remove();
    vista.prepend(cab, navegar);
    vista.insertBefore(carpetas, $("form"));
    $("q").placeholder = "Buscar en el contenido de tus apuntes…";
    BIB.iniciada = true;
  }
  cargarBiblioteca();
}

function navegarBiblioteca(modulo = "", origen = "", ruta = "") {
  ++contador; // descarta búsquedas que lleguen tras cambiar de carpeta
  BIB.modulo = modulo; BIB.origen = origen; BIB.ruta = ruta;
  $("q").value = "";
  $("resultados").replaceChildren();
  $("resumen").textContent = "";
  cargarBiblioteca();
}

function migasBiblioteca() {
  const caja = $("biblioteca-migas");
  const niveles = [{ texto: "Materias", fn: () => navegarBiblioteca() }];
  const anadir = (texto, fn) => niveles.push({ texto, fn });
  if (BIB.modulo) {
    anadir(NOMBRES_MODULO[BIB.modulo] || BIB.modulo, () => navegarBiblioteca(BIB.modulo));
    if (BIB.origen) {
      anadir(NOMBRE_ORIGEN[BIB.origen] || BIB.origen, () => navegarBiblioteca(BIB.modulo, BIB.origen));
      const partes = BIB.ruta.split("/").filter(Boolean);
      partes.forEach((p, i) => anadir(p, () => navegarBiblioteca(BIB.modulo, BIB.origen, partes.slice(0, i + 1).join("/"))));
    }
  }
  caja.replaceChildren(h("button", { type: "button", class: "btn-texto", onclick: niveles[0].fn }, niveles[0].texto));
  for (const n of niveles.slice(1)) caja.append(h("span", { "aria-hidden": "true" }, "/"), h("button", { type: "button", class: "btn-texto", onclick: n.fn }, n.texto));
  // un nivel por encima de donde estás (solo si no estás en la raíz)
  if (niveles.length > 1) {
    const padre = niveles[niveles.length - 2];
    caja.prepend(h("button", { type: "button", class: "volver biblioteca-volver", "aria-label": `Volver a ${padre.texto}`, onclick: padre.fn }, ico("volver", 18), h("span", null, padre.texto)));
  }
}

function enlaceMaterial(x) {
  if (new URLSearchParams(location.search).get("escritorio") !== "1" || !x.url || x.url.startsWith("#")) return x.url;
  return "estudiodam://archivo?" + new URLSearchParams({ origen: "repo", ruta: x.ruta });
}

function tarjetaMaterial(x) {
  if (x.tipo === "carpeta") {
    return h("button", { type: "button", class: "biblioteca-carpeta", onclick: () => navegarBiblioteca(x.modulo, x.origen, x.ruta) },
      iconoCarpeta(), h("span", { class: "biblioteca-nombre" }, x.nombre),
      h("span", { class: "ayuda" }, x.cantidad !== undefined ? `${x.cantidad} archivos indexados` : "Abrir carpeta"), ico("derecha", 18));
  }
  const extension = (x.extension || "").replace(".", "").toUpperCase();
  const abrir = h("a", { class: "biblioteca-archivo", href: enlaceMaterial(x),
    target: x.url && !x.url.startsWith("#") ? "_blank" : null, rel: "noopener" },
    h("span", { class: "biblioteca-formato" }, extension || "ARCHIVO"),
    h("span", { class: "biblioteca-nombre" }, x.nombre),
    h("span", { class: "ayuda" }, "Abrir archivo"));
  return h("article", { class: "biblioteca-ficha" }, abrir);
}

async function cargarBiblioteca() {
  if (!BIB.iniciada || E.vista !== "buscar") return;
  const numero = ++BIB.secuencia;
  const caja = $("biblioteca-carpetas");
  migasBiblioteca();
  caja.replaceChildren(h("p", { class: "cargando" }, "Abriendo materiales…"));
  try {
    const d = await get("api/biblioteca?" + new URLSearchParams({ modulo: BIB.modulo, origen: BIB.origen, ruta: BIB.ruta }));
    if (numero !== BIB.secuencia || E.vista !== "buscar") return;
    caja.replaceChildren(...d.entradas.map(tarjetaMaterial));
    if (!d.entradas.length) caja.append(h("p", { class: "ayuda" }, "Todavía no hay materiales en esta carpeta."));
    $("q").setAttribute("aria-label", BIB.modulo ? `Buscar en los apuntes de ${BIB.modulo}` : "Buscar en todos tus apuntes");
  } catch (err) {
    if (numero !== BIB.secuencia) return;
    caja.replaceChildren(h("p", { class: "error-linea", role: "alert" }, textoError(err)),
      h("button", { type: "button", class: "btn", onclick: cargarBiblioteca }, "Reintentar"));
  }
}

async function buscar() {
  const q = $("q").value.trim();
  const mio = ++contador;
  if (!q) {
    $("resultados").replaceChildren();
    $("resumen").textContent = "";
    return;
  }
  const params = new URLSearchParams({ q, limite: "20" });
  if (BIB.modulo) params.set("modulo", BIB.modulo);
  let datos;
  try { datos = await get("api/buscar?" + params); }
  catch (err) { if (mio === contador) $("resumen").textContent = "No se pudo buscar: " + textoError(err); return; }
  if (mio !== contador) return; // llegó una respuesta vieja
  const lista = $("resultados");
  lista.replaceChildren();
  $("resumen").textContent = datos.resultados.length ? `${datos.resultados.length} resultados` : "Sin resultados. Prueba con otra palabra.";
  for (const x of datos.resultados) {
    const origen = "repo";
    const ruta = x.ruta;
    const archivo = { origen, ruta, url: "api/biblioteca/archivo?" + new URLSearchParams({ modulo: x.modulo, origen, ruta }) };
    lista.append(h("li", { class: "resultado" },
      h("a", { class: "biblioteca-busqueda-enlace", href: enlaceMaterial(archivo), target: "_blank", rel: "noopener" }, x.nombre || x.ruta.split("/").pop()),
      h("div", { class: "meta" }, h("span", { class: "modulo" }, x.modulo), h("span", { class: "ruta" }, `${x.ruta} (fragmento ${x.n})`)),
      h("p", { class: "fragmento" }, fragmentoSeguro(x.fragmento))));
  }
}

// ---------- panel ----------

function inicioDia(d) { return new Date(d.getFullYear(), d.getMonth(), d.getDate()); }
function diasHasta(iso) { return Math.round((inicioDia(new Date(iso)) - inicioDia(new Date())) / 86400000); }

function relativa(iso) {
  const n = diasHasta(iso);
  const hora = new Date(iso).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
  if (n === 0) return `hoy, ${hora}`;
  if (n === 1) return "mañana";
  if (n === -1) return "ayer";
  if (n > 1) return `en ${n} días`;
  return `hace ${-n} días`;
}
function fechaCorta(iso) { return new Date(iso).toLocaleDateString("es-ES", { weekday: "short", day: "numeric", month: "short" }); }

// Todo el texto de las entradas entra con textContent, nunca con innerHTML.
function elemento(x) {
  const li = document.createElement("li");
  const vencido = x.fecha && ES_TAREA.has(x.tipo) && !x.hecho && new Date(x.fecha) < new Date();
  li.className = "item" + (vencido ? " vencido" : "") + (x.hecho ? " hecho" : "") + (x.importante ? " importante" : "");
  const chip = h("span", { class: "chip-modulo" }, x.modulo);
  const titulo = h("span", { class: "titulo" });
  if (x.importante) titulo.append(h("span", { class: "marca-importante" }, "Importante"));
  if (x.url && /^https?:\/\//i.test(x.url)) titulo.append(h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, x.titulo));
  else titulo.append(document.createTextNode(x.titulo));
  const cuando = h("span", { class: "cuando" }, x.fecha ? `${relativa(x.fecha)} · ${fechaCorta(x.fecha)}` : "");
  const sub = h("span", { class: "sub" }, TIPOS[x.tipo] || x.tipo);
  if (x.estado_entrega) sub.append(h("span", null, { entregada: "Entregada", pendiente: "Pendiente", borrador: "Borrador" }[x.estado_entrega]));
  if (x.manual || ES_TAREA.has(x.tipo)) sub.append(h("label", { class: "hecho-lbl" }, casillaHecho(x), " hecho"));
  if (x.manual) {
    const borrar = h("button", { type: "button", class: "btn-mini", onclick: async () => {
      try { await post("api/manual/" + x.id + "/borrar"); } catch (e) { toast(textoError(e), "error"); }
      cargarPanel(false);
    } }, "Borrar");
    const ed = h("button", { type: "button", class: "btn-mini", onclick: () => empezarEdicion(x) }, "Editar");
    sub.append(ed, borrar);
    if (x.notas) sub.append(h("details", { class: "notas" }, h("summary", null, "Notas"), h("p", null, x.notas)));
  } else if (x.descripcion && x.tipo === "aviso") {
    sub.append(document.createTextNode(x.descripcion.slice(0, 160)));
  }
  li.append(chip, titulo, cuando, sub);
  return li;
}

function rellenar(id, items, vacio) {
  const ul = $(id);
  ul.replaceChildren();
  if (!items.length) { ul.append(h("li", { class: "vacio" }, vacio)); return; }
  items.forEach((x) => ul.append(elemento(x)));
}

// Dentro de cada bloque, las importantes primero; el resto conserva el orden de fecha (sort estable).
function importantesPrimero(items) { return [...items].sort((a, b) => (b.importante ? 1 : 0) - (a.importante ? 1 : 0)); }

function pintarPanel() {
  if (!panelDatos) return;
  const filtro = (x) => !modulo || x.modulo === modulo;
  const eventos = panelDatos.eventos.filter(filtro);
  const conFecha = eventos.filter((x) => x.fecha);
  rellenar("semana", importantesPrimero(conFecha.filter((x) => diasHasta(x.fecha) <= 6)), "Nada para esta semana.");
  rellenar("proximas", importantesPrimero(conFecha.filter((x) => diasHasta(x.fecha) > 6)), "Nada más a la vista.");
  rellenar("sinfecha", importantesPrimero(eventos.filter((x) => !x.fecha)), "Nada sin fecha.");
  pintarExamenes();
}

// ---------- calendario: cuadrícula del mes y día elegido ----------

let mesEventos = [];
let diaSel = inicioDia(new Date());
const MAX_EN_CELDA = 3;
const ES_TAREA = new Set(["entrega", "tarea", "ejercicio"]);

function claveDia(d) { return `${d.getFullYear()}-${dosCifras(d.getMonth() + 1)}-${dosCifras(d.getDate())}`; }
function claseTipo(t) { return t === "examen" ? "examen" : ES_TAREA.has(t) ? "entrega" : "otro"; }
function delFiltro(x) { return !modulo || x.modulo === modulo; }

async function cargarCalendario() {
  const peticion = ++peticionMes;
  const inicio = new Date(mes.getFullYear(), mes.getMonth(), 1);
  const fin = new Date(mes.getFullYear(), mes.getMonth() + 1, 1);
  const titulo = inicio.toLocaleDateString("es-ES", { month: "long", year: "numeric" });
  $("mes-titulo").textContent = titulo.charAt(0).toUpperCase() + titulo.slice(1); // «Noviembre de 2026»
  $("mes-celdas").classList.add("cargando-mes");
  try {
    const { eventos } = await get(`api/calendario?inicio=${+inicio / 1000}&fin=${+fin / 1000}`);
    if (peticion !== peticionMes) return;
    mesEventos = eventos;
  } catch (err) {
    if (peticion !== peticionMes) return;
    mesEventos = [];
    toast("No se pudo cargar el mes: " + textoError(err), "error");
  }
  $("mes-celdas").classList.remove("cargando-mes");
  pintarMes();
  pintarDia();
}

let diaRecien = null; // clave del día que acaba de recibir algo desde la barra rápida (parpadea una vez)

function pintarMes() {
  const caja = $("mes-celdas");
  const primero = new Date(mes.getFullYear(), mes.getMonth(), 1);
  const huecos = (primero.getDay() + 6) % 7; // la semana empieza en lunes
  const diasMes = new Date(mes.getFullYear(), mes.getMonth() + 1, 0).getDate();
  const total = Math.ceil((huecos + diasMes) / 7) * 7;
  const porDia = new Map();
  for (const x of mesEventos.filter(delFiltro)) {
    const k = claveDia(new Date(x.fecha));
    if (!porDia.has(k)) porDia.set(k, []);
    porDia.get(k).push(x);
  }
  const hoy = claveDia(new Date());
  const sel = claveDia(diaSel);
  const celdas = [];
  for (let i = 0; i < total; i++) {
    const d = new Date(mes.getFullYear(), mes.getMonth(), 1 - huecos + i);
    const k = claveDia(d);
    const fuera = d.getMonth() !== mes.getMonth();
    // los exámenes primero; luego por hora
    const evs = fuera ? [] : (porDia.get(k) || []).slice().sort((a, b) => (b.tipo === "examen") - (a.tipo === "examen"));
    const clases = ["cal-celda"];
    if (fuera) clases.push("fuera");
    if (k === hoy) clases.push("hoy");
    if (k === sel && !fuera) clases.push("sel");
    if (d.getDay() === 0 || d.getDay() === 6) clases.push("finde");
    if (evs.some((x) => x.tipo === "examen")) clases.push("con-examen");
    if (k === diaRecien && !fuera) clases.push("recien");
    const etiqueta = d.toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" })
      + (evs.length ? `, ${evs.length} ${evs.length === 1 ? "cosa" : "cosas"}` : "");
    celdas.push(h("button", {
      type: "button", class: clases.join(" "), "aria-label": etiqueta, "aria-pressed": k === sel && !fuera ? "true" : "false", "data-dia": fuera ? null : k,
      tabindex: fuera ? "-1" : null, disabled: fuera, onclick: () => elegirDia(d),
    },
    h("span", { class: "cal-num" }, d.getDate()),
    h("span", { class: "cal-evs" },
      evs.slice(0, MAX_EN_CELDA).map((x) => h("span", {
        class: `cal-ev ${claseTipo(x.tipo)}${x.hecho ? " hecho" : ""}`, style: `--mc:${colorModulo(x.modulo)}`,
        title: `${x.modulo} · ${TIPOS[x.tipo] || x.tipo} · ${x.titulo}`,
      }, h("b", null, x.modulo), " ", x.titulo)),
      evs.length > MAX_EN_CELDA ? h("span", { class: "cal-mas" }, `+${evs.length - MAX_EN_CELDA} más`) : null)));
  }
  caja.replaceChildren(...celdas);
  // Gancho para los módulos (marcas de retos): celdas del mes por clave «aaaa-mm-dd».
  emitir("calendario:mes", { caja, mes: new Date(mes), celdas: new Map(celdas.filter((c) => c.dataset.dia).map((c) => [c.dataset.dia, c])) });
}

function elegirDia(d) {
  diaSel = inicioDia(d);
  pintarMes();
  pintarDia();
  if (window.matchMedia("(max-width: 899px)").matches) $("dia-titulo").scrollIntoView({ behavior: "smooth", block: "start" });
}

function pintarDia() {
  const k = claveDia(diaSel);
  const esHoy = k === claveDia(new Date());
  const txt = diaSel.toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" });
  $("dia-titulo").replaceChildren(...(esHoy ? [h("span", { class: "etiqueta-hoy" }, "Hoy"), txt] : [txt]));
  const evs = mesEventos.filter((x) => delFiltro(x) && claveDia(new Date(x.fecha)) === k);
  rellenar("dia-eventos", evs, modulo ? `Nada de ${modulo} este día.` : "Nada este día.");
  emitir("calendario:dia", { clave: k, fecha: new Date(diaSel) });
}

function moverMes(salto) {
  mes = new Date(mes.getFullYear(), mes.getMonth() + salto, 1);
  const hoy = new Date();
  diaSel = hoy.getFullYear() === mes.getFullYear() && hoy.getMonth() === mes.getMonth() ? inicioDia(hoy) : new Date(mes);
  cargarCalendario();
}

function irADia(iso) {
  const d = new Date(iso);
  mes = new Date(d.getFullYear(), d.getMonth(), 1);
  diaSel = inicioDia(d);
  cargarCalendario();
  $("mes-titulo").scrollIntoView({ behavior: "smooth", block: "start" });
}

// ---------- barra de tareas (lo que hacía AgendaDAM): pendientes, vencidas y hechas ----------

let tareasDatos = null;
let verTodasHechas = false;
const MAX_HECHAS = 8;

async function cargarTareas() {
  try {
    tareasDatos = (await get("api/tareas")).tareas;
  } catch (err) {
    tareasDatos = null;
    $("tareas-grupos").replaceChildren(h("p", { class: "vacio" }, "No se pudieron cargar las tareas: " + textoError(err)));
    return;
  }
  pintarTareas();
}

function casillaHecho(x) {
  const entregada = !x.manual && x.estado_entrega === "entregada";
  const c = h("input", {
    type: "checkbox", class: "casilla", "aria-label": `Marcar «${x.titulo}» como hecha`,
    title: entregada ? "Entregada" : null, disabled: entregada,
  });
  c.checked = !!x.hecho;
  c.addEventListener("change", () => marcarHecho(x, c.checked, c));
  return c;
}

async function marcarHecho(x, valor, control) {
  try {
    await post("api/tareas/hecho", { clave: x.clave, hecho: valor });
  } catch (err) {
    if (control) control.checked = !valor;
    toast(textoError(err), "error");
    return;
  }
  toast(valor ? `«${recorta(x.titulo, 40)}» hecha` : `«${recorta(x.titulo, 40)}» vuelve a pendientes`, "ok", 2500);
  cargarTareas();
  cargarPanel(false);
  emitir("tareas:cambiadas", { clave: x.clave, hecho: valor });
}

function tareaFila(x) {
  const vencida = !x.hecho && new Date(x.fecha) < new Date();
  const titulo = x.url && /^https?:\/\//i.test(x.url)
    ? h("a", { href: x.url, target: "_blank", rel: "noopener noreferrer" }, x.titulo)
    : h("span", null, x.titulo);
  return h("li", { class: "tarea" + (x.hecho ? " hecha" : "") + (vencida ? " vencida" : ""), style: `--mc:${colorModulo(x.modulo)}` },
    casillaHecho(x),
    h("div", { class: "tarea-texto" },
      h("span", { class: "tarea-titulo" }, x.importante ? h("span", { class: "marca-importante" }, "!") : null, titulo),
      h("span", { class: "tarea-meta" },
        h("span", { class: "tarea-mod" }, x.modulo),
        h("button", { type: "button", class: "tarea-fecha", title: "Ver ese día en el calendario", onclick: () => irADia(x.fecha) },
          `${relativa(x.fecha)} · ${fechaCorta(x.fecha)}`),
        x.hecho && !x.manual && x.estado_entrega === "entregada" ? h("span", { class: "tarea-ok" }, "Entregada") : null)));
}

function pintarTareas() {
  if (!tareasDatos) return;
  const ahora = new Date();
  const t = tareasDatos.filter(delFiltro);
  const grupos = [
    { k: "pendientes", nombre: "Pendientes", items: t.filter((x) => !x.hecho && new Date(x.fecha) >= ahora), vacio: "Nada pendiente." },
    { k: "vencidas", nombre: "Vencidas", items: t.filter((x) => !x.hecho && new Date(x.fecha) < ahora).reverse(), vacio: "Ninguna vencida." },
    { k: "hechas", nombre: "Hechas y entregadas", items: t.filter((x) => x.hecho).reverse(), vacio: "Todavía no hay nada hecho." },
  ];
  $("tareas-grupos").replaceChildren(...grupos.map((g) => {
    const abierto = pref.leer("tareas." + g.k, g.k === "hechas" ? "0" : "1") === "1";
    const det = h("details", { class: "tareas-grupo grupo-" + g.k, open: abierto },
      h("summary", null, h("span", null, g.nombre), h("span", { class: "contador" + (g.items.length ? " hay" : "") }, g.items.length)));
    det.addEventListener("toggle", () => pref.guardar("tareas." + g.k, det.open ? "1" : "0"));
    const lista = g.k === "hechas" && !verTodasHechas ? g.items.slice(0, MAX_HECHAS) : g.items;
    det.append(lista.length
      ? h("ul", { class: "lista-tareas" }, lista.map(tareaFila))
      : h("p", { class: "vacio" }, modulo ? `${g.vacio.slice(0, -1)} en ${modulo}.` : g.vacio));
    if (g.k === "hechas" && g.items.length > MAX_HECHAS) {
      det.append(h("button", { type: "button", class: "btn-texto", onclick: () => { verTodasHechas = !verTodasHechas; pintarTareas(); } },
        verTodasHechas ? "Ver menos" : `Ver las ${g.items.length}`));
    }
    return det;
  }));
}

// ---------- carteles de exámenes por evaluación ----------

let carteles = [];
let evalSel = evaluacionActual();

// 1.ª de septiembre a diciembre, 2.ª de enero a marzo y 3.ª de abril a agosto.
function evaluacionActual() { const m = new Date().getMonth() + 1; return m >= 9 ? 1 : m <= 3 ? 2 : 3; }

async function cargarCarteles() {
  try { carteles = (await get("api/carteles")).carteles; } catch (err) { carteles = []; }
  pintarCartel();
}

function pintarCartel() {
  $("cartel-evals").replaceChildren(...[1, 2, 3].map((n) => h("button", {
    type: "button", role: "radio", "aria-checked": String(n === evalSel), "aria-label": `${n}.ª evaluación`,
    onclick: () => { evalSel = n; pintarCartel(); },
  }, `${n}.ª`)));
  const info = carteles.find((c) => c.evaluacion === evalSel) || { hay: false };
  const caja = $("cartel-cuerpo");
  if (info.hay) {
    const src = `api/carteles/${evalSel}?v=${info.version}`;
    caja.replaceChildren(
      h("button", { type: "button", class: "cartel-img", onclick: () => ampliarCartel(src), "aria-label": `Ampliar el cartel de la ${evalSel}.ª evaluación` },
        h("img", { src, alt: `Cartel de exámenes de la ${evalSel}.ª evaluación` })),
      h("div", { class: "cartel-pie" },
        h("span", null, "Subido el " + fechaCorta(info.actualizado)),
        h("span", { class: "cartel-acciones" },
          h("button", { type: "button", class: "btn-mini", onclick: () => $("cartel-archivo").click() }, ico("subir", 14), " Cambiar"),
          h("button", { type: "button", class: "btn-mini peligro-texto", onclick: quitarCartel }, ico("papelera", 14), " Quitar"))));
  } else {
    const zona = h("button", { type: "button", class: "zona-subida cartel-zona", onclick: () => $("cartel-archivo").click() },
      ico("subir", 26),
      h("strong", null, `Sube el cartel de la ${evalSel}.ª evaluación`),
      h("span", null, "Elige la imagen, arrástrala aquí o pégala con Ctrl + V"),
      h("small", null, "PNG, JPG o WebP · hasta 10 MB"));
    zona.addEventListener("dragover", (ev) => { ev.preventDefault(); zona.classList.add("sobre"); });
    zona.addEventListener("dragleave", () => zona.classList.remove("sobre"));
    zona.addEventListener("drop", (ev) => { ev.preventDefault(); zona.classList.remove("sobre"); subirCartel(ev.dataTransfer.files[0]); });
    caja.replaceChildren(zona);
  }
}

async function subirCartel(archivo) {
  if (!archivo) return;
  if (!/^image\/(png|jpeg|webp)$/.test(archivo.type)) { toast("Eso no es una imagen PNG, JPG o WebP.", "error"); return; }
  if (archivo.size > 10 * 1024 * 1024) { toast("La imagen pesa más de 10 MB: recórtala o guárdala como JPG.", "error"); return; }
  const n = evalSel;
  const caja = $("cartel-cuerpo");
  caja.classList.add("subiendo");
  caja.setAttribute("aria-busy", "true");
  try {
    const info = await pedir(`api/carteles/${n}`, { method: "POST", headers: { "Content-Type": archivo.type }, body: archivo });
    carteles = [1, 2, 3].map((e) => (e === n ? info : carteles.find((c) => c.evaluacion === e) || { evaluacion: e, hay: false }));
    toast(`Cartel de la ${n}.ª evaluación guardado`, "ok");
  } catch (err) {
    toast("No se pudo subir el cartel: " + textoError(err), "error");
  } finally {
    caja.classList.remove("subiendo");
    caja.removeAttribute("aria-busy");
  }
  pintarCartel();
}

async function quitarCartel() {
  const ok = await confirmar({
    titulo: "Quitar el cartel", boton: "Quitar", peligro: true,
    texto: `Se borrará la imagen de la ${evalSel}.ª evaluación. Puedes volver a subirla cuando quieras.`,
  });
  if (!ok) return;
  try { await post(`api/carteles/${evalSel}/borrar`); } catch (err) { toast(textoError(err), "error"); }
  cargarCarteles();
}

function ampliarCartel(src) {
  modal({
    titulo: `Exámenes · ${evalSel}.ª evaluación`, clase: "cartel-modal",
    cuerpo: h("img", { src, alt: `Cartel de exámenes de la ${evalSel}.ª evaluación`, class: "cartel-grande" }),
    pie: h("a", { class: "btn", href: src, target: "_blank", rel: "noopener" }, "Abrir en otra pestaña"),
  });
}

function pintarExamenes() {
  if (!panelDatos) return;
  const ex = panelDatos.eventos
    .filter((x) => x.tipo === "examen" && x.fecha && diasHasta(x.fecha) >= 0 && delFiltro(x))
    .slice(0, 5);
  const ul = $("proximos-examenes");
  ul.replaceChildren();
  if (!ex.length) { ul.append(h("li", { class: "vacio" }, modulo ? `Sin exámenes de ${modulo} a la vista.` : "Sin exámenes a la vista.")); return; }
  for (const x of ex) {
    const d = new Date(x.fecha);
    ul.append(h("li", null, h("button", { type: "button", class: "examen-fila", style: `--mc:${colorModulo(x.modulo)}`, onclick: () => irADia(x.fecha) },
      h("span", { class: "examen-dia" }, h("b", null, d.getDate()), d.toLocaleDateString("es-ES", { month: "short" }).replace(".", "")),
      h("span", { class: "examen-texto" }, h("span", { class: "examen-titulo" }, x.titulo),
        h("span", { class: "examen-meta" }, `${x.modulo} · ${relativa(x.fecha)}`)))));
  }
}

async function cargarPanel() {
  let datos;
  try { datos = await get("api/panel?dias=60"); }
  catch (err) { toast("No se pudo cargar el calendario: " + textoError(err), "error"); return; }
  panelDatos = datos;
  pintarPanel();
  cargarCalendario();
}

function llenarFormulario() {
  for (const m of [...MODULOS_BASE, "Otros"]) $("m-modulo").append(h("option", { value: m }, m));
}
function dosCifras(n) { return String(n).padStart(2, "0"); }

function salirEdicion() {
  editando = null;
  $("form-manual").reset();
  $("m-hora").disabled = true;
  $("apuntar-titulo").textContent = "Apuntar algo";
  $("m-guardar").textContent = "Apuntar";
  $("m-cancelar").hidden = true;
}

function empezarEdicion(x) {
  editando = x;
  $("m-titulo").value = x.titulo;
  $("m-modulo").value = x.modulo;
  $("m-tipo").value = x.tipo;
  $("m-notas").value = x.notas || "";
  $("m-importante").checked = !!x.importante;
  $("m-fecha").value = "";
  $("m-hora").value = "";
  if (x.fecha) {
    const d = new Date(x.fecha);
    $("m-fecha").value = `${d.getFullYear()}-${dosCifras(d.getMonth() + 1)}-${dosCifras(d.getDate())}`;
    const hora = `${dosCifras(d.getHours())}:${dosCifras(d.getMinutes())}`;
    $("m-hora").value = hora === "23:59" ? "" : hora; // 23:59 es la hora que se pone sola
  }
  $("m-hora").disabled = !$("m-fecha").value;
  pestanaApuntar("una");
  $("apuntar-titulo").textContent = "Editar entrada";
  $("m-guardar").textContent = "Guardar cambios";
  $("m-cancelar").hidden = false;
  $("m-error").textContent = "";
  $("apuntar").open = true;
  $("apuntar").scrollIntoView({ behavior: "smooth", block: "center" });
  $("m-titulo").focus();
}

// ---------- «Pegar lista»: varias entradas de golpe ----------
const TIPOS_LISTA = [["examen", "Examen"], ["entrega", "Entrega"], ["tarea", "Tarea"], ["ejercicio", "Ejercicio de clase"], ["evento", "Evento"], ["apunte", "Apunte"]];
let filasLista = [];

function pestanaApuntar(cual) {
  const lista = cual === "lista";
  $("ap-tab-una").setAttribute("aria-selected", String(!lista));
  $("ap-tab-lista").setAttribute("aria-selected", String(lista));
  $("ap-una").hidden = lista;
  $("ap-lista").hidden = !lista;
  if (lista) { salirEdicion(); $("l-texto").focus(); }
}

async function revisarLista() {
  $("l-error").textContent = "";
  const texto = $("l-texto").value;
  if (!texto.trim()) { $("l-error").textContent = "Pega al menos una línea."; return; }
  $("l-revisar").disabled = true;
  try {
    const r = await post("api/manual/interpretar", { texto });
    filasLista = r.filas.map((f) => ({ ...f, incluir: true }));
    pintarPrevia();
  } catch (err) { $("l-error").textContent = textoError(err); }
  finally { $("l-revisar").disabled = false; }
}

function pintarPrevia() {
  const cont = $("l-previa");
  cont.replaceChildren();
  if (!filasLista.length) return;
  const sel = (opciones, valor, cambio, etiqueta) => {
    const s = h("select", { "aria-label": etiqueta, onchange: (e) => cambio(e.target.value) },
      ...opciones.map(([v, t]) => h("option", { value: v, selected: v === valor }, t)));
    return s;
  };
  const filas = filasLista.map((f, i) => {
    const fila = h("li", { class: "l-fila" + (f.incluir ? "" : " fuera") + (f.avisos.length ? " con-aviso" : ""), style: `--mc:${colorModulo(f.modulo)}` });
    const pintarFila = () => { fila.className = "l-fila" + (f.incluir ? "" : " fuera") + (f.avisos.length ? " con-aviso" : ""); fila.style.setProperty("--mc", colorModulo(f.modulo)); actualizarBoton(); };
    const hora = h("input", { type: "time", value: f.hora || "", disabled: !f.fecha, "aria-label": "Hora", oninput: (e) => { f.hora = e.target.value || null; } });
    fila.append(
      h("label", { class: "l-incluir", title: "Incluir esta línea" },
        h("input", { type: "checkbox", checked: f.incluir, "aria-label": `Incluir «${f.linea}»`, onchange: (e) => { f.incluir = e.target.checked; pintarFila(); } })),
      h("div", { class: "l-campos" },
        h("input", { type: "text", class: "l-titulo", value: f.titulo, maxlength: 200, "aria-label": "Título", oninput: (e) => { f.titulo = e.target.value; } }),
        sel([...MODULOS_BASE, "Otros"].map((m) => [m, m]), f.modulo, (v) => { f.modulo = v; pintarFila(); }, "Módulo"),
        sel(TIPOS_LISTA, f.tipo, (v) => { f.tipo = v; }, "Tipo"),
        h("input", { type: "date", value: f.fecha || "", "aria-label": "Fecha", oninput: (e) => { f.fecha = e.target.value || null; hora.disabled = !f.fecha; if (!f.fecha) { hora.value = ""; f.hora = null; } } }),
        hora),
      h("p", { class: "l-original" }, "«", f.linea, "»",
        ...f.avisos.map((a) => h("span", { class: "l-aviso" }, a))));
    return fila;
  });
  const boton = h("button", { type: "button", class: "btn primario", id: "l-guardar", onclick: guardarLista });
  const actualizarBoton = () => {
    const n = filasLista.filter((f) => f.incluir).length;
    boton.textContent = n === 1 ? "Guardar 1 entrada" : `Guardar ${n} entradas`;
    boton.disabled = n === 0;
  };
  actualizarBoton();
  const avisos = filasLista.filter((f) => f.avisos.length).length;
  cont.append(
    h("p", { class: "resumen" }, avisos
      ? `Revisa las ${avisos === 1 ? "línea marcada" : avisos + " líneas marcadas"} antes de guardar. Puedes cambiar cualquier campo.`
      : "Así se van a apuntar. Puedes cambiar cualquier campo antes de guardar."),
    h("ol", { class: "l-filas" }, ...filas),
    h("div", { class: "ap-acciones" }, h("button", { type: "button", class: "btn", onclick: () => { filasLista = []; pintarPrevia(); $("l-texto").focus(); } }, "Volver a editar"), boton));
}

async function guardarLista() {
  $("l-error").textContent = "";
  const elegidas = filasLista.filter((f) => f.incluir);
  if (!elegidas.length) return;
  const entradas = elegidas.map((f) => ({
    titulo: f.titulo, modulo: f.modulo, tipo: f.tipo,
    fecha: f.fecha ? f.fecha + (f.hora ? "T" + f.hora : "") : null, notas: "",
  }));
  $("l-guardar").disabled = true;
  try {
    await post("api/manual/lote", { entradas });
    toast(entradas.length === 1 ? "Apuntada 1 entrada" : `Apuntadas ${entradas.length} entradas`, "ok");
    const primera = elegidas.map((f) => f.fecha).filter(Boolean).sort()[0];
    filasLista = [];
    pintarPrevia();
    $("l-texto").value = "";
    await cargarPanel(false);
    if (primera) irADia(primera + "T12:00");
  } catch (err) {
    $("l-error").textContent = textoError(err);
    $("l-guardar").disabled = false;
  }
}

// Vistas sin terminar: la sección lo dice en vez de quedarse vacía o llevar a otra parte.
// La usan los módulos (EstudioApp.enConstruccion) mientras no tengan su contenido.
function enConstruccion(seccion, texto) {
  let aviso = seccion.querySelector(":scope > .en-construccion");
  if (!aviso) {
    aviso = h("div", { class: "vacio-grande en-construccion" }, h("p", null, h("strong", null, "En construcción")), h("p", null, texto));
    seccion.prepend(aviso);
  }
  aviso.hidden = false;
  return aviso;
}

// ======================================================================
// EstudioApp: lo único que ven los módulos (contrato en rediseno_css/CONTRATO_MODULOS.md)
// ======================================================================

let recienTemp = null;
const calendarioPublico = Object.freeze({
  /** Salta al mes y al día de `iso` y lo enseña. */
  irADia,
  /** Vuelve a pedir el panel y el mes. */
  recargar: () => cargarPanel(),
  /** La celda de ese día («aaaa-mm-dd») parpadea una vez en el próximo pintado del mes. */
  marcarRecien(clave) {
    diaRecien = clave;
    clearTimeout(recienTemp);
    recienTemp = setTimeout(() => { diaRecien = null; }, 1500);
  },
  /** Abre «Apuntar algo › Pegar lista» con ese texto y su vista previa. */
  abrirPegarLista(texto) {
    $("apuntar").open = true;
    pestanaApuntar("lista");
    $("l-texto").value = String(texto || "").trim();
    revisarLista();
    $("apuntar").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  },
  /** Vuelve a pintar el mes (por ejemplo, cuando cambia un filtro propio del módulo). */
  repintar() { pintarMes(); pintarDia(); },
  /** Asignatura elegida en las pastillas («» = todas). */
  get modulo() { return modulo; },
  /** Clave «aaaa-mm-dd» de un Date. */
  claveDia,
});

window.EstudioApp = Object.freeze({
  version: 1,
  // registro
  registrarVista, exponer, usar, on, emitir,
  alIniciar(fn) { AL_INICIAR.push(fn); },
  /** Copia de la ruta actual ({vista, sub, id, curso, ej...}) y la vista visible. */
  get ruta() { return { ...(E.ruta || {}) }; },
  get vista() { return E.vista; },
  navegar(hash) { if (location.hash === hash) aplicarRuta(); else location.hash = hash; },
  // red: URLs relativas («api/...»), errores con .status y mensaje del servidor
  api: Object.freeze({ get, post, pedir }),
  textoError,
  // DOM e interfaz
  $, h, ico, botonIcono, md, bloqueCodigo, copiarTexto,
  toast, modal, confirmar, preguntar, abrirMenu, cerrarMenu, enConstruccion,
  pref,
  // fechas, textos y asignaturas
  aFecha, fecha, fechaRel, fechaCorta, relativa, diasHasta, inicioDia, euros, recorta,
  colorModulo, MODULOS: Object.freeze([...MODULOS_BASE]), NOMBRES_MODULO: Object.freeze({ ...NOMBRES_MODULO }), TIPOS: Object.freeze({ ...TIPOS }),
  // piezas de otras vistas que se reutilizan tal cual
  tareaFila,
  abrirAjustes,
  calendario: calendarioPublico,
});

// ======================================================================
// Arranque
// ======================================================================

function iniciar() {
  aplicarTema();
  $("btn-ajustes").append(ico("ajustes", 20));
  llenarFormulario();

  $("btn-ajustes").addEventListener("click", abrirAjustes);
  window.addEventListener("hashchange", aplicarRuta);

  $("mes-anterior").append(ico("atras", 18));
  $("mes-siguiente").append(ico("derecha", 18));
  $("mes-anterior").addEventListener("click", () => moverMes(-1));
  $("mes-siguiente").addEventListener("click", () => moverMes(1));
  $("mes-hoy").addEventListener("click", () => { mes = new Date(); moverMes(0); });
  $("cartel-archivo").addEventListener("change", () => { subirCartel($("cartel-archivo").files[0]); $("cartel-archivo").value = ""; });
  // Una captura del cartel se puede pegar con Ctrl + V estando en el Calendario.
  document.addEventListener("paste", (ev) => {
    if (E.vista !== "calendario" || ev.target.closest("input, textarea, [contenteditable]")) return;
    const img = [...(ev.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
    if (img) { ev.preventDefault(); subirCartel(img); }
  });
  $("m-fecha").addEventListener("input", () => {
    $("m-hora").disabled = !$("m-fecha").value;
    if (!$("m-fecha").value) $("m-hora").value = "";
  });
  $("m-cancelar").addEventListener("click", salirEdicion);
  $("ap-tab-una").addEventListener("click", () => pestanaApuntar("una"));
  $("ap-tab-lista").addEventListener("click", () => pestanaApuntar("lista"));
  $("l-revisar").addEventListener("click", revisarLista);
  $("l-texto").addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); revisarLista(); } });
  $("form-manual").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("m-error").textContent = "";
    const dia = $("m-fecha").value;
    const cuerpo = {
      titulo: $("m-titulo").value, modulo: $("m-modulo").value, tipo: $("m-tipo").value,
      fecha: dia ? (dia + ($("m-hora").value ? "T" + $("m-hora").value : "")) : null,
      notas: $("m-notas").value, importante: $("m-importante").checked,
    };
    try {
      await post(editando ? "api/manual/" + editando.id : "api/manual", cuerpo);
      salirEdicion();
      cargarPanel(false);
    } catch (err) { $("m-error").textContent = textoError(err); }
  });
  $("form").addEventListener("submit", (e) => { e.preventDefault(); buscar(); });
  $("q").addEventListener("input", () => { clearTimeout(temporizador); temporizador = setTimeout(buscar, 250); });
  $("actualizar").addEventListener("click", async () => {
    $("actualizar").disabled = true;
    try { await fetch("api/actualizar", { method: "POST" }); } catch (err) { /* se refleja en el estado */ }
    const vigilar = async () => {
      const e = await cargarEstado();
      if (e && e.indexando) setTimeout(vigilar, 2000);
      else { buscar(); if (E.vista === "buscar") cargarBiblioteca(); cargarPanel(false); }
    };
    setTimeout(vigilar, 800);
  });

  cargarEstado();
  setInterval(cargarEstado, 30000);
  for (const fn of AL_INICIAR) {
    try { fn(); } catch (e) { console.error("[EstudioApp] fallo al iniciar un módulo", e); }
  }
  aplicarRuta();
}

// Los módulos (hoy.js, calendario_rapido.js, notas.js, retos.js) se cargan con «defer» después de
// este archivo: se arranca en DOMContentLoaded, cuando ya se han registrado todos. (Con «defer»,
// readyState ya vale «interactive» aquí, así que solo se arranca directo si la página está completa.)
if (document.readyState === "complete") iniciar();
else document.addEventListener("DOMContentLoaded", iniciar);
