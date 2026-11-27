#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BARRIDO DE POSICIÓN  (complemento de mecanismos.py / cinematica.py)

Mueve el mecanismo desde la posición dibujada: resuelve la POSICIÓN de todos los puntos para cada valor de la
entrada (ángulo de un eslabón o desplazamiento de una corredera) y en cada posición calcula velocidades y
aceleraciones con cinematica.resolver. Así se obtienen las gráficas de V, a, ω y α contra el ángulo de entrada.

Solucionador de posición: método de Newton sobre las ecuaciones de cierre (cuerpos rígidos, correderas,
collarines, correderas en arco, levas, eslabones soldados, engranes), con continuación (se avanza en pasos pequeños desde la posición
anterior, así se queda siempre en la misma rama del mecanismo).

   · cada eslabón rígido tiene un ángulo θ (respecto a su posición dibujada) y sus puntos cumplen
         P_q = P_ref + R(θ) · (vector de la posición dibujada)
   · corredera: el punto queda sobre su recta      · collarín: el punto queda sobre la recta de su barra
   · engranes: la distancia entre centros se conserva y rueda sin deslizar:
         r1 Δθ1 − ρ r2 Δθ2 = ε d Δψ        (ψ = ángulo de la línea de centros; ρ = −1 externo, +1 interno)

Uso:  import barrido as B;  sw = B.barrer(m, {"kind":"omega","eslabon":2,"w":10,"alfa":0}, 0, 360, 73)
"""
import copy
import csv
import math

import numpy as np

import cinematica as K
import mecanismos as M


class BarridoError(Exception):
    """Problema al mover el mecanismo (mensaje listo para mostrar)."""


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def angulo_eslabon(m, mod, n):
    """Ángulo absoluto (°, desde +X) de la dirección de referencia de un eslabón: del primer punto al segundo.
       (Engrane sin otros puntos: 0°; el giro se mide respecto a la posición dibujada.)"""
    P = m.points
    rg = mod.bodies[n]["rigid"]
    if len(rg) < 2:
        return 0.0
    return M.ang_of(P[rg[0]], P[rg[1]])


class _Pos:
    """Solucionador de posición por Newton."""

    def __init__(self, m, mod):
        P = m.points
        self.m, self.mod, self.P0 = m, mod, dict(P)
        self.free = [q for q in mod.pts if q not in m.fixed]
        self.fidx = {q: 2 * i for i, q in enumerate(self.free)}
        self.bidx = {n: 2 * len(self.free) + i for i, n in enumerate(mod.bnums)}
        self.nx = 2 * len(self.free) + len(mod.bnums)
        self.local = {}
        for n in mod.bnums:
            rg = mod.bodies[n]["rigid"]
            if len(rg) >= 2:
                p0 = rg[0]
                self.local[n] = (p0, [(q, (P[q][0] - P[p0][0], P[q][1] - P[p0][1])) for q in rg[1:]])
            else:
                self.local[n] = (None, [])
        xs = [p[0] for p in P.values()]; ys = [p[1] for p in P.values()]
        self.span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
        self.hist = None                                       # (x anterior, valor anterior de la entrada): para predecir
        self.x0 = np.zeros(self.nx)
        for q in self.free:
            self.x0[self.fidx[q]], self.x0[self.fidx[q] + 1] = P[q]

    def pos(self, q, x):
        if q in self.fidx:
            i = self.fidx[q]
            return x[i], x[i + 1]
        return self.P0[q]

    def F(self, x, xp, drv):
        mod = self.mod
        f = []
        for n in mod.bnums:                                    # cuerpos rígidos
            p0, lst = self.local[n]
            if p0 is None:
                continue
            th = x[self.bidx[n]]
            c, s = math.cos(th), math.sin(th)
            a = self.pos(p0, x)
            for q, (lx, ly) in lst:
                b = self.pos(q, x)
                f.append(b[0] - a[0] - (c * lx - s * ly))
                f.append(b[1] - a[1] - (s * lx + c * ly))
        for q, ang, _n in mod.sliders:                         # corredera: sobre su recta
            q0 = self.P0[q]
            p = self.pos(q, x)
            f.append(-math.sin(math.radians(ang)) * (p[0] - q0[0]) + math.cos(math.radians(ang)) * (p[1] - q0[1]))
        for q, a_, b_, _n, g in mod.collars:                   # collarín: sobre la recta a–b
            p = self.pos(q, x)
            tol = 1e-9 * self.span
            en_a = math.hypot(self.P0[q][0] - self.P0[a_][0], self.P0[q][1] - self.P0[a_][1]) < tol
            en_b = math.hypot(self.P0[q][0] - self.P0[b_][0], self.P0[q][1] - self.P0[b_][1]) < tol
            if en_a or en_b:
                # El collarín está justo en uno de los dos puntos con que se definió su barra (p. ej. barra A–O4
                # con el collarín en A). La recta «de A a O4» pasaría siempre por A y no restringiría nada, y el
                # collarín se saldría de la barra. Se usa el OTRO extremo como referencia y la dirección de la
                # barra girada con su eslabón guía (θ de la guía; 0 si la guía es la bancada).
                ref, otro = (b_, a_) if en_a else (a_, b_)
                d0 = (self.P0[otro][0] - self.P0[ref][0], self.P0[otro][1] - self.P0[ref][1])
                th = x[self.bidx[g]] if g is not None else 0.0
                c, s = math.cos(th), math.sin(th)
                dx, dy = c * d0[0] - s * d0[1], s * d0[0] + c * d0[1]
                r = self.pos(ref, x)
                f.append(dx * (p[1] - r[1]) - dy * (p[0] - r[0]))
            else:
                a, b = self.pos(a_, x), self.pos(b_, x)
                f.append((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
        for q, c, R, _n in mod.arcos:                          # corredera en guía circular
            p, c0 = self.pos(q, x), self.P0[c]
            f.append(math.hypot(p[0] - c0[0], p[1] - c0[1]) - R)
        for lv in mod.levas:                                   # leva: el centro del rodillo sobre el contorno
            C1 = self.pos(lv["c1"], x)
            C2 = self.pos(lv["c2"], x) if lv["c2"] else None
            info = K.contacto_leva(C1, lv["r1"] + lv["rr"], C2, lv["r2"] + lv["rr"], self.pos(lv["B"], x))
            f.append(info["delta"])
        for ro in mod.rodaduras:                               # disco que rueda sin deslizar sobre una barra
            E_, a_, b_ = ro["E"], ro["a"], ro["b"]
            sgn, R_ = ro["sgn"], ro["R"]

            def cr_sig(xx):
                pa, pb, pe = self.pos(a_, xx), self.pos(b_, xx), self.pos(E_, xx)
                L_ = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                ux, uy = (pb[0] - pa[0]) / L_, (pb[1] - pa[1]) / L_
                return ux * (pe[1] - pa[1]) - uy * (pe[0] - pa[0]), (pe[0] - pa[0]) * ux + (pe[1] - pa[1]) * uy
            c1, s1 = cr_sig(x)
            _c0, s0 = cr_sig(xp)
            f.append(sgn * c1 - ro["dist"])                    # el centro se mantiene a la misma distancia de la barra
            t5, t5p = x[self.bidx[ro["n"]]], xp[self.bidx[ro["n"]]]
            g6 = ro["base"]
            t6, t6p = (x[self.bidx[g6]], xp[self.bidx[g6]]) if g6 is not None else (0.0, 0.0)
            f.append(R_ * ((t5 - t5p) - (t6 - t6p)) + sgn * (s1 - s0))      # rodadura sin deslizar (forma integrada)
        for _q, n, g in mod.soldados:                          # soldado: gira con la guía
            f.append(x[self.bidx[n]] - (x[self.bidx[g]] if g is not None else 0.0))
        for n1, n2 in mod.keyed:                               # engranes en el mismo eje
            f.append(x[self.bidx[n1]] - x[self.bidx[n2]])
        for ms in mod.meshes:                                  # engranes: distancia fija y rodadura
            o1, o2 = self.pos(ms["c1"], x), self.pos(ms["c2"], x)
            p1, p2 = self.pos(ms["c1"], xp), self.pos(ms["c2"], xp)
            f.append(math.hypot(o2[0] - o1[0], o2[1] - o1[1]) - ms["d"])
            psi = math.atan2(o2[1] - o1[1], o2[0] - o1[0])
            psip = math.atan2(p2[1] - p1[1], p2[0] - p1[0])
            t1, t2 = x[self.bidx[ms["n1"]]], x[self.bidx[ms["n2"]]]
            t1p, t2p = xp[self.bidx[ms["n1"]]], xp[self.bidx[ms["n2"]]]
            f.append(ms["r1"] * (t1 - t1p) - ms["rho"] * ms["r2"] * (t2 - t2p) - ms["eps"] * ms["d"] * _wrap(psi - psip))
        # ecuación de la entrada
        if drv["kind"] == "omega":
            f.append(x[self.bidx[drv["eslabon"]]] - drv["target"])
            if drv.get("segunda"):                             # 2.ª entrada (mecanismos de 2 gdl): θ₂ = r · θ_entrada
                f.append(x[self.bidx[drv["segunda"]["eslabon"]]] - drv["segunda"]["r"] * drv["target"])
        else:
            q = drv["punto"]
            q0, p = self.P0[q], self.pos(q, x)
            ux, uy = math.cos(math.radians(drv["ang"])), math.sin(math.radians(drv["ang"]))
            f.append((p[0] - q0[0]) * ux + (p[1] - q0[1]) * uy - drv["target"])
        return np.array(f)

    def newton(self, x, xp, drv):
        tol = 1e-10 * (1 + self.span)
        f = self.F(x, xp, drv)
        for _ in range(40):
            nf = np.linalg.norm(f)
            if nf < tol:
                return x
            J = np.empty((len(f), self.nx))
            for k in range(self.nx):
                h = 1e-7 * (1 + abs(x[k]))
                xk = x.copy(); xk[k] += h
                J[:, k] = (self.F(xk, xp, drv) - f) / h
            dx = np.linalg.lstsq(J, -f, rcond=None)[0]
            lam = 1.0
            while lam > 1e-3:                                   # búsqueda lineal sencilla
                xn = x + lam * dx
                fn = self.F(xn, xp, drv)
                if np.linalg.norm(fn) < nf or lam < 2e-3:
                    break
                lam /= 2
            x, f = xn, fn
        return x if np.linalg.norm(f) < 1e-7 * (1 + self.span) else None

    def resolver(self, x, xp, drv):
        return self.newton(x.copy(), xp, drv)

    def avanzar(self, x, v0, v1, drv, maxpaso, prof=0):
        """Lleva la entrada de v0 a v1 en pasos pequeños (con bisección si Newton falla). Devuelve x o None."""
        n = max(1, int(math.ceil(abs(v1 - v0) / maxpaso)))
        for k in range(1, n + 1):
            a = v0 + (v1 - v0) * (k - 1) / n
            b = v0 + (v1 - v0) * k / n
            d = dict(drv, target=b)
            # PREDICTOR–CORRECTOR: se extrapola el movimiento de los dos últimos pasos y Newton arranca de ahí. Así, al
            # pasar por una posición donde dos soluciones se tocan (punto muerto, p. ej. un cuatro barras con
            # a + d = b + c) el programa sigue el movimiento que traía en vez de «caerse» a la otra solución
            # (que puede ser una solución degenerada, como un punto que se queda pegado a otro).
            xn = None
            if self.hist is not None and abs(a - self.hist[1]) > 1e-12:
                xh, vh = self.hist
                guess = x + (x - xh) * ((b - a) / (a - vh))
                paso_prev = np.max(np.abs((x - xh)[:2 * len(self.free)])) * abs((b - a) / (a - vh))
                xg = self.resolver(guess, x, d)
                if xg is not None and np.max(np.abs(xg[:2 * len(self.free)] - x[:2 * len(self.free)])) \
                        <= 3.0 * paso_prev + 1e-3 * self.span:
                    xn = xg
            if xn is None:
                xn = self.resolver(x, x, d)
            if xn is None or np.max(np.abs(xn[:2 * len(self.free)] - x[:2 * len(self.free)])) > 0.5 * self.span:
                if prof >= 6:
                    return None
                xn = self.avanzar(x, a, b, drv, abs(b - a) / 2.0, prof + 1)
                if xn is None:
                    return None
            else:
                self.hist = (x, a)
            x = xn
        return x


def _defecto_rango(m, mod, tol=1e-6):
    """Grados de libertad del sistema de velocidades con una tolerancia más exigente que la normal."""
    Ac, _ = K._sistema(m, mod)
    s = np.linalg.svd(Ac, compute_uv=False)
    return mod.nu - int((s > s[0] * tol).sum()) if s.size and s[0] > 0 else mod.nu


def _casi_singular(m2, mod, ref):
    """¿En esta posición el sistema pierde rango (punto muerto) respecto a la posición dibujada?"""
    try:
        return _defecto_rango(m2, mod) > ref
    except Exception:                                   # noqa: BLE001
        return False


def orientar(desde, hasta, horario):
    """Ordena el recorrido según el sentido de giro: antihorario = el ángulo va aumentando (de menor a mayor);
       horario = el ángulo va disminuyendo (de mayor a menor). Así el barrido y la animación se mueven en el
       mismo sentido que el signo de ω con el que se calculan V y a."""
    lo, hi = min(desde, hasta), max(desde, hasta)
    return (hi, lo) if horario else (lo, hi)


def barrer(m, driver, desde, hasta, pasos):
    """driver: {"kind":"omega","eslabon":n,"w":ω,"alfa":α}  (desde/hasta = ángulo absoluto del eslabón, °)
               Para un mecanismo de 2 grados de libertad se agrega "segunda": {"eslabon":n2,"w":ω₂,"alfa":α₂}:
               el eslabón n2 gira con ω₂ al mismo tiempo (ω₂ = 0 lo deja quieto); la relación ω₂/ω se mantiene
               constante durante el barrido.
               {"kind":"slider","punto":q,"v":v,"a":a}      (desde/hasta = desplazamiento respecto al dibujo)"""
    mod = K.build(m)
    dof = K.grados_libertad(m, mod)
    kind = driver["kind"]
    seg = driver.get("segunda")
    if seg and kind != "omega":
        raise BarridoError("La segunda entrada solo se puede combinar con una entrada de giro (no con una corredera).")
    if seg:
        if dof != 2:
            raise BarridoError(f"Diste una segunda entrada, pero el mecanismo tiene {dof} grado(s) de libertad: "
                               "con 1 solo grado de libertad no hace falta (quítala).")
        if seg["eslabon"] not in mod.bidx:
            raise BarridoError(f"El eslabón {seg['eslabon']} no es un cuerpo rígido que gire.")
        if seg["eslabon"] == driver["eslabon"]:
            raise BarridoError("La segunda entrada debe ser OTRO eslabón distinto al de la primera entrada.")
        if abs(driver["w"]) < 1e-12:
            raise BarridoError("Con dos entradas, la primera debe tener ω distinta de cero (la segunda se da "
                               "como proporción de ella).")
    elif dof == 2:
        raise BarridoError("Este mecanismo tiene 2 grados de libertad: el barrido necesita una SEGUNDA ENTRADA "
                           "(otro eslabón con su ω; con ω = 0 se queda quieto).")
    elif dof != 1:
        raise BarridoError(f"El barrido necesita un mecanismo de 1 o 2 grados de libertad en esta posición y "
                           f"este tiene {dof}.")
    if kind == "omega":
        n = driver["eslabon"]
        if n not in mod.bidx:
            raise BarridoError(f"El eslabón {n} no es un cuerpo rígido que gire.")
        a0 = angulo_eslabon(m, mod, n)
        conv = lambda val: math.radians(val - a0)                # ángulo absoluto -> θ respecto al dibujo
        v_ini, unit_x = 0.0, "°"
        x_label = f"Ángulo del eslabón {n} (°)"
        drv0 = {"kind": "omega", "eslabon": n}
        if seg:
            drv0["segunda"] = {"eslabon": seg["eslabon"], "r": seg["w"] / driver["w"]}
    elif kind == "slider":
        q = driver["punto"]
        ang = next((a_ for q_, a_, _n in mod.sliders if q_ == q), None)
        if ang is None:
            raise BarridoError(f"El punto {q} no es una corredera.")
        conv = lambda val: float(val)
        x_label = f"Desplazamiento de la corredera en {q} ({m.unit})"
        drv0 = {"kind": "slider", "punto": q, "ang": ang}
        a0 = 0.0
    else:
        raise BarridoError("Tipo de entrada desconocido.")
    if abs(hasta - desde) < 1e-9:
        raise BarridoError("El valor inicial y el final son iguales.")
    pos = _Pos(m, mod)
    ga = K.analizar_engranes(m)
    maxpaso = math.radians(3.0) if kind == "omega" else pos.span * 0.02
    x = pos.x0.copy()
    cur = 0.0 if kind == "omega" else 0.0                         # valor actual de la entrada (θ o desplazamiento)
    # --- ir de la posición dibujada al valor inicial ---
    ini = conv(desde)
    x = pos.avanzar(x, cur, ini, drv0, maxpaso)
    if x is None:
        raise BarridoError("El mecanismo no puede llegar a la posición inicial pedida (se bloquea o "
                           "no existe esa posición). Prueba otro valor inicial.")
    cur = ini
    valores = np.linspace(desde, hasta, pasos)
    out = {"driver": driver, "x": valores, "ok": np.zeros(pasos, bool), "x_label": x_label, "kind": kind,
           "unit_x": "°" if kind == "omega" else m.unit, "pts": list(mod.pts), "bodies": list(mod.bnums),
           "pos": {q: np.full((pasos, 2), np.nan) for q in mod.pts},
           "V": {q: np.full((pasos, 2), np.nan) for q in mod.pts},
           "A": {q: np.full((pasos, 2), np.nan) for q in mod.pts},
           "W": {n: np.full(pasos, np.nan) for n in mod.bnums},
           "AL": {n: np.full(pasos, np.nan) for n in mod.bnums},
           "avisos": [], "tipos": {n: K._tipo_corto(m.links[n]["type"]) for n in mod.bnums},
           "unit": m.unit}
    sing_ref = _defecto_rango(m, mod)
    ultimo_ok = pasos
    for i, val in enumerate(valores):
        tgt = conv(val)
        xn = pos.avanzar(x, cur, tgt, drv0, maxpaso)
        if xn is None:
            out["avisos"].append(f"El mecanismo no puede pasar de {M.fmt(valores[i - 1] if i else desde)} "
                                 f"{out['unit_x']} (se bloquea o llega a un límite de su movimiento): "
                                 "el resto del barrido queda sin calcular.")
            ultimo_ok = i
            break
        x, cur = xn, tgt
        P2 = {q: pos.pos(q, x) for q in mod.pts}
        for q in mod.pts:
            out["pos"][q][i] = P2[q]
        m2 = copy.copy(m)
        m2.points = dict(m.points)
        m2.points.update(P2)
        m2._gear_cache = ga                                      # mismas parejas y puntos de engrane en todo el barrido
        if kind == "omega":
            datos = [{"tipo": "omega", "eslabon": driver["eslabon"], "w": driver["w"], "alfa": driver.get("alfa", 0.0)}]
            if seg:                                              # 2.ª entrada: ω₂ = r·ω y α₂ = r·α (relación constante)
                r_ = seg["w"] / driver["w"]
                datos.append({"tipo": "omega", "eslabon": seg["eslabon"], "w": seg["w"],
                              "alfa": r_ * driver.get("alfa", 0.0)})
        else:
            th = ang if driver["v"] >= 0 else ang + 180
            tha = ang if driver.get("a", 0.0) >= 0 else ang + 180
            datos = [{"tipo": "punto", "punto": driver["punto"], "v": (abs(driver["v"]), th),
                      "a": (abs(driver.get("a", 0.0)), tha)}]
        if _casi_singular(m2, mod, sing_ref):
            if not any("punto muerto" in a_ for a_ in out["avisos"]):
                out["avisos"].append(f"En {M.fmt(val)} {out['unit_x']} el mecanismo pasa por una posición singular "
                                     "(punto muerto: eslabones alineados). Ahí no se calculan V y a (las ecuaciones "
                                     "se vuelven indeterminadas); las posiciones vecinas sí. El movimiento continúa "
                                     "por el mismo camino que traía.")
            continue
        try:
            res = K.resolver(m2, datos)
        except K.KinError as e:
            if not any("posición singular" in a_ or "singular" in a_ for a_ in out["avisos"]):
                out["avisos"].append(f"En {M.fmt(val)} {out['unit_x']} no se pudieron calcular velocidades y "
                                     f"aceleraciones: {str(e).splitlines()[0]}")
            continue
        out["ok"][i] = True
        for q in mod.pts:
            out["V"][q][i] = res["v"][q]
            out["A"][q][i] = res["a"][q]
        for n in mod.bnums:
            out["W"][n][i] = res["w"][n]
            out["AL"][n][i] = res["al"][n]
    out["n_calculadas"] = int(out["ok"].sum())
    if not out["ok"].any():
        raise BarridoError("No se pudo calcular ninguna posición. " + (" ".join(out["avisos"]) or ""))
    return out


# ----------------------------------------------------------------------------
def _mag(arr):
    return np.hypot(arr[:, 0], arr[:, 1])


def reporte_barrido(m, sw):
    u = sw["unit"]
    x = sw["x"]
    L = ["BARRIDO DE POSICIÓN", "=" * 100]
    d = sw["driver"]
    if sw["kind"] == "omega":
        L.append(f"Entrada: eslabón {d['eslabon']} gira con ω = {K._g(d['w'])} rad/s, α = {K._g(d.get('alfa', 0.0))} rad/s²;"
                 f"  ángulo de {K._g(x[0])}° a {K._g(x[-1])}°  ({len(x)} posiciones).")
        if d.get("segunda"):
            sg = d["segunda"]
            L.append(f"2.ª entrada: eslabón {sg['eslabon']} gira con ω = {K._g(sg['w'])} rad/s "
                     f"(relación ω/ω₁ = {K._g(sg['w'] / d['w'])}, constante en todo el barrido).")
    else:
        L.append(f"Entrada: corredera en {d['punto']} con V = {K._g(d['v'])} {u}/s;  "
                 f"desplazamiento de {K._g(x[0])} a {K._g(x[-1])} {u}  ({len(x)} posiciones).")
    L.append(f"Posiciones calculadas: {sw['n_calculadas']} de {len(x)}.")
    for a in sw["avisos"]:
        L.append("⚠ " + a)
    ok = sw["ok"]
    L += ["", "VALORES MÁXIMOS", "-" * 100,
          f"{'Punto':<8}{'|V| máx':>14}{'en':>12}{'|a| máx':>16}{'en':>12}"]
    for q in sw["pts"]:
        if not ok.any():
            break
        v, a = _mag(sw["V"][q]), _mag(sw["A"][q])
        if np.nanmax(v) < 1e-9 and np.nanmax(a) < 1e-9:
            continue
        iv, ia = int(np.nanargmax(v)), int(np.nanargmax(a))
        L.append(f"{q:<8}{K._g(v[iv]):>14}{K._g(x[iv], 1):>12}{K._g(a[ia]):>16}{K._g(x[ia], 1):>12}")
    L += ["", f"{'Eslabón':<10}{'|ω| máx':>14}{'en':>12}{'|α| máx':>16}{'en':>12}"]
    for n in sw["bodies"]:
        w, al = np.abs(sw["W"][n]), np.abs(sw["AL"][n])
        if not ok.any() or (np.nanmax(w) < 1e-9 and np.nanmax(al) < 1e-9):
            continue
        iw, ia = int(np.nanargmax(w)), int(np.nanargmax(al))
        L.append(f"{n} ({sw['tipos'][n]})".ljust(10) + f"{K._g(w[iw]):>14}{K._g(x[iw], 1):>12}{K._g(al[ia]):>16}{K._g(x[ia], 1):>12}")
    # tabla muestreada
    idx = np.linspace(0, len(x) - 1, min(len(x), 25)).astype(int)
    cols_p = [q for q in sw["pts"] if ok.any() and np.nanmax(_mag(sw["V"][q])) > 1e-9]
    cols_b = [n for n in sw["bodies"] if ok.any() and np.nanmax(np.abs(sw["W"][n])) > 1e-9]
    L += ["", "TABLA (posiciones muestreadas)", "-" * 100]
    hdr = f"{'entrada':>10}" + "".join(f"{'|V'+q+'|':>11}" for q in cols_p) + "".join(f"{'|a'+q+'|':>11}" for q in cols_p) \
          + "".join(f"{'ω'+str(n):>10}" for n in cols_b) + "".join(f"{'α'+str(n):>10}" for n in cols_b)
    L.append(hdr)
    for i in idx:
        row = f"{K._g(x[i], 2):>10}"
        if not ok[i]:
            L.append(row + "   (sin resultado)")
            continue
        row += "".join(f"{K._g(float(_mag(sw['V'][q])[i])):>11}" for q in cols_p)
        row += "".join(f"{K._g(float(_mag(sw['A'][q])[i])):>11}" for q in cols_p)
        row += "".join(f"{K._g(float(sw['W'][n][i])):>10}" for n in cols_b)
        row += "".join(f"{K._g(float(sw['AL'][n][i])):>10}" for n in cols_b)
        L.append(row)
    return "\n".join(L)


def fig_barrido(m, sw, fig, que):
    """que = "puntos" (|V| y |a| de los puntos) o "eslabones" (ω y α de los eslabones)."""
    fig.clear()
    x = sw["x"]
    u = sw["unit"]
    ok = sw["ok"]
    ax1 = fig.add_subplot(211)
    ax2 = fig.add_subplot(212, sharex=ax1)
    if que == "puntos":
        series = [(q, _mag(sw["V"][q]), _mag(sw["A"][q])) for q in sw["pts"]]
        series = [s for s in series if np.nanmax(np.where(ok, s[1], 0)) > 1e-9 or np.nanmax(np.where(ok, s[2], 0)) > 1e-9]
        y1, y2 = f"|V|  ({u}/s)", f"|a|  ({u}/s²)"
        t1, t2 = "Velocidad de los puntos", "Aceleración de los puntos"
        lab = lambda s: s[0]
    else:
        series = [(f"{n} ({sw['tipos'][n]})", sw["W"][n], sw["AL"][n]) for n in sw["bodies"]]
        series = [s for s in series if np.nanmax(np.where(ok, np.abs(s[1]), 0)) > 1e-9
                  or np.nanmax(np.where(ok, np.abs(s[2]), 0)) > 1e-9]
        y1, y2 = "ω  (rad/s, + antihorario)", "α  (rad/s², + antihorario)"
        t1, t2 = "Velocidad angular de los eslabones", "Aceleración angular de los eslabones"
        lab = lambda s: s[0]
    cmap = fig.gca().get_figure().dpi and None
    import matplotlib
    colores = matplotlib.colormaps["tab10"].colors
    for i, s in enumerate(series):
        c = colores[i % len(colores)]
        ax1.plot(x, s[1], color=c, lw=1.8, label=lab(s))
        ax2.plot(x, s[2], color=c, lw=1.8, label=lab(s))
    for ax, y, t in ((ax1, y1, t1), (ax2, y2, t2)):
        ax.set_ylabel(y)
        ax.set_title(t, fontsize=12)
        ax.grid(True, ls=":", lw=0.5, alpha=0.7)
        ax.axhline(0, color="0.6", lw=0.7)
    ax2.set_xlabel(sw["x_label"])
    if series:
        ax1.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=9, frameon=False)
    if sw["avisos"]:
        fig.text(0.5, 0.005, "⚠ " + sw["avisos"][0], fontsize=8.5, color="#b45f06", ha="center", va="bottom")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    return fig


def csv_barrido(sw, ruta):
    cols = ["entrada", "calculado"]
    for q in sw["pts"]:
        cols += [f"x_{q}", f"y_{q}", f"Vx_{q}", f"Vy_{q}", f"|V|_{q}", f"ax_{q}", f"ay_{q}", f"|a|_{q}"]
    for n in sw["bodies"]:
        cols += [f"omega_{n}", f"alfa_{n}"]
    with open(ruta, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for i, xv in enumerate(sw["x"]):
            row = [f"{xv:.6g}", int(sw["ok"][i])]
            for q in sw["pts"]:
                p, v, a = sw["pos"][q][i], sw["V"][q][i], sw["A"][q][i]
                row += [f"{p[0]:.6g}", f"{p[1]:.6g}", f"{v[0]:.6g}", f"{v[1]:.6g}", f"{math.hypot(*v):.6g}",
                        f"{a[0]:.6g}", f"{a[1]:.6g}", f"{math.hypot(*a):.6g}"]
            for n in sw["bodies"]:
                row += [f"{sw['W'][n][i]:.6g}", f"{sw['AL'][n][i]:.6g}"]
            w.writerow(row)
