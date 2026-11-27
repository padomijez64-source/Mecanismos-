#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ANÁLISIS DE MOVILIDAD de mecanismos planos  (complemento de mecanismos.py / cinematica.py)

Contenido (lo que se ve en los capítulos de "movilidad" de los libros de cinemática):

  * Eslabones y su clase: binario, ternario, cuaternario... (según cuántos pares tiene cada uno).
  * Pares cinemáticos:  pasadores y correderas = pares completos J1 (quitan 2 grados de libertad);
                        contacto de engranes, contacto leva–seguidor y collarín "no eslabón" (pasador en ranura) = semipares J2 (quitan 1).
  * Criterio de Grübler–Kutzbach para mecanismos planos:   M = 3 (n − 1) − 2 J1 − J2
  * Comparación con los grados de libertad que realmente tiene la posición dibujada (rango numérico),
    para detectar posiciones singulares, restricciones redundantes o errores de armado.
  * Cuatro barras articulado: criterio de Grashof (tipo de mecanismo) y ángulos de transmisión.
  * Manivela–corredera: ¿la manivela da vueltas completas?

Cómo se cuentan los pares (partiendo de cómo se arma el mecanismo en el programa):
  - Un punto compartido por k eslabones es un pasador "múltiple" = (k − 1) pasadores.
  - Una corredera es un eslabón que forma un pasador con la barra que lleva su punto y desliza sobre la bancada
    (par prismático, J1). Un collarín que sí es eslabón desliza sobre su guía (J1) y se articula con lo demás.
  - Un collarín adicional (no es eslabón) es un pasador en ranura: semipar J2.
  - Engranes que engranan: semipar J2.  Engranes unidos en el mismo eje, o un eslabón soldado a un collarín,
    forman un solo cuerpo rígido (se cuentan como un solo eslabón).

Uso:  import movilidad as MV;  an = MV.analizar(m);  print(MV.reporte(m, an))
"""
import math

import mecanismos as M

TOL = 1e-6


def _clase(nodos):
    return {0: "aislado", 1: "monario", 2: "binario", 3: "ternario", 4: "cuaternario"}.get(
        nodos, f"de {nodos} nodos")


def _tipo(m, n):
    d = m.links.get(n)
    return M.TYPE_NAME[d["type"]].split("  ")[0] if d else "—"


def analizar(m, mod=None, dof=None):
    """Devuelve un dict con la movilidad (M), los pares, los eslabones y notas. Nunca modifica el mecanismo."""
    import cinematica as K
    mod = mod or K.build(m)
    if dof is None:
        dof = K.grados_libertad(m, mod)

    ids = set(range(1, (m.n_links or 0) + 1)) | set(m.links)
    ground = next((n for n in sorted(ids) if (m.links.get(n) or {}).get("type") == "bancada"), min(ids) if ids else 1)

    # ---- eslabones que forman UN solo cuerpo rígido ----
    padre = {n: n for n in ids}

    def raiz(n):
        while padre[n] != n:
            padre[n] = padre[padre[n]]
            n = padre[n]
        return n

    def unir(a, b):
        if a in padre and b in padre:
            ra, rb = raiz(a), raiz(b)
            if ra != rb:
                padre[max(ra, rb)] = min(ra, rb)
    soldaduras = []                                    # explicación de cada unión rígida
    for n1, n2 in mod.keyed:
        unir(n1, n2)
        soldaduras.append(f"Engranes {n1} y {n2}: mismo eje y unidos → un solo cuerpo rígido.")
    bloque_en = {}                                     # punto -> eslabones "bloque" (collarín que es eslabón)
    for q, a, b, n, g in mod.collars:
        if n is not None:
            bloque_en.setdefault(q, []).append(n)
    weld_pts = set()
    for q, n, g in mod.soldados:
        for blq in bloque_en.get(q, []):
            unir(blq, n)
        weld_pts.add(q)
        soldaduras.append(f"Eslabón {n} soldado al collarín en {q}: el bloque y el eslabón son un solo cuerpo rígido.")
    soldaduras = list(dict.fromkeys(soldaduras))

    # ---- levas: el rodillo gira libre (grado de libertad ocioso): se cuenta junto con su seguidor ----
    for lv in mod.levas:
        seg = lv.get("seguidor")
        if seg is None:
            seg = next((n for q_, _a, n in mod.sliders if q_ == lv["B"]), None)
        lv["seg_ef"] = seg
        if seg is not None and lv["roller"] in padre and seg in padre:
            unir(lv["roller"], seg)
            soldaduras.append(f"Rodillo {lv['roller']} en {lv['B']}: gira libre sobre su centro (grado de libertad "
                              f"ocioso, no cambia el movimiento): se cuenta junto con el seguidor {seg}.")

    # ---- eslabones que llegan a cada punto ----
    inc = {}

    def llega(q, n):
        inc.setdefault(q, set()).add(raiz(n))
    for q in m.fixed:
        if q in m.points:
            llega(q, ground)
    for n, bd in mod.bodies.items():
        for q in bd["rigid"]:
            llega(q, n)
    for q, _ang, n in mod.sliders:
        llega(q, n)
    for q, a, b, n, g in mod.collars:
        if n is not None:
            llega(q, n)
    for q, _c, _R, n in mod.arcos:
        llega(q, n)

    joints = []                                        # dicts: tipo, clase, links(lista), punto, texto
    for q in mod.pts:
        ls = sorted(inc.get(q, ()))
        for k in range(len(ls) - 1):
            joints.append({"tipo": "Pasador (R)", "clase": 1, "links": [ls[k], ls[k + 1]], "punto": q})
    for q, ang, n in mod.sliders:
        joints.append({"tipo": "Corredera (P)", "clase": 1, "links": sorted({raiz(n), raiz(ground)}), "punto": q})
    extra_soldado = {q for q, _n, _g in mod.soldados}
    for q, a, b, n, g in mod.collars:
        guia = raiz(ground) if g is None else raiz(g)
        if n is not None:
            joints.append({"tipo": "Collarín sobre su guía (P)", "clase": 1,
                           "links": sorted({raiz(n), guia}), "punto": q})
        elif q in extra_soldado:
            otros = [raiz(k) for k in mod.bodies if q in mod.bodies[k]["rigid"]]
            joints.append({"tipo": "Collarín soldado (P)", "clase": 1,
                           "links": sorted(set(otros[:1]) | {guia}), "punto": q})
        else:
            otros = sorted({raiz(k) for k in mod.bodies if q in mod.bodies[k]["rigid"]})
            joints.append({"tipo": "Pasador en ranura (collarín no eslabón)", "clase": 2,
                           "links": sorted(set(otros[:1]) | {guia}), "punto": q})
    for q, _c, _R, n in mod.arcos:
        joints.append({"tipo": "Guía circular (par prismático)", "clase": 1,
                       "links": sorted({raiz(n), raiz(ground)}), "punto": q})
    for lv in mod.levas:
        if lv.get("seg_ef") is not None:
            joints.append({"tipo": "Leva–seguidor (contacto)", "clase": 2,
                           "links": sorted({raiz(lv["n"]), raiz(lv["seg_ef"])}), "punto": lv["B"]})
    for ro in mod.rodaduras:
        base = ground if ro["base"] is None else ro["base"]
        joints.append({"tipo": "Rodadura sin deslizar (par de rodadura)", "clase": 1,
                       "links": sorted({raiz(ro["n"]), raiz(base)}), "punto": None})
    for ms in mod.meshes:
        joints.append({"tipo": f"Engrane {ms['kind']} (contacto)", "clase": 2,
                       "links": sorted({raiz(ms["n1"]), raiz(ms["n2"])}), "punto": None})

    n_ef = len({raiz(n) for n in ids})
    J1 = sum(1 for j in joints if j["clase"] == 1)
    J2 = sum(1 for j in joints if j["clase"] == 2)
    Mg = 3 * (n_ef - 1) - 2 * J1 - J2

    # ---- eslabones: nodos y clase ----
    nodos = {}
    for j in joints:
        for n in set(j["links"]):
            nodos[n] = nodos.get(n, 0) + 1
    eslabones = []
    for r in sorted({raiz(n) for n in ids}):
        grupo = sorted(n for n in ids if raiz(n) == r)
        eslabones.append({"n": r, "grupo": grupo, "nodos": nodos.get(r, 0), "clase": _clase(nodos.get(r, 0)),
                          "tipo": " + ".join(_tipo(m, n) for n in grupo)})

    notas = []
    for e in eslabones:
        if e["nodos"] == 0 and e["n"] != raiz(ground):
            notas.append(f"El eslabón {e['n']} ({e['tipo']}) no está conectado a nada: el programa lo cuenta como "
                         "un eslabón más con 3 grados de libertad. Revisa que sus puntos estén en otros eslabones.")
        elif e["nodos"] == 1 and e["n"] != raiz(ground):
            notas.append(f"El eslabón {e['n']} ({e['tipo']}) solo tiene una unión: no restringe nada (extremo libre).")
    if Mg > dof:
        notas.append(f"La fórmula da M = {Mg} pero la posición dibujada solo deja {dof} grado(s) de libertad: "
                     "hay restricciones redundantes (p. ej. eslabones paralelos de igual longitud, mecanismos de "
                     "geometría especial) o un par contado de más.")
    elif Mg < dof:
        notas.append(f"La fórmula da M = {Mg} pero en la posición dibujada hay {dof} grado(s) de libertad: "
                     + ("es una POSICIÓN SINGULAR (punto muerto: eslabones alineados) donde el mecanismo gana "
                        "movilidad instantánea." if Mg >= 1 else
                        "el mecanismo tiene una geometría especial que lo deja moverse aunque la fórmula dice "
                        "que es una estructura."))
    if Mg <= 0:
        notas.append("M ≤ 0: con estas uniones el conjunto es una ESTRUCTURA (no se mueve)"
                     + (" y es hiperestática." if Mg < 0 else "."))
    gi = getattr(mod, "gear_info", None) or {}
    for n1, n2 in gi.get("coaxiales", []):
        if not any(sorted(pr) == sorted((n1, n2)) for pr in mod.keyed):
            notas.append(f"Los engranes {n1} y {n2} comparten centro y se tratan como INDEPENDIENTES (cada uno gira "
                         "libre sobre el mismo eje). Si van unidos (tren compuesto), márcalos como unidos.")
    for n1, n2, d, ref in gi.get("cercanos", []):
        notas.append(f"Los engranes {n1} y {n2} están casi tangentes (centros a {M.fmt(d)}, tangencia exacta a "
                     f"{M.fmt(ref)}) pero NO se consideran engranados. Corrige la distancia entre centros.")

    an = {"M": Mg, "n": n_ef, "J1": J1, "J2": J2, "dof": dof, "joints": joints, "eslabones": eslabones,
          "ground": ground, "soldaduras": soldaduras, "notas": notas,
          "ec": f"M = 3 (n − 1) − 2 J1 − J2 = 3 ({n_ef} − 1) − 2 ({J1}) − {J2} = {Mg}"}
    try:
        an["tipo"] = _tipo_mecanismo(m, mod, an, raiz, inc)
    except Exception:                                     # el tipo es un extra: no debe tumbar el análisis
        an["tipo"] = None
    return an


# ----------------------------------------------------------------------------
#  Cuatro barras / manivela-corredera
# ----------------------------------------------------------------------------
def _tipo_mecanismo(m, mod, an, raiz, inc):
    P = m.points
    if an["n"] != 4 or an["J1"] != 4 or an["J2"] != 0:
        return None
    joints = an["joints"]
    g = raiz(an["ground"])
    pas = [j for j in joints if j["tipo"].startswith("Pasador")]
    pri = [j for j in joints if j["tipo"].startswith("Corredera")]
    if len(pas) == 4 and not pri:                       # cuatro barras articulado
        ady = {}
        for j in pas:
            if len(inc.get(j["punto"], ())) != 2:
                return None
            a, b = j["links"]
            ady.setdefault(a, []).append((b, j["punto"]))
            ady.setdefault(b, []).append((a, j["punto"]))
        if len(ady) != 4 or any(len(v) != 2 for v in ady.values()) or g not in ady:
            return None
        long = {}
        for n, ((_, p1), (_, p2)) in ady.items():
            long[n] = M.dist(P[p1], P[p2])
        if min(long.values()) < 1e-9:
            return None
        orden = sorted(long.values())
        s, l_, p_, q_ = orden[0], orden[3], orden[1], orden[2]
        lado = [n for n in ady if n != g and n not in [x for x, _ in ady[g]]]
        acople = lado[0] if lado else None
        cortos = [n for n, v in long.items() if abs(v - s) < 1e-9 * max(1, s)]
        corto = cortos[0]
        if abs((s + l_) - (p_ + q_)) <= 1e-6 * (s + l_ + p_ + q_):
            grashof, cat = "caso especial (s + l = p + q): los eslabones pueden quedar alineados", "especial"
        elif s + l_ < p_ + q_:
            grashof, cat = "SÍ cumple Grashof (s + l < p + q): al menos un eslabón puede dar vuelta completa", "si"
        else:
            grashof, cat = "NO cumple Grashof (s + l > p + q): ningún eslabón da vuelta completa", "no"
        if cat == "no":
            nombre = "triple balancín (no Grashof)"
        elif corto == g:
            nombre = "doble manivela (eslabón de arrastre)"
        elif acople is not None and corto == acople:
            nombre = "doble balancín (Grashof)"
        else:
            nombre = "manivela–balancín"
        mu = {}
        if acople is not None:
            for (vecino, pt) in ady[acople]:
                otro = [pp for (nn, pp) in ady[acople] if pp != pt][0]
                v1 = (P[otro][0] - P[pt][0], P[otro][1] - P[pt][1])
                lejos = [pp for (nn, pp) in ady[vecino] if pp != pt][0]
                v2 = (P[lejos][0] - P[pt][0], P[lejos][1] - P[pt][1])
                c = (v1[0] * v2[0] + v1[1] * v2[1]) / (math.hypot(*v1) * math.hypot(*v2))
                ang = math.degrees(math.acos(max(-1, min(1, c))))
                mu[vecino] = min(ang, 180 - ang)
        return {"clase": "cuatro barras", "long": long, "s": s, "l": l_, "p": p_, "q": q_, "grashof": grashof,
                "nombre": nombre, "acoplador": acople, "mu": mu, "ground": g, "corto": corto}
    if len(pas) == 3 and len(pri) == 1 and len(mod.sliders) == 1:   # manivela–corredera
        qB, ang, nS = mod.sliders[0]
        if len(inc.get(qB, ())) != 2:
            return None
        link_B = [x for x in inc[qB] if x != raiz(nS)]
        acople = link_B[0]
        pts_ac = [j["punto"] for j in pas if acople in j["links"] and j["punto"] != qB]
        if len(pts_ac) != 1:
            return None
        qA = pts_ac[0]
        crank = [x for x in inc.get(qA, ()) if x != acople]
        if len(crank) != 1:
            return None
        qO = [j["punto"] for j in pas if crank[0] in j["links"] and g in j["links"]]
        if len(qO) != 1:
            return None
        qO = qO[0]
        r, l_ = M.dist(P[qO], P[qA]), M.dist(P[qA], P[qB])
        u = (math.cos(math.radians(ang)), math.sin(math.radians(ang)))
        e = abs(u[0] * (P[qO][1] - P[qB][1]) - u[1] * (P[qO][0] - P[qB][0]))
        if r + e < l_ - 1e-9:
            txt = "r + e < l: la manivela puede dar vueltas COMPLETAS."
        elif abs(r + e - l_) <= 1e-9:
            txt = "r + e = l: caso límite (la manivela llega a quedar alineada con el acoplador)."
        else:
            txt = "r + e > l: la manivela NO da vueltas completas (solo oscila)."
        return {"clase": "manivela–corredera", "r": r, "l": l_, "e": e, "texto": txt,
                "nombre": "manivela–corredera" + (" descentrada" if e > 1e-9 else " centrada"),
                "crank": crank[0], "acoplador": acople, "O": qO, "A": qA, "B": qB}
    return None


# ----------------------------------------------------------------------------
#  Reporte
# ----------------------------------------------------------------------------
def reporte(m, an):
    u = m.unit
    L = ["ANÁLISIS DE MOVILIDAD   (criterio de Grübler–Kutzbach, mecanismos planos)", "=" * 100]
    L += ["", "ESLABONES", "-" * 100,
          f"{'Nº':<6}{'Tipo':<34}{'Uniones':>8}   Clase"]
    for e in an["eslabones"]:
        nom = str(e["n"]) if len(e["grupo"]) == 1 else "+".join(map(str, e["grupo"]))
        L.append(f"{nom:<6}{e['tipo'][:33]:<34}{e['nodos']:>8}   {e['clase']}"
                 + ("   (bancada)" if e["n"] == an["ground"] else ""))
    for s in an["soldaduras"]:
        L.append("  · " + s)
    L += ["", "PARES CINEMÁTICOS", "-" * 100,
          f"{'#':<4}{'Par':<42}{'Eslabones':<14}{'Punto':<8}Clase"]
    for i, j in enumerate(an["joints"], 1):
        L.append(f"{i:<4}{j['tipo']:<42}{'–'.join(map(str, j['links'])):<14}{(j['punto'] or '—'):<8}"
                 f"{'J1 (completo)' if j['clase'] == 1 else 'J2 (semipar)'}")
    L += ["", "GRÜBLER–KUTZBACH", "-" * 100,
          "   M = 3 (n − 1) − 2 J1 − J2",
          f"   n = {an['n']} eslabones (contando la bancada),   J1 = {an['J1']} pares completos,   J2 = {an['J2']} semipares",
          "   " + an["ec"]]
    Mg = an["M"]
    if Mg >= 1:
        L.append(f"   → Mecanismo de {Mg} grado(s) de libertad: hacen falta {Mg} entrada(s) independiente(s) "
                 "(motores o datos conocidos) para definir su movimiento.")
    elif Mg == 0:
        L.append("   → M = 0: estructura (no se mueve).")
    else:
        L.append(f"   → M = {Mg} < 0: estructura hiperestática (más restricciones de las necesarias).")
    L.append(f"   Grados de libertad de la posición dibujada (rango numérico): {an['dof']}"
             + ("   ✓ coincide con la fórmula." if an["dof"] == Mg else "   ✗ NO coincide con la fórmula."))
    for n in an["notas"]:
        L.append("   ⚠ " + n)
    t = an.get("tipo")
    if t:
        L += ["", "TIPO DE MECANISMO", "-" * 100, f"   {t['nombre'].capitalize()}"]
        if t["clase"] == "cuatro barras":
            nombres = ", ".join(f"eslabón {n} = {M.fmt(v)} {u}" for n, v in sorted(t["long"].items()))
            L.append(f"   Longitudes entre pasadores:  {nombres}")
            L.append(f"   Más corto s = {M.fmt(t['s'])},  más largo l = {M.fmt(t['l'])},  otros p = {M.fmt(t['p'])}, "
                     f"q = {M.fmt(t['q'])}")
            L.append(f"   Grashof: s + l = {M.fmt(t['s'] + t['l'])}  vs  p + q = {M.fmt(t['p'] + t['q'])}  →  {t['grashof']}")
            if t["acoplador"] is not None:
                L.append(f"   Eslabón más corto: {t['corto']}  (acoplador = eslabón {t['acoplador']}, opuesto a la bancada)")
                for v, ang in sorted(t["mu"].items()):
                    L.append(f"   Ángulo entre el acoplador y el eslabón {v} en esta posición: {M.fmt(ang)}°"
                             + ("   ⚠ cercano a un punto muerto (< 30°)" if ang < 30 else ""))
        else:
            L.append(f"   Manivela {t['O']}–{t['A']}: r = {M.fmt(t['r'])} {u};  acoplador {t['A']}–{t['B']}: "
                     f"l = {M.fmt(t['l'])} {u};  descentramiento e = {M.fmt(t['e'])} {u}")
            L.append("   " + t["texto"])
    return "\n".join(L)


if __name__ == "__main__":
    import sys
    m = M.demo_mechanism()
    print(reporte(m, analizar(m)))
