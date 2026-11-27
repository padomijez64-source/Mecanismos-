#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CENTROS INSTANTÁNEOS DE VELOCIDAD  (complemento de mecanismos.py / cinematica.py)

Método de los centros instantáneos (teorema de Aronhold–Kennedy) para velocidades de mecanismos planos:

  1. Con n eslabones (la bancada cuenta como el 1) hay N = n(n−1)/2 centros I_ij.
  2. Los centros PRIMARIOS se ven por inspección:
        · pasador entre i y j                      →  I_ij está en el pasador
        · corredera / collarín entre i y j          →  I_ij está en el infinito, ⟂ a la guía
        · corredera sobre guía circular            →  I_1j está en el centro de la guía
        · engranes que ruedan sin deslizar         →  I_ij está en el punto de contacto
  3. Los demás salen del teorema de Aronhold–Kennedy: los tres centros de tres eslabones cualesquiera están
     sobre una misma recta.  Cada centro I_ij es la intersección de dos de esas rectas.
  4. Con la ω de un eslabón de entrada:      ω_j = ω_i · (I_1i I_ij) / (I_1j I_ij)       (I_ij está entre ... o fuera)
     y la velocidad de un punto P del eslabón j:    V_P = ω_j × r_P/I_1j     (⟂ al radio, |V| = ω_j · |P − I_1j|).

El método da VELOCIDADES (no aceleraciones). Aquí se hace de forma independiente de la solución matricial de
cinematica.py y al final se compara con ella: si coinciden, el resultado queda comprobado por otro método.

Uso:   import centros as CN;  an = CN.analizar(m, res);  print(CN.reporte(m, res, an))
Las levas (el centro leva–seguidor está sobre la normal común, no en un punto conocido) se calculan numéricamente
a partir de la solución y así se indica.
"""
import math
import itertools

import numpy as np

import cinematica as K
import mecanismos as M


class CentrosError(Exception):
    """No se pudo hacer el análisis de centros (mensaje listo para mostrar)."""


def _k(v):
    """k̂ × v"""
    return (-v[1], v[0])


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _nrm(a):
    return math.hypot(a[0], a[1])


# ----------------------------------------------------------------------------
#  Centros:  ("p", x, y)  o  ("inf", ux, uy)  (u = dirección de las rectas que pasan por ese centro)
# ----------------------------------------------------------------------------
def _es_fin(c):
    return c is not None and c[0] == "p"


def _pos(c):
    return (c[1], c[2])


def _recta(c1, c2, tol):
    """Recta (punto, dirección unitaria) que pasa por dos centros; None si es degenerada."""
    if c1 is None or c2 is None:
        return None
    if _es_fin(c1) and _es_fin(c2):
        d = _sub(_pos(c2), _pos(c1))
        n = _nrm(d)
        if n <= tol:
            return None
        return (_pos(c1), (d[0] / n, d[1] / n))
    if _es_fin(c1):
        return (_pos(c1), (c2[1], c2[2]))
    if _es_fin(c2):
        return (_pos(c2), (c1[1], c1[2]))
    return None                                   # dos centros en el infinito: es la recta del infinito


def _interseccion(r1, r2, tol):
    """Cruce de dos rectas: centro finito, o centro en el infinito si son paralelas (y distintas). None si coinciden."""
    (p1, d1), (p2, d2) = r1, r2
    den = _cross(d1, d2)
    if abs(den) < 1e-9:
        if abs(_cross(_sub(p2, p1), d1)) <= tol:
            return None                           # la misma recta: no define nada
        return ("inf", d1[0], d1[1])
    t = _cross(_sub(p2, p1), d2) / den
    return ("p", p1[0] + t * d1[0], p1[1] + t * d1[1])


def _mismo(c1, c2, tol):
    if c1 is None or c2 is None:
        return False
    if _es_fin(c1) != _es_fin(c2):
        return False
    if _es_fin(c1):
        return _nrm(_sub(_pos(c1), _pos(c2))) <= tol
    return abs(_cross((c1[1], c1[2]), (c2[1], c2[2]))) < 1e-6


# ----------------------------------------------------------------------------
#  Etiquetas
# ----------------------------------------------------------------------------
def _lb(x):
    """Etiqueta de un cuerpo para mostrar (el bloque de un collarín sin número se llama c<punto>)."""
    return f"c{x[1]}" if isinstance(x, tuple) else str(x)


def _nom(i, j, orden):
    a, b = sorted((i, j), key=lambda x: orden.index(x))
    if isinstance(a, int) and isinstance(b, int) and a < 10 and b < 10:
        return f"I{a}{b}"
    return f"I({_lb(a)},{_lb(b)})"


def _clave(i, j, orden):
    return tuple(sorted((i, j), key=lambda x: orden.index(x)))


def _etq(x):
    return "bancada" if x == 1 else _lb(x)


# ----------------------------------------------------------------------------
#  1. Cuerpos y uniones del modelo
# ----------------------------------------------------------------------------
def _cuerpos_y_uniones(m, res):
    """Lista de cuerpos (con su campo de velocidades) y de uniones primarias."""
    mod = res["mod"]
    P = m.points
    v, W = res["v"], res["w"]
    G = 1                                          # la bancada es el eslabón 1
    alias = {}
    cuerpos = {G: {"w": 0.0, "p0": (0.0, 0.0), "v0": (0.0, 0.0), "pts": [], "desc": "bancada"}}
    for n in mod.bnums:
        pts = list(mod.bodies[n]["rigid"])
        p0 = pts[0]
        cuerpos[n] = {"w": W[n], "p0": P[p0], "v0": v[p0], "pts": pts, "desc": K._tipo_corto(m.links[n]["type"])}
    for n1, n2 in mod.keyed:                       # engranes en el mismo eje: se mueven igual
        alias[n2] = n1
    for q, ns, g in mod.soldados:                  # eslabón soldado al collarín: el bloque ES ese eslabón
        alias[("c", q)] = ns

    def lab(x):
        while x in alias:
            x = alias[x]
        return x

    uniones = []                                   # (i, j, centro, texto, tipo)
    for q, ang, n in mod.sliders:
        cuerpos[n] = {"w": 0.0, "p0": P[q], "v0": v[q], "pts": [q], "desc": "corredera"}
    for r in res.get("arcos", []):
        n = r["n"]
        cuerpos[n] = {"w": r["vt"] / r["R"], "p0": P[r["q"]], "v0": v[r["q"]], "pts": [r["q"]],
                      "desc": "corredera en guía circular"}
    bloque_de = {}                                 # punto -> etiqueta del bloque del collarín
    for r in res["rel"]:
        if r.get("tipo") == "leva":
            continue
        q = r["q"]
        n = r.get("n")
        cb = lab(("c", q)) if ("c", q) in alias else (("c", q) if n is None else n)
        bloque_de[q] = cb
        if cb not in cuerpos:
            cuerpos[cb] = {"w": r["w_guia"], "p0": P[q], "v0": v[q], "pts": [q], "desc": "collarín"}
    # orden de las etiquetas: bancada, números, luego el resto
    orden = [G] + sorted([x for x in cuerpos if x != G and isinstance(x, int)]) + \
            sorted([x for x in cuerpos if not isinstance(x, int)], key=str)
    # ---- pasadores: puntos compartidos por 2 o más cuerpos (incluida la bancada) ----
    for q in mod.pts:
        dueños = [k for k in mod.bnums if q in mod.bodies[k]["rigid"]]
        dueños = [lab(k) for k in dueños]
        if q in m.fixed:
            dueños.append(G)
        if q in bloque_de:
            dueños.append(bloque_de[q])
        for q2, ang, n in mod.sliders:
            if q2 == q:
                dueños.append(n)
        for r in res.get("arcos", []):
            if r["q"] == q:
                dueños.append(r["n"])
        dueños = list(dict.fromkeys(dueños))
        for i, j in itertools.combinations(dueños, 2):
            uniones.append((i, j, ("p", P[q][0], P[q][1]), f"pasador en {q}", "pasador"))
    # ---- correderas (guía fija): infinito ⟂ a la guía ----
    for q, ang, n in mod.sliders:
        a = math.radians(ang)
        uniones.append((G, n, ("inf", -math.sin(a), math.cos(a)), f"corredera en {q} (guía a {K._g(ang % 180)}°): "
                        "en el infinito, ⟂ a la guía", "corredera"))
    # ---- correderas sobre guía circular: centro de la guía ----
    for r in res.get("arcos", []):
        c = P[r["c"]]
        uniones.append((G, r["n"], ("p", c[0], c[1]), f"corredera {r['n']} sobre guía circular: en el centro {r['c']}",
                        "arco"))
    # ---- collarines: infinito ⟂ a la barra guía ----
    for r in res["rel"]:
        if r.get("tipo") == "leva":
            continue
        q = r["q"]
        ux, uy = r["u"]
        g = G if r["guia"] is None else lab(r["guia"])
        cb = bloque_de[q]
        if cb != g:
            uniones.append((g, cb, ("inf", -uy, ux), f"collarín en {q} sobre {r['bar'][0]}–{r['bar'][1]}: en el "
                            "infinito, ⟂ a la barra", "collarin"))
    # ---- engranes: punto de contacto ----
    for ms in mod.meshes:
        i, j = lab(ms["n1"]), lab(ms["n2"])
        if i != j:
            uniones.append((i, j, ("p", ms["C"][0], ms["C"][1]),
                            f"engranes {ms['n1']}–{ms['n2']}: en el punto de contacto (ruedan sin deslizar)", "engrane"))
    # ---- disco que rueda sin deslizar sobre una barra: punto de contacto F ----
    for ro in res.get("rodaduras", []):
        i, j = lab(ro["n"]), lab(ro["base"])
        if i != j:
            uniones.append((i, j, ("p", float(ro["F"][0]), float(ro["F"][1])),
                            f"disco {ro['n']} rueda sin deslizar sobre el eslabón {ro['base']}: en el punto de contacto F",
                            "rodadura"))
    # filtra uniones entre una etiqueta y sí misma
    uniones = [u for u in uniones if u[0] != u[1] and u[0] in cuerpos and u[1] in cuerpos]
    return cuerpos, uniones, orden, lab


# ----------------------------------------------------------------------------
#  2. Centros numéricos a partir de la solución (para comprobar y para lo que no se pueda construir)
# ----------------------------------------------------------------------------
def _centro_numerico(ci, cj, wmax):
    wi, wj = ci["w"], cj["w"]
    Ai = _sub(ci["v0"], (wi * -ci["p0"][1], wi * ci["p0"][0]))        # V_i0 − ω_i k×P_i0
    Aj = _sub(cj["v0"], (wj * -cj["p0"][1], wj * cj["p0"][0]))
    D = _sub(Aj, Ai)
    dw = wi - wj
    esc = max(wmax, 1e-12)
    if abs(dw) <= 1e-9 * esc:
        n = _nrm(D)
        if n <= 1e-9 * max(1.0, _nrm(ci["v0"]), _nrm(cj["v0"])):
            return None                                               # mismo movimiento: no hay centro
        return ("inf", -D[1] / n, D[0] / n)
    return ("p", D[1] / dw, -D[0] / dw)


# ----------------------------------------------------------------------------
#  3. Análisis completo
# ----------------------------------------------------------------------------
def analizar(m, res):
    """Devuelve un dict con los centros (primarios, Aronhold–Kennedy y comprobación numérica), ω y V por centros."""
    cuerpos, uniones, orden, lab = _cuerpos_y_uniones(m, res)
    P = m.points
    mod = res["mod"]
    xs = [P[q][0] for q in mod.pts]
    ys = [P[q][1] for q in mod.pts]
    esc = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    tol = 1e-7 * esc
    wmax = max([abs(c["w"]) for c in cuerpos.values()] + [1e-12])
    n = len(orden)
    pares = [(orden[a], orden[b]) for a in range(n) for b in range(a + 1, n)]

    # numéricos (para comprobar y para completar)
    num = {}
    for i, j in pares:
        num[(i, j)] = _centro_numerico(cuerpos[i], cuerpos[j], wmax)

    # primarios
    C, origen = {}, {}
    for i, j, c, txt, tipo in uniones:
        k = _clave(i, j, orden)
        if k in C:
            continue
        C[k] = c
        origen[k] = {"tipo": "primario", "texto": txt, "como": tipo}

    # Aronhold–Kennedy
    pasos = []
    cambia = True
    while cambia:
        cambia = False
        for i, j in pares:
            if (i, j) in C:
                continue
            cands = []
            for k in [orden[0]] + [x for x in orden if x != orden[0]]:
                if k in (i, j):
                    continue
                a, b = _clave(i, k, orden), _clave(j, k, orden)
                if a in C and b in C:
                    r = _recta(C[a], C[b], tol)
                    if r is not None:
                        cands.append((k, a, b, r))
            hecho = False
            for (k1, a1, b1, r1), (k2, a2, b2, r2) in itertools.combinations(cands, 2):
                c = _interseccion(r1, r2, tol)
                if c is None:
                    continue
                C[(i, j)] = c
                origen[(i, j)] = {"tipo": "kennedy", "k": (k1, a1, b1), "l": (k2, a2, b2)}
                pasos.append((i, j))
                hecho = cambia = True
                break
            if hecho:
                continue
    # lo que no se pudo construir → numérico
    for i, j in pares:
        if (i, j) not in C and num.get((i, j)) is not None:
            C[(i, j)] = num[(i, j)]
            origen[(i, j)] = {"tipo": "numerico"}

    # comprobación de cada centro contra el numérico
    maxdif = 0.0
    discrepan = []
    for k, c in C.items():
        c2 = num.get(k)
        if c2 is None:
            continue
        if _es_fin(c) and _es_fin(c2):
            d = _nrm(_sub(_pos(c), _pos(c2))) / esc
            maxdif = max(maxdif, d)
            if d > 1e-5:
                discrepan.append(k)
        elif _es_fin(c) != _es_fin(c2):
            discrepan.append(k)

    # ---- ω por centros ----
    entrada = None
    for d in res.get("datos", []):
        if d.get("tipo") == "omega" and d.get("eslabon") in cuerpos and abs(cuerpos[d["eslabon"]]["w"]) > 1e-12:
            entrada = d["eslabon"]
            break
    if entrada is None:
        cand = [(abs(c["w"]), x) for x, c in cuerpos.items() if x != 1]
        cand.sort(key=lambda t: -t[0])
        if cand and cand[0][0] > 1e-12:
            entrada = cand[0][1]
    omega, via = {1: 0.0}, {}
    vel_cuerpo = {1: (0.0, 0.0)}
    if entrada is not None:
        wi = cuerpos[entrada]["w"]
        omega[entrada] = wi
        I1i = C.get(_clave(1, entrada, orden))
        for j in orden:
            if j in omega:
                continue
            I1j = C.get(_clave(1, j, orden))
            Iij = C.get(_clave(entrada, j, orden))
            if I1j is not None and not _es_fin(I1j):
                omega[j] = 0.0                                     # traslación pura
                via[j] = ("trasl", None)
                continue
            if Iij is None or I1j is None or I1i is None or not _es_fin(I1i):
                continue
            if not _es_fin(Iij):
                omega[j] = wi                                      # movimiento relativo de traslación
                via[j] = ("igual", Iij)
                continue
            ri, rj = _sub(_pos(Iij), _pos(I1i)), _sub(_pos(Iij), _pos(I1j))
            if _dot(rj, rj) < 1e-18:
                continue
            omega[j] = wi * _dot(ri, rj) / _dot(rj, rj)
            via[j] = ("razon", (_nrm(ri), _nrm(rj), Iij))
    # ---- velocidad de cada cuerpo / punto por centros ----
    puntos = []
    for j in orden:
        if j == 1 or j not in omega:
            continue
        cj = cuerpos[j]
        I1j = C.get(_clave(1, j, orden))
        if I1j is None:
            continue
        if _es_fin(I1j) and abs(omega[j]) > 1e-12 * max(wmax, 1e-12):
            for q in cj["pts"]:
                r = _sub(P[q], _pos(I1j))
                vq = (omega[j] * -r[1], omega[j] * r[0])
                puntos.append({"q": q, "cuerpo": j, "r": r, "V": vq, "via": "giro"})
        else:
            # cuerpo en traslación: su V es la de un punto coincidente en un cuerpo que gira
            Vt = None
            for k in orden:
                if k in (1, j) or k not in omega or abs(omega[k]) < 1e-12:
                    continue
                Ijk, I1k = C.get(_clave(j, k, orden)), C.get(_clave(1, k, orden))
                if _es_fin(Ijk) and _es_fin(I1k):
                    r = _sub(_pos(Ijk), _pos(I1k))
                    Vt = (omega[k] * -r[1], omega[k] * r[0])
                    vel_cuerpo[j] = Vt
                    via[("V", j)] = (k, Ijk, I1k, r)
                    break
            if Vt is not None:
                for q in cj["pts"]:
                    puntos.append({"q": q, "cuerpo": j, "r": None, "V": Vt, "via": "trasl"})
    # comprobación de V contra la solución matricial
    vmax = max([_nrm(res["v"][q]) for q in mod.pts] + [1e-12])
    dif_v = 0.0
    for p in puntos:
        p["V_prog"] = res["v"][p["q"]]
        p["dif"] = _nrm(_sub(p["V"], p["V_prog"]))
        dif_v = max(dif_v, p["dif"])
    dif_w = max([abs(omega[j] - cuerpos[j]["w"]) for j in omega if j in cuerpos] + [0.0])
    return {"cuerpos": cuerpos, "orden": orden, "pares": pares, "C": C, "origen": origen, "numerico": num,
            "pasos": pasos, "entrada": entrada, "omega": omega, "via": via, "puntos": puntos,
            "vel_cuerpo": vel_cuerpo, "esc": esc, "tol": tol, "dif_centros": maxdif, "discrepan": discrepan,
            "dif_v": dif_v, "dif_w": dif_w, "vmax": vmax, "wmax": wmax, "uniones": uniones,
            "completo": all(p in C for p in pares)}


# ----------------------------------------------------------------------------
#  4. Texto
# ----------------------------------------------------------------------------
def _txt_c(c, u):
    if c is None:
        return "no existe (mismo movimiento)"
    if _es_fin(c):
        return f"({K._g(c[1])}, {K._g(c[2])}) {u}"
    ang = math.degrees(math.atan2(c[2], c[1])) % 180
    return f"en el infinito (rectas a {K._g(ang)}°)"


def reporte(m, res, an=None):
    u = m.unit
    an = an or analizar(m, res)
    orden, C, origen = an["orden"], an["C"], an["origen"]
    nom = lambda i, j: _nom(i, j, orden)                                  # noqa: E731
    n = len(orden)
    L = ["CENTROS INSTANTÁNEOS DE VELOCIDAD   (método de Aronhold–Kennedy)", "=" * 100,
         "Cada centro I_ij es el punto donde los eslabones i y j tienen la MISMA velocidad (el eslabón 1 es la bancada).",
         "Teorema de Aronhold–Kennedy: los tres centros I_ij, I_ik, I_jk de tres eslabones están sobre una misma recta.",
         "Este método da VELOCIDADES; para aceleraciones se usa el procedimiento paso a paso.", ""]
    L.append(f"0. ESLABONES: {', '.join(_etq(x) for x in orden)}  →  n = {n} eslabones (con la bancada)  →  "
             f"N = n(n−1)/2 = {n * (n - 1) // 2} centros.")
    bl = [x for x in orden if isinstance(x, tuple)]
    if bl:
        L.append("   (" + ", ".join(f"{_lb(x)} = bloque del collarín en {x[1]}" for x in bl) + ")")
    L.append("")
    L.append("1. CENTROS PRIMARIOS (por inspección: pasadores, correderas, collarines, guías circulares y engranes)")
    prim = [(k, c) for k, c in C.items() if origen[k]["tipo"] == "primario"]
    prim.sort(key=lambda t: (orden.index(t[0][0]), orden.index(t[0][1])))
    for k, c in prim:
        L.append(f"   {nom(*k):<8}= {_txt_c(c, u):<44} ({origen[k]['texto']})")
    L.append("")
    sec = [k for k in an["pasos"]]
    L.append("2. CENTROS SECUNDARIOS (Aronhold–Kennedy: cada uno es el cruce de dos rectas; en el DIAGRAMA DE CÍRCULO "
             "son las cuerdas que cierran triángulos)")
    if not sec:
        L.append("   (no hacen falta: todos los centros son primarios)")
    for i, j in sec:
        o = origen[(i, j)]
        (k1, a1, b1), (k2, a2, b2) = o["k"], o["l"]
        L.append(f"   {nom(i, j):<8}= recta {nom(*a1)}–{nom(*b1)} (eslabones {_etq(i)}, {_etq(k1)}, {_etq(j)} alineados)"
                 f"  ∩  recta {nom(*a2)}–{nom(*b2)} (eslabones {_etq(i)}, {_etq(k2)}, {_etq(j)} alineados)")
        L.append(f"            = {_txt_c(C[(i, j)], u)}      [diagrama de círculo: triángulos "
                 f"{_lb(i)}-{_lb(k1)}-{_lb(j)} y {_lb(i)}-{_lb(k2)}-{_lb(j)}]")
    num_only = [k for k in an["pares"] if k in origen and origen[k]["tipo"] == "numerico"]
    if num_only:
        L.append("   Calculados numéricamente a partir de la solución (con las rectas no basta para fijarlos: pasa con "
                 "levas o con mecanismos de más de 1 grado de libertad):")
        for k in num_only:
            L.append(f"   {nom(*k):<8}= {_txt_c(C[k], u)}")
    faltan = [k for k in an["pares"] if k not in C]
    for k in faltan:
        L.append(f"   {nom(*k):<8}no existe: los eslabones {_etq(k[0])} y {_etq(k[1])} se mueven igual.")
    L.append("")
    L.append("3. TABLA DE CENTROS")
    for k in an["pares"]:
        if k in C:
            L.append(f"   {nom(*k):<8}{_txt_c(C[k], u)}")
    L.append("")
    ent = an["entrada"]
    if ent is None:
        L.append("4. VELOCIDADES: no hay ninguna ω distinta de cero que sirva de entrada, así que no se calculan.")
        return "\n".join(L)
    wi = an["omega"][ent]
    L.append(f"4. VELOCIDADES ANGULARES  (entrada: ω{_lb(ent)} = {K._g(wi)} rad/s {K._sentido(wi)})")
    L.append("   Con el centro I_ij común a los eslabones i y j:   ω_j = ω_i · (I_1i I_ij) / (I_1j I_ij)   "
             "(mismo sentido si I_ij queda del mismo lado de I_1i e I_1j; contrario si queda en medio)")
    for j in orden:
        if j in (1, ent) or j not in an["omega"]:
            continue
        w = an["omega"][j]
        v = an["via"].get(j)
        if v is None:
            continue
        if v[0] == "trasl":
            L.append(f"   ω{_lb(j)}: {nom(1, j)} está en el infinito → el eslabón {_etq(j)} solo se traslada:  ω{_lb(j)} = 0")
        elif v[0] == "igual":
            L.append(f"   ω{_lb(j)}: {nom(ent, j)} está en el infinito → ω{_lb(j)} = ω{_lb(ent)} = {K._g(w)} rad/s {K._sentido(w)}")
        else:
            a, b, Iij = v[1]
            L.append(f"   ω{_lb(j)} = ω{_lb(ent)} · ({nom(1, ent)}{nom(ent, j)}) / ({nom(1, j)}{nom(ent, j)}) = "
                     f"({K._g(wi)}) · {K._g(a)} / {K._g(b)} = {K._g(w)} rad/s {K._sentido(w)}")
    L.append("")
    L.append("5. VELOCIDADES DE LOS PUNTOS   (V = ω · distancia al centro I_1j,  dirección ⟂ al radio)")
    vistos = set()
    for p in an["puntos"]:
        j, q = p["cuerpo"], p["q"]
        if p["via"] == "giro":
            d = _nrm(p["r"])
            cm = K.pol(p["V"])
            L.append(f"   V_{q:<3} (eslabón {_etq(j)}) = ω{_lb(j)}·|{q} − {nom(1, j)}| = {K._g(abs(an['omega'][j]))} · {K._g(d)} = "
                     f"{K._g(cm[0])} {u}/s  ∠ {'—' if cm[1] is None else K._g(cm[1], 1) + '°'}")
        else:
            if j in vistos:
                continue
            vistos.add(j)
            k, Ijk, I1k, r = an["via"][("V", j)]
            cm = K.pol(p["V"])
            L.append(f"   V del eslabón {_etq(j)} (traslación; todos sus puntos van igual): el punto {nom(j, k)} pertenece a {j} y a {k}, "
                     f"así que V = ω{_lb(k)}·|{nom(j, k)} − {nom(1, k)}| = {K._g(abs(an['omega'][k]))} · {K._g(_nrm(r))} = "
                     f"{K._g(cm[0])} {u}/s  ∠ {'—' if cm[1] is None else K._g(cm[1], 1) + '°'}")
    L.append("")
    L.append("6. COMPARACIÓN CON EL CÁLCULO DEL PROGRAMA (sistema de ecuaciones)")
    L.append(f"   Diferencia máxima en ω: {an['dif_w']:.2e} rad/s;   en V de los puntos: {an['dif_v']:.2e} {u}/s "
             f"(velocidad máxima {K._g(an['vmax'])} {u}/s).")
    L.append(f"   Diferencia máxima en la posición de los centros (construcción vs. solución): "
             f"{an['dif_centros']:.2e} (relativa al tamaño del mecanismo).")
    ok = an["dif_v"] <= 1e-6 * max(an["vmax"], 1e-12) and an["dif_w"] <= 1e-6 * max(an["wmax"], 1e-12) \
        and not an["discrepan"]
    L.append("   ✓ Los dos métodos coinciden." if ok else "   ⚠ Hay diferencias: revisa el mecanismo (¿posición singular o centro mal definido?).")
    for k in an["discrepan"]:
        L.append(f"     ⚠ {nom(*k)}: la construcción y la solución no coinciden.")
    return "\n".join(L)


# ----------------------------------------------------------------------------
#  5. Figura
# ----------------------------------------------------------------------------
COL_CP = "#d6336c"       # centros con la bancada (I_1j): los que dan las velocidades
COL_CR = "#1c7ed6"       # centros entre eslabones móviles
COL_RT = "#868e96"       # rectas de Aronhold–Kennedy


# ----------------------------------------------------------------------------
#  Diagrama de círculo (guía para ir encontrando los centros)
# ----------------------------------------------------------------------------
COL_PRIM = "#222222"
COL_KEN = "#1c7ed6"
COL_NUM = "#868e96"


def _corto(k, orden):
    a, b = sorted(k, key=lambda x: orden.index(x))
    if isinstance(a, int) and isinstance(b, int) and a < 10 and b < 10:
        return f"{a}{b}"
    return f"{_lb(a)},{_lb(b)}"


def _dibujar_circulo(ax, an, fs=9.0):
    """Un punto por eslabón sobre una circunferencia; cada cuerda i–j es el centro I_ij.
    Cuerda negra = centro primario; azul discontinua = hallado con Aronhold–Kennedy (con su número de orden);
    gris punteada = calculado numéricamente. Tres cuerdas que forman un triángulo = tres centros alineados."""
    orden, C, origen = an["orden"], an["C"], an["origen"]
    n = len(orden)
    pos = {}
    for i, b in enumerate(orden):
        th = math.radians(90.0 - 360.0 * i / n)                      # el 1 arriba, luego en sentido horario
        pos[b] = (math.cos(th), math.sin(th))
    t = np.linspace(0, 2 * math.pi, 200)
    ax.plot(np.cos(t), np.sin(t), color="0.35", lw=1.3, zorder=1)
    num = {k: i + 1 for i, k in enumerate(an["pasos"])}
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_xlim(-1.45, 1.45)
    ax.set_ylim(-1.38, 1.38)
    cuerdas = [k for k in an["pares"] if k in C]
    cuerdas.sort(key=lambda k: {"primario": 0, "kennedy": 1, "numerico": 2}[origen[k]["tipo"]])
    for idx, k in enumerate(cuerdas):
        a, b = pos[k[0]], pos[k[1]]
        tipo = origen[k]["tipo"]
        if tipo == "primario":
            kw = dict(color=COL_PRIM, lw=2.2, ls="-", zorder=3)
        elif tipo == "kennedy":
            kw = dict(color=COL_KEN, lw=1.6, ls=(0, (5, 3)), zorder=4)
        else:
            kw = dict(color=COL_NUM, lw=1.2, ls=(0, (1, 2)), zorder=2)
        ax.plot([a[0], b[0]], [a[1], b[1]], **kw)
        f = 0.30 if idx % 2 == 0 else 0.70
        lx, ly = a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])
        txt = _corto(k, orden) + (f" ({num[k]})" if k in num else "") + ("" if _es_fin(C[k]) else " ∞")
        ax.text(lx, ly, txt, fontsize=fs - 1.5, ha="center", va="center", zorder=6,
                color=kw["color"] if tipo != "numerico" else "0.3",
                bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))
    for b, p in pos.items():
        ax.plot([p[0]], [p[1]], marker="o", ms=7, color="white", mec="0.15", mew=1.5, zorder=8)
        ax.text(1.17 * p[0], 1.17 * p[1], _lb(b), fontsize=fs + 2, fontweight="bold", ha="center", va="center", zorder=9)
    ax.set_title("Diagrama de círculo", fontsize=fs + 2, pad=2)
    ax.text(0, -1.36, "negro: primario   azul: Aronhold–Kennedy (n.º = orden)   gris: numérico",
            fontsize=fs - 2, ha="center", va="center", color="0.3")


def _pasos_circulo(an):
    """Líneas de texto: en qué orden se completan las cuerdas y con qué triángulos."""
    orden, origen = an["orden"], an["origen"]
    L = []
    prim = [k for k in an["pares"] if k in origen and origen[k]["tipo"] == "primario"]
    L.append("PRIMARIOS (cuerdas negras): " + ", ".join(_corto(k, orden) for k in prim))
    for n, k in enumerate(an["pasos"], 1):
        o = origen[k]
        (k1, _a1, _b1), (k2, _a2, _b2) = o["k"], o["l"]
        i, j = k
        L.append(f"({n}) {_corto(k, orden)}: triángulos {_lb(i)}-{_lb(k1)}-{_lb(j)} y {_lb(i)}-{_lb(k2)}-{_lb(j)}")
    nu = [k for k in an["pares"] if k in origen and origen[k]["tipo"] == "numerico"]
    if nu:
        L.append("NUMÉRICOS (gris): " + ", ".join(_corto(k, orden) for k in nu))
    return L


def fig_circulo(m, res, tipo, fig):
    """IMAGEN: diagrama de círculo de los centros instantáneos, con el orden de construcción."""
    try:
        an = analizar(m, res)
    except Exception as e:                                                      # noqa: BLE001
        fig.clear()
        fig.text(0.5, 0.5, f"No se pudo hacer el diagrama de círculo:\n{e}", ha="center", va="center")
        return fig
    fig.clear()
    gs = fig.add_gridspec(1, 2, width_ratios=[1.6, 1.0])
    ax = fig.add_subplot(gs[0])
    info = fig.add_subplot(gs[1])
    info.axis("off")
    _dibujar_circulo(ax, an, fs=11)
    L = ["CÓMO LEERLO", "Cada eslabón es un punto del círculo;", "la cuerda i–j es el centro I_ij.",
         "Tres cuerdas que cierran un triángulo", "(i-j, j-k, i-k) son tres centros", "sobre una misma recta (Aronhold–Kennedy).", ""]
    L += _pasos_circulo(an)
    K._textos_panel(info, L, COL_KEN)
    fig.tight_layout()
    return fig


def fig_centros(m, res, tipo, fig):
    """IMAGEN: el mecanismo con todos sus centros instantáneos y las rectas de Aronhold–Kennedy."""
    try:
        an = analizar(m, res)
    except Exception as e:                                                      # noqa: BLE001
        fig.clear()
        fig.text(0.5, 0.5, f"No se pudo hacer el análisis de centros instantáneos:\n{e}", ha="center", va="center")
        return fig
    orden, C, origen = an["orden"], an["C"], an["origen"]
    n_lin = len(an["pares"]) + 12
    ncol = 1 if n_lin <= 34 else 2
    fig.clear()
    gs = fig.add_gridspec(1, 2, width_ratios=[3.3, 1.0] if ncol == 1 else [2.7, 1.5])
    ax = fig.add_subplot(gs[0])
    info = fig.add_subplot(gs[1])
    info.axis("off")
    M.render_mechanism(m, ax, None)
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    span = max(x1 - x0, y1 - y0)
    # ventana: el mecanismo + los centros finitos que no estén lejísimos
    cerca = [(_pos(c)) for c in C.values() if _es_fin(c)
             and max(abs(c[1] - (x0 + x1) / 2), abs(c[2] - (y0 + y1) / 2)) <= 1.15 * span]
    xs = [x0, x1] + [p[0] for p in cerca]
    ys = [y0, y1] + [p[1] for p in cerca]
    pad = 0.06 * max(max(xs) - min(xs), max(ys) - min(ys))
    X0, X1, Y0, Y1 = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad

    def tramo(p, d):
        """Extremos de la recta p + t d recortada a la ventana."""
        ts = []
        for a, lo, hi in ((0, X0, X1), (1, Y0, Y1)):
            if abs(d[a]) > 1e-12:
                ts += [(lo - p[a]) / d[a], (hi - p[a]) / d[a]]
        if not ts:
            return None
        t0, t1 = min(ts), max(ts)
        return [p[0] + t0 * d[0], p[0] + t1 * d[0]], [p[1] + t0 * d[1], p[1] + t1 * d[1]]

    tol = an["tol"]
    pocas = len(an["pares"]) <= 10                       # con muchos eslabones solo se trazan las rectas de los I_1j
    for i, j in an["pasos"]:
        if not pocas and 1 not in (i, j):
            continue
        o = origen[(i, j)]
        for k, a, b in (o["k"], o["l"]):
            r = _recta(C[a], C[b], tol)
            if r is None:
                continue
            t = tramo(*r)
            if t:
                ax.plot(t[0], t[1], color=COL_RT, lw=1.0, ls=(0, (5, 4)), zorder=3)
    fuera = []
    for k in an["pares"]:
        c = C.get(k)
        if c is None:
            continue
        nm = _nom(k[0], k[1], orden)
        col = COL_CP if 1 in k else COL_CR
        if _es_fin(c):
            p = _pos(c)
            if X0 <= p[0] <= X1 and Y0 <= p[1] <= Y1:
                ax.plot([p[0]], [p[1]], marker="o", ms=8 if 1 in k else 6, color=col, mec="white", mew=1.2, zorder=15)
                ax.annotate(nm, p, xytext=(6, 6), textcoords="offset points", color=col, fontsize=10,
                            fontweight="bold", zorder=16,
                            bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))
            else:
                fuera.append(f"{nm} = ({K._g(p[0])}, {K._g(p[1])})  (fuera del dibujo)")
        else:
            ang = math.degrees(math.atan2(c[2], c[1])) % 180
            fuera.append(f"{nm} en el infinito ({K._g(ang)}°)")
    ax.set_xlim(X0, X1)
    ax.set_ylim(Y0, Y1)
    ax.set_title("Centros instantáneos de velocidad\n(rosa = con la bancada, azul = entre eslabones móviles;"
                 " línea gris = Aronhold–Kennedy" + ("" if pocas else ", solo las de I₁ⱼ") + ")", fontsize=10)
    u = m.unit
    L = ["CENTROS INSTANTÁNEOS", f"unidad: {u}", ""]
    for k in an["pares"]:
        c = C.get(k)
        if c is None:
            continue
        nm = _nom(k[0], k[1], orden)
        if _es_fin(c):
            L.append(f"{nm:<9}({K._g(c[1])}, {K._g(c[2])})")
        else:
            L.append(f"{nm:<9}∞  ({K._g(math.degrees(math.atan2(c[2], c[1])) % 180)}°)")
    if fuera:
        L += ["", "Fuera del dibujo (muy lejos) o en el", "infinito: ver la tabla de arriba."]
    if an["entrada"] is not None:
        L += ["", "ω POR CENTROS (rad/s)"]
        for j in orden:
            if j != 1 and j in an["omega"]:
                L.append(f"ω{_lb(j)} = {K._g(an['omega'][j])}")
        ok = an["dif_v"] <= 1e-6 * max(an["vmax"], 1e-12) and an["dif_w"] <= 1e-6 * max(an["wmax"], 1e-12)
        L += ["", "✓ coincide con el cálculo" if ok else "⚠ difiere del cálculo", "  matricial del programa"]
    if ncol == 1:
        K._textos_panel(info, L, COL_CP)
    else:
        por_col = -(-len(L) // 2)
        for c_i in range(2):
            info.text(0.0 + 0.5 * c_i, 1, "\n".join(L[c_i * por_col:(c_i + 1) * por_col]), va="top", ha="left",
                      family="monospace", fontsize=7.5, color="0.1", transform=info.transAxes)
    fig.tight_layout()
    return fig


def _demo():
    import biblioteca as BIB
    e = BIB.EJEMPLOS["biela_manivela"]
    m = e["construir"]()
    res = K.resolver(m, e["datos"])
    print(reporte(m, res))


if __name__ == "__main__":
    _demo()
