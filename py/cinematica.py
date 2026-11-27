#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ANÁLISIS DE VELOCIDADES Y ACELERACIONES de mecanismos planos
(complemento de mecanismos.py / mecanismos_app.py)

Teoría usada (la de los libros de cinemática: Norton, Mabie, Shigley, Uicker...):

  * Dos puntos A y B del MISMO eslabón rígido:
        V_B = V_A + ω × r_B/A                      (velocidad relativa)
        a_B = a_A + α × r_B/A − ω² r_B/A           (a_B/A = componente tangencial + normal)
  * Corredera (punto que se mueve sobre una guía fija): su velocidad y su
    aceleración son paralelas a la guía.
  * Collarín que desliza sobre un eslabón que se mueve (método del punto coincidente):
        V_P  = V_P(eslabón) + V_rel                 (V_rel paralela al eslabón)
        a_P  = a_P(eslabón) + a_rel + 2 ω × V_rel   (último término = aceleración de Coriolis)
  * ENGRANES (contacto sin deslizamiento): el punto de contacto C de los dos engranes tiene la MISMA
    velocidad en ambos:      V_C(1) = V_C(2)
    y la misma aceleración TANGENCIAL (a lo largo de la tangente común); las componentes normales NO son
    iguales. Eso también vale con los ejes en movimiento (planetarios). Además, la distancia entre los
    centros se mantiene (engrane externo: r1 + r2; interno: |r1 − r2|), lo que da la aceleración normal.
    Todo punto que esté dentro del círculo de un engrane (o sobre su radio) es un punto de ese engrane.

Todas esas condiciones se arman como un sistema lineal de ecuaciones (las mismas
ecuaciones vectoriales que se resuelven con los polígonos de velocidades y de
aceleraciones) y se resuelve de forma numérica. Primero velocidades; con ellas
se calculan los términos ω², Coriolis, etc. y después las aceleraciones.

Convención de signos: ángulos en grados medidos desde +X, antihorario (igual que el dibujo).
ω y α positivos = antihorario. Velocidades en  unidad/s  y aceleraciones en  unidad/s².

Uso suelto:   python cinematica.py --demo      (ejemplo con el mecanismo del documento)
"""
import math
import os
import sys

import numpy as np

import mecanismos as M

TOL = 1e-9


_MODULOS = ("mecanismos", "mecanismos_app", "cinematica", "movilidad", "barrido", "animacion", "verificacion",
            "reporte_pdf", "proyecto", "biblioteca", "centros", "pasos", "trenes", "trenes_app")


def aviso_archivos_faltantes():
    """Texto listo para mostrar si falta algún archivo del programa en la carpeta (o None si está completo)."""
    import importlib.util
    if getattr(sys, "frozen", False):          # .exe de PyInstaller: los módulos van dentro del ejecutable
        return None
    falta = []
    for nombre in _MODULOS:
        try:
            if importlib.util.find_spec(nombre) is None:
                falta.append(nombre + ".py")
        except (ImportError, ValueError):
            falta.append(nombre + ".py")
    if not falta:
        return None
    return ("Faltan archivos del programa en la carpeta:\n   " + "\n   ".join(falta) +
            "\n\nCopia TODOS los archivos .py de la versión nueva en la misma carpeta (reemplazando los anteriores), "
            "borra la carpeta __pycache__ y vuelve a abrir el programa.")


class KinError(Exception):
    """Problema con el mecanismo o con los datos (mensaje listo para mostrar)."""


# ----------------------------------------------------------------------------
#  1. MODELO CINEMÁTICO  (cuerpos rígidos, correderas, collarines y engranes)
# ----------------------------------------------------------------------------
class Model:
    pass


def _tipo_corto(t):
    return M.TYPE_NAME[t].split("  ")[0]


GEAR_TAN = 1e-3            # tolerancia relativa para decir que dos engranes son tangentes
GEAR_IN = 1e-4             # tolerancia relativa para decir que un punto está dentro/sobre un engrane


def _tangencia(P, g1, g2):
    """Datos del contacto entre dos engranes (centro, radio) o None si no son tangentes."""
    (c1, r1), (c2, r2) = g1, g2
    O1, O2 = P[c1], P[c2]
    d = M.dist(O1, O2)
    if d < 1e-12:
        return None
    tol = GEAR_TAN * (r1 + r2)
    ux, uy = (O2[0] - O1[0]) / d, (O2[1] - O1[1]) / d
    if abs(d - (r1 + r2)) <= tol:
        kind, rho, eps = "externo", -1, 1
    elif abs(r1 - r2) > tol and abs(d - abs(r1 - r2)) <= tol:
        kind, rho, eps = "interno", 1, (1 if r1 > r2 else -1)
    else:
        return None
    s = (eps * ux, eps * uy)
    C = (O1[0] + r1 * s[0], O1[1] + r1 * s[1])
    return {"C": C, "kind": kind, "rho": rho, "eps": eps, "d": d, "s": s}


def analizar_engranes(m):
    """Qué engranes hay, cuáles engranan entre sí y qué puntos pertenecen a cada uno.
       Se calcula con la geometría dibujada y se guarda (m._gear_cache) para que el barrido de posición
       siga usando las mismas parejas y los mismos puntos aunque el mecanismo se mueva."""
    cache = getattr(m, "_gear_cache", None)
    if cache is not None:
        return cache
    P = m.points
    gears = {n: (d["center"], d["r"]) for n, d in m.links.items()
             if d["type"] == "engrane" and d["center"] in P}
    info = {"gears": gears, "members": {}, "pairs": [], "cercanos": [], "coaxiales": [], "contacto_en": {}}
    if not gears:
        return info
    ns = sorted(gears)
    for i, n1 in enumerate(ns):
        for n2 in ns[i + 1:]:
            c1, r1 = gears[n1]
            c2, r2 = gears[n2]
            if c1 == c2 or M.dist(P[c1], P[c2]) < 1e-9:
                info["coaxiales"].append((n1, n2))
                continue
            t = _tangencia(P, gears[n1], gears[n2])
            d = M.dist(P[c1], P[c2])
            if t:
                info["pairs"].append((n1, n2))
                for q in m.order:                    # un punto dibujado justo en el contacto
                    if M.dist(P[q], t["C"]) <= 1e-6 * max(r1, r2):
                        info["contacto_en"][q] = (n1, n2)
            else:
                for ref in (r1 + r2, abs(r1 - r2)):
                    if ref > 0 and abs(d - ref) <= 0.05 * ref:
                        info["cercanos"].append((n1, n2, d, ref))
    centros = {c for c, _ in gears.values()}
    members = {n: [c] for n, (c, _r) in gears.items()}

    def envuelve(g, h):                               # el círculo de g contiene por completo al de h
        cg, rg = gears[g]
        ch, rh = gears[h]
        return rh < rg and M.dist(P[cg], P[ch]) + rh <= rg * (1 + GEAR_IN) + 1e-9
    for q in m.order:
        if q in centros:
            continue                                  # un centro es del engrane que gira sobre él
        cands = [n for n, (c, r) in gears.items() if M.dist(P[q], P[c]) <= r * (1 + GEAR_IN) + 1e-9]
        if not cands:
            continue
        if q in info["contacto_en"]:                  # en el contacto se toma del de menor número
            cands = [min(info["contacto_en"][q])]
        cands = [g for g in cands if not any(envuelve(g, h) for h in cands if h != g)]
        for g in cands:
            members[g].append(q)
    info["members"] = members
    return info


def contacto_leva(C1, R1, C2, R2, B):
    """Contorno de una leva «de pera» = envolvente convexa de dos círculos (centro C1 radio R1, centro C2 radio R2)
       unidos por sus tangentes exteriores. Para el centro B del rodillo (ya con los radios aumentados en el radio del
       rodillo: es la curva paralela al perfil) devuelve la pieza del contorno en la que está B:
         {"delta": distancia con signo de B al contorno (+ afuera), "n": normal exterior unitaria,
          "rho": radio de curvatura (None si es recta), "centro": centro de curvatura (None si es recta),
          "pieza": "arco1" | "arco2" | "recta"}
       C2 = None (o igual a C1) -> un solo círculo."""
    bx, by = B

    def arco(C, R, nombre):
        dx, dy = bx - C[0], by - C[1]
        d = math.hypot(dx, dy)
        if d < 1e-12:
            dx, dy, d = 1.0, 0.0, 1.0
        return {"delta": d - R, "n": (dx / d, dy / d), "rho": R, "centro": C, "pieza": nombre}
    if C2 is None:
        return arco(C1, R1, "arco1")
    ex, ey = C2[0] - C1[0], C2[1] - C1[1]
    d = math.hypot(ex, ey)
    if d < 1e-12 or d <= abs(R1 - R2) + 1e-12:                   # un círculo envuelve al otro
        return arco(C1, R1, "arco1") if (R1 >= R2 or d < 1e-12) else arco(C2, R2, "arco2")
    ux, uy = ex / d, ey / d
    px, py = -uy, ux
    k = (R1 - R2) / d
    ks = math.sqrt(max(1.0 - k * k, 0.0))
    w = (bx - C1[0]) * px + (by - C1[1]) * py
    sg = 1.0 if w >= 0 else -1.0
    nx, ny = k * ux + sg * ks * px, k * uy + sg * ks * py
    T1 = (C1[0] + R1 * nx, C1[1] + R1 * ny)
    T2 = (C2[0] + R2 * nx, C2[1] + R2 * ny)
    L = math.hypot(T2[0] - T1[0], T2[1] - T1[1])
    tau = ((bx - T1[0]) * (T2[0] - T1[0]) + (by - T1[1]) * (T2[1] - T1[1])) / L if L > 1e-12 else 0.0
    if tau < 0:
        return arco(C1, R1, "arco1")
    if tau > L:
        return arco(C2, R2, "arco2")
    return {"delta": (bx - T1[0]) * nx + (by - T1[1]) * ny, "n": (nx, ny), "rho": None, "centro": None,
            "pieza": "recta"}


def perfil_leva(C1, R1, C2, R2, n=48):
    """Puntos del contorno de la leva (para dibujarla). Devuelve una lista cerrada de (x, y)."""
    if C2 is None or math.hypot(C2[0] - C1[0], C2[1] - C1[1]) <= abs(R1 - R2) + 1e-12:
        c, r = (C1, R1) if (C2 is None or R1 >= R2) else (C2, R2)
        return [(c[0] + r * math.cos(2 * math.pi * i / (2 * n)), c[1] + r * math.sin(2 * math.pi * i / (2 * n)))
                for i in range(2 * n + 1)]
    ex, ey = C2[0] - C1[0], C2[1] - C1[1]
    d = math.hypot(ex, ey)
    base = math.atan2(ey, ex)
    a0 = math.acos((R1 - R2) / d)                                   # ángulo de la normal de las tangentes
    pts = []
    for i in range(n + 1):                                          # arco 2: de −a0 a +a0 (lado de C2)
        t = base - a0 + 2 * a0 * i / n
        pts.append((C2[0] + R2 * math.cos(t), C2[1] + R2 * math.sin(t)))
    for i in range(n + 1):                                          # arco 1: de +a0 a 2π − a0 (lado opuesto)
        t = base + a0 + (2 * math.pi - 2 * a0) * i / n
        pts.append((C1[0] + R1 * math.cos(t), C1[1] + R1 * math.sin(t)))
    pts.append(pts[0])
    return pts


def build(m):
    """Convierte el mecanismo dibujado en las piezas del análisis."""
    P = m.points
    bodies = {}        # nº eslabón -> {"pts": [...], "tipo": clave}
    sliders = []       # (punto, ángulo, nº eslabón)
    collars = []       # (punto, a, b, nº eslabón o None)
    gear_links = []
    arcos, rodillos, levas_d, discos_d = [], {}, [], []
    for n in sorted(m.links):
        d = m.links[n]
        t = d["type"]
        if t == "disco":
            if d["center"] not in P or any(q not in P for q in d["bar"]):
                raise KinError(f"El disco {n} no tiene bien definidos su centro y la barra sobre la que rueda.")
            discos_d.append((n, d))
            bodies[n] = {"pts": [d["center"]], "tipo": "disco", "r": d["r"], "center": d["center"]}
            continue
        if t == "corredera_arco":
            arcos.append((d["pt"], d["center"], d["r"], n))
            continue
        if t == "rodillo":
            rodillos[n] = (d["pt"], d["r"])
            continue
        if t == "leva":
            levas_d.append((n, d))
            pts = [d["pivot"], d["c1"]] + ([d["c2"]] if d.get("c2") else [])
            pts = [q for i, q in enumerate(pts) if q not in pts[:i]]
            if len(pts) < 2 or any(q not in P for q in pts):
                raise KinError(f"La leva {n} necesita al menos 2 puntos distintos (pivote y centro del círculo "
                               "que no esté en el pivote) para poder girar como cuerpo rígido.")
            bodies[n] = {"pts": pts, "tipo": "leva"}
            continue
        if t in ("barra", "placa", "barra_acodada"):
            pts = list(d["pts"])
        elif t == "manivela":
            pts = [d["pivot"]] + list(d["ends"])
        elif t == "soldadura":
            pts = list(d["bar"]) + [q for q in (d.get("jn"), d.get("en")) if q]
        elif t in ("corredera", "corredera_guiada"):
            sliders.append((d["pt"], d["angle"], n))
            continue
        elif t == "collarin":
            collars.append((d["pt"], d["bar"][0], d["bar"][1], n))
            continue
        elif t == "engrane":
            gear_links.append(n)
            continue
        else:                                   # bancada
            continue
        pts = [q for i, q in enumerate(pts) if q not in pts[:i]]
        if len(pts) < 2 or any(q not in P for q in pts):
            raise KinError(f"El eslabón {n} ({_tipo_corto(t)}) no tiene sus puntos bien definidos.")
        bodies[n] = {"pts": pts, "tipo": t}
    for c in m.extra_collars:
        collars.append((c["pt"], c["bar"][0], c["bar"][1], None))

    # ---- engranes: cada uno es un cuerpo rígido con su centro y todos los puntos que caen en su círculo ----
    ga = analizar_engranes(m)
    for n in gear_links:
        d = m.links[n]
        if d["center"] not in P:
            raise KinError(f"El engrane {n} no tiene bien definido su centro.")
        bodies[n] = {"pts": list(ga["members"][n]), "tipo": "engrane", "r": d["r"], "center": d["center"]}

    activos = set(m.fixed)
    for b in bodies.values():
        activos |= set(b["pts"])
    for q, _, _ in sliders:
        activos.add(q)
    for q, c, _r, _n in arcos:
        activos |= {q, c}
    for n_, d_ in levas_d:
        r_ = rodillos.get(d_.get("roller"))
        if r_ is None:
            raise KinError(f"La leva {n_} necesita un eslabón «Rodillo» (el seguidor): elige cuál es el rodillo.")
        activos.add(r_[0])
    for q, a, b, _ in collars:
        activos |= {q, a, b}
    if not activos & set(m.fixed):
        raise KinError("No hay ningún punto fijo conectado al mecanismo.")

    mod = Model()
    mod.pts = [q for q in m.order if q in activos]
    mod.pidx = {q: i for i, q in enumerate(mod.pts)}
    mod.bodies = bodies
    mod.bnums = sorted(bodies)
    mod.bidx = {n: i for i, n in enumerate(mod.bnums)}
    mod.sliders = sliders
    mod.collars = []
    mod.coincidentes = []                  # (punto, eslabón guía): el punto del collarín coincide con uno de la guía
    for q, a, b, n in collars:
        if q in (a, b):
            # La barra del collarín se dio como «A–O4» con A = el propio punto del collarín: esa recta pasa por el
            # collarín, pero no queda fijada a la barra guía (el collarín podría girar libre). Se usa la recta de la
            # barra guía tomando el otro extremo y OTRO punto de esa barra.
            otro = b if q == a else a
            guia_pts = next((bd["pts"] for bd in bodies.values() if a in bd["pts"] and b in bd["pts"]), None)
            cand = [p for p in (guia_pts or []) if p not in (q, otro) and M.dist(P[p], P[otro]) > 1e-9]
            if not cand:
                raise KinError(f"El collarín en {q} se desliza sobre la barra {a}–{b}, pero {q} es el mismo punto "
                               f"del collarín, así que esa recta no fija la dirección de la barra. Agrega otro "
                               f"punto sobre la barra (por ejemplo su otro extremo) y selecciónalo como extremo "
                               f"de la barra del collarín.")
            a, b = otro, max(cand, key=lambda p: M.dist(P[p], P[otro]))
        if math.hypot(P[b][0] - P[a][0], P[b][1] - P[a][1]) < 1e-9:
            raise KinError(f"El collarín en {q} se desliza sobre {a}–{b}, pero esos puntos coinciden.")
        if a in m.fixed and b in m.fixed:
            guide = None                                     # guía fija (bancada)
        else:
            cand = [k for k, bd in bodies.items() if a in bd["pts"] and b in bd["pts"]]
            if not cand:
                raise KinError(f"El collarín en {q} se desliza sobre la barra {a}–{b}, pero {a} y {b} no "
                               "pertenecen a un mismo eslabón rígido (ni los dos son puntos fijos).")
            guide = cand[0]
        mod.collars.append((q, a, b, n, guide))
    # Un collarín NO es un punto de su guía: es un bloque que desliza sobre ella. Si el punto del collarín
    # (p. ej. A, donde la manivela se articula al bloque) también quedó como punto de la barra guía, el programa
    # lo trataba como UN solo punto y dejaba la manivela soldada a la barra (mecanismo bloqueado, ω2 = 0).
    # Ahora, para las ecuaciones de cuerpo rígido de la guía, ese punto se ignora: la guía solo aporta su
    # recta y su ω (el "punto coincidente" de la guía se calcula con V_a + ω × r).
    for q, a, b, n, g in mod.collars:
        if g is not None and q in bodies[g]["pts"]:
            bodies[g].setdefault("skip", set()).add(q)
            mod.coincidentes.append((q, g))
    for bd in bodies.values():
        bd["rigid"] = [q for q in bd["pts"] if q not in bd.get("skip", ())]
    # Collarín SOLDADO a un eslabón (p. ej. la barra 5 soldada al bloque que desliza sobre la barra 6):
    # el bloque no puede girar respecto a su guía, así que ese eslabón gira con la guía (ω_eslabón = ω_guía).
    # Si hay varios collarines en el mismo punto (un bloque que desliza sobre 2 eslabones a la vez),
    # el eslabón soldado gira con cada una de las guías.
    guias_en = {}
    for q, _a, _b, _n, g in mod.collars:
        guias_en.setdefault(q, []).append(g)
    mod.collar_cands = {q: [k for k in mod.bnums if q in bodies[k]["pts"] and k not in gs]
                        for q, gs in guias_en.items()}
    mod.soldados = []
    for q, n in (getattr(m, "collar_soldado", None) or {}).items():
        if q not in guias_en:
            continue
        if n not in mod.collar_cands.get(q, []):
            raise KinError(f"El eslabón {n} no puede estar soldado al collarín en {q}: el collarín solo se "
                           f"puede soldar a un eslabón que pase por {q} (opciones: "
                           f"{', '.join(map(str, mod.collar_cands.get(q, []))) or 'ninguna'}).")
        for g in guias_en[q]:
            mod.soldados.append((q, n, g))

    # ---- engranes: parejas que engranan y engranes unidos en el mismo eje ----
    mod.gears = {n: bodies[n] for n in gear_links}
    mod.gear_info = ga
    mod.meshes = []
    for n1, n2 in ga["pairs"]:
        t = _tangencia(P, ga["gears"][n1], ga["gears"][n2])
        if t is None:
            raise KinError(f"Los engranes {n1} y {n2} dejaron de ser tangentes (el contacto se perdió).")
        (c1, r1), (c2, r2) = ga["gears"][n1], ga["gears"][n2]
        t.update({"n1": n1, "n2": n2, "c1": c1, "c2": c2, "r1": r1, "r2": r2})
        mod.meshes.append(t)
    mod.keyed = []
    for n1, n2 in (getattr(m, "gear_keyed", None) or []):
        if n1 not in mod.gears or n2 not in mod.gears:
            raise KinError(f"Los engranes {n1} y {n2} no son dos engranes del mecanismo.")
        if mod.gears[n1]["center"] != mod.gears[n2]["center"]:
            raise KinError(f"Los engranes {n1} y {n2} solo pueden ir unidos si comparten el mismo centro "
                           f"({mod.gears[n1]['center']} ≠ {mod.gears[n2]['center']}).")
        mod.keyed.append((n1, n2))
    # ---- correderas sobre guía circular ----
    mod.arcos = []
    for q, c, R, n in arcos:
        if q not in P or c not in P:
            raise KinError(f"La corredera {n} sobre guía circular no tiene bien definidos su punto y su centro.")
        if c not in m.fixed:
            raise KinError(f"El centro {c} de la guía circular de la corredera {n} debe ser un punto fijo "
                           "(la guía es parte de la bancada).")
        dd = M.dist(P[q], P[c])
        if R <= 0 or abs(dd - R) > 1e-3 * R:
            raise KinError(f"La corredera {n} en {q}: está a {M.fmt(dd)} del centro {c}, pero el radio de la guía "
                           f"es {M.fmt(R)}. Mueve el punto {q} sobre la circunferencia o corrige el radio.")
        mod.arcos.append((q, c, R, n))
    # ---- discos que ruedan sin deslizar sobre una barra (borde recto de otro eslabón o de la bancada) ----
    mod.rodaduras = []
    mod.avisos = []
    for n, d in discos_d:
        E, R = d["center"], d["r"]
        a, b = d["bar"]
        if R <= 0:
            raise KinError(f"El disco {n} necesita un radio positivo.")
        L = M.dist(P[a], P[b])
        if a == b or L < 1e-9:
            raise KinError(f"El disco {n} rueda sobre la barra {a}–{b}, pero esos dos puntos coinciden: elige dos "
                           "puntos distintos de la barra.")
        if a in m.fixed and b in m.fixed:
            base = None                                         # rueda sobre una pared o suelo fijo
        else:
            cand = [k for k, bd in bodies.items() if a in bd["pts"] and b in bd["pts"] and k != n]
            if not cand:
                raise KinError(f"El disco {n} rueda sobre la barra {a}–{b}, pero {a} y {b} no pertenecen a un mismo "
                               "eslabón rígido (ni los dos son puntos fijos).")
            base = cand[0]
        cr = ((P[b][0] - P[a][0]) * (P[E][1] - P[a][1]) - (P[b][1] - P[a][1]) * (P[E][0] - P[a][0])) / L
        if abs(cr) < 1e-9 * max(L, R):
            raise KinError(f"El centro {E} del disco {n} está sobre la recta {a}–{b}: el disco no puede rodar así. "
                           "Aleja el centro de la barra (a una distancia igual al radio, o al radio más la mitad "
                           "del grosor de la barra).")
        if abs(cr) < R * (1 - 1e-6):
            mod.avisos.append(f"El centro {E} del disco {n} está a {M.fmt(abs(cr))} {m.unit} de la recta {a}–{b}, "
                              f"menos que su radio ({M.fmt(R)}): el disco atravesaría esa recta. Se tomó como "
                              "superficie de contacto el borde que queda a un radio del centro.")
        mod.rodaduras.append({"n": n, "E": E, "R": R, "a": a, "b": b, "base": base,
                              "sgn": 1.0 if cr > 0 else -1.0, "dist": abs(cr)})
    # ---- levas con seguidor de rodillo ----
    mod.rodillos = rodillos
    mod.levas = []
    for n, d in levas_d:
        B, rr = rodillos[d["roller"]]
        if B not in P:
            raise KinError(f"El rodillo de la leva {n} no tiene bien definido su centro.")
        c2 = d.get("c2") or None
        cuerpo = [k for k, bd in bodies.items() if B in bd["pts"] and k != n]
        info = contacto_leva(P[d["c1"]], d["r1"] + rr, P[c2] if c2 else None, (d.get("r2") or 0.0) + rr, P[B])
        dl = info["delta"]
        esc = d["r1"] + (d.get("r2") or 0.0) + rr
        if abs(dl) > 0.08 * esc:
            raise KinError(f"El rodillo {d['roller']} (centro {B}) no toca la leva {n}: está a {M.fmt(abs(dl))} "
                           f"{m.unit} {'afuera' if dl > 0 else 'adentro'} del contorno que tendría el centro del "
                           "rodillo. Revisa las coordenadas de B, los radios de la leva o el radio del rodillo.")
        rr_ef = rr + dl
        if abs(dl) > 1e-6 * esc:
            mod.avisos.append(f"El centro {B} del rodillo no estaba exactamente a la distancia del contorno de la leva "
                              f"{n} ({M.fmt(abs(dl))} {m.unit} {'de más' if dl > 0 else 'de menos'}): se usó un "
                              f"radio de rodillo de {M.fmt(rr_ef)} en lugar de {M.fmt(rr)} para que el contacto sea exacto.")
        if d["r1"] + rr_ef <= 0 or ((d.get("r2") or 0.0) + rr_ef <= 0 and c2):
            raise KinError(f"El rodillo {d['roller']} queda adentro de la leva {n}.")
        mod.levas.append({"n": n, "pivot": d["pivot"], "c1": d["c1"], "r1": d["r1"], "c2": c2,
                          "r2": d.get("r2") or 0.0, "roller": d["roller"], "B": B, "rr": rr_ef,
                          "seguidor": cuerpo[0] if cuerpo else None})
    mod.nu = 2 * len(mod.pts) + len(mod.bnums)
    mod.unlinked = [q for q in m.order if q not in activos]
    return mod


def _ref_collarin(P, q, a, b):
    """Punto de la guía a–b usado como referencia (si el collarín está justo en a, se usa b)."""
    return a if math.hypot(P[q][0] - P[a][0], P[q][1] - P[a][1]) > 1e-9 else b


def _geom_rodadura(P, ro):
    """Vectores unitarios de un disco que rueda sobre una barra: n (de la superficie hacia el centro) y t = ẑ × n;
       F = punto de contacto = E − R n."""
    a, b, E = ro["a"], ro["b"], ro["E"]
    L = math.hypot(P[b][0] - P[a][0], P[b][1] - P[a][1])
    ux, uy = (P[b][0] - P[a][0]) / L, (P[b][1] - P[a][1]) / L
    nx, ny = (-uy * ro["sgn"], ux * ro["sgn"])
    return {"u": (ux, uy), "n": (nx, ny), "t": (-ny, nx),
            "F": (P[E][0] - ro["R"] * nx, P[E][1] - ro["R"] * ny)}


def _vx(mod, q): return 2 * mod.pidx[q]
def _wi(mod, n): return 2 * len(mod.pts) + mod.bidx[n]


def _sistema(m, mod, vsol=None):
    """Matriz A y vector b de las condiciones cinemáticas.
       vsol=None -> velocidades (b = 0).  vsol=solución de velocidades -> aceleraciones."""
    P = m.points
    rows, rhs = [], []
    acc = vsol is not None

    def omega(n):
        return 0.0 if (n is None or vsol is None) else vsol[_wi(mod, n)]

    def add(coef, b=0.0):
        r = np.zeros(mod.nu)
        for i, c in coef:
            r[i] += c
        rows.append(r)
        rhs.append(b)

    for q in mod.pts:                                         # puntos fijos: v = 0, a = 0
        if q in m.fixed:
            add([(_vx(mod, q), 1)])
            add([(_vx(mod, q) + 1, 1)])

    for n in mod.bnums:                                       # eslabones rígidos
        pts = mod.bodies[n]["rigid"]
        if len(pts) < 2:
            continue                                          # solo aporta su recta/ω (lo fija el collarín)
        p0 = pts[0]
        w, wi = omega(n), _wi(mod, n)
        for q in pts[1:]:
            rx, ry = P[q][0] - P[p0][0], P[q][1] - P[p0][1]
            add([(_vx(mod, q), 1), (_vx(mod, p0), -1), (wi, ry)], -w * w * rx if acc else 0.0)
            add([(_vx(mod, q) + 1, 1), (_vx(mod, p0) + 1, -1), (wi, -rx)], -w * w * ry if acc else 0.0)

    for q, ang, _n in mod.sliders:                            # correderas sobre guía fija
        nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
        add([(_vx(mod, q), nx), (_vx(mod, q) + 1, ny)])

    for q, a, b, _n, g in mod.collars:                        # collarín sobre eslabón (punto coincidente)
        L = math.hypot(P[b][0] - P[a][0], P[b][1] - P[a][1])
        ux, uy = (P[b][0] - P[a][0]) / L, (P[b][1] - P[a][1]) / L
        ref = _ref_collarin(P, q, a, b)                        # punto de la guía desde el que se mide r
        nx, ny = -uy, ux
        rx, ry = P[q][0] - P[ref][0], P[q][1] - P[ref][1]
        n_zr = nx * (-ry) + ny * rx                            # n · (ẑ × r)
        n_r = nx * rx + ny * ry
        coef = [(_vx(mod, q), nx), (_vx(mod, q) + 1, ny), (_vx(mod, ref), -nx), (_vx(mod, ref) + 1, -ny)]
        b_rhs = 0.0
        if g is not None:
            coef.append((_wi(mod, g), -n_zr))
        if acc:
            wg = omega(g)
            vrel = ux * (vsol[_vx(mod, q)] - vsol[_vx(mod, ref)] + wg * ry) + \
                   uy * (vsol[_vx(mod, q) + 1] - vsol[_vx(mod, ref) + 1] - wg * rx)
            b_rhs = -wg * wg * n_r + 2 * wg * vrel
        add(coef, b_rhs)

    for q, c, R, _n in mod.arcos:                             # corredera en guía circular: V ⟂ radio, a·r̂ = −V²/R
        rx, ry = P[q][0] - P[c][0], P[q][1] - P[c][1]
        if acc:
            vx, vy = vsol[_vx(mod, q)], vsol[_vx(mod, q) + 1]
            add([(_vx(mod, q), rx), (_vx(mod, q) + 1, ry)], -(vx * vx + vy * vy))
        else:
            add([(_vx(mod, q), rx), (_vx(mod, q) + 1, ry)])

    for lv in mod.levas:                                      # leva: B (centro del rodillo) sobre el contorno de la leva
        B, c, n = lv["B"], lv["pivot"], lv["n"]
        info = contacto_leva(P[lv["c1"]], lv["r1"] + lv["rr"], P[lv["c2"]] if lv["c2"] else None,
                             lv["r2"] + lv["rr"], P[B])
        nx, ny = info["n"]
        rx, ry = P[B][0] - P[c][0], P[B][1] - P[c][1]
        n_zr = nx * (-ry) + ny * rx
        n_r = nx * rx + ny * ry
        coef = [(_vx(mod, B), nx), (_vx(mod, B) + 1, ny), (_vx(mod, c), -nx), (_vx(mod, c) + 1, -ny), (_wi(mod, n), -n_zr)]
        b_rhs = 0.0
        if acc:
            wc = omega(n)
            vrx = vsol[_vx(mod, B)] - vsol[_vx(mod, c)] + wc * ry                # V_rel = V_B − V_B2
            vry = vsol[_vx(mod, B) + 1] - vsol[_vx(mod, c) + 1] - wc * rx
            b_rhs = -wc * wc * n_r + 2 * wc * (nx * (-vry) + ny * vrx)
            if info["rho"]:
                b_rhs -= (vrx * vrx + vry * vry) / info["rho"]
        add(coef, b_rhs)

    for ro in mod.rodaduras:                                  # disco que rueda sin deslizar sobre una barra
        g = _geom_rodadura(P, ro)
        E, a, n5, g6 = ro["E"], ro["a"], ro["n"], ro["base"]
        nx, ny = g["n"]
        tx, ty = g["t"]
        rx, ry = P[E][0] - P[a][0], P[E][1] - P[a][1]          # r = E − P0   (P0 = punto a de la barra)
        n_zr = nx * (-ry) + ny * rx                            # n · (ẑ × r)
        t_zr = tx * (-ry) + ty * rx                            # t · (ẑ × r)
        R = ro["R"]
        w5i = _wi(mod, n5)
        # velocidad de E respecto al punto coincidente de la barra:  W = V_E − V_a − ω6 ẑ×r   (W ∥ t, n·W = 0)
        cn = [(_vx(mod, E), nx), (_vx(mod, E) + 1, ny), (_vx(mod, a), -nx), (_vx(mod, a) + 1, -ny)]
        ct = [(_vx(mod, E), tx), (_vx(mod, E) + 1, ty), (_vx(mod, a), -tx), (_vx(mod, a) + 1, -ty), (w5i, -R)]
        if g6 is not None:
            cn.append((_wi(mod, g6), -n_zr))
            ct.append((_wi(mod, g6), -t_zr + R))
        b_n = b_t = 0.0
        if acc:
            w6 = omega(g6)
            dvx = vsol[_vx(mod, E)] - vsol[_vx(mod, a)]
            dvy = vsol[_vx(mod, E) + 1] - vsol[_vx(mod, a) + 1]
            Wx, Wy = dvx + w6 * ry, dvy - w6 * rx                # W = ΔV − ω6 ẑ×r
            zdv = (-dvy, dvx)                                      # ẑ × ΔV
            b_n = w6 * (nx * zdv[0] + ny * zdv[1]) - w6 * (tx * Wx + ty * Wy)
            b_t = w6 * (tx * zdv[0] + ty * zdv[1])
        add(cn, b_n)
        add(ct, b_t)

    for _q, n, g in mod.soldados:                             # eslabón soldado al collarín: gira con la guía
        add([(_wi(mod, n), 1)] + ([(_wi(mod, g), -1)] if g is not None else []))

    for n1, n2 in mod.keyed:                                  # engranes en el mismo eje: misma ω (y misma α)
        add([(_wi(mod, n1), 1), (_wi(mod, n2), -1)])

    for ms in mod.meshes:                                     # contacto de engranes
        o1, o2 = ms["c1"], ms["c2"]
        w1, w2 = _wi(mod, ms["n1"]), _wi(mod, ms["n2"])
        C = ms["C"]
        r1x, r1y = C[0] - P[o1][0], C[1] - P[o1][1]           # r de C respecto a cada centro
        r2x, r2y = C[0] - P[o2][0], C[1] - P[o2][1]
        if not acc:
            # V_C(1) = V_C(2):  V_O1 + ω1 ẑ×r1  =  V_O2 + ω2 ẑ×r2     (2 ecuaciones)
            add([(_vx(mod, o1), 1), (_vx(mod, o2), -1), (w1, -r1y), (w2, r2y)])
            add([(_vx(mod, o1) + 1, 1), (_vx(mod, o2) + 1, -1), (w1, r1x), (w2, -r2x)])
        else:
            sx, sy = ms["s"]
            tx, ty = -sy, sx                                  # tangente común (perpendicular a la línea de centros)
            # aceleración TANGENCIAL igual:  t·a_C(1) = t·a_C(2);  a_C = a_O + α ẑ×r − ω² r  (t·r = 0)
            c1 = tx * (-r1y) + ty * r1x
            c2 = tx * (-r2y) + ty * r2x
            wv1, wv2 = omega(ms["n1"]), omega(ms["n2"])
            add([(_vx(mod, o1), tx), (_vx(mod, o1) + 1, ty), (_vx(mod, o2), -tx), (_vx(mod, o2) + 1, -ty),
                 (w1, c1), (w2, -c2)],
                wv1 ** 2 * (tx * r1x + ty * r1y) - wv2 ** 2 * (tx * r2x + ty * r2y))
            # la distancia entre centros no cambia:  r·(a_O2 − a_O1) = −|V_O2 − V_O1|²
            rx, ry = P[o2][0] - P[o1][0], P[o2][1] - P[o1][1]
            dvx = vsol[_vx(mod, o2)] - vsol[_vx(mod, o1)]
            dvy = vsol[_vx(mod, o2) + 1] - vsol[_vx(mod, o1) + 1]
            add([(_vx(mod, o2), rx), (_vx(mod, o2) + 1, ry), (_vx(mod, o1), -rx), (_vx(mod, o1) + 1, -ry)],
                -(dvx * dvx + dvy * dvy))
    return np.array(rows), np.array(rhs)


def _filas_datos(mod, datos, acc):
    rows, rhs = [], []
    for d in datos:
        if d["tipo"] == "omega":
            r = np.zeros(mod.nu)
            r[_wi(mod, d["eslabon"])] = 1.0
            rows.append(r)
            rhs.append(d["alfa"] if acc else d["w"])
        else:
            mag, ang = d["a"] if acc else d["v"]
            for k, val in enumerate((mag * math.cos(math.radians(ang)), mag * math.sin(math.radians(ang)))):
                r = np.zeros(mod.nu)
                r[_vx(mod, d["punto"]) + k] = 1.0
                rows.append(r)
                rhs.append(val)
    if not rows:
        return np.zeros((0, mod.nu)), np.zeros(0)
    return np.array(rows), np.array(rhs)


def _pistas(mod):
    """Pistas sobre collarines, engranes y puntos sueltos, para ayudar a encontrar el error de armado."""
    t = []
    for q, a, b, n, g in mod.collars:
        gl = "la bancada" if g is None else f"el eslabón {g}"
        t.append(f"  · Collarín {'adicional ' if n is None else f'(eslabón {n}) '}en {q}: desliza sobre {a}–{b} ({gl}).")
    en_cuerpo = set()
    for bd in mod.bodies.values():
        en_cuerpo |= set(bd["rigid"])
    sueltos = [q for q in mod.pts if q not in en_cuerpo and q not in {c[0] for c in mod.collars}
               and q not in {s_[0] for s_ in mod.sliders} and q not in {a_[0] for a_ in mod.arcos}
               and q not in {a_[1] for a_ in mod.arcos} and q not in {lv["B"] for lv in mod.levas}]
    out = ""
    if t:
        out += "\nCollarines que está usando el modelo:\n" + "\n".join(t)
        out += ("\n(Un punto que en el libro está FIJO a una barra —aunque se dibuje con un bloque, como el B del "
                "problema del collarín— no es un collarín: ponlo como punto de esa barra, p. ej. con una placa de "
                "3 puntos O4–B–A. El collarín solo va donde el bloque realmente desliza.)")
    if sueltos:
        out += ("\nPuntos que no pertenecen a ningún eslabón rígido (quedan libres): "
                + ", ".join(sueltos) + ".")
    gi = getattr(mod, "gear_info", None)
    if gi:
        for n1, n2, d, ref in gi["cercanos"]:
            out += (f"\nLos engranes {n1} y {n2} están CASI tangentes (distancia entre centros {M.fmt(d)}, "
                    f"debería ser {M.fmt(ref)}): no se tomaron como engranados. Corrige un radio o un centro.")
        keyed = {tuple(sorted(k)) for k in mod.keyed}
        for n1, n2 in gi["coaxiales"]:
            if (n1, n2) not in keyed:
                out += (f"\nLos engranes {n1} y {n2} comparten el centro: giran por separado a menos que los "
                        "marques como «unidos en el mismo eje».")
    return out


def _rango(A):
    if A.size == 0:
        return 0
    s = np.linalg.svd(A, compute_uv=False)
    return int((s > s[0] * 1e-9).sum()) if s[0] > 0 else 0


def _resolver(Ac, bc, Ai, bi, mod, etapa, mtopo=None):
    A = np.vstack([Ac, Ai])
    b = np.concatenate([bc, bi])
    rk = _rango(A)
    if rk < mod.nu:
        rc = _rango(Ac)
        dof = mod.nu - rc                       # grados de libertad del mecanismo en esta posición
        dados = rk - rc                         # datos independientes que sí aportaste
        falta = mod.nu - rk
        if mtopo is not None and mtopo >= 1 and dof > mtopo:
            raise KinError(
                f"El mecanismo está en una POSICIÓN SINGULAR (punto muerto). Por el criterio de Grübler tiene "
                f"{mtopo} grado(s) de libertad, pero en esta posición tiene {dof} (típico de eslabones "
                "alineados, p. ej. manivela y acoplador de un cuatro barras en línea). Con los datos que diste "
                f"no se pueden calcular las {etapa}.\n"
                "Cambia el ángulo de la manivela (o la posición dibujada) y vuelve a intentar. Si no esperabas "
                "un punto muerto, revisa que los puntos estén bien colocados.")
        if dof > dados:
            raise KinError(
                f"Este mecanismo tiene {dof} grado(s) de libertad en esta posición, pero los datos que diste "
                f"solo fijan {dados}. Faltan {falta} dato(s) independiente(s) para calcular las {etapa}.\n"
                f"Si tu ejercicio solo da {dados}, revisa cómo armaste el mecanismo: un grado de libertad "
                "de más suele venir de un collarín/corredera que en el ejercicio no existe, o de un punto "
                "que quedó sin unir a su eslabón (por ejemplo, un pivote que debía girar con una barra)."
                + _pistas(mod))
        raise KinError(
            f"El mecanismo está en una posición singular (punto muerto) para las {etapa}: con los datos "
            "dados no se puede determinar el movimiento de todos los eslabones. Cambia la posición del "
            "mecanismo o revisa los datos.")
    x = np.linalg.lstsq(A, b, rcond=None)[0]
    res = np.linalg.norm(A @ x - b)
    if res > 1e-6 * (1 + np.linalg.norm(b)):
        raise KinError(
            f"Los datos son inconsistentes en las {etapa} (residuo {res:.3g}): hay más datos de los necesarios "
            "o contradicen al mecanismo (por ejemplo, una velocidad que no es paralela a la guía de una corredera).")
    return x, float(res)


def grados_libertad(m, mod=None):
    mod = mod or build(m)
    Ac, _ = _sistema(m, mod)
    return mod.nu - _rango(Ac)


def diagnostico(m, mod=None):
    """Movilidad por Grübler (M) y grados de libertad de la posición dibujada. Devuelve (M, dof, an)."""
    import movilidad as MV
    mod = mod or build(m)
    dof = grados_libertad(m, mod)
    an = MV.analizar(m, mod, dof)
    return an["M"], dof, an


# ----------------------------------------------------------------------------
#  2. SOLUCIÓN
# ----------------------------------------------------------------------------
def _rot(w, r):
    """ω ẑ × r  =  (−ω ry, ω rx)"""
    return (-w * r[1], w * r[0])


def resolver(m, datos):
    """datos = lista de dicts:
         {"tipo":"omega", "eslabon":n, "w":ω, "alfa":α}            (+ opcional "alfa_supuesta": True)
         {"tipo":"punto", "punto":"B", "v":(mag, ang°), "a":(mag, ang°)}   (+ opcional "a_supuesta": True)
       Devuelve un dict con todos los resultados."""
    mod = build(m)
    Ac, bc = _sistema(m, mod)
    dof = mod.nu - _rango(Ac)
    for d in datos:
        if d["tipo"] == "omega" and d["eslabon"] not in mod.bidx:
            raise KinError(f"El eslabón {d['eslabon']} no es un cuerpo rígido que gire; no se le puede dar ω.")
        if d["tipo"] == "punto" and d["punto"] not in mod.pidx:
            raise KinError(f"El punto {d['punto']} no pertenece a ningún eslabón del mecanismo.")
    try:
        import movilidad as MV
        an = MV.analizar(m, mod, dof)
        mtopo = an["M"]
    except Exception:                               # la movilidad es solo un apoyo: nunca debe tumbar el análisis
        an, mtopo = None, None
    Ai, bi = _filas_datos(mod, datos, False)
    xv, res_v = _resolver(Ac, bc, Ai, bi, mod, "velocidades", mtopo)
    Aa, ba = _sistema(m, mod, xv)
    Ai2, bi2 = _filas_datos(mod, datos, True)
    xa, res_a = _resolver(Aa, ba, Ai2, bi2, mod, "aceleraciones", mtopo)

    P = m.points
    out = {"mod": mod, "dof": dof, "datos": datos, "mov": an, "residuo": (res_v, res_a)}
    out["v"] = {q: (xv[_vx(mod, q)], xv[_vx(mod, q) + 1]) for q in mod.pts}
    out["a"] = {q: (xa[_vx(mod, q)], xa[_vx(mod, q) + 1]) for q in mod.pts}
    out["w"] = {n: xv[_wi(mod, n)] for n in mod.bnums}
    out["al"] = {n: xa[_wi(mod, n)] for n in mod.bnums}
    # eslabones sin ω propia
    for q, ang, n in mod.sliders:
        out["w"][n] = 0.0; out["al"][n] = 0.0

    # ---- movimiento relativo entre puntos del mismo eslabón: V = ω×r ;  aⁿ = −ω² r ;  aᵗ = α×r ----
    out["comp"] = []
    for n in mod.bnums:
        pts = mod.bodies[n]["rigid"]
        if len(pts) < 2:
            continue
        p0, w, al = pts[0], out["w"][n], out["al"][n]
        for q in pts[1:]:
            r = (P[q][0] - P[p0][0], P[q][1] - P[p0][1])
            out["comp"].append({"n": n, "p": p0, "q": q, "r": r, "w": w, "al": al,
                                "v": _rot(w, r), "an": (-w * w * r[0], -w * w * r[1]), "at": _rot(al, r)})

    # ---- collarines: punto coincidente de la guía, deslizamiento y Coriolis ----
    out["rel"] = []                          # collarines: velocidad y aceleración relativas (uno por collarín)
    for q, a, b, n, g in mod.collars:
        L = math.hypot(P[b][0] - P[a][0], P[b][1] - P[a][1])
        ux, uy = (P[b][0] - P[a][0]) / L, (P[b][1] - P[a][1]) / L
        ref = _ref_collarin(P, q, a, b)
        rx, ry = P[q][0] - P[ref][0], P[q][1] - P[ref][1]
        wg = 0.0 if g is None else xv[_wi(mod, g)]
        ag = 0.0 if g is None else xa[_wi(mod, g)]
        vq, va = out["v"][q], out["v"][ref]
        aq, aa = out["a"][q], out["a"][ref]
        vrel = ux * (vq[0] - va[0] + wg * ry) + uy * (vq[1] - va[1] - wg * rx)
        arel = ux * (aq[0] - aa[0] + ag * ry + wg * wg * rx) + uy * (aq[1] - aa[1] - ag * rx + wg * wg * ry)
        r = (rx, ry)
        # punto de la guía que coincide con el collarín:  V_Pg = V_ref + ω_g × r ;  a_Pg = a_ref + α_g × r − ω_g² r
        if g is None:
            vg, ag_vec, a_n, a_t = (0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (0.0, 0.0)
        else:
            vr = _rot(wg, r)
            a_n, a_t = (-wg * wg * rx, -wg * wg * ry), _rot(ag, r)
            vg = (va[0] + vr[0], va[1] + vr[1])
            ag_vec = (aa[0] + a_n[0] + a_t[0], aa[1] + a_n[1] + a_t[1])
        cor = (2 * wg * vrel * (-uy), 2 * wg * vrel * ux)          # 2 ω × V_rel
        out["rel"].append({"q": q, "vrel": vrel, "arel": arel, "ang": math.degrees(math.atan2(uy, ux)) % 360,
                           "w_guia": wg, "al_guia": ag, "coriolis": 2 * wg * vrel, "bar": (a, b), "n": n,
                           "guia": g, "ref": ref, "r": r, "u": (ux, uy),
                           "v_guia": vg, "a_guia": ag_vec, "a_guia_n": a_n, "a_guia_t": a_t,
                           "v_rel_vec": (vrel * ux, vrel * uy), "a_rel_vec": (arel * ux, arel * uy), "cor_vec": cor})
        if n is not None:
            out["w"][n] = wg; out["al"][n] = ag

    # ---- levas: B4 respecto al punto coincidente B2 de la leva (se guarda como un collarín, tipo «leva») ----
    for lv in mod.levas:
        B, c, g = lv["B"], lv["pivot"], lv["n"]
        info = contacto_leva(P[lv["c1"]], lv["r1"] + lv["rr"], P[lv["c2"]] if lv["c2"] else None,
                             lv["r2"] + lv["rr"], P[B])
        nx, ny = info["n"]
        ux, uy = -ny, nx                                                # tangente = ẑ × n
        rx, ry = P[B][0] - P[c][0], P[B][1] - P[c][1]
        wg, ag = xv[_wi(mod, g)], xa[_wi(mod, g)]
        vq, va = out["v"][B], out["v"][c]
        aq, aa = out["a"][B], out["a"][c]
        vrx, vry = vq[0] - va[0] + wg * ry, vq[1] - va[1] - wg * rx
        vrel = ux * vrx + uy * vry
        a_n, a_t = (-wg * wg * rx, -wg * wg * ry), _rot(ag, (rx, ry))
        vr = _rot(wg, (rx, ry))
        vg = (va[0] + vr[0], va[1] + vr[1])
        ag_vec = (aa[0] + a_n[0] + a_t[0], aa[1] + a_n[1] + a_t[1])
        cor = (2 * wg * vrel * (-uy), 2 * wg * vrel * ux)
        a_rel_vec = (aq[0] - ag_vec[0] - cor[0], aq[1] - ag_vec[1] - cor[1])
        arel = ux * a_rel_vec[0] + uy * a_rel_vec[1]
        arel_n = nx * a_rel_vec[0] + ny * a_rel_vec[1]
        out["rel"].append({"tipo": "leva", "q": B, "vrel": vrel, "arel": arel, "arel_n": arel_n,
                           "rho": info["rho"], "pieza": info["pieza"], "n_vec": (nx, ny),
                           "ang": math.degrees(math.atan2(uy, ux)) % 360, "w_guia": wg, "al_guia": ag,
                           "coriolis": 2 * wg * vrel, "bar": None, "n": lv["roller"], "guia": g, "ref": c,
                           "r": (rx, ry), "u": (ux, uy), "v_guia": vg, "a_guia": ag_vec, "a_guia_n": a_n,
                           "a_guia_t": a_t, "v_rel_vec": (vrel * ux, vrel * uy), "a_rel_vec": a_rel_vec,
                           "cor_vec": cor})

    # ---- correderas sobre guía circular ----
    out["arcos"] = []
    for q, c, R, n in mod.arcos:
        rx, ry = P[q][0] - P[c][0], P[q][1] - P[c][1]
        d_ = math.hypot(rx, ry)
        er = (rx / d_, ry / d_)
        v, a_ = out["v"][q], out["a"][q]
        out["arcos"].append({"q": q, "c": c, "R": R, "n": n, "er": er, "et": (-er[1], er[0]),
                             "vt": v[0] * (-er[1]) + v[1] * er[0], "v_rad": v[0] * er[0] + v[1] * er[1],
                             "at": a_[0] * (-er[1]) + a_[1] * er[0], "a_rad": a_[0] * er[0] + a_[1] * er[1]})
        out["w"][n] = out["w"].get(n, 0.0); out["al"][n] = out["al"].get(n, 0.0)

    # ---- discos que ruedan sobre una barra ----
    out["rodaduras"] = []
    for ro in mod.rodaduras:
        g = _geom_rodadura(P, ro)
        n5, g6, E, a, R = ro["n"], ro["base"], ro["E"], ro["a"], ro["R"]
        w5, al5 = out["w"][n5], out["al"][n5]
        w6 = 0.0 if g6 is None else out["w"][g6]
        al6 = 0.0 if g6 is None else out["al"][g6]
        F = g["F"]
        rE = (P[E][0] - P[a][0], P[E][1] - P[a][1])
        rF6 = (F[0] - P[a][0], F[1] - P[a][1])
        rF5 = (F[0] - P[E][0], F[1] - P[E][1])
        vF6 = tuple(out["v"][a][k] + _rot(w6, rF6)[k] for k in (0, 1))
        vF5 = tuple(out["v"][E][k] + _rot(w5, rF5)[k] for k in (0, 1))
        aF6 = tuple(out["a"][a][k] + _rot(al6, rF6)[k] - w6 * w6 * rF6[k] for k in (0, 1))
        aF5 = tuple(out["a"][E][k] + _rot(al5, rF5)[k] - w5 * w5 * rF5[k] for k in (0, 1))
        vE6 = tuple(out["v"][a][k] + _rot(w6, rE)[k] for k in (0, 1))        # punto de la barra que coincide con E
        s = sum((out["v"][E][k] - vE6[k]) * g["t"][k] for k in (0, 1))      # deslizamiento del centro sobre la barra
        out["rodaduras"].append({**ro, "F": F, "u": g["u"], "n_vec": g["n"], "t": g["t"], "w5": w5, "w6": w6,
                                 "al5": al5, "al6": al6, "vF5": vF5, "vF6": vF6, "aF5": aF5, "aF6": aF6,
                                 "vE6": vE6, "s": s, "rE": rE, "rF6": rF6, "rF5": rF5})

    # ---- engranes: velocidad y aceleración del contacto desde cada engrane ----
    out["meshes"] = []
    for ms in mod.meshes:
        o1, o2, C = ms["c1"], ms["c2"], ms["C"]
        w1, w2 = out["w"][ms["n1"]], out["w"][ms["n2"]]
        al1, al2 = out["al"][ms["n1"]], out["al"][ms["n2"]]
        r1 = (C[0] - P[o1][0], C[1] - P[o1][1])
        r2 = (C[0] - P[o2][0], C[1] - P[o2][1])
        v1 = tuple(a + b for a, b in zip(out["v"][o1], _rot(w1, r1)))
        v2 = tuple(a + b for a, b in zip(out["v"][o2], _rot(w2, r2)))
        a1 = tuple(out["a"][o1][k] + _rot(al1, r1)[k] - w1 * w1 * r1[k] for k in (0, 1))
        a2 = tuple(out["a"][o2][k] + _rot(al2, r2)[k] - w2 * w2 * r2[k] for k in (0, 1))
        sx, sy = ms["s"]
        t = (-sy, sx)
        out["meshes"].append({**ms, "v1": v1, "v2": v2, "a1": a1, "a2": a2, "t": t,
                              "at1": a1[0] * t[0] + a1[1] * t[1], "at2": a2[0] * t[0] + a2[1] * t[1],
                              "an1": a1[0] * sx + a1[1] * sy, "an2": a2[0] * sx + a2[1] * sy,
                              "w1": w1, "w2": w2, "al1": al1, "al2": al2})

    # ---- supuestos y avisos ----
    sup, avis = [], list(getattr(mod, "avisos", []))
    asum_a = []
    for d in datos:
        if d["tipo"] == "omega" and d.get("alfa_supuesta"):
            sup.append(f"No diste la aceleración angular del eslabón {d['eslabon']}: se tomó α{d['eslabon']} = 0 "
                       f"(ω{d['eslabon']} constante).")
        if d["tipo"] == "punto" and d.get("a_supuesta"):
            asum_a.append(d["punto"])
            sup.append(f"No diste la aceleración del punto {d['punto']}: se tomó a{d['punto']} = 0.")
    if asum_a:
        variables = [(n, out["al"][n]) for n in mod.bnums if abs(out["al"][n]) > 1e-9]
        if variables:
            avis.append("Con a = 0 en " + ", ".join(asum_a) + " resultan estas aceleraciones angulares: "
                        + ", ".join(f"α{n} = {_g(v)} rad/s²" for n, v in variables)
                        + ". Es decir, esos eslabones NO giran a velocidad constante. Si en tu problema el punto sí "
                          "acelera (o la manivela sí gira a ω constante), vuelve a calcular dando ese dato.")
    out["supuestos"], out["avisos"] = sup, avis
    return out


# ----------------------------------------------------------------------------
#  3. REPORTES EN TEXTO
# ----------------------------------------------------------------------------
def pol(v):
    mag = math.hypot(v[0], v[1])
    if mag < 1e-9:
        return 0.0, None
    return mag, math.degrees(math.atan2(v[1], v[0])) % 360


def _g(v, nd=3):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _sentido(x):
    if abs(x) < 1e-9:
        return "—"
    return "antihorario ↺" if x > 0 else "horario ↻"


def _vec(v, nd=3):
    return f"({_g(v[0], nd)}, {_g(v[1], nd)})"


def _mag(v, unit=""):
    mg, an = pol(v)
    return f"{_g(mg)}{(' ' + unit) if unit else ''}" + ("" if an is None else f" ∠ {_g(an, 2)}°")


def _datos_lineas(m, res):
    u = m.unit
    L = []
    for d in res["datos"]:
        if d["tipo"] == "omega":
            L.append(f"  Eslabón {d['eslabon']}:  ω = {_g(abs(d['w']))} rad/s {_sentido(d['w'])}   "
                     f"α = {_g(abs(d['alfa']))} rad/s² {_sentido(d['alfa'])}"
                     + ("   (α supuesta = 0)" if d.get("alfa_supuesta") else ""))
        else:
            L.append(f"  Punto {d['punto']}:  V = {_g(d['v'][0])} {u}/s ∠ {_g(d['v'][1])}°   "
                     f"a = {_g(d['a'][0])} {u}/s² ∠ {_g(d['a'][1])}°"
                     + ("   (a supuesta = 0)" if d.get("a_supuesta") else ""))
    return L


def _reporte_leva(L, r, res, u):
    q = r["q"]
    pieza = {"recta": "tramo recto del contorno", "arco1": "arco del círculo 1", "arco2": "arco del círculo 2"}[r["pieza"]]
    L.append(f"  Leva {r['guia']}, rodillo en {q} (contacto en el {pieza}; tangente a {_g(r['ang'])}°):")
    L.append(f"     V_{q}/{q}(leva) = V_rel = {_g(r['vrel'])} {u}/s a lo largo de la tangente (el rodillo no se separa del contorno)")
    L.append(f"     ω de la leva = {_g(r['w_guia'])} rad/s,  α = {_g(r['al_guia'])} rad/s²")
    cm = pol(r["cor_vec"])
    if cm[1] is None:
        L.append("     a_Coriolis = 2·ω·V_rel = 0")
    else:
        L.append(f"     a_Coriolis = 2·ω·V_rel = {_g(r['coriolis'])} {u}/s²  →  vector {_vec(r['cor_vec'])} = "
                 f"{_g(cm[0])} ∠ {_g(cm[1], 2)}°   (perpendicular a la tangente)")
    rho = "∞ (recta)" if r["rho"] is None else f"{_g(r['rho'])} {u}"
    L.append(f"     radio de curvatura de la trayectoria relativa: ρ = {rho};  a_rel: tangencial = {_g(r['arel'])} {u}/s²,  "
             f"normal = −V_rel²/ρ = {_g(r['arel_n'])} {u}/s²")
    L.append(f"     a_{q} = a_{q}(leva) + a_Coriolis + a_rel:   {_vec(r['a_guia'])} + {_vec(r['cor_vec'])} + "
             f"{_vec(r['a_rel_vec'])} = {_vec(res['a'][q])}")


def reporte(m, res):
    u = m.unit
    mod = res["mod"]
    P = m.points
    L = []
    L.append(f"ANÁLISIS DE VELOCIDADES Y ACELERACIONES      (longitud: {u}, tiempo: s, ángulos: °)")
    L.append("=" * 100)
    mov = res.get("mov")
    if mov:
        L.append(f"Movilidad (Grübler): M = {mov['M']}   ·   grados de libertad de esta posición: {res['dof']}")
    else:
        L.append(f"Grados de libertad del mecanismo en esta posición: {res['dof']}")
    for q, n, g in mod.soldados:
        L.append(f"Collarín en {q}: el eslabón {n} está soldado a él, así que ω{n} = ω{'bancada' if g is None else g} "
                 f"(el bloque no gira respecto a su guía).")
    for q, g in getattr(mod, "coincidentes", []):
        L.append(f"Nota: el punto {q} del collarín coincide con un punto del eslabón {g} sobre el que desliza; "
                 f"se tomó como punto coincidente (no como punto fijo de ese eslabón).")
    for n, bd in mod.gears.items():
        otros = [q for q in bd["pts"] if q != bd["center"]]
        L.append(f"Engrane {n}: centro {bd['center']}, r = {_g(bd['r'])} {u}"
                 + (f"; puntos que pertenecen a él: {', '.join(otros)}" if otros else "; sin otros puntos sobre él"))
    for ms in mod.meshes:
        L.append(f"Engranes {ms['n1']} y {ms['n2']}: contacto {ms['kind']} (detectado por tangencia) en "
                 f"C = ({_g(ms['C'][0])}, {_g(ms['C'][1])})")
    for n1, n2 in mod.keyed:
        L.append(f"Engranes {n1} y {n2}: unidos en el mismo eje (ω{n1} = ω{n2}).")
    L.append("Datos de entrada:")
    L += _datos_lineas(m, res)
    for s in res.get("supuestos", []):
        L.append("  ⚠ " + s)
    for s in res.get("avisos", []):
        L.append("  ⚠ AVISO: " + s)
    if mod.unlinked:
        L.append(f"(Puntos que no pertenecen a ningún eslabón y se ignoran: {', '.join(mod.unlinked)})")

    L += ["", "ESLABONES", "-" * 100,
          f"{'Nº':<4}{'Tipo':<22}{'ω (rad/s)':>12}  {'sentido':<14}{'α (rad/s²)':>13}  {'sentido':<14}"]
    for n in sorted(res["w"]):
        L.append(f"{n:<4}{_tipo_corto(m.links[n]['type']):<22}{_g(abs(res['w'][n])):>12}  "
                 f"{_sentido(res['w'][n]):<14}{_g(abs(res['al'][n])):>13}  {_sentido(res['al'][n]):<14}")

    L += ["", "PUNTOS", "-" * 100,
          f"{'Punto':<7}{'|V| ('+u+'/s)':>14}{'ángulo':>9}{'Vx':>12}{'Vy':>12}   "
          f"{'|a| ('+u+'/s²)':>14}{'ángulo':>9}{'ax':>12}{'ay':>12}"]
    for q in mod.pts:
        mv, av = pol(res["v"][q])
        ma, aa = pol(res["a"][q])
        L.append(f"{q:<7}{_g(mv):>14}{('—' if av is None else _g(av) + '°'):>9}"
                 f"{_g(res['v'][q][0]):>12}{_g(res['v'][q][1]):>12}   "
                 f"{_g(ma):>14}{('—' if aa is None else _g(aa) + '°'):>9}"
                 f"{_g(res['a'][q][0]):>12}{_g(res['a'][q][1]):>12}")

    if res.get("arcos"):
        L += ["", "CORREDERAS SOBRE GUÍA CIRCULAR", "-" * 100]
        for r in res["arcos"]:
            L.append(f"  Corredera {r['n']} en {r['q']} sobre la circunferencia de centro {r['c']} y radio {_g(r['R'])} {u}:")
            L.append(f"     V_{r['q']} = {_g(r['vt'])} {u}/s tangente a la guía (componente radial = {_g(r['v_rad'])})")
            L.append(f"     a_{r['q']}: tangencial aᵗ = {_g(r['at'])} {u}/s²;  normal aⁿ = V²/R = "
                     f"{_g(r['vt'] ** 2 / r['R'])} {u}/s² hacia el centro {r['c']} (componente radial = {_g(r['a_rad'])})")
    if res.get("rodaduras"):
        L += ["", "DISCOS QUE RUEDAN SIN DESLIZAR", "-" * 100]
        for r in res["rodaduras"]:
            L.append(f"  Disco {r['n']} (centro {r['E']}, radio {_g(r['R'])} {u}) sobre el eslabón {r['base']}:")
            L.append(f"     punto de contacto F = ({_g(r['F'][0])}, {_g(r['F'][1])}) {u}   (centro de rotación instantáneo relativo)")
            L.append(f"     ω{r['n']} = {_g(r['w5'])} rad/s,  α{r['n']} = {_g(r['al5'])} rad/s²;   ω{r['base']} = {_g(r['w6'])} rad/s")
            L.append(f"     Sin deslizar:  V_F(en {r['n']}) = V_F(en {r['base']}) = ({_g(r['vF5'][0])}, {_g(r['vF5'][1])}) {u}/s")
    if [r for r in res["rel"] if r.get("tipo") == "leva"]:
        L += ["", "LEVAS (B del seguidor respecto al punto coincidente B2 de la leva)", "-" * 100]
    if [r for r in res["rel"] if r.get("tipo") != "leva"]:
        L += ["", "COLLARINES (punto coincidente en el eslabón sobre el que desliza)", "-" * 100]
        for r in res["rel"]:
            q = r["q"]
            if r.get("tipo") == "leva":
                _reporte_leva(L, r, res, u)
                continue
            a, b = r["bar"]
            sg = "" if r["n"] is None else f"(eslabón {r['n']}) "
            gl = "la bancada" if r["guia"] is None else f"el eslabón {r['guia']}"
            L.append(f"  Collarín {sg}en {q}, sobre {a}–{b} = {gl} (dirección {_g(r['ang'])}°):")
            _nc, _ng, _nr = _nombres_collarin(mod, r)[:3]
            L.append(f"     V_{_nc} = V_{_ng} + V_{_nr}      a_{_nc} = a_{_ng} + a_{_nr} + 2ω×V_{_nr}   (detalle en el procedimiento)")
            L.append(f"     V_rel = {_g(r['vrel'])} {u}/s   (+ = hacia {b})")
            L.append(f"     a_rel = {_g(r['arel'])} {u}/s²   (deslizamiento, paralela a la barra)")
            L.append(f"     ω del eslabón guía = {_g(r['w_guia'])} rad/s,  α = {_g(r['al_guia'])} rad/s²")
            cm = pol(r["cor_vec"])
            if cm[1] is None:
                L.append("     a_Coriolis = 2·ω·V_rel = 0")
            else:
                L.append(f"     a_Coriolis = 2·ω·V_rel = {_g(r['coriolis'])} {u}/s²  →  vector "
                         f"{_vec(r['cor_vec'])} = {_g(cm[0])} ∠ {_g(cm[1], 2)}°   (perpendicular a la barra)")
            L.append(f"     Descomposición de la aceleración del collarín {q}:")
            L.append(f"        a_{q} = a_{q}(guía) + a_Coriolis + a_rel")
            L.append(f"        a_{q}(guía) = a_{r['ref']} + aⁿ + aᵗ = {_vec(res['a'][r['ref']])} + "
                     f"{_vec(r['a_guia_n'])} + {_vec(r['a_guia_t'])} = {_vec(r['a_guia'])}")
            sm = tuple(r["a_guia"][k] + r["cor_vec"][k] + r["a_rel_vec"][k] for k in (0, 1))
            L.append(f"        {_vec(r['a_guia'])} + {_vec(r['cor_vec'])} + {_vec(r['a_rel_vec'])} = {_vec(sm)}"
                     f"   (a_{q} = {_vec(res['a'][q])})")

    if res["meshes"]:
        L += ["", "ENGRANES (contacto sin deslizamiento)", "-" * 100]
        for ms in res["meshes"]:
            n1, n2 = ms["n1"], ms["n2"]
            L.append(f"  Engranes {n1} y {n2} ({ms['kind']}), contacto C = ({_g(ms['C'][0])}, {_g(ms['C'][1])}):")
            L.append(f"     V_C(en {n1}) = {_vec(ms['v1'])} = {_mag(ms['v1'], u + '/s')}")
            L.append(f"     V_C(en {n2}) = {_vec(ms['v2'])} = {_mag(ms['v2'], u + '/s')}     (iguales: no hay deslizamiento)")
            L.append(f"     a_C(en {n1}) = {_vec(ms['a1'])};   componente tangencial = {_g(ms['at1'])},  normal = {_g(ms['an1'])}")
            L.append(f"     a_C(en {n2}) = {_vec(ms['a2'])};   componente tangencial = {_g(ms['at2'])},  normal = {_g(ms['an2'])}")
            L.append("     (las componentes tangenciales son iguales; las normales no)")
            if abs(ms["w1"]) > 1e-12:
                L.append(f"     ω{n2}/ω{n1} = {_g(ms['w2'] / ms['w1'])}")

    L += ["", "MOVIMIENTO RELATIVO POR ESLABÓN  (punto de referencia = primer punto de cada eslabón)", "-" * 100]
    for n in mod.bnums:
        pts = mod.bodies[n]["rigid"]
        w, al = res["w"][n], res["al"][n]
        L.append(f"  Eslabón {n} ({_tipo_corto(m.links[n]['type'])}):  ω = {_g(w)} rad/s,  α = {_g(al)} rad/s²")
    for c in res["comp"]:
        n, p0, q, r = c["n"], c["p"], c["q"], c["r"]
        d = math.hypot(*r)
        th = math.degrees(math.atan2(r[1], r[0]))
        vt, at = c["w"] * d, c["al"] * d
        an = c["w"] ** 2 * d
        L.append(f"     [{n}] {q}/{p0}:  r = {_g(d)} ∠{_g(th % 360)}°   "
                 f"V = ω·r = {_g(abs(vt))} {u}/s ∠{_g((th + (90 if vt >= 0 else -90)) % 360)}°   "
                 f"a^n = ω²·r = {_g(an)} ∠{_g((th + 180) % 360)}°   "
                 f"a^t = α·r = {_g(abs(at))} ∠{_g((th + (90 if at >= 0 else -90)) % 360)}°")
    return "\n".join(L)


def _nombres_collarin(mod, r):
    """Notación de clase para el movimiento relativo: punto del collarín en su eslabón (A2), punto coincidente
    de la guía (A4) y el relativo (A2/A4).  Devuelve (A2, A4, A2/A4, n_collarín, n_guía)."""
    q, g, n = r["q"], r["guia"], r.get("n")
    if n is None or r.get("tipo") == "leva":
        c = [k for k in mod.bnums if k != g and q in mod.bodies[k]["pts"]]
        if len(c) == 1:
            n = c[0]
    nc = f"{q}{n}" if n is not None else f"{q}(collarín)"
    ng = f"{q}{g}" if g is not None else f"{q}(bancada)"
    return nc, ng, f"{nc}/{ng}", n, g


def _lineas_rel_vel(L, mod, r, v, u, leva=False):
    """Velocidades: V_A2 = V_A4 + V_A2/A4, con cada término calculado y sustituido."""
    q = r["q"]
    nc, ng, nr, n, g = _nombres_collarin(mod, r)
    if leva:
        d = f"Leva {g}, rodillo en {q}"
    else:
        a_, b_ = r["bar"]
        d = (f"Collarín en {q}: " + (f"articulado en el eslabón {n}" if n is not None else "bloque")
             + f", desliza sobre {a_}–{b_} ("
             + ("la bancada" if g is None else f"eslabón {g}") + ")")
    L.append(f"   ── {d}")
    L.append(f"        Ecuación del punto coincidente:   V_{nc} = V_{ng} + V_{nr}")
    L.append(f"           V_{nc} = velocidad del punto {q} como parte del "
             + (f"eslabón {n}" if n is not None else "collarín") + " (es la que sale de su propio eslabón, arriba)")
    L.append(f"           V_{ng} = velocidad del punto {q} como si fuera parte de "
             + ("la guía (bancada: 0)" if g is None else f"la guía (eslabón {g})")
             + ";   V_" + nr + " = deslizamiento a lo largo de la " + ("tangente al contorno" if leva else "barra"))
    if g is not None:
        L.append(f"        V_{ng} = V_{r['ref']} + ω{g} × r_{q}/{r['ref']} = {_vec(v[r['ref']])} + ω{g} × {_vec(r['r'])} = "
                 f"{_vec(v[r['ref']])} + {_vec(_rot(r['w_guia'], r['r']))} = {_vec(r['v_guia'])}")
    else:
        L.append(f"        V_{ng} = 0   (la barra está fija)")
    L.append(f"        V_{nr} = {_g(r['vrel'])} {u}/s en la dirección {_g(r['ang'])}° = {_vec(r['v_rel_vec'])}")
    sm = (r["v_guia"][0] + r["v_rel_vec"][0], r["v_guia"][1] + r["v_rel_vec"][1])
    L.append(f"        V_{nc} = V_{ng} + V_{nr} = {_vec(r['v_guia'])} + {_vec(r['v_rel_vec'])} = {_vec(sm)}"
             f"   →   |V_{nc}| = {_mag(sm, u + '/s')}   (V_{q} = {_vec(v[q])})")


def _lineas_rel_acel(L, mod, r, a, u, leva=False):
    """Aceleraciones: a_A2 = a_A4 + a_A2/A4 + 2ω4 × V_A2/A4, con cada término sustituido."""
    q = r["q"]
    nc, ng, nr, n, g = _nombres_collarin(mod, r)
    L.append(f"   ── {'Leva ' + str(g) + ', rodillo' if leva else 'Collarín'} en {q}:   "
             f"a_{nc} = a_{ng} + a_{nr} + a_Coriolis,   a_Coriolis = 2 ω{'' if g is None else g} × V_{nr}")
    if g is not None:
        L.append(f"        a_{ng} = a_{r['ref']} + α{g} × r − ω{g}² r = {_vec(a[r['ref']])} + {_vec(r['a_guia_t'])} + "
                 f"{_vec(r['a_guia_n'])} = {_vec(r['a_guia'])}")
    else:
        L.append(f"        a_{ng} = 0   (la barra está fija)")
    L.append(f"        a_Coriolis = 2 ({_g(r['w_guia'])}) ({_g(r['vrel'])}) perpendicular a la "
             f"{'tangente' if leva else 'barra'} = {_vec(r['cor_vec'])}")
    if leva:
        rho = "∞ (tramo recto: aⁿ_rel = 0)" if r["rho"] is None else f"{_g(r['rho'])} {u}"
        L.append(f"        a_{nr} = aᵗ_rel + aⁿ_rel (aⁿ_rel = −V_rel²/ρ, ρ = {rho}) = {_vec(r['a_rel_vec'])}")
    else:
        L.append(f"        a_{nr} = {_g(r['arel'])} a lo largo de la barra = {_vec(r['a_rel_vec'])}")
    sm = tuple(r["a_guia"][k] + r["cor_vec"][k] + r["a_rel_vec"][k] for k in (0, 1))
    L.append(f"        a_{nc} = {_vec(r['a_guia'])} + {_vec(r['a_rel_vec'])} + {_vec(r['cor_vec'])} = "
             f"{_vec(tuple(r['a_guia'][k] + r['a_rel_vec'][k] + r['cor_vec'][k] for k in (0, 1)))}"
             f"   →   |a_{nc}| = {_mag(sm, u + '/s²')}   (a_{q} = {_vec(a[q])})")


def procedimiento(m, res):
    """Procedimiento paso a paso: las ecuaciones vectoriales con sus números sustituidos."""
    u = m.unit
    mod = res["mod"]
    P = m.points
    v, a, W, AL = res["v"], res["a"], res["w"], res["al"]
    L = ["PROCEDIMIENTO PASO A PASO", "=" * 100,
         "Cada ecuación vectorial se escribe y se sustituye con los valores del resultado (así puedes compararla",
         "con tu polígono). Convención:  k̂ = eje z (hacia ti);  ω × r = ω k̂ × (rx î + ry ĵ) = (−ω·ry) î + (ω·rx) ĵ.",
         f"Unidades:  longitud en {u},  V en {u}/s,  a en {u}/s²,  ω en rad/s,  α en rad/s².", ""]
    L.append("0. DATOS Y SUPUESTOS")
    L += _datos_lineas(m, res)
    for s in res.get("supuestos", []):
        L.append("  ⚠ " + s)
    for s in res.get("avisos", []):
        L.append("  ⚠ AVISO: " + s)
    fijos = [q for q in mod.pts if q in m.fixed]
    if fijos:
        L.append(f"  Puntos fijos: {', '.join(fijos)}  →  V = 0 y a = 0.")
    L += ["  Cómo se resolvió: todas las ecuaciones de abajo (relativas, de guías, de contacto) se plantean a la vez "
          "como un sistema lineal", f"  y se resuelve numéricamente (equivale al polígono de velocidades y de aceleraciones). "
          f"Residuo de la solución: velocidades {res['residuo'][0]:.2e}, aceleraciones {res['residuo'][1]:.2e}.", ""]

    # ----------------------------------------------------------------- velocidades
    L.append("1. VELOCIDADES")
    L.append("   Eslabones rígidos:   V_B = V_A + ω × r_B/A")
    for n in mod.bnums:
        pts = mod.bodies[n]["rigid"]
        if len(pts) < 2:
            continue
        p0 = pts[0]
        w = W[n]
        L.append(f"   ── Eslabón {n} ({_tipo_corto(m.links[n]['type'])}),  ω{n} = {_g(w)} rad/s {_sentido(w)},  "
                 f"referencia {p0}:  V_{p0} = {_vec(v[p0])}")
        for q in pts[1:]:
            r = (P[q][0] - P[p0][0], P[q][1] - P[p0][1])
            wr = _rot(w, r)
            L.append(f"     V_{q} = V_{p0} + ω{n} × r_{q}/{p0}")
            L.append(f"        r_{q}/{p0} = {_vec(r)} {u}")
            L.append(f"        ω{n} × r_{q}/{p0} = (−({_g(w)})({_g(r[1])}), ({_g(w)})({_g(r[0])})) = {_vec(wr)} {u}/s"
                     f"   (V_{q}/{p0} = {_mag(wr)})")
            sm = (v[p0][0] + wr[0], v[p0][1] + wr[1])
            L.append(f"        V_{q} = {_vec(v[p0])} + {_vec(wr)} = {_vec(sm)}   →   |V_{q}| = {_mag(sm, u + '/s')}")
    for q, ang, n in mod.sliders:
        L.append(f"   ── Corredera {n} en {q}:  V_{q} paralela a la guía ({_g(ang)}°):  "
                 f"V_{q} = {_vec(v[q])} = {_mag(v[q], u + '/s')}")
    for r in res.get("arcos", []):
        q = r["q"]
        L.append(f"   ── Corredera {r['n']} en {q} sobre guía circular (centro {r['c']}, R = {_g(r['R'])}):   "
                 f"V_{q} ⟂ radio {r['c']}{q}  →  V_{q} = {_vec(v[q])} = {_mag(v[q], u + '/s')}")
    for r in res["rel"]:
        _lineas_rel_vel(L, mod, r, v, u, leva=(r.get("tipo") == "leva"))
    for r in res.get("rodaduras", []):
        n, bs = r["n"], r["base"]
        L.append(f"   ── Disco {n} (radio {_g(r['R'])}) rueda sin deslizar sobre el eslabón {bs}, contacto en F:   V_F(en {n}) = V_F(en {bs})")
        L.append(f"        V_F(en {n}) = V_E + ω{n} × r_F/E = {_vec(r['vF5'])}      V_F(en {bs}) = {_vec(r['vF6'])}")
        L.append(f"        (el centro E se mantiene a R de la barra: la componente normal de V_E/barra es 0)")
    for ms in res["meshes"]:
        n1, n2 = ms["n1"], ms["n2"]
        L.append(f"   ── Engranes {n1}–{n2} (contacto sin deslizamiento en C):   V_C(en {n1}) = V_C(en {n2})")
        for n, o, w, vc in ((n1, ms["c1"], ms["w1"], ms["v1"]), (n2, ms["c2"], ms["w2"], ms["v2"])):
            r = (ms["C"][0] - P[o][0], ms["C"][1] - P[o][1])
            L.append(f"        V_C(en {n}) = V_{o} + ω{n} × r_C/{o} = {_vec(v[o])} + {_vec(_rot(w, r))} = {_vec(vc)}")
    L.append("")

    # ----------------------------------------------------------------- aceleraciones
    L.append("2. ACELERACIONES")
    L.append("   Eslabones rígidos:   a_B = a_A + α × r_B/A − ω² r_B/A      (aᵗ = α × r,  aⁿ = −ω² r)")
    for n in mod.bnums:
        pts = mod.bodies[n]["rigid"]
        if len(pts) < 2:
            continue
        p0, w, al = pts[0], W[n], AL[n]
        L.append(f"   ── Eslabón {n},  ω{n} = {_g(w)} rad/s,  α{n} = {_g(al)} rad/s² {_sentido(al)},  "
                 f"referencia {p0}:  a_{p0} = {_vec(a[p0])}")
        for q in pts[1:]:
            r = (P[q][0] - P[p0][0], P[q][1] - P[p0][1])
            at, an = _rot(al, r), (-w * w * r[0], -w * w * r[1])
            L.append(f"     a_{q} = a_{p0} + α{n} × r_{q}/{p0} − ω{n}² r_{q}/{p0}")
            L.append(f"        aᵗ = α{n} × r = {_vec(at)}     aⁿ = −ω{n}² r = −({_g(w)})² {_vec(r)} = {_vec(an)}")
            sm = (a[p0][0] + at[0] + an[0], a[p0][1] + at[1] + an[1])
            L.append(f"        a_{q} = {_vec(a[p0])} + {_vec(at)} + {_vec(an)} = {_vec(sm)}   →   |a_{q}| = {_mag(sm, u + '/s²')}")
    for q, ang, n in mod.sliders:
        L.append(f"   ── Corredera {n} en {q}:  a_{q} paralela a la guía ({_g(ang)}°):  "
                 f"a_{q} = {_vec(a[q])} = {_mag(a[q], u + '/s²')}")
    for r in res.get("arcos", []):
        q = r["q"]
        L.append(f"   ── Corredera {r['n']} en {q} (guía circular):   a_{q} = aᵗ + aⁿ,   aⁿ = V²/R hacia {r['c']}")
        L.append(f"        aⁿ = ({_g(r['vt'])})² / {_g(r['R'])} = {_g(r['vt'] ** 2 / r['R'])} {u}/s²;   "
                 f"a_{q} = {_vec(a[q])} = {_mag(a[q], u + '/s²')}")
    for r in res["rel"]:
        _lineas_rel_acel(L, mod, r, a, u, leva=(r.get("tipo") == "leva"))
    for r in res.get("rodaduras", []):
        n, bs = r["n"], r["base"]
        L.append(f"   ── Disco {n} sobre el eslabón {bs}:   a_F(en {n})·t = a_F(en {bs})·t   (t = tangente en F)")
        L.append(f"        a_F(en {n}) = {_vec(r['aF5'])}     a_F(en {bs}) = {_vec(r['aF6'])}     α{n} = {_g(r['al5'])} rad/s²")
    for ms in res["meshes"]:
        n1, n2 = ms["n1"], ms["n2"]
        L.append(f"   ── Engranes {n1}–{n2}:   a_C(en {n1})·t = a_C(en {n2})·t   (t = tangente común, "
                 f"{_vec(ms['t'], 4)}),   las normales no son iguales")
        for n, o, w, al, ac in ((n1, ms["c1"], ms["w1"], ms["al1"], ms["a1"]), (n2, ms["c2"], ms["w2"], ms["al2"], ms["a2"])):
            r = (ms["C"][0] - P[o][0], ms["C"][1] - P[o][1])
            L.append(f"        a_C(en {n}) = a_{o} + α{n} × r − ω{n}² r = {_vec(a[o])} + {_vec(_rot(al, r))} + "
                     f"{_vec((-w * w * r[0], -w * w * r[1]))} = {_vec(ac)}")
        L.append(f"        componentes tangenciales:  {_g(ms['at1'])}  =  {_g(ms['at2'])};   "
                 f"normales:  {_g(ms['an1'])}  ≠  {_g(ms['an2'])}")
        L.append(f"        (distancia entre centros constante:  r·(a_O2 − a_O1) = −|V_O2 − V_O1|²)")
    return "\n".join(L)


# ----------------------------------------------------------------------------
#  4. GRÁFICAS: vectores sobre el mecanismo + polígono
# ----------------------------------------------------------------------------
COL_V = "#d6336c"
COL_A = "#1c7ed6"
COL_N = "#e8590c"        # componente normal
COL_T = "#2b9348"        # componente tangencial
COL_C = "#7c3aed"        # Coriolis
COL_R = "#8a5a2b"        # deslizamiento (relativa)


def _paneles(fig):
    """Figura completa: mecanismo a la izquierda y panel de valores a la derecha."""
    fig.clear()
    gs = fig.add_gridspec(1, 2, width_ratios=[3.3, 1.0])
    ax = fig.add_subplot(gs[0])
    info = fig.add_subplot(gs[1])
    info.axis("off")
    return ax, info


def _flecha(ax, a, b, col, lw=2.2, z=12, ls="-"):
    ax.annotate("", xy=b, xytext=a, zorder=z,
                arrowprops=dict(arrowstyle="-|>", color=col, lw=lw, shrinkA=0, shrinkB=0, mutation_scale=16,
                                linestyle=ls))


def _textos_panel(info, lineas, col):
    info.text(0, 1, "\n".join(lineas), va="top", ha="left", family="monospace", fontsize=9, color="0.1")
    info.axhline(1.0, color=col, lw=0)


def fig_puntos(m, res, tipo, fig):
    """IMAGEN: velocidades (o aceleraciones) lineales de todos los puntos, sobre el mecanismo."""
    es_v = tipo == "v"
    col = COL_V if es_v else COL_A
    u = m.unit
    unid = f"{u}/s" if es_v else f"{u}/s²"
    data = res["v"] if es_v else res["a"]
    mod = res["mod"]
    P = m.points
    ax, info = _paneles(fig)
    M.render_mechanism(m, ax, None)
    sym = "V" if es_v else "a"
    items = [(q, P[q], data[q], f"{sym}{q}") for q in mod.pts]          # (clave, punto, vector, etiqueta)
    for ms in res.get("meshes", []):                                    # contacto de engranes
        if es_v:
            items.append((f"C{ms['n1']}{ms['n2']}", ms["C"], ms["v1"], f"V_C({ms['n1']},{ms['n2']})"))
        else:
            items.append((f"C{ms['n1']}", ms["C"], ms["a1"], f"a_C∈{ms['n1']}"))
            items.append((f"C{ms['n2']}", ms["C"], ms["a2"], f"a_C∈{ms['n2']}"))
    mags = {k: math.hypot(*vec) for k, _p, vec, _l in items}
    # ---- componentes de la aceleración (aⁿ, aᵗ, Coriolis, a_rel) como cadena que parte de cada punto ----
    cadenas = []                      # (punto, [(vector, color, etiqueta, ls)], texto del panel)
    if not es_v:
        usados = set()
        for c in res.get("comp", []):
            q, p0 = c["q"], c["p"]
            if q in usados or q in m.fixed or q in {r_["q"] for r_ in res.get("rel", [])}:
                continue
            usados.add(q)
            ap = res["a"][p0]
            cad = []
            if math.hypot(*ap) > 1e-9:
                cad.append((ap, "0.45", f"a{p0}", "--"))
            if math.hypot(*c["an"]) > 1e-9:
                cad.append((c["an"], COL_N, f"aⁿ{q}/{p0}", "-"))
            if math.hypot(*c["at"]) > 1e-9:
                cad.append((c["at"], COL_T, f"aᵗ{q}/{p0}", "-"))
            if cad:
                cadenas.append((q, cad, f"{q}/{p0}: aⁿ={_g(math.hypot(*c['an']), 2)}  aᵗ={_g(math.hypot(*c['at']), 2)}"))
        for r_ in res.get("rel", []):
            q = r_["q"]
            cad = []
            if math.hypot(*r_["a_guia"]) > 1e-9:
                cad.append((r_["a_guia"], "0.45", f"a{q}(guía)", "--"))
            if math.hypot(*r_["cor_vec"]) > 1e-9:
                cad.append((r_["cor_vec"], COL_C, f"a_Cor {q}", "-"))
            if math.hypot(*r_["a_rel_vec"]) > 1e-9:
                cad.append((r_["a_rel_vec"], COL_R, f"a_rel {q}", "-"))
            if cad:
                cadenas.append((q, cad, f"{q} ({'leva' if r_.get('tipo') == 'leva' else 'collarín'}): Cor={_g(abs(r_['coriolis']), 2)}  a_rel={_g(abs(r_['arel']), 2)}"))
    for _q, cad, _t in cadenas:
        for vec, _c, _l, _ls in cad:
            mags[("c", _q, _l)] = math.hypot(*vec)
    mx = max(mags.values()) if mags else 0
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    span = max(x1 - x0, y1 - y0)
    k = 0.22 * span / mx if mx > 1e-12 else 0
    xs, ys = [x0, x1], [y0, y1]
    for key, a_, vec, lab in items:
        if mags[key] < 1e-9:
            continue
        b = (a_[0] + k * vec[0], a_[1] + k * vec[1])
        _flecha(ax, a_, b, col, 3.0 if cadenas else 2.2)
        ax.text(b[0], b[1], f" {lab} = {_g(mags[key], 2)}", color=col, fontsize=10, fontweight="bold", zorder=13,
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))
        xs.append(b[0]); ys.append(b[1])
    for q, cad, _t in cadenas:                       # cadena: a_ref → aⁿ → aᵗ  (la punta final = aceleración total)
        cur = P[q]
        for vec, c_, lab, ls in cad:
            b = (cur[0] + k * vec[0], cur[1] + k * vec[1])
            _flecha(ax, cur, b, c_, 1.7, 11, ls)
            ax.text((cur[0] + b[0]) / 2, (cur[1] + b[1]) / 2, f" {lab}", color=c_, fontsize=8, zorder=13,
                    bbox=dict(boxstyle="round,pad=0.05", fc="white", ec="none", alpha=0.8))
            xs.append(b[0]); ys.append(b[1])
            cur = b
    pad = 0.05 * span
    ax.set_xlim(min(xs) - pad, max(xs) + pad * 3)
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    nom = "Velocidades" if es_v else "Aceleraciones"
    ax.set_title(f"{nom} de los puntos   ({unid}; flechas a escala)", fontsize=13)
    L = [f"{nom.upper()} DE LOS PUNTOS", f"unidad: {unid}", ""]
    for q in mod.pts:
        mg, an = pol(data[q])
        L.append(f"{q:<5}{_g(mg):>10}  {('—' if an is None else _g(an, 1) + '°'):>8}")
        L.append(f"      ({_g(data[q][0])}, {_g(data[q][1])})")
    L += ["", "magnitud  ∠ ángulo desde +X", "(componentes x, y)"]
    if cadenas:
        L += ["", "COMPONENTES", "(naranja aⁿ hacia el centro,", " verde aᵗ ⊥ al eslabón,", " morado Coriolis, café a_rel)"]
        L += [t for _q, _c, t in cadenas]
    _textos_panel(info, L, col)
    fig.tight_layout()
    return fig


def _arco(ax, c, r, valor, col, texto, hueco=330.0, texto_ang=None):
    """Flecha curva alrededor de c: antihoraria si valor>0, horaria si valor<0.
    'hueco' = dirección (°) hacia donde se deja abierto el arco (p. ej. hacia el apoyo)."""
    if valor > 0:
        th = np.radians(np.linspace(hueco + 45, hueco + 315, 70))
    else:
        th = np.radians(np.linspace(hueco - 45, hueco - 315, 70))
    xs, ys = c[0] + r * np.cos(th), c[1] + r * np.sin(th)
    ax.plot(xs, ys, color=col, lw=2.4, zorder=12, solid_capstyle="round")
    ax.annotate("", xy=(xs[-1], ys[-1]), xytext=(xs[-4], ys[-4]), zorder=13,
                arrowprops=dict(arrowstyle="-|>", color=col, lw=2.4, shrinkA=0, shrinkB=0, mutation_scale=13))
    ang = math.radians(hueco if texto_ang is None else texto_ang)
    tx, ty = c[0] + 1.35 * r * math.cos(ang), c[1] + 1.35 * r * math.sin(ang)
    ax.text(tx, ty, texto, color=col, fontsize=10, fontweight="bold", zorder=14,
            ha="left" if math.cos(ang) >= 0.1 else ("right" if math.cos(ang) <= -0.1 else "center"),
            va="bottom" if math.sin(ang) > 0.5 else ("top" if math.sin(ang) < -0.5 else "center"),
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.88))


def fig_angular(m, res, tipo, fig):
    """IMAGEN: velocidades (o aceleraciones) angulares de los eslabones, como flechas curvas."""
    es_v = tipo == "v"
    col = COL_V if es_v else COL_A
    datos = res["w"] if es_v else res["al"]
    unid = "rad/s" if es_v else "rad/s²"
    sym = "ω" if es_v else "α"
    mod = res["mod"]
    P = m.points
    ax, info = _paneles(fig)
    M.render_mechanism(m, ax, None)
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    span = max(x1 - x0, y1 - y0)
    xs, ys = [x0, x1], [y0, y1]
    for n in mod.bnums:
        val = datos[n]
        pts = mod.bodies[n]["pts"]
        fijos = [q for q in pts if q in m.fixed]
        hueco, t_ang = 330.0, None
        if mod.bodies[n]["tipo"] == "engrane":              # el arco va dentro del engrane, alrededor de su centro
            c, r = P[mod.bodies[n]["center"]], min(0.5 * mod.bodies[n]["r"], 0.1 * span)
        elif fijos:                                          # gira sobre un apoyo: arco abierto hacia el suelo/pared
            c, r = P[fijos[0]], 0.06 * span
            hueco = m.support_dir.get(fijos[0], 270.0)
            t_ang = hueco + 180
        elif len(pts) == 2:
            a, b = P[pts[0]], P[pts[1]]
            c, r = (a[0] + 0.5 * (b[0] - a[0]), a[1] + 0.5 * (b[1] - a[1])), 0.045 * span
        else:
            c = (sum(P[q][0] for q in pts) / len(pts), sum(P[q][1] for q in pts) / len(pts))
            r = 0.05 * span
        if abs(val) < 1e-9:
            ax.text(c[0], c[1], f"{sym}{n} = 0", color=col, fontsize=10, fontweight="bold", zorder=14,
                    bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.88))
            continue
        _arco(ax, c, r, val, col, f"{sym}{n} = {_g(abs(val), 3)} {unid} " + ("↺" if val > 0 else "↻"),
              hueco, t_ang)
        xs += [c[0] - 2 * r, c[0] + 6 * r]; ys += [c[1] - 2.5 * r, c[1] + 2.5 * r]
    pad = 0.03 * span
    ax.set_xlim(min(xs) - pad, max(xs) + pad)
    ax.set_ylim(min(ys) - pad, max(ys) + pad)
    nom = "Velocidades angulares" if es_v else "Aceleraciones angulares"
    ax.set_title(f"{nom} de los eslabones   ({unid};  ↺ antihorario, ↻ horario)", fontsize=13)
    L = [f"{nom.upper()}", f"unidad: {unid}", ""]
    for n in sorted(datos):
        v = datos[n]
        L.append(f"{sym}{n:<3}{_tipo_corto(m.links[n]['type'])[:12]:<13}{_g(abs(v), 3):>9}  {_sentido(v)}")
    _textos_panel(info, L, col)
    fig.tight_layout()
    return fig


def fig_poligono(m, res, tipo, fig):
    """IMAGEN: polígono de velocidades (o de aceleraciones) a escala real, con su polo o.
       Velocidades: V_B = V_A + V_B/A  (V_B/A = ω×r) y, en collarines, V_P = V_P(guía) + V_rel.
       Aceleraciones: a_B = a_A + aⁿ_B/A + aᵗ_B/A y, en collarines, a_P = a_P(guía) + a_Coriolis + a_rel."""
    fig.clear()
    es_v = tipo == "v"
    col = COL_V if es_v else COL_A
    u = m.unit
    unid = f"{u}/s" if es_v else f"{u}/s²"
    data = res["v"] if es_v else res["a"]
    mod = res["mod"]
    mags = {q: math.hypot(*data[q]) for q in mod.pts}
    ax2 = fig.add_subplot(111)
    ax2.set_aspect("equal")
    ax2.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax2.axhline(0, color="0.7", lw=0.6); ax2.axvline(0, color="0.7", lw=0.6)
    ax2.plot([0], [0], "o", color="black", ms=7, zorder=5)
    fijos = [q for q in mod.pts if q in m.fixed]
    ax2.text(0, 0, "  o" + (f"  ({', '.join(q.lower() for q in fijos)})" if fijos else ""),
             fontsize=11, va="top", ha="left", zorder=6)
    allx, ally = [0.0], [0.0]
    leyenda = []

    def marca(t, txt, c, dx=0.0, dy=0.0, size=11):
        ax2.plot([t[0]], [t[1]], "o", color=c, ms=4, zorder=5)
        ax2.text(t[0] + dx, t[1] + dy, " " + txt, fontsize=size, fontweight="bold", color=c, zorder=6)
        allx.append(t[0]); ally.append(t[1])

    def seg(a_, b_, c, etiqueta=None, lw=1.8, ls="-"):
        if math.hypot(b_[0] - a_[0], b_[1] - a_[1]) < 1e-9:
            return
        _flecha(ax2, a_, b_, c, lw, 4, ls)
        allx.extend([a_[0], b_[0]]); ally.extend([a_[1], b_[1]])
        if etiqueta:
            ax2.text((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2, " " + etiqueta, fontsize=9, color=c, zorder=6,
                     bbox=dict(boxstyle="round,pad=0.05", fc="white", ec="none", alpha=0.8))

    for q in mod.pts:                                        # vectores totales desde el polo
        if mags[q] < 1e-9:
            continue
        t = data[q]
        _flecha(ax2, (0, 0), t, col, 2.4, 4)
        marca(t, q.lower(), col, size=13)
    for c in res["comp"]:                                    # movimiento relativo entre puntos del mismo eslabón
        p, q = c["p"], c["q"]
        tp, tq = data[p], data[q]
        if es_v:
            seg(tp, tq, "0.35", f"{q.lower()}/{p.lower()} = ω{c['n']}×r", 1.2, "--")
        else:
            mid = (tp[0] + c["an"][0], tp[1] + c["an"][1])
            seg(tp, mid, COL_N, f"aⁿ {q.lower()}/{p.lower()}")
            seg(mid, tq, COL_T, f"aᵗ {q.lower()}/{p.lower()}")
            seg(tp, tq, "0.45", None, 1.0, ":")
    for r in res["rel"]:                                     # collarines: punto coincidente de la guía
        q = r["q"]
        if es_v:
            pg = r["v_guia"]
            marca(pg, f"{q.lower()}' (guía)", "0.3", dy=0.0, size=10)
            seg(pg, data[q], COL_R, f"V_rel {q.lower()}")
        else:
            pg = r["a_guia"]
            mid = (pg[0] + r["cor_vec"][0], pg[1] + r["cor_vec"][1])
            marca(pg, f"{q.lower()}' (guía)", "0.3", size=10)
            seg(pg, mid, COL_C, f"a_Coriolis {q.lower()}")
            seg(mid, data[q], COL_R, f"a_rel {q.lower()}")
            seg((0, 0), pg, "0.45", None, 1.0, ":")
    for ms in res["meshes"]:                                 # contacto entre engranes
        c1, c2 = (ms["v1"], ms["v2"]) if es_v else (ms["a1"], ms["a2"])
        if es_v:
            marca(c1, f"c({ms['n1']},{ms['n2']})", "#0b7285", size=11)
            _flecha(ax2, (0, 0), c1, "#0b7285", 1.8, 4, "--")
        else:
            marca(c1, f"c∈{ms['n1']}", "#0b7285", size=11)
            marca(c2, f"c∈{ms['n2']}", "#0b7285", dy=0.0, size=11)
            seg(c1, c2, "#0b7285", "normal (≠)", 1.2, "--")
            _flecha(ax2, (0, 0), c1, "#0b7285", 1.4, 4, ":")
            _flecha(ax2, (0, 0), c2, "#0b7285", 1.4, 4, ":")
    w = max(max(allx) - min(allx), max(ally) - min(ally), 1e-9)
    ax2.set_xlim(min(allx) - 0.15 * w, max(allx) + 0.25 * w)
    ax2.set_ylim(min(ally) - 0.15 * w, max(ally) + 0.15 * w)
    ax2.set_xlabel(f"x ({unid})"); ax2.set_ylabel(f"y ({unid})")
    nom = "velocidades" if es_v else "aceleraciones"
    ax2.set_title(f"Polígono de {nom}   (a escala real)", fontsize=13)
    if es_v:
        pie = ("o = polo (puntos fijos).  Cada letra minúscula = extremo del vector del punto.   Punteado gris: "
               "V relativa de dos puntos del mismo eslabón (b/a = ω×r_b/a).   Café: V_rel de un collarín "
               "(desde q' = punto coincidente de la guía).")
    else:
        pie = ("o = polo.  a_B = a_A + aⁿ (naranja, hacia el centro de giro) + aᵗ (verde, ⊥ al eslabón).   "
               "Collarín: a_P = a_P(guía) + a_Coriolis (morado, ⊥ a la barra) + a_rel (café, a lo largo de la barra).")
    fig.text(0.5, 0.012, pie, fontsize=8.5, color="0.25", va="bottom", ha="center", wrap=True)
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    return fig


# (clave de archivo, título de la pestaña, función que dibuja, tipo)
def fig_centros(m, res, tipo, fig):
    """IMAGEN: centros instantáneos de velocidad (Aronhold–Kennedy); el cálculo está en centros.py."""
    import centros as CN
    return CN.fig_centros(m, res, tipo, fig)


def fig_circulo(m, res, tipo, fig):
    """IMAGEN: diagrama de círculo de los centros instantáneos; el cálculo está en centros.py."""
    import centros as CN
    return CN.fig_circulo(m, res, tipo, fig)


def texto_centros(m, res):
    """Texto del método de los centros instantáneos (nunca tumba el análisis: si falla, explica por qué)."""
    try:
        import centros as CN
        return CN.reporte(m, res)
    except Exception as e:                                                      # noqa: BLE001
        return f"No se pudo hacer el método de los centros instantáneos: {e}"


FIGURAS = [
    ("velocidades_puntos", "Velocidades de puntos", fig_puntos, "v"),
    ("velocidades_angulares", "Velocidades angulares", fig_angular, "v"),
    ("poligono_velocidades", "Polígono de velocidades", fig_poligono, "v"),
    ("aceleraciones_puntos", "Aceleraciones de puntos", fig_puntos, "a"),
    ("aceleraciones_angulares", "Aceleraciones angulares", fig_angular, "a"),
    ("poligono_aceleraciones", "Polígono de aceleraciones", fig_poligono, "a"),
    ("centros_instantaneos", "Centros instantáneos", fig_centros, "v"),
    ("diagrama_circulo", "Diagrama de círculo", fig_circulo, "v"),
]


# ----------------------------------------------------------------------------
#  5. ASISTENTE EN CONSOLA
# ----------------------------------------------------------------------------
def _num_o_vacio(s):
    s = s.strip()
    return None if s == "" else M.parse_num(s)


def _datos_omega_consola(m, mod, rpm):
    opts = [f"Eslabón {n}  ({_tipo_corto(m.links[n]['type'])}, puntos {', '.join(mod.bodies[n]['pts'])})"
            for n in mod.bnums]
    i = M.choose("¿De qué eslabón conoces la velocidad angular?", opts)
    n = mod.bnums[i]
    uw = "rpm" if rpm else "rad/s"
    w = M.ask(f"Velocidad angular del eslabón {n} ({uw}, valor positivo)", M.parse_pos)
    s = 1 if M.choose("Sentido de giro:", ["Antihorario ↺ (+)", "Horario ↻ (−)"]) == 0 else -1
    w = s * (w * 2 * math.pi / 60 if rpm else w)
    al = M.ask("Aceleración angular (rad/s², positivo; ENTER si no la conoces → se tomará 0)", _num_o_vacio)
    supuesta = al is None
    al = abs(al or 0)
    sa = 1
    if al > 0:
        sa = 1 if M.choose("Sentido de la aceleración angular:", ["Antihorario ↺ (+)", "Horario ↻ (−)"]) == 0 else -1
    else:
        print("   ⚠ Se tomará α = 0 (velocidad angular constante)." if supuesta else "   (α = 0 capturada)")
    return {"tipo": "omega", "eslabon": n, "w": w, "alfa": sa * al, "alfa_supuesta": supuesta}


def _datos_punto_consola(m, mod):
    q = M.pick_point(m, "¿De qué punto conoces la velocidad?")
    v = M.ask(f"Velocidad de {q} ({m.unit}/s, magnitud)", M.parse_pos)
    ang = M.ask("Dirección de la velocidad en grados (0-360, 0° = derecha, antihorario)", M.parse_angle)
    a = M.ask(f"Aceleración de {q} ({m.unit}/s², magnitud; ENTER si no la conoces → se tomará 0)", _num_o_vacio)
    supuesta = a is None
    a = abs(a or 0)
    ang_a = 0.0
    if a > 0:
        ang_a = M.ask("Dirección de la aceleración en grados (0-360)", M.parse_angle)
    elif supuesta:
        print(f"   ⚠ Se tomará a{q} = 0. Si no es cero en tu problema, el resultado de las α cambia.")
    return {"tipo": "punto", "punto": q, "v": (v, ang), "a": (a, ang_a), "a_supuesta": supuesta}


def _preguntar_soldaduras_consola(m, mod):
    """Para cada collarín, pregunta si algún eslabón está soldado al bloque (gira con la guía)."""
    sol = {}
    vistos = set()
    for q, _a, _b, _n, _g in mod.collars:
        if q in vistos:                      # varios collarines en el mismo punto: se pregunta una sola vez
            continue
        vistos.add(q)
        cands = mod.collar_cands.get(q, [])
        if not cands:
            continue
        print(f"\nCollarín en {q}: si un eslabón está SOLDADO al bloque, gira junto con la barra sobre la que "
              "desliza\n(ω igual en los dos); si solo está articulado con un pasador, no.")
        opts = ["No, está articulado (pasador)"] + [
            f"Sí, el eslabón {k} ({_tipo_corto(m.links[k]['type'])}) está soldado al collarín" for k in cands]
        try:
            i = M.choose(f"¿Cómo está unido al collarín en {q}?", opts, default=1)
        except M.Back:
            i = 0
        if i > 0:
            sol[q] = cands[i - 1]
    return sol


def _preguntar_engranes_unidos_consola(m, mod):
    """Engranes que comparten centro: ¿van unidos (misma ω) o giran por separado?"""
    keyed = []
    for n1, n2 in mod.gear_info["coaxiales"]:
        try:
            i = M.choose(f"Los engranes {n1} y {n2} comparten el centro. ¿Cómo están montados?",
                         ["Giran por separado (uno libre sobre el eje del otro)",
                          "Unidos en el mismo eje (misma ω)"], default=2)
        except M.Back:
            i = 0
        if i == 1:
            keyed.append((n1, n2))
    return keyed


def run_console(m):
    """Asistente en consola. Pide los datos del problema, calcula y muestra resultados."""
    print("\n" + "=" * 70)
    print("   ANÁLISIS DE VELOCIDADES Y ACELERACIONES")
    print("=" * 70)
    falta = aviso_archivos_faltantes()
    if falta:
        print("   ✗ " + falta.replace("\n", "\n     "))
        return
    try:
        guardado_sold = dict(getattr(m, "collar_soldado", None) or {})
        guardado_key = [tuple(p) for p in (getattr(m, "gear_keyed", None) or [])]
        m.collar_soldado = {}
        m.gear_keyed = []
        mod = build(m)
        if guardado_sold or guardado_key:                  # proyecto abierto con estas opciones ya elegidas
            print("El proyecto trae estas opciones guardadas: "
                  + "; ".join([f"eslabón {n} soldado al collarín en {q}" for q, n in guardado_sold.items()]
                              + [f"engranes {a}-{b} unidos" for a, b in guardado_key]))
            if M.yesno("¿Usarlas?", default="s"):
                m.collar_soldado, m.gear_keyed = guardado_sold, guardado_key
                mod = build(m)
            else:
                m.collar_soldado = _preguntar_soldaduras_consola(m, mod)
                m.gear_keyed = _preguntar_engranes_unidos_consola(m, mod)
        else:
                m.gear_keyed = _preguntar_engranes_unidos_consola(m, mod)
        mod = build(m)
        Mg, dof, an = diagnostico(m, mod)
    except KinError as e:
        print(f"   ✗ {e}")
        return
    print(f"Movilidad (Grübler): M = {Mg}.  Grados de libertad de esta posición: {dof}.")
    for n in an["notas"]:
        print("   ⚠ " + n)
    print(f"Necesitas dar {dof} dato(s) de entrada independiente(s) "
          "(p. ej. la velocidad angular de la manivela).")
    if not mod.bnums:
        print("   ✗ No hay eslabones rígidos que analizar.")
        return
    _u_rpm = {}

    def rpm():
        """La unidad de ω solo se pregunta la primera vez que hace falta (no si solo das velocidades de puntos)."""
        if "v" not in _u_rpm:
            _u_rpm["v"] = M.choose("Unidad para las velocidades angulares:", ["rad/s", "rpm"]) == 1
        return _u_rpm["v"]
    datos = []
    ultimo = None
    previos = [d for d in ((getattr(m, "_analisis", None) or {}).get("datos") or [])
               if (d["tipo"] == "omega" and d["eslabon"] in mod.bidx) or (d["tipo"] == "punto" and d["punto"] in mod.pidx)]
    if previos:
        print("El proyecto trae estos datos de entrada guardados:")
        for d in previos:
            print("   · " + (f"ω{d['eslabon']} = {_g(d['w'])} rad/s, α = {_g(d['alfa'])} rad/s²" if d["tipo"] == "omega"
                              else f"V{d['punto']} = {d['v']}, a = {d['a']}"))
        if M.yesno("¿Usarlos?", default="s"):
            datos = [dict(d) for d in previos]
    while True:
        print("\n── Datos conocidos: " + (
            "; ".join((f"ω{d['eslabon']}" if d["tipo"] == "omega" else f"V{d['punto']}") for d in datos)
            or "(ninguno)") + " ──")
        try:
            op = M.choose("¿Qué quieres hacer?", [
                "Agregar la velocidad angular de un eslabón (con su sentido)",
                "Agregar la velocidad de un punto (magnitud y dirección)",
                "Quitar el último dato",
                "CALCULAR velocidades y aceleraciones",
                "Ver el ANÁLISIS DE MOVILIDAD",
                "BARRIDO de posición (v y a contra el ángulo)",
                "GUARDAR PROYECTO (.json: mecanismo + estos datos)",
                "Generar REPORTE en PDF (con el último cálculo)",
                "Salir"])
        except M.Back:
            return
        try:
            if op == 0:
                datos.append(_datos_omega_consola(m, mod, rpm()))
            elif op == 1:
                datos.append(_datos_punto_consola(m, mod))
            elif op == 2:
                if datos:
                    datos.pop()
            elif op == 4:
                import movilidad as MV
                print("\n" + MV.reporte(m, an))
            elif op == 5:
                _barrido_consola(m, mod, rpm)
            elif op == 6:
                import proyecto as PR
                ruta = input("Nombre del archivo [proyecto.json]: ").strip() or "proyecto.json"
                m._analisis = {"datos": [dict(d) for d in datos]}
                try:
                    print("   ✓ Proyecto guardado en: " + PR.guardar(m, ruta, m._analisis))
                except PR.ProyectoError as e:
                    print(f"   ✗ {e}")
            elif op == 7:
                if ultimo is None:
                    print("   ✗ Primero calcula velocidades y aceleraciones.")
                    continue
                _pdf_consola(m, ultimo)
            elif op == 8:
                return
            else:
                if not datos:
                    print("   ✗ Agrega al menos un dato.")
                    continue
                try:
                    ultimo = resolver(m, datos)
                except KinError as e:
                    print(f"\n   ✗ {e}")
                    continue
                print("\n" + reporte(m, ultimo))
                _mostrar_consola(m, ultimo)
        except M.Back:
            print("   ↩ Cancelado.")


def _pdf_consola(m, res):
    import reporte_pdf as RP
    ruta = input("Nombre del PDF [reporte_cinematica.pdf]: ").strip() or "reporte_cinematica.pdf"
    try:
        print("   ✓ Reporte PDF: " + RP.exportar(m, res, ruta, titulo=os.path.splitext(os.path.basename(ruta))[0]
                                                 .replace("_", " ").strip() or "Análisis cinemático"))
    except (RP.ReporteError, KinError) as e:
        print(f"   ✗ {e}")


def _barrido_consola(m, mod, rpm):
    import barrido as B
    opts = [f"Giro del eslabón {n}  ({_tipo_corto(m.links[n]['type'])})" for n in mod.bnums]
    sl = [q for q, _a, _n in mod.sliders]
    opts += [f"Desplazamiento de la corredera en {q}" for q in sl]
    i = M.choose("¿Qué mueve el mecanismo (entrada)?", opts)
    if i < len(mod.bnums):
        rpm = rpm() if callable(rpm) else rpm
        n = mod.bnums[i]
        w = abs(M.ask(f"Rapidez angular constante del eslabón {n} ({'rpm' if rpm else 'rad/s'}, sin signo)",
                      M.parse_num))
        w = w * 2 * math.pi / 60 if rpm else w
        horario = M.choose("Sentido del giro", ["Antihorario", "Horario"], default=1) == 1
        w = -w if horario else w
        al = M.ask("Aceleración angular (rad/s², + antihorario; ENTER = 0)", _num_o_vacio) or 0.0
        driver = {"kind": "omega", "eslabon": n, "w": w, "alfa": al}
        if grados_libertad(m, mod) == 2:
            print("   Este mecanismo tiene 2 grados de libertad: hace falta una SEGUNDA ENTRADA para moverlo.")
            otros = [k for k in mod.bnums if k != n]
            j = M.choose("¿Qué otro eslabón es la segunda entrada?",
                         [f"Eslabón {k}  ({_tipo_corto(m.links[k]['type'])})" for k in otros])
            w2 = M.ask(f"ω del eslabón {otros[j]} ({'rpm' if rpm else 'rad/s'}, + antihorario, − horario; 0 = quieto)",
                       M.parse_num)
            driver["segunda"] = {"eslabon": otros[j], "w": w2 * 2 * math.pi / 60 if rpm else w2, "alfa": 0.0}
        ang0 = B.angulo_eslabon(m, mod, n)
        d0 = M.ask(f"Ángulo inicial del eslabón (°; ahora está en {_g(ang0, 2)}°)", M.parse_num, default=round(ang0, 4))
        d1 = M.ask("Ángulo final (°)", M.parse_num, default=round(ang0 - 360 if horario else ang0 + 360, 4))
        d0, d1 = B.orientar(d0, d1, horario)
    else:
        q = sl[i - len(mod.bnums)]
        v = M.ask(f"Velocidad constante de la corredera en {q} ({m.unit}/s, con signo a lo largo de su guía)", M.parse_num)
        driver = {"kind": "slider", "punto": q, "v": v, "a": 0.0}
        d0 = M.ask(f"Desplazamiento inicial respecto a la posición dibujada ({m.unit})", M.parse_num, default=0)
        d1 = M.ask(f"Desplazamiento final ({m.unit})", M.parse_num)
    pasos = M.ask("Número de posiciones", M.parse_int(3, 2000), default=73)
    sw = B.barrer(m, driver, d0, d1, pasos)
    print("\n" + B.reporte_barrido(m, sw))
    import matplotlib
    import matplotlib.pyplot as plt
    figs = []
    for clave, tit in (("puntos", "Barrido: puntos"), ("eslabones", "Barrido: eslabones")):
        f = plt.figure(figsize=(13, 7.5))
        B.fig_barrido(m, sw, f, clave)
        f.savefig(f"barrido_{clave}.png", dpi=150)
        print(f"   ✓ {tit}: barrido_{clave}.png")
        figs.append(f)
    B.csv_barrido(sw, "barrido.csv")
    print("   ✓ Tabla: barrido.csv")
    try:
        if M.yesno("\n¿Guardar la ANIMACIÓN del movimiento como GIF (con trayectorias y vectores de velocidad)?",
                   default="s"):
            import animacion as AN
            try:
                print("   ✓ Animación: " + AN.guardar_gif(m, sw, "animacion.gif", ver_v=True))
            except AN.AnimacionError as e:
                print(f"   ✗ {e}")
    except M.Back:
        pass
    if matplotlib.get_backend().lower() not in ("agg", "pdf", "svg", "ps", "cairo", "template"):
        plt.show()
    for f in figs:
        plt.close(f)


def _mostrar_consola(m, res):
    try:
        if not M.yesno("\n¿Generar las 8 imágenes (velocidades y aceleraciones de puntos y angulares, "
                       "sus polígonos, los centros instantáneos y el diagrama de círculo) y el procedimiento paso a paso?", default="s"):
            return
    except M.Back:
        return
    import matplotlib
    import matplotlib.pyplot as plt
    figs = []
    for clave, titulo, fn, tipo in FIGURAS:
        f = plt.figure(figsize=(13, 7.5))
        fn(m, res, tipo, f)
        f.savefig(f"{clave}.png", dpi=150)
        print(f"   ✓ {titulo}: {clave}.png")
        figs.append(f)
    with open("resultados_cinematica.txt", "w", encoding="utf-8") as fh:
        fh.write(reporte(m, res))
    print("   ✓ Resultados en texto: resultados_cinematica.txt")
    with open("procedimiento_cinematica.txt", "w", encoding="utf-8") as fh:
        fh.write(procedimiento(m, res))
    print("   ✓ Procedimiento paso a paso: procedimiento_cinematica.txt")
    with open("centros_instantaneos.txt", "w", encoding="utf-8") as fh:
        fh.write(texto_centros(m, res))
    print("   ✓ Método de los centros instantáneos: centros_instantaneos.txt")
    import verificacion as VF
    ver = VF.comprobar(m, res)
    with open("comprobacion_cinematica.txt", "w", encoding="utf-8") as fh:
        fh.write(VF.reporte(ver))
    print("   ✓ Comprobación: comprobacion_cinematica.txt")
    print("   " + VF.veredicto(ver))
    for n in ver["notas"]:
        print("   ⚠ " + n)
    if matplotlib.get_backend().lower() not in ("agg", "pdf", "svg", "ps", "cairo", "template"):
        plt.show()
    for f in figs:
        plt.close(f)


# ----------------------------------------------------------------------------
#  6. VENTANA (tkinter) – se abre desde mecanismos_app.py
# ----------------------------------------------------------------------------
def _estilos_ventana():
    """Estilos ttk de la ventana de resultados (mismos colores que la ventana principal)."""
    from tkinter import ttk
    BG, CARD, TXT, LINEC, ACC, ACC_D = "#eef1f6", "#ffffff", "#1f2937", "#d9dee8", "#2f6fed", "#1f57c7"
    st = ttk.Style()
    try:
        st.theme_use("clam")
    except Exception:                                                   # noqa: BLE001
        pass
    st.configure("TButton", background="#e8ecf4", foreground=TXT, borderwidth=0, padding=(10, 7), font=("Segoe UI", 9))
    st.map("TButton", background=[("active", "#d7deec"), ("disabled", "#f1f3f8")])
    st.configure("Accent.TButton", background=ACC, foreground="#fff", borderwidth=0, padding=(14, 9),
                 font=("Segoe UI", 10, "bold"))
    st.map("Accent.TButton", background=[("active", ACC_D), ("disabled", "#a9bff0")], foreground=[("disabled", "#fff")])
    st.configure("TCombobox", fieldbackground="#fff", bordercolor=LINEC, padding=4, arrowsize=14)
    st.map("TCombobox", fieldbackground=[("readonly", "#fff")])
    st.configure("TNotebook", background=BG, borderwidth=0)
    st.configure("TNotebook.Tab", padding=(14, 7), font=("Segoe UI", 9, "bold"), background="#dfe4ee")
    st.map("TNotebook.Tab", background=[("selected", CARD)])
    st.layout("Oculto.TNotebook.Tab", [])                              # pestañas invisibles: se navega por el menú lateral
    st.configure("Oculto.TNotebook", background=BG, borderwidth=0, tabmargins=0)
    st.configure("TScale", background=BG)


def dialogo_tk(root, m):
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    falta = aviso_archivos_faltantes()
    if falta:                                          # evita un error confuso si la carpeta quedó con versiones mezcladas
        return messagebox.showwarning("Faltan archivos", falta, parent=root)
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
    from matplotlib.figure import Figure
    import movilidad as MV
    import barrido as B
    import verificacion as VF
    import reporte_pdf as RP
    import proyecto as PR

    # si el mecanismo viene de un proyecto guardado (o ya se abrió esta ventana antes) se conservan sus opciones
    m.collar_soldado = dict(getattr(m, "collar_soldado", None) or {})
    m.gear_keyed = [tuple(p) for p in (getattr(m, "gear_keyed", None) or [])]
    try:
        mod = build(m)
        Mg, dof, an = diagnostico(m, mod)
    except KinError as e:
        return messagebox.showwarning("Velocidades y aceleraciones", str(e), parent=root)
    if not mod.bnums:
        return messagebox.showwarning("Velocidades y aceleraciones", "No hay eslabones rígidos que analizar.",
                                      parent=root)

    BG, CARD, TXT, MUT = "#eef1f6", "#ffffff", "#1f2937", "#6b7280"
    DARK, DARK2, ACC, LINEC = "#17203a", "#2a3558", "#2f6fed", "#d9dee8"
    win = tk.Toplevel(root)
    win.title("Cinemática del mecanismo: velocidades, aceleraciones, centros y barrido")
    win.geometry("1480x880")
    win.minsize(1180, 700)
    win.configure(bg=BG)
    win.columnconfigure(1, weight=1)
    win.rowconfigure(1, weight=1)
    _estilos_ventana()

    hd = tk.Frame(win, bg=DARK, height=54)                           # cabecera (igual que la ventana principal)
    hd.grid(row=0, column=0, columnspan=2, sticky="ew")
    hd.grid_propagate(False)
    tk.Label(hd, text="◬", bg=DARK, fg="#7fa6ff", font=("Segoe UI", 20, "bold")).pack(side="left", padx=(18, 6))
    tk.Label(hd, text="Cinemática del mecanismo", bg=DARK, fg="#fff", font=("Segoe UI", 14, "bold")).pack(side="left")
    tk_sub = tk.Label(hd, text="velocidades · aceleraciones · centros instantáneos · barrido", bg=DARK, fg="#8d99b8",
                      font=("Segoe UI", 9))
    tk_sub.pack(side="left", padx=18)

    left = tk.Frame(win, bg=CARD, width=430, highlightthickness=1, highlightbackground=LINEC)
    left.grid(row=1, column=0, sticky="ns", padx=(12, 6), pady=12)
    left.grid_propagate(False)
    right = tk.Frame(win, bg=BG)
    right.grid(row=1, column=1, sticky="nsew", padx=(6, 12), pady=12)
    right.rowconfigure(1, weight=1)
    right.columnconfigure(0, weight=1)

    def lab(parent, text, muted=False, bold=False, size=10, wrap=390, color=None):
        l = tk.Label(parent, text=text, bg=CARD, fg=color or (MUT if muted else TXT), anchor="w", justify="left",
                     wraplength=wrap, font=("Segoe UI", size, "bold" if bold else "normal"))
        l.pack(fill="x", padx=14, pady=2)
        return l

    lab(left, "Datos y cálculo", bold=True, size=14)
    nb_left = ttk.Notebook(left)
    nb_left.pack(fill="both", expand=True, padx=6, pady=6)
    pg1 = tk.Frame(nb_left, bg=CARD)
    pg2 = tk.Frame(nb_left, bg=CARD)
    nb_left.add(pg1, text="Un instante")
    nb_left.add(pg2, text="Barrido de posición")

    # ---------------------------------------------------------------- página 1: un instante
    def texto_dof():
        try:
            M_, d_, a_ = diagnostico(m)
        except KinError as e:
            return str(e), "#c92a2a"
        t = (f"Movilidad (Grübler): M = {M_}.  Grados de libertad de esta posición: {d_}. "
             f"Debes dar {d_} dato(s) de entrada independiente(s) (por ejemplo ω de la manivela).")
        col = MUT
        if a_["notas"]:
            t += "\n⚠ " + a_["notas"][0]
            col = "#c92a2a" if d_ > M_ >= 1 else "#b45f06"
        return t, col

    t0, c0 = texto_dof()
    dof_lb = lab(pg1, t0, muted=True, size=9, color=c0, wrap=380)
    sold_vars, key_vars = {}, {}

    def actualizar_config(*_):
        m.collar_soldado = {q: int(v.get().split()[-1]) for q, v in sold_vars.items()
                            if v.get().startswith("Soldado")}
        m.gear_keyed = [pr for pr, v in key_vars.items() if v.get().startswith("Unidos")]
        t, c = texto_dof()
        dof_lb.config(text=t, fg=c)
        refrescar_movilidad()

    con_cands = []
    for c in mod.collars:                    # una sola fila por punto (puede haber 2 collarines en el mismo punto)
        if mod.collar_cands.get(c[0]) and c[0] not in [x[0] for x in con_cands]:
            con_cands.append((c[0], mod.collar_cands[c[0]]))
    if con_cands:
        lab(pg1, "Collarines: ¿hay un eslabón soldado al bloque?", bold=True, size=10, wrap=380)
        lab(pg1, "Si está soldado, ese eslabón gira junto con la barra sobre la que desliza el bloque.",
            muted=True, size=9, wrap=380)
        for q, cs in con_cands:
            f = tk.Frame(pg1, bg=CARD)
            f.pack(fill="x", padx=14, pady=2)
            tk.Label(f, text=f"Collarín en {q}:", bg=CARD, fg=TXT, width=15, anchor="w").pack(side="left")
            sold_vars[q] = tk.StringVar(value=(f"Soldado al eslabón {m.collar_soldado[q]}"
                                               if m.collar_soldado.get(q) in cs else "Articulado (pasador)"))
            cb = ttk.Combobox(f, textvariable=sold_vars[q], state="readonly", width=24,
                              values=["Articulado (pasador)"] + [f"Soldado al eslabón {k}" for k in cs])
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", actualizar_config)
    if mod.gear_info["coaxiales"]:
        lab(pg1, "Engranes en el mismo eje: ¿giran juntos?", bold=True, size=10, wrap=380)
        for n1, n2 in mod.gear_info["coaxiales"]:
            f = tk.Frame(pg1, bg=CARD)
            f.pack(fill="x", padx=14, pady=2)
            tk.Label(f, text=f"Engranes {n1} y {n2}:", bg=CARD, fg=TXT, width=15, anchor="w").pack(side="left")
            key_vars[(n1, n2)] = tk.StringVar(value=("Unidos (misma ω)" if (n1, n2) in m.gear_keyed
                                                      else "Libres (por separado)"))
            cb = ttk.Combobox(f, textvariable=key_vars[(n1, n2)], state="readonly", width=24,
                              values=["Libres (por separado)", "Unidos (misma ω)"])
            cb.pack(side="left")
            cb.bind("<<ComboboxSelected>>", actualizar_config)

    ang_unit = tk.StringVar(value="rad/s")

    tipo = tk.StringVar(value="Velocidad angular de un eslabón")
    fr = tk.Frame(pg1, bg=CARD); fr.pack(fill="x", padx=14, pady=(10, 2))
    tk.Label(fr, text="Dato conocido:", bg=CARD, fg=TXT, width=16, anchor="w").pack(side="left")
    cb_tipo = ttk.Combobox(fr, textvariable=tipo, state="readonly", width=30,
                           values=["Velocidad angular de un eslabón", "Velocidad de un punto"])
    cb_tipo.pack(side="left")

    form = tk.Frame(pg1, bg=CARD); form.pack(fill="x", padx=14, pady=4)
    vars_ = {}

    def fila(texto, var, valores=None, ancho=14, parent=None):
        f = tk.Frame(parent or form, bg=CARD); f.pack(fill="x", pady=2)
        tk.Label(f, text=texto, bg=CARD, fg=TXT, width=30, anchor="w").pack(side="left")
        if valores is None:
            w = ttk.Entry(f, textvariable=var, width=ancho)
        else:
            w = ttk.Combobox(f, textvariable=var, values=valores, state="readonly", width=ancho)
        w.pack(side="left")
        return f

    def armar_form(*_):
        for w in form.winfo_children():
            w.destroy()
        vars_.clear()
        if tipo.get().startswith("Velocidad angular"):
            vars_["esl"] = tk.StringVar(value="")
            vars_["w"] = tk.StringVar(value="")
            vars_["sw"] = tk.StringVar(value="Antihorario ↺")
            vars_["al"] = tk.StringVar(value="")
            vars_["sa"] = tk.StringVar(value="Antihorario ↺")
            lst = [f"{n} – {_tipo_corto(m.links[n]['type'])}" for n in mod.bnums]
            fila("Eslabón", vars_["esl"], lst, 22)
            fila("Unidad de ω", ang_unit, ["rad/s", "rpm"], 10)
            fila("ω (valor)", vars_["w"])
            fila("Sentido de ω", vars_["sw"], ["Antihorario ↺", "Horario ↻"])
            fila("α (rad/s², vacío = 0)", vars_["al"])
            fila("Sentido de α", vars_["sa"], ["Antihorario ↺", "Horario ↻"])
        else:
            vars_["pt"] = tk.StringVar(value="")
            vars_["v"] = tk.StringVar(value="")
            vars_["ang"] = tk.StringVar(value="0")
            vars_["a"] = tk.StringVar(value="")
            vars_["anga"] = tk.StringVar(value="0")
            fila("Punto", vars_["pt"], list(mod.pts), 10)
            fila(f"Velocidad ({m.unit}/s)", vars_["v"])
            fila("Dirección de V (0-360°)", vars_["ang"])
            fila(f"Aceleración ({m.unit}/s², vacío = 0)", vars_["a"])
            fila("Dirección de a (0-360°)", vars_["anga"])

    cb_tipo.bind("<<ComboboxSelected>>", armar_form)
    armar_form()

    datos = []
    lb = tk.Listbox(pg1, height=5, font=("Consolas", 10))
    lb.pack(fill="x", padx=14, pady=6)
    msg = tk.Label(pg1, text="", bg=CARD, fg="#c92a2a", anchor="w", justify="left", wraplength=380,
                   font=("Segoe UI", 9))
    msg.pack(fill="x", padx=14)

    def num(s):
        return M.parse_num(s)

    def texto_dato(d):
        if d["tipo"] == "omega":
            w, al = d["w"], d["alfa"]
            return (f"ω{d['eslabon']} = {_g(abs(w))} rad/s {_sentido(w)}   α = {_g(abs(al))} rad/s²"
                    + ("  (supuesta 0)" if d.get("alfa_supuesta") else ""))
        (v, ang), (a, anga) = d["v"], d["a"]
        return (f"V{d['punto']} = {_g(v)} {m.unit}/s ∠{_g(ang)}°   a = {_g(a)} {m.unit}/s² ∠{_g(anga)}°"
                + ("  (supuesta 0)" if d.get("a_supuesta") else ""))

    def recordar_datos():
        m._analisis = {"datos": [dict(d) for d in datos]}

    def agregar():
        try:
            if tipo.get().startswith("Velocidad angular"):
                if not vars_["esl"].get():
                    raise ValueError("elige un eslabón")
                n = int(vars_["esl"].get().split("–")[0].strip())
                w = abs(num(vars_["w"].get()))
                w = w * 2 * math.pi / 60 if ang_unit.get() == "rpm" else w
                w *= 1 if vars_["sw"].get().startswith("Anti") else -1
                sup = vars_["al"].get().strip() == ""
                al = abs(num(vars_["al"].get() or "0"))
                al *= 1 if vars_["sa"].get().startswith("Anti") else -1
                datos.append({"tipo": "omega", "eslabon": n, "w": w, "alfa": al, "alfa_supuesta": sup})
                lb.insert("end", texto_dato(datos[-1]))
            else:
                if not vars_["pt"].get():
                    raise ValueError("elige un punto")
                q = vars_["pt"].get()
                v = abs(num(vars_["v"].get()))
                ang = num(vars_["ang"].get() or "0")
                sup = vars_["a"].get().strip() == ""
                a = abs(num(vars_["a"].get() or "0"))
                anga = num(vars_["anga"].get() or "0")
                datos.append({"tipo": "punto", "punto": q, "v": (v, ang), "a": (a, anga), "a_supuesta": sup})
                lb.insert("end", texto_dato(datos[-1]))
            recordar_datos()
            msg.config(text="")
        except ValueError as e:
            msg.config(text=f"✗ {e}", fg="#c92a2a")

    def quitar():
        if datos:
            datos.pop()
            lb.delete("end")
            recordar_datos()

    for d_ in ((getattr(m, "_analisis", None) or {}).get("datos") or []):      # datos de un proyecto guardado
        ok_ = (d_["tipo"] == "omega" and d_["eslabon"] in mod.bidx) or (d_["tipo"] == "punto" and d_["punto"] in mod.pidx)
        if ok_:
            datos.append(d_)
            lb.insert("end", texto_dato(d_))

    fb = tk.Frame(pg1, bg=CARD); fb.pack(fill="x", padx=14, pady=4)
    ttk.Button(fb, text="Agregar dato", command=agregar).pack(side="left")
    ttk.Button(fb, text="Quitar último", command=quitar).pack(side="left", padx=6)

    # ---------------------------------------------------------------- resultados (derecha)
    nb = ttk.Notebook(right, style="Oculto.TNotebook")                  # las pestañas se eligen en el menú lateral
    nb.grid(row=1, column=0, sticky="nsew")
    paginas = {}                                                       # título -> marco de la página

    def pestana_texto(titulo):
        f = tk.Frame(nb)
        nb.add(f, text=titulo)
        paginas[titulo] = f
        t = tk.Text(f, font=("Consolas", 9), wrap="none")
        sy = ttk.Scrollbar(f, orient="vertical", command=t.yview)
        sx = ttk.Scrollbar(f, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        sy.pack(side="right", fill="y"); sx.pack(side="bottom", fill="x"); t.pack(fill="both", expand=True)
        return t

    txt_mov = pestana_texto("Movilidad")
    txt = pestana_texto("Resultados")
    txt_proc = pestana_texto("Procedimiento")
    txt_cen = pestana_texto("Centros (texto)")
    txt_ver = pestana_texto("Comprobación")
    figs, canv = {}, {}

    def pestana_fig(clave, titulo):
        f = tk.Frame(nb); nb.add(f, text=titulo)
        paginas[titulo] = f
        figs[clave] = Figure(figsize=(13, 7.5), facecolor="white")
        canv[clave] = FigureCanvasTkAgg(figs[clave], master=f)
        tb = NavigationToolbar2Tk(canv[clave], f, pack_toolbar=False)
        tb.update(); tb.pack(side="bottom", fill="x")
        canv[clave].get_tk_widget().pack(fill="both", expand=True)
    for clave, titulo, _fn, _tp in FIGURAS:
        pestana_fig(clave, titulo)
    txt_sw = pestana_texto("Barrido (tabla)")
    pestana_fig("barrido_puntos", "Barrido: puntos")
    pestana_fig("barrido_eslabones", "Barrido: eslabones")

    # ---------------------------------------------------------------- pestaña de animación
    import animacion as AN
    f_an = tk.Frame(nb)
    nb.add(f_an, text="Animación")
    paginas["Animación"] = f_an
    fig_an = Figure(figsize=(9, 7), facecolor="white")
    canv_an = FigureCanvasTkAgg(fig_an, master=f_an)
    ctrl = tk.Frame(f_an, bg=BG)
    ctrl.pack(side="bottom", fill="x")
    canv_an.get_tk_widget().pack(fill="both", expand=True)
    anim = {"obj": None, "k": 0, "play": False, "job": None, "lock": False, "dir": 1}
    v_tray, v_vv, v_va = tk.BooleanVar(value=True), tk.BooleanVar(value=True), tk.BooleanVar(value=False)
    v_pt, v_vel = tk.StringVar(value=""), tk.StringVar(value="Normal")
    v_bumeran = tk.BooleanVar(value=True)
    RET = {"Lenta": 120, "Normal": 55, "Rápida": 20}
    msg_an = tk.Label(ctrl, text="Haz un barrido (pestaña «Barrido de posición») y aquí se reproduce el movimiento.",
                      bg=BG, fg=MUT, anchor="w", font=("Segoe UI", 9))
    msg_an.pack(fill="x", padx=8, pady=(4, 0))
    fila1 = tk.Frame(ctrl, bg=BG); fila1.pack(fill="x", padx=8, pady=2)
    fila2 = tk.Frame(ctrl, bg=BG); fila2.pack(fill="x", padx=8, pady=(0, 6))

    def mostrar_cuadro(k):
        if anim["obj"] is None:
            return
        anim["k"] = int(k)
        anim["obj"].dibujar(anim["k"])
        canv_an.draw_idle()

    def al_deslizar(v):
        if anim["lock"]:
            return
        mostrar_cuadro(float(v))

    sl = tk.Scale(fila1, from_=0, to=1, orient="horizontal", showvalue=False, command=al_deslizar, bg=BG,
                  highlightthickness=0, length=400)

    def paso():
        anim["job"] = None
        if not anim["play"] or anim["obj"] is None:
            return
        n_ = anim["obj"].n_cuadros()
        if v_bumeran.get():                                            # ida y vuelta: al llegar a un extremo da la vuelta
            k = anim["k"] + anim["dir"]
            if k >= n_ - 1:
                k, anim["dir"] = n_ - 1, -1
            elif k <= 0:
                k, anim["dir"] = 0, 1
        else:
            k = (anim["k"] + 1) % n_
        anim["lock"] = True
        sl.set(k)
        anim["lock"] = False
        mostrar_cuadro(k)
        anim["job"] = win.after(RET.get(v_vel.get(), 55), paso)

    def alternar():
        if anim["obj"] is None:
            return messagebox.showinfo("Animación", "Primero haz un barrido de posición.", parent=win)
        anim["play"] = not anim["play"]
        b_play.config(text="⏸  Pausa" if anim["play"] else "▶  Reproducir")
        if anim["play"]:
            paso()

    def reiniciar():
        anim["dir"] = 1
        anim["lock"] = True
        sl.set(0)
        anim["lock"] = False
        mostrar_cuadro(0)

    def opciones(*_):
        o = anim["obj"]
        if o is None:
            return
        o.trayectorias, o.ver_v, o.ver_a = v_tray.get(), v_vv.get(), v_va.get()
        if v_pt.get() and v_pt.get() != o.punto:
            o.cambiar_punto(v_pt.get())
        mostrar_cuadro(anim["k"])

    def guardar_gif():
        sw_ = estado["sw"]
        if not sw_:
            return messagebox.showinfo("Animación", "Primero haz un barrido de posición.", parent=win)
        ruta = filedialog.asksaveasfilename(parent=win, defaultextension=".gif", initialfile="movimiento.gif",
                                            filetypes=[("GIF animado", "*.gif")])
        if not ruta:
            return
        try:
            win.config(cursor="watch")
            msg_an.config(text="Generando el GIF… (puede tardar unos segundos)", fg=MUT)
            win.update_idletasks()
            ruta = AN.guardar_gif(m, sw_, ruta, fps=int(1000 / RET.get(v_vel.get(), 55)), punto=v_pt.get() or None,
                                  trayectorias=v_tray.get(), ver_v=v_vv.get(), ver_a=v_va.get(),
                                  bumeran=v_bumeran.get())
        except (AN.AnimacionError, Exception) as e:                       # noqa: BLE001
            win.config(cursor="")
            msg_an.config(text=f"✗ {e}", fg="#c92a2a")
            return messagebox.showerror("Animación", str(e), parent=win)
        win.config(cursor="")
        msg_an.config(text="✓ GIF guardado.", fg="#2b9348")
        messagebox.showinfo("Animación", "GIF guardado en:\n" + ruta, parent=win)

    b_play = ttk.Button(fila1, text="▶  Reproducir", command=alternar)
    b_play.pack(side="left")
    ttk.Button(fila1, text="⏮", width=3, command=reiniciar).pack(side="left", padx=4)
    sl.pack(side="left", fill="x", expand=True, padx=6)
    for etiq, var in (("Trayectorias", v_tray), ("Vectores V", v_vv), ("Vectores a", v_va)):
        tk.Checkbutton(fila2, text=etiq, variable=var, command=opciones, bg=BG, activebackground=BG).pack(side="left")
    tk.Label(fila2, text="  Gráfica del punto:", bg=BG, fg=TXT).pack(side="left")
    cb_pt = ttk.Combobox(fila2, textvariable=v_pt, state="readonly", width=6, values=[])
    cb_pt.pack(side="left")
    cb_pt.bind("<<ComboboxSelected>>", opciones)
    tk.Checkbutton(fila2, text="Ida y vuelta", variable=v_bumeran, bg=BG, activebackground=BG).pack(side="left")
    tk.Label(fila2, text="  Velocidad:", bg=BG, fg=TXT).pack(side="left")
    ttk.Combobox(fila2, textvariable=v_vel, state="readonly", width=8, values=list(RET)).pack(side="left")
    ttk.Button(fila2, text="Guardar GIF…", command=guardar_gif).pack(side="right")

    def armar_animacion():
        """Se llama después de cada barrido: prepara la película con ese resultado."""
        anim["play"] = False
        b_play.config(text="▶  Reproducir")
        if anim["job"]:
            try:
                win.after_cancel(anim["job"])
            except Exception:                                              # noqa: BLE001
                pass
        try:
            anim["obj"] = AN.Animador(m, estado["sw"], fig_an, punto=v_pt.get() or None, trayectorias=v_tray.get(),
                                    ver_v=v_vv.get(), ver_a=v_va.get())
        except AN.AnimacionError as e:
            anim["obj"] = None
            msg_an.config(text=f"✗ {e}", fg="#c92a2a")
            return
        o = anim["obj"]
        cb_pt.config(values=list(o.moviles))
        v_pt.set(o.punto)
        sl.config(to=max(1, o.n_cuadros() - 1))
        n_ok = int(estado["sw"]["ok"].sum())
        msg_an.config(text=f"{o.n_cuadros()} cuadros del barrido. Mueve el control para avanzar a mano o pulsa "
                           "Reproducir." + ("" if n_ok == len(estado["sw"]["x"]) else "  ⚠ hay posiciones sin cálculo "
                                           "(marcadas en rojo en la gráfica)."), fg=MUT)
        reiniciar()

    estado = {"res": None, "sw": None, "ver": None}

    # ---------------------------------------------------------------- método gráfico paso a paso
    import pasos as PS

    refrescos_pasos = []

    def pagina_pasos(tipo, titulo):
        f = tk.Frame(nb)
        nb.add(f, text=titulo)
        paginas[titulo] = f
        st = {"k": 0, "n": 0}
        bar = tk.Frame(f, bg=BG)
        bar.pack(side="top", fill="x", padx=8, pady=(8, 2))
        fig_ = Figure(figsize=(13, 7.5), facecolor="white")
        cv_ = FigureCanvasTkAgg(fig_, master=f)
        v_sel = tk.StringVar()
        cb = ttk.Combobox(bar, textvariable=v_sel, state="readonly", width=44, values=[])

        def dibujar():
            res_ = estado["res"]
            fig_.clear()
            if res_ is None:
                fig_.text(0.5, 0.5, "Pulsa CALCULAR y aquí aparece el método gráfico, una ecuación a la vez.",
                          ha="center", va="center", color="0.4", fontsize=12)
            else:
                try:
                    PS.fig_paso(m, res_, st["k"], tipo, fig_)
                except Exception as e:                                  # noqa: BLE001
                    fig_.clear()
                    fig_.text(0.5, 0.5, f"No se pudo dibujar este paso: {e}", ha="center", va="center",
                              color="#c92a2a", fontsize=11)
            cv_.draw()

        def ir_a(k):
            if st["n"] == 0:
                return
            st["k"] = max(0, min(st["n"] - 1, k))
            tit = cb.cget("values")
            if tit:
                v_sel.set(tit[st["k"]])
            dibujar()

        ttk.Button(bar, text="◀  Anterior", command=lambda: ir_a(st["k"] - 1)).pack(side="left")
        cb.pack(side="left", padx=8)
        ttk.Button(bar, text="Siguiente  ▶", command=lambda: ir_a(st["k"] + 1)).pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: ir_a(list(cb.cget("values")).index(v_sel.get())))
        tk.Label(bar, text=("Una ecuación vectorial por dibujo; el último paso junta todo en el polígono."),
                 bg=BG, fg=MUT, font=("Segoe UI", 9)).pack(side="left", padx=12)
        cv_.get_tk_widget().pack(fill="both", expand=True)

        def refrescar():
            if estado["res"] is None:
                st["n"] = 0
                cb.config(values=[])
                v_sel.set("")
            else:
                try:
                    tit = PS.titulos(m, estado["res"], tipo)
                except Exception as e:                                  # noqa: BLE001
                    tit = []
                    fig_.clear(); fig_.text(0.5, 0.5, f"No se pudo armar el paso a paso: {e}", ha="center",
                                            color="#c92a2a")
                st["n"] = len(tit)
                cb.config(values=tit)
                st["k"] = 0
                v_sel.set(tit[0] if tit else "")
            dibujar()
        refrescos_pasos.append(refrescar)
        dibujar()

    pagina_pasos("v", "Velocidades: paso a paso")
    pagina_pasos("a", "Aceleraciones: paso a paso")

    # ---------------------------------------------------------------- menú lateral (agrupa las pestañas)
    GRUPOS = [
        ("RESUMEN", [("Movilidad", "Movilidad"), ("Resultados", "Resultados"), ("Procedimiento", "Procedimiento"),
                     ("Comprobación", "Comprobación")]),
        ("VELOCIDADES", [("Paso a paso", "Velocidades: paso a paso"), ("Polígono completo", "Polígono de velocidades"),
                         ("Vectores en el mecanismo", "Velocidades de puntos"),
                         ("Velocidades angulares", "Velocidades angulares")]),
        ("ACELERACIONES", [("Paso a paso", "Aceleraciones: paso a paso"),
                           ("Polígono completo", "Polígono de aceleraciones"),
                           ("Vectores en el mecanismo", "Aceleraciones de puntos"),
                           ("Aceleraciones angulares", "Aceleraciones angulares")]),
        ("CENTROS INSTANTÁNEOS", [("Procedimiento", "Centros (texto)"), ("Gráfica", "Centros instantáneos"),
                                  ("Diagrama de círculo", "Diagrama de círculo")]),
        ("BARRIDO Y ANIMACIÓN", [("Animación", "Animación"), ("Tabla", "Barrido (tabla)"),
                                 ("Gráfica: puntos", "Barrido: puntos"), ("Gráfica: eslabones", "Barrido: eslabones")]),
    ]
    # barra de secciones arriba (ocupa una sola línea); al hacer clic se despliega la lista de cada sección
    barra = tk.Frame(right, bg=BG)
    barra.grid(row=0, column=0, sticky="ew", pady=(0, 6))
    items = {}                                                        # sección -> etiqueta de la barra
    sel = {"t": None, "g": None}
    ultima = {}                                                       # sección -> última página vista
    donde = {t_: g_ for g_, its in GRUPOS for _e, t_ in its}
    etiq_de = {t_: e_ for g_, its in GRUPOS for e_, t_ in its}
    migas = tk.Label(barra, text="", bg=BG, fg=MUT, font=("Segoe UI", 9))
    migas.pack(side="right", padx=8)

    def pintar():
        for g_, lb_ in items.items():
            on = g_ == sel["g"]
            lb_.config(bg=ACC if on else "#dfe4ee", fg="#ffffff" if on else TXT)
        migas.config(text=(f"{sel['g'].title()}  ›  {etiq_de.get(sel['t'], '')}" if sel["g"] else ""))

    def ir(titulo):
        if titulo not in paginas:
            return
        nb.select(paginas[titulo])
        sel["t"], sel["g"] = titulo, donde.get(titulo)
        ultima[sel["g"]] = titulo
        pintar()

    def abrir_seccion(g_):
        """Clic en una sección: muestra la última página que se veía en ella y despliega su lista."""
        its = dict(GRUPOS)[g_]
        ir(ultima.get(g_) or its[0][1])
        menu = tk.Menu(win, tearoff=0, font=("Segoe UI", 10))
        for etiqueta, titulo in its:
            menu.add_command(label=("●  " if titulo == sel["t"] else "     ") + etiqueta,
                             command=lambda t=titulo: ir(t))
        lb_ = items[g_]
        try:
            menu.tk_popup(lb_.winfo_rootx(), lb_.winfo_rooty() + lb_.winfo_height())
        finally:
            try:
                menu.grab_release()
            except Exception:                                          # noqa: BLE001
                pass

    NOMBRES = {"RESUMEN": "Resumen", "VELOCIDADES": "Velocidades", "ACELERACIONES": "Aceleraciones",
               "CENTROS INSTANTÁNEOS": "Centros instantáneos", "BARRIDO Y ANIMACIÓN": "Barrido y animación"}
    for g_, its in GRUPOS:
        lb_ = tk.Label(barra, text=NOMBRES.get(g_, g_.title()) + "  ▾", bg="#dfe4ee", fg=TXT,
                       font=("Segoe UI", 10, "bold"), padx=16, pady=8, cursor="hand2")
        lb_.pack(side="left", padx=(0, 3))
        lb_.bind("<Button-1>", lambda e, g=g_: abrir_seccion(g))
        items[g_] = lb_
    ir("Movilidad")

    def escribir(t, s):
        t.delete("1.0", "end")
        t.insert("1.0", s)

    def refrescar_movilidad():
        try:
            escribir(txt_mov, MV.reporte(m, MV.analizar(m)))
        except Exception as e:                                   # noqa: BLE001  (solo informativo)
            escribir(txt_mov, f"No se pudo analizar la movilidad: {e}")
    refrescar_movilidad()


    def calcular():
        if not datos:
            msg.config(text="✗ Agrega al menos un dato.", fg="#c92a2a")
            return
        try:
            res = resolver(m, datos)
        except KinError as e:
            msg.config(text=f"✗ {e}", fg="#c92a2a")
            return
        estado["res"] = res
        ver = VF.comprobar(m, res)
        estado["ver"] = ver
        extra = "   " + VF.veredicto(ver)
        if res["avisos"] or res["supuestos"] or not ver["ok"]:
            msg.config(text="✓ Calculado.   ⚠ " + "   ⚠ ".join(res["supuestos"] + res["avisos"]) + extra,
                       fg="#b45f06" if ver["ok"] else "#c92a2a")
        else:
            msg.config(text="✓ Calculado." + extra, fg="#2b9348")
        escribir(txt, reporte(m, res))
        escribir(txt_proc, procedimiento(m, res))
        escribir(txt_cen, texto_centros(m, res))
        escribir(txt_ver, VF.reporte(ver))
        for clave, _titulo, fn, tp in FIGURAS:
            fn(m, res, tp, figs[clave])
            canv[clave].draw()
        for f_ in refrescos_pasos:
            f_()
        ir("Resultados")

    def guardar():
        if not estado["res"]:
            return messagebox.showinfo("Guardar", "Primero calcula.", parent=win)
        base = filedialog.asksaveasfilename(parent=win, defaultextension=".png", initialfile="cinematica.png",
                                            filetypes=[("Imagen PNG", "*.png")])
        if not base:
            return
        raiz = base[:-4] if base.lower().endswith(".png") else base
        archivos = []
        for clave, _titulo, _fn, _tp in FIGURAS:
            ruta = f"{raiz}_{clave}.png"
            figs[clave].savefig(ruta, dpi=170)
            archivos.append(ruta)
        import pasos as PS_
        for tp_, nom_ in (("v", "V"), ("a", "A")):                       # método gráfico paso a paso (un PNG por paso)
            try:
                for k_ in range(len(PS_.titulos(m, estado["res"], tp_))):
                    f_ = Figure(figsize=(13, 7.5), facecolor="white")
                    PS_.fig_paso(m, estado["res"], k_, tp_, f_)
                    ruta = f"{raiz}_paso{nom_}_{k_ + 1:02d}.png"
                    f_.savefig(ruta, dpi=140)
                    archivos.append(ruta)
            except Exception:                                           # noqa: BLE001  (los pasos son un extra)
                pass
        with open(raiz + "_resultados.txt", "w", encoding="utf-8") as fh:
            fh.write(reporte(m, estado["res"]))
        archivos.append(raiz + "_resultados.txt")
        with open(raiz + "_procedimiento.txt", "w", encoding="utf-8") as fh:
            fh.write(procedimiento(m, estado["res"]))
        archivos.append(raiz + "_procedimiento.txt")
        with open(raiz + "_centros.txt", "w", encoding="utf-8") as fh:
            fh.write(texto_centros(m, estado["res"]))
        archivos.append(raiz + "_centros.txt")
        with open(raiz + "_movilidad.txt", "w", encoding="utf-8") as fh:
            fh.write(MV.reporte(m, MV.analizar(m)))
        archivos.append(raiz + "_movilidad.txt")
        with open(raiz + "_comprobacion.txt", "w", encoding="utf-8") as fh:
            fh.write(VF.reporte(estado["ver"] or VF.comprobar(m, estado["res"])))
        archivos.append(raiz + "_comprobacion.txt")
        messagebox.showinfo("Guardar", "Guardado:\n" + "\n".join(archivos), parent=win)

    def exportar_pdf():
        if not estado["res"]:
            return messagebox.showinfo("Reporte PDF", "Primero calcula.", parent=win)
        ruta = filedialog.asksaveasfilename(parent=win, defaultextension=".pdf", initialfile="reporte_cinematica.pdf",
                                            filetypes=[("Documento PDF", "*.pdf")])
        if not ruta:
            return
        try:
            win.config(cursor="watch"); win.update_idletasks()
            tit = os.path.splitext(os.path.basename(ruta))[0].replace("_", " ").strip() or "Análisis cinemático"
            RP.exportar(m, estado["res"], ruta, titulo=tit, ver=estado["ver"], barrido=estado["sw"])
        except (RP.ReporteError, KinError) as e:
            win.config(cursor="")
            return messagebox.showerror("Reporte PDF", str(e), parent=win)
        except Exception as e:                                         # noqa: BLE001
            win.config(cursor="")
            return messagebox.showerror("Reporte PDF", f"No se pudo generar el PDF ({type(e).__name__}: {e}).",
                                        parent=win)
        win.config(cursor="")
        messagebox.showinfo("Reporte PDF", "PDF guardado en:\n" + ruta, parent=win)

    def guardar_proyecto():
        ruta = filedialog.asksaveasfilename(parent=win, defaultextension=".json", initialfile="proyecto.json",
                                            filetypes=[("Proyecto de mecanismo", "*.json")])
        if not ruta:
            return
        try:
            actualizar_config()
            recordar_datos()
            ruta = PR.guardar(m, ruta, getattr(m, "_analisis", None), getattr(m, "_app", None))
        except PR.ProyectoError as e:
            return messagebox.showerror("Guardar proyecto", str(e), parent=win)
        messagebox.showinfo("Guardar proyecto", "Proyecto guardado en:\n" + ruta, parent=win)

    ttk.Button(pg1, text="CALCULAR", style="Accent.TButton", command=calcular).pack(fill="x", padx=14, pady=(10, 4))
    ttk.Button(pg1, text="Guardar imágenes y resultados…", command=guardar).pack(fill="x", padx=14, pady=2)
    fb2 = tk.Frame(pg1, bg=CARD); fb2.pack(fill="x", padx=14, pady=2)
    ttk.Button(fb2, text="Reporte PDF…", command=exportar_pdf).pack(side="left", fill="x", expand=True)
    ttk.Button(fb2, text="Guardar proyecto…", command=guardar_proyecto).pack(side="left", fill="x", expand=True,
                                                                            padx=(6, 0))

    # ---------------------------------------------------------------- página 2: barrido de posición
    lab(pg2, "Mueve el mecanismo y grafica V, a, ω y α contra el ángulo (o el desplazamiento) de entrada. "
             "El mecanismo parte de la posición dibujada y se resuelve la posición en cada paso.",
        muted=True, size=9, wrap=380)
    sl_pts = [q for q, _a, _n in mod.sliders]
    ent_opts = [f"Giro del eslabón {n} – {_tipo_corto(m.links[n]['type'])}" for n in mod.bnums] + \
               [f"Desplazamiento de la corredera en {q}" for q in sl_pts]
    sw_v = {"ent": tk.StringVar(value=ent_opts[0] if ent_opts else ""), "w": tk.StringVar(value=""),
            "sent": tk.StringVar(value="Antihorario"),
            "seg": tk.StringVar(value="(ninguna)"), "w2": tk.StringVar(value=""),
            "unit": tk.StringVar(value="rad/s"), "al": tk.StringVar(value=""),
            "d0": tk.StringVar(value=""), "d1": tk.StringVar(value=""), "n": tk.StringVar(value="73")}
    sw_form = tk.Frame(pg2, bg=CARD); sw_form.pack(fill="x", padx=14, pady=4)
    fila("Entrada (lo que se mueve)", sw_v["ent"], ent_opts, 30, sw_form)
    fr_sent = fila("Sentido del giro", sw_v["sent"], ["Antihorario", "Horario"], 12, sw_form)
    fr_w = fila("ω de entrada (rapidez, sin signo)", sw_v["w"], None, 12, sw_form)
    fr_unit = fila("Unidad de ω", sw_v["unit"], ["rad/s", "rpm"], 10, sw_form)
    fr_al = fila("α de entrada (rad/s², + antihorario)", sw_v["al"], None, 12, sw_form)
    fr_seg = fila("2.ª entrada (solo si hay 2 gdl)", sw_v["seg"],
                  ["(ninguna)"] + [f"{n} – {_tipo_corto(m.links[n]['type'])}" for n in mod.bnums], 22, sw_form)
    fr_w2 = fila("ω de la 2.ª entrada (+ antihorario)", sw_v["w2"], None, 12, sw_form)
    fr_d0 = fila("Desde (°)", sw_v["d0"], None, 12, sw_form)
    fr_d1 = fila("Hasta (°)", sw_v["d1"], None, 12, sw_form)
    fila("Número de posiciones", sw_v["n"], None, 8, sw_form)
    lab(pg2, "Para un giro: ángulos ABSOLUTOS del eslabón (medidos desde +X, como en el dibujo). Para una "
             "corredera: desplazamiento respecto a la posición dibujada. Si el mecanismo tiene 2 grados de libertad, "
             "elige una 2.ª entrada: otro eslabón que gira con su ω (0 = lo deja quieto) en proporción constante "
             "con la primera. En un giro, el sentido (antihorario u "
             "horario) lo da el selector: antihorario recorre el ángulo de menor a mayor y horario de mayor a menor "
             "(la animación sigue ese orden). En una corredera, «+ velocidad» = hacia donde apunta la guía.",
        muted=True, size=9, wrap=380)
    sw_msg = tk.Label(pg2, text="", bg=CARD, fg="#c92a2a", anchor="w", justify="left", wraplength=380,
                      font=("Segoe UI", 9))

    def rango_por_defecto(a0, horario):
        return _g(a0, 2), _g(a0 - 360 if horario else a0 + 360, 2)

    def al_cambiar_sentido(*_):
        """Si el rango es el de una vuelta completa del sentido anterior, lo cambia al del nuevo sentido."""
        s = sw_v["ent"].get()
        if not s.startswith("Giro"):
            return
        n = int(s.split("eslabón")[1].split("–")[0])
        a0 = B.angulo_eslabon(m, mod, n)
        horario = sw_v["sent"].get() == "Horario"
        if (sw_v["d0"].get(), sw_v["d1"].get()) == rango_por_defecto(a0, not horario):
            sw_v["d0"].set(rango_por_defecto(a0, horario)[0]); sw_v["d1"].set(rango_por_defecto(a0, horario)[1])

    def al_cambiar_entrada(*_):
        s = sw_v["ent"].get()
        etq = lambda fr_, txt: fr_.winfo_children()[0].config(text=txt)
        if s.startswith("Giro"):
            n = int(s.split("eslabón")[1].split("–")[0])
            a0 = B.angulo_eslabon(m, mod, n)
            sw_v["d0"].set(rango_por_defecto(a0, sw_v["sent"].get() == "Horario")[0])
            sw_v["d1"].set(rango_por_defecto(a0, sw_v["sent"].get() == "Horario")[1])
            fr_sent.pack(fill="x", pady=2, before=fr_w)
            fr_seg.pack(fill="x", pady=2, before=fr_d0)
            fr_w2.pack(fill="x", pady=2, before=fr_d0)
            etq(fr_w, "ω de entrada (rapidez, sin signo)")
            etq(fr_al, "α de entrada (rad/s², + antihorario)")
            etq(fr_d0, "Desde (° del eslabón)")
            etq(fr_d1, "Hasta (° del eslabón)")
            fr_unit.pack(fill="x", pady=2, after=fr_w)
        elif s:
            sw_v["d0"].set("0"); sw_v["d1"].set("")
            etq(fr_w, f"Velocidad de la corredera ({m.unit}/s)")
            etq(fr_al, f"Aceleración ({m.unit}/s², vacío = 0)")
            etq(fr_d0, f"Desde ({m.unit}, desplazamiento)")
            etq(fr_d1, f"Hasta ({m.unit}, desplazamiento)")
            fr_unit.pack_forget()
            fr_sent.pack_forget()                      # la corredera lleva su sentido en el signo de la velocidad
            fr_seg.pack_forget(); fr_w2.pack_forget()
    cb_ent = None
    for w_ in sw_form.winfo_children():
        for c_ in w_.winfo_children():
            if isinstance(c_, ttk.Combobox) and c_.cget("textvariable") == str(sw_v["ent"]):
                cb_ent = c_
    if cb_ent is not None:
        cb_ent.bind("<<ComboboxSelected>>", al_cambiar_entrada)
    for c_ in fr_sent.winfo_children():
        if isinstance(c_, ttk.Combobox):
            c_.bind("<<ComboboxSelected>>", al_cambiar_sentido)
    al_cambiar_entrada()

    def barrer():
        try:
            s = sw_v["ent"].get()
            if not s:
                raise ValueError("elige qué mueve el mecanismo")
            v_ = num(sw_v["w"].get())
            al_ = num(sw_v["al"].get() or "0")
            d0, d1 = num(sw_v["d0"].get()), num(sw_v["d1"].get())
            pasos = int(num(sw_v["n"].get()))
            if pasos < 3 or pasos > 2000:
                raise ValueError("el número de posiciones debe estar entre 3 y 2000")
            if s.startswith("Giro"):
                n = int(s.split("eslabón")[1].split("–")[0])
                horario = sw_v["sent"].get() == "Horario"
                v_ = abs(v_)
                if sw_v["unit"].get() == "rpm":
                    v_ = v_ * 2 * math.pi / 60
                v_ = -v_ if horario else v_
                d0, d1 = B.orientar(d0, d1, horario)
                driver = {"kind": "omega", "eslabon": n, "w": v_, "alfa": al_}
                if sw_v["seg"].get() not in ("", "(ninguna)"):
                    w2_ = num(sw_v["w2"].get() or "0")
                    if sw_v["unit"].get() == "rpm":
                        w2_ = w2_ * 2 * math.pi / 60
                    driver["segunda"] = {"eslabon": int(sw_v["seg"].get().split("–")[0]), "w": w2_, "alfa": 0.0}
            else:
                q = s.split(" en ")[-1].strip()
                driver = {"kind": "slider", "punto": q, "v": v_, "a": al_}
            m.collar_soldado = {q: int(v.get().split()[-1]) for q, v in sold_vars.items()
                                if v.get().startswith("Soldado")}
            m.gear_keyed = [pr for pr, v in key_vars.items() if v.get().startswith("Unidos")]
            sw_ = B.barrer(m, driver, d0, d1, pasos)
        except (ValueError, KinError, B.BarridoError) as e:
            sw_msg.config(text=f"✗ {e}", fg="#c92a2a")
            return
        estado["sw"] = sw_
        sw_msg.config(text=("✓ Barrido listo." if not sw_["avisos"] else "✓ Barrido listo.  ⚠ " + "  ⚠ ".join(sw_["avisos"])),
                      fg="#2b9348" if not sw_["avisos"] else "#b45f06")
        escribir(txt_sw, B.reporte_barrido(m, sw_))
        for clave, k in (("barrido_puntos", "puntos"), ("barrido_eslabones", "eslabones")):
            B.fig_barrido(m, sw_, figs[clave], k)
            canv[clave].draw()
        armar_animacion()
        ir("Animación" if anim["obj"] is not None else "Barrido (tabla)")

    def guardar_barrido():
        if not estado["sw"]:
            return messagebox.showinfo("Guardar", "Primero haz el barrido.", parent=win)
        base = filedialog.asksaveasfilename(parent=win, defaultextension=".png", initialfile="barrido.png",
                                            filetypes=[("Imagen PNG", "*.png")])
        if not base:
            return
        raiz = base[:-4] if base.lower().endswith(".png") else base
        archivos = []
        for clave in ("barrido_puntos", "barrido_eslabones"):
            ruta = f"{raiz}_{clave}.png"
            figs[clave].savefig(ruta, dpi=170)
            archivos.append(ruta)
        B.csv_barrido(estado["sw"], raiz + "_barrido.csv")
        archivos.append(raiz + "_barrido.csv")
        messagebox.showinfo("Guardar", "Guardado:\n" + "\n".join(archivos), parent=win)

    sw_msg.pack(fill="x", padx=14)
    ttk.Button(pg2, text="BARRER Y ANIMAR", style="Accent.TButton", command=barrer).pack(fill="x", padx=14, pady=(10, 4))
    ttk.Button(pg2, text="Guardar barrido (imágenes y CSV)…", command=guardar_barrido).pack(fill="x", padx=14, pady=2)
    return win


# ----------------------------------------------------------------------------
#  Demo:  python cinematica.py --demo
# ----------------------------------------------------------------------------
def _demo():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure
    m = M.demo_mechanism()
    datos = [{"tipo": "omega", "eslabon": 2, "w": 10.0, "alfa": 0.0}]     # manivela 10 rad/s antihorario
    res = resolver(m, datos)
    print(reporte(m, res))
    print()
    print(procedimiento(m, res))
    for clave, titulo, fn, tp in FIGURAS:
        f = Figure(figsize=(13, 7.5))
        fn(m, res, tp, f)
        f.savefig(f"demo_{clave}.png", dpi=130)
        print(f"Imagen: demo_{clave}.png")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        _demo()
    else:
        print("Este módulo se usa desde mecanismos.py / mecanismos_app.py.\n"
              "Prueba:  python cinematica.py --demo")
