# -*- coding: utf-8 -*-
"""
pasos.py  –  MÉTODO GRÁFICO PASO A PASO (velocidades, aceleraciones y Coriolis)

En el salón el polígono final se llega resolviendo UNA ecuación vectorial a la vez, con su propio dibujo:
    V_B = V_A + V_B/A     (dibujo 1)      V_C = V_B + V_C/B  y  V_C = V_D + V_C/D   (dibujo 2) …
y al final se juntan todos los vectores en un solo polígono.  Este módulo hace eso con la solución que ya calculó
el programa (cinematica.resolver): decide el ORDEN en que conviene resolver los puntos y, para cada paso,
dibuja a la izquierda el mecanismo y a la derecha el pequeño polígono de ESE paso.

   · pasos(m, res)               → lista de pasos (qué punto se resuelve y con qué ecuaciones)
   · titulos(m, res, tipo)       → títulos para la lista desplegable ("tipo" = "v" velocidades, "a" aceleraciones)
   · fig_paso(m, res, k, tipo, fig)
                                  dibuja el paso k (0 … n−1); el último número es el polígono completo.

Los vectores NO se recalculan aquí: se toman de la solución numérica, y solo se comprueba que cada punto resuelto
cae sobre las rectas de sus ecuaciones (así el dibujo nunca contradice al resultado).
"""
import math

COL_V = "#d6336c"
COL_A = "#1c7ed6"
COLORES_EC = ["#1c7ed6", "#2b9348", "#7c3aed"]
GRIS = "#9aa3b2"


class PasosError(Exception):
    pass


def _u(v):
    n = math.hypot(v[0], v[1])
    return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)


def _perp(r):
    return (-r[1], r[0])


def _cruz(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _rot(w, r):                                   # ω k̂ × r
    return (-w * r[1], w * r[0])


def _suma(*vs):
    return (sum(v[0] for v in vs), sum(v[1] for v in vs))


# ----------------------------------------------------------------------------------------------------------
#  1. ORDEN DE LOS PASOS
# ----------------------------------------------------------------------------------------------------------
def pasos(m, res):
    """Lista de pasos.  Cada paso:  {"q": punto, "ecs": [ecuación, …], "nuevos_w": [(eslabón, p1, p2), …]}
       Ecuación = {"clase": "rigido"|"corredera"|"arco"|"collarin"|"dato", ...}."""
    mod = res["mod"]
    datos = res.get("datos", [])
    w_dato = {d["eslabon"] for d in datos if d.get("tipo") == "omega"}
    D = [q for q in mod.pts if q in m.fixed]
    out = []
    for d in datos:                                                    # velocidad dada de un punto
        if d.get("tipo") == "punto" and d["punto"] in mod.pidx and d["punto"] not in D:
            out.append({"q": d["punto"], "ecs": [{"clase": "dato"}], "nuevos_w": []})
            D.append(d["punto"])

    w_extra = set()                                                    # eslabones cuya ω salió de un paso de collarín

    pares_w = [(n, g) for _q, n, g in getattr(mod, "soldados", []) if g is not None] + \
        [tuple(p) for p in getattr(mod, "keyed", [])]                  # eslabones que giran juntos (soldados / unidos)

    def w_basica(n):
        return n in w_dato or n in w_extra or (n in mod.bodies and
                                              len([p for p in mod.bodies[n]["rigid"] if p in D]) >= 2)

    def w_conocida(n):
        if w_basica(n):
            return True
        return any((a == n and w_basica(b)) or (b == n and w_basica(a)) for a, b in pares_w)

    def n_en_D(n):
        return len([p for p in mod.bodies[n]["rigid"] if p in D])

    def dir_conocida(q):
        """Dirección de V_q si el punto está en una corredera o una guía circular, si no None."""
        for q_, ang, _n in mod.sliders:
            if q_ == q:
                a_ = math.radians(ang)
                return (math.cos(a_), math.sin(a_))
        for r in res.get("arcos", []):
            if r["q"] == q:
                return _perp(_u((m.points[q][0] - m.points[r["c"]][0], m.points[q][1] - m.points[r["c"]][1])))
        return None

    hechos = set()

    avanzo = True
    while avanzo:
        avanzo = False
        for Q in mod.pts:
            if Q in D:
                continue
            rig, otras = [], []
            for n in mod.bnums:
                pts = mod.bodies[n]["rigid"]
                if Q in pts:
                    for p in pts:
                        if p != Q and p in D:
                            rig.append({"clase": "rigido", "n": n, "P": p, "Q": Q, "w_conocida": w_conocida(n)})
                            break
            for q, ang, n in mod.sliders:
                if q == Q:
                    otras.append({"clase": "corredera", "n": n, "ang": ang})
            for r in res.get("arcos", []):
                if r["q"] == Q:
                    otras.append({"clase": "arco", "r": r})
            for r in res.get("rel", []):
                if r["q"] == Q and r.get("guia") in mod.bodies \
                        and w_conocida(r["guia"]) and n_en_D(r["guia"]) >= 1:
                    otras.append({"clase": "collarin", "r": r})
            for n in mod.bnums:                                        # centro instantáneo de un eslabón con 2 puntos guiados
                pts = mod.bodies[n]["rigid"]
                if Q not in pts or w_conocida(n):
                    continue
                guiados = [p for p in pts if p != Q and p not in D and dir_conocida(p) is not None]
                if Q in guiados or len(guiados) < 2:
                    continue
                p1, p2 = guiados[0], guiados[1]
                d1, d2 = dir_conocida(p1), dir_conocida(p2)
                I = _corte((m.points[p1], _perp(d1)), (m.points[p2], _perp(d2)))
                if I is not None and math.dist(I, m.points[Q]) > 1e-9:
                    otras.append({"clase": "centro_inst", "n": n, "p1": p1, "p2": p2, "I": I, "Q": Q})
            elegidas = None
            completas = [e for e in rig if e["w_conocida"]]
            if completas:
                elegidas = [completas[0]]
            else:
                cand = rig + otras
                for i in range(len(cand)):
                    for j in range(i + 1, len(cand)):
                        if abs(_cruz(_dir(m, res, cand[i], "v"), _dir(m, res, cand[j], "v"))) > 1e-6:
                            elegidas = [cand[i], cand[j]]
                            break
                    if elegidas:
                        break
            if not elegidas:
                continue
            antes = {n: n_en_D(n) for n in mod.bnums}
            D.append(Q)
            nuevos = []
            for n in mod.bnums:
                if antes[n] < 2 <= n_en_D(n) and n not in w_dato:
                    ps = [p for p in mod.bodies[n]["rigid"] if p in D]
                    nuevos.append((n, ps[0], ps[1]))
            out.append({"q": Q, "ecs": elegidas, "nuevos_w": nuevos})
            avanzo = True
        # collarín cuyo punto ya se conocía pero cuya GUÍA aún no tiene ω:  V_Q = V_Q'(guía) + V_rel
        for r in res.get("rel", []):
            g, Q = r.get("guia"), r["q"]
            if g not in mod.bodies or Q not in D or w_conocida(g):
                continue
            ps = [p for p in mod.bodies[g]["rigid"] if p in D]
            if not ps:
                continue
            out.append({"q": Q + "'", "virtual": r, "base_q": Q, "nuevos_w": [(g, ps[0], Q + "'")],
                        "ecs": [{"clase": "rigido_v", "n": g, "P": ps[0], "Q": Q, "w_conocida": False, "r": r},
                                {"clase": "collarin_v", "r": r}]})
            w_extra.add(g)
            avanzo = True
        # engranes en contacto: V_C = ω₁×r₁ (engrane conocido) y V_C = V_O₂ + ω₂×r₂ (se halla ω₂)
        for ms in res.get("meshes", []):
            clave = ("mesh", ms["n1"], ms["n2"])
            if clave in hechos or ms["c1"] not in D or ms["c2"] not in D:
                continue
            c1, c2, n1, n2 = ms["c1"], ms["c2"], ms["n1"], ms["n2"]
            if w_conocida(n1):
                i, j = 1, 2
            elif w_conocida(n2):
                i, j = 2, 1
            else:
                continue
            nk, no = (n1, n2) if i == 1 else (n2, n1)
            ck, co = (c1, c2) if i == 1 else (c2, c1)
            vk, vo = ("v1", "v2") if i == 1 else ("v2", "v1")
            ak, ao = ("a1", "a2") if i == 1 else ("a2", "a1")
            out.append({"q": f"C({nk})", "titulo": f"punto de contacto C como parte del engrane {nk}", "pos_xy": tuple(ms["C"]),
                        "vecs": {"v": tuple(ms[vk]), "a": tuple(ms[ak])}, "nuevos_w": [],
                        "ecs": [{"clase": "engrane1", "ms": ms, "i": i}]})
            out.append({"q": f"C({no})", "titulo": f"punto de contacto C como parte del engrane {no}", "pos_xy": tuple(ms["C"]),
                        "vecs": {"v": tuple(ms[vo]), "a": tuple(ms[ao])}, "nuevos_w": [(no, co, "C")],
                        "ecs": [{"clase": "engrane2", "ms": ms, "i": j, "i_known": i},
                                {"clase": "engrane2c", "ms": ms, "i": j, "i_known": i}]})
            hechos.add(clave)
            w_extra.add(no)
            avanzo = True
        # disco que rueda sin deslizar sobre una barra (o sobre la bancada): contacto F
        for ro in res.get("rodaduras", []):
            clave = ("rod", ro["n"])
            if clave in hechos or ro["E"] not in D:
                continue
            base = ro["base"]
            en_tierra = base not in mod.bodies
            ref = None if en_tierra else next((p for p in mod.bodies[base]["rigid"] if p in D), None)
            if not en_tierra and ref is None:
                continue
            n, nb_ = ro["n"], base
            ecs1 = [{"clase": "rodadura_tierra", "ro": ro}] if en_tierra else \
                [{"clase": "rodadura_barra", "ro": ro, "ref": ref}, {"clase": "rodadura_cond", "ro": ro}]
            out.append({"q": f"F({nb_})", "titulo": f"punto de contacto F como parte de la barra {nb_}", "pos_xy": tuple(ro["F"]),
                        "vecs": {"v": tuple(ro["vF6"]), "a": tuple(ro["aF6"])},
                        "nuevos_w": [] if en_tierra else [(nb_, ref, "F")], "ecs": ecs1})
            out.append({"q": f"F({n})", "titulo": f"punto de contacto F como parte del disco {n}", "pos_xy": tuple(ro["F"]),
                        "vecs": {"v": tuple(ro["vF5"]), "a": tuple(ro["aF5"])}, "nuevos_w": [(n, ro["E"], "F")],
                        "ecs": [{"clase": "rodadura_disco", "ro": ro}, {"clase": "rodadura_cond2", "ro": ro}]})
            hechos.add(clave)
            w_extra.add(n)
            if not en_tierra:
                w_extra.add(base)
            avanzo = True
    resto = [q for q in mod.pts if q not in D]
    if resto:
        out.append({"q": ",".join(resto), "ecs": [{"clase": "resto", "puntos": resto}], "nuevos_w": []})
    return out


def _corte(r1, r2):
    """Punto donde se cortan dos rectas (punto, dirección)."""
    (b1, d1), (b2, d2) = r1, r2
    den = _cruz(d1, d2)
    if abs(den) < 1e-9:
        return None
    t = _cruz((b2[0] - b1[0], b2[1] - b1[1]), d2) / den
    return (b1[0] + t * d1[0], b1[1] + t * d1[1])


def _dir(m, res, e, tipo):
    """Dirección (unitaria) de la incógnita de la ecuación e, o (0, 0) si todo es conocido."""
    g = _geom(m, res, e, tipo)
    return g["dir"] or (0.0, 0.0)


# ----------------------------------------------------------------------------------------------------------
#  2. GEOMETRÍA DE CADA ECUACIÓN (base + piezas conocidas + recta de la incógnita)
# ----------------------------------------------------------------------------------------------------------
def _geom(m, res, e, tipo):
    """Devuelve {"base": vector conocido de partida, "piezas": [(vector, etiqueta, color)], "dir": dirección de la
       incógnita o None, "ecuacion": texto, "incognita": texto}."""
    P, W, AL, v, a = m.points, res["w"], res["al"], res["v"], res["a"]
    es_v = tipo == "v"
    cl = e["clase"]
    if cl == "rigido":
        n, p, q = e["n"], e["P"], e["Q"]
        r = (P[q][0] - P[p][0], P[q][1] - P[p][1])
        w, al = W[n], AL[n]
        if es_v:
            base = tuple(v[p])
            ec = f"V_{q} = V_{p} + V_{q}/{p}"
            if e["w_conocida"]:
                return {"base": base, "piezas": [(_rot(w, r), f"V_{q}/{p} = ω{n}×r", None)], "dir": None, "ecuacion": ec,
                        "incognita": f"V_{q}/{p} = ω{n} × r_{q}/{p}  (ω{n} ya conocida: módulo y dirección)", "nombre_base": f"V_{p}"}
            return {"base": base, "piezas": [], "dir": _u(_perp(r)), "ecuacion": ec,
                    "incognita": f"V_{q}/{p}  ⊥ {p}{q}  (módulo desconocido)", "nombre_base": f"V_{p}",
                    "nombre_dir": f"dirección de V_{q}/{p}  (⊥ {p}{q})"}
        base = tuple(a[p])
        an = (-w * w * r[0], -w * w * r[1])
        ec = f"a_{q} = a_{p} + aⁿ_{q}/{p} + aᵗ_{q}/{p}"
        if e["w_conocida"]:
            return {"base": base, "piezas": [(an, f"aⁿ_{q}/{p}", "#e8590c"), (_rot(al, r), f"aᵗ_{q}/{p}", "#2b9348")],
                    "dir": None, "ecuacion": ec, "incognita": f"aⁿ = −ω{n}² r  y  aᵗ = α{n} × r  (α{n} ya conocida)",
                    "nombre_base": f"a_{p}"}
        return {"base": base, "piezas": [(an, f"aⁿ_{q}/{p} = −ω{n}² r", "#e8590c")], "dir": _u(_perp(r)),
                "ecuacion": ec, "incognita": f"aᵗ_{q}/{p}  ⊥ {p}{q}  (módulo desconocido)", "nombre_base": f"a_{p}",
                "nombre_dir": f"dirección de aᵗ_{q}/{p}  (⊥ {p}{q})"}
    if cl == "rigido_v":                                         # punto Q' de la guía coincidente con el collarín Q
        n, p, q = e["n"], e["P"], e["Q"]
        r = (P[q][0] - P[p][0], P[q][1] - P[p][1])
        qp = q + "'"
        if es_v:
            return {"base": tuple(v[p]), "piezas": [], "dir": _u(_perp(r)), "ecuacion": f"V_{qp} = V_{p} + V_{qp}/{p}",
                    "incognita": f"V_{qp}/{p}  ⊥ {p}{q}  ({qp} = punto de la guía que coincide con {q})",
                    "nombre_base": f"V_{p}", "nombre_dir": f"dirección de V_{qp}/{p}  (⊥ {p}{q})"}
        w = W[n]
        an = (-w * w * r[0], -w * w * r[1])
        return {"base": tuple(a[p]), "piezas": [(an, f"aⁿ_{qp}/{p}", "#e8590c")], "dir": _u(_perp(r)),
                "ecuacion": f"a_{qp} = a_{p} + aⁿ_{qp}/{p} + aᵗ_{qp}/{p}",
                "incognita": f"aᵗ_{qp}/{p}  ⊥ {p}{q}  (módulo desconocido)", "nombre_base": f"a_{p}",
                "nombre_dir": f"dirección de aᵗ_{qp}/{p}  (⊥ {p}{q})"}
    if cl == "collarin_v":
        r = e["r"]
        q = r["q"]
        qp = q + "'"
        if es_v:
            return {"base": tuple(v[q]), "piezas": [], "dir": tuple(r["u"]), "ecuacion": f"V_{q} = V_{qp} + V_{q}/{qp}",
                    "incognita": f"V_{q}/{qp}: a lo largo de la guía (V_{q} ya se conoce)", "nombre_base": f"V_{q}",
                    "nombre_dir": f"dirección de V_rel  (a lo largo de la guía)"}
        cor = tuple(r["cor_vec"])
        base = (a[q][0] - cor[0], a[q][1] - cor[1])
        return {"base": base, "piezas": [], "dir": tuple(r["u"]),
                "ecuacion": f"a_{q} = a_{qp} + a_Coriolis + a_rel",
                "incognita": f"a_rel a lo largo de la guía; a_{qp} = a_{q} − a_Coriolis − a_rel", "nombre_base": f"a_{q} − a_Cor",
                "nombre_dir": "dirección de a_rel  (a lo largo de la guía)"}
    if cl == "corredera":
        ang = math.radians(e["ang"])
        u = (math.cos(ang), math.sin(ang))
        return {"base": (0.0, 0.0), "piezas": [], "dir": u,
                "ecuacion": ("V" if es_v else "a") + f"_{e.get('q', '')}  paralela a la guía",
                "incognita": f"{'V' if es_v else 'a'} paralela a la guía de la corredera {e['n']} ({e['ang']:.1f}°)",
                "nombre_base": "o", "nombre_dir": f"guía de la corredera {e['n']}  ({e['ang']:.1f}°)"}
    if cl == "arco":
        r = e["r"]
        rad = (P[r["q"]][0] - P[r["c"]][0], P[r["q"]][1] - P[r["c"]][1])
        er = _u(rad)
        if es_v:
            return {"base": (0.0, 0.0), "piezas": [], "dir": _perp(er), "ecuacion": f"V_{r['q']} ⊥ radio {r['c']}{r['q']}",
                    "incognita": f"V tangente a la guía circular (centro {r['c']})", "nombre_base": "o",
                    "nombre_dir": f"tangente a la guía circular (⊥ {r['c']}{r['q']})"}
        vt2 = v[r["q"]][0] ** 2 + v[r["q"]][1] ** 2
        an = (-vt2 / r["R"] * er[0], -vt2 / r["R"] * er[1])
        return {"base": (0.0, 0.0), "piezas": [(an, "aⁿ = V²/R  (hacia el centro)", "#e8590c")], "dir": _perp(er),
                "ecuacion": f"a_{r['q']} = aⁿ + aᵗ", "incognita": "aᵗ tangente a la guía circular",
                "nombre_base": "o", "nombre_dir": f"aᵗ  (tangente, ⊥ {r['c']}{r['q']})"}
    if cl == "collarin":
        r = e["r"]
        q = r["q"]
        if es_v:
            return {"base": tuple(r["v_guia"]), "piezas": [], "dir": tuple(r["u"]),
                    "ecuacion": f"V_{q} = V_{q}(guía) + V_{q}/guía",
                    "incognita": "V_rel: a lo largo de la guía (módulo desconocido)", "nombre_base": f"V_{q}(guía)",
                    "nombre_dir": "dirección de V_rel  (a lo largo de la guía)"}
        return {"base": tuple(r["a_guia"]), "piezas": [(tuple(r["cor_vec"]), "a_Coriolis = 2ω×V_rel", "#7c3aed")],
                "dir": tuple(r["u"]), "ecuacion": f"a_{q} = a_{q}(guía) + a_Coriolis + a_rel",
                "incognita": "a_rel: a lo largo de la guía (módulo desconocido)", "nombre_base": f"a_{q}(guía)",
                "nombre_dir": "dirección de a_rel  (a lo largo de la guía)"}
    if cl == "dato":
        return {"base": (0.0, 0.0), "piezas": [], "dir": None, "ecuacion": "dato", "incognita": "dato del problema",
                "nombre_base": "o"}
    if cl == "centro_inst":                                      # V del punto ⊥ al radio desde el centro instantáneo
        if not es_v:
            return None
        n, I, q = e["n"], e["I"], e["Q"]
        return {"base": (0.0, 0.0), "piezas": [], "dir": _u(_perp((P[q][0] - I[0], P[q][1] - I[1]))),
                "ecuacion": f"V_{q} ⊥ I{n}{q}   (I{n} = centro instantáneo del eslabón {n})",
                "incognita": f"I{n} = cruce de las perpendiculares a V_{e['p1']} y V_{e['p2']}  →  V_{q} ⊥ (I{n} a {q})",
                "nombre_base": "o", "nombre_dir": f"dirección de V_{q}  (⊥ I{n}{q})"}
    if cl in ("engrane1", "engrane2", "engrane2c"):
        ms, i = e["ms"], e["i"]
        c, w, al = ms["c%d" % i], ms["w%d" % i], ms["al%d" % i]
        nn = ms["n%d" % i]
        C = ms["C"]
        r = (C[0] - P[c][0], C[1] - P[c][1])
        t = _u(ms["t"])
        nrm = _perp(t)
        if cl == "engrane1":
            if es_v:
                return {"base": tuple(v[c]), "piezas": [(_rot(w, r), f"V_C/{c} = ω{nn}×r", None)], "dir": None,
                        "ecuacion": f"V_C = V_{c} + ω{nn} × r_C/{c}",
                        "incognita": f"ω{nn} ya es conocida: módulo y dirección", "nombre_base": f"V_{c}"}
            an = (-w * w * r[0], -w * w * r[1])
            return {"base": tuple(a[c]), "piezas": [(an, f"aⁿ_C/{c}", "#e8590c"), (_rot(al, r), f"aᵗ_C/{c}", "#2b9348")],
                    "dir": None, "ecuacion": f"a_C = a_{c} + aⁿ_C/{c} + aᵗ_C/{c}",
                    "incognita": f"α{nn} ya es conocida", "nombre_base": f"a_{c}"}
        if cl == "engrane2c":
            if es_v:
                return {"base": (0.0, 0.0), "piezas": [], "dir": None, "ecuacion": "", "incognita": "",
                        "nombre_base": "o", "_omitir": True}
            ak = ms["a%d" % e["i_known"]]
            tc = ak[0] * t[0] + ak[1] * t[1]
            return {"base": (tc * t[0], tc * t[1]), "piezas": [], "dir": nrm,
                    "ecuacion": "las componentes TANGENCIALES de a_C son iguales en los dos engranes",
                    "incognita": "la normal no coincide (los dientes se separan/aprietan)", "nombre_base": "o",
                    "nombre_dir": "recta  a_C·t = constante  (⊥ a t)"}
        if es_v:                                                 # V_C del engrane conocido = V_C de este (sin deslizar)
            vc = ms["v%d" % e["i_known"]]
            return {"base": tuple(v[c]), "piezas": [((vc[0] - v[c][0], vc[1] - v[c][1]), f"V_C/{c} = ω{nn}×r", None)],
                    "dir": None, "ecuacion": f"V_C = V_{c} + ω{nn} × r_C/{c}",
                    "incognita": f"V_C es la misma (sin deslizar)  →  ω{nn} = (V_C/{c}) / r", "nombre_base": f"V_{c}"}
        an = (-w * w * r[0], -w * w * r[1])
        return {"base": tuple(a[c]), "piezas": [(an, f"aⁿ_C/{c} = −ω{nn}² r", "#e8590c")], "dir": t,
                "ecuacion": f"a_C = a_{c} + aⁿ_C/{c} + aᵗ_C/{c}", "incognita": f"aᵗ_C/{c} ⊥ r  (módulo desconocido)",
                "nombre_base": f"a_{c}", "nombre_dir": f"dirección de aᵗ_C/{c}  (tangente común)"}
    if cl in ("rodadura_tierra", "rodadura_barra", "rodadura_cond", "rodadura_disco", "rodadura_cond2"):
        ro = e["ro"]
        Fp, nv, tv = ro["F"], _u(ro["n_vec"]), _u(ro["t"])
        E = ro["E"]
        if cl == "rodadura_tierra":
            return {"base": (0.0, 0.0), "piezas": [], "dir": None,
                    "ecuacion": "V_F = 0 (el disco rueda sobre la bancada)", "incognita": "punto de contacto en reposo",
                    "nombre_base": "o"}
        if cl == "rodadura_barra":
            ref = e["ref"]
            r = (Fp[0] - P[ref][0], Fp[1] - P[ref][1])
            nb_ = ro["base"]
            if es_v:
                return {"base": tuple(v[ref]), "piezas": [], "dir": _u(_perp(r)),
                        "ecuacion": f"V_F = V_{ref} + V_F/{ref}   (F como punto de la barra {nb_})",
                        "incognita": f"V_F/{ref} ⊥ {ref}F  (módulo desconocido)", "nombre_base": f"V_{ref}",
                        "nombre_dir": f"dirección de V_F/{ref}  (⊥ {ref}F)"}
            w = res["w"][nb_]
            an = (-w * w * r[0], -w * w * r[1])
            return {"base": tuple(a[ref]), "piezas": [(an, f"aⁿ_F/{ref}", "#e8590c")], "dir": _u(_perp(r)),
                    "ecuacion": f"a_F = a_{ref} + aⁿ_F/{ref} + aᵗ_F/{ref}", "incognita": f"aᵗ_F/{ref} ⊥ {ref}F",
                    "nombre_base": f"a_{ref}", "nombre_dir": f"dirección de aᵗ_F/{ref}  (⊥ {ref}F)"}
        if cl == "rodadura_cond":
            if es_v:
                k_ = v[E][0] * nv[0] + v[E][1] * nv[1]
                return {"base": (k_ * nv[0], k_ * nv[1]), "piezas": [], "dir": tv,
                        "ecuacion": f"el centro {E} se mantiene a R de la barra:  V_F·n = V_{E}·n",
                        "incognita": "la componente normal de V_F es la de V_" + E + "  (recta ⊥ a n)",
                        "nombre_base": "o", "nombre_dir": "recta  V_F·n = V_E·n  (condición de rodadura)"}
            k_ = ro["aF6"][0] * nv[0] + ro["aF6"][1] * nv[1]
            return {"base": (k_ * nv[0], k_ * nv[1]), "piezas": [], "dir": tv,
                    "ecuacion": "condición de contacto (derivada de que el centro se mantiene a R de la barra)",
                    "incognita": "componente normal de a_F fijada por la rodadura", "nombre_base": "o",
                    "nombre_dir": "recta de la condición de rodadura"}
        r5 = (Fp[0] - P[E][0], Fp[1] - P[E][1])
        n5 = ro["n"]
        if cl == "rodadura_disco":
            if es_v:
                vF = ro["vF6"]
                return {"base": tuple(v[E]), "piezas": [((vF[0] - v[E][0], vF[1] - v[E][1]), f"V_F/{E} = ω{n5}×r", None)],
                        "dir": None, "ecuacion": f"V_F = V_{E} + ω{n5} × r_F/{E}",
                        "incognita": f"V_F es la misma que la de la barra (sin deslizar)  →  ω{n5}", "nombre_base": f"V_{E}"}
            w = ro["w5"]
            an = (-w * w * r5[0], -w * w * r5[1])
            return {"base": tuple(a[E]), "piezas": [(an, f"aⁿ_F/{E} = −ω{n5}² r", "#e8590c")], "dir": tv,
                    "ecuacion": f"a_F = a_{E} + aⁿ_F/{E} + aᵗ_F/{E}", "incognita": f"aᵗ_F/{E} ⊥ r  (módulo desconocido)",
                    "nombre_base": f"a_{E}", "nombre_dir": f"dirección de aᵗ_F/{E}  (tangente)"}
        if es_v:
            return {"base": (0.0, 0.0), "piezas": [], "dir": None, "ecuacion": "", "incognita": "", "nombre_base": "o",
                    "_omitir": True}
        aF = ro["aF6"]
        tc = aF[0] * tv[0] + aF[1] * tv[1]
        return {"base": (tc * tv[0], tc * tv[1]), "piezas": [], "dir": nv,
                "ecuacion": "las componentes TANGENCIALES de a_F son iguales (disco y barra)",
                "incognita": "la normal no coincide", "nombre_base": "o",
                "nombre_dir": "recta  a_F·t = constante  (⊥ a t)"}
    return {"base": (0.0, 0.0), "piezas": [], "dir": None, "ecuacion": "", "incognita": "", "nombre_base": "o"}


def titulos(m, res, tipo):
    pa = pasos(m, res)
    L = []
    for i, p in enumerate(pa, 1):
        sim = "V" if tipo == "v" else "a"
        if p["ecs"][0]["clase"] == "resto":
            L.append(f"{i}. Puntos restantes ({p['q']}): se resuelven a la vez")
        elif p.get("titulo"):
            L.append(f"{i}. Hallar {sim}_{p['q']}  ({p['titulo']})")
        elif p.get("virtual"):
            L.append(f"{i}. Hallar {sim}_{p['q']} (punto de la guía bajo el collarín {p['base_q']})")
        elif p["ecs"][0]["clase"] == "dato":
            L.append(f"{i}. Dato: {sim}_{p['q']}")
        else:
            L.append(f"{i}. Hallar {sim}_{p['q']}")
    L.append(f"{len(pa) + 1}. Polígono completo")
    return L


# ----------------------------------------------------------------------------------------------------------
#  3. DIBUJO DE UN PASO
# ----------------------------------------------------------------------------------------------------------
def _flecha(ax, a, b, col, lw=2.0, ls="-", z=8, ms=12):
    if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-12:
        return
    ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="-|>", color=col, lw=lw, ls=ls, mutation_scale=ms,
                                                    shrinkA=0, shrinkB=0), zorder=z)


def _intersecciones(g1, g2):
    """Punto donde se cortan las rectas  b1 + t d1  y  b2 + s d2  (todo conocido: devuelve None)."""
    (b1, d1), (b2, d2) = g1, g2
    den = _cruz(d1, d2)
    if abs(den) < 1e-12:
        return None
    t = _cruz((b2[0] - b1[0], b2[1] - b1[1]), d2) / den
    return (b1[0] + t * d1[0], b1[1] + t * d1[1])


def fig_paso(m, res, k, tipo, fig):
    """Dibuja el paso k.  k = n_pasos  →  polígono completo."""
    import cinematica as K
    pa = pasos(m, res)
    fig.clear()
    if k >= len(pa):
        return K.fig_poligono(m, res, tipo, fig)
    paso = pa[k]
    mod = res["mod"]
    es_v = tipo == "v"
    data = res["v"] if es_v else res["a"]
    col = COL_V if es_v else COL_A
    sim = "V" if es_v else "a"
    unid = f"{m.unit}/s" if es_v else f"{m.unit}/s²"
    ecs = paso["ecs"]
    ax_m = fig.add_axes([0.04, 0.27, 0.43, 0.64])
    ax_p = fig.add_axes([0.54, 0.27, 0.43, 0.64])
    Q = paso["q"]

    # ---------------- caso especial: puntos restantes (engranes, levas, rodaduras…)
    if ecs[0]["clase"] in ("resto", "dato"):
        _panel_mecanismo(ax_m, m, res, paso, k, pa, tipo, [])
        _panel_poligono_simple(ax_p, m, res, paso, k, pa, tipo)
        if ecs[0]["clase"] == "resto":
            txt = (f"Paso {k + 1}.  Los puntos {Q} dependen de contactos (engranes, levas o rodaduras) o de varias "
                   "ecuaciones acopladas:\nse resuelven a la vez (sistema lineal). Su vector aparece en el polígono "
                   "completo del último paso.")
        else:
            txt = f"Paso {k + 1}.  {sim}_{Q} es un DATO del problema; se dibuja desde el polo o."
        fig.text(0.04, 0.03, txt, fontsize=10, va="bottom", ha="left", color="0.15")
        return fig

    # ---------------- ecuaciones de este paso
    geoms = []
    for i, e in enumerate(ecs):
        e = dict(e)
        e["q"] = Q
        geoms.append((e, _geom(m, res, e, tipo)))
    if any(g is None for _e, g in geoms):                            # paso que solo existe en velocidades
        _panel_mecanismo(ax_m, m, res, paso, k, pa, tipo, [])
        _panel_poligono_simple(ax_p, m, res, paso, k, pa, tipo)
        fig.text(0.04, 0.03, f"Paso {k + 1}.  Hallar {sim}_{Q}.  En aceleraciones este punto no se obtiene con una sola "
                 "intersección (hay que usar el método del punto auxiliar o\nel centro de aceleraciones); se muestra su "
                 "resultado. En velocidades sí es un paso gráfico (centro instantáneo).", fontsize=10, va="bottom",
                 ha="left", color="0.15")
        return fig
    geoms = [(e, g) for e, g in geoms if not g.get("_omitir")]
    vQ = _vec_paso(res, paso, tipo)
    _panel_mecanismo(ax_m, m, res, paso, k, pa, tipo, geoms)

    # ---------------- polígono de este paso (a la derecha)
    ax = ax_p
    ax.set_aspect("equal")
    ax.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax.axhline(0, color="0.8", lw=0.6)
    ax.axvline(0, color="0.8", lw=0.6)
    ax.plot([0], [0], "o", color="black", ms=6, zorder=6)
    ax.text(0, 0, " o", fontsize=11, va="top", ha="left", zorder=7)
    xs, ys = [0.0, vQ[0]], [0.0, vQ[1]]
    for q, t, _pos in _previos(m, res, pa, k, tipo):                    # lo que ya se conocía, en gris tenue
        if math.hypot(*t) < 1e-12:
            continue
        _flecha(ax, (0, 0), t, "0.75", 1.2, z=2)
        ax.plot([t[0]], [t[1]], "o", color="0.6", ms=3, zorder=3)
        ax.text(t[0], t[1], " " + q.lower(), fontsize=9, color="0.5", zorder=3)
        xs.append(t[0]); ys.append(t[1])
    for i, (e, g) in enumerate(geoms):
        c = COLORES_EC[i % len(COLORES_EC)]
        b = g["base"]
        xs.append(b[0]); ys.append(b[1])
        if math.hypot(*b) > 1e-12:
            _flecha(ax, (0, 0), b, c, 1.8, z=5)
            ax.text(b[0] / 2, b[1] / 2, "  " + g["nombre_base"], fontsize=9, color=c, zorder=7,
                    bbox=dict(boxstyle="round,pad=0.05", fc="white", ec="none", alpha=0.85))
        cur = b
        for vec, et, cc in g["piezas"]:
            nxt = (cur[0] + vec[0], cur[1] + vec[1])
            _flecha(ax, cur, nxt, cc or c, 1.8, z=5)
            ax.text((cur[0] + nxt[0]) / 2, (cur[1] + nxt[1]) / 2, "  " + et, fontsize=8.5, color=cc or c, zorder=7,
                    bbox=dict(boxstyle="round,pad=0.05", fc="white", ec="none", alpha=0.85))
            cur = nxt
            xs.append(cur[0]); ys.append(cur[1])
        g["_fin"] = cur
    # la recta de la incógnita (discontinua), desde el final de lo conocido, y el resultado
    for i, (e, g) in enumerate(geoms):
        c = COLORES_EC[i % len(COLORES_EC)]
        if g["dir"] is not None:
            ax.axline(g["_fin"], (g["_fin"][0] + g["dir"][0], g["_fin"][1] + g["dir"][1]), color=c, lw=1.3, ls="--",
                      zorder=3)
            # etiqueta de la recta cerca del resultado
            tx = vQ[0] + 0.0
            ty = vQ[1] + 0.0
            d_ = math.hypot(vQ[0] - g["_fin"][0], vQ[1] - g["_fin"][1])
            # vector relativo (de lo conocido al resultado), con su nombre
            _flecha(ax, g["_fin"], vQ, c, 2.2, z=6)
            ax.text((g["_fin"][0] + vQ[0]) / 2, (g["_fin"][1] + vQ[1]) / 2, "  " + g.get("nombre_dir", ""), fontsize=8.5,
                    color=c, zorder=7, bbox=dict(boxstyle="round,pad=0.05", fc="white", ec="none", alpha=0.85))
        elif i == 0 and g["piezas"]:
            pass
    _flecha(ax, (0, 0), vQ, col, 3.0, z=9)
    ax.plot([vQ[0]], [vQ[1]], "o", color=col, ms=6, zorder=10)
    ax.text(vQ[0], vQ[1], f"  {Q.lower()}", fontsize=14, fontweight="bold", color=col, zorder=11)
    w = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    ax.set_xlim(min(xs) - 0.2 * w, max(xs) + 0.3 * w)
    ax.set_ylim(min(ys) - 0.2 * w, max(ys) + 0.2 * w)
    ax.set_xlabel(f"x ({unid})", fontsize=9)
    ax.set_ylabel(f"y ({unid})", fontsize=9)
    nom = "velocidades" if es_v else "aceleraciones"
    ax.set_title(f"Plano de {nom}: aquí se cruza la solución de {sim}_{Q}", fontsize=10.5)

    # ---------------- texto al pie: ecuaciones con sus números
    L = [f"Paso {k + 1} de {len(pa)}  –  hallar {sim}_{Q}"]
    for i, (e, g) in enumerate(geoms):
        L.append(f"  Ec. {i + 1}:  {g['ecuacion']}      ({g['incognita']})")
    L.append(f"  Resultado:  {sim}_{Q} = ({_f(vQ[0])}, {_f(vQ[1])}) {unid}   →   |{sim}_{Q}| = {_f(math.hypot(*vQ))} {unid}"
             f"  ∠ {_f(math.degrees(math.atan2(vQ[1], vQ[0])) % 360)}°")
    for n, p1, p2 in paso["nuevos_w"]:
        if es_v:
            L.append(f"  Con {p1} y {p2} conocidos:  ω{n} = V_{p2}/{p1} / |{p1}{p2}| = {_f(res['w'][n])} rad/s  "
                     f"({'antihorario' if res['w'][n] > 0 else 'horario'})")
        else:
            L.append(f"  Con {p1} y {p2} conocidos:  α{n} = aᵗ_{p2}/{p1} / |{p1}{p2}| = {_f(res['al'][n])} rad/s²  "
                     f"({'antihorario' if res['al'][n] > 0 else 'horario'})")
    fig.text(0.04, 0.03, "\n".join(L), fontsize=9.5, va="bottom", ha="left", color="0.15", family="monospace")
    return fig


def _pos_paso(m, paso):
    """Coordenadas del punto del mecanismo donde se dibuja el vector del paso."""
    if "pos_xy" in paso:
        return tuple(paso["pos_xy"])
    return tuple(m.points[paso.get("base_q", paso["q"])])


def _vec_paso(res, paso, tipo):
    if "vecs" in paso:
        return tuple(paso["vecs"][tipo])
    r = paso.get("virtual")
    if r is not None:
        return tuple(r["v_guia"] if tipo == "v" else r["a_guia"])
    return tuple((res["v"] if tipo == "v" else res["a"])[paso["q"]])


def _previos(m, res, pa, k, tipo):
    """[(etiqueta, vector, coordenadas del punto)] de los pasos anteriores a k."""
    out = []
    for p in pa[:k]:
        if p["ecs"][0]["clase"] == "resto":
            continue
        out.append((p["q"], _vec_paso(res, p, tipo), _pos_paso(m, p)))
    return out


def _f(x):
    s = f"{x:.4g}"
    return s


def _panel_poligono_simple(ax, m, res, paso, k, pa, tipo):
    es_v = tipo == "v"
    data = res["v"] if es_v else res["a"]
    ax.set_aspect("equal")
    ax.grid(True, ls=":", lw=0.4, alpha=0.6)
    ax.plot([0], [0], "o", color="black", ms=6)
    ax.text(0, 0, " o", fontsize=11, va="top")
    xs, ys = [0.0], [0.0]
    for p in pa[:k + 1]:
        if p["ecs"][0]["clase"] == "resto":
            continue
        t = _vec_paso(res, p, tipo)
        if math.hypot(*t) > 1e-12:
            _flecha(ax, (0, 0), t, COL_V if es_v else COL_A, 2.0)
            ax.text(t[0], t[1], " " + str(p["q"]).lower(), fontsize=12, fontweight="bold")
            xs.append(t[0]); ys.append(t[1])
    w = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    ax.set_xlim(min(xs) - 0.2 * w, max(xs) + 0.3 * w)
    ax.set_ylim(min(ys) - 0.2 * w, max(ys) + 0.2 * w)
    ax.set_title("Plano de " + ("velocidades" if es_v else "aceleraciones"), fontsize=10.5)


def _panel_mecanismo(ax, m, res, paso, k, pa, tipo, geoms):
    """Mecanismo en gris; el eslabón de cada ecuación resaltado; los vectores ya conocidos y el nuevo."""
    import matplotlib.patches as mpatches
    mod = res["mod"]
    P = m.points
    es_v = tipo == "v"
    data = res["v"] if es_v else res["a"]
    col = COL_V if es_v else COL_A
    ax.set_aspect("equal")
    ax.axis("off")
    xs = [P[q][0] for q in mod.pts]
    ys = [P[q][1] for q in mod.pts]
    for d_ in m.links.values():                                      # los círculos de engranes y discos también cuentan
        if d_.get("type") in ("engrane", "disco") and d_.get("center") in P:
            xs += [P[d_["center"]][0] - d_["r"], P[d_["center"]][0] + d_["r"]]
            ys += [P[d_["center"]][1] - d_["r"], P[d_["center"]][1] + d_["r"]]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    destacar = {}
    for i, (e, g) in enumerate(geoms):
        if e["clase"] in ("rigido", "rigido_v"):
            destacar[e["n"]] = COLORES_EC[i % len(COLORES_EC)]
        elif e["clase"] == "collarin":
            destacar[e["r"].get("guia")] = COLORES_EC[i % len(COLORES_EC)]
        elif e["clase"] == "centro_inst":
            destacar[e["n"]] = COLORES_EC[i % len(COLORES_EC)]
        elif e["clase"] in ("engrane1", "engrane2", "engrane2c"):
            destacar[e["ms"]["n%d" % e["i"]]] = COLORES_EC[i % len(COLORES_EC)]
        elif e["clase"] == "rodadura_barra":
            destacar[e["ro"]["base"]] = COLORES_EC[i % len(COLORES_EC)]
        elif e["clase"] == "rodadura_disco":
            destacar[e["ro"]["n"]] = COLORES_EC[i % len(COLORES_EC)]
    for n_, d_ in m.links.items():                                   # engranes y discos: se dibujan como círculos
        if d_.get("type") in ("engrane", "disco") and d_.get("center") in P:
            c_ = destacar.get(n_, "#c3c9d4")
            ax.add_patch(mpatches.Circle(P[d_["center"]], d_["r"], fc=c_, alpha=0.18 if n_ in destacar else 0.08,
                                         ec=c_, lw=3.0 if n_ in destacar else 1.6, zorder=2))
            ax.text(P[d_["center"]][0], P[d_["center"]][1], f"{n_}", fontsize=9, color=c_ if n_ in destacar else "0.55",
                    ha="center", va="center", bbox=dict(boxstyle="circle,pad=0.15", fc="white", ec=c_, lw=0.8), zorder=4)
    for n in mod.bnums:
        pts = [q for q in mod.bodies[n]["rigid"] if q in P]
        if len(pts) < 2:
            continue
        c = destacar.get(n, "#c3c9d4")
        lw = 4.0 if n in destacar else 2.2
        xy = [P[q] for q in pts]
        if m.links.get(n, {}).get("type") == "barra_acodada":
            pass
        if len(pts) >= 3 and m.links.get(n, {}).get("type") == "placa":
            ax.add_patch(mpatches.Polygon(xy, closed=True, fc=c, alpha=0.18 if n in destacar else 0.10, ec=c, lw=lw,
                                          zorder=2))
        else:
            ax.plot([p[0] for p in xy], [p[1] for p in xy], color=c, lw=lw, solid_capstyle="round", zorder=2)
        cx = sum(p[0] for p in xy) / len(xy)
        cy = sum(p[1] for p in xy) / len(xy)
        ax.text(cx, cy, f"{n}", fontsize=9, color=c if n in destacar else "0.55", ha="center", va="center",
                bbox=dict(boxstyle="circle,pad=0.15", fc="white", ec=c, lw=0.8), zorder=4)
    for q, ang, n in mod.sliders:                                    # guía de la corredera
        if q in P:
            a_ = math.radians(ang)
            L_ = 0.25 * span
            ax.plot([P[q][0] - L_ * math.cos(a_), P[q][0] + L_ * math.cos(a_)],
                    [P[q][1] - L_ * math.sin(a_), P[q][1] + L_ * math.sin(a_)], color="#adb5bd", lw=1.2, ls="-.", zorder=1)
    for q in mod.pts:
        fijo = q in m.fixed
        ax.plot([P[q][0]], [P[q][1]], marker="^" if fijo else "o", color="black" if fijo else "white",
                mec="black", ms=8 if fijo else 6, zorder=6)
        ax.text(P[q][0], P[q][1], " " + q, fontsize=11, fontweight="bold", zorder=7, va="bottom")
    # vectores: ya conocidos (tenues) y el nuevo (resaltado)
    vmax = max([math.hypot(*data[q]) for q in mod.pts] + [1e-9])
    esc_extra = None
    esc = 0.22 * span / vmax
    for q, t, pos in _previos(m, res, pa, k, tipo):
        if math.hypot(*t) > 1e-12:
            _flecha(ax, pos, (pos[0] + esc * t[0], pos[1] + esc * t[1]), "#f3a8c3" if es_v else "#a5c8ee", 1.5, z=5)
    pos = _pos_paso(m, paso) if paso["ecs"][0]["clase"] != "resto" else None
    if pos is not None:
        if "pos_xy" in paso:                                        # punto de contacto (no es un punto dibujado)
            ax.plot([pos[0]], [pos[1]], "s", color="#0b7285", ms=7, zorder=8)
            ax.text(pos[0], pos[1], " " + str(paso["q"]).split("(")[0], fontsize=11, fontweight="bold", color="#0b7285",
                    zorder=8, va="top")
        t = _vec_paso(res, paso, tipo)
        _flecha(ax, pos, (pos[0] + esc * t[0], pos[1] + esc * t[1]), col, 3.0, z=9)
        for i, (e, g) in enumerate(geoms):                          # dirección de cada incógnita, sobre el punto
            if g is not None and g["dir"] is not None and not g.get("_omitir"):
                d = g["dir"]
                c = COLORES_EC[i % len(COLORES_EC)]
                L_ = 0.2 * span
                ax.plot([pos[0] - L_ * d[0], pos[0] + L_ * d[0]], [pos[1] - L_ * d[1], pos[1] + L_ * d[1]],
                        color=c, lw=1.3, ls="--", zorder=3)
    ax.set_xlim(min(xs) - 0.2 * span, max(xs) + 0.25 * span)
    ax.set_ylim(min(ys) - 0.2 * span, max(ys) + 0.25 * span)
    ax.set_title("Mecanismo: eslabones de este paso resaltados", fontsize=10.5)
