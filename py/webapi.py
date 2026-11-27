# -*- coding: utf-8 -*-
"""
Capa de conexión entre la PÁGINA WEB y el motor del programa (mecanismos.py, cinematica.py, ...).

No calcula nada por su cuenta: llama a las mismas funciones que usa la ventana de escritorio. Todo entra y sale como
JSON (texto) y las imágenes salen como PNG en base64, para que el navegador las muestre. Funciona igual en Python
normal (así se prueba) y dentro del navegador con Pyodide.

Punto de entrada único:   llamar("nombre_de_funcion", '{"param": ...}')  ->  texto JSON
"""
import base64
import io
import json
import math
import os
import tempfile

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec

import mecanismos as M
import cinematica as K
import movilidad as MV
import verificacion as VF
import proyecto as PR
import biblioteca as BIB
import pasos as PS
import barrido as B
import animacion as AN
import trenes as T
import numpy as np

ACC = "#2f6fed"
PUR = "#7c3aed"

SHORT = {k: v.split("  ")[0].split(" (")[0] for k, v in M.LINK_TYPES}
SHORT.setdefault("manivela", "Manivela")
KEY_OF = {v: k for k, v in SHORT.items()}
DESC = {
    "bancada": "Todos los puntos fijos del mecanismo (eslabón 1).",
    "barra": "Línea que conecta 2 o más puntos (inicio, fin y los intermedios que también sean de la barra).",
    "manivela": "Gira completa o solo oscila alrededor de un pivote fijo.",
    "corredera": "Su punto se mueve en línea recta sobre una superficie.",
    "corredera_guiada": "Su punto se mueve en línea recta dentro de una guía.",
    "collarin": "Se desliza a lo largo de una barra; sigue su inclinación.",
    "placa": "Polígono que conecta 3 o más puntos.",
    "barra_acodada": "Palanca en L: una sola pieza rígida doblada que pasa por 3 o más puntos (por ejemplo H–K–G).",
    "disco": "Rueda (rodamiento) pegada a otro eslabón por su centro, que rueda sin deslizar sobre una barra.",
    "soldadura": "Una barra con otra soldada (normalmente perpendicular).",
    "engrane": "Circunferencia: toda su área es el eslabón (centro y radio).",
    "leva": "Perfil «de pera»: dos círculos unidos por tangentes (o un solo círculo). Gira alrededor de su pivote.",
    "rodillo": "Seguidor de la leva: su centro es el punto B que toca el contorno (radio 0 si termina en punta).",
    "corredera_arco": "El punto se mueve sobre una circunferencia fija (guía curva) de centro fijo y radio dado.",
}


class Sesion:
    """Todo lo que el programa de escritorio guarda en la ventana: el mecanismo y los datos de captura."""

    def __init__(self):
        self.m = M.Mechanism()
        self.sent_of = {}          # punto -> trayectoria usada
        self.created = {}          # nº eslabón -> puntos creados por soldadura
        self.datos = []            # datos de entrada del análisis
        self.res = None
        self.ver = None
        self.cache_fig = {}
        self.sw = None
        self.an = None
        self.an_key = None
        self.fr = {}


S = Sesion()


# ---------------------------------------------------------------------------------------------- utilidades
def _num(s):
    try:
        return M.parse_num(s if isinstance(s, str) else str(s))
    except (ValueError, TypeError):
        return None


def _png(fig, dpi=110):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _dibujo(overlay=None, final=False, dpi=110):
    m = S.m
    if not m.points:
        fig = Figure(figsize=(8, 6), facecolor="white")
        fig.text(0.5, 0.5, "Aquí aparecerá el dibujo", ha="center", va="center", color="0.55", fontsize=16)
        return _png(fig, 80)
    if final:
        fig = Figure(figsize=(13, 7.5), facecolor="white")
        gs = GridSpec(1, 2, width_ratios=[3.2, 1], figure=fig)
        ax = fig.add_subplot(gs[0])
        info = fig.add_subplot(gs[1])
        info.axis("off")
        M.render_mechanism(m, ax, info)
        fig.tight_layout()
        return _png(fig, dpi)
    fig = Figure(figsize=(8, 6.4), facecolor="white")
    ax = fig.add_subplot(111)
    M.render_mechanism(m, ax, None, overlay or {})
    fig.tight_layout()
    return _png(fig, dpi)


def _vacio_si(s):
    return s.strip() if isinstance(s, str) else s


# ---------------------------------------------------------------------------------------------- estado general
def estado(_a=None):
    m = S.m
    pts = [{"n": q, "x": round(m.points[q][0], 6), "y": round(m.points[q][1], 6), "fijo": q in m.fixed}
           for q in m.order]
    enl = {}
    for n in range(1, (m.n_links or 0) + 1):
        d = m.links.get(n)
        t = (m.link_types[n - 1] if n - 1 < len(m.link_types) else None)
        enl[str(n)] = {"tipo": t, "tipo_txt": SHORT.get(t, "—") if t else "—", "listo": bool(d),
                       "resumen": _resumen_enlace(d) if d else ""}
    return {"unit": m.unit, "n_links": m.n_links, "link_types": m.link_types, "puntos": pts, "enlaces": enl,
            "collarines": [M.collar_text(c) for c in m.extra_collars],
            "fijos": sorted(m.fixed, key=m.order.index) if m.fixed else [],
            "units": [[a, b] for a, b in M.UNITS],
            "soportes": [[a, b] for a, b in M.SUPPORT_OPTIONS],
            "tipos": [[k, SHORT[k], DESC[k]] for k, _ in M.LINK_TYPES],
            "resumen": PR.resumen(m) if m.points else ""}


def _resumen_enlace(d):
    t = d.get("type")
    partes = []
    for k in ("pts", "ends", "bar"):
        if d.get(k):
            partes.append("–".join(d[k]))
    for k in ("pivot", "pt", "center", "c1", "c2"):
        if d.get(k):
            partes.append(str(d[k]))
    if d.get("r"):
        partes.append(f"r={M.fmt(d['r'])}")
    if t == "soldadura":
        partes += [x for x in (d.get("jn"), d.get("en")) if x]
    return ", ".join(partes)


def nuevo(_a=None):
    S.__init__()
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- pasos 1-3
def fijar_unidad(a):
    S.m.unit = a["unit"]
    return {"ok": True}


def fijar_cantidad(a):
    n = _num(a["n"])
    if n is None or int(n) != n or n < 2 or n > 30:
        return {"ok": False, "msg": "Escribe un número entero de eslabones (2 a 30)."}
    n = int(n)
    m = S.m
    m.n_links = n
    m.link_types = (m.link_types + [None] * n)[:n]
    m.links = {k: v for k, v in m.links.items() if k <= n}
    return {"ok": True}


def fijar_tipos(a):
    m = S.m
    for i, t in enumerate(a["tipos"]):
        if not t:
            return {"ok": False, "msg": f"Selecciona el tipo del eslabón {i + 1}."}
        m.link_types[i] = t
    return {"ok": True}


# ---------------------------------------------------------------------------------------------- paso 4: puntos
def _apoyo(etiqueta, ang_txt):
    ang = dict(M.SUPPORT_OPTIONS).get(etiqueta)
    if ang is None:
        ang = M.parse_angle(ang_txt)
    return ang


def colocar_primero(a):
    m = S.m
    try:
        name = M.name_parser(m)(a["nombre"].strip())
        ang = _apoyo(a["apoyo"], a.get("ang", "270"))
    except ValueError as e:
        return {"ok": False, "msg": str(e)}
    m.add_point(name, (0, 0), fixed=True, support=ang)
    return {"ok": True, "msg": f"Punto {name} colocado en (0, 0).", "png": _dibujo()}


def _sentido_line(a):
    m = S.m
    q = a.get("sref")
    if q not in m.points:
        return None
    p = m.points[q]
    off = _num(a.get("soff", ""))
    if str(a.get("sknown", "0")) == "1":
        th = _num(a.get("sangle", ""))
        if th is None or not 0 <= th <= 360:
            return None
        off = off if off is not None else 0.0
        if str(a.get("soff", "")).strip() == "":
            off = 0.0
        return ((p[0] - math.sin(math.radians(th)) * off, p[1] + math.cos(math.radians(th)) * off), th)
    if off is None:
        return None
    axis, rel = int(a.get("saxis", 0)), int(a.get("srel", 0))
    ax_ = (1.0, 0.0) if axis == 0 else (0.0, 1.0)
    nrm = (0.0, 1.0) if axis == 0 else (1.0, 0.0)
    th = ((0 if axis == 0 else 90) + (0 if rel == 0 else 90)) % 180
    v = nrm if rel == 0 else ax_
    return ((p[0] + v[0] * off, p[1] + v[1] * off), th)


def _calc_punto(a):
    """Misma lógica que compute_point() de la ventana de escritorio. Devuelve (xy|None, msg, overlay, candidatos)."""
    m = S.m
    meth = int(a.get("method", 0))
    name = (a.get("name") or "").strip()
    ov = {}
    cands = []
    if meth == 0:
        ref = a.get("ref", "")
        if ref.startswith("(0"):
            p0, refs = (0.0, 0.0), []
        elif ref in m.points:
            p0, refs = m.points[ref], [ref]
        else:
            return None, "Elige el punto de referencia.", ov, cands
        v1, v2 = _num(a.get("v1", "")), _num(a.get("v2", ""))
        if v1 is None or v2 is None:
            return None, "Captura los dos datos para ver el punto.", {"refs": refs}, cands
        if int(a.get("mode", 0)) == 0:
            if not 0 <= v1 <= 360 or v2 <= 0:
                return None, "Dirección entre 0 y 360 y distancia mayor que 0.", {"refs": refs}, cands
            xy = M.polar(p0, v1, v2)
        else:
            xy = (p0[0] + v1, p0[1] + v2)
        ov = {"refs": refs, "new": (xy, name), "from": refs}
        return xy, f"Punto en ({M.fmt(xy[0])}, {M.fmt(xy[1])})", ov, cands
    if meth == 4:
        pa, pb, L = a.get("la"), a.get("lb"), _num(a.get("llen", ""))
        refs = [q for q in (pa, pb) if q in m.points]
        if pa not in m.points or pb not in m.points:
            return None, "Elige el punto donde empieza y el punto que atraviesa.", {}, cands
        A_, B_ = m.points[pa], m.points[pb]
        d = M.dist(A_, B_)
        if pa == pb or d < 1e-9:
            return None, "Elige dos puntos distintos.", {"refs": refs}, cands
        th = M.ang_of(A_, B_)
        ov = {"refs": refs, "lines": [(A_, th, ACC)]}
        if L is None:
            return None, f"Captura la longitud total (mayor que {M.fmt(d)}).", ov, cands
        if L <= d + 1e-9:
            return None, (f"La longitud debe ser mayor que {M.fmt(d)} (distancia {pa}–{pb}) "
                          f"para que la línea atraviese {pb}."), ov, cands
        xy = M.polar(A_, th, L)
        ov["new"] = (xy, name)
        ov["from"] = [pa]
        return xy, f"Punto en ({M.fmt(xy[0])}, {M.fmt(xy[1])})", ov, cands
    if meth == 1:
        p1, p2 = a.get("p1"), a.get("p2")
        r1, r2 = _num(a.get("r1", "")), _num(a.get("r2", ""))
        refs = [q for q in (p1, p2) if q in m.points]
        if p1 not in m.points or p2 not in m.points:
            return None, "Elige los dos centros.", {}, cands
        if p1 == p2:
            return None, "Elige dos puntos distintos como centros.", {"refs": refs}, cands
        ov = {"refs": refs, "circles": []}
        if r1 and r1 > 0:
            ov["circles"].append((m.points[p1], r1, ACC))
        if r2 and r2 > 0:
            ov["circles"].append((m.points[p2], r2, PUR))
        if not (r1 and r2 and r1 > 0 and r2 > 0):
            return None, "Captura los dos radios.", ov, cands
        res = M.circle_circle(m.points[p1], r1, m.points[p2], r2)
        if not res:
            return None, "Las circunferencias no se cortan con esos radios; ajusta un radio.", ov, cands
        if len(res) == 2:
            res, labs = M.sort_vertical(res)
        else:
            labs = ("Único",)
        cands = [(xy, lab.capitalize()) for xy, lab in zip(res, labs)]
    elif meth == 2:
        ln = _sentido_line(a)
        c, r = a.get("scenter"), _num(a.get("srad", ""))
        ov = {"refs": [q for q in (a.get("sref"), c) if q in m.points]}
        if ln is None:
            return None, "Completa los datos de la trayectoria.", ov, cands
        ov["lines"] = [(ln[0], ln[1], ACC)]
        if c not in m.points:
            return None, "Elige el centro de la circunferencia.", ov, cands
        if not r or r <= 0:
            return None, "Captura el radio.", ov, cands
        ov["circles"] = [(m.points[c], r, PUR)]
        res = M.line_circle(ln[0], ln[1], m.points[c], r)
        if not res:
            return None, "La trayectoria no toca la circunferencia; ajusta el radio.", ov, cands
        if len(res) == 2:
            if abs(math.cos(math.radians(ln[1]))) >= abs(math.sin(math.radians(ln[1]))):
                res = sorted(res, key=lambda p: -p[0])
                labs = ("Derecha", "Izquierda")
            else:
                res = sorted(res, key=lambda p: -p[1])
                labs = ("Superior", "Inferior")
        else:
            labs = ("Único",)
        cands = list(zip(res, labs))
    else:                                                    # tangente
        c, o, r = a.get("tc"), a.get("to"), _num(a.get("tr", ""))
        refs = [q for q in (c, o) if q in m.points]
        if c not in m.points or o not in m.points:
            return None, "Elige el centro y el punto de salida.", {}, cands
        if c == o:
            return None, "Elige un punto de salida distinto al centro.", {"refs": refs}, cands
        ov = {"refs": refs}
        if not r or r <= 0:
            return None, "Captura el radio.", ov, cands
        ov["circles"] = [(m.points[c], r, PUR)]
        C_, P_ = m.points[c], m.points[o]
        d = M.dist(C_, P_)
        if d <= r + 1e-9:
            return None, (f"{o} debe quedar fuera de la circunferencia (está a {M.fmt(d)} del centro); "
                          f"ajusta el radio."), ov, cands
        th = M.ang_of(C_, P_)
        al = math.degrees(math.acos(min(1.0, r / d)))
        res, labs = M.sort_vertical([M.polar(C_, th + al, r), M.polar(C_, th - al, r)])
        cands = [(xy, lab.capitalize()) for xy, lab in zip(res, labs)]
    pick = min(int(a.get("pick", 0)), len(cands) - 1)
    if pick < 0:
        pick = 0
    xy = cands[pick][0]
    ov["cands"] = [(c_xy, f"{i + 1} · {lab}", i == pick) for i, (c_xy, lab) in enumerate(cands)]
    if meth == 3:
        P_ = m.points[a.get("to")]
        ov["lines"] = [(P_, M.ang_of(P_, xy), ACC)]
        if int(a.get("thow", 0)) == 1:
            dd = _num(a.get("tdist", ""))
            if dd is None or dd <= 0:
                return None, (f"Captura la distancia sobre la tangente (el punto de tangencia está a "
                              f"{M.fmt(M.dist(P_, xy))})."), ov, cands
            xy = M.polar(P_, M.ang_of(P_, xy), dd)
            return xy, f"Punto sobre la tangente {cands[pick][1].lower()}  ({M.fmt(xy[0])}, {M.fmt(xy[1])})", ov, cands
    return xy, f"Elegido: {cands[pick][1]}  ({M.fmt(xy[0])}, {M.fmt(xy[1])})", ov, cands


def vista_punto(a):
    xy, msg, ov, cands = _calc_punto(a)
    if xy is not None and int(a.get("method", 0)) != 0:
        ov["new"] = (xy, (a.get("name") or "").strip())
        ov["from"] = ov.get("refs", [])
    return {"ok": xy is not None, "msg": msg, "png": _dibujo(ov),
            "cands": [{"i": i, "lab": lab, "x": M.fmt(c[0]), "y": M.fmt(c[1])} for i, (c, lab) in enumerate(cands)]}


def agregar_punto(a):
    m = S.m
    xy, msg, ov, cands = _calc_punto(a)
    if xy is None:
        return {"ok": False, "msg": msg}
    try:
        name = M.name_parser(m)((a.get("name") or "").strip())
    except ValueError as e:
        return {"ok": False, "msg": str(e)}
    fijo = str(a.get("kind", "0")) == "1"
    apoyo = None
    if fijo:
        try:
            apoyo = _apoyo(a.get("sup", ""), a.get("supang", "270"))
        except ValueError as e:
            return {"ok": False, "msg": str(e)}
    m.add_point(name, xy, fijo, apoyo)
    meth = int(a.get("method", 0))
    if meth == 2:
        ln = _sentido_line(a)
        m.sentidos.append(ln)
        S.sent_of[name] = ln
    elif meth == 3:
        m.guides.append((name, m.points[a["to"]], xy))
    elif meth == 4:
        m.guides.append((name, m.points[a["la"]], xy))
    return {"ok": True, "msg": f"✓ Punto {name} agregado en ({M.fmt(xy[0])}, {M.fmt(xy[1])}).", "nombre": name,
            "siguiente": _siguiente_nombre(), "png": _dibujo()}


def deshacer_punto(_a=None):
    m = S.m
    if len(m.order) <= 1:
        return {"ok": False, "msg": "No se puede deshacer el primer punto."}
    last = m.order[-1]
    m.remove_point(last)
    ln = S.sent_of.pop(last, None)
    if ln in m.sentidos:
        m.sentidos.remove(ln)
    return {"ok": True, "msg": f"Se eliminó el punto {last}.", "siguiente": _siguiente_nombre(), "png": _dibujo()}


def _siguiente_nombre():
    usados = {n.lower() for n in S.m.order}
    for c in "ABCDEFGHIJKLMNPQRSTUVWXYZ":
        if c.lower() not in usados:
            return c
    return ""


def siguiente_nombre(_a=None):
    return {"nombre": _siguiente_nombre()}


# ---------------------------------------------------------------------------------------------- paso 5: eslabones
def _armar_eslabon(n, A):
    """Misma validación que collect_link() de la ventana de escritorio. A = diccionario con los campos del formulario."""
    m = S.m
    t = m.link_types[n - 1]
    P = m.points

    def need(q, que):
        if q not in P:
            raise ValueError(f"Elige {que}.")
        return q

    def g(k, d=""):
        v = A.get(k, d)
        return v.strip() if isinstance(v, str) else v

    if t == "bancada":
        return {"type": t}
    if t == "barra":
        a, b = need(g("a"), "el inicio de la barra"), need(g("b"), "el fin de la barra")
        if a == b:
            raise ValueError("El inicio y el fin deben ser puntos distintos.")
        mids = [q for q in A.get("mids", []) if q in P and q not in (a, b)]
        mids = sorted(mids, key=m.order.index)
        return {"type": t, "pts": [a, b] + mids}
    if t == "manivela":
        piv = need(g("pivot"), "el pivote")
        ends = [e for e in A.get("ends", []) if e != piv and e in P]
        if not ends:
            raise ValueError("Selecciona al menos un extremo (distinto del pivote).")
        return {"type": t, "pivot": piv, "ends": ends}
    if t in ("corredera", "corredera_guiada"):
        pt = need(g("pt"), "el punto")
        d = int(g("dir", 0) or 0)
        if d == 2:
            ang = _num(g("ang"))
            if ang is None or not 0 <= ang <= 360:
                raise ValueError("Escribe un ángulo entre 0 y 360.")
        else:
            ang = 0.0 if d == 0 else 90.0
        return {"type": t, "pt": pt, "angle": ang}
    if t == "collarin":
        pt = need(g("pt"), "el punto del collarín")
        b1, b2 = need(g("b1"), "el extremo 1"), need(g("b2"), "el extremo 2")
        if b1 == b2:
            raise ValueError("Elige dos extremos distintos.")
        return {"type": t, "pt": pt, "bar": [b1, b2]}
    if t in ("placa", "barra_acodada"):
        pts = [q for q in A.get("pts", []) if q in P]
        if len(pts) < 3:
            raise ValueError("La placa necesita al menos 3 vértices." if t == "placa"
                             else "La barra acodada necesita al menos 3 puntos.")
        return {"type": t, "pts": pts}
    if t == "disco":
        c = need(g("pt"), "el centro del disco")
        r = _num(g("r"))
        if r is None or r <= 0:
            raise ValueError("Escribe el radio del disco (mayor que 0).")
        b1, b2 = need(g("b1"), "el punto 1 de la barra"), need(g("b2"), "el punto 2 de la barra")
        if b1 == b2:
            raise ValueError("Elige dos puntos distintos para la barra.")
        return {"type": t, "center": c, "r": r, "bar": [b1, b2]}
    if t == "engrane":
        c = need(g("c"), "el centro del engrane")
        how = int(g("how", 0) or 0)
        if how == 2:
            q = need(g("thru"), "el punto por el que pasa la circunferencia")
            r = M.dist(P[c], P[q])
            if r < 1e-9:
                raise ValueError("Ese punto está en el centro; elige otro.")
        else:
            v = _num(g("size"))
            if v is None or v <= 0:
                raise ValueError("Escribe el radio" if how == 0 else "Escribe el diámetro")
            r = v if how == 0 else v / 2
        return {"type": t, "center": c, "r": r}
    if t == "leva":
        piv = need(g("pivot"), "el pivote de la leva")
        c1 = need(g("c1"), "el centro del círculo 1")
        r1 = _num(g("r1"))
        if r1 is None or r1 <= 0:
            raise ValueError("Escribe el radio del círculo 1 (mayor que 0).")
        c2 = g("c2")
        r2 = None
        if c2:
            need(c2, "el centro del círculo 2 (o déjalo vacío)")
            r2 = _num(g("r2"))
            if r2 is None or r2 <= 0:
                raise ValueError("Escribe el radio del círculo 2 (mayor que 0).")
            if c2 == c1:
                raise ValueError("Los dos círculos deben tener centros distintos.")
        try:
            roller = int(g("roller"))
        except ValueError:
            raise ValueError("Elige el eslabón que es el rodillo (debe ser de tipo «Rodillo»).") from None
        if not 1 <= roller <= m.n_links or m.link_types[roller - 1] != "rodillo":
            raise ValueError(f"El eslabón {roller} no es de tipo «Rodillo».")
        if c1 == piv and not c2:
            raise ValueError("Una leva circular con el centro en el pivote no mueve al seguidor: "
                             "pon el círculo descentrado o agrega un segundo círculo.")
        return {"type": t, "pivot": piv, "c1": c1, "r1": r1, "c2": c2 or None, "r2": r2, "roller": roller}
    if t == "rodillo":
        pt = need(g("pt"), "el centro del rodillo")
        r = _num(g("r"))
        if r is None or r < 0:
            raise ValueError("Escribe el radio del rodillo (0 si el seguidor termina en punta).")
        return {"type": t, "pt": pt, "r": r}
    if t == "corredera_arco":
        pt = need(g("pt"), "el punto de la corredera")
        cen = need(g("cen"), "el centro de la guía")
        if cen == pt:
            raise ValueError("El centro de la guía debe ser otro punto.")
        if cen not in m.fixed:
            raise ValueError(f"El centro {cen} de la guía debe ser un punto fijo.")
        rr = _num(g("rad")) if g("rad") else M.dist(P[pt], P[cen])
        if rr is None or rr <= 0:
            raise ValueError("Escribe un radio mayor que 0.")
        if abs(M.dist(P[pt], P[cen]) - rr) > 1e-3 * rr:
            raise ValueError(f"{pt} está a {M.fmt(M.dist(P[pt], P[cen]))} de {cen}, pero el radio es {M.fmt(rr)}: "
                             "mueve el punto sobre la circunferencia (o deja el radio vacío).")
        return {"type": t, "pt": pt, "center": cen, "r": rr}
    if t == "soldadura":
        b1, b2 = need(g("b1"), "el punto 1 de la barra"), need(g("b2"), "el punto 2 de la barra")
        if b1 == b2:
            raise ValueError("Elige dos puntos distintos para la barra.")
        ref = int(g("ref", 0) or 0)
        bar = [b1, b2] if ref == 0 else [b2, b1]
        L = M.dist(P[b1], P[b2])
        d1, d2 = _num(g("d1")), _num(g("d2"))
        if d1 is None or not 0 <= d1 <= L + 1e-9:
            raise ValueError(f"La distancia a la soldadura debe estar entre 0 y {M.fmt(L)}.")
        if d2 is None or d2 <= 0:
            raise ValueError("Escribe el largo de la barra soldada.")
        a_, b_ = P[bar[0]], P[bar[1]]
        ux, uy = (b_[0] - a_[0]) / L, (b_[1] - a_[1]) / L
        J = (a_[0] + ux * d1, a_[1] + uy * d1)
        sg = 1 if int(g("side", 0) or 0) == 0 else -1
        E = (J[0] - uy * sg * d2, J[1] + ux * sg * d2)
        jn = g("jn") if str(g("hasj", 0)) in ("1", "True", "true") else None
        en = g("en") if str(g("hase", 0)) in ("1", "True", "true") else None
        taken = list(S.created.get(n, []))
        for nm, lab in ((jn, "la unión"), (en, "el extremo")):
            if nm is not None:
                if not nm:
                    raise ValueError(f"Escribe el nombre de {lab}.")
                if nm.lower() in [q.lower() for q in P if q not in taken] or nm.isdigit() or " " in nm:
                    raise ValueError(f"El nombre «{nm}» no es válido o ya existe.")
        if jn and en and jn.lower() == en.lower():
            raise ValueError("Los dos puntos nuevos necesitan nombres distintos.")
        return {"type": t, "bar": bar, "J": J, "E": E, "jn": jn, "en": en, "created": []}
    raise ValueError("Tipo desconocido")


def _refs_enlace(d):
    refs = []
    for k in ("pts", "ends", "bar"):
        refs += d.get(k, [])
    for k in ("pivot", "pt", "center", "c1", "c2", "cen"):
        if d.get(k):
            refs.append(d[k])
    return refs


def vista_eslabon(a):
    n = int(a["n"])
    m = S.m
    previo = m.links.get(n)
    try:
        d = _armar_eslabon(n, a["campos"])
        ok, msg = True, "Vista previa actualizada."
    except ValueError as e:
        d, ok, msg = None, False, str(e)
    # la vista previa NO modifica el mecanismo (se conserva lo ya confirmado)
    if d is not None:
        m.links[n] = d
    png = _dibujo({"refs": _refs_enlace(d) if d else [], "segs": []})
    if d is not None:
        if previo is None:
            m.links.pop(n, None)
        else:
            m.links[n] = previo
    return {"ok": ok, "msg": msg, "png": png}


def confirmar_eslabon(a):
    n = int(a["n"])
    m = S.m
    try:
        d = _armar_eslabon(n, a["campos"])
    except ValueError as e:
        if a.get("estricto", True):
            return {"ok": False, "msg": str(e)}
        m.links.pop(n, None)
        return {"ok": True}
    if d["type"] == "soldadura":
        for nm in S.created.get(n, []):
            m.remove_point(nm)
        creados = []
        for nm, xy in ((d["jn"], d["J"]), (d["en"], d["E"])):
            if nm:
                m.add_point(nm, xy)
                creados.append(nm)
        S.created[n] = creados
        d["created"] = creados
    m.links[n] = d
    return {"ok": True, "png": _dibujo()}


def datos_eslabon(a):
    """Valores ya capturados del eslabón (para volver a mostrarlos en el formulario)."""
    n = int(a["n"])
    d = S.m.links.get(n)
    return {"d": json.loads(json.dumps(d, default=list)) if d else None, "tipo": S.m.link_types[n - 1]}


# ---------------------------------------------------------------------------------------------- paso 6: collarines
def opciones_collarin(a):
    m = S.m
    pt, b1, b2 = a.get("pt", ""), a.get("b1", ""), a.get("b2", "")
    guia = (b1, b2) if b1 in m.points and b2 in m.points else None
    ops = [str(n) for n in M.links_through(m, pt, guia)] if pt in m.points else []
    segs = [(m.points[b1], m.points[b2])] if guia and b1 != b2 else []
    ov = {"refs": [q for q in (pt, b1, b2) if q in m.points], "segs": segs}
    return {"opciones": ops, "png": _dibujo(ov)}


def agregar_collarin(a):
    m = S.m
    soldado = str(a.get("tipo", "0")) == "1"
    link = int(a["link"]) if soldado and str(a.get("link", "")).isdigit() else None
    ok, msg = M.collar_add(m, a.get("pt", ""), (a.get("b1", ""), a.get("b2", "")),
                           "soldado" if soldado else "pasador", link)
    return {"ok": ok, "msg": ("✓ " + msg) if ok else msg, "png": _dibujo(), "lista": [M.collar_text(c) for c in m.extra_collars]}


def quitar_collarin(_a=None):
    c = M.collar_quitar_ultimo(S.m)
    if not c:
        return {"ok": False, "msg": "No hay collarines."}
    return {"ok": True, "msg": f"Se quitó el collarín en {c['pt']}.", "png": _dibujo(),
            "lista": [M.collar_text(x) for x in S.m.extra_collars]}


# ---------------------------------------------------------------------------------------------- dibujo y proyectos
def dibujo(a=None):
    a = a or {}
    return {"png": _dibujo(final=bool(a.get("final")), dpi=int(a.get("dpi", 110)))}


def ejemplos(_a=None):
    return {"lista": [{"clave": k, "nombre": v["nombre"], "descripcion": v["descripcion"]}
                      for k, v in BIB.EJEMPLOS.items()]}


def cargar_ejemplo(a):
    m, an = BIB.cargar(a["clave"])
    S.__init__()
    S.m = m
    S.m._analisis = an
    S.datos = [dict(d) for d in (an or {}).get("datos", [])]
    return {"ok": True, "resumen": PR.resumen(m)}


def guardar_proyecto(_a=None):
    m = S.m
    if not m.points:
        return {"ok": False, "msg": "Aún no hay nada que guardar."}
    m._analisis = {"datos": [dict(d) for d in S.datos]}
    ruta = os.path.join(tempfile.gettempdir(), "proyecto.json")
    try:
        PR.guardar(m, ruta, m._analisis, {"sent_of": dict(S.sent_of), "created": dict(S.created)})
    except PR.ProyectoError as e:
        return {"ok": False, "msg": str(e)}
    with open(ruta, "r", encoding="utf-8") as fh:
        return {"ok": True, "texto": fh.read()}


def abrir_proyecto(a):
    ruta = os.path.join(tempfile.gettempdir(), "abrir.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(a["texto"])
    try:
        m, an, app = PR.cargar(ruta)
    except PR.ProyectoError as e:
        return {"ok": False, "msg": str(e)}
    S.__init__()
    S.m = m
    S.m._analisis = an
    S.datos = [dict(d) for d in (an or {}).get("datos", [])]
    app = app or {}
    S.sent_of = dict(app.get("sent_of") or {})
    S.created = dict(app.get("created") or {})
    faltan = [n for n in range(1, m.n_links + 1) if n not in m.links]
    if faltan or not m.n_links:
        paso = 4 if (m.n_links and all(m.link_types)) else 3
        return {"ok": True, "resumen": PR.resumen(m), "paso": paso, "enlace": faltan[0] if faltan else 1}
    return {"ok": True, "resumen": PR.resumen(m), "paso": 6, "enlace": m.n_links}


# ---------------------------------------------------------------------------------------------- cinemática
def _modelo():
    m = S.m
    m.collar_soldado = dict(getattr(m, "collar_soldado", None) or {})
    m.gear_keyed = [tuple(p) for p in (getattr(m, "gear_keyed", None) or [])]
    mod = K.build(m)
    return m, mod


def _texto_dof():
    m = S.m
    try:
        M_, d_, a_ = K.diagnostico(m)
    except K.KinError as e:
        return str(e), True
    t = (f"Movilidad (Grübler): M = {M_}.  Grados de libertad de esta posición: {d_}. "
         f"Debes dar {d_} dato(s) de entrada independiente(s) (por ejemplo ω de la manivela).")
    mal = False
    if a_["notas"]:
        t += "\n⚠ " + a_["notas"][0]
        mal = d_ > M_ >= 1
    return t, mal


def _mov_texto():
    try:
        return MV.reporte(S.m, MV.analizar(S.m))
    except Exception as e:                                           # noqa: BLE001
        return f"No se pudo analizar la movilidad: {e}"


def _texto_dato(d):
    m = S.m
    if d["tipo"] == "omega":
        w, al = d["w"], d["alfa"]
        return (f"ω{d['eslabon']} = {K._g(abs(w))} rad/s {K._sentido(w)}   α = {K._g(abs(al))} rad/s²"
                + ("  (supuesta 0)" if d.get("alfa_supuesta") else ""))
    (v, ang), (a, anga) = d["v"], d["a"]
    return (f"V{d['punto']} = {K._g(v)} {m.unit}/s ∠{K._g(ang)}°   a = {K._g(a)} {m.unit}/s² ∠{K._g(anga)}°"
            + ("  (supuesta 0)" if d.get("a_supuesta") else ""))


def cin_info(_a=None):
    """Lo que necesita la pantalla de cinemática: listas de eslabones/puntos, collarines con candidatos, engranes."""
    try:
        m, mod = _modelo()
        K.diagnostico(m, mod)
    except K.KinError as e:
        return {"ok": False, "msg": str(e)}
    if not mod.bnums:
        return {"ok": False, "msg": "No hay eslabones rígidos que analizar."}
    con_cands = []
    for c in mod.collars:
        if mod.collar_cands.get(c[0]) and c[0] not in [x[0] for x in con_cands]:
            con_cands.append((c[0], mod.collar_cands[c[0]]))
    dof_txt, mal = _texto_dof()
    return {"ok": True, "dof": dof_txt, "dof_mal": mal, "movilidad": _mov_texto(),
            "eslabones": [{"n": n, "txt": f"{n} – {K._tipo_corto(m.links[n]['type'])}"} for n in mod.bnums],
            "puntos": list(mod.pts), "unit": m.unit,
            "collarines": [{"pt": q, "cands": list(cs),
                            "sel": (m.collar_soldado.get(q) if m.collar_soldado.get(q) in cs else None)}
                           for q, cs in con_cands],
            "engranes": [{"a": n1, "b": n2, "unidos": (n1, n2) in m.gear_keyed}
                         for n1, n2 in mod.gear_info["coaxiales"]],
            "datos": [_texto_dato(d) for d in S.datos]}


def cin_config(a):
    m = S.m
    m.collar_soldado = {q: int(v) for q, v in (a.get("soldados") or {}).items() if v}
    m.gear_keyed = [tuple(int(x) for x in p) for p in (a.get("unidos") or [])]
    t, mal = _texto_dof()
    return {"dof": t, "dof_mal": mal, "movilidad": _mov_texto()}


def cin_agregar(a):
    try:
        if a["tipo"] == "omega":
            if not a.get("esl"):
                raise ValueError("elige un eslabón")
            n = int(a["esl"])
            w = _num(a.get("w", ""))
            if w is None:
                raise ValueError("escribe ω")
            w = abs(w)
            w = w * 2 * math.pi / 60 if a.get("unidad") == "rpm" else w
            w *= 1 if a.get("sw", "anti") == "anti" else -1
            sup = str(a.get("al", "")).strip() == ""
            al = _num(a.get("al") or "0")
            if al is None:
                raise ValueError("α no es un número")
            al = abs(al) * (1 if a.get("sa", "anti") == "anti" else -1)
            S.datos.append({"tipo": "omega", "eslabon": n, "w": w, "alfa": al, "alfa_supuesta": sup})
        else:
            if not a.get("pt"):
                raise ValueError("elige un punto")
            v = _num(a.get("v", ""))
            if v is None:
                raise ValueError("escribe la velocidad")
            ang = _num(a.get("ang") or "0")
            sup = str(a.get("a", "")).strip() == ""
            ac = _num(a.get("a") or "0")
            anga = _num(a.get("anga") or "0")
            if ang is None or ac is None or anga is None:
                raise ValueError("hay un valor que no es número")
            S.datos.append({"tipo": "punto", "punto": a["pt"], "v": (abs(v), ang), "a": (abs(ac), anga),
                            "a_supuesta": sup})
    except ValueError as e:
        return {"ok": False, "msg": f"✗ {e}"}
    S.m._analisis = {"datos": [dict(d) for d in S.datos]}
    return {"ok": True, "datos": [_texto_dato(d) for d in S.datos]}


def cin_quitar(_a=None):
    if S.datos:
        S.datos.pop()
    S.m._analisis = {"datos": [dict(d) for d in S.datos]}
    return {"datos": [_texto_dato(d) for d in S.datos]}


def cin_calcular(_a=None):
    m = S.m
    if not S.datos:
        return {"ok": False, "msg": "✗ Agrega al menos un dato."}
    try:
        res = K.resolver(m, S.datos)
    except K.KinError as e:
        return {"ok": False, "msg": f"✗ {e}"}
    S.res = res
    S.ver = VF.comprobar(m, res)
    S.cache_fig = {}
    extra = "   " + VF.veredicto(S.ver)
    avisos = list(res["supuestos"]) + list(res["avisos"])
    if avisos or not S.ver["ok"]:
        msg, nivel = "✓ Calculado.   ⚠ " + "   ⚠ ".join(avisos) + extra, ("mal" if not S.ver["ok"] else "aviso")
    else:
        msg, nivel = "✓ Calculado." + extra, "ok"
    return {"ok": True, "msg": msg, "nivel": nivel,
            "resultados": K.reporte(m, res), "procedimiento": K.procedimiento(m, res),
            "centros": K.texto_centros(m, res), "comprobacion": VF.reporte(S.ver),
            "movilidad": _mov_texto(),
            "figuras": [{"clave": c, "titulo": t} for c, t, _f, _tp in K.FIGURAS],
            "pasos": {tp: PS.titulos(m, res, tp) for tp in ("v", "a")}}


def cin_figura(a):
    if S.res is None:
        return {"ok": False, "msg": "Primero calcula."}
    clave = a["clave"]
    if clave not in S.cache_fig:
        for c, _t, fn, tp in K.FIGURAS:
            if c == clave:
                fig = Figure(figsize=(13, 7.5), facecolor="white")
                fn(S.m, S.res, tp, fig)
                S.cache_fig[clave] = _png(fig, int(a.get("dpi", 100)))
                break
        else:
            return {"ok": False, "msg": "Figura desconocida."}
    return {"ok": True, "png": S.cache_fig[clave]}


def cin_paso(a):
    if S.res is None:
        return {"ok": False, "msg": "Primero calcula."}
    tp, k = a["tipo"], int(a["k"])
    clave = f"paso_{tp}_{k}"
    if clave not in S.cache_fig:
        fig = Figure(figsize=(13, 7.5), facecolor="white")
        PS.fig_paso(S.m, S.res, k, tp, fig)
        S.cache_fig[clave] = _png(fig, int(a.get("dpi", 100)))
    return {"ok": True, "png": S.cache_fig[clave]}


def cin_pdf(_a=None):
    if S.res is None:
        return {"ok": False, "msg": "Primero calcula."}
    import reporte_pdf as RP
    ruta = os.path.join(tempfile.gettempdir(), "reporte.pdf")
    try:
        RP.exportar(S.m, S.res, ruta, titulo="Análisis cinemático", ver=S.ver, barrido=None)
    except (RP.ReporteError, K.KinError) as e:
        return {"ok": False, "msg": str(e)}
    with open(ruta, "rb") as fh:
        return {"ok": True, "b64": base64.b64encode(fh.read()).decode("ascii")}



# ---------------------------------------------------------------------------------------------- barrido y animación
def bar_info(_a=None):
    try:
        m, mod = _modelo()
        dof = K.grados_libertad(m, mod)
    except K.KinError as e:
        return {"ok": False, "msg": str(e)}
    return {"ok": True, "dof": dof, "unit": m.unit,
            "eslabones": [{"n": n, "txt": f"{n} – {K._tipo_corto(m.links[n]['type'])}", "ang": round(B.angulo_eslabon(m, mod, n), 4)}
                          for n in mod.bnums],
            "correderas": [q for q, _a, _n in mod.sliders],
            "moviles": [q for q in mod.pts if q not in m.fixed]}


def bar_calcular(a):
    m = S.m
    try:
        m.collar_soldado = dict(getattr(m, "collar_soldado", None) or {})
        pasos = int(_num(a.get("n", "73")))
        if pasos < 3 or pasos > 2000:
            raise ValueError("el número de posiciones debe estar entre 3 y 2000")
        d0, d1, w = _num(a.get("d0", "")), _num(a.get("d1", "")), _num(a.get("w", ""))
        if None in (d0, d1, w):
            raise ValueError("completa ángulo inicial, final y velocidad")
        al = _num(a.get("al") or "0") or 0.0
        if a["kind"] == "omega":
            horario = a.get("sent") == "horario"
            w = abs(w) * (2 * math.pi / 60 if a.get("unidad") == "rpm" else 1) * (-1 if horario else 1)
            d0, d1 = B.orientar(d0, d1, horario)
            drv = {"kind": "omega", "eslabon": int(a["esl"]), "w": w, "alfa": al}
            if a.get("seg"):
                w2 = _num(a.get("w2") or "0") or 0.0
                drv["segunda"] = {"eslabon": int(a["seg"]), "w": w2 * (2 * math.pi / 60 if a.get("unidad") == "rpm" else 1), "alfa": 0.0}
        else:
            drv = {"kind": "slider", "punto": a["pt"], "v": w, "a": al}
        sw = B.barrer(m, drv, d0, d1, pasos)
    except (ValueError, K.KinError, B.BarridoError) as e:
        return {"ok": False, "msg": f"✗ {e}"}
    S.sw, S.an, S.an_key, S.fr = sw, None, None, {}
    figs = {}
    for k in ("puntos", "eslabones"):
        fig = Figure(figsize=(13, 7.5), facecolor="white")
        B.fig_barrido(m, sw, fig, k)
        figs[k] = _png(fig, 90)
    try:
        n = _animador({}).n_cuadros()
    except AN.AnimacionError as e:
        n = 0
    av = list(sw["avisos"])
    return {"ok": True, "msg": "✓ Barrido listo." + ("   ⚠ " + "   ⚠ ".join(av) if av else ""), "nivel": "aviso" if av else "ok",
            "reporte": B.reporte_barrido(m, sw), "figs": figs, "n_cuadros": n,
            "moviles": [q for q in sw["pts"] if q not in m.fixed]}


def _animador(o):
    key = (o.get("punto") or "", bool(o.get("tray", True)), bool(o.get("v", True)), bool(o.get("a", False)))
    if S.an is None or S.an_key != key:
        fig = Figure(figsize=(9, 7.2), dpi=80, facecolor="white")
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        FigureCanvasAgg(fig)
        S.an = AN.Animador(S.m, S.sw, fig, punto=o.get("punto") or None, trayectorias=key[1], ver_v=key[2], ver_a=key[3])
        S.an_key, S.fr = key, {}
    return S.an


def bar_cuadro(a):
    if S.sw is None:
        return {"ok": False, "msg": "Primero haz el barrido."}
    try:
        an = _animador(a)
    except AN.AnimacionError as e:
        return {"ok": False, "msg": str(e)}
    k = int(a["k"])
    if k not in S.fr:
        an.dibujar(k)
        S.fr[k] = _png(an.fig, 80)
    return {"ok": True, "png": S.fr[k], "n": an.n_cuadros(), "punto": an.punto}


def bar_csv(_a=None):
    if S.sw is None:
        return {"ok": False, "msg": "Primero haz el barrido."}
    ruta = os.path.join(tempfile.gettempdir(), "barrido.csv")
    B.csv_barrido(S.sw, ruta)
    with open(ruta, "r", encoding="utf-8") as fh:
        return {"ok": True, "texto": fh.read()}


def bar_gif(a):
    if S.sw is None:
        return {"ok": False, "msg": "Primero haz el barrido."}
    ruta = os.path.join(tempfile.gettempdir(), "animacion.gif")
    try:
        AN.guardar_gif(S.m, S.sw, ruta, fps=15, punto=a.get("punto") or None, trayectorias=bool(a.get("tray", True)),
                       ver_v=bool(a.get("v", True)), ver_a=bool(a.get("a", False)), ancho=560, cada=a.get("cada"))
    except AN.AnimacionError as e:
        return {"ok": False, "msg": str(e)}
    with open(ruta, "rb") as fh:
        return {"ok": True, "b64": base64.b64encode(fh.read()).decode("ascii")}


# ---------------------------------------------------------------------------------------------- trenes de engranes
class SesionTren:
    def __init__(self):
        self.t = T.nuevo()
        self.res = None
        self.a3 = None
        self.k3 = None
        self.f3 = {}


TS = SesionTren()


def _tren_vp(e, n_rpm):
    u = next((d["unidad_v"] for d in TS.t["datos"] if d.get("unidad_v")), "cm/s")
    v = T.v_periferica(TS.t, e, n_rpm, u)
    return "" if v is None else f"{v:.5g} {u}"


def _tren_estado():
    t, g = TS.t, TS.t["engranes"]
    cons = []
    for c in t["conexiones"]:
        try:
            s = T.signo_contacto(t, c)[1] if c["tipo"] != "unidos" else "mismo eje, misma velocidad"
        except Exception:                                                # noqa: BLE001
            s = ""
        cons.append(f"{c['tipo']}  {c['i']} – {c['j']}   {s}")
    u = t.get("unidad", "rpm")
    b = t["brazo"]
    return {"engranes": [{"n": n, "txt": f"{n}: {e['N']} dientes · {e['tipo']} · eje {e['eje']} · {e['montaje']}"
                          + (f" · {e['forma']}" if e.get("forma") else "") + (f" · D={e['D']:g}" if e.get("D") else "")}
                         for n, e in sorted(g.items())],
            "conexiones": cons,
            "brazo": f"Brazo {b['n']} sobre el eje {b['eje']}" if b else "Sin brazo: tren ordinario",
            "datos": [f"elemento {d['elemento']}:  {d['valor']:g} {d.get('unidad_v', u)}" + ("  (fijo)" if d["valor"] == 0 else "")
                      for d in t["datos"]],
            "elementos": [str(e) for e in T.elementos(t)], "unidad_long": t.get("unidad_long", "cm"),
            "formas": list(T.FORMAS), "posiciones": list(T.POSICIONES), "long": list(T.LONG_CM), "vel": list(T.VEL_CM_S),
            "vistas": list(T.VISTAS_3D)}


def _tren_fig2d():
    fig = Figure(figsize=(12, 7), facecolor="white")
    try:
        T.fig_tren(TS.t, TS.res, fig)
    except Exception:                                                    # noqa: BLE001
        fig.clear()
        fig.text(0.5, 0.5, "Agrega engranes y conexiones para ver el diagrama", ha="center", va="center", color="0.5")
    return _png(fig, 90)


def _tren_todo(extra=None):
    out = {"ok": True, "est": _tren_estado(), "png": _tren_fig2d()}
    if TS.res:
        t, b = TS.t, TS.t["brazo"]
        out["proc"] = T.procedimiento(t, TS.res)
        out["tabla"] = [{"e": (f"brazo {e}" if b and e == b["n"] else f"engrane {e}"),
                         "N": t["engranes"][e]["N"] if e in t["engranes"] else "—", "rpm": f"{TS.res['n'][e]:.5g}",
                         "rad": f"{TS.res['n'][e] * 0.10471975511965977:.5g}", "sent": T._sentido(TS.res["n"][e]),
                         "v": _tren_vp(e, TS.res["n"][e])} for e in TS.res["elems"]]
    out.update(extra or {})
    return out


def _tren_try(f):
    try:
        r = f()
        TS.res = None if r != "keep" else TS.res
        return _tren_todo()
    except T.TrenError as e:
        return {"ok": False, "msg": str(e), "est": _tren_estado()}
    except (ValueError, TypeError) as e:
        return {"ok": False, "msg": f"Revisa los datos escritos ({e}).", "est": _tren_estado()}


def tren_estado(_a=None):
    return _tren_todo()


def tren_nuevo(_a=None):
    TS.__init__()
    return _tren_todo()


def tren_ejemplos(_a=None):
    return {"lista": [{"clave": k, "nombre": v["nombre"]} for k, v in T.EJEMPLOS.items()]}


def tren_ejemplo(a):
    TS.__init__()
    TS.t = T.EJEMPLOS[a["clave"]]["construir"]()
    return tren_calcular()


def tren_engrane(a):
    def f():
        t = TS.t
        try:
            N = int(float(a["N"]))
        except (TypeError, ValueError):
            raise T.TrenError("Escribe el número de dientes (entero).")
        num = a.get("num")
        if num in (None, ""):
            usados = set(t["engranes"]) | ({t["brazo"]["n"]} if t["brazo"] else set())
            num = 2
            while num in usados:
                num += 1
        num = int(num)
        if num in t["engranes"] or (t["brazo"] and t["brazo"]["n"] == num):
            raise T.TrenError(f"El número {num} ya está usado.")
        if N <= 0:
            raise T.TrenError("Los dientes deben ser mayores que 0.")
        e = {"N": N, "tipo": a["tipo"], "eje": (a.get("eje") or "A").strip().upper(), "montaje": a["montaje"]}
        if a.get("forma", "recto") != "recto":
            e["forma"] = a["forma"]
        if a.get("D") not in (None, ""):
            Dv = float(str(a["D"]).replace(",", "."))
            if Dv <= 0:
                raise T.TrenError("El diámetro debe ser mayor que 0.")
            e["D"] = Dv
        if a.get("ul"):
            t["unidad_long"] = a["ul"]
        t["engranes"][num] = e
    return _tren_try(f)


def tren_quitar_engrane(a):
    def f():
        n = int(a["n"])
        t = TS.t
        t["engranes"].pop(n, None)
        t["conexiones"] = [c for c in t["conexiones"] if n not in (c["i"], c["j"])]
        t["datos"] = [d for d in t["datos"] if d["elemento"] != n]
    return _tren_try(f)


def tren_conexion(a):
    def f():
        i, j = int(a["i"]), int(a["j"])
        if i == j:
            raise T.TrenError("Elige dos elementos distintos.")
        for c in TS.t["conexiones"]:
            if {c["i"], c["j"]} == {i, j}:
                raise T.TrenError(f"{i} y {j} ya están conectados.")
        c = {"tipo": a["tipo"], "i": i, "j": j, "signo": a.get("signo", "auto")}
        if a.get("pos") and a["pos"] != "auto":
            c["pos"] = a["pos"]
        TS.t["conexiones"].append(c)
    return _tren_try(f)


def tren_quitar_conexion(_a=None):
    return _tren_try(lambda: TS.t["conexiones"].pop() if TS.t["conexiones"] else None)


def tren_brazo(a):
    def f():
        if a.get("quitar"):
            b = TS.t["brazo"]
            if b:
                TS.t["conexiones"] = [c for c in TS.t["conexiones"] if b["n"] not in (c["i"], c["j"])]
                TS.t["datos"] = [d for d in TS.t["datos"] if d["elemento"] != b["n"]]
            TS.t["brazo"] = None
            return
        n = int(a["n"])
        if n in TS.t["engranes"]:
            raise T.TrenError(f"El {n} ya es un engrane; usa otro número para el brazo.")
        TS.t["brazo"] = {"n": n, "eje": (a.get("eje") or "A").strip().upper()}
    return _tren_try(f)


def tren_dato(a):
    def f():
        if a.get("quitar"):
            if TS.t["datos"]:
                TS.t["datos"].pop()
            return
        n = int(a["n"])
        try:
            v = float(str(a["valor"]).replace(",", "."))
        except ValueError:
            raise T.TrenError("Escribe el valor como número (0 si el elemento está fijo).")
        d = {"elemento": n, "valor": v}
        u = a.get("unidad")
        if u in T.VEL_CM_S:
            if not TS.t["engranes"].get(n, {}).get("D"):
                raise T.TrenError(f"Para dar una velocidad lineal, el engrane {n} necesita su diámetro D.")
            d["unidad_v"] = u
        elif u in ("rpm", "rad/s"):
            TS.t["unidad"] = u
        TS.t["datos"] = [x for x in TS.t["datos"] if x["elemento"] != n] + [d]
    return _tren_try(f)


def tren_calcular(_a=None):
    try:
        TS.res = T.resolver(TS.t)
        TS.a3 = None
        TS.f3 = {}
    except T.TrenError as e:
        return {"ok": False, "msg": str(e), "est": _tren_estado()}
    return _tren_todo()


def tren_guardar(_a=None):
    ruta = os.path.join(tempfile.gettempdir(), "tren.json")
    T.guardar(TS.t, ruta)
    with open(ruta, "r", encoding="utf-8") as fh:
        return {"ok": True, "texto": fh.read()}


def tren_abrir(a):
    ruta = os.path.join(tempfile.gettempdir(), "tren_in.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(a["texto"])
    try:
        t = T.abrir(ruta)
    except (T.TrenError, ValueError) as e:
        return {"ok": False, "msg": str(e)}
    TS.__init__()
    TS.t = t
    return tren_calcular()


def _tren_ax3(vista, dientes):
    key = (vista, bool(dientes))
    if TS.a3 is None or TS.k3 != key:
        fig = Figure(figsize=(8, 6), dpi=80, facecolor="white")
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        FigureCanvasAgg(fig)
        ax, msg = T.fig_tren3d(TS.t, TS.res, fig, vista, dientes=bool(dientes))
        TS.a3, TS.k3, TS.f3 = (ax, fig, msg), key, {}
    return TS.a3


def tren_3d(a):
    if not TS.t["engranes"]:
        return {"ok": False, "msg": "Agrega engranes primero."}
    ax, fig, msg = _tren_ax3(a.get("vista", "Isométrica"), a.get("dientes", True))
    k = int(a.get("k", 0))
    N = 36
    if ax is not None and TS.res:
        esc = T.escala_tiempo(TS.res, float(a.get("rev", 0.4)))
        ax._mover(k / 12.0 * esc)
    if k not in TS.f3:
        TS.f3[k] = _png(fig, 80)
    return {"ok": ax is not None, "msg": msg, "png": TS.f3[k], "n": N if (ax is not None and TS.res) else 1}


def tren_gif(a):
    if not TS.res:
        return {"ok": False, "msg": "Primero calcula."}
    ruta = os.path.join(tempfile.gettempdir(), "tren.gif")
    try:
        T.guardar_gif_3d(TS.t, TS.res, ruta, a.get("vista", "Isométrica"), float(a.get("rev", 0.4)), segundos=4.0, fps=10,
                         dientes=bool(a.get("dientes", True)), ancho=640, alto=460)
    except (T.TrenError, OSError) as e:
        return {"ok": False, "msg": str(e)}
    with open(ruta, "rb") as fh:
        return {"ok": True, "b64": base64.b64encode(fh.read()).decode("ascii")}

# ---------------------------------------------------------------------------------------------- entrada única
_FUNCIONES = {k: v for k, v in dict(globals()).items()
              if callable(v) and not k.startswith("_") and v.__module__ == __name__ and k not in ("Sesion",)}


def llamar(nombre, args_json="{}"):
    try:
        a = json.loads(args_json) if args_json else {}
        out = _FUNCIONES[nombre](a)
    except Exception as e:                                               # noqa: BLE001
        import traceback
        return json.dumps({"error": f"{type(e).__name__}: {e}", "traza": traceback.format_exc()})
    return json.dumps(out, ensure_ascii=False)
