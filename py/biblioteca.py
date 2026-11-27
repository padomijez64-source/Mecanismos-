#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BIBLIOTECA DE MECANISMOS DE EJEMPLO  (complemento de mecanismos.py / cinematica.py)

Cada ejemplo trae:
   · un constructor que arma el mecanismo (clase Mechanism) en la posición pedida
   · los datos de entrada típicos (por ejemplo ω de la manivela)
   · una SOLUCIÓN DE REFERENCIA independiente: las posiciones de todos los puntos como funciones cerradas del
     ángulo de entrada (trigonometría, ley de los cosenos, relación de engranes). Derivándolas numéricamente se
     obtienen las velocidades y aceleraciones "verdaderas" sin usar nada del método del programa; así se
     comprueba el programa contra una fórmula distinta (lo hace test_mecanismos.py).

Uso:
    import biblioteca as BIB
    m = BIB.EJEMPLOS["biela_manivela"]["construir"](theta=60)      # mecanismo con la manivela a 60°
    print(BIB.lista())
"""
import math

import mecanismos as M

# ---------------------------------------------------------------------------------------------------------------
#  geometría auxiliar (independiente de las funciones de mecanismos.py, a propósito)
# ---------------------------------------------------------------------------------------------------------------


def _cc(c1, r1, c2, r2, rama):
    """Intersección de dos círculos. rama = +1 / −1 elige el lado (a la izquierda / derecha de c1→c2)."""
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0.0))
    ux, uy = dx / d, dy / d
    return (c1[0] + a * ux - rama * h * uy, c1[1] + a * uy + rama * h * ux)


def _pol(c, ang, r):
    return (c[0] + r * math.cos(ang), c[1] + r * math.sin(ang))


# ---------------------------------------------------------------------------------------------------------------
#  1. Biela–manivela (corredera)
# ---------------------------------------------------------------------------------------------------------------
def _bm_pos(s, r, l):
    """s = ángulo de la manivela (rad)."""
    A = _pol((0, 0), s, r)
    B = (A[0] + math.sqrt(l * l - (A[1]) ** 2), 0.0)
    return {"O": (0.0, 0.0), "A": A, "B": B}


def construir_biela_manivela(theta=60.0, r=50.0, l=150.0, unidad="mm"):
    m = M.Mechanism()
    m.unit = unidad
    m.n_links = 4
    m.link_types = ["bancada", "manivela", "barra", "corredera"]
    P = _bm_pos(math.radians(theta), r, l)
    m.add_point("O", P["O"], fixed=True)
    m.add_point("A", P["A"])
    m.add_point("B", P["B"])
    m.sentidos.append(((0.0, 0.0), 0.0))
    m.links = {1: {"type": "bancada"},
               2: {"type": "manivela", "pivot": "O", "ends": ["A"]},
               3: {"type": "barra", "pts": ["A", "B"]},
               4: {"type": "corredera", "pt": "B", "angle": 0.0}}
    return m


# ---------------------------------------------------------------------------------------------------------------
#  2. Cuatro barras articulado
# ---------------------------------------------------------------------------------------------------------------
def _cb_pos(s, a, b, c, d):
    O2, O4 = (0.0, 0.0), (d, 0.0)
    B = _pol(O2, s, a)
    C = _cc(B, b, O4, c, +1)
    return {"O2": O2, "O4": O4, "B": B, "C": C}


def construir_cuatro_barras(theta=70.0, a=40.0, b=100.0, c=80.0, d=90.0, unidad="mm"):
    m = M.Mechanism()
    m.unit = unidad
    m.n_links = 4
    m.link_types = ["bancada", "manivela", "barra", "barra"]
    P = _cb_pos(math.radians(theta), a, b, c, d)
    m.add_point("O2", P["O2"], fixed=True)
    m.add_point("O4", P["O4"], fixed=True)
    m.add_point("B", P["B"])
    m.add_point("C", P["C"])
    m.links = {1: {"type": "bancada"},
               2: {"type": "manivela", "pivot": "O2", "ends": ["B"]},
               3: {"type": "barra", "pts": ["B", "C"]},
               4: {"type": "barra", "pts": ["C", "O4"]}}
    return m


# ---------------------------------------------------------------------------------------------------------------
#  3. Colisa giratoria: manivela + collarín que desliza sobre una barra que gira (Coriolis)
# ---------------------------------------------------------------------------------------------------------------
def _col_pos(s, r, d, L):
    O2, O3 = (0.0, 0.0), (d, 0.0)
    A = _pol(O2, s, r)
    vx, vy = A[0] - O3[0], A[1] - O3[1]
    n = math.hypot(vx, vy)
    D = (O3[0] + L * vx / n, O3[1] + L * vy / n)
    return {"O2": O2, "O3": O3, "A": A, "D": D}


def construir_collarin(theta=50.0, r=40.0, d=100.0, L=160.0, unidad="mm"):
    m = M.Mechanism()
    m.unit = unidad
    m.n_links = 3
    m.link_types = ["bancada", "manivela", "barra"]
    P = _col_pos(math.radians(theta), r, d, L)
    m.add_point("O2", P["O2"], fixed=True)
    m.add_point("O3", P["O3"], fixed=True)
    m.add_point("A", P["A"])
    m.add_point("D", P["D"])
    m.links = {1: {"type": "bancada"},
               2: {"type": "manivela", "pivot": "O2", "ends": ["A"]},
               3: {"type": "barra", "pts": ["O3", "A", "D"]}}
    m.extra_collars = [{"pt": "A", "bar": ("O3", "D")}]
    return m


# ---------------------------------------------------------------------------------------------------------------
#  4. Retorno rápido (Whitworth): colisa + biela + corredera
# ---------------------------------------------------------------------------------------------------------------
def _rr_pos(s, r, d, L, b, h):
    P = _col_pos(s, r, d, L)
    D = P["D"]
    E = (D[0] + math.sqrt(b * b - (h - D[1]) ** 2), h)
    P["E"] = E
    return P


def construir_retorno_rapido(theta=50.0, r=40.0, d=100.0, L=160.0, b=120.0, h=0.0, unidad="mm"):
    m = construir_collarin(theta, r, d, L, unidad)
    P = _rr_pos(math.radians(theta), r, d, L, b, h)
    m.n_links = 5
    m.link_types = ["bancada", "manivela", "barra", "barra", "corredera"]
    m.add_point("E", P["E"])
    m.links[4] = {"type": "barra", "pts": ["D", "E"]}
    m.links[5] = {"type": "corredera", "pt": "E", "angle": 0.0}
    m.sentidos.append((P["E"], 0.0))
    return m


# ---------------------------------------------------------------------------------------------------------------
#  5. Leva «de pera» con seguidor de rodillo en un brazo que pivota (problema 6 del libro, en pulgadas)
#     contorno = envolvente de un círculo R1 en el pivote y otro R2 a distancia d; el centro del rodillo B queda
#     sobre el contorno desplazado el radio del rodillo. Con el contacto en el TRAMO RECTO se puede resolver B
#     con una fórmula cerrada (distancia de B a la recta):  B·n = R1 + r_rod  con  |B − O4| = L.
# ---------------------------------------------------------------------------------------------------------------
LV = {"r1": 0.75, "r2": 0.4375, "d": 1.0, "rr": 0.375, "O4": (1.8125, 1.1875), "L": 1.5}


def _lv_pos(s, r1=None, r2=None, d=None, rr=None, O4=None, L=None):
    """s = ángulo (rad) del eje de la leva (de O2 al centro del círculo 2)."""
    r1, r2, d, rr = r1 or LV["r1"], r2 or LV["r2"], d or LV["d"], rr or LV["rr"]
    O4, L = O4 or LV["O4"], L or LV["L"]
    R1, R2 = r1 + rr, r2 + rr
    k = (R1 - R2) / d
    nu = s + math.acos(k)                                  # ángulo de la normal del tramo recto
    n = (math.cos(nu), math.sin(nu))
    c = (R1 - (O4[0] * n[0] + O4[1] * n[1])) / L
    psi = nu + math.acos(c)                                # rama: el seguidor queda a la izquierda de O4
    B = (O4[0] + L * math.cos(psi), O4[1] + L * math.sin(psi))
    return {"O2": (0.0, 0.0), "O4": O4, "C2": (d * math.cos(s), d * math.sin(s)), "B": B}


def construir_leva_pera(theta=30.0, unidad="in"):
    """theta = ángulo del eje de la leva (°); el dibujo del libro es 30°."""
    m = M.Mechanism()
    m.unit = unidad
    m.n_links = 4
    m.link_types = ["bancada", "leva", "rodillo", "barra"]
    P = _lv_pos(math.radians(theta))
    for q in ("O2", "O4", "C2", "B"):
        m.add_point(q, P[q], fixed=q in ("O2", "O4"))
    m.links = {1: {"type": "bancada"},
               2: {"type": "leva", "pivot": "O2", "c1": "O2", "r1": LV["r1"], "c2": "C2", "r2": LV["r2"], "roller": 3},
               3: {"type": "rodillo", "pt": "B", "r": LV["rr"]},
               4: {"type": "barra", "pts": ["O4", "B"]}}
    return m


# ---------------------------------------------------------------------------------------------------------------
#  6. Corredera en guía circular (problema 9 del libro). Manivela O2–A, biela A–B, barra C–D con una corredera en C
#     (pared vertical) y otra en D (guía circular de radio 7). Referencia: Newton con otras incógnitas (φ, y_C).
# ---------------------------------------------------------------------------------------------------------------
P9 = {"Q": (-4.0, -3.0), "R": 7.0, "xC": 7.0, "r": 3.0, "AB": 7.0, "CB": 6.0, "CD": 12.0}


def _p9_pos(s):
    """s = ángulo de la manivela (rad)."""
    Q, R, xC, r, AB, CB, CD = P9["Q"], P9["R"], P9["xC"], P9["r"], P9["AB"], P9["CB"], P9["CD"]
    A = (r * math.cos(s), r * math.sin(s))

    def F(phi, yC):
        e = (math.cos(phi), math.sin(phi))
        Bp = (xC + CB * e[0], yC + CB * e[1])
        D = (xC + CD * e[0], yC + CD * e[1])
        return (math.hypot(Bp[0] - A[0], Bp[1] - A[1]) - AB, math.hypot(D[0] - Q[0], D[1] - Q[1]) - R)
    phi, yC = math.radians(-60.0), 1.5
    for _ in range(80):
        f = F(phi, yC)
        h = 1e-7
        fa, fb = F(phi + h, yC), F(phi, yC + h)
        j11, j12 = (fa[0] - f[0]) / h, (fb[0] - f[0]) / h
        j21, j22 = (fa[1] - f[1]) / h, (fb[1] - f[1]) / h
        det = j11 * j22 - j12 * j21
        dphi = (-f[0] * j22 + f[1] * j12) / det
        dy = (-j11 * f[1] + j21 * f[0]) / det
        phi, yC = phi + dphi, yC + dy
    e = (math.cos(phi), math.sin(phi))
    return {"O2": (0.0, 0.0), "Q": Q, "A": A, "C": (xC, yC),
            "B": (xC + CB * e[0], yC + CB * e[1]), "D": (xC + CD * e[0], yC + CD * e[1])}


def _p9_theta_dibujo():
    """Ángulo de la manivela con el que C queda 1.5 in sobre O2 (como en la figura del libro)."""
    lo, hi = math.radians(60.0), math.radians(90.0)
    for _ in range(60):
        mid = (lo + hi) / 2
        if _p9_pos(mid)["C"][1] > 1.5:
            hi = mid
        else:
            lo = mid
    return math.degrees((lo + hi) / 2)


def _construir_p9(theta, ranura, unidad):
    m = M.Mechanism()
    m.unit = unidad
    m.n_links = 6
    m.link_types = ["bancada", "manivela", "barra", "barra", "corredera", "corredera_arco"]
    P = _p9_pos(math.radians(theta))
    for q in ("O2", "Q", "A", "B", "C", "D"):
        m.add_point(q, P[q], fixed=q in ("O2", "Q"))
    m.links = {1: {"type": "bancada"},
               2: {"type": "manivela", "pivot": "O2", "ends": ["A"]},
               3: {"type": "barra", "pts": ["A", "B"]},
               4: {"type": "barra", "pts": ["C", "D"] if ranura else ["C", "B", "D"]},
               5: {"type": "corredera", "pt": "C", "angle": 90.0},
               6: {"type": "corredera_arco", "pt": "D", "center": "Q", "r": P9["R"]}}
    if ranura:
        m.extra_collars = [{"pt": "B", "bar": ("C", "D")}]            # el bloque en B desliza sobre la barra C–D
    return m


def construir_corredera_arco(theta=None, unidad="in"):
    """Variante con B FIJO en la barra C–D (1 grado de libertad)."""
    return _construir_p9(_p9_theta_dibujo() if theta is None else theta, False, unidad)


def construir_problema9(theta=None, unidad="in"):
    """Problema 9 tal como se dibuja: el bloque en B desliza sobre la barra C–D (2 grados de libertad)."""
    return _construir_p9(_p9_theta_dibujo() if theta is None else theta, True, unidad)


def _p9_datos_C(w=10.0):
    """V y a de C (en la posición del dibujo) con la manivela a ω = w constante, por derivación numérica."""
    th0 = math.radians(_p9_theta_dibujo())
    h = 1e-3
    y = [_p9_pos(th0 + w * t)["C"][1] for t in (-2 * h, -h, 0.0, h, 2 * h)]
    v = (-y[4] + 8 * y[3] - 8 * y[1] + y[0]) / (12 * h)
    a = (-y[4] + 16 * y[3] - 30 * y[2] + 16 * y[1] - y[0]) / (12 * h * h)
    return (abs(v), 90.0 if v >= 0 else 270.0), (abs(a), 90.0 if a >= 0 else 270.0)


# ---------------------------------------------------------------------------------------------------------------
#  5. Problema 3-31: placa 3 con un disco (eslabón 5) que rueda sin deslizar bajo una palanca en L (eslabón 6)
#     Medidas tomadas de la figura del libro (pulgadas): las que no están acotadas son ESTIMADAS (disco, posición de E,
#     esquina de la L); ajústalas con tu libro si tu figura trae otras.
# ---------------------------------------------------------------------------------------------------------------
P331 = {"A": (0.0, 0.0), "D": (2.0, 0.0), "H": (-1.0, 1.5), "r2": 1.0, "L3": 4.0, "L4": 2.0,
        "E": (0.0, 2.33), "R": 0.375, "ancho": 0.0, "arm": 12.0, "th0": 180.0, "L6": 3.0}


def _p331_base():
    """Posición dibujada: B, C, y las coordenadas locales de E (en la placa 3) y de la L (alrededor de H)."""
    A, D, H, E = P331["A"], P331["D"], P331["H"], P331["E"]
    th = math.radians(P331["th0"])
    B = _pol(A, th, P331["r2"])
    C = _cc(B, P331["L3"], D, P331["L4"], +1)
    ex, ey = (C[0] - B[0]) / P331["L3"], (C[1] - B[1]) / P331["L3"]
    a = (E[0] - B[0]) * ex + (E[1] - B[1]) * ey
    b = -(E[0] - B[0]) * ey + (E[1] - B[1]) * ex
    # L: la esquina K sale de H en dirección perpendicular a la barra horizontal (que sube 12°); su distancia se
    # ajusta para que el disco quede a (radio + medio ancho) de la recta central del brazo
    ang = math.radians(P331["arm"])
    u = (math.cos(ang), math.sin(ang))
    n = (-math.sin(ang), math.cos(ang))
    dist = P331["R"] + P331["ancho"] / 2
    # cr(L1) = u × (E − K) = −dist   con K = H + L1 n
    c0 = u[0] * (E[1] - H[1]) - u[1] * (E[0] - H[0])
    c1 = u[0] * n[1] - u[1] * n[0]
    L1 = (c0 + dist) / c1
    K = (H[0] + L1 * n[0], H[1] + L1 * n[1])
    G = (K[0] + P331["L6"] * u[0], K[1] + P331["L6"] * u[1])
    return {"B": B, "C": C, "a": a, "b": b, "K": K, "G": G}


_P331 = None


def _p331_pos(s):
    """Posiciones de A, B, C, D, E, H, K, G con el eslabón 2 a s (rad). Fórmulas cerradas (cuatro barras + contacto)."""
    global _P331
    if _P331 is None:
        _P331 = _p331_base()
    base = _P331
    A, D, H = P331["A"], P331["D"], P331["H"]
    B = _pol(A, s, P331["r2"])
    Cc = [_cc(B, P331["L3"], D, P331["L4"], r) for r in (+1, -1)]
    C = min(Cc, key=lambda c: math.hypot(c[0] - base["C"][0], c[1] - base["C"][1]))
    ex, ey = (C[0] - B[0]) / P331["L3"], (C[1] - B[1]) / P331["L3"]
    E = (B[0] + base["a"] * ex - base["b"] * ey, B[1] + base["a"] * ey + base["b"] * ex)
    dist = P331["R"] + P331["ancho"] / 2
    K0, G0 = base["K"], base["G"]
    u0 = (G0[0] - K0[0], G0[1] - K0[1])
    L = math.hypot(*u0)
    u0 = (u0[0] / L, u0[1] / L)

    def pose(phi):
        c, sn = math.cos(phi), math.sin(phi)
        rot = lambda p: (H[0] + c * (p[0] - H[0]) - sn * (p[1] - H[1]), H[1] + sn * (p[0] - H[0]) + c * (p[1] - H[1]))
        return rot(K0), rot(G0), (c * u0[0] - sn * u0[1], sn * u0[0] + c * u0[1])

    def f(phi):
        K, _G, u = pose(phi)
        return -(u[0] * (E[1] - K[1]) - u[1] * (E[0] - K[0])) - dist

    # raíz más cercana a 0 en [−1.2, 1.2] (continuidad con la posición dibujada)
    ph = [-1.2 + 2.4 * i / 480 for i in range(481)]
    raices = []
    for p0, p1 in zip(ph, ph[1:]):
        if f(p0) * f(p1) < 0:
            lo, hi = p0, p1
            for _ in range(80):
                mid = (lo + hi) / 2
                if f(lo) * f(mid) <= 0:
                    hi = mid
                else:
                    lo = mid
            raices.append((lo + hi) / 2)
    if not raices:
        raise ValueError("posición fuera de alcance")
    phi = min(raices, key=abs)
    K, G, _u = pose(phi)
    return {"A": A, "B": B, "C": C, "D": D, "E": E, "H": H, "K": K, "G": G}


def construir_problema_331(theta=None, unidad="in"):
    """Problema 3-31: 2 (barra A–B) impulsa la placa 3 (B–C–E); 4 (D–C); el disco 5 (centro E) rueda sin deslizar bajo
       la palanca en L 6 (H–K–G). 1 grado de libertad."""
    th = P331["th0"] if theta is None else theta
    P = _p331_pos(math.radians(th))
    m = M.Mechanism()
    m.unit = unidad
    m.n_links = 6
    m.link_types = ["bancada", "barra", "placa", "barra", "disco", "barra_acodada"]
    for q in ("A", "B", "C", "D", "E", "H", "K", "G"):
        m.add_point(q, P[q], fixed=q in ("A", "D", "H"))
    m.links = {1: {"type": "bancada"},
               2: {"type": "barra", "pts": ["A", "B"]},
               3: {"type": "placa", "pts": ["B", "C", "E"]},
               4: {"type": "barra", "pts": ["D", "C"]},
               5: {"type": "disco", "center": "E", "r": P331["R"], "bar": ["K", "G"]},
               6: {"type": "barra_acodada", "pts": ["H", "K", "G"]}}
    return m


# ---------------------------------------------------------------------------------------------------------------
#  catálogo
# ---------------------------------------------------------------------------------------------------------------
def _ang(P, p, q):
    return math.atan2(P[q][1] - P[p][1], P[q][0] - P[p][0])


EJEMPLOS = {
    "biela_manivela": {
        "nombre": "Biela–manivela (corredera)",
        "descripcion": "Manivela O–A, biela A–B y corredera horizontal en B. Es el mecanismo del motor de combustión.",
        "construir": construir_biela_manivela,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 20.0, "alfa": 0.0}],
        "referencia": lambda s, **k: _bm_pos(s, k.get("r", 50.0), k.get("l", 150.0)),
        "entrada": 2, "vector_entrada": ("O", "A"),
        "angulos": {3: ("A", "B")},
        "constantes": {"r": 50.0, "l": 150.0},
    },
    "cuatro_barras": {
        "nombre": "Cuatro barras articulado",
        "descripcion": "Manivela O2–B, acoplador B–C y balancín C–O4. Cumple Grashof (la manivela gira completa).",
        "construir": construir_cuatro_barras,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 10.0, "alfa": 0.0}],
        "referencia": lambda s, **k: _cb_pos(s, k.get("a", 40.0), k.get("b", 100.0), k.get("c", 80.0), k.get("d", 90.0)),
        "entrada": 2, "vector_entrada": ("O2", "B"),
        "angulos": {3: ("B", "C"), 4: ("O4", "C")},
        "constantes": {},
    },
    "collarin": {
        "nombre": "Colisa giratoria (collarín sobre barra que gira)",
        "descripcion": "Manivela O2–A con un collarín en A que desliza sobre la barra O3–D. Hay velocidad relativa y Coriolis.",
        "construir": construir_collarin,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 15.0, "alfa": 0.0}],
        "referencia": lambda s, **k: _col_pos(s, k.get("r", 40.0), k.get("d", 100.0), k.get("L", 160.0)),
        "entrada": 2, "vector_entrada": ("O2", "A"),
        "angulos": {3: ("O3", "D")},
        "constantes": {},
    },
    "retorno_rapido": {
        "nombre": "Retorno rápido (Whitworth)",
        "descripcion": "Colisa giratoria + biela D–E + corredera E. La carrera de regreso es más rápida que la de avance.",
        "construir": construir_retorno_rapido,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 12.0, "alfa": 0.0}],
        "referencia": lambda s, **k: _rr_pos(s, k.get("r", 40.0), k.get("d", 100.0), k.get("L", 160.0),
                                             k.get("b", 120.0), k.get("h", 0.0)),
        "entrada": 2, "vector_entrada": ("O2", "A"),
        "angulos": {3: ("O3", "D"), 4: ("D", "E")},
        "constantes": {},
    },
    "leva_pera": {
        "nombre": "Leva de pera con seguidor de rodillo (problema 6)",
        "descripcion": "Leva O2 de dos círculos (R 3/4 y R 7/16) con rodillo (r 3/8) en un brazo O4–B. El rodillo "
                       "toca el tramo recto del contorno: hay velocidad relativa y Coriolis (punto coincidente B2).",
        "construir": construir_leva_pera,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 10.0, "alfa": 0.0}],
        "referencia": lambda s, **k: _lv_pos(s),
        "entrada": 2, "vector_entrada": ("O2", "C2"),
        "angulos": {4: ("O4", "B")},
        "angulos_prueba": (22.0, 27.0, 30.0, 34.0, 38.0),
        "theta_prueba": 30.0,
        "constantes": {},
    },
    "corredera_arco": {
        "nombre": "Corredera en guía circular (problema 9, con B fijo)",
        "descripcion": "Manivela O2–A, biela A–B, barra C–B–D con corredera vertical en C y corredera en D sobre un "
                       "arco de radio 7. Es el problema 9 con el bloque B soldado a la barra (1 grado de libertad).",
        "construir": construir_corredera_arco,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 10.0, "alfa": 0.0}],
        "referencia": lambda s, **k: _p9_pos(s),
        "entrada": 2, "vector_entrada": ("O2", "A"),
        "angulos": {3: ("A", "B"), 4: ("C", "D")},
        "angulos_prueba": (50.0, 62.0, 74.5, 88.0, 100.0),
        "theta_prueba": 70.0,
        "barrido": (-40.0, 70.0),
        "constantes": {},
    },
    "problema9": {
        "nombre": "Problema 9: bloque B que desliza en la barra C–D",
        "descripcion": "Igual que el anterior pero el bloque en B desliza sobre la barra C–D: tiene 2 grados de libertad, "
                       "por eso se dan ω2 y la velocidad de C.",
        "construir": construir_problema9,
        "datos": [{"tipo": "omega", "eslabon": 2, "w": 10.0, "alfa": 0.0},
                  {"tipo": "punto", "punto": "C", "v": _p9_datos_C()[0], "a": _p9_datos_C()[1]}],
        "theta_prueba": 70.0,
        "barrido": None,                                  # 2 grados de libertad: no se barre con una sola entrada
        "constantes": {},
    },
}


def lista():
    return [(k, v["nombre"], v["descripcion"]) for k, v in EJEMPLOS.items()]


def cargar(clave):
    """Devuelve (mecanismo, analisis) listo para usar: igual que abrir un proyecto."""
    e = EJEMPLOS[clave]
    m = e["construir"]()
    return m, {"datos": [dict(d) for d in e["datos"]]}
