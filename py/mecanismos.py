#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
DIBUJO DE MECANISMOS - asistente paso a paso (versión preliminar)

Uso:
    python mecanismos.py          -> asistente interactivo
    python mecanismos.py --demo   -> dibuja el mecanismo de ejemplo del documento

En CUALQUIER pregunta escribe  <  (o "atras")  para regresar a la pregunta anterior.

Requiere:  pip install matplotlib
"""
import math
import re
import sys

# ----------------------------------------------------------------------------
#  UTILIDADES DE ENTRADA (con opción de regresar)
# ----------------------------------------------------------------------------
BACK_TOKENS = {"<", "atras", "atrás", "volver", "back"}
SKIP = object()          # un paso de formulario puede devolver SKIP para omitirse


class Back(Exception):
    """El usuario pidió regresar."""


def _input(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        print("\n(fin de la entrada)")
        sys.exit(0)


def ask(prompt, parse=None, default=None):
    """Pregunta algo. '<' lanza Back. 'parse' convierte/valida (ValueError = mensaje)."""
    while True:
        suf = f" [{default}]" if default is not None else ""
        raw = _input(f"{prompt}{suf}: ")
        if raw.lower() in BACK_TOKENS:
            raise Back
        if raw == "" and default is not None:
            return default
        try:
            return parse(raw) if parse else raw
        except ValueError as e:
            print(f"   ✗ {e}")


def parse_num(s):
    """Número decimal (coma o punto) o fracción: 1.5  1,5  3/4  1 1/2"""
    s = s.strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        pass
    m = re.fullmatch(r"(-?)\s*(?:(\d+)\s+)?(\d+)\s*/\s*(\d+)", s)
    if m and int(m.group(4)) != 0:
        v = int(m.group(2) or 0) + int(m.group(3)) / int(m.group(4))
        return -v if m.group(1) else v
    raise ValueError("escribe un número (ej. 25, 3.5, 1 1/2)")


def parse_pos(s):
    v = parse_num(s)
    if v <= 0:
        raise ValueError("debe ser mayor que 0")
    return v


def parse_angle(s):
    v = parse_num(s)
    if not 0 <= v <= 360:
        raise ValueError("el ángulo debe estar entre 0 y 360")
    return v


def parse_int(lo, hi=None):
    def f(s):
        try:
            v = int(s)
        except ValueError:
            raise ValueError("escribe un número entero")
        if v < lo or (hi is not None and v > hi):
            raise ValueError(f"debe estar entre {lo} y {hi}" if hi else f"debe ser al menos {lo}")
        return v
    return f


def choose(prompt, options, default=None):
    """Menú numerado. Devuelve el índice elegido (0-based)."""
    print(prompt)
    for i, o in enumerate(options, 1):
        print(f"   {i}) {o}")
    return ask("Elige una opción", parse_int(1, len(options)), default=default) - 1


def yesno(prompt, default=None):
    def f(s):
        s = s.lower()
        if s in ("s", "si", "sí", "y", "yes"):
            return True
        if s in ("n", "no"):
            return False
        raise ValueError("responde s o n")
    return ask(prompt + " (s/n)", f, default=default)


def run_form(steps):
    """steps = [(clave, fn(ctx)), ...]. '<' retrocede un paso; en el primero, lanza Back.
    Un paso que devuelve SKIP se omite (también al regresar)."""
    ctx, skipped, i = {}, set(), 0
    while i < len(steps):
        key, fn = steps[i]
        try:
            val = fn(ctx)
        except Back:
            i -= 1
            while i >= 0 and i in skipped:
                i -= 1
            if i < 0:
                raise Back
            skipped.discard(i)
            continue
        if val is SKIP:
            skipped.add(i)
        else:
            skipped.discard(i)
            ctx[key] = val
        i += 1
    return ctx


# ----------------------------------------------------------------------------
#  GEOMETRÍA
# ----------------------------------------------------------------------------
def polar(p, ang_deg, d):
    a = math.radians(ang_deg)
    return (p[0] + d * math.cos(a), p[1] + d * math.sin(a))


def dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def ang_of(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 360


def circle_circle(c1, r1, c2, r2):
    d = dist(c1, c2)
    if d < 1e-12 or d > r1 + r2 + 1e-9 or d < abs(r1 - r2) - 1e-9:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0.0))
    ux, uy = (c2[0] - c1[0]) / d, (c2[1] - c1[1]) / d
    mx, my = c1[0] + a * ux, c1[1] + a * uy
    p1 = (mx - h * uy, my + h * ux)
    p2 = (mx + h * uy, my - h * ux)
    return [p1] if h < 1e-9 else [p1, p2]


def line_circle(p0, ang_deg, c, r):
    ux, uy = math.cos(math.radians(ang_deg)), math.sin(math.radians(ang_deg))
    t0 = (c[0] - p0[0]) * ux + (c[1] - p0[1]) * uy       # proyección del centro
    fx, fy = p0[0] + t0 * ux, p0[1] + t0 * uy             # pie de la perpendicular
    h2 = r * r - dist(c, (fx, fy)) ** 2
    if h2 < -1e-9:
        return []
    h = math.sqrt(max(h2, 0.0))
    if h < 1e-9:
        return [(fx, fy)]
    return [(fx + h * ux, fy + h * uy), (fx - h * ux, fy - h * uy)]


def fmt(v):
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ----- barras con puntos intermedios -----------------------------------------
BAR_TOL = 0.005            # un punto "está sobre la barra" si se separa menos del 0.5 % de su longitud


def bar_order(P, pts):
    """Puntos de una barra ordenados a lo largo de ella.
    Los DOS PRIMEROS de la lista son el inicio y el fin (definen la dirección); los demás son intermedios
    (o hasta quedan fuera de ese tramo, si la barra se prolonga)."""
    if len(pts) <= 2:
        return list(pts)
    a, b = P[pts[0]], P[pts[1]]
    L = dist(a, b) or 1.0
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    return sorted(pts, key=lambda q: (P[q][0] - a[0]) * ux + (P[q][1] - a[1]) * uy)


def collinear_error(P, pts):
    """None si todos los puntos están sobre la recta inicio–fin; si no, un mensaje de error."""
    if len(pts) < 3:
        return None
    a, b = P[pts[0]], P[pts[1]]
    L = dist(a, b)
    if L < 1e-12:
        return f"{pts[0]} y {pts[1]} están en el mismo lugar: no definen una barra."
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    span = max(abs((P[q][0] - a[0]) * ux + (P[q][1] - a[1]) * uy) for q in pts)
    for q in pts[2:]:
        off = abs(-(P[q][0] - a[0]) * uy + (P[q][1] - a[1]) * ux)
        if off > BAR_TOL * max(L, span):
            return (f"El punto {q} no está sobre la barra {pts[0]}–{pts[1]} (se separa {fmt(off)} de ella). "
                    "Se acepta igual (el punto gira con la barra); si la forma es otra, usa una Placa.")
    return None


TIPOS_COLLARIN = {"pasador": "con pasador", "soldado": "soldado"}


def link_points(d):
    """Puntos que forman parte de un eslabón según su definición (el collarín solo aporta su punto, no su guía)."""
    t = d.get("type")
    if t in ("barra", "placa", "barra_acodada"):
        return list(d.get("pts", []))
    if t == "disco":
        return [d.get("center")]
    if t == "manivela":
        return [d.get("pivot")] + list(d.get("ends", []))
    if t in ("corredera", "corredera_guiada", "collarin"):
        return [d.get("pt")]
    if t == "soldadura":
        return list(d.get("bar", [])) + [q for q in (d.get("jn"), d.get("en")) if q]
    return []


def links_through(m, q, guia=None):
    """Números de los eslabones que pasan por el punto q (sin contar la bancada ni la barra guía del collarín)."""
    out = []
    for n, d in sorted(m.links.items()):
        pts = link_points(d)
        if q not in pts:
            continue
        if guia and guia[0] in pts and guia[1] in pts:
            continue
        out.append(n)
    return out


def collar_text(c):
    """Descripción corta de un collarín adicional."""
    base = f"{c['pt']}  collarín {TIPOS_COLLARIN.get(c.get('tipo', 'pasador'), 'con pasador')}"
    if c.get("tipo") == "soldado" and c.get("link"):
        base += f" a la barra {c['link']}"
    return f"{base}  sobre {c['bar'][0]}–{c['bar'][1]}"


def collar_add(m, pt, bar, tipo, link=None):
    """Agrega un collarín adicional. Devuelve (ok, mensaje). `tipo` = 'pasador' o 'soldado'."""
    if pt not in m.points:
        return False, "Elige el punto del collarín."
    if bar[0] not in m.points or bar[1] not in m.points or bar[0] == bar[1]:
        return False, "Elige dos extremos distintos para la barra sobre la que se desliza."
    if any(c["pt"] == pt and set(c["bar"]) == set(bar) for c in m.extra_collars):
        return False, "Ese collarín ya está agregado."
    pasan = links_through(m, pt, bar)
    if tipo == "soldado":
        if link not in pasan:
            return False, ("Para soldarlo elige un eslabón que pase por ese punto"
                           + (f" (opciones: {', '.join(map(str, pasan))})." if pasan else
                              ": todavía ninguna barra pasa por ahí; anéxala primero o usa «con pasador»."))
        m.extra_collars.append({"pt": pt, "bar": list(bar), "tipo": "soldado", "link": link})
        cs = dict(getattr(m, "collar_soldado", None) or {})
        cs[pt] = link
        m.collar_soldado = cs
        return True, f"Collarín soldado a la barra {link} en {pt}, sobre {bar[0]}–{bar[1]}."
    m.extra_collars.append({"pt": pt, "bar": list(bar), "tipo": "pasador"})
    aviso = "" if pasan else "  (Aviso: ninguna barra pasa por ese punto, así que el pasador todavía no articula nada.)"
    return True, f"Collarín con pasador en {pt}, sobre {bar[0]}–{bar[1]}." + aviso


def collar_quitar_ultimo(m):
    """Quita el último collarín adicional (y su soldadura si la tenía). Devuelve el collarín quitado o None."""
    if not m.extra_collars:
        return None
    c = m.extra_collars.pop()
    if c.get("tipo") == "soldado" and getattr(m, "collar_soldado", None):
        m.collar_soldado = {q: n for q, n in m.collar_soldado.items() if q != c["pt"]}
    return c


def link_segments(m):
    """Segmentos (a, b) que dibujan los eslabones. Sustituyen a las antiguas «uniones»:
    ya no se capturan aparte, salen de cada eslabón."""
    P = m.points
    segs = []

    def add(a, b):
        if a != b and a in P and b in P and (a, b) not in segs and (b, a) not in segs:
            segs.append((a, b))
    for n in sorted(m.links):
        d = m.links[n]
        t = d["type"]
        if t == "barra" and all(q in P for q in d["pts"]):
            o = bar_order(P, d["pts"])
            for a, b in zip(o, o[1:]):
                add(a, b)
        elif t == "manivela":
            for e in d["ends"]:
                add(d["pivot"], e)
        elif t == "placa":
            pts = d["pts"]
            for i in range(len(pts)):
                add(pts[i], pts[(i + 1) % len(pts)])
        elif t == "barra_acodada" and all(q in P for q in d["pts"]):
            for a, b in zip(d["pts"], d["pts"][1:]):
                add(a, b)
        elif t == "soldadura":
            a, b = d["bar"]
            add(a, b)
            if d.get("jn") and d.get("en"):
                add(d["jn"], d["en"])
    return segs


# ----------------------------------------------------------------------------
#  MODELO DEL MECANISMO
# ----------------------------------------------------------------------------
UNITS = [("Pulgadas", "in"), ("Milímetros", "mm"), ("Centímetros", "cm"), ("Metros", "m")]

LINK_TYPES = [
    ("bancada",          "Bancada (puntos fijos)"),
    ("barra",            "Barra  (línea que une 2 puntos)"),
    ("corredera",        "Corredera  (punto con movimiento lineal)"),
    ("corredera_guiada", "Corredera guiada  (lineal a lo largo de su guía)"),
    ("collarin",         "Collarín  (se desliza sobre una barra)"),
    ("placa",            "Placa  (polígono de 3 o más puntos)"),
    ("barra_acodada",    "Barra acodada  (palanca en L: barra rígida doblada, 3 o más puntos)"),
    ("soldadura",        "Eslabón con soldadura  (barra con otra soldada)"),
    ("engrane",          "Engrane  (circunferencia; toda su área es el eslabón)"),
    ("leva",             "Leva  (perfil de 1 o 2 círculos unidos por tangentes)"),
    ("rodillo",          "Rodillo  (seguidor de la leva; gira libre en su centro)"),
    ("disco",            "Disco que rueda  (rueda sin deslizar sobre una barra; centro y radio)"),
    ("corredera_arco",   "Corredera sobre guía circular  (arco de radio fijo)"),
]
TYPE_NAME = dict(LINK_TYPES)
TYPE_NAME["manivela"] = "Manivela  (de un proyecto anterior: ahora basta una barra con un extremo fijo)"

# Orientación del apoyo fijo: ángulo (en grados, antihorario desde +X) hacia donde queda el suelo o la pared
# (la parte rayada). 270° = abajo (lo normal), 180° = pared a la izquierda, etc.
SUPPORT_OPTIONS = [("Abajo (suelo)", 270.0), ("Arriba (techo)", 90.0), ("Izquierda (pared)", 180.0),
                   ("Derecha (pared)", 0.0), ("Otro ángulo…", None)]


class Mechanism:
    def __init__(self):
        self.unit = "mm"
        self.n_links = 0
        self.link_types = []          # clave por eslabón (índice 0 = eslabón 1)
        self.points = {}              # nombre -> [x, y]
        self.fixed = set()            # nombres de puntos fijos (bancada)
        self.order = []               # orden de creación
        self.edges = []               # uniones (a, b)
        self.links = {}               # nº eslabón -> dict con datos
        self.sentidos = []            # trayectorias usadas: (p0, ángulo)
        self.guides = []              # líneas auxiliares: (punto dueño, xy1, xy2)
        self.extra_collars = []       # collarines adicionales (no cuentan como eslabón):
                                      #   {"pt", "bar", "tipo": "pasador" | "soldado", "link": n (solo si es soldado)}
        self.support_dir = {}         # punto fijo -> ángulo (°) hacia donde está el suelo/pared (por defecto 270 = abajo)

    # --- puntos -------------------------------------------------------------
    def add_point(self, name, xy, fixed=False, support=None):
        self.points[name] = (float(xy[0]), float(xy[1]))
        self.order.append(name)
        if fixed:
            self.fixed.add(name)
            if support is not None:
                self.support_dir[name] = float(support) % 360

    def remove_point(self, name):
        self.points.pop(name, None)
        self.fixed.discard(name)
        self.support_dir.pop(name, None)
        if name in self.order:
            self.order.remove(name)
        self.edges = [e for e in self.edges if name not in e]
        self.guides = [g for g in self.guides if g[0] != name]
        self.extra_collars = [c for c in self.extra_collars
                              if name != c["pt"] and name not in c["bar"]]
        cs = getattr(self, "collar_soldado", None)
        if cs:
            self.collar_soldado = {q: n for q, n in cs.items() if q != name}

    def add_edge(self, a, b):
        if a == b:
            return False
        e = tuple(sorted((a, b), key=self.order.index))
        if e in self.edges:
            return False
        self.edges.append(e)
        return True


# ----------------------------------------------------------------------------
#  SELECCIÓN DE PUNTOS
# ----------------------------------------------------------------------------
def list_points(m):
    for i, n in enumerate(m.order, 1):
        x, y = m.points[n]
        tag = "fijo" if n in m.fixed else "articulación"
        print(f"   {i}) {n:<6} ({fmt(x)}, {fmt(y)}) {m.unit}  [{tag}]")


def _resolve(m, token):
    token = token.strip()
    if token in m.points:
        return token
    for n in m.order:                         # nombre sin distinguir mayúsculas
        if n.lower() == token.lower():
            return n
    try:
        i = int(token)
        if 1 <= i <= len(m.order):
            return m.order[i - 1]
    except ValueError:
        pass
    raise ValueError(f"'{token}' no es un punto registrado")


def pick_point(m, prompt, show=True):
    if show:
        list_points(m)
    return ask(prompt + " (número o nombre)", lambda s: _resolve(m, s))


def pick_points(m, prompt, lo=1, hi=None, show=True):
    if show:
        list_points(m)

    def f(s):
        toks = [t for t in re.split(r"[,\s]+", s) if t]
        out = []
        for t in toks:
            p = _resolve(m, t)
            if p not in out:
                out.append(p)
        if len(out) < lo or (hi is not None and len(out) > hi):
            raise ValueError(f"elige {lo}" + (f" a {hi}" if hi and hi != lo else "") + " puntos distintos")
        return out
    return ask(prompt + " (números o nombres, separados por coma)", f)


def name_parser(m, extra_taken=()):
    def f(s):
        if not s:
            raise ValueError("el nombre no puede estar vacío")
        if s.isdigit() or s == "-":
            raise ValueError("el nombre debe llevar al menos una letra (ej. A, O2)")
        if len(s) > 8 or " " in s:
            raise ValueError("usa un nombre corto sin espacios (ej. A, O2, B1)")
        if s.lower() in (n.lower() for n in list(m.points) + list(extra_taken)):
            raise ValueError("ese nombre ya existe")
        return s
    return f


def pick_two(options, labels, prompt="¿Cuál resultado quieres?"):
    """options = 2 puntos. labels = (nombre1, nombre2). Devuelve el punto elegido."""
    if len(options) == 1:
        print("   (la solución es única / tangente)")
        return options[0]
    print("   Hay 2 soluciones:")
    for i, (lab, p) in enumerate(zip(labels, options), 1):
        print(f"   {i}) {lab:<9} -> ({fmt(p[0])}, {fmt(p[1])})")
    return options[ask(prompt, parse_int(1, 2)) - 1]


def sort_vertical(pts):
    a, b = sorted(pts, key=lambda p: (-p[1], -p[0]))
    if abs(a[1] - b[1]) < 1e-7:
        a, b = sorted(pts, key=lambda p: -p[0])
        return [a, b], ("derecha", "izquierda")
    return [a, b], ("superior", "inferior")


# ----------------------------------------------------------------------------
#  ETAPAS DEL ASISTENTE
# ----------------------------------------------------------------------------
def stage_units(m):
    print("\n══ UNIDADES ══")
    i = choose("¿En qué unidades vas a trabajar?",
               [n for n, _ in UNITS], default=2 if m.unit == "mm" else None)
    m.unit = UNITS[i][1]


def stage_count(m):
    print("\n══ CANTIDAD DE ESLABONES ══")
    print("Recuerda: un eslabón siempre comparte un punto con su letra, p. ej. el")
    print("eslabón 3 también es el punto C, el 5 es el punto F, el 6 es el punto G.")
    n = ask("Cantidad de eslabones", parse_int(2), default=m.n_links or None)
    m.n_links = n
    m.link_types = (m.link_types + [None] * n)[:n]


def stage_types(m):
    print("\n══ TIPO DE CADA ESLABÓN ══")
    print("(El eslabón 1 suele ser la bancada: todos los puntos fijos, sean los que sean.)")
    i = 0
    while i < m.n_links:
        try:
            opts = [t for t in LINK_TYPES if t[0] != "engrane"] if i == 0 else LINK_TYPES[1:]
            cur = m.link_types[i]
            default = None
            if cur is not None and any(k == cur for k, _ in opts):
                default = [k for k, _ in opts].index(cur) + 1
            elif i == 0:
                default = 1
            idx = choose(f"\nEslabón {i + 1}: ¿qué tipo es?", [t for _, t in opts], default=default)
            m.link_types[i] = opts[idx][0]
            i += 1
        except Back:
            if i == 0:
                raise
            i -= 1


# ----- puntos ---------------------------------------------------------------
def _ask_kind(ctx):
    return choose("¿Qué tipo de punto es?", ["Articulación", "Punto fijo (puesto junto a la bancada)"],
                  default=1) == 1


def _ask_support_angle():
    i = choose("¿Hacia dónde está el suelo / la pared de este apoyo (la parte rayada)?",
               [n for n, _ in SUPPORT_OPTIONS], default=1)
    ang = SUPPORT_OPTIONS[i][1]
    if ang is None:
        ang = ask("Ángulo hacia donde está la superficie fija (0-360; 0° = derecha, 90° = arriba, antihorario)",
                  parse_angle)
    return ang


def _ask_support(ctx):
    return _ask_support_angle() if ctx["fixed"] else SKIP


def _commit(m, ctx, xy):
    m.add_point(ctx["name"], xy, fixed=ctx["fixed"], support=ctx.get("support"))
    print(f"   ✓ Punto {ctx['name']} = ({fmt(xy[0])}, {fmt(xy[1])}) {m.unit}"
          + ("  [fijo]" if ctx["fixed"] else ""))


def action_relative(m, from_existing):
    """Agregar punto con referencia a otro (ángulo+distancia, o ΔX/ΔY)."""
    def ref(ctx):
        if from_existing:
            return pick_point(m, "Desde qué punto ya agregado")
        print("   0) (0, 0)  origen del plano")
        list_points(m)

        def f(s):
            return "__origen__" if s == "0" else _resolve(m, s)
        return ask("Punto de referencia (0 = origen, número o nombre)", f)

    def method(ctx):
        return choose("¿Qué datos conoces?",
                      ["Dirección (grados) y distancia", "Distancia en X y en Y (ΔX, ΔY)"])

    def v1(ctx):
        if ctx["method"] == 0:
            return ask("Dirección en grados (0-360, 0° = hacia la derecha, antihorario)", parse_angle)
        return ask(f"ΔX ({m.unit}, positivo = derecha)", parse_num)

    def v2(ctx):
        if ctx["method"] == 0:
            return ask(f"Distancia ({m.unit})", parse_pos)
        return ask(f"ΔY ({m.unit}, positivo = arriba)", parse_num)

    steps = [("ref", ref), ("method", method), ("v1", v1), ("v2", v2),
             ("name", lambda c: ask("Nombre del nuevo punto", name_parser(m))),
             ("fixed", _ask_kind), ("support", _ask_support)]
    ctx = run_form(steps)
    p0 = (0.0, 0.0) if ctx["ref"] == "__origen__" else m.points[ctx["ref"]]
    if ctx["method"] == 0:
        xy = polar(p0, ctx["v1"], ctx["v2"])
    else:
        xy = (p0[0] + ctx["v1"], p0[1] + ctx["v2"])
    _commit(m, ctx, xy)


def action_intersection(m):
    def p1(c): return pick_point(m, "PRIMER punto (centro de la 1.ª circunferencia)")
    def r1(c): return ask(f"Radio de la 1.ª circunferencia ({m.unit})", parse_pos)

    def p2(c):
        q = pick_point(m, "SEGUNDO punto (centro de la 2.ª circunferencia)")
        if q == c["p1"]:
            print("   ✗ elige un punto distinto al primero")
            return p2(c)
        return q

    def r2(c): return ask(f"Radio de la 2.ª circunferencia ({m.unit})", parse_pos)

    def which(c):
        res = circle_circle(m.points[c["p1"]], c["r1"], m.points[c["p2"]], c["r2"])
        if not res:
            print("   ✗ Las circunferencias no se cortan con esos radios. Corrige un radio.")
            raise Back
        res, labs = sort_vertical(res) if len(res) == 2 else (res, None)
        return pick_two(res, labs or ("", ""), "¿Resultado superior o inferior?")

    steps = [("p1", p1), ("r1", r1), ("p2", p2), ("r2", r2), ("pt", which),
             ("name", lambda c: ask("Nombre del nuevo punto", name_parser(m))),
             ("fixed", _ask_kind), ("support", _ask_support)]
    ctx = run_form(steps)
    _commit(m, ctx, ctx["pt"])


def action_sentido(m):
    """Trayectoria (línea sin longitud conocida) + circunferencia -> nuevo punto."""
    def ref(c): return pick_point(m, "Punto de referencia del sentido")
    def known(c): return yesno("¿Conoces el ángulo (grados) de la trayectoria?", default="n")

    def angle(c):
        if not c["known"]:
            return SKIP
        return ask("Ángulo de la trayectoria en grados (0-360)", parse_angle)

    def axis(c):
        if c["known"]:
            return SKIP
        return choose("La distancia se mide respecto a una línea imaginaria que pasa por el punto:",
                      ["Horizontal", "Vertical"])

    def rel(c):
        if c["known"]:
            return SKIP
        return choose("La trayectoria es ... a esa línea imaginaria:", ["Paralela", "Perpendicular"])

    def off(c):
        if c["known"]:
            return ask(f"Distancia perpendicular de la trayectoria al punto ({m.unit}, 0 si pasa por él)",
                       parse_num, default=0)
        return ask(f"Distancia de la trayectoria a esa línea ({m.unit}; + arriba/derecha, − abajo/izquierda)",
                   parse_num)

    def center(c): return pick_point(m, "Punto que será centro de la circunferencia")
    def radius(c): return ask(f"Radio de la circunferencia ({m.unit})", parse_pos)

    def line_of(c):
        p = m.points[c["ref"]]
        if c["known"]:
            th = c["angle"]
            return (p[0] - math.sin(math.radians(th)) * c["off"],
                    p[1] + math.cos(math.radians(th)) * c["off"]), th
        ax = (1.0, 0.0) if c["axis"] == 0 else (0.0, 1.0)
        nrm = (-ax[1], ax[0]) if c["axis"] == 0 else (1.0, 0.0)
        th = (0 if c["axis"] == 0 else 90) + (0 if c["rel"] == 0 else 90)
        v = nrm if c["rel"] == 0 else ax
        return (p[0] + v[0] * c["off"], p[1] + v[1] * c["off"]), th % 180

    def which(c):
        p0, th = line_of(c)
        res = line_circle(p0, th, m.points[c["center"]], c["radius"])
        if not res:
            print("   ✗ La trayectoria no toca esa circunferencia. Corrige el radio.")
            raise Back
        if len(res) == 1:
            return res[0]
        horizontalish = abs(math.cos(math.radians(th))) >= abs(math.sin(math.radians(th)))
        if horizontalish:
            res = sorted(res, key=lambda p: -p[0]); labs = ("derecha", "izquierda")
        else:
            res = sorted(res, key=lambda p: -p[1]); labs = ("superior", "inferior")
        return pick_two(res, labs)

    steps = [("ref", ref), ("known", known), ("angle", angle), ("axis", axis), ("rel", rel),
             ("off", off), ("center", center), ("radius", radius), ("pt", which),
             ("name", lambda c: ask("Nombre del nuevo punto", name_parser(m))),
             ("fixed", _ask_kind), ("support", _ask_support)]
    ctx = run_form(steps)
    m.sentidos.append(line_of(ctx))
    _commit(m, ctx, ctx["pt"])


def action_tangent(m):
    """Tangente: circunferencia (centro + radio) y un punto exterior del que sale una línea tangente."""
    def center(c): return pick_point(m, "Punto que será centro de la circunferencia")
    def radius(c): return ask(f"Radio de la circunferencia ({m.unit})", parse_pos)

    def origin(c):
        C = m.points[c["center"]]
        list_points(m)

        def f(s):
            q = _resolve(m, s)
            if q == c["center"]:
                raise ValueError("elige un punto distinto al centro")
            d = dist(C, m.points[q])
            if d <= c["radius"] + 1e-9:
                raise ValueError(f"{q} debe quedar FUERA de la circunferencia (está a {fmt(d)} del centro y el radio "
                                 f"es {fmt(c['radius'])}); elige otro punto o regresa con < y corrige el radio")
            return q
        return ask("Punto del que sale la línea tangente (número o nombre)", f)

    def which(c):
        C, P = m.points[c["center"]], m.points[c["origin"]]
        d, r = dist(C, P), c["radius"]
        th = ang_of(C, P)
        al = math.degrees(math.acos(min(1.0, r / d)))      # ángulo centro–tangencia vs. centro–punto
        res, labs = sort_vertical([polar(C, th + al, r), polar(C, th - al, r)])
        return pick_two(res, labs, "¿Con cuál punto de tangencia?")

    def how(c):
        return choose("El nuevo punto será:",
                      ["El punto de tangencia (donde la línea toca la circunferencia)",
                       "Un punto sobre la línea tangente, a cierta distancia del punto de salida"])

    def along(c):
        if c["how"] == 0:
            return SKIP
        Lt = dist(m.points[c["origin"]], c["pt"])
        return ask(f"Distancia desde {c['origin']} medida sobre la tangente ({m.unit}; "
                   f"el punto de tangencia está a {fmt(Lt)})", parse_pos)

    steps = [("center", center), ("radius", radius), ("origin", origin), ("pt", which),
             ("how", how), ("along", along),
             ("name", lambda c: ask("Nombre del nuevo punto", name_parser(m))),
             ("fixed", _ask_kind), ("support", _ask_support)]
    ctx = run_form(steps)
    P = m.points[ctx["origin"]]
    new = ctx["pt"] if ctx["how"] == 0 else polar(P, ang_of(P, ctx["pt"]), ctx["along"])
    _commit(m, ctx, new)
    m.guides.append((ctx["name"], P, new))
    print(f"   (tangente desde {ctx['origin']}: dirección {fmt(ang_of(P, new))}°)")


def action_line(m):
    """Línea imaginaria continua: empieza en un punto, atraviesa otro y termina a una longitud dada."""
    def a(c): return pick_point(m, "Punto de REFERENCIA donde comienza la línea imaginaria")

    def b(c):
        A = m.points[c["a"]]
        list_points(m)

        def f(s):
            q = _resolve(m, s)
            if q == c["a"] or dist(A, m.points[q]) < 1e-9:
                raise ValueError("elige otro punto (no el de referencia ni uno en su misma posición)")
            return q
        return ask("Punto POR el que atraviesa la línea (número o nombre)", f)

    def length(c):
        d = dist(m.points[c["a"]], m.points[c["b"]])

        def f(s):
            v = parse_num(s)
            if v <= d + 1e-9:
                raise ValueError(f"debe ser mayor que {fmt(d)} (distancia {c['a']}–{c['b']}) "
                                 f"para que la línea atraviese {c['b']}")
            return v
        return ask(f"Longitud TOTAL de la línea, medida desde {c['a']} ({m.unit})", f)

    steps = [("a", a), ("b", b), ("len", length),
             ("name", lambda c: ask("Nombre del nuevo punto (final de la línea)", name_parser(m))),
             ("fixed", _ask_kind), ("support", _ask_support)]
    ctx = run_form(steps)
    A, B = m.points[ctx["a"]], m.points[ctx["b"]]
    new = polar(A, ang_of(A, B), ctx["len"])
    _commit(m, ctx, new)
    m.guides.append((ctx["name"], A, new))
    print(f"   (la línea sale de {ctx['a']}, pasa por {ctx['b']} y termina en {ctx['name']}; "
          f"dirección {fmt(ang_of(A, B))}°)")


def stage_points(m):
    print("\n══ PUNTOS DEL MECANISMO ══")
    if not m.points:
        name = ask("Nombre el primer punto fijo por el cual se comenzará el mecanismo (ej. O2)",
                   name_parser(m))
        ang = _ask_support_angle()
        m.add_point(name, (0, 0), fixed=True, support=ang)
        print(f"   ✓ {name} = (0, 0) {m.unit}  [fijo, origen del dibujo]")
    while True:
        print(f"\n── Puntos registrados: {', '.join(m.order)} ──")
        n = len(m.order)
        opts = ["Agregar otro punto (desde el origen o un punto de referencia)",
                "Trabajar desde un punto ya agregado",
                "Intersección de 2 circunferencias" + ("" if n >= 2 else "   (necesita 2 puntos)"),
                "Sentido (trayectoria) + circunferencia" + ("" if n >= 1 else "   (necesita 1 punto)"),
                "Tangente (circunferencia + punto exterior)" + ("" if n >= 2 else "   (necesita 2 puntos)"),
                "Línea imaginaria continua (referencia + punto + longitud)" + ("" if n >= 2 else "   (necesita 2 puntos)"),
                "Deshacer el último punto",
                "CONTINUAR CON LOS ESLABONES  →"]
        try:
            idx = choose("¿Qué quieres hacer?", opts)
        except Back:
            raise
        try:
            if idx == 0:
                action_relative(m, from_existing=False)
            elif idx == 1:
                action_relative(m, from_existing=True)
            elif idx == 2:
                if n < 2:
                    print("   ✗ Aún no hay 2 puntos.")
                    continue
                action_intersection(m)
            elif idx == 3:
                action_sentido(m)
            elif idx in (4, 5):
                if n < 2:
                    print("   ✗ Aún no hay 2 puntos.")
                    continue
                (action_tangent if idx == 4 else action_line)(m)
            elif idx == 6:
                if len(m.order) <= 1:
                    print("   ✗ No se puede deshacer el primer punto.")
                    continue
                last = m.order[-1]
                m.remove_point(last)
                print(f"   ↩ Se eliminó el punto {last}")
            else:
                if n < 2:
                    print("   ✗ Registra al menos 2 puntos.")
                    continue
                return
        except Back:
            print("   ↩ Acción cancelada.")


# ----- anexar eslabones -----------------------------------------------------
def _orientation_steps(m, key_prefix=""):
    def orient(c):
        return choose("La dirección del movimiento es:", ["Horizontal", "Vertical", "Un ángulo"])

    def angle(c):
        if c["orient"] != 2:
            return SKIP
        return ask("Ángulo respecto a una horizontal imaginaria (0-360)", parse_angle)
    return [("orient", orient), ("angle", angle)]


def _angle_from(ctx):
    return {0: 0.0, 1: 90.0}.get(ctx["orient"], ctx.get("angle", 0.0))


def attach_link(m, n):
    t = m.link_types[n - 1]
    print(f"\n── Eslabón {n}: {TYPE_NAME[t].split('  ')[0]} ──")
    old = m.links.get(n)
    if old:                                    # al re-editar, retirar puntos creados por soldadura
        for nm in old.get("created", []):
            m.remove_point(nm)
    m.links.pop(n, None)

    if t == "bancada":
        if not m.fixed:
            print("   (aún no hay puntos fijos)")
        else:
            print(f"   Puntos fijos de la bancada: {', '.join(sorted(m.fixed, key=m.order.index))}")
        m.links[n] = {"type": t}
        return

    if t == "barra":
        def bar_pts(c):
            while True:
                pts = pick_points(m, "¿Qué puntos forman la barra? Primero su INICIO y su FIN, y después los "
                                     "puntos intermedios que también sean parte de la barra (mínimo 2)", 2)
                err = collinear_error(m.points, pts)
                if err is not None:                      # solo aviso: la barra se acepta igual
                    print(f"   ⚠ {err}")
                return pts
        ctx = run_form([("pts", bar_pts)])
        m.links[n] = {"type": t, "pts": ctx["pts"]}

    elif t == "manivela":
        def pivot(c): return pick_point(m, "Punto de giro (pivote) de la manivela")

        def ends(c):
            r = pick_points(m, "¿Qué punto(s) giran con la manivela (extremo)?", 1, show=False)
            if c["pivot"] in r:
                raise ValueError("el pivote no puede ser su propio extremo")
            return r
        # permitir ValueError dentro de ask
        def ends_ask(c):
            while True:
                try:
                    return ends(c)
                except ValueError as e:
                    print(f"   ✗ {e}")
        ctx = run_form([("pivot", pivot), ("ends", ends_ask)])
        m.links[n] = {"type": t, "pivot": ctx["pivot"], "ends": ctx["ends"]}

    elif t in ("corredera", "corredera_guiada"):
        steps = [("pt", lambda c: pick_point(m, "¿Qué punto es la corredera?"))] + _orientation_steps(m)
        ctx = run_form(steps)
        m.links[n] = {"type": t, "pt": ctx["pt"], "angle": _angle_from(ctx)}

    elif t == "collarin":
        def pt(c): return pick_point(m, "¿En qué punto va puesto el collarín?")

        def bar(c):
            return pick_points(m, "¿Sobre qué barra se desliza? (sus 2 puntos extremos; fija la inclinación)",
                               2, 2, show=False)
        ctx = run_form([("pt", pt), ("bar", bar)])
        m.links[n] = {"type": t, "pt": ctx["pt"], "bar": ctx["bar"]}

    elif t == "placa":
        def cnt(c): return ask("¿Cuántas aristas (esquinas) tiene la placa?", parse_int(3))

        def pts(c):
            return pick_points(m, f"¿Qué {c['cnt']} puntos son las aristas? (en orden alrededor de la placa)",
                               c["cnt"], c["cnt"])
        ctx = run_form([("cnt", cnt), ("pts", pts)])
        m.links[n] = {"type": t, "pts": ctx["pts"]}

    elif t == "barra_acodada":
        def cnt(c): return ask("¿Cuántos puntos tiene la barra acodada? (esquinas y extremos; la L tiene 3)", parse_int(3))

        def pts(c):
            return pick_points(m, f"¿Qué {c['cnt']} puntos forman la barra acodada? (en orden: un extremo, la esquina "
                                  "y el otro extremo)", c["cnt"], c["cnt"])
        ctx = run_form([("cnt", cnt), ("pts", pts)])
        m.links[n] = {"type": t, "pts": ctx["pts"]}

    elif t == "disco":
        def center(c):
            return pick_point(m, "¿Qué punto es el CENTRO del disco? (normalmente es un pasador con otro eslabón)")

        def rad(c): return ask(f"Radio del disco ({m.unit})", parse_pos)

        def bar(c):
            return pick_points(m, "¿Sobre qué barra rueda? (sus 2 puntos; define la recta de contacto, "
                                  "que es el borde de la barra o de la pared)", 2, 2, show=False)
        ctx = run_form([("center", center), ("r", rad), ("bar", bar)])
        P_ = m.points
        a_, b_ = P_[ctx["bar"][0]], P_[ctx["bar"][1]]
        L_ = dist(a_, b_)
        if L_ < 1e-9:
            print("   ⚠ Los dos puntos de la barra coinciden.")
        else:
            dd = abs((b_[0] - a_[0]) * (P_[ctx["center"]][1] - a_[1]) -
                     (b_[1] - a_[1]) * (P_[ctx["center"]][0] - a_[0])) / L_
            print(f"   ✓ El centro está a {fmt(dd)} {m.unit} de la recta de la barra (radio {fmt(ctx['r'])}). "
                  "Si la barra es gruesa, esa distancia es el radio más la mitad del grosor.")
        m.links[n] = {"type": t, "center": ctx["center"], "r": ctx["r"], "bar": ctx["bar"]}

    elif t == "soldadura":
        def bar(c): return pick_points(m, "¿Qué 2 puntos forman la barra a la que va la soldadura?", 2, 2)
        def ref(c): return choose("Punto de referencia para medir la posición de la soldadura:", c["bar"])
        def d1(c):
            L = dist(m.points[c["bar"][0]], m.points[c["bar"][1]])
            return ask(f"Distancia desde {c['bar'][c['ref']]} hasta la soldadura ({m.unit}; la barra mide {fmt(L)})",
                       lambda s: _in_range(parse_num(s), 0, L))

        def jn(c):
            return _ask_new_point(m, "¿La unión de la soldadura con la barra es un punto nuevo?")

        def d2(c): return ask(f"Longitud de la barra soldada ({m.unit}, desde la unión hasta su final)", parse_pos)
        def side(c):
            a = c["bar"][c["ref"]]; b = c["bar"][1 - c["ref"]]
            return choose(f"La soldadura sale hacia (mirando de {a} hacia {b}):", ["Izquierda", "Derecha"])

        def en(c, extra=None):
            taken = [c["jn"]] if c["jn"] else []
            return _ask_new_point(m, "¿El extremo final de la soldadura es un punto nuevo?", taken)
        ctx = run_form([("bar", bar), ("ref", ref), ("d1", d1), ("jn", jn), ("d2", d2),
                        ("side", side), ("en", en)])
        a = m.points[ctx["bar"][ctx["ref"]]]; b = m.points[ctx["bar"][1 - ctx["ref"]]]
        L = dist(a, b); ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        J = (a[0] + ux * ctx["d1"], a[1] + uy * ctx["d1"])
        sgn = 1 if ctx["side"] == 0 else -1
        E = (J[0] - uy * sgn * ctx["d2"], J[1] + ux * sgn * ctx["d2"])
        created = []
        for nm, xy in ((ctx["jn"], J), (ctx["en"], E)):
            if nm:
                m.add_point(nm, xy)
                created.append(nm)
                print(f"   ✓ Punto {nm} = ({fmt(xy[0])}, {fmt(xy[1])}) {m.unit}")
        m.links[n] = {"type": t, "bar": ctx["bar"], "J": J, "E": E, "jn": ctx["jn"], "en": ctx["en"],
                      "created": created}

    elif t == "rodillo":
        def pt(c): return pick_point(m, "¿Qué punto es el CENTRO del rodillo (el punto del seguidor que toca la leva)?")

        def rad(c):
            return ask(f"Radio del rodillo ({m.unit}; 0 si el seguidor termina en punta)", _parse_nonneg)
        ctx = run_form([("pt", pt), ("r", rad)])
        m.links[n] = {"type": t, "pt": ctx["pt"], "r": ctx["r"]}

    elif t == "leva":
        def pivot(c): return pick_point(m, "¿Qué punto es el pivote (centro de giro) de la leva?")

        def c1(c):
            return pick_point(m, f"Centro del círculo 1 del perfil (puede ser el mismo pivote {c['pivot']})", show=False)

        def r1(c): return ask(f"Radio del círculo 1 ({m.unit})", parse_pos)

        def c2(c):
            q = ask("Centro del círculo 2 del perfil (Enter = la leva es un solo círculo)",
                    lambda s: None if s.strip() == "" else _resolve(m, s))
            return q if q is not None else ""

        def r2(c):
            if not c["c2"]:
                return SKIP
            return ask(f"Radio del círculo 2 ({m.unit})", parse_pos)

        def roller(c):
            rl = [k for k in range(1, m.n_links + 1) if m.link_types[k - 1] == "rodillo"]
            if not rl:
                print("   ✗ Ningún eslabón es «Rodillo». Cambia el tipo de un eslabón a Rodillo y vuelve a anexar la leva.")
                raise Back
            if len(rl) == 1:
                return rl[0]
            return ask(f"¿Cuál eslabón es el rodillo? ({', '.join(map(str, rl))})",
                       lambda s: _in_list(parse_int(1, m.n_links)(s), rl))
        ctx = run_form([("pivot", pivot), ("c1", c1), ("r1", r1), ("c2", c2), ("r2", r2), ("roller", roller)])
        m.links[n] = {"type": t, "pivot": ctx["pivot"], "c1": ctx["c1"], "r1": ctx["r1"],
                      "c2": ctx["c2"] or None, "r2": ctx.get("r2") if ctx["c2"] else None, "roller": ctx["roller"]}
        print("   ✓ El perfil de la leva es la envolvente de sus círculos (en forma de pera si son dos). "
              "El centro del rodillo debe quedar a (radio + radio del rodillo) del contorno.")

    elif t == "corredera_arco":
        def pt(c): return pick_point(m, "¿Qué punto es la corredera?")

        def cen(c): return pick_point(m, "¿Qué punto FIJO es el centro de la guía circular?", show=False)

        def rad(c):
            P = m.points
            d0 = dist(P[c["pt"]], P[c["cen"]])
            return ask(f"Radio de la guía ({m.unit}; Enter = {fmt(d0)}, la distancia al punto)", parse_pos, default=d0)
        ctx = run_form([("pt", pt), ("cen", cen), ("r", rad)])
        m.links[n] = {"type": t, "pt": ctx["pt"], "center": ctx["cen"], "r": ctx["r"]}

    elif t == "engrane":
        def center(c): return pick_point(m, "¿Qué punto es el centro del engrane?")

        def how(c):
            return choose("¿Cómo conoces el tamaño del engrane?",
                          ["Radio (de paso)", "Diámetro (de paso)",
                           "La circunferencia pasa por un punto ya registrado"])

        def size(c):
            if c["how"] == 0:
                return ask(f"Radio del engrane ({m.unit})", parse_pos)
            if c["how"] == 1:
                return ask(f"Diámetro del engrane ({m.unit})", parse_pos) / 2

            def f(s):
                q = _resolve(m, s)
                if dist(m.points[q], m.points[c["center"]]) < 1e-9:
                    raise ValueError("ese punto está en el centro; elige otro")
                return q
            list_points(m)
            q = ask("Punto por el que pasa la circunferencia (número o nombre)", f)
            return dist(m.points[c["center"]], m.points[q])
        ctx = run_form([("center", center), ("how", how), ("size", size)])
        m.links[n] = {"type": t, "center": ctx["center"], "r": ctx["size"]}
        print(f"   ✓ Engrane con centro en {ctx['center']}: radio {fmt(ctx['size'])} {m.unit} "
              f"(diámetro {fmt(2 * ctx['size'])})")


def _parse_nonneg(s):
    v = parse_num(s)
    if v < 0:
        raise ValueError("no puede ser negativo")
    return v


def _in_list(v, lst):
    if v not in lst:
        raise ValueError(f"elige uno de: {', '.join(map(str, lst))}")
    return v


def _in_range(v, lo, hi):
    if not lo <= v <= hi + 1e-9:
        raise ValueError(f"debe estar entre {fmt(lo)} y {fmt(hi)}")
    return v


def _ask_new_point(m, prompt, taken=()):
    if not yesno(prompt, default="n"):
        return None
    return ask("Nombre del nuevo punto", name_parser(m, taken))


def stage_extra_collars(m):
    print("\n── COLLARINES (bloques que deslizan sobre una barra) ──")
    print("Un collarín es un bloque que desliza sobre una barra y toma su inclinación. Hay dos casos:")
    print("   · CON PASADOR: en el centro del bloque hay un pasador donde se articula otra barra (círculo dentro")
    print("     del rectángulo). Es el caso más común en los dibujos de libro.")
    print("   · SOLDADO: una barra va rígida al bloque (sin pasador): gira con la barra guía.")
    while True:
        cur = "; ".join(collar_text(c) for c in m.extra_collars) or "(ninguno)"
        print(f"\n── Collarines: {cur} ──")
        idx = choose("¿Quieres agregar algún collarín?",
                     ["Agregar un collarín CON PASADOR", "Agregar un collarín SOLDADO a una barra",
                      "Quitar el último collarín", "No agregar más / continuar"], default=4)
        if idx == 3:
            return
        if idx == 2:
            c = collar_quitar_ultimo(m)
            print(f"   ↩ Se quitó el collarín en {c['pt']}" if c else "   (no hay collarines)")
            continue
        soldado = idx == 1
        try:
            pasos = [("pt", lambda c: pick_point(m, "¿En qué punto está el centro del bloque?")),
                     ("bar", lambda c: pick_points(
                         m, "¿Sobre qué barra se desliza? (sus 2 puntos extremos; fija la inclinación)",
                         2, 2, show=False))]
            if soldado:
                def _link(c):
                    pasan = links_through(m, c["pt"], c["bar"])
                    if not pasan:
                        print("   ✗ Ninguna barra pasa por ese punto: anéxala primero (o regresa con < y usa «con pasador»).")
                        raise Back()
                    return pasan[choose("¿Qué barra va soldada al bloque?", [f"Eslabón {n}" for n in pasan])]
                pasos.append(("link", _link))
            ctx = run_form(pasos)
            ok, msg = collar_add(m, ctx["pt"], ctx["bar"], "soldado" if soldado else "pasador", ctx.get("link"))
            print(("   ✓ " if ok else "   ✗ ") + msg)
        except Back:
            print("   ↩ Acción cancelada.")


def stage_attach(m):
    print("\n══ ANEXAR LOS ESLABONES ══")
    n = 1
    while True:
        if n <= m.n_links:
            try:
                attach_link(m, n)
                n += 1
            except Back:
                if n == 1:
                    raise
                n -= 1
        else:
            try:
                stage_extra_collars(m)
                return
            except Back:
                n = m.n_links                 # regresar al último eslabón


def stage_finish(m):
    """Devuelve el índice de etapa a revisar, o None si terminó."""
    print("\n══ FINAL ══")
    try:
        if yesno("¿El mecanismo está terminado?", default="s"):
            return None
    except Back:
        return 4
    i = choose("¿Qué quieres revisar?",
               ["Tipos de eslabón", "Puntos", "Anexar eslabones"])
    return [2, 3, 4][i]


# ----------------------------------------------------------------------------
#  DIBUJO
# ----------------------------------------------------------------------------
ACCENT = "#2f6fed"     # azul: elementos de referencia
CAND = "#e8590c"       # naranja: candidatos
OKC = "#2b9348"        # verde: seleccionado


class _NullAx:
    def text(self, *a, **k):
        pass


def render_mechanism(m, ax, info=None, overlay=None):
    """Dibuja el mecanismo en 'ax' (matplotlib). 'overlay' agrega ayudas de vista previa:
       refs=[nombres], circles=[(xy,r,color)], lines=[(xy,ang,color)], cands=[(xy,etiqueta,elegido)],
       new=(xy,nombre), segs=[(xy1,xy2)]  (segmentos resaltados)"""
    from matplotlib.patches import Polygon, Circle, Arc
    import matplotlib.pyplot as plt

    plt.rcParams["hatch.linewidth"] = 0.7
    ax.clear()
    ov = overlay or {}
    info = info if info is not None else _NullAx()
    P = m.points
    xs = [p[0] for p in P.values()]; ys = [p[1] for p in P.values()]
    for c in ov.get("cands", []):
        xs.append(c[0][0]); ys.append(c[0][1])
    if ov.get("new"):
        xs.append(ov["new"][0][0]); ys.append(ov["new"][0][1])
    for c in ov.get("circles", []):
        xs.append(c[0][0]); ys.append(c[0][1])
    for d in m.links.values():                       # el engrane y el disco también ocupan espacio
        if d["type"] in ("engrane", "disco") and d["center"] in P:
            cx_, cy_ = P[d["center"]]
            xs += [cx_ - d["r"], cx_ + d["r"]]; ys += [cy_ - d["r"], cy_ + d["r"]]
    for d in m.links.values():                       # leva y guía circular también ocupan espacio
        try:
            if d["type"] == "leva" and d["c1"] in P:
                for c_, r_ in ((d["c1"], d["r1"]), (d.get("c2"), d.get("r2") or 0.0)):
                    if c_ in P:
                        xs += [P[c_][0] - r_, P[c_][0] + r_]; ys += [P[c_][1] - r_, P[c_][1] + r_]
            elif d["type"] == "corredera_arco" and d["center"] in P:
                cx_, cy_ = P[d["center"]]
                a0_ = math.atan2(P[d["pt"]][1] - cy_, P[d["pt"]][0] - cx_)
                for da in (-0.5, 0.0, 0.5):
                    xs.append(cx_ + d["r"] * math.cos(a0_ + da)); ys.append(cy_ + d["r"] * math.sin(a0_ + da))
        except (KeyError, TypeError):
            pass
    if not xs:
        xs, ys = [-50.0, 50.0], [-30.0, 30.0]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    s = span * 0.035                                  # tamaño base de los símbolos
    LW = 1.8
    ax.set_aspect("equal")

    def u_of(deg): return (math.cos(math.radians(deg)), math.sin(math.radians(deg)))

    def rect(p, deg, hl, hw):
        u = u_of(deg); n = (-u[1], u[0])
        return [(p[0] + sx * hl * u[0] + sy * hw * n[0], p[1] + sx * hl * u[1] + sy * hw * n[1])
                for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]

    def hatched(poly, z=1):
        ax.add_patch(Polygon(poly, closed=True, facecolor="white", edgecolor="black",
                             lw=1.0, hatch="////", zorder=z))

    segs = {}                                              # (a,b) -> estilo
    def seg(a, b, lw=LW):
        k = tuple(sorted((a, b)))
        segs[k] = max(lw, segs.get(k, 0))
    for a, b in link_segments(m):                         # las uniones salen de los eslabones
        seg(a, b)

    label_pts = {}                                          # nombre -> vecinos
    for k in m.points:
        label_pts[k] = []
    link_labels = []                                       # (x, y, texto)
    sliders, collars, cranks, plates, welds, gears = [], [], [], [], [], []
    levas, rodillos, arcos, discos = [], [], [], []
    slider_pts = set()

    def _ok(d):
        for k in ("pts", "ends", "bar"):
            if k in d and any(q not in P for q in d[k]):
                return False
        if d.get("c2") and d["c2"] not in P:
            return False
        return all(d[k] in P for k in ("pivot", "pt", "center", "c1") if k in d)

    for n in sorted(m.links):
        d = m.links[n]; t = d["type"]
        if not _ok(d):
            continue
        if t == "barra":
            o = bar_order(P, d["pts"])                    # inicio … intermedios … fin (ordenados a lo largo)
            for a_, b_ in zip(o, o[1:]):
                seg(a_, b_)
            a, b = o[0], o[-1]
            mid = ((P[a][0] + P[b][0]) / 2, (P[a][1] + P[b][1]) / 2)
            ang = ang_of(P[a], P[b]); nn = u_of(ang + 90)
            link_labels.append((mid[0] + nn[0] * 1.3 * s, mid[1] + nn[1] * 1.3 * s, str(n)))
        elif t == "manivela":
            for e in d["ends"]:
                seg(d["pivot"], e, 3.4)
                cranks.append((d["pivot"], e))
            e0 = d["ends"][0]
            mid = ((P[d["pivot"]][0] + P[e0][0]) / 2, (P[d["pivot"]][1] + P[e0][1]) / 2)
            nn = u_of(ang_of(P[d["pivot"]], P[e0]) + 90)
            link_labels.append((mid[0] + nn[0] * 1.3 * s, mid[1] + nn[1] * 1.3 * s, str(n)))
        elif t in ("corredera", "corredera_guiada"):
            sliders.append((d["pt"], d["angle"], t == "corredera_guiada"))
            slider_pts.add(d["pt"])
            uu = u_of(d["angle"])
            link_labels.append((P[d["pt"]][0] + 0.9 * s * uu[0], P[d["pt"]][1] + 0.9 * s * uu[1], str(n)))
        elif t == "collarin":
            collars.append((d["pt"], d["bar"]))
            link_labels.append((P[d["pt"]][0] + 1.0 * s, P[d["pt"]][1] + 1.2 * s, str(n)))
        elif t == "placa":
            plates.append(d["pts"])
            pts = [P[q] for q in d["pts"]]
            cx = sum(p[0] for p in pts) / len(pts); cy = sum(p[1] for p in pts) / len(pts)
            link_labels.append((cx, cy, str(n)))
            for i in range(len(d["pts"])):
                seg(d["pts"][i], d["pts"][(i + 1) % len(d["pts"])])
        elif t == "barra_acodada":
            o_ = d["pts"]
            for a_, b_ in zip(o_, o_[1:]):
                seg(a_, b_, 7.0)
            ls_ = max(range(len(o_) - 1), key=lambda i: dist(P[o_[i]], P[o_[i + 1]]))
            a_, b_ = o_[ls_], o_[ls_ + 1]
            mid = ((P[a_][0] + P[b_][0]) / 2, (P[a_][1] + P[b_][1]) / 2)
            nn = u_of(ang_of(P[a_], P[b_]) - 90)
            link_labels.append((mid[0] + nn[0] * 1.9 * s, mid[1] + nn[1] * 1.9 * s, str(n)))
        elif t == "disco":
            discos.append((n, d))
            cx_, cy_ = P[d["center"]]
            uu = u_of(120)
            link_labels.append((cx_ + 0.55 * d["r"] * uu[0], cy_ + 0.55 * d["r"] * uu[1], str(n)))
        elif t == "engrane":
            gears.append((n, d["center"], d["r"]))
            cx_, cy_ = P[d["center"]]
            uu = u_of(60)
            link_labels.append((cx_ + 0.6 * d["r"] * uu[0], cy_ + 0.6 * d["r"] * uu[1], str(n)))
        elif t == "leva":
            levas.append(d)
            cx_, cy_ = P[d["pivot"]]
            link_labels.append((cx_ - 0.8 * s, cy_ - 1.6 * s, str(n)))
        elif t == "rodillo":
            rodillos.append((n, d["pt"], d["r"]))
        elif t == "corredera_arco":
            arcos.append(d)
            link_labels.append((P[d["pt"]][0] + 1.6 * s, P[d["pt"]][1] + 1.6 * s, str(n)))
        elif t == "soldadura":
            a, b = d["bar"]; seg(a, b)
            welds.append(d)
            mid = ((P[a][0] + P[b][0]) / 2, (P[a][1] + P[b][1]) / 2)
            nn = u_of(ang_of(P[a], P[b]) - 90)
            link_labels.append((mid[0] + nn[0] * 1.3 * s, mid[1] + nn[1] * 1.3 * s, str(n)))

    for c_ in m.extra_collars:                              # collarines que no son eslabón
        if c_["pt"] in P and all(q in P for q in c_["bar"]):
            collars.append((c_["pt"], c_["bar"]))

    # vecinos para colocar etiquetas
    for (a, b) in segs:
        label_pts[a].append(P[b]); label_pts[b].append(P[a])

    # --- sentidos (trayectorias) ---
    R = span * 1.6
    for p0, th in m.sentidos:
        u = u_of(th)
        ax.plot([p0[0] - R * u[0], p0[0] + R * u[0]], [p0[1] - R * u[1], p0[1] + R * u[1]],
                color="0.55", lw=0.8, ls=(0, (8, 3, 1.5, 3)), zorder=0)

    # --- líneas auxiliares (tangentes, línea imaginaria continua) ---
    for _o, g1, g2 in m.guides:
        ax.plot([g1[0], g2[0]], [g1[1], g2[1]], color="0.55", lw=0.8, ls=(0, (8, 3, 1.5, 3)), zorder=0)

    # --- engranes: toda el área del círculo es el eslabón ---
    from matplotlib.colors import to_rgba
    for _n, q, r in gears:
        c = P[q]
        ax.add_patch(Circle(c, r, facecolor=to_rgba("#6f8fd6", 0.22), edgecolor="black", lw=LW, zorder=0.6))
        e = u_of(300)                                      # radio de referencia con su valor
        ax.plot([c[0], c[0] + r * e[0]], [c[1], c[1] + r * e[1]], color="0.35", lw=0.8, ls="--", zorder=1)
        ax.text(c[0] + 0.5 * r * e[0], c[1] + 0.5 * r * e[1], f"r = {fmt(r)}", fontsize=7.5, color="0.25",
                ha="center", va="center", zorder=7,
                bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))

    # --- discos que ruedan sin deslizar sobre una barra (se marca el punto de contacto F) ---
    for n_, d in discos:
        c = P[d["center"]]
        r = d["r"]
        ax.add_patch(Circle(c, r, facecolor=to_rgba("#6f8fd6", 0.25), edgecolor="black", lw=LW, zorder=0.8))
        a_, b_ = P[d["bar"][0]], P[d["bar"][1]]
        L_ = dist(a_, b_)
        if L_ > 1e-9:
            ux_, uy_ = (b_[0] - a_[0]) / L_, (b_[1] - a_[1]) / L_
            cr = ux_ * (c[1] - a_[1]) - uy_ * (c[0] - a_[0])               # lado de la barra donde está el disco
            nx_, ny_ = (-uy_, ux_) if cr >= 0 else (uy_, -ux_)             # de la barra hacia el centro
            f_ = (c[0] - r * nx_, c[1] - r * ny_)
            ax.plot([c[0], f_[0]], [c[1], f_[1]], color="0.35", lw=0.8, ls="--", zorder=1)
            ax.plot([f_[0]], [f_[1]], marker="o", ms=5, color="#d6336c", mec="white", mew=0.8, zorder=9)
            ax.text(f_[0] + 0.7 * s * nx_ * -1, f_[1] + 0.7 * s * ny_ * -1, "contacto", fontsize=7.5, color="#d6336c",
                    ha="center", va="center", zorder=9,
                    bbox=dict(boxstyle="round,pad=0.06", fc="white", ec="none", alpha=0.85))
        ax.text(c[0], c[1] - 0.55 * r, f"r = {fmt(r)}", fontsize=7.5, color="0.25", ha="center", va="center", zorder=7,
                bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))

    # --- levas (perfil de pera), rodillos y guías circulares ---
    import cinematica as _K
    for d in levas:
        c1, c2 = P[d["c1"]], (P[d["c2"]] if d.get("c2") and d["c2"] in P else None)
        pts = _K.perfil_leva(c1, d["r1"], c2, d.get("r2") or 0.0)
        ax.add_patch(Polygon(pts, closed=True, facecolor=to_rgba("#e8a838", 0.30), edgecolor="black", lw=LW, zorder=0.7))
        pv = P[d["pivot"]]
        ax.plot([pv[0], c1[0]], [pv[1], c1[1]], color="0.4", lw=0.8, ls=(0, (6, 2, 1.2, 2)), zorder=1)
        if c2 is not None:
            ax.plot([c1[0], c2[0]], [c1[1], c2[1]], color="0.4", lw=0.8, ls=(0, (6, 2, 1.2, 2)), zorder=1)
        ax.text(c1[0], c1[1] - 0.5 * d["r1"], f"R = {fmt(d['r1'])}", fontsize=7.5, color="0.25", ha="center",
                zorder=7, bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))
        if c2 is not None and d.get("r2"):
            ax.text(c2[0], c2[1] - 0.5 * d["r2"], f"R = {fmt(d['r2'])}", fontsize=7.5, color="0.25", ha="center",
                    zorder=7, bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))
    for n_, q, r in rodillos:
        if q in P and r > 0:
            ax.add_patch(Circle(P[q], r, facecolor=to_rgba("#6f8fd6", 0.28), edgecolor="black", lw=LW, zorder=2.5))
            link_labels.append((P[q][0] + 0.7 * r, P[q][1] + 0.7 * r + 0.3 * s, str(n_)))
        elif q in P:
            link_labels.append((P[q][0] + 0.9 * s, P[q][1] - 1.2 * s, str(n_)))
    for d in arcos:
        c, p = P[d["center"]], P[d["pt"]]
        a0 = math.atan2(p[1] - c[1], p[0] - c[0])
        ang = [a0 + t for t in [i / 40 * 1.3 - 0.65 for i in range(41)]]
        inn = [(c[0] + d["r"] * math.cos(t), c[1] + d["r"] * math.sin(t)) for t in ang]
        out_ = [(c[0] + (d["r"] + 1.6 * s) * math.cos(t), c[1] + (d["r"] + 1.6 * s) * math.sin(t)) for t in reversed(ang)]
        ax.add_patch(Polygon(inn + out_, closed=True, facecolor="white", edgecolor="none", hatch="////", lw=0, zorder=1))
        ax.plot([x for x, _ in inn], [y for _, y in inn], color="black", lw=1.4, zorder=1.2)
        ax.plot([c[0], p[0]], [c[1], p[1]], color="0.55", lw=0.8, ls=(0, (6, 2, 1.2, 2)), zorder=0)
        tdeg = math.degrees(a0) + 90
        ax.add_patch(Polygon(rect(p, tdeg, 1.5 * s, 1.0 * s), closed=True, facecolor="white", edgecolor="black",
                             lw=LW, zorder=3))
        ax.text((c[0] + p[0]) / 2, (c[1] + p[1]) / 2, f"R = {fmt(d['r'])}", fontsize=7.5, color="0.25", ha="center",
                zorder=7, bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))

    # --- placas ---
    for pl in plates:
        hatched([P[q] for q in pl], z=1)
        ax.add_patch(Polygon([P[q] for q in pl], closed=True, fill=False, edgecolor="black", lw=LW, zorder=2))

    # --- barras ---
    for (a, b), lw in segs.items():
        ax.plot([P[a][0], P[b][0]], [P[a][1], P[b][1]], color="black", lw=lw,
                solid_capstyle="round", zorder=2)

    # --- soldaduras ---
    for d in welds:
        a, b = d["bar"]; J, E = d["J"], d["E"]
        ax.plot([J[0], E[0]], [J[1], E[1]], color="black", lw=LW, solid_capstyle="round", zorder=2)
        u = u_of(ang_of(P[a], P[b])); v = u_of(ang_of(J, E))
        ax.add_patch(Polygon([J, (J[0] + u[0] * 0.9 * s, J[1] + u[1] * 0.9 * s),
                              (J[0] + v[0] * 0.9 * s, J[1] + v[1] * 0.9 * s)], closed=True,
                             facecolor="black", edgecolor="black", zorder=3))
        ax.add_patch(Polygon([J, (J[0] - u[0] * 0.9 * s, J[1] - u[1] * 0.9 * s),
                              (J[0] + v[0] * 0.9 * s, J[1] + v[1] * 0.9 * s)], closed=True,
                             facecolor="black", edgecolor="black", zorder=3))

    # --- correderas / guiadas ---
    for q, ang, guided in sliders:
        p = P[q]; u = u_of(ang); nrm = (-u[1], u[0])
        ax.plot([p[0] - 4.2 * s * u[0], p[0] + 4.2 * s * u[0]], [p[1] - 4.2 * s * u[1], p[1] + 4.2 * s * u[1]],
                color="0.4", lw=0.8, zorder=1)
        if guided:                                   # bloque dentro de dos paredes
            for sg in (1, -1):
                c = (p[0] + sg * 1.55 * s * nrm[0], p[1] + sg * 1.55 * s * nrm[1])
                hatched(rect(c, ang, 2.4 * s, 0.55 * s), z=1)
            ax.add_patch(Polygon(rect(p, ang, 1.5 * s, 1.0 * s), closed=True, facecolor="white",
                                 edgecolor="black", lw=LW, zorder=3))
        else:                                        # bloque sobre superficie fija
            ax.add_patch(Polygon(rect(p, ang, 1.5 * s, 1.0 * s), closed=True, facecolor="white",
                                 edgecolor="black", lw=LW, zorder=3))
            c = (p[0] - 1.35 * s * nrm[0], p[1] - 1.35 * s * nrm[1])
            hatched(rect(c, ang, 2.4 * s, 0.35 * s), z=1)

    # --- collarines ---
    for q, bar in collars:
        ang = ang_of(P[bar[0]], P[bar[1]])
        ax.add_patch(Polygon(rect(P[q], ang, 1.1 * s, 0.6 * s), closed=True, facecolor="white",
                             edgecolor="black", lw=LW, zorder=3))

    # --- apoyos fijos ---
    centros_arco = {d["center"] for d in arcos}
    for q in m.fixed:
        if q in slider_pts:
            continue
        p = P[q]
        if q in centros_arco and not any(q in (c_ for c_ in d_.get("pts", [])) for d_ in m.links.values()):
            for dx_, dy_ in ((1, 0), (0, 1)):          # el centro de una guía circular se marca con una cruz
                ax.plot([p[0] - 1.2 * s * dx_, p[0] + 1.2 * s * dx_], [p[1] - 1.2 * s * dy_, p[1] + 1.2 * s * dy_],
                        color="black", lw=1.2, zorder=2)
            continue
        u = u_of(m.support_dir.get(q, 270.0))          # hacia donde está el suelo / la pared
        nn = (-u[1], u[0])

        def at(a, b, p=p, u=u, nn=nn):                  # punto a 'a' en la dirección del apoyo y 'b' a su lado
            return (p[0] + (a * u[0] + b * nn[0]) * s, p[1] + (a * u[1] + b * nn[1]) * s)
        ax.add_patch(Polygon([p, at(1.7, -1.0), at(1.7, 1.0)],
                             closed=True, facecolor="white", edgecolor="black", lw=LW, zorder=2))
        hatched([at(1.7, -1.6), at(1.7, 1.6), at(2.2, 1.6), at(2.2, -1.6)], z=1)

    # --- ángulos de manivelas ---
    angle_info = []
    for piv, e in cranks:
        th = ang_of(P[piv], P[e])
        angle_info.append((piv, e, th))
        c = P[piv]
        ax.plot([c[0], c[0] + 3.2 * s], [c[1], c[1]], color="0.4", lw=0.8, ls="--", zorder=1)
        if 1 < th < 359:
            ax.add_patch(Arc(c, 4.4 * s, 4.4 * s, theta1=0, theta2=th, color="0.2", lw=0.9, zorder=2))
            mid = u_of(th / 2)
            ax.text(c[0] + mid[0] * 3.6 * s, c[1] + mid[1] * 3.6 * s, f"{th:.1f}°".replace(".0°", "°"),
                    fontsize=9, ha="center", va="center", color="0.15", zorder=7,
                    bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))

    # --- articulaciones y nombres ---
    pts_soldados = {c_["pt"] for c_ in m.extra_collars if c_.get("tipo") == "soldado"}
    for q, p in P.items():
        # con pasador: círculo blanco dentro del rectángulo; soldado: punto negro (unión rígida)
        ax.add_patch(Circle(p, 0.32 * s, facecolor="black" if q in pts_soldados else "white", edgecolor="black",
                            lw=1.4, zorder=6))
        nb = label_pts[q]
        if q in m.fixed and q not in slider_pts:
            uf = u_of(m.support_dir.get(q, 270.0))
            lx, ly = p[0] + 3.2 * s * uf[0], p[1] + 3.2 * s * uf[1]
        elif q in slider_pts:
            ang = [a for qq, a, _ in sliders if qq == q][0]
            uu = u_of(ang)
            lx, ly = p[0] + 2.3 * s * uu[0] - 1.9 * s * uu[1], p[1] + 2.3 * s * uu[1] + 1.9 * s * uu[0]
        else:
            if nb:
                mx = sum(x for x, _ in nb) / len(nb); my = sum(y for _, y in nb) / len(nb)
                vx, vy = p[0] - mx, p[1] - my
            else:
                vx, vy = 1, 1
            L = math.hypot(vx, vy) or 1
            lx, ly = p[0] + vx / L * 1.7 * s, p[1] + vy / L * 1.7 * s
        ax.text(lx, ly, q, fontsize=12, fontstyle="italic", fontweight="bold", ha="center", va="center",
                zorder=7)

    for x, y, tx in link_labels:
        ax.text(x, y, tx, fontsize=12, ha="center", va="center", zorder=7,
                bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))

    # longitudes sobre las uniones (texto paralelo a la línea)
    for (a, b) in segs:
        mid = ((P[a][0] + P[b][0]) / 2, (P[a][1] + P[b][1]) / 2)
        rot = ang_of(P[a], P[b]) % 180
        if rot > 90:
            rot -= 180
        ax.text(mid[0], mid[1], fmt(dist(P[a], P[b])), fontsize=7.5, color="0.3", rotation=rot,
                rotation_mode="anchor", ha="center", va="center", zorder=7,
                bbox=dict(boxstyle="round,pad=0.08", fc="white", ec="none", alpha=0.9))

    pad = 6 * s
    allx = xs + [x for x, _, _ in link_labels]; ally = ys + [y for _, y, _ in link_labels]
    ax.set_xlim(min(allx) - pad, max(allx) + pad)
    ax.set_ylim(min(ally) - pad - 2.5 * s, max(ally) + pad)
    if not isinstance(info, _NullAx):
        ax.set_title("Mecanismo", fontsize=13)
    ax.set_xlabel(f"x ({m.unit})"); ax.set_ylabel(f"y ({m.unit})")
    ax.grid(True, ls=":", lw=0.4, alpha=0.5)

    # --- panel de datos ---
    L = [f"DATOS DEL MECANISMO   (unidades: {m.unit})", "", "Puntos:"]
    for q in m.order:
        L.append(f"  {q:<5} ({fmt(P[q][0])}, {fmt(P[q][1])})" + (("  fijo" + (f" (apoyo {fmt(m.support_dir[q])}°)" if q in m.support_dir and abs(m.support_dir[q] - 270) > 1e-9 else ""))
                                                    if q in m.fixed else ""))
    L += ["", "Longitudes:"]
    for (a, b) in sorted(segs, key=lambda k: (m.order.index(k[0]), m.order.index(k[1]))):
        L.append(f"  {a}–{b} = {fmt(dist(P[a], P[b]))}")
    if angle_info:
        L += ["", "Ángulos de manivela (vs. horizontal):"]
        for piv, e, th in angle_info:
            L.append(f"  {piv}→{e} = {fmt(th)}°")
    if gears:
        L += ["", "Engranes:"]
        for n_, q, r in gears:
            L.append(f"  eslabón {n_}: centro {q}, r = {fmt(r)}  (Ø {fmt(2 * r)})")
    if m.extra_collars:
        L += ["", "Collarines adicionales:"]
        for c_ in m.extra_collars:
            L.append("  " + collar_text(c_))
    if m.sentidos:
        L += ["", "Trayectorias (sentidos):"]
        for p0, th in m.sentidos:
            L.append(f"  ángulo {fmt(th)}° por ({fmt(p0[0])}, {fmt(p0[1])})")
    L += ["", "Eslabones:"]
    for i, t in enumerate(m.link_types, 1):
        L.append(f"  {i}: {TYPE_NAME[t].split('  ')[0] if t else '(sin definir)'}")
    info.text(0, 1, "\n".join(L), va="top", ha="left", family="monospace", fontsize=8.2)

    # --- ayudas de vista previa (superpuestas) ---
    for xy, r, col in ov.get("circles", []):
        ax.add_patch(Circle(xy, r, fill=False, edgecolor=col, lw=1.3, ls=(0, (5, 3)), zorder=8))
    for p0, th, col in ov.get("lines", []):
        u = u_of(th)
        ax.plot([p0[0] - R * u[0], p0[0] + R * u[0]], [p0[1] - R * u[1], p0[1] + R * u[1]],
                color=col, lw=1.4, ls=(0, (6, 3)), zorder=8)
    for p1_, p2_ in ov.get("segs", []):
        ax.plot([p1_[0], p2_[0]], [p1_[1], p2_[1]], color=ACCENT, lw=3.4, alpha=0.55, zorder=8,
                solid_capstyle="round")
    for q in ov.get("refs", []):
        if q in P:
            ax.add_patch(Circle(P[q], 0.9 * s, fill=False, edgecolor=ACCENT, lw=2.4, zorder=9))
    for xy, lab, chosen in ov.get("cands", []):
        col = OKC if chosen else CAND
        ax.add_patch(Circle(xy, 0.55 * s, facecolor=col, edgecolor="white", lw=1.2, alpha=0.95, zorder=10))
        ax.text(xy[0] + 1.1 * s, xy[1] + 1.1 * s, lab, fontsize=10, color=col, fontweight="bold",
                zorder=11, bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=col, lw=1, alpha=0.95))
    if ov.get("new"):
        xy, nm = ov["new"]
        ax.add_patch(Circle(xy, 0.55 * s, facecolor=OKC, edgecolor="white", lw=1.2, zorder=10))
        ax.text(xy[0] + 1.1 * s, xy[1] + 1.1 * s, nm or "?", fontsize=11, color=OKC, fontweight="bold",
                zorder=11, bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=OKC, lw=1, alpha=0.95))
        for q in ov.get("from", []):
            if q in P:
                ax.plot([P[q][0], xy[0]], [P[q][1], xy[1]], color=OKC, lw=1.2, ls=":", zorder=8)


def draw_mechanism(m, path="mecanismo.png", show=True):
    import matplotlib
    import matplotlib.pyplot as plt
    from matplotlib.gridspec import GridSpec
    fig = plt.figure(figsize=(13, 7.5))
    gs = GridSpec(1, 2, width_ratios=[3.2, 1], figure=fig)
    ax = fig.add_subplot(gs[0]); info = fig.add_subplot(gs[1]); info.axis("off")
    render_mechanism(m, ax, info)
    fig.tight_layout()
    if path:
        fig.savefig(path, dpi=150)
        print(f"   ✓ Imagen guardada en: {path}")
    if show and matplotlib.get_backend().lower() not in ("agg", "pdf", "svg", "ps", "cairo", "template"):
        plt.show()
    plt.close(fig)


# ----------------------------------------------------------------------------
#  EJEMPLO DEL DOCUMENTO (6 eslabones: manivela 2, placa 3, corredera 4, barras 5 y 6)
# ----------------------------------------------------------------------------
def demo_mechanism():
    m = Mechanism()
    m.unit = "mm"; m.n_links = 6
    m.link_types = ["bancada", "manivela", "placa", "corredera", "barra", "barra"]
    m.add_point("O2", (0, 0), fixed=True)
    m.add_point("A", polar((0, 0), 135, 40))
    m.add_point("O6", (110, 0), fixed=True)
    yb = -38.1                                              # 1 1/2 in bajo la horizontal de O2
    ps = line_circle((0, yb), 0, m.points["A"], 150)
    m.add_point("B", max(ps))                               # intersección derecha
    cc = circle_circle(m.points["A"], 90, m.points["B"], 120)
    m.add_point("C", max(cc, key=lambda p: p[1]))
    dd = circle_circle(m.points["C"], 100, m.points["O6"], 90)
    m.add_point("D", max(dd, key=lambda p: p[1]))
    m.sentidos.append(((0, yb), 0))
    m.links = {1: {"type": "bancada"},
               2: {"type": "manivela", "pivot": "O2", "ends": ["A"]},
               3: {"type": "placa", "pts": ["A", "C", "B"]},
               4: {"type": "corredera", "pt": "B", "angle": 0.0},
               5: {"type": "barra", "pts": ["C", "D"]},
               6: {"type": "barra", "pts": ["D", "O6"]}}
    return m


# ----------------------------------------------------------------------------
#  ARCHIVOS DEL PROGRAMA: todos deben estar en la MISMA carpeta
# ----------------------------------------------------------------------------
MODULOS = ("mecanismos", "mecanismos_app", "cinematica", "movilidad", "barrido", "animacion", "verificacion",
           "reporte_pdf", "proyecto", "biblioteca", "centros", "pasos", "trenes", "trenes_app")


def archivos_faltantes(modulos=MODULOS):
    """Nombres (.py) de los archivos del programa que NO están junto a este. Lista vacía = todo en orden."""
    import importlib.util
    if getattr(sys, "frozen", False):          # .exe de PyInstaller: los módulos van dentro del ejecutable
        return []
    falta = []
    for nombre in modulos:
        try:
            if importlib.util.find_spec(nombre) is None:
                falta.append(nombre + ".py")
        except (ImportError, ValueError):
            falta.append(nombre + ".py")
    return falta


def aviso_archivos_faltantes(modulos=MODULOS):
    """Texto listo para mostrar si faltan archivos (o None si no falta ninguno)."""
    f = archivos_faltantes(modulos)
    if not f:
        return None
    return ("Faltan archivos del programa en la carpeta:\n   " + "\n   ".join(f) +
            "\n\nCopia TODOS los archivos .py de la versión nueva en la misma carpeta (reemplazando los anteriores), "
            "borra la carpeta __pycache__ y vuelve a abrir el programa.")


def main():
    if "--demo" in sys.argv:
        draw_mechanism(demo_mechanism(), "mecanismo_demo.png")
        return
    print("=" * 66)
    print("   DIBUJO DE MECANISMOS  –  asistente paso a paso (versión preliminar)")
    print("=" * 66)
    print("En cualquier pregunta escribe  <  para regresar a la anterior.\n")
    m = Mechanism()
    stages = [stage_units, stage_count, stage_types, stage_points, stage_attach]
    i = 0
    try:
        ruta = input("¿Abrir un proyecto guardado? Escribe la ruta del .json, o «ejemplos» para ver la biblioteca "
                     "(ENTER = empezar uno nuevo): ").strip()
    except EOFError:
        ruta = ""
    if ruta.lower() in ("ejemplos", "ejemplo", "e"):
        try:
            import biblioteca as BIB                # biblioteca.py, misma carpeta
            lst = BIB.lista()
            for k, (clave, nombre, desc) in enumerate(lst, 1):
                print(f"   {k}) {nombre}\n        {desc}")
            k = int(input("Número del ejemplo: ").strip())
            m, _an = BIB.cargar(lst[k - 1][0])
            m._analisis = _an
            print(f"   ✓ Ejemplo cargado: {lst[k - 1][1]}")
            i = len(stages)
        except (ValueError, IndexError, EOFError):
            print("   ✗ Opción no válida. Se empieza uno nuevo.")
            m = Mechanism()
        ruta = ""
    if ruta:
        try:
            import proyecto as PR                   # proyecto.py, misma carpeta
            m, _an, _app = PR.cargar(ruta.strip('"'))
            m._analisis = _an
            print(f"   ✓ Proyecto abierto: {PR.resumen(m)}")
            i = len(stages)
        except Exception as e:                       # noqa: BLE001
            print(f"   ✗ {e}\n   Se empieza uno nuevo.")
            m = Mechanism()
    while i < len(stages):
        try:
            stages[i](m)
            i += 1
            if i == len(stages):
                j = stage_finish(m)
                if j is not None:
                    i = j
        except Back:
            if i > 0:
                i -= 1
                print("\n↩ Regresando a la etapa anterior…")
            else:
                print("   (ya estás en la primera pregunta)")
    try:
        if yesno("\n¿Quieres mostrar la imagen del mecanismo?", default="s"):
            draw_mechanism(m, "mecanismo.png")
    except Back:
        pass
    try:
        if yesno("\n¿Quieres guardar este mecanismo como proyecto (.json) para abrirlo después?", default="n"):
            import proyecto as PR
            ruta = input("Nombre del archivo [proyecto.json]: ").strip() or "proyecto.json"
            try:
                print("   ✓ Proyecto guardado en: " + PR.guardar(m, ruta, getattr(m, "_analisis", None)))
            except PR.ProyectoError as e:
                print(f"   ✗ {e}")
    except Back:
        pass
    try:
        if yesno("\n¿Quieres analizar velocidades y aceleraciones de este mecanismo?", default="n"):
            import cinematica                       # módulo aparte: cinematica.py (misma carpeta)
            cinematica.run_console(m)
    except Back:
        pass
    print("Listo.")


if __name__ == "__main__":
    main()
