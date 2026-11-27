#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
REPORTE EN PDF  (complemento de mecanismos.py / cinematica.py)

Genera un solo PDF listo para entregar con:
   1. Portada con los datos de entrada, la movilidad, los supuestos y el veredicto de la comprobación
   2. Dibujo del mecanismo con sus datos
   3. Movilidad (Grübler–Kutzbach, tipo de mecanismo)
   4. Resultados numéricos (velocidades, aceleraciones, ω, α)
   5. Procedimiento paso a paso con las ecuaciones sustituidas
   6. Las seis imágenes (velocidades y aceleraciones de puntos y angulares, y sus polígonos)
   7. Comprobación de resultados
   8. (opcional) barrido de posición con sus gráficas

Solo usa matplotlib (ya instalado para el resto del programa): no necesita instalar nada más.

Uso:  import reporte_pdf as RP;  RP.exportar(m, res, "reporte.pdf", titulo="Problema 3")
"""
import datetime
import math
import textwrap

from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

import cinematica as K
import mecanismos as M
import movilidad as MV
import verificacion as VF

PAG = (11.69, 8.27)                      # A4 horizontal (pulgadas)
ANCHO_TXT = 168                          # caracteres por línea en las páginas de texto
LINEAS = 54                              # líneas por página de texto
AZUL = "#1c3d7a"
GRIS = "#5b6472"
MONO = "DejaVu Sans Mono"


class ReporteError(Exception):
    """No se pudo generar el PDF (mensaje listo para mostrar)."""


def _pie(fig, titulo, n):
    fig.text(0.04, 0.018, titulo, fontsize=7.5, color=GRIS, ha="left", va="bottom")
    fig.text(0.96, 0.018, f"Página {n}", fontsize=7.5, color=GRIS, ha="right", va="bottom")
    fig.add_artist(__import__("matplotlib.lines", fromlist=["Line2D"]).Line2D(
        [0.04, 0.96], [0.04, 0.04], transform=fig.transFigure, color="#c9d0dc", lw=0.6))


def _cabecera(fig, texto):
    fig.text(0.04, 0.955, texto, fontsize=15, fontweight="bold", color=AZUL, ha="left", va="top")
    fig.add_artist(__import__("matplotlib.lines", fromlist=["Line2D"]).Line2D(
        [0.04, 0.96], [0.915, 0.915], transform=fig.transFigure, color=AZUL, lw=1.2))


def _envolver(texto, ancho=ANCHO_TXT):
    out = []
    for linea in texto.split("\n"):
        if len(linea) <= ancho:
            out.append(linea)
            continue
        sangria = len(linea) - len(linea.lstrip(" ")) + 4
        out += textwrap.wrap(linea, ancho, subsequent_indent=" " * min(sangria, 24),
                             break_long_words=True, break_on_hyphens=False) or [""]
    return out


def _paginas_texto(pdf, titulo, texto, pie, contador):
    lineas = _envolver(texto)
    total = max(1, math.ceil(len(lineas) / LINEAS))
    for p in range(total):
        fig = Figure(figsize=PAG, facecolor="white")
        _cabecera(fig, titulo + (f"   ({p + 1}/{total})" if total > 1 else ""))
        chunk = lineas[p * LINEAS:(p + 1) * LINEAS]
        fig.text(0.04, 0.895, "\n".join(chunk), fontsize=7, family=MONO, va="top", ha="left", color="#111",
                 linespacing=1.28)
        contador[0] += 1
        _pie(fig, pie, contador[0])
        pdf.savefig(fig)


# ----------------------------------------------------------------------------
def _lineas_datos(m, res, analisis):
    L = []
    for d in res["datos"]:
        if d["tipo"] == "omega":
            w, al = d["w"], d["alfa"]
            L.append(f"• Eslabón {d['eslabon']}:  ω = {K._g(abs(w))} rad/s {K._sentido(w)}   "
                     f"α = {K._g(abs(al))} rad/s² {K._sentido(al) if abs(al) > 0 else ''}"
                     + ("   (α no dada: se tomó 0)" if d.get("alfa_supuesta") else ""))
        else:
            (vm, va), (am, aa) = d["v"], d["a"]
            L.append(f"• Punto {d['punto']}:  V = {K._g(vm)} {m.unit}/s ∠{K._g(va)}°   "
                     f"a = {K._g(am)} {m.unit}/s² ∠{K._g(aa)}°"
                     + ("   (a no dada: se tomó 0)" if d.get("a_supuesta") else ""))
    sold = getattr(m, "collar_soldado", None) or {}
    for q, n in sold.items():
        L.append(f"• Eslabón {n} soldado al collarín en {q} (gira con la barra guía).")
    for n1, n2 in (getattr(m, "gear_keyed", None) or []):
        L.append(f"• Engranes {n1} y {n2} unidos en el mismo eje (misma ω).")
    return L


def _portada(pdf, m, res, ver, titulo, contador, pie):
    fig = Figure(figsize=PAG, facecolor="white")
    fig.add_artist(__import__("matplotlib.patches", fromlist=["Rectangle"]).Rectangle(
        (0, 0.80), 1, 0.20, transform=fig.transFigure, facecolor=AZUL, edgecolor="none"))
    fig.text(0.05, 0.925, titulo, fontsize=24, fontweight="bold", color="white", va="center")
    fig.text(0.05, 0.84, "Análisis cinemático de un mecanismo plano: velocidades y aceleraciones", fontsize=12,
             color="#dbe6ff", va="center")
    ahora = datetime.datetime.now().strftime("%d/%m/%Y  %H:%M")
    mod = res["mod"]
    y = 0.75

    def bloque(tit, lineas, y, size=9.5, mono=False):
        fig.text(0.05, y, tit, fontsize=11.5, fontweight="bold", color=AZUL, va="top")
        y -= 0.034
        for ln in lineas:
            for sub in textwrap.wrap(ln, 120 if not mono else 140) or [""]:
                fig.text(0.06, y, sub, fontsize=size, va="top", color="#111", family=MONO if mono else None)
                y -= 0.027
        return y - 0.012

    y = bloque("Mecanismo", [f"{m.n_links} eslabones · {len(mod.pts)} puntos ({len(m.fixed)} fijos) · "
                             f"unidades: {m.unit} · fecha: {ahora}"], y)
    y = bloque("Datos de entrada", _lineas_datos(m, res, None) or ["(sin datos)"], y)
    mov = res.get("mov")
    if mov:
        y = bloque("Movilidad", [f"{mov['ec']}", f"Grados de libertad de la posición dibujada: {res['dof']}"
                                 + (f".   Tipo: {mov['tipo']['nombre']}." if mov.get("tipo") else ".")], y)
    sup = list(res.get("supuestos", [])) + list(res.get("avisos", []))
    if sup:
        y = bloque("⚠ Supuestos y avisos", sup, y)
    col = "#2b9348" if ver["ok"] else "#c92a2a"
    y = bloque("Comprobación", [VF.veredicto(ver)], y)
    # resumen de resultados
    fig.text(0.05, y, "Resultados principales", fontsize=11.5, fontweight="bold", color=AZUL, va="top")
    y -= 0.034
    u = m.unit
    enc = f"{'Punto':<8}{'|V| ' + u + '/s':>14}{'∠':>9}{'|a| ' + u + '/s²':>16}{'∠':>9}"
    filas = [enc]
    for q in mod.pts:
        if q in m.fixed:
            continue
        v, a = res["v"][q], res["a"][q]
        mv, av = K.pol(v); ma, aa = K.pol(a)
        filas.append(f"{q:<8}{K._g(mv):>14}{('—' if av is None else K._g(av, 1) + '°'):>9}"
                     f"{K._g(ma):>16}{('—' if aa is None else K._g(aa, 1) + '°'):>9}")
    filas.append("")
    filas.append(f"{'Eslabón':<10}{'ω (rad/s)':>14}{'α (rad/s²)':>16}")
    for n in mod.bnums:
        filas.append(f"{n} ({K._tipo_corto(m.links[n]['type'])})".ljust(10)
                     + f"{K._g(res['w'][n]):>14}{K._g(res['al'][n]):>16}")
    disp = int((y - 0.06) / 0.0215)
    mitad = filas[:disp]
    for i, ln in enumerate(mitad):
        fig.text(0.06, y - i * 0.0215, ln, fontsize=8, family=MONO, va="top", color="#111")
    if len(filas) > disp:
        fig.text(0.06, 0.07, f"… (ver la tabla completa en «Resultados»: {len(filas) - disp} línea(s) más)",
                 fontsize=8, color=GRIS)
    contador[0] += 1
    _pie(fig, pie, contador[0])
    pdf.savefig(fig)


def _pagina_dibujo(pdf, m, titulo, pie, contador):
    fig = Figure(figsize=PAG, facecolor="white")
    _cabecera(fig, titulo)
    gs = fig.add_gridspec(1, 2, width_ratios=[3.2, 1], left=0.05, right=0.97, top=0.89, bottom=0.07)
    ax = fig.add_subplot(gs[0])
    info = fig.add_subplot(gs[1])
    info.axis("off")
    M.render_mechanism(m, ax, info)
    contador[0] += 1
    _pie(fig, pie, contador[0])
    pdf.savefig(fig)


def _pagina_figura(pdf, m, res, fn, tp, titulo, pie, contador):
    fig = Figure(figsize=PAG, facecolor="white")
    fn(m, res, tp, fig)
    fig.subplots_adjust() if False else None
    fig.suptitle(titulo, fontsize=10, color=GRIS, x=0.04, ha="left", y=0.995)
    contador[0] += 1
    _pie(fig, pie, contador[0])
    pdf.savefig(fig)


def exportar(m, res, ruta, titulo="Análisis cinemático", ver=None, barrido=None):
    """Crea el PDF. `ver` = resultado de verificacion.comprobar (si no se da, se calcula). Devuelve la ruta."""
    if not str(ruta).lower().endswith(".pdf"):
        ruta = str(ruta) + ".pdf"
    if ver is None:
        ver = VF.comprobar(m, res)
    pie = f"{titulo}  ·  {datetime.date.today().strftime('%d/%m/%Y')}"
    cont = [0]
    try:
        with PdfPages(ruta, metadata={"Title": titulo, "Subject": "Análisis cinemático de mecanismo plano",
                                      "Creator": "Dibujo de mecanismos"}) as pdf:
            _portada(pdf, m, res, ver, titulo, cont, pie)
            _pagina_dibujo(pdf, m, "Mecanismo", pie, cont)
            try:
                _paginas_texto(pdf, "Movilidad", MV.reporte(m, res["mov"] or MV.analizar(m)), pie, cont)
            except Exception as e:                                       # noqa: BLE001
                _paginas_texto(pdf, "Movilidad", f"No se pudo analizar la movilidad: {e}", pie, cont)
            _paginas_texto(pdf, "Resultados", K.reporte(m, res), pie, cont)
            _paginas_texto(pdf, "Procedimiento paso a paso", K.procedimiento(m, res), pie, cont)
            _paginas_texto(pdf, "Centros instantáneos de velocidad", K.texto_centros(m, res), pie, cont)
            for clave, tit, fn, tp in K.FIGURAS:
                _pagina_figura(pdf, m, res, fn, tp, tit, pie, cont)
            _paginas_texto(pdf, "Comprobación de resultados", VF.reporte(ver), pie, cont)
            if barrido is not None:
                import barrido as B
                for clave, tit in (("puntos", "Barrido de posición: puntos"),
                                   ("eslabones", "Barrido de posición: eslabones")):
                    fig = Figure(figsize=PAG, facecolor="white")
                    B.fig_barrido(m, barrido, fig, clave)
                    fig.suptitle(tit, fontsize=10, color=GRIS, x=0.04, ha="left", y=0.995)
                    cont[0] += 1
                    _pie(fig, pie, cont[0])
                    pdf.savefig(fig)
                _paginas_texto(pdf, "Barrido de posición (tabla)", B.reporte_barrido(m, barrido), pie, cont)
    except OSError as e:
        raise ReporteError(f"No se pudo escribir el PDF (¿está abierto en otro programa?): {e}") from e
    return ruta
