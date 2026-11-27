"use strict";
/* Interfaz web del programa de mecanismos. El cálculo lo hace el MISMO motor Python (Pyodide). */
const PYO = new URLSearchParams(location.search).get("pyo") || "https://cdn.jsdelivr.net/pyodide/v0.27.2/full/";
const PYFILES = ["mecanismos","cinematica","movilidad","verificacion","reporte_pdf","proyecto","biblioteca","centros","pasos","barrido","animacion","trenes","webapi"];
const $ = (s, r = document) => r.querySelector(s);
const el = (h) => { const t = document.createElement("template"); t.innerHTML = h.trim(); return t.content.firstChild; };
const esc = (s) => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
let py = null, llamarPy = null;
const BR = { info: null, res: null, sub: "ani", frames: [], k: 0, timer: null };
const TR = { d: null, sub: "dia", vista: "Isométrica", frames: [], k: 0, timer: null };
const ST = { tab: "cons", paso: 1, enlace: 1, est: null, png: null, cin: null, res: null, sub: "res" };

function carga(on, t) { $("#cargando").classList.toggle("on", on); if (t) $("#cargTxt").textContent = t; }
const tick = () => new Promise(r => setTimeout(r, 30));
async function api(nombre, args = {}) {
  const r = JSON.parse(llamarPy(nombre, JSON.stringify(args)));
  if (r.error) { console.error(r.traza); alert("Error interno: " + r.error); throw new Error(r.error); }
  return r;
}
async function apiL(nombre, args, txt = "Calculando…") { carga(true, txt); await tick(); try { return await api(nombre, args); } finally { carga(false); } }

async function iniciar() {
  carga(true, "Cargando el motor de cálculo (la primera vez tarda ~20 s)…");
  const s = document.createElement("script"); s.src = PYO + "pyodide.js"; document.head.appendChild(s);
  await new Promise((ok, no) => { s.onload = ok; s.onerror = () => no(new Error("No se pudo cargar Pyodide")); });
  py = await loadPyodide({ indexURL: PYO });
  await py.loadPackage(["numpy", "matplotlib"]);
  py.runPython("import sys; sys.path.insert(0,'/home/pyodide/py')");
  py.FS.mkdirTree("/home/pyodide/py");
  for (const f of PYFILES) {
    const t = await (await fetch("py/" + f + ".py")).text();
    py.FS.writeFile("/home/pyodide/py/" + f + ".py", t);
  }
  py.runPython("import webapi");
  llamarPy = py.runPython("webapi.llamar");
  await refrescar();
  carga(false);
  render();
  window.__listo = true;
}

async function refrescar() { ST.est = await api("estado"); }

/* ---------------- encabezado ---------------- */
document.querySelectorAll("nav.tabs button").forEach(b => b.onclick = async () => { ST.tab = b.dataset.t; if (ST.tab === "ana") await cargarAnalisis(); if (ST.tab === "bar") await cargarBarrido(); if (ST.tab === "tre" && !TR.d) TR.d = await api("tren_estado"); render(); });
$("#bNuevo").onclick = async () => { if (!confirm("¿Empezar un mecanismo nuevo? Se pierde lo no guardado.")) return; await api("nuevo"); ST.paso = 1; ST.enlace = 1; ST.png = null; ST.res = null; ST.cin = null; ST.tab = "cons"; await refrescar(); render(); };
$("#bEj").onclick = async () => {
  const l = (await api("ejemplos")).lista;
  const d = el(`<div class="card"><h2>Ejemplos</h2><div class="list">${l.map(e => `<button data-k="${e.clave}" style="text-align:left"><b>${esc(e.nombre)}</b><br><span class="mut">${esc(e.descripcion)}</span></button>`).join("")}</div><button id="cx">Cancelar</button></div>`);
  $("#app").replaceChildren(d); $("#cx").onclick = render;
  d.querySelectorAll("[data-k]").forEach(b => b.onclick = async () => {
    await apiL("cargar_ejemplo", { clave: b.dataset.k }, "Cargando ejemplo…");
    await refrescar(); ST.png = (await api("dibujo", { final: true })).png; ST.res = null; ST.paso = 7; ST.tab = "cons"; render();
  });
};
$("#bAbrir").onclick = () => $("#fileIn").click();
$("#fileIn").onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return; const texto = await f.text(); e.target.value = "";
  const r = await api("abrir_proyecto", { texto }); if (!r.ok) return alert(r.msg);
  await refrescar(); ST.res = null; ST.cin = null; ST.paso = r.paso; ST.enlace = r.enlace;
  ST.png = (await api("dibujo", { final: r.paso === 6 })).png; ST.tab = "cons"; render();
};
$("#bGuardar").onclick = async () => {
  const r = await api("guardar_proyecto"); if (!r.ok) return alert(r.msg);
  descargar(new Blob([r.texto], { type: "application/json" }), "mecanismo.json");
};
function descargar(blob, nombre) { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = nombre; document.body.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500); }
function b64blob(b64, tipo) { const bin = atob(b64), u = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i); return new Blob([u], { type: tipo }); }
$("#zx").onclick = () => $("#zoom").classList.remove("on");
function imagen(png, id) { return `<div class="img"><img ${id ? `id="${id}"` : ""} src="data:image/png;base64,${png}" onclick="zoom(this.src)"></div>`; }
window.zoom = (src) => { $("#zimg").src = src; $("#zoom").classList.add("on"); };
function setImg(png) { ST.png = png; const i = $("#im"); if (i) i.innerHTML = `<img src="data:image/png;base64,${png}" onclick="zoom(this.src)">`; }
function msg(t, cls) { const m = $("#msg"); if (m) { m.textContent = t || ""; m.className = "msg " + (cls || ""); } }

/* ---------------- generadores de formulario ---------------- */
function optsPts(sel, vacio) { return (vacio ? `<option value="">${vacio}</option>` : `<option value="">— elegir —</option>`) + ST.est.puntos.map(p => `<option ${p.n === sel ? "selected" : ""}>${esc(p.n)}</option>`).join(""); }
function F(id, label, html) { return `<div class="f" id="f_${id}"><label>${label}</label>${html}</div>`; }
const fSel = (id, l, vac) => F(id, l, `<select id="${id}">${optsPts("", vac)}</select>`);
const fNum = (id, l, ph = "") => F(id, l, `<input id="${id}" inputmode="decimal" placeholder="${ph}" autocomplete="off">`);
const fTxt = (id, l, ph = "") => F(id, l, `<input id="${id}" placeholder="${ph}" autocomplete="off" autocapitalize="characters">`);
const fEnum = (id, l, ops) => F(id, l, `<select id="${id}">${ops.map((o, i) => `<option value="${i}">${esc(o)}</option>`).join("")}</select>`);
const fMulti = (id, l, excl = []) => F(id, l, `<div class="chk" id="${id}">${ST.est.puntos.filter(p => !excl.includes(p.n)).map(p => `<label><input type="checkbox" value="${esc(p.n)}">${esc(p.n)}</label>`).join("")}</div>`);
function leer(ids) {
  const o = {};
  for (const id of ids) {
    const e = document.getElementById(id); if (!e) continue;
    if (e.classList.contains("chk")) o[id] = [...e.querySelectorAll("input:checked")].map(i => i.value);
    else if (e.type === "checkbox") o[id] = e.checked ? 1 : 0;
    else o[id] = e.value;
  }
  return o;
}
function mostrar(id, on) { const e = document.getElementById("f_" + id); if (e) e.style.display = on ? "" : "none"; }
function deb(fn, ms = 250) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

/* ---------------- CONSTRUIR ---------------- */
const PASOS = ["Unidades", "Eslabones", "Tipos", "Puntos", "Eslabones", "Collarines", "Listo"];
function render() {
  const app = $("#app");
  document.querySelectorAll("nav.tabs button").forEach(b => b.classList.toggle("on", b.dataset.t === ST.tab));
  if (!ST.est) return;
  if (ST.tab === "ana") return renderAnalisis();
  if (ST.tab === "bar") return renderBarrido();
  if (ST.tab === "tre") return renderTrenes();
  app.className = (ST.paso >= 4 && ST.paso <= 6) ? "dos" : "";
  const p = ST.paso;
  if (p === 1) return pUnidad(); if (p === 2) return pCantidad(); if (p === 3) return pTipos();
  if (p === 4) return pPuntos(); if (p === 5) return pEnlaces(); if (p === 6) return pCollarines(); return pFinal();
}
function cabecera(t, sub) { return `<h2>Paso ${ST.paso} de 6 · ${t}</h2><div class="mut">${sub || ""}</div>`; }
function nav(atras, sig, sigTxt = "Siguiente →") {
  return `<div class="row">${atras ? `<button id="bAt">← Atrás</button>` : ""}<button class="p" id="bSig" style="margin-left:auto">${sigTxt}</button></div>`;
}
function pUnidad() {
  $("#app").replaceChildren(el(`<div class="card">${cabecera("Unidades", "¿En qué unidad de longitud trabajas?")}
  <div class="row"><div class="f">${`<select id="unit">${ST.est.units.map(u => `<option value="${esc(u[1])}" ${u[1] === ST.est.unit ? "selected" : ""}>${esc(u[0])}</option>`).join("")}</select>`}</div></div>${nav(false)}</div>`));
  $("#bSig").onclick = async () => { await api("fijar_unidad", { unit: $("#unit").value }); ST.paso = 2; await refrescar(); render(); };
}
function pCantidad() {
  $("#app").replaceChildren(el(`<div class="card">${cabecera("Cantidad de eslabones", "Incluye la bancada (eslabón 1).")}
  <div class="row"><div class="f"><input id="n" inputmode="numeric" value="${ST.est.n_links || ""}"></div></div><div class="msg mal" id="msg"></div>${nav(true)}</div>`));
  $("#bAt").onclick = () => { ST.paso = 1; render(); };
  $("#bSig").onclick = async () => { const r = await api("fijar_cantidad", { n: $("#n").value }); if (!r.ok) return msg(r.msg, "mal"); ST.paso = 3; await refrescar(); render(); };
}
function pTipos() {
  const n = ST.est.n_links;
  const rows = Array.from({ length: n }, (_, i) => `<div class="f" style="flex-basis:100%"><label>Eslabón ${i + 1}</label><select data-i="${i}"><option value="">— tipo —</option>${ST.est.tipos.map(t => `<option value="${t[0]}" ${ST.est.link_types[i] === t[0] ? "selected" : ""}>${esc(t[1])}</option>`).join("")}</select><span class="mut" data-d="${i}"></span></div>`).join("");
  $("#app").replaceChildren(el(`<div class="card">${cabecera("Tipo de cada eslabón")}<div class="row">${rows}</div><div class="msg mal" id="msg"></div>${nav(true)}</div>`));
  document.querySelectorAll("select[data-i]").forEach(s => { const f = () => { const t = ST.est.tipos.find(x => x[0] === s.value); document.querySelector(`[data-d="${s.dataset.i}"]`).textContent = t ? t[2] : ""; }; s.onchange = f; f(); });
  $("#bAt").onclick = () => { ST.paso = 2; render(); };
  $("#bSig").onclick = async () => {
    const tipos = [...document.querySelectorAll("select[data-i]")].map(s => s.value);
    const r = await api("fijar_tipos", { tipos }); if (!r.ok) return msg(r.msg, "mal");
    ST.paso = 4; await refrescar(); render();
  };
}

/* ---- puntos ---- */
let SIG = "A", PICK = 0;
async function pPuntos() {
  const e = ST.est, primero = e.puntos.length === 0;
  const sop = e.soportes.map(s => `<option>${esc(s[0])}</option>`).join("");
  const form = primero ? `
    <div class="row">${fTxt("nombre", "Nombre del primer punto (fijo, en 0,0)", "A")}${F("apoyo", "Tipo de apoyo", `<select id="apoyo">${sop}</select>`)}</div>
    <div class="msg" id="msg"></div><div class="row"><button class="p" id="bPrimero">Colocar punto</button></div>` : `
    <div class="row">${fTxt("name", "Nombre del punto", SIG)}${fEnum("method", "¿Cómo se ubica?", ["Dirección y distancia / coordenadas", "Intersección de 2 circunferencias", "Trayectoria con circunferencia", "Tangente desde un punto", "Línea que atraviesa un punto"])}</div>
    <div id="campos"></div>
    <div class="row">${fEnum("kind", "Tipo de punto", ["Móvil (articulación)", "Fijo (apoyo)"])}${F("sup", "Apoyo", `<select id="sup">${sop}</select>`)}</div>
    <div id="cands"></div><div class="msg" id="msg">Captura los datos para ver el punto.</div>
    <div class="row"><button id="bDes">Deshacer último</button><button class="p" id="bAdd" style="margin-left:auto">Agregar punto</button></div>`;
  $("#app").replaceChildren(el(`<div class="card">${cabecera("Puntos", primero ? "El primero es fijo y va en el origen." : `Puntos: ${e.puntos.map(p => p.n + (p.fijo ? "ᶠ" : "")).join(", ")}`)}${form}${nav(true, true, e.puntos.length < 2 ? "Siguiente →" : "Siguiente →")}</div>`));
  $("#app").append(el(`<div class="card"><div class="img" id="im"></div></div>`));
  if (ST.png) setImg(ST.png); else setImg((await api("dibujo")).png);
  $("#bAt").onclick = () => { ST.paso = 3; render(); };
  $("#bSig").onclick = () => { if (ST.est.puntos.length < 2) return msg("Agrega al menos 2 puntos.", "mal"); ST.enlace = 1; ST.paso = 5; render(); };
  if (primero) {
    $("#bPrimero").onclick = async () => { const r = await api("colocar_primero", { nombre: $("#nombre").value, apoyo: $("#apoyo").value }); if (!r.ok) return msg(r.msg, "mal"); setImg(r.png); await refrescar(); SIG = (await api("siguiente_nombre")).nombre; render(); };
    return;
  }
  $("#name").value = SIG;
  $("#method").onchange = () => { PICK = 0; camposPunto(); };
  $("#kind").onchange = () => { mostrar("sup", $("#kind").value === "1"); };
  mostrar("sup", false);
  camposPunto();
  $("#bDes").onclick = async () => { const r = await api("deshacer_punto"); msg(r.msg, r.ok ? "ok" : "mal"); if (r.ok) { setImg(r.png); await refrescar(); SIG = r.siguiente; render(); } };
  $("#bAdd").onclick = async () => {
    const r = await api("agregar_punto", datosPunto()); msg(r.msg, r.ok ? "ok" : "mal");
    if (r.ok) { setImg(r.png); await refrescar(); SIG = r.siguiente; PICK = 0; render(); }
  };
}
const CAMPOS_PT = {
  0: () => `<div class="row">${F("ref", "Punto de referencia", `<select id="ref"><option>(0, 0) origen</option>${ST.est.puntos.map(p => `<option>${esc(p.n)}</option>`).join("")}</select>`)}${fEnum("mode", "Datos", ["Dirección (°) y distancia", "Coordenadas Δx, Δy"])}</div><div class="row">${fNum("v1", "Dirección °", "0–360")}${fNum("v2", "Distancia")}</div>`,
  1: () => `<div class="row">${fSel("p1", "Centro 1")}${fNum("r1", "Radio 1")}</div><div class="row">${fSel("p2", "Centro 2")}${fNum("r2", "Radio 2")}</div>`,
  2: () => `<div class="row">${fEnum("sknown", "Trayectoria", ["Horizontal / vertical", "Con ángulo conocido"])}${fSel("sref", "Pasa por el punto")}</div><div class="row">${fEnum("saxis", "Eje", ["Horizontal", "Vertical"])}${fEnum("srel", "Relativa a", ["Eje del punto", "Perpendicular"])}${fNum("sangle", "Ángulo °")}${fNum("soff", "Desfase (0 si pasa por el punto)", "0")}</div><div class="row">${fSel("scenter", "Centro de la circunferencia")}${fNum("srad", "Radio")}</div>`,
  3: () => `<div class="row">${fSel("tc", "Centro")}${fNum("tr", "Radio")}${fSel("to", "Punto de salida (fuera)")}</div><div class="row">${fEnum("thow", "El punto está", ["En el punto de tangencia", "A una distancia sobre la tangente"])}${fNum("tdist", "Distancia")}</div>`,
  4: () => `<div class="row">${fSel("la", "Empieza en")}${fSel("lb", "Atraviesa a")}${fNum("llen", "Longitud total")}</div>`,
};
const IDS_PT = { 0: ["ref", "mode", "v1", "v2"], 1: ["p1", "r1", "p2", "r2"], 2: ["sknown", "sref", "saxis", "srel", "sangle", "soff", "scenter", "srad"], 3: ["tc", "tr", "to", "thow", "tdist"], 4: ["la", "lb", "llen"] };
function camposPunto() {
  const m = +$("#method").value; $("#campos").innerHTML = CAMPOS_PT[m]();
  const upd = () => {
    if (m === 0) { const md = $("#mode").value; $("#f_v1 label").textContent = md === "0" ? "Dirección °" : "Δx"; $("#f_v2 label").textContent = md === "0" ? "Distancia" : "Δy"; }
    if (m === 2) { const k = $("#sknown").value === "1"; mostrar("saxis", !k); mostrar("srel", !k); mostrar("sangle", k); }
    if (m === 3) mostrar("tdist", $("#thow").value === "1");
  };
  const prev = deb(vista);
  $("#campos").querySelectorAll("input,select").forEach(i => { i.oninput = i.onchange = () => { if (i.id !== "name") PICK = (i.id === "pickx") ? PICK : PICK; upd(); prev(); }; });
  upd(); $("#name").oninput = prev; $("#kind").addEventListener("change", prev);
  $("#cands").innerHTML = "";
}
function datosPunto() {
  const m = +$("#method").value, d = leer([...IDS_PT[m], "name", "kind", "sup"]);
  d.method = m; d.pick = PICK; d.mode = +(d.mode || 0); d.kind = d.kind || "0"; d.sknown = d.sknown || "0"; d.thow = +(d.thow || 0);
  return d;
}
async function vista() {
  if (!$("#method")) return;
  const r = await api("vista_punto", datosPunto()); msg(r.msg, r.ok ? "" : "aviso"); setImg(r.png);
  const c = $("#cands"); if (!c) return;
  c.innerHTML = r.cands.length > 1 ? `<div class="mut">Hay dos soluciones, elige:</div><div class="chk">${r.cands.map(x => `<label><input type="radio" name="pk" value="${x.i}" ${x.i === PICK ? "checked" : ""}>${x.i + 1} · ${esc(x.lab)} (${x.x}, ${x.y})</label>`).join("")}</div>` : "";
  c.querySelectorAll("input").forEach(i => i.onchange = () => { PICK = +i.value; vista(); });
}

/* ---- eslabones ---- */
const CAMPOS_LK = {
  bancada: () => `<div class="mut">La bancada no necesita datos: son todos los puntos fijos.</div>`,
  barra: () => `<div class="row">${fSel("a", "Inicio")}${fSel("b", "Fin")}</div>${fMulti("mids", "Puntos intermedios (si los hay)")}`,
  manivela: () => `<div class="row">${fSel("pivot", "Pivote")}</div>${fMulti("ends", "Extremo(s)")}`,
  corredera: () => LK_COR(), corredera_guiada: () => LK_COR(),
  collarin: () => `<div class="row">${fSel("pt", "Punto del collarín")}${fSel("b1", "Barra: extremo 1")}${fSel("b2", "Barra: extremo 2")}</div>`,
  placa: () => fMulti("pts", "Vértices (mín. 3)"), barra_acodada: () => fMulti("pts", "Puntos en orden (mín. 3)"),
  disco: () => `<div class="row">${fSel("pt", "Centro")}${fNum("r", "Radio")}</div><div class="row">${fSel("b1", "Barra: punto 1")}${fSel("b2", "Barra: punto 2")}</div>`,
  engrane: () => `<div class="row">${fSel("c", "Centro")}${fEnum("how", "Tamaño por", ["Radio", "Diámetro", "Punto por el que pasa"])}${fNum("size", "Valor")}${fSel("thru", "Pasa por")}</div>`,
  leva: () => `<div class="row">${fSel("pivot", "Pivote")}${fSel("c1", "Centro círculo 1")}${fNum("r1", "Radio 1")}</div><div class="row">${fSel("c2", "Centro círculo 2", "— ninguno —")}${fNum("r2", "Radio 2")}${F("roller", "Eslabón rodillo", `<select id="roller">${ST.est.link_types.map((t, i) => t === "rodillo" ? `<option value="${i + 1}">${i + 1}</option>` : "").join("")}</select>`)}</div>`,
  rodillo: () => `<div class="row">${fSel("pt", "Centro del rodillo (punto B)")}${fNum("r", "Radio (0 = punta)")}</div>`,
  corredera_arco: () => `<div class="row">${fSel("pt", "Punto de la corredera")}${fSel("cen", "Centro de la guía (fijo)")}${fNum("rad", "Radio (vacío = automático)")}</div>`,
  soldadura: () => `<div class="row">${fSel("b1", "Barra: punto 1")}${fSel("b2", "Barra: punto 2")}${fEnum("ref", "Medir desde", ["Punto 1", "Punto 2"])}</div><div class="row">${fNum("d1", "Distancia a la soldadura")}${fNum("d2", "Largo de la barra soldada")}${fEnum("side", "Lado", ["Izquierda", "Derecha"])}</div><div class="row">${F("hasj", "¿Nombrar la unión?", `<input type="checkbox" id="hasj" style="width:24px">`)}${fTxt("jn", "Nombre unión")}${F("hase", "¿Nombrar el extremo?", `<input type="checkbox" id="hase" style="width:24px">`)}${fTxt("en", "Nombre extremo")}</div>`,
};
function LK_COR() { return `<div class="row">${fSel("pt", "Punto")}${fEnum("dir", "Dirección", ["Horizontal", "Vertical", "Con ángulo"])}${fNum("ang", "Ángulo °")}</div>`; }
const IDS_LK = { bancada: [], barra: ["a", "b", "mids"], manivela: ["pivot", "ends"], corredera: ["pt", "dir", "ang"], corredera_guiada: ["pt", "dir", "ang"], collarin: ["pt", "b1", "b2"], placa: ["pts"], barra_acodada: ["pts"], disco: ["pt", "r", "b1", "b2"], engrane: ["c", "how", "size", "thru"], leva: ["pivot", "c1", "r1", "c2", "r2", "roller"], rodillo: ["pt", "r"], corredera_arco: ["pt", "cen", "rad"], soldadura: ["b1", "b2", "ref", "d1", "d2", "side", "hasj", "jn", "hase", "en"] };
async function pEnlaces() {
  const e = ST.est, n = ST.enlace, t = e.link_types[n - 1], lista = Object.entries(e.enlaces);
  $("#app").replaceChildren(el(`<div class="card">${cabecera("Datos de cada eslabón", "Toca un eslabón de la lista o avanza con «Confirmar».")}
   <div class="list">${lista.map(([k, v]) => `<div class="item ${+k === n ? "on" : ""} ${v.listo ? "hecho" : ""}" data-k="${k}"><span><b>${k}</b> · ${esc(v.tipo_txt)}<br><span class="mut">${esc(v.resumen)}</span></span></div>`).join("")}</div>
   <h2>Eslabón ${n} · ${esc(e.enlaces[n].tipo_txt)}</h2><div id="campos">${CAMPOS_LK[t]()}</div><div class="msg" id="msg"></div>
   <div class="row"><button id="bAt">← Atrás</button><button class="p" id="bOk" style="margin-left:auto">Confirmar eslabón</button></div></div>`));
  $("#app").append(el(`<div class="card"><div class="img" id="im"></div></div>`));
  document.querySelectorAll(".item").forEach(i => i.onclick = () => { ST.enlace = +i.dataset.k; render(); });
  setImg((await api("dibujo")).png);
  // volver a llenar si ya estaba capturado
  const prev = (await api("datos_eslabon", { n })).d; if (prev) llenarLk(t, prev);
  const upd = () => { if (t === "soldadura") { mostrar("jn", $("#hasj").checked); mostrar("en", $("#hase").checked); } if (t.startsWith("corredera") && t !== "corredera_arco") mostrar("ang", $("#dir").value === "2"); if (t === "engrane") { const h = $("#how").value; mostrar("size", h !== "2"); mostrar("thru", h === "2"); } };
  const pv = deb(async () => { const r = await api("vista_eslabon", { n, campos: camposLk(t) }); msg(r.ok ? "" : r.msg, r.ok ? "" : "aviso"); setImg(r.png); });
  $("#campos").querySelectorAll("input,select").forEach(i => i.oninput = i.onchange = () => { upd(); pv(); }); upd();
  $("#bAt").onclick = () => { if (n > 1) { ST.enlace = n - 1; render(); } else { ST.paso = 4; render(); } };
  $("#bOk").onclick = async () => {
    const r = await api("confirmar_eslabon", { n, campos: camposLk(t) }); if (!r.ok) return msg(r.msg, "mal");
    setImg(r.png); await refrescar();
    if (n < e.n_links) ST.enlace = n + 1; else { const f = Object.entries(ST.est.enlaces).find(([, v]) => !v.listo); if (f) { ST.enlace = +f[0]; } else { ST.paso = 6; } }
    render();
  };
}
function camposLk(t) {
  const d = leer(IDS_LK[t]);
  if (t === "soldadura") { d.hasj = d.hasj ? 1 : 0; d.hase = d.hase ? 1 : 0; }
  if (t.startsWith("corredera") && t !== "corredera_arco") d.dir = +d.dir;
  if (t === "engrane") d.how = +d.how;
  return d;
}
function llenarLk(t, d) {
  const set = (id, v) => { const e = document.getElementById(id); if (e && v !== undefined && v !== null) e.value = v; };
  const chk = (id, arr) => { const c = document.getElementById(id); if (c) c.querySelectorAll("input").forEach(i => i.checked = arr.includes(i.value)); };
  if (t === "barra") { set("a", d.pts[0]); set("b", d.pts[1]); chk("mids", d.pts.slice(2)); }
  else if (t === "manivela") { set("pivot", d.pivot); chk("ends", d.ends); }
  else if (t.startsWith("corredera") && t !== "corredera_arco") { set("pt", d.pt); const a = d.angle; set("dir", a === 0 ? 0 : a === 90 ? 1 : 2); set("ang", a); }
  else if (t === "collarin") { set("pt", d.pt); set("b1", d.bar[0]); set("b2", d.bar[1]); }
  else if (t === "placa" || t === "barra_acodada") chk("pts", d.pts);
  else if (t === "disco") { set("pt", d.center); set("r", d.r); set("b1", d.bar[0]); set("b2", d.bar[1]); }
  else if (t === "engrane") { set("c", d.center); set("how", 0); set("size", d.r); }
  else if (t === "leva") { ["pivot", "c1", "r1", "c2", "r2", "roller"].forEach(k => set(k, d[k])); }
  else if (t === "rodillo") { set("pt", d.pt); set("r", d.r); }
  else if (t === "corredera_arco") { set("pt", d.pt); set("cen", d.center); set("rad", d.r); }
}

/* ---- collarines ---- */
async function pCollarines() {
  const e = ST.est;
  $("#app").replaceChildren(el(`<div class="card">${cabecera("Collarines adicionales", "Opcional: un collarín que abraza otra barra en un punto ya existente.")}
   <div class="list" id="lc">${e.collarines.map(c => `<div class="item">${esc(c)}</div>`).join("") || `<span class="mut">Ninguno.</span>`}</div>
   <div class="row">${fSel("pt", "Punto del collarín")}${fSel("b1", "Barra guía: extremo 1")}${fSel("b2", "Barra guía: extremo 2")}</div>
   <div class="row">${fEnum("tipo", "Unión", ["Con pasador", "Soldado a un eslabón"])}${F("link", "Eslabón", `<select id="link"></select>`)}</div><div class="msg" id="msg"></div>
   <div class="row"><button id="bQ">Quitar último</button><button id="bA" style="margin-left:auto">Agregar collarín</button></div>
   <div class="row"><button id="bAt">← Atrás</button><button class="p" id="bSig" style="margin-left:auto">Terminar ✓</button></div></div>`));
  $("#app").append(el(`<div class="card"><div class="img" id="im"></div></div>`));
  setImg((await api("dibujo")).png);
  const g = () => leer(["pt", "b1", "b2", "tipo", "link"]);
  const upd = async () => { mostrar("link", $("#tipo").value === "1"); const r = await api("opciones_collarin", g()); $("#link").innerHTML = r.opciones.map(o => `<option>${o}</option>`).join(""); setImg(r.png); };
  ["pt", "b1", "b2", "tipo"].forEach(i => $("#" + i).onchange = upd); upd();
  const lista = (l) => { $("#lc").innerHTML = l.map(c => `<div class="item">${esc(c)}</div>`).join("") || `<span class="mut">Ninguno.</span>`; };
  $("#bA").onclick = async () => { const r = await api("agregar_collarin", g()); msg(r.msg, r.ok ? "ok" : "mal"); if (r.ok) { setImg(r.png); lista(r.lista); await refrescar(); } };
  $("#bQ").onclick = async () => { const r = await api("quitar_collarin"); msg(r.msg, r.ok ? "ok" : "mal"); if (r.ok) { setImg(r.png); lista(r.lista); await refrescar(); } };
  $("#bAt").onclick = () => { ST.paso = 5; render(); };
  $("#bSig").onclick = async () => { ST.png = (await apiL("dibujo", { final: true }, "Dibujando…")).png; ST.paso = 7; render(); };
}
async function pFinal() {
  if (!ST.png || true) ST.png = (await api("dibujo", { final: true })).png;
  $("#app").className = "";
  $("#app").replaceChildren(el(`<div class="card"><h2>✓ Mecanismo listo</h2><div class="mut">${esc(ST.est.resumen)}</div>
    <div class="row"><button id="bPng">Descargar imagen</button><button id="bEd">Seguir editando</button><button class="p" id="bAn" style="margin-left:auto">Analizar velocidades y aceleraciones →</button></div></div>`));
  $("#app").append(el(`<div class="card">${imagen(ST.png)}</div>`));
  $("#bPng").onclick = () => descargar(b64blob(ST.png, "image/png"), "mecanismo.png");
  $("#bEd").onclick = () => { ST.paso = 5; ST.enlace = 1; render(); };
  $("#bAn").onclick = async () => { ST.tab = "ana"; await cargarAnalisis(); render(); };
}

/* ---------------- ANÁLISIS ---------------- */
async function cargarAnalisis() { await refrescar(); ST.cin = await apiL("cin_info", {}, "Analizando el mecanismo…"); }
function renderAnalisis() {
  const app = $("#app"); app.className = "";
  const c = ST.cin;
  if (!c || !c.ok) { app.replaceChildren(el(`<div class="card"><h2>Análisis</h2><div class="msg mal">${esc((c && c.msg) || "Primero construye o abre un mecanismo.")}</div></div>`)); return; }
  const pts = c.puntos.map(p => `<option>${esc(p)}</option>`).join("");
  const colls = c.collarines.map(k => `<div class="f"><label>Collarín en ${esc(k.pt)} soldado a:</label><select data-col="${esc(k.pt)}"><option value="">— (ninguno) —</option>${k.cands.map(n => `<option ${k.sel === n ? "selected" : ""}>${n}</option>`).join("")}</select></div>`).join("");
  const eng = c.engranes.map(g => `<label class="chk"><label><input type="checkbox" data-gear="${g.a},${g.b}" ${g.unidos ? "checked" : ""}> Engranes ${g.a} y ${g.b} unidos en el mismo eje</label></label>`).join("");
  app.replaceChildren(...el(`<div style="display:contents"><div class="card"><h2>Movilidad</h2><div class="msg ${c.dof_mal ? "mal" : ""}" id="dof">${esc(c.dof)}</div>
    <details><summary class="mut">Ver análisis de movilidad</summary><pre id="mov">${esc(c.movilidad)}</pre></details>
    ${colls || eng ? `<div class="row">${colls}</div>${eng}` : ""}</div>
   <div class="card"><h2>Datos de entrada</h2>
    <div class="row">${fEnum("tipo", "Tipo de dato", ["Velocidad angular de un eslabón", "Velocidad de un punto"])}</div>
    <div id="dd"></div><div class="msg" id="msg"></div>
    <div class="list" id="ld">${c.datos.map(d => `<div class="item">${esc(d)}</div>`).join("")}</div>
    <div class="row"><button id="bQd">Quitar último</button><button id="bAd">Agregar dato</button><button class="p" id="bCal" style="margin-left:auto">Calcular</button></div></div><div id="resu"></div></div>`).children);
  const dd = () => {
    if ($("#tipo").value === "0") $("#dd").innerHTML = `<div class="row">${F("esl", "Eslabón", `<select id="esl">${c.eslabones.map(x => `<option value="${x.n}">${esc(x.txt)}</option>`).join("")}</select>`)}${fNum("w", "ω")}${fEnum("unidad", "Unidad", ["rad/s", "rpm"]).replace(/value="(\d)"/g, (m, i) => `value="${["rad/s", "rpm"][i]}"`)}${fEnum("sw", "Sentido", ["Antihorario ↺", "Horario ↻"]).replace(/value="(\d)"/g, (m, i) => `value="${["anti", "horario"][i]}"`)}</div><div class="row">${fNum("al", "α (opcional)")}${fEnum("sa", "Sentido α", ["Antihorario ↺", "Horario ↻"]).replace(/value="(\d)"/g, (m, i) => `value="${["anti", "horario"][i]}"`)}</div>`;
    else $("#dd").innerHTML = `<div class="row">${F("pt", "Punto", `<select id="pt">${pts}</select>`)}${fNum("v", `Velocidad (${c.unit}/s)`)}${fNum("ang", "Dirección °", "0")}</div><div class="row">${fNum("a", "Aceleración (opcional)")}${fNum("anga", "Dirección ° de a", "0")}</div>`;
  };
  $("#tipo").onchange = dd; dd();
  const cfg = async () => {
    const soldados = {}; document.querySelectorAll("[data-col]").forEach(s => soldados[s.dataset.col] = s.value);
    const unidos = [...document.querySelectorAll("[data-gear]")].filter(i => i.checked).map(i => i.dataset.gear.split(","));
    const r = await api("cin_config", { soldados, unidos }); $("#dof").textContent = r.dof; $("#dof").className = "msg " + (r.dof_mal ? "mal" : ""); $("#mov").textContent = r.movilidad;
  };
  document.querySelectorAll("[data-col],[data-gear]").forEach(i => i.onchange = cfg);
  const listaD = (l) => { $("#ld").innerHTML = l.map(d => `<div class="item">${esc(d)}</div>`).join(""); ST.cin.datos = l; };
  $("#bAd").onclick = async () => {
    const ids = $("#tipo").value === "0" ? ["esl", "w", "unidad", "sw", "al", "sa"] : ["pt", "v", "ang", "a", "anga"];
    const r = await api("cin_agregar", { tipo: $("#tipo").value === "0" ? "omega" : "punto", ...leer(ids) });
    if (!r.ok) return msg(r.msg, "mal"); msg(""); listaD(r.datos);
  };
  $("#bQd").onclick = async () => listaD((await api("cin_quitar")).datos);
  $("#bCal").onclick = async () => {
    await cfg();
    const r = await apiL("cin_calcular", {}, "Calculando…"); msg(r.msg, r.ok ? (r.nivel === "ok" ? "ok" : r.nivel) : "mal");
    if (!r.ok) return; ST.res = r; ST.sub = "res"; pintarRes();
  };
  if (ST.res) pintarRes();
}
const SUBS = [["res", "Resultados"], ["proc", "Procedimiento"], ["cen", "Centros"], ["ver", "Comprobación"], ["fig", "Figuras"], ["pas", "Paso a paso"], ["pdf", "PDF"]];
async function pintarRes() {
  const r = ST.res, box = $("#resu"); if (!box) return;
  box.innerHTML = `<div class="card"><div class="sub">${SUBS.map(s => `<button data-s="${s[0]}" class="${ST.sub === s[0] ? "on" : ""}">${s[1]}</button>`).join("")}</div><div id="sb"></div></div>`;
  box.querySelectorAll("[data-s]").forEach(b => b.onclick = () => { ST.sub = b.dataset.s; pintarRes(); });
  const sb = $("#sb"), pre = (t) => `<pre>${esc(t)}</pre>`;
  if (ST.sub === "res") sb.innerHTML = pre(r.resultados);
  else if (ST.sub === "proc") sb.innerHTML = pre(r.procedimiento);
  else if (ST.sub === "cen") sb.innerHTML = pre(r.centros);
  else if (ST.sub === "ver") sb.innerHTML = pre(r.comprobacion);
  else if (ST.sub === "fig") {
    sb.innerHTML = `<div class="row"><div class="f"><select id="fg">${r.figuras.map(f => `<option value="${f.clave}">${esc(f.titulo)}</option>`).join("")}</select></div></div><div id="fi"></div>`;
    const go = async () => { const x = await apiL("cin_figura", { clave: $("#fg").value }, "Dibujando figura…"); $("#fi").innerHTML = x.ok ? imagen(x.png) : esc(x.msg); };
    $("#fg").onchange = go; go();
  } else if (ST.sub === "pas") {
    sb.innerHTML = `<div class="row"><div class="f"><select id="pt1"><option value="v">Velocidades</option><option value="a">Aceleraciones</option></select></div><div class="f"><select id="pk"></select></div></div><div id="fi"></div>`;
    const lleno = () => { $("#pk").innerHTML = r.pasos[$("#pt1").value].map((t, i) => `<option value="${i}">${i + 1}. ${esc(t)}</option>`).join(""); };
    const go = async () => { const x = await apiL("cin_paso", { tipo: $("#pt1").value, k: $("#pk").value }, "Dibujando paso…"); $("#fi").innerHTML = x.ok ? imagen(x.png) : esc(x.msg); };
    $("#pt1").onchange = () => { lleno(); go(); }; $("#pk").onchange = go; lleno(); go();
  } else if (ST.sub === "pdf") {
    sb.innerHTML = `<div class="mut">Genera el informe completo (resultados, procedimiento y figuras) en PDF.</div><div class="row"><button class="p" id="bPdf">Generar y descargar PDF</button></div><div class="msg" id="msg2"></div>`;
    $("#bPdf").onclick = async () => { const x = await apiL("cin_pdf", {}, "Generando PDF (puede tardar)…"); if (!x.ok) return $("#msg2").textContent = x.msg; descargar(b64blob(x.b64, "application/pdf"), "analisis_mecanismo.pdf"); $("#msg2").textContent = "✓ Descargado."; };
  }
}

/* ---------------- BARRIDO Y ANIMACIÓN ---------------- */
async function cargarBarrido() { await refrescar(); detener(); BR.info = await apiL("bar_info", {}, "Analizando el mecanismo…"); }
function detener() { if (BR.timer) { clearInterval(BR.timer); BR.timer = null; } }
function renderBarrido() {
  detener(); const app = $("#app"); app.className = ""; const b = BR.info;
  if (!b || !b.ok) { app.replaceChildren(el(`<div class="card"><h2>Barrido</h2><div class="msg mal">${esc((b && b.msg) || "Primero construye o abre un mecanismo.")}</div></div>`)); return; }
  const ent = b.eslabones.map(x => `<option value="e${x.n}">Giro del eslabón ${esc(x.txt)}</option>`).join("") + b.correderas.map(q => `<option value="s${q}">Corredera en ${esc(q)}</option>`).join("");
  app.replaceChildren(...el(`<div style="display:contents"><div class="card"><h2>Barrido de posición</h2>
   <div class="mut">Mueve el mecanismo con una entrada constante y calcula posición, velocidad y aceleración en cada posición. Grados de libertad: ${b.dof}.</div>
   <div class="row">${F("ent", "¿Qué mueve el mecanismo?", `<select id="ent">${ent}</select>`)}</div><div id="bf"></div><div class="msg" id="msg"></div>
   <div class="row"><button class="p" id="bGo" style="margin-left:auto">BARRER Y ANIMAR</button></div></div><div id="bres"></div></div>`).children);
  const nuevoAng = () => {
    const v = $("#ent").value, sl = v[0] === "s", hor = $("#sent") && $("#sent").value === "horario";
    if (!sl) { const e = b.eslabones.find(x => "e" + x.n === v); if ($("#d0")) { $("#d0").value = e.ang; $("#d1").value = +(e.ang + (hor ? -360 : 360)).toFixed(4); } }
  };
  const form = () => {
    const v = $("#ent").value, sl = v[0] === "s";
    const seg = (!sl && b.dof === 2) ? `<div class="row">${F("seg", "Segunda entrada (eslabón)", `<select id="seg">${b.eslabones.map(x => `<option value="${x.n}">${esc(x.txt)}</option>`).join("")}</select>`)}${fNum("w2", "ω segunda (0 = quieta)", "0")}</div>` : "";
    $("#bf").innerHTML = sl ? `<div class="row">${fNum("w", `Velocidad (${b.unit}/s)`)}${fNum("al", "Aceleración (opcional)")}</div><div class="row">${fNum("d0", `Desplazamiento inicial (${b.unit})`, "0")}${fNum("d1", "Desplazamiento final")}${fNum("n", "Posiciones", "73")}</div>`
      : `<div class="row">${fNum("w", "ω")}${F("unidad", "Unidad", `<select id="unidad"><option value="rad/s">rad/s</option><option value="rpm">rpm</option></select>`)}${F("sent", "Sentido", `<select id="sent"><option value="anti">Antihorario ↺</option><option value="horario">Horario ↻</option></select>`)}</div>${seg}<div class="row">${fNum("d0", "Ángulo inicial °")}${fNum("d1", "Ángulo final °")}${fNum("n", "Posiciones", "73")}</div>`;
    $("#n").value = 73; if (sl) { $("#d0").value = 0; } else { nuevoAng(); $("#sent").onchange = nuevoAng; }
  };
  $("#ent").onchange = form; form();
  $("#bGo").onclick = async () => {
    const v = $("#ent").value, sl = v[0] === "s";
    const campos = leer(sl ? ["w", "al", "d0", "d1", "n"] : ["w", "unidad", "sent", "d0", "d1", "n", "seg", "w2"]);
    const r = await apiL("bar_calcular", sl ? { kind: "slider", pt: v.slice(1), ...campos } : { kind: "omega", esl: v.slice(1), ...campos }, "Calculando el barrido…");
    msg(r.msg, r.ok ? r.nivel : "mal"); if (!r.ok) return;
    BR.res = r; BR.sub = "ani"; BR.frames = []; BR.k = 0; pintarBarrido();
  };
  if (BR.res) pintarBarrido();
}
const SUBB = [["ani", "Animación"], ["pu", "Gráfica de puntos"], ["es", "Gráfica de eslabones"], ["tab", "Tabla"]];
function pintarBarrido() {
  detener(); const r = BR.res, box = $("#bres"); if (!box) return;
  box.innerHTML = `<div class="card"><div class="sub">${SUBB.map(s => `<button data-s="${s[0]}" class="${BR.sub === s[0] ? "on" : ""}">${s[1]}</button>`).join("")}</div><div id="sb"></div></div>`;
  box.querySelectorAll("[data-s]").forEach(b => b.onclick = () => { BR.sub = b.dataset.s; pintarBarrido(); });
  const sb = $("#sb");
  if (BR.sub === "pu") sb.innerHTML = imagen(r.figs.puntos);
  else if (BR.sub === "es") sb.innerHTML = imagen(r.figs.eslabones);
  else if (BR.sub === "tab") {
    sb.innerHTML = `<pre>${esc(r.reporte)}</pre><div class="row"><button id="bCsv">Descargar tabla (.csv)</button></div>`;
    $("#bCsv").onclick = async () => { const x = await api("bar_csv"); if (x.ok) descargar(new Blob([x.texto], { type: "text/csv" }), "barrido.csv"); };
  } else animacionUI(sb);
}
function animacionUI(sb) {
  const r = BR.res;
  if (!r.n_cuadros) { sb.innerHTML = `<div class="msg mal">No hay suficientes posiciones calculadas para animar.</div>`; return; }
  sb.innerHTML = `<div class="row">${F("ap", "Punto de la gráfica", `<select id="ap">${r.moviles.map(q => `<option>${esc(q)}</option>`).join("")}</select>`)}
    <div class="chk" style="align-self:center"><label><input type="checkbox" id="at" checked>Trayectorias</label><label><input type="checkbox" id="av" checked>Velocidad</label><label><input type="checkbox" id="aa">Aceleración</label></div></div>
   <div class="row"><button class="p" id="bPrep">Preparar animación</button><button id="bPl" disabled>▶ Reproducir</button><button id="bGif">Descargar GIF</button></div>
   <div class="msg" id="msg3"></div><input type="range" id="sl" min="0" max="${r.n_cuadros - 1}" value="${BR.k}" style="padding:0">
   <div class="img" id="fr"></div>`;
  const op = () => ({ punto: $("#ap").value, tray: $("#at").checked, v: $("#av").checked, a: $("#aa").checked });
  const mostrar_ = (k) => { BR.k = k; $("#sl").value = k; if (BR.frames[k]) $("#fr").innerHTML = `<img src="data:image/png;base64,${BR.frames[k]}">`; };
  const unCuadro = async (k) => { const x = await api("bar_cuadro", { k, ...op() }); BR.frames[k] = x.png; mostrar_(k); };
  const prep = async () => {
    detener(); BR.frames = []; $("#bPl").disabled = true; $("#bPrep").disabled = true;
    for (let k = 0; k < r.n_cuadros; k++) { $("#msg3").textContent = `Dibujando cuadros… ${k + 1} / ${r.n_cuadros}`; await tick(); await unCuadro(k); }
    BR.k = 0; mostrar_(0); $("#msg3").textContent = "✓ Lista. Reproduce o arrastra la barra."; $("#bPl").disabled = false; $("#bPrep").disabled = false;
  };
  $("#bPrep").onclick = prep;
  $("#bPl").onclick = () => { if (BR.timer) { detener(); $("#bPl").textContent = "▶ Reproducir"; return; } $("#bPl").textContent = "⏸ Pausa"; BR.timer = setInterval(() => mostrar_((BR.k + 1) % r.n_cuadros), 70); };
  $("#sl").oninput = async () => { const k = +$("#sl").value; if (BR.frames[k]) mostrar_(k); else { BR.k = k; await unCuadro(k); } };
  ["ap", "at", "av", "aa"].forEach(i => $("#" + i).onchange = () => { BR.frames = []; unCuadro(BR.k); $("#bPl").disabled = true; $("#msg3").textContent = "Cambiaste las opciones: vuelve a preparar la animación."; });
  $("#bGif").onclick = async () => { const x = await apiL("bar_gif", op(), "Generando GIF (puede tardar 1–2 min)…"); if (!x.ok) return $("#msg3").textContent = x.msg; descargar(b64blob(x.b64, "image/gif"), "animacion.gif"); };
  unCuadro(BR.k);
}

/* ---------------- TRENES DE ENGRANES ---------------- */
async function trCall(nombre, args) { const r = await api(nombre, args || {}); if (r.ok === false && r.msg) { $("#msg").textContent = r.msg; $("#msg").className = "msg mal"; if (r.est) TR.d.est = r.est; return r; } TR.d = r; renderTrenes(); return r; }
function renderTrenes() {
  clearInterval(TR.timer); TR.timer = null;
  const app = $("#app"); app.className = "dos"; const d = TR.d, e = d.est;
  const lst = (arr, vacio) => arr.length ? arr.map(x => `<div class="item">${esc(typeof x === "string" ? x : x.txt)}${x.n ? `<button data-del="${x.n}" style="min-height:32px;padding:2px 10px">✕</button>` : ""}</div>`).join("") : `<span class="mut">${vacio}</span>`;
  const opEl = e.elementos.map(x => `<option>${x}</option>`).join("");
  const izq = `<div style="display:grid;gap:12px;align-content:start"><div class="card"><h2>Tren de engranes</h2><div class="mut">Ordinarios y planetarios: Willis y método tabular.</div>
   <div class="row"><button id="tEj">Ejemplos</button><button id="tNuevo">Nuevo</button><button id="tAbrir">Abrir</button><button id="tGuardar">Guardar</button><input type="file" id="tFile" accept=".json" hidden></div></div>
   <div class="card"><h2>1 · Engranes</h2><div class="list">${lst(e.engranes, "Aún no hay engranes.")}</div>
    <div class="row">${fNum("tN", "Dientes")}${fNum("tnum", "Nº (opcional)")}${fTxt("teje", "Eje", "A")}</div>
    <div class="row">${F("ttipo", "Dientes", `<select id="ttipo"><option>externo</option><option>interno</option></select>`)}${F("tmont", "Montaje", `<select id="tmont"><option>bancada</option><option>brazo</option></select>`)}${F("tforma", "Forma", `<select id="tforma">${e.formas.map(x => `<option>${esc(x)}</option>`).join("")}</select>`)}</div>
    <div class="row">${fNum("tD", "Diámetro (opcional)")}${F("tul", "Unidad", `<select id="tul">${e.long.map(x => `<option ${x === e.unidad_long ? "selected" : ""}>${x}</option>`).join("")}</select>`)}<button class="p" id="tAddG">＋ Agregar</button></div></div>
   <div class="card"><h2>2 · Conexiones</h2><div class="list">${lst(e.conexiones, "Sin conexiones.")}</div>
    <div class="row">${F("tct", "Tipo", `<select id="tct"><option>engrane</option><option>unidos</option><option>cadena</option></select>`)}${F("tci", "Elemento 1", `<select id="tci">${opEl}</select>`)}${F("tcj", "Elemento 2", `<select id="tcj">${opEl}</select>`)}</div>
    <div class="row">${F("tcs", "Signo", `<select id="tcs"><option>auto</option><option>+</option><option>-</option></select>`)}${F("tcp", "Posición", `<select id="tcp">${e.posiciones.map(x => `<option>${esc(x)}</option>`).join("")}</select>`)}<button id="tQc">Quitar última</button><button class="p" id="tAddC">＋ Agregar</button></div>
    <div class="mut">Posición: dónde queda el 2.º respecto al 1.º. En «unidos»: delante/detrás en el eje.</div></div>
   <div class="card"><h2>3 · Brazo (solo planetarios)</h2><div class="mut">${esc(e.brazo)}</div>
    <div class="row">${fNum("tbn", "Nº del brazo", "3")}${fTxt("tbe", "Eje", "A")}<button id="tAddB">Poner</button><button id="tDelB">Quitar</button></div></div>
   <div class="card"><h2>4 · Datos conocidos</h2><div class="list">${lst(e.datos, "Sin datos.")}</div>
    <div class="row">${F("tdn", "Elemento", `<select id="tdn">${opEl}</select>`)}${fNum("tdv", "Valor (+ antihorario, 0 = fijo)")}${F("tdu", "Unidad", `<select id="tdu"><option>rpm</option><option>rad/s</option>${e.vel.map(x => `<option>${x}</option>`).join("")}</select>`)}</div>
    <div class="row"><button id="tQd">Quitar último</button><button class="p" id="tAddD" style="margin-left:auto">＋ Agregar dato</button></div>
    <div class="msg" id="msg"></div><button class="p" id="tCalc" style="width:100%">CALCULAR</button></div></div>`;
  const der = `<div class="card"><div class="sub">${[["dia", "Diagrama"], ["pro", "Procedimiento"], ["res", "Resultados"], ["3d", "Vista 3D"]].map(s => `<button data-s="${s[0]}" class="${TR.sub === s[0] ? "on" : ""}">${s[1]}</button>`).join("")}</div><div id="tsb"></div></div>`;
  app.replaceChildren(el(izq), el(der));
  const q = (id) => document.getElementById(id);
  document.querySelectorAll("[data-s]").forEach(b => b.onclick = () => { TR.sub = b.dataset.s; renderTrenes(); });
  q("tAddG").onclick = () => trCall("tren_engrane", { N: q("tN").value, num: q("tnum").value, eje: q("teje").value, tipo: q("ttipo").value, montaje: q("tmont").value, forma: q("tforma").value, D: q("tD").value, ul: q("tul").value });
  document.querySelectorAll("[data-del]").forEach(b => b.onclick = () => trCall("tren_quitar_engrane", { n: b.dataset.del }));
  q("tAddC").onclick = () => trCall("tren_conexion", { tipo: q("tct").value, i: q("tci").value, j: q("tcj").value, signo: q("tcs").value, pos: q("tcp").value });
  q("tQc").onclick = () => trCall("tren_quitar_conexion");
  q("tAddB").onclick = () => trCall("tren_brazo", { n: q("tbn").value, eje: q("tbe").value });
  q("tDelB").onclick = () => trCall("tren_brazo", { quitar: 1 });
  q("tAddD").onclick = () => trCall("tren_dato", { n: q("tdn").value, valor: q("tdv").value, unidad: q("tdu").value });
  q("tQd").onclick = () => trCall("tren_dato", { quitar: 1 });
  q("tCalc").onclick = async () => { carga(true, "Calculando…"); await tick(); try { await trCall("tren_calcular"); } finally { carga(false); } };
  q("tNuevo").onclick = () => { if (confirm("¿Empezar un tren nuevo?")) trCall("tren_nuevo"); };
  q("tEj").onclick = async () => {
    const l = (await api("tren_ejemplos")).lista;
    const dlg = el(`<div class="card"><h2>Ejemplos de trenes</h2><div class="list">${l.map(x => `<button data-k="${x.clave}" style="text-align:left">${esc(x.nombre)}</button>`).join("")}</div><button id="cx">Cancelar</button></div>`);
    $("#app").replaceChildren(dlg); $("#cx").onclick = renderTrenes;
    dlg.querySelectorAll("[data-k]").forEach(b => b.onclick = async () => { carga(true, "Cargando…"); await tick(); try { TR.d = await api("tren_ejemplo", { clave: b.dataset.k }); TR.sub = "res"; } finally { carga(false); } renderTrenes(); });
  };
  q("tGuardar").onclick = async () => { const r = await api("tren_guardar"); descargar(new Blob([r.texto], { type: "application/json" }), "tren.json"); };
  q("tAbrir").onclick = () => q("tFile").click();
  q("tFile").onchange = async (ev) => { const f = ev.target.files[0]; if (!f) return; const r = await api("tren_abrir", { texto: await f.text() }); if (r.ok === false) return alert(r.msg); TR.d = r; TR.sub = "res"; renderTrenes(); };
  const sb = q("tsb");
  if (TR.sub === "dia") sb.innerHTML = imagen(d.png);
  else if (TR.sub === "pro") sb.innerHTML = d.proc ? `<pre>${esc(d.proc)}</pre>` : `<div class="mut">Calcula para ver el procedimiento.</div>`;
  else if (TR.sub === "res") sb.innerHTML = d.tabla ? `<div style="overflow:auto"><table style="border-collapse:collapse;width:100%;font-size:14px"><tr style="text-align:left;color:var(--mut)"><th>Elemento</th><th>Dientes</th><th>rpm</th><th>rad/s</th><th>Sentido</th><th>Vel. lineal</th></tr>${d.tabla.map(r => `<tr style="border-top:1px solid var(--bd)"><td>${esc(r.e)}</td><td>${r.N}</td><td>${r.rpm}</td><td>${r.rad}</td><td>${esc(r.sent)}</td><td>${esc(r.v)}</td></tr>`).join("")}</table></div>` : `<div class="mut">Calcula para ver los resultados.</div>`;
  else tren3d(sb);
}
function tren3d(sb) {
  const d = TR.d;
  sb.innerHTML = `<div class="row">${F("v3", "Vista", `<select id="v3">${d.est.vistas.map(x => `<option ${x === TR.vista ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>`)}<div class="chk" style="align-self:center"><label><input type="checkbox" id="dn" checked>Dientes</label></div></div>
   <div class="row"><button class="p" id="bP3" ${d.tabla ? "" : "disabled"}>▶ Animar</button><button id="bG3" ${d.tabla ? "" : "disabled"}>Descargar GIF</button></div><div class="msg" id="m3">${d.tabla ? "" : "Calcula para poder animar."}</div><div class="img" id="f3"></div>`;
  const op = () => ({ vista: $("#v3").value, dientes: $("#dn").checked });
  let n = 1;
  const draw = async (k) => { const x = await api("tren_3d", { ...op(), k }); n = x.n; $("#f3").innerHTML = x.png ? `<img src="data:image/png;base64,${x.png}">` : ""; if (!x.ok) $("#m3").textContent = x.msg || ""; return x; };
  $("#v3").onchange = () => { TR.vista = $("#v3").value; draw(0); }; $("#dn").onchange = () => draw(0);
  let k = 0;
  $("#bP3").onclick = async () => {
    if (TR.timer) { clearInterval(TR.timer); TR.timer = null; $("#bP3").textContent = "▶ Animar"; return; }
    $("#bP3").textContent = "⏸ Pausa"; let busy = false;
    TR.timer = setInterval(async () => { if (busy) return; busy = true; k = (k + 1) % Math.max(n, 1); await draw(k); busy = false; }, 90);
  };
  $("#bG3").onclick = async () => { const x = await apiL("tren_gif", op(), "Generando GIF (puede tardar 1–2 min)…"); if (!x.ok) return $("#m3").textContent = x.msg; descargar(b64blob(x.b64, "image/gif"), "tren.gif"); };
  draw(0);
}

iniciar().catch(e => { carga(true, "No se pudo cargar: " + e.message + ". Revisa tu conexión a internet y recarga."); console.error(e); });
