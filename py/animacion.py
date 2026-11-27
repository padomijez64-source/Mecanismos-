#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ANIMACIÓN DEL MOVIMIENTO  (complemento de mecanismos.py / cinematica.py / barrido.py)

Toma el resultado de un barrido de posición (barrido.barrer) y lo reproduce como una película del mecanismo:

   · los eslabones se mueven (barras, manivelas, placas, correderas, collarines y engranes)
   · trayectorias de los puntos (curvas de acoplador): el camino completo que recorre cada punto
   · vectores de velocidad y de aceleración de los puntos, a escala, mientras se mueve
   · gráfica en vivo de |V| y |a| de un punto contra el ángulo (o el desplazamiento) de entrada, con un marcador
   · avisos en las posiciones donde el mecanismo no se puede resolver (punto muerto / posición singular)

Dos formas de usarlo:
   · en la ventana (cinematica.py lo conecta a la pestaña «Animación»): Animador(...).dibujar(i) dibuja el cuadro i
   · para guardar un GIF:   animacion.guardar_gif(m, sw, "movimiento.gif")

Todo el dibujo se hace con matplotlib (sin instalar nada más); el GIF se escribe con Pillow, que ya
viene con matplotlib.
"""
import math

import numpy as np

import cinematica as K
import mecanismos as M


class AnimacionError(Exception):
    """No se puede animar (mensaje listo para mostrar)."""


COL_TRAY = "#7f8fb0"
COL_V = "#d6336c"
COL_A = "#1c7ed6"
COL_AVISO = "#c92a2a"


def _u(ang_deg):
    a = math.radians(ang_deg)
    return (math.cos(a), math.sin(a))


class Animador:
    """Prepara los dibujos de un mecanismo en una figura de matplotlib y dibuja cualquier cuadro del barrido."""

    def __init__(self, m, sw, fig, punto=None, trayectorias=True, ver_v=False, ver_a=False, con_grafica=True):
        self.m, self.sw, self.fig = m, sw, fig
        pts = [q for q in sw["pts"] if np.isfinite(sw["pos"][q][:, 0]).any()]
        if not pts:
            raise AnimacionError("El barrido no tiene posiciones calculadas.")
        valid = np.ones(len(sw["x"]), bool)
        for q in pts:
            valid &= np.isfinite(sw["pos"][q][:, 0])
        self.frames = np.flatnonzero(valid)
        if len(self.frames) < 2:
            raise AnimacionError("Hacen falta al menos 2 posiciones calculadas para animar.")
        self.pts = pts
        self.P0 = {q: tuple(m.points[q]) for q in m.points}
        self.fijos = [q for q in pts if q in m.fixed]
        self.moviles = [q for q in pts if q not in m.fixed]
        # tamaño de los símbolos
        allx = np.concatenate([sw["pos"][q][self.frames, 0] for q in pts])
        ally = np.concatenate([sw["pos"][q][self.frames, 1] for q in pts])
        self.xlim = (float(allx.min()), float(allx.max()))
        self.ylim = (float(ally.min()), float(ally.max()))
        for d in m.links.values():                                    # la leva y el rodillo también ocupan espacio
            ext = []
            if d["type"] == "leva":
                ext = [(d["c1"], d["r1"]), (d.get("c2"), d.get("r2") or 0.0)]
            elif d["type"] == "rodillo":
                ext = [(d["pt"], d["r"])]
            elif d["type"] == "disco":
                ext = [(d["center"], d["r"])]
            for c_, r_ in ext:
                if c_ in pts:
                    pc_ = sw["pos"][c_][self.frames]
                    self.xlim = (min(self.xlim[0], float(pc_[:, 0].min()) - r_), max(self.xlim[1], float(pc_[:, 0].max()) + r_))
                    self.ylim = (min(self.ylim[0], float(pc_[:, 1].min()) - r_), max(self.ylim[1], float(pc_[:, 1].max()) + r_))
        self.span = max(self.xlim[1] - self.xlim[0], self.ylim[1] - self.ylim[0], 1e-9)
        self.s = self.span * 0.03
        self.ver_v, self.ver_a, self.trayectorias = ver_v, ver_a, trayectorias
        # punto de la gráfica: el que más cambia su velocidad durante el movimiento (si no se elige otro)
        ok = sw["ok"]
        var = {}
        for q in self.moviles:
            if ok.any():
                vm = np.hypot(*sw["V"][q][ok].T)
                am = np.hypot(*sw["A"][q][ok].T)
                var[q] = float(np.nanmax(vm) - np.nanmin(vm)) + 1e-3 * float(np.nanmax(am) - np.nanmin(am))
            else:
                var[q] = 0.0
        self.punto = punto if punto in self.moviles else (max(var, key=var.get) if var else pts[0])
        self.con_grafica = con_grafica and bool(self.moviles)
        self._armar()

    # ------------------------------------------------------------------------------------------ preparación
    def _pos(self, q, i):
        p = self.sw["pos"][q][i]
        return (float(p[0]), float(p[1]))

    def _armar(self):
        m, fig, s = self.m, self.fig, self.s
        from matplotlib.patches import Circle, Polygon
        fig.clear()
        if self.con_grafica:
            gs = fig.add_gridspec(2, 1, height_ratios=[3.2, 1.25], hspace=0.28, left=0.07, right=0.975, top=0.94,
                                  bottom=0.08)
            ax = fig.add_subplot(gs[0])
            ax2 = fig.add_subplot(gs[1])
        else:
            ax = fig.add_subplot(111)
            ax2 = None
        self.ax, self.ax2 = ax, ax2
        pad = 0.09 * self.span + 3 * s
        ax.plot([self.xlim[0] - pad, self.xlim[1] + pad], [self.ylim[0] - pad, self.ylim[1] + pad], lw=0, alpha=0)
        ax.margins(0)                                                 # encuadre: solo lo que recorre el mecanismo
        ax.set_aspect("equal", adjustable="datalim")
        ax.grid(True, ls=":", lw=0.4, alpha=0.5)
        ax.set_xlabel(f"x ({m.unit})")
        ax.set_ylabel(f"y ({m.unit})")
        P0 = self.P0

        # --- guías de correderas y sentidos (fijas) ---
        for p0, th in m.sentidos:                                     # axline: recta infinita que NO amplía el encuadre
            u = _u(th)
            ax.axline(p0, (p0[0] + u[0], p0[1] + u[1]), color="0.6", lw=0.8, ls=(0, (8, 3, 1.5, 3)), zorder=0)

        # --- trayectorias completas ---
        self.tray = []
        if self.trayectorias:
            for q in self.moviles:
                pq = self.sw["pos"][q][self.frames]
                ln, = ax.plot(pq[:, 0], pq[:, 1], color=COL_TRAY, lw=1.0, ls="--", alpha=0.8, zorder=1)
                self.tray.append(ln)

        # --- elementos que se mueven ---
        self.segs = []          # (a, b, Line2D)
        self.plates = []        # (pts, Polygon)
        self.gears = []         # (centro, r, Circle, marcador Line2D, punto marcador | None)
        self.blocks = []        # (q, ang, Polygon, guía Line2D)  corredera
        self.collars = []       # (q, (a, b), Polygon)
        self.weldpts = []       # (a, b, local J, local E, Line2D)
        self.levas = []         # (d, Polygon)
        self.rodillos = []      # (q, Circle)
        self.arcos = []         # (q, centro, Polygon)
        for n in sorted(m.links):
            d = m.links[n]
            t = d["type"]
            if t in ("barra", "barra_acodada") and all(q in self.pts for q in d["pts"]):
                cad = self._cadena(d["pts"]) if t == "barra" else list(zip(d["pts"][:-1], d["pts"][1:]))
                for a, b in cad:        # la barra acodada se dibuja en el orden dado (H–K–G), no alineada
                    self.segs.append((a, b, ax.plot([], [], color="black", lw=2.4 if t == "barra" else 5.0,
                                                    solid_capstyle="round", zorder=3)[0]))
            elif t == "disco" and d["center"] in self.pts and d["r"] > 0:
                ci = Circle(P0[d["center"]], d["r"], facecolor="#6f8fd6", alpha=0.35, edgecolor="black", lw=1.6, zorder=2.5)
                ax.add_patch(ci)
                self.rodillos.append((d["center"], ci))
            elif t == "manivela" and d["pivot"] in self.pts:
                for e in d["ends"]:
                    if e in self.pts:
                        self.segs.append((d["pivot"], e, ax.plot([], [], color="black", lw=3.0,
                                                                solid_capstyle="round", zorder=3)[0]))
            elif t == "placa" and all(q in self.pts for q in d["pts"]):
                pl = Polygon([P0[q] for q in d["pts"]], closed=True, facecolor="#e9edf7", edgecolor="black", lw=2.0,
                             hatch="///", zorder=2)
                ax.add_patch(pl)
                self.plates.append((d["pts"], pl))
            elif t == "soldadura":
                a, b = d["bar"]
                if a in self.pts and b in self.pts:
                    self.segs.append((a, b, ax.plot([], [], color="black", lw=2.4, solid_capstyle="round", zorder=3)[0]))
                    pa, pb = P0[a], P0[b]
                    L = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) or 1.0
                    ux, uy = (pb[0] - pa[0]) / L, (pb[1] - pa[1]) / L

                    def loc(p):
                        dx, dy = p[0] - pa[0], p[1] - pa[1]
                        return (dx * ux + dy * uy, -dx * uy + dy * ux)
                    self.weldpts.append((a, b, loc(d["J"]), loc(d["E"]),
                                         ax.plot([], [], color="black", lw=2.4, solid_capstyle="round", zorder=3)[0]))
            elif t == "engrane" and d["center"] in self.pts:
                c = Circle(P0[d["center"]], d["r"], facecolor="#6f8fd6", alpha=0.22, edgecolor="black", lw=1.6,
                           zorder=0.6)
                ax.add_patch(c)
                marca = None
                for q in self.moviles:                       # un punto del engrane da la marca de giro
                    if q != d["center"] and math.hypot(P0[q][0] - P0[d["center"]][0],
                                                       P0[q][1] - P0[d["center"]][1]) <= d["r"] * 1.0001 + 1e-9:
                        marca = q
                        break
                ln, = ax.plot([], [], color="0.35", lw=1.0, ls="--", zorder=1)
                self.gears.append((d["center"], d["r"], c, ln, marca))
            elif t == "leva" and d["c1"] in self.pts and (not d.get("c2") or d["c2"] in self.pts):
                pl = Polygon([(0, 0)] * 3, closed=True, facecolor="#e8a838", alpha=0.32, edgecolor="black", lw=1.8,
                             zorder=0.7)
                ax.add_patch(pl)
                self.levas.append((d, pl))
            elif t == "rodillo" and d["pt"] in self.pts and d["r"] > 0:
                ci = Circle(P0[d["pt"]], d["r"], facecolor="#6f8fd6", alpha=0.35, edgecolor="black", lw=1.6, zorder=2.5)
                ax.add_patch(ci)
                self.rodillos.append((d["pt"], ci))
            elif t == "corredera_arco" and d["pt"] in self.pts and d["center"] in self.pts:
                c = P0[d["center"]]
                R = d["r"]
                allp = self.sw["pos"][d["pt"]][self.frames]
                angs = np.unwrap(np.arctan2(allp[:, 1] - c[1], allp[:, 0] - c[0]))
                a_lo, a_hi = float(angs.min()) - 0.25, float(angs.max()) + 0.25
                tt = np.linspace(a_lo, a_hi, 80)
                inn = [(c[0] + R * math.cos(x_), c[1] + R * math.sin(x_)) for x_ in tt]
                out_ = [(c[0] + (R + 1.6 * s) * math.cos(x_), c[1] + (R + 1.6 * s) * math.sin(x_)) for x_ in tt[::-1]]
                ax.add_patch(Polygon(inn + out_, closed=True, facecolor="white", edgecolor="none", hatch="////",
                                     lw=0, zorder=1))
                ax.plot([p_[0] for p_ in inn], [p_[1] for p_ in inn], color="black", lw=1.4, zorder=1.2)
                poly = Polygon([(0, 0)] * 4, closed=True, facecolor="white", edgecolor="black", lw=1.6, zorder=4)
                ax.add_patch(poly)
                self.arcos.append((d["pt"], d["center"], poly))
            elif t in ("corredera", "corredera_guiada") and d["pt"] in self.pts:
                poly = Polygon([(0, 0)] * 4, closed=True, facecolor="white", edgecolor="black", lw=1.6, zorder=4)
                ax.add_patch(poly)
                self.blocks.append((d["pt"], d["angle"], poly))
            elif t == "collarin" and d["pt"] in self.pts:
                poly = Polygon([(0, 0)] * 4, closed=True, facecolor="white", edgecolor="black", lw=1.4, zorder=4)
                ax.add_patch(poly)
                self.collars.append((d["pt"], d["bar"], poly))
        for c_ in m.extra_collars:
            if c_["pt"] in self.pts and all(q in self.pts for q in c_["bar"]):
                poly = Polygon([(0, 0)] * 4, closed=True, facecolor="white", edgecolor="black", lw=1.4, zorder=4)
                ax.add_patch(poly)
                self.collars.append((c_["pt"], tuple(c_["bar"]), poly))
        # apoyos fijos (triángulo)
        for q in self.fijos:
            p = P0[q]
            u = _u(m.support_dir.get(q, 270.0))
            nn = (-u[1], u[0])

            def at(a, b, p=p, u=u, nn=nn):
                return (p[0] + (a * u[0] + b * nn[0]) * s, p[1] + (a * u[1] + b * nn[1]) * s)
            if q in {bq for bq, _a, _p in self.blocks}:
                continue
            if q in {c_ for _q, c_, _p in self.arcos}:
                for dx_, dy_ in ((1, 0), (0, 1)):                      # centro de guía circular: una cruz
                    ax.plot([p[0] - 1.2 * s * dx_, p[0] + 1.2 * s * dx_], [p[1] - 1.2 * s * dy_, p[1] + 1.2 * s * dy_],
                            color="black", lw=1.2, zorder=2)
                continue
            ax.add_patch(Polygon([p, at(1.7, -1.0), at(1.7, 1.0)], closed=True, facecolor="white", edgecolor="black",
                                 lw=1.5, zorder=2))
            ax.add_patch(Polygon([at(1.7, -1.6), at(1.7, 1.6), at(2.2, 1.6), at(2.2, -1.6)], closed=True,
                                 facecolor="none", edgecolor="black", hatch="////", lw=0.5, zorder=1))
        # articulaciones y nombres
        self.joints = ax.plot([], [], "o", ms=7, mfc="white", mec="black", mew=1.5, zorder=6, ls="")[0]
        self.nombres = {q: ax.text(0, 0, q, fontsize=11, fontstyle="italic", fontweight="bold", zorder=8,
                                   ha="left", va="bottom") for q in self.pts}
        # vectores
        from matplotlib.patches import FancyArrowPatch
        self.flechas_v, self.flechas_a = {}, {}
        for q in self.moviles:
            fv = FancyArrowPatch((0, 0), (0, 0), arrowstyle="-|>", mutation_scale=14, color=COL_V, lw=2.0, zorder=9)
            fa = FancyArrowPatch((0, 0), (0, 0), arrowstyle="-|>", mutation_scale=14, color=COL_A, lw=2.0, zorder=9)
            fv.set_visible(False); fa.set_visible(False)
            ax.add_patch(fv); ax.add_patch(fa)
            self.flechas_v[q], self.flechas_a[q] = fv, fa
        ok = self.sw["ok"]
        vmax = max([float(np.nanmax(np.hypot(*self.sw["V"][q][ok].T))) for q in self.moviles] + [1e-12]) if ok.any() else 1e-12
        amax = max([float(np.nanmax(np.hypot(*self.sw["A"][q][ok].T))) for q in self.moviles] + [1e-12]) if ok.any() else 1e-12
        self.kv = 0.16 * self.span / vmax
        self.ka = 0.16 * self.span / amax
        # textos
        self.titulo = ax.set_title("", fontsize=12)
        self.aviso = ax.text(0.5, 0.985, "", transform=ax.transAxes, color=COL_AVISO, ha="center", va="top",
                             fontsize=11, fontweight="bold", zorder=20,
                             bbox=dict(boxstyle="round,pad=0.25", fc="white", ec=COL_AVISO, alpha=0.95))
        self.aviso.set_visible(False)
        # gráfica de |V| y |a| del punto elegido
        if ax2 is not None:
            self._armar_grafica()

    def _cadena(self, pts):
        o = M.bar_order(self.P0, pts)
        return list(zip(o[:-1], o[1:]))

    def _armar_grafica(self):
        ax2, sw, q = self.ax2, self.sw, self.punto
        x = sw["x"]
        ok = sw["ok"]
        v = np.where(ok, np.hypot(*sw["V"][q].T), np.nan)
        a = np.where(ok, np.hypot(*sw["A"][q].T), np.nan)
        u = self.m.unit
        ax2.clear()
        l1, = ax2.plot(x, v, color=COL_V, lw=1.8, label=f"|V{q}|  ({u}/s)")
        ax2.set_xlabel(sw["x_label"])
        ax2.set_ylabel(f"|V|  ({u}/s)", color=COL_V)
        ax2.tick_params(axis="y", labelcolor=COL_V)
        ax2.grid(True, ls=":", lw=0.4, alpha=0.6)
        ax3 = ax2.twinx()
        l2, = ax3.plot(x, a, color=COL_A, lw=1.8, label=f"|a{q}|  ({u}/s²)")
        ax3.set_ylabel(f"|a|  ({u}/s²)", color=COL_A)
        ax3.tick_params(axis="y", labelcolor=COL_A)
        ax2.set_title(f"Velocidad y aceleración del punto {q}", fontsize=10)
        self.ax3 = ax3
        self.cursor = ax2.axvline(x[self.frames[0]], color="0.2", lw=1.2)
        self.mark_v, = ax2.plot([], [], "o", color=COL_V, ms=7, zorder=5)
        self.mark_a, = ax3.plot([], [], "o", color=COL_A, ms=7, zorder=5)
        bad = np.flatnonzero(~ok)
        for i in bad:                                         # posiciones donde no se pudo calcular
            ax2.axvline(x[i], color=COL_AVISO, lw=0.6, alpha=0.35)
        ax2.set_xlim(float(np.min(x)), float(np.max(x)))
        vm, am = np.nanmax(v) if np.isfinite(v).any() else 0.0, np.nanmax(a) if np.isfinite(a).any() else 0.0
        ax2.set_ylim(0, 1.12 * vm if vm > 1e-9 else 1.0)
        ax3.set_ylim(0, 1.12 * am if am > 1e-9 else 1.0)

    def cambiar_punto(self, q):
        if q in self.moviles and q != self.punto:
            self.punto = q
            if self.ax2 is not None:
                self.ax3.remove()
                self._armar_grafica()

    # ------------------------------------------------------------------------------------------ dibujo
    def _rect(self, c, ang, a, b):
        u = _u(ang)
        n = (-u[1], u[0])
        return [(c[0] + sx * a * u[0] + sy * b * n[0], c[1] + sx * a * u[1] + sy * b * n[1])
                for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]

    def n_cuadros(self):
        return len(self.frames)

    def dibujar(self, k):
        """Dibuja el cuadro número k (0 … n_cuadros − 1) del barrido."""
        k = int(max(0, min(len(self.frames) - 1, k)))
        i = int(self.frames[k])
        sw, s = self.sw, self.s
        pos = {q: self._pos(q, i) for q in self.pts}
        for a, b, ln in self.segs:
            ln.set_data([pos[a][0], pos[b][0]], [pos[a][1], pos[b][1]])
        for pts, pl in self.plates:
            pl.set_xy([pos[q] for q in pts])
        for a, b, lj, le, ln in self.weldpts:
            ux, uy = pos[b][0] - pos[a][0], pos[b][1] - pos[a][1]
            L = math.hypot(ux, uy) or 1.0
            ux, uy = ux / L, uy / L
            J = (pos[a][0] + lj[0] * ux - lj[1] * uy, pos[a][1] + lj[0] * uy + lj[1] * ux)
            E = (pos[a][0] + le[0] * ux - le[1] * uy, pos[a][1] + le[0] * uy + le[1] * ux)
            ln.set_data([J[0], E[0]], [J[1], E[1]])
        for c, r, circ, ln, marca in self.gears:
            circ.center = pos[c]
            if marca:
                ln.set_data([pos[c][0], pos[marca][0]], [pos[c][1], pos[marca][1]])
        for q, ang, poly in self.blocks:
            poly.set_xy(self._rect(pos[q], ang, 1.5 * s, 1.0 * s))
        for q, c, poly in self.arcos:
            ang = math.degrees(math.atan2(pos[q][1] - self.P0[c][1], pos[q][0] - self.P0[c][0])) + 90.0
            poly.set_xy(self._rect(pos[q], ang, 1.5 * s, 1.0 * s))
        for d, pl in self.levas:
            c2 = pos[d["c2"]] if d.get("c2") else None
            pl.set_xy(K.perfil_leva(pos[d["c1"]], d["r1"], c2, d.get("r2") or 0.0, n=30))
        for q, ci in self.rodillos:
            ci.center = pos[q]
        for q, bar, poly in self.collars:
            a, b = bar
            ang = math.degrees(math.atan2(pos[b][1] - pos[a][1], pos[b][0] - pos[a][0]))
            poly.set_xy(self._rect(pos[q], ang, 1.3 * s, 0.7 * s))
        self.joints.set_data([p[0] for p in pos.values()], [p[1] for p in pos.values()])
        for q, tx in self.nombres.items():
            tx.set_position((pos[q][0] + 0.45 * s, pos[q][1] + 0.45 * s))
        ok = bool(sw["ok"][i])
        for q in self.moviles:
            fv, fa = self.flechas_v[q], self.flechas_a[q]
            if ok and self.ver_v:
                v = sw["V"][q][i]
                fv.set_positions(pos[q], (pos[q][0] + self.kv * v[0], pos[q][1] + self.kv * v[1]))
                fv.set_visible(math.hypot(*v) > 1e-9)
            else:
                fv.set_visible(False)
            if ok and self.ver_a:
                a = sw["A"][q][i]
                fa.set_positions(pos[q], (pos[q][0] + self.ka * a[0], pos[q][1] + self.ka * a[1]))
                fa.set_visible(math.hypot(*a) > 1e-9)
            else:
                fa.set_visible(False)
        for ln in self.tray:
            ln.set_visible(self.trayectorias)
        un = str(sw.get("unit_x", ""))
        self.titulo.set_text("Entrada: " + M.fmt(float(sw["x"][i])) + ("°" if un == "°" else " " + un))
        self.aviso.set_text("⚠ posición singular (punto muerto): no se pueden calcular V y a aquí" if not ok else "")
        self.aviso.set_visible(not ok)
        if self.ax2 is not None:
            xv = float(sw["x"][i])
            self.cursor.set_xdata([xv, xv])
            if ok:
                q = self.punto
                self.mark_v.set_data([xv], [math.hypot(*sw["V"][q][i])])
                self.mark_a.set_data([xv], [math.hypot(*sw["A"][q][i])])
            else:
                self.mark_v.set_data([], [])
                self.mark_a.set_data([], [])
        return i


# --------------------------------------------------------------------------------------------------------------
def guardar_gif(m, sw, ruta, fps=20, punto=None, trayectorias=True, ver_v=True, ver_a=False, ancho=800,
                cada=None, avance=None, bumeran=True):
    """Escribe un GIF animado. `cada` = usar un cuadro de cada N (para archivos más ligeros).
       `avance(k, n)` es opcional: se llama con el progreso."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    try:
        from PIL import Image
    except ImportError as e:
        raise AnimacionError("Falta la biblioteca Pillow (viene con matplotlib; instala con: pip install pillow).") from e
    if not str(ruta).lower().endswith(".gif"):
        ruta = str(ruta) + ".gif"
    fig = Figure(figsize=(9, 7.2), dpi=ancho / 9, facecolor="white")
    FigureCanvasAgg(fig)
    an = Animador(m, sw, fig, punto=punto, trayectorias=trayectorias, ver_v=ver_v, ver_a=ver_a)
    n = an.n_cuadros()
    paso = cada or max(1, int(math.ceil(n / 150)))                 # a lo más ~150 cuadros
    idx = list(range(0, n, paso))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    if bumeran and len(idx) > 2:                                   # ida y vuelta (sin repetir los extremos)
        idx = idx + idx[-2:0:-1]
    imgs = []
    for j, k in enumerate(idx):
        an.dibujar(k)
        fig.canvas.draw()
        buf = np.asarray(fig.canvas.buffer_rgba())
        imgs.append(Image.fromarray(buf[:, :, :3].copy()).convert("P", palette=Image.ADAPTIVE, colors=128))
        if avance:
            avance(j + 1, len(idx))
    try:
        imgs[0].save(ruta, save_all=True, append_images=imgs[1:], duration=int(1000 / fps), loop=0, optimize=False,
                     disposal=2)
    except OSError as e:
        raise AnimacionError(f"No se pudo escribir el GIF (¿está abierto en otro programa?): {e}") from e
    return ruta
