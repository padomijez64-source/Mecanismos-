#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
COMPROBACIÓN DE RESULTADOS  (complemento de cinematica.py)

Revisa que los resultados de cinematica.resolver sean correctos, de dos maneras independientes:

  A) Cierre de las ecuaciones (lo que se comprueba a mano en los polígonos):
       · puntos fijos: V = 0 y a = 0
       · cada eslabón rígido:   V_B = V_A + ω × r_B/A        a_B = a_A + α × r_B/A − ω² r_B/A
       · correderas: V y a paralelas a su guía
       · collarines:            V_P = V_guía + V_rel          a_P = a_guía + a_Coriolis + a_rel
       · engranes: velocidades iguales en el contacto y aceleraciones tangenciales iguales
       · los datos que diste se cumplen en el resultado

  B) Derivadas numéricas (comprobación independiente de la teoría):
       se MUEVE el mecanismo un instante hacia adelante y hacia atrás resolviendo su POSICIÓN (otro método,
       barrido.py) y se derivan las posiciones:   V ≈ (P(+dt) − P(−dt)) / 2dt ,   a ≈ (P(+dt) − 2P + P(−dt)) / dt².
       Si coincide con lo calculado, el resultado es confiable.

Uso:  import verificacion as VF;  v = VF.comprobar(m, res);  print(VF.reporte(v))
"""
import math

import numpy as np

import cinematica as K

TOL_CIERRE = 1e-7        # error relativo permitido en el cierre de ecuaciones
TOL_NUM = 2e-3           # error relativo permitido contra derivadas numéricas
H_ANGULO = 2e-3          # paso (rad) del eslabón de entrada en las derivadas numéricas


def _n(v):
    return math.hypot(v[0], v[1])


def _resta(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _chk(nombre, ecuacion, err, escala, tol, nota="", unidad=""):
    rel = err / escala if escala > 1e-12 else err
    return {"nombre": nombre, "ecuacion": ecuacion, "error": float(err), "escala": float(escala),
            "rel": float(rel), "tol": tol, "ok": bool(rel <= tol), "nota": nota, "unidad": unidad}


def _escalas(res):
    mod = res["mod"]
    sv = max([_n(res["v"][q]) for q in mod.pts] + [1e-12])
    sa = max([_n(res["a"][q]) for q in mod.pts] + [1e-12])
    sw = max([abs(w) for w in res["w"].values()] + [1e-12])
    sal = max([abs(a) for a in res["al"].values()] + [1e-12])
    return sv, sa, sw, sal


# ----------------------------------------------------------------------------
#  A) cierre de ecuaciones
# ----------------------------------------------------------------------------
def _cierres(m, res):
    mod = res["mod"]
    sv, sa, sw, sal = _escalas(res)
    u = m.unit
    out = []

    fij = [q for q in mod.pts if q in m.fixed]
    if fij:
        ev = max(_n(res["v"][q]) for q in fij)
        ea = max(_n(res["a"][q]) for q in fij)
        out.append(_chk("Puntos fijos: velocidad nula", "V = 0 en " + ", ".join(fij), ev, sv, TOL_CIERRE))
        out.append(_chk("Puntos fijos: aceleración nula", "a = 0 en " + ", ".join(fij), ea, sa, TOL_CIERRE))

    ev = ea = 0.0
    n_pares = 0
    for c in res["comp"]:
        p, q = c["p"], c["q"]
        dv = _resta(_resta(res["v"][q], res["v"][p]), c["v"])
        aa = (res["a"][p][0] + c["an"][0] + c["at"][0], res["a"][p][1] + c["an"][1] + c["at"][1])
        da = _resta(res["a"][q], aa)
        ev, ea = max(ev, _n(dv)), max(ea, _n(da))
        n_pares += 1
    if n_pares:
        out.append(_chk("Eslabones rígidos: velocidades", "V_B = V_A + ω × r_B/A   (todas las parejas)", ev, sv,
                        TOL_CIERRE, f"{n_pares} parejas de puntos"))
        out.append(_chk("Eslabones rígidos: aceleraciones", "a_B = a_A + α × r_B/A − ω² r_B/A", ea, sa,
                        TOL_CIERRE, f"{n_pares} parejas de puntos"))

    if mod.sliders:
        ev = ea = 0.0
        for q, ang, _n_ in mod.sliders:
            ux, uy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
            ev = max(ev, abs(-uy * res["v"][q][0] + ux * res["v"][q][1]))
            ea = max(ea, abs(-uy * res["a"][q][0] + ux * res["a"][q][1]))
        pts = ", ".join(q for q, _a, _n_ in mod.sliders)
        out.append(_chk("Correderas: V paralela a la guía", "V ⟂ guía = 0 en " + pts, ev, sv, TOL_CIERRE))
        out.append(_chk("Correderas: a paralela a la guía", "a ⟂ guía = 0 en " + pts, ea, sa, TOL_CIERRE))

    if res["rel"]:
        ev = ea = 0.0
        for r in res["rel"]:
            q = r["q"]
            cierre_v = (r["v_guia"][0] + r["v_rel_vec"][0], r["v_guia"][1] + r["v_rel_vec"][1])
            ev = max(ev, _n(_resta(res["v"][q], cierre_v)))
            cierre_a = (r["a_guia"][0] + r["cor_vec"][0] + r["a_rel_vec"][0],
                        r["a_guia"][1] + r["cor_vec"][1] + r["a_rel_vec"][1])
            ea = max(ea, _n(_resta(res["a"][q], cierre_a)))
        pts = ", ".join(r["q"] for r in res["rel"])
        out.append(_chk("Collarines y levas: velocidad", "V_P = V_P(guía) + V_rel   en " + pts, ev, sv, TOL_CIERRE))
        out.append(_chk("Collarines y levas: aceleración", "a_P = a_P(guía) + 2ω×V_rel + a_rel   en " + pts, ea, sa,
                        TOL_CIERRE, "incluye la aceleración de Coriolis"))

    if res.get("rodaduras"):
        ev = max(_n(_resta(r["vF5"], r["vF6"])) for r in res["rodaduras"])
        ea = max(abs((r["aF5"][0] - r["aF6"][0]) * r["t"][0] + (r["aF5"][1] - r["aF6"][1]) * r["t"][1])
                 for r in res["rodaduras"])
        pts = ", ".join(str(r["n"]) for r in res["rodaduras"])
        out.append(_chk("Rodadura sin deslizar: velocidad", "V_F(disco) = V_F(barra)   disco " + pts, ev, sv, TOL_CIERRE))
        out.append(_chk("Rodadura sin deslizar: aceleración", "a_F(disco)·t = a_F(barra)·t   disco " + pts, ea, sa,
                        TOL_CIERRE))

    if res.get("arcos"):
        ev = ea = 0.0
        for r in res["arcos"]:
            q = r["q"]
            ev = max(ev, abs(r["v_rad"]))
            ea = max(ea, abs(r["a_rad"] + (r["vt"] ** 2 + r["v_rad"] ** 2) / r["R"]))
        pts = ", ".join(r["q"] for r in res["arcos"])
        out.append(_chk("Guías circulares: V tangente", "V · r̂ = 0 en " + pts, ev, sv, TOL_CIERRE))
        out.append(_chk("Guías circulares: aceleración", "a · r̂ = −V²/R (aⁿ hacia el centro) en " + pts, ea, sa,
                        TOL_CIERRE))

    levas = [r for r in res["rel"] if r.get("tipo") == "leva"]
    if levas:
        ev = ea = 0.0
        for r in levas:
            nx, ny = r["n_vec"]
            ev = max(ev, abs(r["v_rel_vec"][0] * nx + r["v_rel_vec"][1] * ny))
            esp = 0.0 if r["rho"] is None else -r["vrel"] ** 2 / r["rho"]
            ea = max(ea, abs(r["a_rel_vec"][0] * nx + r["a_rel_vec"][1] * ny - esp))
        pts = ", ".join(r["q"] for r in levas)
        out.append(_chk("Levas: V_rel tangente al contorno", "V_rel · n = 0 en " + pts, ev, sv, TOL_CIERRE))
        out.append(_chk("Levas: aceleración relativa normal", "a_rel · n = −V_rel²/ρ  (0 si el contorno es recto) en "
                        + pts, ea, sa, TOL_CIERRE))

    if res["meshes"]:
        ev = ea = 0.0
        for ms in res["meshes"]:
            ev = max(ev, _n(_resta(ms["v1"], ms["v2"])))
            ea = max(ea, abs(ms["at1"] - ms["at2"]))
        out.append(_chk("Engranes: velocidad en el contacto", "V_C(1) = V_C(2)", ev, sv, TOL_CIERRE))
        out.append(_chk("Engranes: aceleración tangencial", "aᵗ_C(1) = aᵗ_C(2)  (la normal sí puede diferir)", ea,
                        sa, TOL_CIERRE))

    # método de los centros instantáneos (construcción de Aronhold–Kennedy, independiente del sistema de ecuaciones)
    try:
        import centros as CN
        an = CN.analizar(m, res)
        if an["entrada"] is not None and an["puntos"] and an["completo"]:
            ew = an["dif_w"]
            ev = an["dif_v"]
            out.append(_chk("Centros instantáneos: ω de los eslabones", "ω_j = ω_i · I_1iI_ij / I_1jI_ij", ew, sw, 1e-6,
                            "Aronhold–Kennedy, independiente"))
            out.append(_chk("Centros instantáneos: V de los puntos", "V = ω · distancia al centro I_1j", ev, sv, 1e-6,
                            "Aronhold–Kennedy, independiente"))
    except Exception:                                            # noqa: BLE001  (informativo: nunca tumba la comprobación)
        pass

    # datos que diste
    ed = 0.0
    et = []
    for d in res["datos"]:
        if d["tipo"] == "omega":
            n = d["eslabon"]
            esc_w = max(sw, abs(d["w"]), 1e-9)
            esc_al = max(sal, abs(d["alfa"]), esc_w * esc_w)         # escala natural de α: ω² (si no, α ≈ 0 exagera el error)
            ed = max(ed, abs(res["w"][n] - d["w"]) / esc_w, abs(res["al"][n] - d["alfa"]) / esc_al)
            et.append(f"ω{n}")
        else:
            q = d["punto"]
            for clave, dest, esc in (("v", res["v"], sv), ("a", res["a"], sa)):
                mag, ang = d[clave]
                ex = (mag * math.cos(math.radians(ang)), mag * math.sin(math.radians(ang)))
                ed = max(ed, _n(_resta(dest[q], ex)) / max(esc, 1e-12))
            et.append(f"V{q}")
    if et:
        out.append({"nombre": "Los datos que diste se cumplen", "ecuacion": "resultado = dato   (" + ", ".join(et) + ")",
                    "error": ed, "escala": 1.0, "rel": ed, "tol": TOL_CIERRE, "ok": ed <= TOL_CIERRE,
                    "nota": "error relativo", "unidad": ""})
    return out


# ----------------------------------------------------------------------------
#  B) derivadas numéricas
# ----------------------------------------------------------------------------
def _numericas(m, res):
    """Devuelve (lista de comprobaciones, nota). Solo aplica con UN dato de entrada: la ω de un eslabón."""
    datos = res["datos"]
    om = [d for d in datos if d["tipo"] == "omega"]
    if len(datos) != 1 or len(om) != 1:
        return [], ("Las derivadas numéricas se aplican cuando el dato de entrada es la velocidad angular de UN "
                    "eslabón (mecanismo de 1 grado de libertad). Con otros datos solo se hizo el cierre de ecuaciones.")
    if res["dof"] != 1:
        return [], (f"El mecanismo tiene {res['dof']} grados de libertad: las derivadas numéricas necesitan 1 "
                    "(un movimiento definido por una sola entrada).")
    d = om[0]
    n, w, al = d["eslabon"], d["w"], d["alfa"]
    if abs(w) < 1e-12 and abs(al) < 1e-12:
        return [], "La entrada es cero (ω = 0 y α = 0): no hay movimiento que derivar."
    try:
        import barrido as B
    except ImportError:
        return [], "No se encontró barrido.py: no se pudieron hacer las derivadas numéricas."
    mod = res["mod"]
    try:
        pos = B._Pos(m, mod)
    except Exception as e:                                       # noqa: BLE001
        return [], f"No se pudo preparar el solucionador de posición ({e})."
    drv = {"kind": "omega", "eslabon": n}
    x0 = pos.x0.copy()

    def en(target):
        dd = dict(drv, target=target)
        x = pos.resolver(x0.copy(), x0, dd)
        if x is None:
            x = pos.avanzar(x0.copy(), 0.0, target, drv, abs(target) / 4 + 1e-12)
        return x

    if abs(w) > 1e-12:
        dt = H_ANGULO / abs(w)
    else:
        dt = math.sqrt(2 * H_ANGULO / abs(al))
    th = lambda t: w * t + 0.5 * al * t * t
    xm, x_0, xp = en(th(-dt)), en(0.0), en(th(dt))
    if xm is None or x_0 is None or xp is None:
        return [], "El solucionador de posición no pudo mover el mecanismo (¿está en un punto muerto?)."
    bump = max(_n(_resta(pos.pos(q, x_0), m.points[q])) for q in mod.pts)
    sv, sa, sw_, sal = _escalas(res)
    span = max(max(_n(m.points[q]) for q in mod.pts), 1e-12)
    if bump > 1e-3 * span:
        return [], (f"La posición dibujada NO cumple las restricciones del mecanismo (al ajustarla, los puntos se "
                    f"mueven hasta {bump:.3g} {m.unit}): por ejemplo un collarín fuera de su barra, una corredera "
                    "fuera de su línea o una barra de longitud distinta. Por eso no se hicieron las derivadas "
                    "numéricas; revisa las coordenadas de los puntos.")
    ev = ea = 0.0
    for q in mod.pts:
        a, b, c = pos.pos(q, xm), pos.pos(q, x_0), pos.pos(q, xp)
        vn = ((c[0] - a[0]) / (2 * dt), (c[1] - a[1]) / (2 * dt))
        an = ((c[0] - 2 * b[0] + a[0]) / dt ** 2, (c[1] - 2 * b[1] + a[1]) / dt ** 2)
        ev = max(ev, _n(_resta(vn, res["v"][q])))
        ea = max(ea, _n(_resta(an, res["a"][q])))
    ew = eal = 0.0
    for k in mod.bnums:
        if k not in pos.bidx:
            continue
        i = pos.bidx[k]
        wn = (xp[i] - xm[i]) / (2 * dt)
        aln = (xp[i] - 2 * x_0[i] + xm[i]) / dt ** 2
        ew = max(ew, abs(wn - res["w"][k]))
        eal = max(eal, abs(aln - res["al"][k]))
    nota = f"paso de {math.degrees(H_ANGULO):.2f}° en el eslabón {n}"
    out = [_chk("Derivadas numéricas: V de los puntos", "V ≈ [P(+dt) − P(−dt)] / 2dt", ev, sv, TOL_NUM, nota),
           _chk("Derivadas numéricas: a de los puntos", "a ≈ [P(+dt) − 2P + P(−dt)] / dt²", ea, sa, TOL_NUM, nota),
           _chk("Derivadas numéricas: ω de los eslabones", "ω ≈ [θ(+dt) − θ(−dt)] / 2dt", ew, sw_, TOL_NUM, nota),
           _chk("Derivadas numéricas: α de los eslabones", "α ≈ [θ(+dt) − 2θ + θ(−dt)] / dt²", eal, sal, TOL_NUM, nota)]
    extra = ""
    if bump > 1e-6 * (1 + span):
        extra = (f"La posición dibujada no cierra exactamente (los puntos se mueven hasta {bump:.3g} {m.unit} al "
                 "ajustarla): puede deberse a cotas redondeadas.")
    return out, extra


# ----------------------------------------------------------------------------
def comprobar(m, res):
    """Devuelve {"checks": [...], "ok": bool, "notas": [...], "n_ok": int, "n": int}."""
    checks = _cierres(m, res)
    notas = []
    try:
        num, nota = _numericas(m, res)
    except Exception as e:                                       # noqa: BLE001  (la comprobación nunca debe tumbar el análisis)
        num, nota = [], f"No se pudieron hacer las derivadas numéricas ({type(e).__name__}: {e})."
    checks += num
    if nota:
        notas.append(nota)
    mov = res.get("mov")
    if mov is not None:
        if mov["M"] != res["dof"]:
            notas.append(f"Grübler da M = {mov['M']} y la posición dibujada tiene {res['dof']} grado(s) de libertad "
                         "(ver la pestaña Movilidad).")
    n_ok = sum(1 for c in checks if c["ok"])
    grave = any(t.startswith("La posición dibujada NO cumple") for t in notas)
    return {"checks": checks, "ok": all(c["ok"] for c in checks) and bool(checks) and not grave,
            "n_ok": n_ok, "n": len(checks), "notas": notas, "grave": grave}


def veredicto(v):
    if not v["checks"]:
        return "No se pudo comprobar."
    if v.get("grave"):
        return (f"⚠ Las ecuaciones cierran ({v['n_ok']} de {v['n']}), pero la posición dibujada no cumple las "
                "restricciones del mecanismo: revisa las coordenadas.")
    if v["ok"]:
        return f"✓ Comprobado: {v['n_ok']} de {v['n']} verificaciones correctas."
    return f"✗ {v['n'] - v['n_ok']} de {v['n']} verificaciones NO cuadran: revisa los datos o el armado del mecanismo."


def reporte(v):
    L = ["COMPROBACIÓN DE RESULTADOS", "=" * 100, veredicto(v), ""]
    L.append(f"{'':<3}{'Verificación':<46}{'Error relativo':>16}{'Límite':>10}   Detalle")
    L.append("-" * 100)
    for c in v["checks"]:
        marca = "✓" if c["ok"] else "✗"
        L.append(f"{marca:<3}{c['nombre'][:45]:<46}{c['rel']:>16.2e}{c['tol']:>10.0e}   {c['ecuacion']}"
                 + (f"  ({c['nota']})" if c["nota"] else ""))
    for n in v["notas"]:
        L += ["", "⚠ " + n]
    L += ["", "Cómo leerlo: el error relativo compara la diferencia con el valor más grande de esa magnitud en el "
          "mecanismo. Cierre de ecuaciones debe ser ≈ 0 (límite 1e-7);", "las derivadas numéricas aproximan con "
          "pasos pequeños, por eso su límite es mayor (2e-3)."]
    return "\n".join(L)
