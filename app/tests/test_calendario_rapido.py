"""Calendario rápido: lo que usa la barra (interpretar, lote, borrar) y el JS del módulo con un DOM de mentira."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

try:
    from test_observabilidad import ApiBase
except ImportError:  # si se descubre como paquete
    from tests.test_observabilidad import ApiBase

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node") or r"node"


class PruebaApiBarra(ApiBase):
    def test_interpretar_sin_fecha_no_da_fila_valida(self):
        st, r, _ = self.pedir("POST", "/api/manual/interpretar", {"texto": "examen SGE sin dia"})
        self.assertEqual(st, 200)
        self.assertTrue(not r["filas"] or not r["filas"][0].get("fecha"), r)

    def test_interpretar_vacio_es_error(self):
        self.assertEqual(self.pedir("POST", "/api/manual/interpretar", {"texto": "   "})[0], 400)

    def test_deshacer_borra_de_verdad_y_es_idempotente(self):
        entrada = {"titulo": "Examen SGE", "modulo": "SGE", "tipo": "examen", "fecha": self.fecha(4) + "T09:00", "notas": ""}
        st, r, _ = self.pedir("POST", "/api/manual/lote", {"entradas": [entrada]})
        self.assertEqual(st, 201)
        ids = r["ids"]
        self.assertEqual(len(ids), 1)
        self.assertIn("Examen SGE", {e["titulo"] for e in self.panel_manuales().values()})
        self.assertEqual(self.pedir("POST", f"/api/manual/{ids[0]}/borrar")[0], 200)
        self.assertNotIn("Examen SGE", {e["titulo"] for e in self.panel_manuales().values()})
        self.assertEqual(self.pedir("POST", f"/api/manual/{ids[0]}/borrar")[0], 404)


HARNESS = r"""
const fs = require('fs'); const vm = require('vm'); const assert = require('assert/strict');
class El {
  constructor(tag, props, hijos) {
    this.tag = tag; this.attrs = {}; this.dataset = {}; this.hijos = []; this.oyentes = {}; this.hidden = false;
    this.disabled = false; this.value = ''; this.padre = null; this.foco = 0;
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null) continue;
      if (k.startsWith('data-')) this.dataset[k.slice(5)] = v;
      if (k === 'class') this.className = v;
      this.attrs[k] = v;
    }
    this.append(...(hijos || []));
  }
  get isConnected() { let e = this; while (e.padre) e = e.padre; return e.raiz === true; }
  get textContent() { return this.hijos.map(x => typeof x === 'string' ? x : x.textContent).join(''); }
  set textContent(t) { this.hijos = [String(t)]; }
  append(...xs) { for (const x of xs.flat(Infinity)) { if (x == null || x === false) continue; if (x instanceof El) { x.padre = this; this.hijos.push(x); } else this.hijos.push(String(x)); } }
  prepend(x) { x.padre = this; this.hijos.unshift(x); }
  after(x) { const i = this.padre.hijos.indexOf(this); x.padre = this.padre; this.padre.hijos.splice(i + 1, 0, x); }
  replaceChildren(...xs) { this.hijos = []; this.append(...xs); }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'hidden') this.hidden = true; }
  getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; }
  addEventListener(n, f) { (this.oyentes[n] ||= []).push(f); }
  removeEventListener(n, f) { this.oyentes[n] = (this.oyentes[n] || []).filter(g => g !== f); }
  focus() { this.foco++; }
  todos(pred, out = []) { for (const x of this.hijos) if (x instanceof El) { if (pred(x)) out.push(x); x.todos(pred, out); } return out; }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel) {
    const ps = sel.split(',').map(s => s.trim());
    return this.todos(e => ps.some(s => {
      if (s.startsWith('.')) return (e.className || '').split(' ').includes(s.slice(1));
      if (s.startsWith('#')) return e.attrs.id === s.slice(1);
      const m = s.match(/^\[([\w-]+)="(.*)"\]$/); if (m) return e.attrs[m[1]] === m[2];
      return e.tag === s;
    }));
  }
  closest(sel) { const ps = sel.split(',').map(s => s.trim().slice(1)); for (let e = this; e; e = e.padre) if (ps.includes(e.attrs.id)) return e; return null; }
}
const h = (tag, props, ...hijos) => new El(tag, props, hijos);
const raiz = h('div'); raiz.raiz = true;
const byId = {};
const mk = (tag, id, props = {}, hijos = []) => { const e = h(tag, { id, ...props }, ...hijos); byId[id] = e; raiz.append(e); return e; };
mk('form', 'cal-rapida', { hidden: true }); mk('input', 'cr-texto'); mk('button', 'cr-ayuda', { 'aria-expanded': 'false' });
const ej = h('button', { class: 'cr-ejemplo' }, 'lunes 14 teoría PSP');
mk('div', 'cr-ejemplos', {}, [ej]); byId['cr-ejemplos'].hidden = true;
mk('button', 'cr-anadir'); byId['cr-anadir'].disabled = true;
mk('div', 'cr-previa', { 'data-estado': 'vacio' });
mk('span', 'ley-retos'); byId['ley-retos'].hidden = true; mk('div', 'dia-reto'); byId['dia-reto'].hidden = true;
byId['cal-rapida'].querySelectorAll = (s) => s === '.cr-ejemplo' ? [ej] : [];
const docOy = {}; 
const document = { addEventListener(n, f) { (docOy[n] ||= []).push(f); }, removeEventListener(n, f) { docOy[n] = (docOy[n] || []).filter(g => g !== f); } };
const evs = {}; const on = (n, f) => { (evs[n] ||= []).push(f); return () => { evs[n] = evs[n].filter(g => g !== f); }; };
const emitir = async (n, d) => { for (const f of [...(evs[n] || [])]) await f(d); };
const servicios = {}; const llamadas = []; const toasts = []; const prefs = {};
let respuestaInterpretar = { filas: [] }; let lotes = []; let borrados = []; let cal = {recargas: 0, recien: [], ir: [], pegar: [], repintar: 0, modulo: ''};
const api = { async post(url, cuerpo) {
  llamadas.push(url);
  if (url === 'api/manual/interpretar') return respuestaInterpretar;
  if (url === 'api/manual/lote') { lotes.push(cuerpo); return { ids: [7] }; }
  if (/borrar$/.test(url)) { borrados.push(url); return { ok: true }; }
  throw new Error('url inesperada ' + url); } };
const A = { $: (id) => byId[id], h, api, toast: (...a) => toasts.push(a), textoError: (e) => e.message, colorModulo: () => '#fff',
  pref: { leer: (k, d) => k in prefs ? prefs[k] : d, guardar: (k, v) => { prefs[k] = v; } },
  usar: (n) => servicios[n] || null, on, emitir, alIniciar: (f) => { A.arranque = f; },
  calendario: { get modulo() { return cal.modulo; }, claveDia: (d) => d.toISOString().slice(0, 10), irADia: (x) => cal.ir.push(x),
    marcarRecien: (x) => cal.recien.push(x), recargar: async () => { cal.recargas++; }, repintar: () => { cal.repintar++; }, abrirPegarLista: (t) => cal.pegar.push(t) } };
const ctx = { window: { EstudioApp: A, addEventListener() {} }, document, Date, Map, Promise, Object, String, Array, setTimeout, clearTimeout, Date };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('web/calendario_rapido.js', 'utf8'), ctx);
const esperar = (ms = 0) => new Promise(r => setTimeout(r, ms));
const previa = () => byId['cr-previa'].dataset.estado;
(async () => {
  A.arranque();
  assert.equal(byId['cal-rapida'].hidden, false);
  // vacío: no se puede añadir
  assert.equal(previa(), 'vacio');
  // error: sin fecha
  byId['cr-texto'].value = 'hola'; for (const f of byId['cr-texto'].oyentes.input) f();
  await esperar(400);
  assert.equal(previa(), 'error'); assert.equal(byId['cr-anadir'].disabled, true);
  await byId['cal-rapida'].oyentes.submit[0]({ preventDefault() {} });
  assert.equal(lotes.length, 0, 'en error no se guarda');
  // aviso: se puede guardar
  respuestaInterpretar = { filas: [{ titulo: 'Examen SGE', modulo: 'SGE', tipo: 'examen', fecha: '2026-11-17', hora: null, avisos: ['Ya tienes algo igual'] }] };
  byId['cr-texto'].value = '17 noviembre examen SGE'; for (const f of byId['cr-texto'].oyentes.input) f();
  await esperar(400);
  assert.equal(previa(), 'aviso'); assert.equal(byId['cr-anadir'].disabled, false);
  assert.match(byId['cr-previa'].textContent, /Examen SGE · martes, 17 de noviembre de 2026/);
  cal.modulo = 'PSP';
  await byId['cal-rapida'].oyentes.submit[0]({ preventDefault() {} });
  assert.equal(lotes.length, 1); assert.equal(lotes[0].entradas[0].fecha, '2026-11-17');
  assert.equal(byId['cr-texto'].value, ''); assert.equal(previa(), 'vacio');
  assert.equal(cal.recargas, 1); assert.deepEqual(cal.ir, ['2026-11-17T12:00']); assert.equal(cal.recien.length, 1);
  const t = toasts[0]; assert.match(t[0], /Añadido: Examen SGE/); assert.match(t[0], /oculto por el filtro PSP/);
  await t[3].alPulsar(); assert.deepEqual(borrados, ['api/manual/7/borrar']); assert.equal(cal.recargas, 2);
  // Revisión v3: Intro justo después de escribir (botón aún desactivado) también añade
  respuestaInterpretar = { filas: [{ titulo: 'Examen PSP', modulo: 'PSP', tipo: 'examen', fecha: '2026-12-14', hora: null, avisos: [] }] };
  byId['cr-texto'].value = 'lunes 14 examen PSP'; for (const f of byId['cr-texto'].oyentes.input) f();
  byId['cr-anadir'].disabled = true;
  let intro = false;
  for (const f of byId['cr-texto'].oyentes.keydown) await f({ key: 'Enter', preventDefault() { intro = true; } });
  await esperar(10);
  assert.ok(intro); assert.equal(lotes.length, 2, 'Intro con el botón desactivado guarda');
  assert.equal(lotes[1].entradas[0].fecha, '2026-12-14');
  // pegar varias líneas
  let prevenido = false;
  byId['cr-texto'].oyentes.paste[0]({ clipboardData: { getData: () => 'a\nb' }, preventDefault() { prevenido = true; } });
  assert.ok(prevenido); assert.deepEqual(cal.pegar, ['a\nb']);
  // ayuda: Escape cierra y devuelve el foco
  byId['cr-ayuda'].oyentes.click[0](); assert.equal(byId['cr-ejemplos'].hidden, false); assert.equal(ej.foco, 1);
  docOy.keydown[0]({ key: 'Escape', preventDefault() {} });
  assert.equal(byId['cr-ejemplos'].hidden, true); assert.equal(byId['cr-ayuda'].foco, 1);
  assert.equal(byId['cr-ayuda'].attrs['aria-expanded'], 'false');
  // sin servicio de retos: ni chip ni leyenda ni marcas
  const chips = h('div'); raiz.append(chips);
  await emitir('calendario:chips', { caja: chips });
  assert.equal(chips.hijos.length, 0);
  // con servicio de retos
  let pedidos = 0;
  servicios.retos = { async marcasMes(d, hasta) { pedidos++; assert.equal(d, '2026-12-01'); assert.equal(hasta, '2026-12-31'); return new Map([['2026-12-02', 'hecho'], ['2026-12-03', 'raro']]); } };
  await emitir('servicio', { nombre: 'retos' });
  assert.equal(chips.hijos.length, 1); assert.equal(chips.hijos[0].attrs['aria-pressed'], 'true');
  assert.equal(cal.repintar, 1);
  await emitir('calendario:chips', { caja: chips }); assert.equal(chips.hijos.length, 1, 'chip no duplicado');
  const celda = (n) => { const c = h('button', { 'aria-label': n + ' de diciembre', 'data-dia': '2026-12-0' + n }, h('span', { class: 'cal-num' }, n)); raiz.append(c); return c; };
  const c2 = celda(2), c3 = celda(3);
  await emitir('calendario:mes', { caja: h('div'), mes: new Date(2026, 11, 1), celdas: new Map([['2026-12-02', c2], ['2026-12-03', c3]]) });
  assert.equal(c2.querySelectorAll('.cal-reto').length, 1);
  assert.equal(c2.getAttribute('aria-label'), '2 de diciembre, reto hecho');
  assert.equal(c3.querySelectorAll('.cal-reto').length, 0, 'estado desconocido ignorado');
  assert.equal(byId['ley-retos'].hidden, false);
  await emitir('calendario:dia', { clave: '2026-12-02', fecha: new Date(2026, 11, 2) });
  assert.equal(byId['dia-reto'].hidden, false); assert.match(byId['dia-reto'].textContent, /Reto del día: hecho/);
  await emitir('calendario:dia', { clave: '2026-12-05', fecha: new Date(2026, 11, 5) });
  assert.equal(byId['dia-reto'].hidden, true); assert.equal(pedidos, 1, 'caché del mes');
  // interruptor apagado
  chips.hijos[0].oyentes.click[0](); assert.equal(chips.hijos[0].attrs['aria-pressed'], 'false'); assert.equal(prefs.calRetos, '0');
  const c2b = celda(2);
  await emitir('calendario:mes', { caja: h('div'), mes: new Date(2026, 11, 1), celdas: new Map([['2026-12-02', c2b]]) });
  assert.equal(c2b.querySelectorAll('.cal-reto').length, 0); assert.equal(byId['ley-retos'].hidden, true);
  await emitir('calendario:dia', { clave: '2026-12-02', fecha: new Date(2026, 11, 2) });
  assert.equal(byId['dia-reto'].hidden, true);
  // salir del calendario cierra la ayuda y suelta el temporizador
  byId['cr-ayuda'].oyentes.click[0](); await emitir('ruta', { vista: 'hoy' });
  assert.equal(byId['cr-ejemplos'].hidden, true);
  console.log('OK');
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(os.path.exists(NODE), "Node no está instalado")
class PruebaModuloJs(unittest.TestCase):
    def test_sintaxis(self):
        r = subprocess.run([NODE, "--check", os.path.join(RAIZ, "web", "calendario_rapido.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_comportamiento_con_dom_falso(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "arnes.cjs")
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(HARNESS)
            r = subprocess.run([NODE, ruta], capture_output=True, text=True, cwd=RAIZ, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("OK", r.stdout)


if __name__ == "__main__":
    unittest.main()
