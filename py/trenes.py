# -*- coding: utf-8 -*-
"""
trenes.py  –  TRENES DE ENGRANES (ordinarios simples/compuestos y planetarios o epicicloidales)

Se arma el tren desde cero (engranes, quién engrana con quién, quién va en el mismo eje, brazo) y se dan los datos
conocidos (rpm de un engrane, de un brazo o "fijo").  El programa calcula las rpm de todos los elementos con el
mismo procedimiento que se ve en clase:

   · Trenes ORDINARIOS:   n_salida / n_entrada = e = ± (producto de impulsores) / (producto de impulsados)
   · Trenes PLANETARIOS:  fórmula de Willis   e = (n_L − n_brazo) / (n_F − n_brazo)
                          y análisis TABULAR en tres pasos (todo gira con el brazo / brazo fijo / suma).

Además de la fórmula, TODO se resuelve también con un sistema lineal general (una ecuación por cada contacto) y se
comprueba que las dos formas coincidan.

Modelo de datos (diccionarios sencillos, se guardan como .json):
   tren = {"engranes": {n: {"N": dientes, "tipo": "externo"|"interno", "eje": "A", "montaje": "bancada"|"brazo"}},
           "conexiones": [{"tipo": "engrane"|"unidos"|"cadena", "i": n, "j": n, "signo": "auto"|"+"|"-"}],
           "brazo": None | {"n": 3, "eje": "A"},          # eje = eje de giro del brazo (el de los engranes centrales)
           "datos": [{"elemento": n, "valor": rpm}],       # valor con signo: + antihorario, − horario; 0 = fijo
           "unidad": "rpm" | "rad/s"}
   · "engrane": los dientes de i y j se tocan.  Signo automático: externo–externo = −, externo–interno = +.
     En engranes cónicos, tornillo sin fin, etc. el signo sale del diagrama: se elige "+" o "−" a mano.
   · "unidos": i y j van fijos sobre el mismo eje (misma velocidad); pueden ser dos engranes, o un engrane y el brazo.
   · "cadena": cadena o banda entre dos ruedas (mismo sentido, n_j / n_i = N_i / N_j).
"""
import json
import math

import numpy as np


class TrenError(Exception):
    pass


FORMATO = "tren_engranes_v1"
COL_CCW = "#1c7ed6"
COL_CW = "#e8590c"
COL_FIJO = "#868e96"
FORMAS = ("recto", "cónico", "sinfín", "sinfín izq")
# posición del 2º elemento de una conexión respecto al 1º:  ángulo en el plano del dibujo (engrane/cadena)
# o lado sobre el eje (unidos: delante = hacia quien mira de frente, detrás = hacia el fondo)
ANGULOS = {"→": 0.0, "←": 180.0, "↑": 90.0, "↓": -90.0, "↗": 45.0, "↖": 135.0, "↘": -45.0, "↙": -135.0}
LADOS = {"delante": 1.0, "detrás": -1.0}
POSICIONES = ("auto",) + tuple(ANGULOS) + tuple(LADOS)


# ----------------------------------------------------------------------------------------------------------
#  0. Modelo, validación y archivos
# ----------------------------------------------------------------------------------------------------------
def nuevo():
    return {"engranes": {}, "conexiones": [], "brazo": None, "datos": [], "unidad": "rpm", "unidad_long": "cm"}


def copia(t):
    return cargar_dict(json.loads(json.dumps(_a_json(t))))


def _a_json(t):
    return {"formato": FORMATO, "engranes": {str(n): dict(g) for n, g in t["engranes"].items()},
            "conexiones": [dict(c) for c in t["conexiones"]], "brazo": dict(t["brazo"]) if t.get("brazo") else None,
            "datos": [dict(d) for d in t["datos"]], "unidad": t.get("unidad", "rpm"),
            "unidad_long": t.get("unidad_long", "cm")}


def cargar_dict(d):
    if not isinstance(d, dict) or d.get("formato") != FORMATO:
        raise TrenError("El archivo no es un tren de engranes de este programa.")
    t = nuevo()
    t["engranes"] = {int(n): dict(g) for n, g in d.get("engranes", {}).items()}
    t["conexiones"] = [dict(c) for c in d.get("conexiones", [])]
    t["brazo"] = dict(d["brazo"]) if d.get("brazo") else None
    t["datos"] = [dict(x) for x in d.get("datos", [])]
    t["unidad"] = d.get("unidad", "rpm")
    t["unidad_long"] = d.get("unidad_long", "cm")
    return t


def guardar(t, ruta):
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(_a_json(t), fh, ensure_ascii=False, indent=1)
    return ruta


def abrir(ruta):
    with open(ruta, encoding="utf-8") as fh:
        return cargar_dict(json.load(fh))


def elementos(t):
    """Números de todos los elementos que giran: engranes y brazo."""
    L = sorted(t["engranes"])
    if t.get("brazo"):
        L.append(t["brazo"]["n"])
    return L


def validar(t):
    """Lanza TrenError con un mensaje claro si algo está mal armado."""
    g = t["engranes"]
    if len(g) < 2:
        raise TrenError("Agrega al menos dos engranes.")
    for n, e in g.items():
        if not isinstance(e.get("N"), (int, float)) or e["N"] <= 0 or abs(e["N"] - round(e["N"])) > 1e-9:
            raise TrenError(f"El engrane {n} necesita un número de dientes entero y mayor que 0.")
        if e.get("tipo") not in ("externo", "interno"):
            raise TrenError(f"El engrane {n}: elige si es de dientes externos o internos.")
        if e.get("montaje") not in ("bancada", "brazo"):
            raise TrenError(f"El engrane {n}: elige si va montado en la bancada o en el brazo.")
        if e.get("forma", "recto") not in FORMAS:
            raise TrenError(f"El engrane {n}: forma desconocida.")
        if not str(e.get("eje", "")).strip():
            raise TrenError(f"El engrane {n} necesita una letra de eje (los engranes con la misma letra comparten eje).")
    b = t.get("brazo")
    if b:
        if b["n"] in g:
            raise TrenError(f"El número {b['n']} ya es de un engrane; el brazo necesita otro número.")
        if not str(b.get("eje", "")).strip():
            raise TrenError("El brazo necesita su eje de giro (la letra del eje de los engranes centrales).")
        if not any(e["montaje"] == "bancada" and e["eje"] == b["eje"] for e in g.values()):
            raise TrenError(f"Ningún engrane central está en el eje {b['eje']} (el eje de giro del brazo).")
    elif any(e["montaje"] == "brazo" for e in g.values()):
        raise TrenError("Hay engranes montados en el brazo pero no agregaste el brazo.")
    elems = set(elementos(t))
    for c in t["conexiones"]:
        i, j = c["i"], c["j"]
        if c["tipo"] not in ("engrane", "unidos", "cadena"):
            raise TrenError(f"Conexión desconocida entre {i} y {j}.")
        if c.get("pos", "auto") not in POSICIONES:
            raise TrenError(f"La posición de la conexión {i}–{j} no es válida.")
        if i == j or i not in elems or j not in elems:
            raise TrenError(f"La conexión {i}–{j} no es válida (revisa los números).")
        if c["tipo"] in ("engrane", "cadena") and (i not in g or j not in g):
            raise TrenError(f"{'Engranar' if c['tipo'] == 'engrane' else 'Una cadena'} solo es posible entre engranes ({i}–{j}).")
        if c["tipo"] == "unidos" and i in g and j in g:
            if g[i]["eje"] != g[j]["eje"] or g[i]["montaje"] != g[j]["montaje"]:
                raise TrenError(f"Los engranes {i} y {j} están unidos: tienen que ir en el mismo eje "
                                f"(misma letra y mismo montaje).")
        if c["tipo"] == "engrane":
            if g[i]["montaje"] != g[j]["montaje"]:
                ci = g[i]["montaje"] == "brazo"
                cj = g[j]["montaje"] == "brazo"
                central = g[j] if ci else g[i]
                if not (ci != cj) or not b or central["eje"] != b["eje"]:
                    raise TrenError(f"Los engranes {i} y {j} engranan, pero uno está en el brazo y el otro no es "
                                    "un engrane central (en el eje del brazo).")
    for n_, e_ in g.items():
        if e_.get("D") is not None and (not isinstance(e_["D"], (int, float)) or e_["D"] <= 0):
            raise TrenError(f"El diámetro del engrane {n_} debe ser un número mayor que 0.")
    if t.get("unidad_long", "cm") not in LONG_CM:
        raise TrenError("Unidad de longitud desconocida.")
    for d_ in t["datos"]:
        if d_.get("unidad_v") and (d_["unidad_v"] not in VEL_CM_S or not radio_cm(t, d_["elemento"])):
            raise TrenError(f"El dato del elemento {d_['elemento']} es una velocidad lineal ({d_.get('unidad_v')}): "
                            "ese engrane necesita su diámetro D.")
    if not t["datos"]:
        raise TrenError("Falta un dato: las rpm de algún engrane o del brazo (0 si está fijo).")
    for d in t["datos"]:
        if d["elemento"] not in elems:
            raise TrenError(f"El dato del elemento {d['elemento']}: ese número no existe.")
    vistos = [d["elemento"] for d in t["datos"]]
    if len(set(vistos)) != len(vistos):
        raise TrenError("Hay dos datos para el mismo elemento.")


# ----------------------------------------------------------------------------------------------------------
#  1. Relaciones entre elementos
# ----------------------------------------------------------------------------------------------------------
def _forma(e):
    f = e.get("forma", "recto")
    return "sinfín" if f.startswith("sinfín") else f


def _mano(e):
    return -1 if e.get("forma", "recto").endswith("izq") else 1


def signo_contacto(t, c):
    """(+1/−1, texto) de la relación de sentidos entre las ruedas i y j de la conexión c."""
    g = t["engranes"]
    i, j = c["i"], c["j"]
    if c["tipo"] == "cadena":
        return +1, "cadena/banda: mismo sentido (+)"
    s = c.get("signo", "auto")
    if s == "+":
        return +1, "signo elegido por el diagrama: +"
    if s == "-":
        return -1, "signo elegido por el diagrama: −"
    if _forma(g[i]) != "recto" or _forma(g[j]) != "recto":        # cónicos / sinfín: el signo sale de la geometría 3D
        try:
            k = layout3d(t)["signos"].get(frozenset((i, j)))
        except TrenError as ex:
            raise TrenError(f"No pude deducir el signo entre {i} y {j} con la geometría 3D ({ex}). "
                            "Elige el signo a mano (+ / −) en la conexión.")
        if k is None:
            raise TrenError(f"No pude deducir el signo entre {i} y {j}: elígelo a mano (+ / −) en la conexión.")
        return k, "signo por geometría 3D (regla de la mano derecha respecto a la flecha del eje dibujado)"
    ti, tj = g[i]["tipo"], g[j]["tipo"]
    if ti == tj == "externo":
        return -1, "externo–externo: giran en sentido contrario (−)"
    if "interno" in (ti, tj) and ti != tj:
        return +1, "externo–interno: giran en el mismo sentido (+)"
    return +1, "interno–interno (revisa)"


def _portador(t, i, j):
    """Elemento cuyo giro es la referencia del contacto i–j: el brazo si algún engrane va en el brazo, si no la bancada."""
    g = t["engranes"]
    if t.get("brazo") and "brazo" in (g[i]["montaje"], g[j]["montaje"]):
        return t["brazo"]["n"]
    return None


def contactos(t):
    """[(i, j, signo, portador, texto)] de engranes y cadenas."""
    L = []
    for c in t["conexiones"]:
        if c["tipo"] in ("engrane", "cadena"):
            s, txt = signo_contacto(t, c)
            L.append((c["i"], c["j"], s, _portador(t, c["i"], c["j"]), txt))
    return L


def unidos(t):
    return [(c["i"], c["j"]) for c in t["conexiones"] if c["tipo"] == "unidos"]


# ----------------------------------------------------------------------------------------------------------
#  2. Solución general (sistema lineal) – sirve para cualquier tren y para comprobar la fórmula
# ----------------------------------------------------------------------------------------------------------
LONG_CM = {"mm": 0.1, "cm": 1.0, "m": 100.0, "in": 2.54, "ft": 30.48}              # unidades de longitud → cm
VEL_CM_S = {"mm/s": 0.1, "cm/s": 1.0, "m/s": 100.0, "in/s": 2.54, "ft/s": 30.48}   # velocidades lineales → cm/s


def radio_cm(t, q):
    """Radio (cm) del engrane q a partir de su diámetro D (en la unidad de longitud del tren); None si no tiene."""
    D = t["engranes"].get(q, {}).get("D")
    if not D:
        return None
    return float(D) * LONG_CM.get(t.get("unidad_long", "cm"), 1.0) / 2.0


def dato_rpm(t, d):
    """rpm del dato d: directas (rpm, rad/s) o a partir de la velocidad periférica v = ω·r (necesita el diámetro D)."""
    if d.get("unidad_v"):
        r = radio_cm(t, d["elemento"])
        if not r:
            raise TrenError(f"El dato del elemento {d['elemento']} es una velocidad lineal: ese engrane necesita su diámetro D.")
        om = float(d["valor"]) * VEL_CM_S[d["unidad_v"]] / r                       # rad/s
        return om * 60.0 / (2 * math.pi)
    return a_rpm(float(d["valor"]), t.get("unidad", "rpm"))


def v_periferica(t, q, n_rpm, unidad="cm/s"):
    """Velocidad en el borde (con signo) del engrane q si tiene diámetro; None si no."""
    r = radio_cm(t, q)
    if r is None:
        return None
    return n_rpm * 2 * math.pi / 60.0 * r / VEL_CM_S[unidad]


def a_rpm(valor, unidad):
    return valor if unidad == "rpm" else valor * 60.0 / (2 * math.pi)


def de_rpm(valor, unidad):
    return valor if unidad == "rpm" else valor * 2 * math.pi / 60.0


def resolver(t):
    """Velocidades (rpm, + antihorario) de todos los elementos.  Devuelve un diccionario con 'n' y el análisis."""
    validar(t)
    elems = elementos(t)
    idx = {e: k for k, e in enumerate(elems)}
    g = t["engranes"]
    filas, rhs = [], []
    for i, j, s, port, _txt in contactos(t):
        f = np.zeros(len(elems))
        # N_j (n_j − n_c) − s N_i (n_i − n_c) = 0
        f[idx[j]] += g[j]["N"]
        f[idx[i]] -= s * g[i]["N"]
        if port is not None:
            f[idx[port]] += -g[j]["N"] + s * g[i]["N"]
        filas.append(f)
        rhs.append(0.0)
    for i, j in unidos(t):
        f = np.zeros(len(elems))
        f[idx[i]], f[idx[j]] = 1.0, -1.0
        filas.append(f)
        rhs.append(0.0)
    n_mec = len(filas)
    for d in t["datos"]:
        f = np.zeros(len(elems))
        f[idx[d["elemento"]]] = 1.0
        filas.append(f)
        rhs.append(dato_rpm(t, d))
    A, b = np.array(filas), np.array(rhs)
    sol, _res, rango, _sv = np.linalg.lstsq(A, b, rcond=None)
    # elementos determinados: los que no dependen de ninguna dirección libre
    _u, S, Vt = np.linalg.svd(A)
    nulo = Vt[np.sum(S > 1e-9):] if len(S) else Vt
    libres = [e for e in elems if nulo.size and np.max(np.abs(nulo[:, idx[e]])) > 1e-9]
    resid = float(np.max(np.abs(A @ sol - b))) if len(b) else 0.0
    if resid > 1e-6 * max(1.0, float(np.max(np.abs(b)))):
        raise TrenError("Los datos se contradicen con el tren (por ejemplo, un engrane fijo que también tiene rpm, o "
                        "dos datos que no son compatibles). Quita alguno de los datos.")
    if libres:
        raise TrenError("Con esos datos no se puede calcular todo el tren: faltan datos para "
                        + ", ".join(str(e) for e in libres) + ". Agrega las rpm de otro elemento (o 0 si está fijo).")
    n = {e: float(sol[idx[e]]) for e in elems}
    return {"n": n, "elems": elems, "rango": int(rango), "residuo": resid}


# ----------------------------------------------------------------------------------------------------------
#  3. Procedimiento "de clase"
# ----------------------------------------------------------------------------------------------------------
def _g(x, nd=4):
    if abs(x) < 1e-9:
        return "0"
    s = f"{x:.{nd}g}"
    return s


def _sentido(v):
    return "fijo" if abs(v) < 1e-9 else ("antihorario ↺" if v > 0 else "horario ↻")


def _aristas(t, sin_brazo_en=None):
    """Aristas de propagación: (i, j, factor, texto, tipo).  factor = n_j relativo / n_i relativo."""
    g = t["engranes"]
    A = []
    for c in t["conexiones"]:
        i, j = c["i"], c["j"]
        if c["tipo"] == "unidos":
            A.append((i, j, 1.0, "unidos", "unidos"))
            A.append((j, i, 1.0, "unidos", "unidos"))
        else:
            s, _ = signo_contacto(t, c)
            A.append((i, j, s * g[i]["N"] / g[j]["N"], f"{'−' if s < 0 else '+'}N{i}/N{j}", c["tipo"]))
            A.append((j, i, s * g[j]["N"] / g[i]["N"], f"{'−' if s < 0 else '+'}N{j}/N{i}", c["tipo"]))
    return A


def _camino(t, a, b, permitidos=None):
    """Camino a→b por contactos y ejes comunes; lista de aristas (i, j, factor, texto, tipo) o None."""
    ady = {}
    for e in _aristas(t):
        if permitidos is not None and (e[0] not in permitidos or e[1] not in permitidos):
            continue
        ady.setdefault(e[0], []).append(e)
    previo = {a: None}
    cola = [a]
    while cola:
        x = cola.pop(0)
        if x == b:
            break
        for e in ady.get(x, []):
            if e[1] not in previo:
                previo[e[1]] = e
                cola.append(e[1])
    if b not in previo:
        return None
    L = []
    x = b
    while previo[x] is not None:
        L.append(previo[x])
        x = previo[x][0]
    return L[::-1]


def _valor_e(camino):
    e = 1.0
    for _i, _j, f, _tx, tp in camino:
        e *= f
    return e


def _texto_e(t, camino):
    """Fórmula de e con números: (−N2/N3)(+N4/N5)…"""
    g = t["engranes"]
    P = []
    for i, j, f, tx, tp in camino:
        if tp == "unidos":
            continue
        P.append(f"({'−' if f < 0 else '+'}{g[i]['N']}/{g[j]['N']})")
    return "".join(P) if P else "1"


def _centrales(t):
    b = t.get("brazo")
    if not b:
        return []
    return sorted(n for n, e in t["engranes"].items() if e["montaje"] == "bancada" and e["eje"] == b["eje"])


def procedimiento(t, res=None):
    """Texto con el procedimiento (como en clase) y, al final, la tabla de resultados."""
    res = res or resolver(t)
    n = res["n"]
    u = t.get("unidad", "rpm")
    g = t["engranes"]
    b = t.get("brazo")
    L = ["TREN DE ENGRANES", "=" * 100, ""]
    conocidos = {d["elemento"]: dato_rpm(t, d) for d in t["datos"]}
    L.append("DATOS")
    ul = t.get("unidad_long", "cm")
    for d in t["datos"]:
        v = dato_rpm(t, d)
        nom = f"brazo {d['elemento']}" if b and d["elemento"] == b["n"] else f"engrane {d['elemento']}"
        if d.get("unidad_v"):
            D = g[d["elemento"]]["D"]
            L.append(f"   Velocidad periférica del {nom}: v = {_g(d['valor'])} {d['unidad_v']},  diámetro D = {_g(D)} {ul}")
            L.append(f"      ω = v / (D/2) = {_g(d['valor'] * VEL_CM_S[d['unidad_v']])} cm/s / {_g(radio_cm(t, d['elemento']))} cm"
                     f" = {_g(v * 2 * math.pi / 60)} rad/s = {_g(v)} rpm   {_sentido(v)}")
        else:
            L.append(f"   n{d['elemento']} ({nom}) = {_g(v)} rpm   {_sentido(v)}"
                     + ("   (+ = antihorario, − = horario)" if d is t["datos"][0] else ""))
    L += ["", "ENGRANES"]
    for k in sorted(g):
        e = g[k]
        L.append(f"   {k}:  N = {e['N']} dientes,{'  D = ' + _g(e['D']) + ' ' + ul + ',' if e.get('D') else ''}  dientes {e['tipo']}s,  eje {e['eje']},  montado en la "
                 f"{'bancada' if e['montaje'] == 'bancada' else 'brazo ' + str(b['n'])}")
    if b:
        L.append(f"   brazo {b['n']}: gira sobre el eje {b['eje']} (el de los engranes centrales {', '.join(map(str, _centrales(t)))})")
    L += ["", "CONTACTOS"]
    for i, j, s, port, txt in contactos(t):
        L.append(f"   {i}–{j}:  {txt}")
    for i, j in unidos(t):
        L.append(f"   {i}–{j}:  unidos en el mismo eje (n{i} = n{j})")
    L.append("")
    if not b:
        L += _proc_ordinario(t, res, conocidos)
    else:
        L += _proc_planetario(t, res, conocidos)
    vel_u = next((d["unidad_v"] for d in t["datos"] if d.get("unidad_v")), "cm/s")
    L += ["", "RESULTADOS", "-" * 100,
          f"   {'Elemento':<14}{'N':>6}   {'rpm':>12}   {'rad/s':>12}   {'sentido':<14}" + (f"   v periférica" if any(e_.get("D") for e_ in g.values()) else ""), ]
    for e in res["elems"]:
        nom = f"brazo {e}" if b and e == b["n"] else f"engrane {e}"
        N = g[e]["N"] if e in g else ""
        vp = v_periferica(t, e, n[e], vel_u) if e in g else None
        L.append(f"   {nom:<14}{N!s:>6}   {_g(n[e], 5):>12}   {_g(n[e] * 2 * math.pi / 60, 5):>12}   {_sentido(n[e]):<14}"
                 + (f"   {_g(vp, 5)} {vel_u}" if vp is not None else ""))
    L += ["", f"COMPROBACIÓN: el sistema general de ecuaciones (una por contacto) da lo mismo "
              f"(residuo {res['residuo']:.1e})."]
    return "\n".join(L)


def _proc_ordinario(t, res, conocidos):
    g = t["engranes"]
    n = res["n"]
    L = ["PROCEDIMIENTO  (tren ordinario: todos los ejes están fijos a la bancada)", "-" * 100,
         "   Cada contacto: n_siguiente = n_anterior · (± N_impulsor / N_impulsado).  El signo es − si los dos",
         "   engranes tienen dientes externos (giran al revés) y + si uno es interno.  Los engranes unidos en el",
         "   mismo eje giran igual.", ""]
    ent = next(iter(conocidos))
    # recorrido desde el engrane de entrada
    visto = {ent}
    cola = [ent]
    pasos = []
    ady = {}
    for e in _aristas(t):
        ady.setdefault(e[0], []).append(e)
    while cola:
        x = cola.pop(0)
        for e in ady.get(x, []):
            if e[1] not in visto:
                visto.add(e[1])
                cola.append(e[1])
                pasos.append(e)
    for i, j, f, tx, tp in pasos:
        if tp == "unidos":
            L.append(f"   n{j} = n{i} = {_g(n[i])} rpm        (unidos en el mismo eje)")
        else:
            L.append(f"   n{j} = n{i} · ({tx}) = {_g(n[i])} · ({_g(f, 5)}) = {_g(n[j])} rpm   {_sentido(n[j])}")
    # valor del tren hasta el último engrane alcanzado
    sal = [e for e in res["elems"] if e != ent and e in g]
    if sal:
        ult = pasos[-1][1] if pasos[-1][1] in g else sal[-1]
        cam = _camino(t, ent, ult)
        if cam:
            e = _valor_e(cam)
            L += ["", f"VALOR DEL TREN  (primero = {ent}, último = {ult})",
                  f"   e = n{ult} / n{ent} = {_texto_e(t, cam)} = {_g(e, 6)}",
                  f"   e = (producto de dientes de los impulsores) / (producto de dientes de los impulsados)",
                  f"   n{ult} = e · n{ent} = {_g(e, 6)} · {_g(n[ent])} = {_g(n[ult])} rpm   {_sentido(n[ult])}",
                  f"   e {'>' if abs(e) > 1 else '<'} 1:  el tren {'multiplica' if abs(e) > 1 else 'reduce'} la velocidad;  "
                  f"el último {'gira en el mismo sentido' if e > 0 else 'gira en sentido contrario'} que el primero."]
    return L


def _proc_planetario(t, res, conocidos):
    g = t["engranes"]
    b = t["brazo"]
    n = res["n"]
    ab = b["n"]
    cent = _centrales(t)
    L = ["PROCEDIMIENTO  (tren planetario / epicicloidal)", "-" * 100,
         f"   Brazo {ab}; engranes centrales (mismo eje que el brazo): {', '.join(map(str, cent))};  "
         f"planetarios (montados en el brazo): "
         f"{', '.join(str(k) for k in sorted(g) if g[k]['montaje'] == 'brazo') or '—'}.", ""]
    # ---- fórmula de Willis entre pares de engranes centrales
    L += ["FÓRMULA DE WILLIS      e = (n_último − n_brazo) / (n_primero − n_brazo)",
          "   (se calcula e como si el brazo estuviera fijo: producto de ± impulsores / impulsados entre el primero y el último)", ""]
    if len(cent) < 2:
        L.append("   (hay un solo engrane central: se usa solo el análisis tabular)")
    sol = dict(conocidos)
    if b["n"] in [x for x in sol]:
        pass
    pend = []
    if len(cent) >= 2:
        F = next((c for c in cent if c in sol), cent[0])
        otros = [c for c in cent if c != F]
        pend = [(F, Lx) for Lx in otros]
    permit = set(cent) | {k for k in g if g[k]["montaje"] == "brazo"}
    usadas = 0
    prog = True
    while pend and prog:
        prog = False
        for (F, Lx) in list(pend):
            cam = _camino(t, F, Lx, permit)
            if cam is None:
                pend.remove((F, Lx)); prog = True
                continue
            e = _valor_e(cam)
            nF, nL, na = sol.get(F), sol.get(Lx), sol.get(ab)
            desc = [x for x, v in ((F, nF), (Lx, nL), (ab, na)) if v is None]
            if len(desc) != 1:
                continue
            usadas += 1
            L.append(f"   Tren {F} → {Lx}  (brazo fijo):   e = {_texto_e(t, cam)} = {_g(e, 6)}")
            L.append(f"        e = (n{Lx} − n{ab}) / (n{F} − n{ab})")
            if desc[0] == ab:
                na = (nL - e * nF) / (1 - e)
                L.append(f"        n{ab} = (n{Lx} − e·n{F}) / (1 − e) = ({_g(nL)} − ({_g(e, 6)})({_g(nF)})) / (1 − ({_g(e, 6)})) = {_g(na)} rpm   {_sentido(na)}")
                sol[ab] = na
            elif desc[0] == Lx:
                nL = na + e * (nF - na)
                L.append(f"        n{Lx} = n{ab} + e (n{F} − n{ab}) = {_g(na)} + ({_g(e, 6)})({_g(nF)} − {_g(na)}) = {_g(nL)} rpm   {_sentido(nL)}")
                sol[Lx] = nL
            else:
                if abs(e) < 1e-12:
                    continue
                nF = na + (nL - na) / e
                L.append(f"        n{F} = n{ab} + (n{Lx} − n{ab}) / e = {_g(na)} + ({_g(nL)} − {_g(na)}) / ({_g(e, 6)}) = {_g(nF)} rpm   {_sentido(nF)}")
                sol[F] = nF
            pend.remove((F, Lx))
            prog = True
    if not usadas and len(cent) >= 2:
        L.append("   (con estos datos la fórmula de Willis no deja una sola incógnita; el resultado sale del sistema general)")
    # ---- análisis tabular (tres pasos) – se hace con el primer central que tenga dato, si hay brazo conocido
    na_ = n[ab]
    ref = next((c for c in cent if c in conocidos), cent[0] if cent else None)
    if ref is not None:
        L += ["", "ANÁLISIS TABULAR  (tres pasos)",
              f"   Paso 1.  Todo el tren se bloquea con el brazo y gira {_g(na_)} rpm (la velocidad del brazo): todos los elementos valen {_g(na_)}.",
              f"   Paso 2.  Se fija el brazo y se gira el engrane {ref} lo que falta para llegar a su velocidad real: "
              f"n{ref} − n{ab} = {_g(n[ref])} − {_g(na_)} = {_g(n[ref] - na_)} rpm.  Los demás engranes se calculan como tren ordinario.",
              "   Paso 3.  Se suman las vueltas de cada engrane en los pasos 1 y 2: son las rpm reales."]
        rel = {ref: n[ref] - na_}
        cola = [ref]
        ady = {}
        for e in _aristas(t):
            ady.setdefault(e[0], []).append(e)
        while cola:
            x = cola.pop(0)
            for i, j, f, tx, tp in ady.get(x, []):
                if j not in rel and j != ab:
                    rel[j] = rel[i] * f
                    cola.append(j)
        L += ["", f"   {'Elemento':<12}{'Paso 1':>12}{'Paso 2':>14}{'Paso 3 (suma)':>16}"]
        L.append(f"   {'brazo ' + str(ab):<12}{_g(na_):>12}{'0':>14}{_g(na_):>16}")
        for k in sorted(g):
            r2 = rel.get(k)
            if r2 is None:
                continue
            L.append(f"   {'engrane ' + str(k):<12}{_g(na_):>12}{_g(r2):>14}{_g(na_ + r2):>16}")
            if abs(na_ + r2 - n[k]) > 1e-6 * max(1.0, abs(n[k])):
                L.append("      ⚠ esta fila no coincide con el sistema general (revisa signos o contactos)")
    return L


# ----------------------------------------------------------------------------------------------------------
#  4. Dibujo del tren
# ----------------------------------------------------------------------------------------------------------
def _radios(t):
    return {n: e["N"] / 2.0 for n, e in t["engranes"].items()}            # módulo 1: r = N/2


def _clave_eje(t, n):
    e = t["engranes"][n]
    return (e["montaje"], str(e["eje"]))


def _disposicion(t):
    """Posición (x, y) de cada eje, repartida para que los engranes que engranan queden tangentes."""
    g = t["engranes"]
    r = _radios(t)
    ejes = {}
    for n in sorted(g):
        ejes.setdefault(_clave_eje(t, n), []).append(n)
    pos = {}
    b = t.get("brazo")
    inicio = ("bancada", str(b["eje"])) if b else _clave_eje(t, sorted(g)[0])
    pos[inicio] = (0.0, 0.0)
    ady = {}
    for c in t["conexiones"]:
        if c["tipo"] in ("engrane", "cadena"):
            h = ANGULOS.get(c.get("pos", "auto"))
            ady.setdefault(_clave_eje(t, c["i"]), []).append((c["i"], c["j"], c["tipo"], h))
            ady.setdefault(_clave_eje(t, c["j"]), []).append((c["j"], c["i"], c["tipo"], None if h is None else h + 180.0))
    dir_prev = {inicio: 0.0}
    cola = [inicio]
    ang_cand = [0, 180, 60, -60, 120, -120, 90, -90, 30, -30, 150, -150]

    def libre(centro, n_nuevo, clave_nuevo):
        for k2, c2 in pos.items():
            if k2 == clave_nuevo:
                continue
            for m2 in ejes[k2]:
                if g[m2]["tipo"] == "interno" or g[n_nuevo]["tipo"] == "interno":
                    continue
                if math.hypot(centro[0] - c2[0], centro[1] - c2[1]) < r[n_nuevo] + r[m2] - 0.3:
                    # permitir los que engranan con él (tangentes)
                    if any({n_nuevo, m2} == {c["i"], c["j"]} for c in t["conexiones"]):
                        continue
                    return False
        return True

    while cola:
        k = cola.pop(0)
        for (a, bgear, tp, hint) in ady.get(k, []):
            kb = _clave_eje(t, bgear)
            if kb in pos:
                continue
            ra, rb = r[a], r[bgear]
            if tp == "cadena":
                dist = ra + rb + 6.0
            elif "interno" in (g[a]["tipo"], g[bgear]["tipo"]):
                dist = abs(ra - rb)
            else:
                dist = ra + rb
            pref = dir_prev.get(k, 0.0)
            cand = [pref] + [a_ for a_ in ang_cand if a_ != pref]
            if hint is not None:                                  # el usuario eligió la dirección: se respeta
                cand = [hint]
            elegido = None
            for ang in cand:
                p = (pos[k][0] + dist * math.cos(math.radians(ang)), pos[k][1] + dist * math.sin(math.radians(ang)))
                if hint is not None or libre(p, bgear, kb):
                    elegido = (ang, p)
                    break
            if elegido is None:
                ang = pref
                elegido = (ang, (pos[k][0] + dist * math.cos(math.radians(ang)),
                                 pos[k][1] + dist * math.sin(math.radians(ang))))
            dir_prev[kb] = elegido[0]
            pos[kb] = elegido[1]
            cola.append(kb)
    x_extra = max([p[0] for p in pos.values()] + [0.0]) + 30.0
    for k in ejes:                                                     # ejes sin contacto (solo unidos): a un lado
        if k not in pos:
            pos[k] = (x_extra, 0.0)
            x_extra += 30.0
    return pos, ejes


def fig_tren(t, res, fig):
    """Dibuja el tren con los engranes a escala (círculos primitivos), las rpm y el sentido de cada uno."""
    import matplotlib.patches as mp
    fig.clear()
    ax = fig.add_axes([0.03, 0.04, 0.94, 0.88])
    ax.set_aspect("equal")
    ax.axis("off")
    g = t["engranes"]
    r = _radios(t)
    pos, ejes = _disposicion(t)
    n = res["n"] if res else {}
    b = t.get("brazo")
    xs, ys = [], []
    fases = _fases(t, pos)

    def sentido_col(v):
        return COL_FIJO if abs(v) < 1e-9 else (COL_CCW if v > 0 else COL_CW)

    # brazo (detrás de todo)
    if b:
        c0 = pos[("bancada", str(b["eje"]))]
        for k, centro in pos.items():
            if k[0] == "brazo":
                ax.plot([c0[0], centro[0]], [c0[1], centro[1]], color="#adb5bd", lw=9, alpha=0.65,
                        solid_capstyle="round", zorder=1)
                ax.plot([c0[0], centro[0]], [c0[1], centro[1]], color="#6c757d", lw=1.2, zorder=1)
        v = n.get(b["n"])
        ax.add_patch(mp.Circle(c0, 2.2, fc="#868e96", ec="#343a40", zorder=9))
        mid = (c0[0] + 0.5 * (next((c[0] for k, c in pos.items() if k[0] == "brazo"), c0[0]) - c0[0]),
               c0[1] + 0.5 * (next((c[1] for k, c in pos.items() if k[0] == "brazo"), c0[1]) - c0[1]))
        tx = f"brazo {b['n']}" + (f"\n{_g(v)} rpm {_sentido(v)}" if v is not None else "")
        ax.text(mid[0], mid[1] - 2.8, tx, ha="center", va="top", fontsize=9, color="#343a40", zorder=10,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="#adb5bd", alpha=0.95))
    # engranes, de mayor a menor radio (los pequeños quedan encima)
    for k, lista in ejes.items():
        c = pos[k]
        for nn in sorted(lista, key=lambda q: -r[q]):
            e = g[nn]
            v = n.get(nn)
            col = sentido_col(v) if v is not None else "#4263eb"
            if e["tipo"] == "interno":
                ax.add_patch(mp.Wedge(c, r[nn] + 3.2, 0, 360, width=3.2, fc=col, alpha=0.20, ec=col, lw=1.2, zorder=2))
            else:
                ax.add_patch(mp.Circle(c, r[nn], fc=col, alpha=0.16, ec="none", zorder=2))
            P = perfil_dientes(e["N"], r[nn], e["tipo"] == "interno", fases.get(nn, 0.0))
            ax.plot(np.append(P[:, 0], P[0, 0]) + c[0], np.append(P[:, 1], P[0, 1]) + c[1], color=col, lw=1.1, zorder=3)
            ax.add_patch(mp.Circle(c, r[nn], fill=False, ec=col, lw=0.6, ls=":", zorder=3))
            # flecha de giro
            if v is not None and abs(v) > 1e-9:
                rr = 0.55 * r[nn] if e["tipo"] == "externo" else r[nn] * 0.9
                rr = max(rr, 1.6)
                th = np.linspace(math.radians(200), math.radians(-20) if v < 0 else math.radians(380), 40) if False else None
                a0, a1 = (math.radians(210), math.radians(-30)) if v < 0 else (math.radians(-30), math.radians(210))
                th = np.linspace(a0, a1, 40)
                ax.plot(c[0] + rr * np.cos(th), c[1] + rr * np.sin(th), color=col, lw=2.0, zorder=6)
                ax.annotate("", xy=(c[0] + rr * math.cos(a1), c[1] + rr * math.sin(a1)),
                            xytext=(c[0] + rr * math.cos(a1 - (0.15 if v > 0 else -0.15)),
                                    c[1] + rr * math.sin(a1 - (0.15 if v > 0 else -0.15))),
                            arrowprops=dict(arrowstyle="-|>", color=col, lw=2.0), zorder=6)
            xs += [c[0] - r[nn] - 4, c[0] + r[nn] + 4]
            ys += [c[1] - r[nn] - 4, c[1] + r[nn] + 4]
        # eje y soporte
        c = pos[k]
        ax.plot([c[0]], [c[1]], "o", color="#212529", ms=5, zorder=8)
        if k[0] == "bancada":
            ax.plot([c[0] - 1.8, c[0] + 1.8, c[0], c[0] - 1.8], [c[1] - 3.0, c[1] - 3.0, c[1] - 0.4, c[1] - 3.0],
                    color="#212529", lw=1.2, zorder=8)
            ax.plot([c[0] - 2.6, c[0] + 2.6], [c[1] - 3.0, c[1] - 3.0], color="#212529", lw=2.2, zorder=8)
    # etiquetas de cada engrane (en el borde, escalonadas)
    for k, lista in ejes.items():
        c = pos[k]
        for q, nn in enumerate(sorted(lista, key=lambda z: -r[z])):
            v = n.get(nn)
            ang = math.radians(115 + 38 * q)
            rr = r[nn] * (0.96 if g[nn]["tipo"] == "externo" else 1.0)
            txt = f"{nn}  (N={g[nn]['N']})" + (f"  D={_g(g[nn]['D'])} {t.get('unidad_long', 'cm')}" if g[nn].get("D") else "")
            if v is not None:
                txt += f"\n{_g(v)} rpm {_sentido(v)}"
            ax.text(c[0] + (rr + 2.4) * math.cos(ang), c[1] + (rr + 2.4) * math.sin(ang), txt, fontsize=8.5,
                    ha="center", va="center", zorder=10, color="#212529",
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=sentido_col(v) if v is not None else "#adb5bd",
                              alpha=0.95))
    # puntos de contacto y cadenas
    for c in t["conexiones"]:
        if c["tipo"] in ("engrane", "cadena"):
            a_, b_ = c["i"], c["j"]
            ca, cb = pos[_clave_eje(t, a_)], pos[_clave_eje(t, b_)]
            if c["tipo"] == "cadena":
                ax.plot([ca[0], cb[0]], [ca[1] + r[a_], cb[1] + r[b_]], "--", color="#495057", lw=1.2, zorder=4)
                ax.plot([ca[0], cb[0]], [ca[1] - r[a_], cb[1] - r[b_]], "--", color="#495057", lw=1.2, zorder=4)
            else:
                d = math.hypot(cb[0] - ca[0], cb[1] - ca[1]) or 1.0
                if "interno" in (g[a_]["tipo"], g[b_]["tipo"]):
                    big = a_ if g[a_]["tipo"] == "interno" else b_
                    cbig = ca if big == a_ else cb
                    csm = cb if big == a_ else ca
                    ux, uy = (csm[0] - cbig[0]), (csm[1] - cbig[1])
                    dd = math.hypot(ux, uy) or 1.0
                    p = (cbig[0] + ux / dd * r[big], cbig[1] + uy / dd * r[big])
                else:
                    p = (ca[0] + (cb[0] - ca[0]) / d * r[a_], ca[1] + (cb[1] - ca[1]) / d * r[a_])
                ax.plot([p[0]], [p[1]], "s", color="#0b7285", ms=5, zorder=7)
    if xs:
        ax.set_xlim(min(xs) - 6, max(xs) + 6)
        ax.set_ylim(min(ys) - 10, max(ys) + 8)
    ax.set_title("Tren de engranes (círculos primitivos a escala)   azul = antihorario ↺,  naranja = horario ↻,  gris = fijo",
                 fontsize=10.5)
    return fig


# ----------------------------------------------------------------------------------------------------------
#  5. Ejemplos del tema (con las respuestas del profesor, para comparar)
# ----------------------------------------------------------------------------------------------------------
def _g_(N, tipo="externo", eje="A", montaje="bancada"):
    return {"N": N, "tipo": tipo, "eje": eje, "montaje": montaje}


def ejemplo_1():
    t = nuevo()
    t["engranes"] = {2: _g_(18, eje="A"), 3: _g_(44, eje="B"), 4: _g_(15, eje="B"), 5: _g_(33, eje="C"),
                     6: _g_(36, eje="D"), 7: _g_(16, eje="D"), 8: _g_(48, eje="E")}
    t["conexiones"] = [{"tipo": "engrane", "i": 2, "j": 3}, {"tipo": "unidos", "i": 3, "j": 4},
                       {"tipo": "engrane", "i": 4, "j": 5}, {"tipo": "engrane", "i": 5, "j": 6},
                       {"tipo": "unidos", "i": 6, "j": 7}, {"tipo": "engrane", "i": 7, "j": 8}]
    t["datos"] = [{"elemento": 2, "valor": 1200.0}]
    return t


def ejemplo_3():
    t = nuevo()
    t["engranes"] = {2: _g_(20, eje="A"), 4: _g_(30, eje="B", montaje="brazo"), 5: _g_(16, eje="B", montaje="brazo"),
                     6: _g_(34, eje="A")}
    t["brazo"] = {"n": 3, "eje": "A"}
    t["conexiones"] = [{"tipo": "engrane", "i": 2, "j": 4}, {"tipo": "unidos", "i": 4, "j": 5},
                       {"tipo": "engrane", "i": 5, "j": 6}]
    t["datos"] = [{"elemento": 2, "valor": -250.0}, {"elemento": 6, "valor": 0.0}]
    return t


def ejemplo_4():
    t = nuevo()
    t["engranes"] = {2: _g_(20, eje="A"), 4: _g_(56, eje="B", montaje="brazo"), 5: _g_(24, eje="B", montaje="brazo"),
                     6: _g_(35, eje="A"), 7: _g_(76, eje="A")}
    t["brazo"] = {"n": 3, "eje": "A"}
    t["conexiones"] = [{"tipo": "engrane", "i": 2, "j": 4, "signo": "-"}, {"tipo": "unidos", "i": 4, "j": 5},
                       {"tipo": "engrane", "i": 4, "j": 7, "signo": "+"}, {"tipo": "engrane", "i": 5, "j": 6, "signo": "+"}]
    for e in t["engranes"].values():
        e["forma"] = "cónico"
    t["datos"] = [{"elemento": 2, "valor": 2000.0}, {"elemento": 7, "valor": 0.0}]
    return t


def ejemplo_5():
    t = nuevo()
    t["engranes"] = {2: _g_(40, eje="A"), 4: _g_(20, eje="B", montaje="brazo"), 5: _g_(80, tipo="interno", eje="A")}
    t["brazo"] = {"n": 3, "eje": "A"}
    t["conexiones"] = [{"tipo": "engrane", "i": 2, "j": 4}, {"tipo": "engrane", "i": 4, "j": 5}]
    t["datos"] = [{"elemento": 3, "valor": 200.0}, {"elemento": 2, "valor": 100.0}]
    return t


EJEMPLOS = {
    "ejemplo_1": {"nombre": "Ejemplo 1: tren ordinario compuesto (n₂ = 1200 rpm, hallar n₈)", "construir": ejemplo_1,
                  "esperado": {8: 68.18}},
    "ejemplo_3": {"nombre": "Ejemplo 3: planetario invertido (n₂ = 250 rpm horario, engrane 6 fijo, hallar el brazo)",
                  "construir": ejemplo_3, "esperado": {3: 114.2}},
    "ejemplo_4": {"nombre": "Ejemplo 4: reducción de Humpage, engranes cónicos (n₂ = 2000 rpm, 7 fijo, hallar n₆)",
                  "construir": ejemplo_4, "esperado": {3: 416.7, 6: 28.91}},
    "ejemplo_5": {"nombre": "Ejemplo 5: planetario con engrane interno (brazo 200 rpm, n₂ = 100 rpm, hallar n₅)",
                  "construir": ejemplo_5, "esperado": {5: 250.0}},
}


# ----------------------------------------------------------------------------------------------------------
#  6. Dientes (esquemáticos), geometría 3D general y vistas
# ----------------------------------------------------------------------------------------------------------
ANCHO_3D = 5.0                       # ancho de cara de cada engrane (módulo 1)
SEP_3D = 7.0                         # separación entre planos de engranes unidos en el mismo eje
RADIO_EJE = 1.0                      # radio de los ejes (dibujo)
R_SINFIN = 3.5                       # radio del sinfín (dibujo)
L_SINFIN = 16.0                      # largo del sinfín (dibujo)
VISTAS_3D = {                        # nombre: (elevación, azimut)
    "Isométrica": (26, -58),
    "Frontal": (90, -90),
    "Lateral": (0, -90),
    "Lateral 2": (0, 0),
}


def perfil_dientes(N, r, interno=False, fase=0.0):
    """Contorno (x, y) de un engrane de N dientes con radio primitivo r (módulo 1): dientes trapezoidales esquemáticos
    (cabeza = +1, pie = −1.25 del radio primitivo; en un engrane interno los dientes apuntan hacia adentro)."""
    N = int(N)
    if N > 220:
        a = np.linspace(0, 2 * math.pi, 120, endpoint=False)
        return np.column_stack([r * np.cos(a), r * np.sin(a)])
    p = 2 * math.pi / N
    rt, rp = (r - 1.0, r + 1.25) if interno else (r + 1.0, r - 1.25)       # punta / pie
    P = []
    for k in range(N):
        c = fase + k * p
        for rad, da in ((rp, -0.30), (rt, -0.14), (rt, 0.14), (rp, 0.30)):
            P.append((rad * math.cos(c + da * p), rad * math.sin(c + da * p)))
    return np.array(P)


def _fases(t, pos):
    """Fase (giro) de cada engrane para que los dientes de los que engranan se intercalen (ejes paralelos)."""
    g = t["engranes"]
    fase = {}
    ady = {}
    for c in t["conexiones"]:
        if c["tipo"] == "engrane" and c["i"] in g and c["j"] in g:
            ady.setdefault(c["i"], []).append(c["j"])
            ady.setdefault(c["j"], []).append(c["i"])
    for ini in sorted(g):
        if ini in fase:
            continue
        fase[ini] = 0.0
        cola = [ini]
        while cola:
            i = cola.pop(0)
            for j in ady.get(i, []):
                if j in fase:
                    continue
                ci, cj = pos[_clave_eje(t, i)], pos[_clave_eje(t, j)]
                pi_, pj = 2 * math.pi / g[i]["N"], 2 * math.pi / g[j]["N"]
                ii, ij = g[i]["tipo"] == "interno", g[j]["tipo"] == "interno"
                if ii or ij:
                    anillo, plan = (ci, cj) if ii else (cj, ci)
                    th = math.atan2(plan[1] - anillo[1], plan[0] - anillo[0])
                    if ij:                                              # i planeta, j anillo
                        f = (th - fase[i]) / pi_
                        fase[j] = th - (f + 0.5) * pj
                    else:                                               # i anillo, j planeta
                        f = (th - fase[i]) / pi_ - 0.5
                        fase[j] = th - f * pj
                else:
                    th = math.atan2(cj[1] - ci[1], cj[0] - ci[0])
                    f = (th - fase[i]) / pi_
                    fase[j] = th + math.pi + (f + 0.5) * pj
                cola.append(j)
    return fase


def planos_axiales(t):
    """Posición z (a lo largo del eje) de cada engrane: los que engranan van en el mismo plano; los unidos, uno junto a otro."""
    g = t["engranes"]
    padre = {n: n for n in g}

    def raiz(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x
    for c in t["conexiones"]:
        if c["tipo"] in ("engrane", "cadena") and c["i"] in g and c["j"] in g:
            padre[raiz(c["i"])] = raiz(c["j"])
    pl = {n: raiz(n) for n in g}
    enlaces = {}
    for c in t["conexiones"]:
        if c["tipo"] == "unidos" and c["i"] in g and c["j"] in g and pl[c["i"]] != pl[c["j"]]:
            lado = LADOS.get(c.get("pos", "auto"), 1.0)
            sep = SEP_3D
            for w_, o_ in ((c["i"], c["j"]), (c["j"], c["i"])):  # el sinfín se separa lo justo: su corona es un disco grande
                if _forma(g[w_]) == "sinfín":
                    rueda = _partner_rueda(t, w_)
                    full = t.get("_completo", t)
                    Rw = full["engranes"][rueda]["N"] / 2.0 if rueda else 8.0
                    rho = _dims(full, o_)[0] if _forma(g[o_]) != "sinfín" else R_SINFIN
                    d_ = Rw + R_SINFIN - rho
                    libre_ = Rw + 3.0 if d_ <= 0 else math.sqrt(max(0.0, Rw * Rw - d_ * d_)) + 1.5
                    sep = max(sep, ANCHO_3D / 2 + libre_, ANCHO_3D / 2 + _largo_sinfin(full, w_) / 2 + 1.0)
                    sep += t.get("_extra", {}).get(w_, 0.0)
            enlaces.setdefault(pl[c["i"]], []).append((pl[c["j"]], lado * sep))
            enlaces.setdefault(pl[c["j"]], []).append((pl[c["i"]], -lado * sep))
    zp = {}
    for p0 in sorted(set(pl.values())):
        if p0 in zp:
            continue
        zp[p0] = 0.0 if not zp else min(zp.values())
        cola = [p0]
        while cola:
            p = cola.pop(0)
            for q, off in enlaces.get(p, []):
                if q not in zp:
                    zp[q] = zp[p] + off
                    cola.append(q)
    z = {n: zp[pl[n]] for n in g}
    r = _radios(t)
    for _ in range(20):                                          # engranes distintos en el mismo eje y mismo plano
        cambio = False
        for a in sorted(g):
            for b in sorted(g):
                if a >= b or _clave_eje(t, a) != _clave_eje(t, b) or pl[a] == pl[b]:
                    continue
                if abs(z[a] - z[b]) >= ANCHO_3D + 0.5:
                    continue
                if g[a]["tipo"] != g[b]["tipo"]:                 # un anillo interno rodea al engrane chico: no chocan
                    ext, inte = (a, b) if g[a]["tipo"] == "externo" else (b, a)
                    if r[ext] < r[inte]:
                        continue
                for n in g:
                    if pl[n] == pl[b]:
                        z[n] += SEP_3D
                cambio = True
        if not cambio:
            break
    return z


def _tipo_contacto(g, i, j):
    fi, fj = _forma(g[i]), _forma(g[j])
    if fi == "recto" and fj == "recto":
        return "par"
    if fi == fj == "cónico":
        return "conico"
    if {fi, fj} == {"sinfín", "recto"}:
        return "sinfin"
    raise TrenError(f"La combinación {fi}–{fj} entre {i} y {j} no está soportada en 3D "
                    "(cónico con cónico, sinfín con engrane recto, o recto con recto).")


def _rot_con_u(u):
    u = np.asarray(u, float)
    a = np.array([1.0, 0, 0]) if abs(u[0]) < 0.9 else np.array([0, 1.0, 0])
    e1 = np.cross(a, u)
    e1 /= np.linalg.norm(e1)
    return np.column_stack([e1, np.cross(u, e1), u])


def _eje_perp(u):
    for v in (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])):
        if abs(float(np.dot(v, u))) < 0.5:
            return v
    return np.array([1.0, 0, 0])


def _partner_rueda(t, q):
    """Corona que engrana con el sinfín q (o None)."""
    t = t.get("_completo", t)
    g = t["engranes"]
    for c in t["conexiones"]:
        if c["tipo"] == "engrane" and q in (c["i"], c["j"]):
            p = c["j"] if c["i"] == q else c["i"]
            if p in g and _forma(g[p]) != "sinfín":
                return p
    return None


def _largo_sinfin(t, q):
    p = _partner_rueda(t, q)
    return max(22.0, 14.0 + (0.4 * t["engranes"][p]["N"] if p else 0.0))


def _dims(t, q):
    """(radio, semialtura) del cilindro que envuelve al engrane q (para detectar choques)."""
    e = t["engranes"][q]
    f = _forma(e)
    if f == "sinfín":
        return R_SINFIN, _largo_sinfin(t, q) / 2.0
    r = e["N"] / 2.0
    return (r + 3.2 if e["tipo"] == "interno" else r + 1.0), ANCHO_3D / 2.0


def _chocan(c1, u1, d1, c2, u2, d2, margen=0.6):
    """¿Se atraviesan dos cilindros (centro, eje, (radio, semialtura))?  Se prueba con puntos de cada uno dentro del otro."""
    def puntos(c, u, d):
        e1 = _rot_con_u(u)[:, 0]
        e2 = np.cross(u, e1)
        P = []
        for fr in (0.0, 0.5, 1.0):
            for k_ in range(14 if fr else 1):
                a_ = 2 * math.pi * k_ / 14
                for z_ in (-1.0, 1.0):
                    P.append(c + fr * d[0] * (math.cos(a_) * e1 + math.sin(a_) * e2) + z_ * d[1] * u)
        return P

    def dentro(p, c, u, d):
        v = p - c
        ax_ = float(np.dot(v, u))
        return abs(ax_) < d[1] - margen and float(np.linalg.norm(v - ax_ * u)) < d[0] - margen
    return any(dentro(p, c2, u2, d2) for p in puntos(c1, u1, d1)) or any(dentro(p, c1, u1, d1) for p in puntos(c2, u2, d2))


def _layout3d_base(t, extra=None):
    """Posición y dirección de cada eje en 3D.  Cada grupo de engranes de ejes paralelos se acomoda con el dibujo 2D;
    los grupos se unen entre sí con los pares cónicos (ejes a 90°) y sinfín–corona.
    Devuelve {'g': {n: (centro, eje u, matriz R)}, 'signos': {frozenset: ±1}, 'apex': {n: vector hacia el vértice},
              'local': ..., 'comp': ..., 'marcos': ..., 'fase': ...}.   Lanza TrenError si la geometría no se puede."""
    g = t["engranes"]
    padre = {n: n for n in g}

    def raiz(x):
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def une(a, b):
        padre[raiz(a)] = raiz(b)
    claves = {}
    for n in g:
        claves.setdefault(_clave_eje(t, n), []).append(n)
    for lst in claves.values():
        for q in lst[1:]:
            une(lst[0], q)
    nopar, par = [], []
    for c in t["conexiones"]:
        i, j = c["i"], c["j"]
        if i not in g or j not in g:
            continue
        if c["tipo"] in ("unidos", "cadena"):
            une(i, j)
        else:
            k = _tipo_contacto(g, i, j)
            if k == "par":
                une(i, j)
                par.append(c)
            else:
                nopar.append((i, j, k))
    comp = {n: raiz(n) for n in g}
    local, fase = {}, {}
    arm = t.get("brazo")
    for rt in sorted(set(comp.values())):
        miembros = {n for n in g if comp[n] == rt}
        sub = {"engranes": {n: g[n] for n in sorted(miembros)},
               "conexiones": [c for c in t["conexiones"] if c["i"] in miembros and c["j"] in miembros
                              and (c["tipo"] != "engrane" or _tipo_contacto(g, c["i"], c["j"]) == "par")],
               "brazo": arm if arm and any(g[n]["montaje"] == "bancada" and str(g[n]["eje"]) == str(arm["eje"])
                                           for n in miembros) else None, "datos": [], "_completo": t, "_extra": extra or {}}
        pos2, _ej = _disposicion(sub)
        z2 = planos_axiales(sub)
        fase.update(_fases(sub, pos2))
        for n in miembros:
            x, y = pos2[_clave_eje(t, n)]
            local[n] = np.array([x, y, z2[n]])
    marcos = {}
    inicio = comp[min(g)]
    if arm:
        c0 = [n for n in g if g[n]["montaje"] == "bancada" and str(g[n]["eje"]) == str(arm["eje"])]
        if c0:
            inicio = comp[min(c0)]
    marcos[inicio] = (np.eye(3), np.zeros(3))

    def glob(n):
        R, O = marcos[comp[n]]
        return O + R @ local[n], R[:, 2]
    signos, apex = {}, {}
    pend = list(nopar)
    prog = True
    while pend and prog:
        prog = False
        for (i, j, k) in list(pend):
            if comp[i] in marcos and comp[j] in marcos:
                raise TrenError(f"los pares {i}–{j} forman un lazo de engranes cónicos / sinfín (por ejemplo un cónico que "
                                "engrana con dos pares, como en el reductor de Humpage)")
            if comp[i] not in marcos and comp[j] not in marcos:
                continue
            a, b = (i, j) if comp[i] in marcos else (j, i)
            Ca, ua = glob(a)
            if k == "cónico" or k == "conico":
                if a in apex:
                    raise TrenError(f"el engrane cónico {a} engrana con dos pares; la vista 3D solo admite un par por cono")
            # candidatos para la dirección del eje del grupo nuevo: ±(las dos direcciones perpendiculares); se elige
            # el primero que no atraviese a otros engranes ya colocados
            base = _eje_perp(ua)
            otros = [v for v in (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0]))
                     if abs(float(np.dot(v, ua))) < 0.5 and abs(float(np.dot(v, base))) < 0.5]
            cands = [base, -base] + [sg_ * v for v in otros for sg_ in (1.0, -1.0)]
            hv = None
            for c_ in t["conexiones"]:
                if {c_["i"], c_["j"]} == {i, j} and c_.get("pos", "auto") != "auto":
                    pp = c_["pos"]
                    v_ = (np.array([math.cos(math.radians(ANGULOS[pp])), math.sin(math.radians(ANGULOS[pp])), 0.0])
                          if pp in ANGULOS else np.array([0.0, 0.0, LADOS[pp]]))
                    hv = v_ if b == c_["j"] else -v_              # dónde queda b respecto a a
            resultados = []
            for ub in cands:
                if k == "sinfin":
                    w, s_ = (b, a) if _forma(g[a]) == "sinfín" else (a, b)       # w = corona, s_ = sinfín
                    uw, us = (ub, ua) if a == s_ else (ua, ub)
                    ph = np.cross(uw, us)
                    ph /= np.linalg.norm(ph)
                    Rw = g[w]["N"] / 2.0
                    Cb = Ca - (Rw + R_SINFIN) * ph if a == s_ else Ca + (Rw + R_SINFIN) * ph
                    sg_sig = int(_mano(g[s_]) * np.sign(np.dot(np.cross(uw, ph), us)))
                    ap_a = ap_b = None
                else:                                                                # cónico a 90°
                    Na, Nb = g[a]["N"], g[b]["N"]
                    ap = Ca + (Nb / 2.0) * ua
                    Cb = ap + (Na / 2.0) * ub
                    ap_a, ap_b = ua.copy(), -ub
                    ga = math.atan2(Na, Nb)
                    rh = math.cos(ga) * (-ua) + math.sin(ga) * ub
                    P = np.eye(3) - np.outer(rh, rh)
                    kk = float(np.dot(P @ ua, P @ ub) / np.dot(P @ ub, P @ ub))
                    if abs(abs(kk) - Na / Nb) > 1e-6:
                        raise TrenError("la geometría de los conos no cuadra con los dientes")
                    sg_sig = 1 if kk > 0 else -1
                Rb = _rot_con_u(ub)
                Ob = Cb - Rb @ local[b]
                # choques con lo ya colocado
                nuevos = [n_ for n_ in g if comp[n_] == comp[b]]
                colocados = [n_ for n_ in g if comp[n_] in marcos]
                choques = 0
                for n1 in nuevos:
                    c1, u1 = Ob + Rb @ local[n1], Rb[:, 2]
                    for n2 in colocados:
                        if {n1, n2} == {a, b}:
                            continue
                        c2, u2 = glob(n2)
                        if _chocan(c1, u1, _dims(t, n1), c2, u2, _dims(t, n2)):
                            choques += 1
                alin = float(np.dot(Cb - Ca, hv) / (np.linalg.norm(Cb - Ca) or 1.0)) if hv is not None else 0.0
                resultados.append((choques, -alin, len(resultados), ub, Rb, Ob, sg_sig, ap_a, ap_b))
                if hv is None and choques == 0:
                    break
            if hv is not None:                      # el usuario eligió el lado: manda la dirección, luego menos choques
                mejor = min(resultados, key=lambda r_: (round(r_[1], 3), r_[0], r_[2]))
            else:
                mejor = min(resultados, key=lambda r_: (r_[0], r_[2]))
            _ch, _al, _ix, ub, Rb, Ob, sg_sig, ap_a, ap_b = mejor
            signos[frozenset((i, j))] = sg_sig
            if ap_a is not None:
                apex[a], apex[b] = ap_a, ap_b
            marcos[comp[b]] = (Rb, Ob)
            pend.remove((i, j, k))
            prog = True
    if pend:
        raise TrenError("hay pares cónicos / sinfín que no se pueden colocar (revisa las conexiones)")
    mx = max([(marcos[comp[n]][1] + marcos[comp[n]][0] @ local[n])[0] + g[n]["N"] / 2.0 for n in marcos and g if comp[n] in marcos] + [0.0])
    for rt in sorted(set(comp.values())):
        if rt not in marcos:                                   # grupos sueltos (sin sinfín/cónico): a un lado
            marcos[rt] = (np.eye(3), np.array([mx + 40.0, 0.0, 0.0]))
            mx += 80.0
    G = {n: (glob(n)[0], glob(n)[1], marcos[comp[n]][0]) for n in g}
    return {"g": G, "signos": signos, "apex": apex, "local": local, "comp": comp, "marcos": marcos, "fase": fase}


_CACHE_LAYOUT = {}


def _choques_layout(t, L):
    """Pares de engranes de grupos distintos que se atraviesan (sin contar los pares que engranan a propósito)."""
    g = t["engranes"]
    engranan = set()
    for c in t["conexiones"]:
        if c["tipo"] == "engrane" and c["i"] in g and c["j"] in g:
            engranan.add(frozenset((c["i"], c["j"])))
    malos = []
    ks = sorted(g)
    for a in ks:
        for b in ks:
            if a < b and L["comp"][a] != L["comp"][b] and frozenset((a, b)) not in engranan:
                Ca, ua, _r = L["g"][a]
                Cb, ub, _r2 = L["g"][b]
                if _chocan(Ca, ua, _dims(t, a), Cb, ub, _dims(t, b)):
                    malos.append((a, b))
    return malos


def layout3d(t):
    """Acomodo 3D del tren.  Si la corona de un sinfín (disco grande) atraviesa otros engranes, el sinfín se va alejando
    a lo largo de su flecha hasta dejarla libre."""
    clave = json.dumps(_a_json(t), sort_keys=True)
    if clave in _CACHE_LAYOUT:
        return _CACHE_LAYOUT[clave]
    g = t["engranes"]
    extra = {}
    L = _layout3d_base(t, extra)
    gusanos = [q for q in g if _forma(g[q]) == "sinfín"]
    for _ in range(80):
        malos = _choques_layout(t, L)
        if not malos or not gusanos:
            break
        movido = False
        for a, b in malos:
            for x, y in ((a, b), (b, a)):
                # x = gengrane del grupo de una corona; y = el otro
                for s_ in gusanos:
                    rueda = _partner_rueda(t, s_)
                    if rueda is None or L["comp"][x] != L["comp"][rueda]:
                        continue
                    us = L["g"][s_][1]
                    # la corona se aleja de y a lo largo del eje del sinfín, siempre hacia el lado en que ya está
                    lado = float(np.dot(L["g"][x][0] - L["g"][y][0], us))
                    ys = [q for q in gusanos if q == y or L["comp"][q] == L["comp"][y]]
                    if lado >= -1e-6 or not ys:
                        extra[s_] = extra.get(s_, 0.0) + 6.0
                    else:
                        for q in ys:
                            extra[q] = extra.get(q, 0.0) + 6.0
                    movido = True
                    break
                if movido:
                    break
            if movido:
                break
        if not movido:
            break
        L = _layout3d_base(t, extra)
    if len(_CACHE_LAYOUT) > 24:
        _CACHE_LAYOUT.clear()
    _CACHE_LAYOUT[clave] = L
    return L


def soporta_3d(t):
    try:
        layout3d(t)
        return True, ""
    except TrenError as e:
        return False, ("La vista 3D no puede acomodar este tren:\n" + str(e) +
                       "\n(por ahora: pares cónicos a 90° con un solo par por cono, y sinfín–corona).")


def _polis_engrane(N, interno, forma, r, W, fase, h_apice, sg, dientes=True, largo=None):
    """Polígonos (en el marco local del engrane: eje z') y líneas de un engrane.  sg = lado del vértice del cono."""
    polys, lines = [], []
    th = np.linspace(0, 2 * math.pi, 49)
    if forma == "cónico":
        h = max(h_apice, 1e-6)
        t1 = min(W, 0.45 * h)
        r1 = r * (1 - t1 / h)
        for a0, a1 in zip(th[:-1], th[1:]):
            polys.append([(r * math.cos(a0), r * math.sin(a0), 0), (r * math.cos(a1), r * math.sin(a1), 0),
                          (r1 * math.cos(a1), r1 * math.sin(a1), sg * t1), (r1 * math.cos(a0), r1 * math.sin(a0), sg * t1)])
        polys.append([(r * math.cos(a), r * math.sin(a), 0) for a in th])
        polys.append([(r1 * math.cos(a), r1 * math.sin(a), sg * t1) for a in th])
        return polys, lines
    if forma == "sinfín":
        L = largo or L_SINFIN
        for a0, a1 in zip(th[:-1], th[1:]):
            polys.append([(R_SINFIN * math.cos(a0), R_SINFIN * math.sin(a0), -L / 2),
                          (R_SINFIN * math.cos(a1), R_SINFIN * math.sin(a1), -L / 2),
                          (R_SINFIN * math.cos(a1), R_SINFIN * math.sin(a1), L / 2),
                          (R_SINFIN * math.cos(a0), R_SINFIN * math.sin(a0), L / 2)])
        paso = 3.2 * N
        for s in range(max(int(N), 1)):                                   # filetes de la hélice (uno por cuerda)
            zz = np.linspace(-L / 2, L / 2, 60)
            aa = sg * 2 * math.pi * (zz + L / 2) / paso + 2 * math.pi * s / max(int(N), 1)
            lines.append(np.column_stack([1.06 * R_SINFIN * np.cos(aa), 1.06 * R_SINFIN * np.sin(aa), zz]))
        return polys, lines
    P = perfil_dientes(N if dientes else 9999, r, interno, fase)
    M = len(P)
    for k in range(M):
        a, b = P[k], P[(k + 1) % M]
        polys.append([(a[0], a[1], -W / 2), (b[0], b[1], -W / 2), (b[0], b[1], W / 2), (a[0], a[1], W / 2)])
    for zc in (-W / 2, W / 2):
        if interno:
            for k in range(M):
                a, b = P[k], P[(k + 1) % M]
                oa = (r + 3.2) * a / np.linalg.norm(a)
                ob = (r + 3.2) * b / np.linalg.norm(b)
                polys.append([(a[0], a[1], zc), (b[0], b[1], zc), (ob[0], ob[1], zc), (oa[0], oa[1], zc)])
            for a0, a1 in zip(th[:-1], th[1:]):
                R = r + 3.2
                polys.append([(R * math.cos(a0), R * math.sin(a0), -W / 2), (R * math.cos(a1), R * math.sin(a1), -W / 2),
                              (R * math.cos(a1), R * math.sin(a1), W / 2), (R * math.cos(a0), R * math.sin(a0), W / 2)])
        else:
            polys.append([(p[0], p[1], zc) for p in P])
    return polys, lines


def _orbitar(P, C0, u0, fi):
    """Gira los puntos P (…, 3) un ángulo fi alrededor del eje que pasa por C0 con dirección u0 (Rodrigues)."""
    v = np.asarray(P, float) - C0
    c, s = math.cos(fi), math.sin(fi)
    return C0 + v * c + np.cross(u0, v) * s + np.outer(np.dot(v, u0), u0).reshape(v.shape) * (1 - c)


def _rz(th):
    c, s = math.cos(th), math.sin(th)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def velocidades(t, res):
    """Velocidad angular (rad/s, + = giro positivo respecto a la flecha del eje) de cada elemento."""
    if not res:
        return {}
    return {e: v * 2 * math.pi / 60.0 for e, v in res["n"].items()}


def escala_tiempo(res, rev_por_s=0.4):
    """Segundos 'de tren' por segundo real, para que el elemento más rápido dé rev_por_s vueltas por segundo."""
    if not res:
        return 0.0
    mx = max(abs(v) for v in res["n"].values()) / 60.0              # rev/s reales del más rápido
    return rev_por_s / mx if mx > 1e-12 else 0.0


def fig_tren3d(t, res, fig, vista="Isométrica", elev=None, azim=None, dientes=True):
    """Dibuja el tren en 3D (esquemático, con dientes) y lo deja listo para animar: ax._mover(tsim) lo pone en el
    instante tsim (segundos de tren).  Devuelve (ax, mensaje); mensaje != '' si no se pudo dibujar."""
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection
    fig.clear()
    try:
        L3 = layout3d(t)
    except TrenError as e:
        msg = "La vista 3D no puede acomodar este tren:\n" + str(e) + \
              "\n(por ahora: pares cónicos a 90° con un solo par por cono, y sinfín–corona)."
        fig.text(0.5, 0.5, msg, ha="center", va="center", fontsize=11, color="#495057", wrap=True)
        return None, msg
    ax = fig.add_subplot(111, projection="3d")
    g = t["engranes"]
    n = res["n"] if res else {}
    w = velocidades(t, res)
    b = t.get("brazo")
    W = ANCHO_3D
    pts = []

    def col_de(v):
        return "#4263eb" if v is None else (COL_FIJO if abs(v) < 1e-9 else (COL_CCW if v > 0 else COL_CW))

    def nueva_coleccion(**kw):
        col = Poly3DCollection([], **kw)
        col.set_clip_on(False)
        try:
            ax.add_collection3d(col, autolim=False)
        except TypeError:
            ax.add_collection3d(col)
        return col

    # ---- brazo (si hay): eje de giro de los planetas
    C0 = u0 = None
    planetas = set()
    if b:
        cen = [q for q in sorted(g) if g[q]["montaje"] == "bancada" and str(g[q]["eje"]) == str(b["eje"])]
        if cen:
            C0, u0, _R0 = L3["g"][cen[0]]
            planetas = {q for q in g if g[q]["montaje"] == "brazo" and L3["comp"][q] == L3["comp"][cen[0]]}
    w_arm = w.get(b["n"], 0.0) if b else 0.0

    movibles = []                                     # funciones f(tsim) que actualizan cada pieza
    ejes_dib = {}
    for q in sorted(g):
        C, u, R = L3["g"][q]
        e = g[q]
        forma = _forma(e)
        v = n.get(q)
        col = col_de(v)
        interno = e["tipo"] == "interno"
        rad = e["N"] / 2.0
        sg, h_ap = 1.0, 0.0
        if forma == "cónico":
            ap = L3["apex"].get(q)
            sg = 1.0 if (ap is not None and float(np.dot(ap, u)) > 0) else -1.0
            otro = [c for c in t["conexiones"] if c["tipo"] == "engrane" and q in (c["i"], c["j"])]
            if otro:
                p = otro[0]["j"] if otro[0]["i"] == q else otro[0]["i"]
                h_ap = g[p]["N"] / 2.0
        polys, lines = _polis_engrane(e["N"], interno, forma, rad, W, L3["fase"].get(q, 0.0), h_ap,
                                      sg if forma == "cónico" else _mano(e), dientes,
                                      _largo_sinfin(t, q) if forma == "sinfín" else None)
        quads = np.array([p for p in polys if len(p) == 4], float).reshape(-1, 4, 3)
        tapas = [np.array(p, float) for p in polys if len(p) != 4]
        lins = [np.array(l, float) for l in lines]
        coleccion = nueva_coleccion(facecolor=col, edgecolor=col, linewidths=0.25 if dientes else 0.1, alpha=0.6)
        lineas3d = [ax.plot([0, 1], [0, 1], [0, 1], color="#212529", lw=1.1)[0] for _l in lins]
        top = np.array([0, rad + 2.0, 0.0]) if forma != "sinfín" else np.array([0, 0, _largo_sinfin(t, q) / 2 + 1])
        txt = f"{q} (N={e['N']})" + (f" D={_g(e['D'])} {t.get('unidad_long', 'cm')}" if e.get("D") else "") + \
            (f"\n{_g(v)} rpm" if v is not None else "")
        etiqueta = ax.text(0, 0, 0, txt, fontsize=7.5, ha="center", va="bottom", color="#212529")
        orb = q in planetas

        def mover(tsim, q=q, C=C, R=R, quads=quads, tapas=tapas, lins=lins, coleccion=coleccion, lineas3d=lineas3d,
                  etiqueta=etiqueta, top=top, orb=orb):
            th = (w.get(q, 0.0) - (w_arm if orb else 0.0)) * tsim
            Rt = R @ _rz(th)
            todo = [(quads @ Rt.T + C)] if len(quads) else []
            lst = [p for p in (todo[0] if todo else [])] + [tp @ Rt.T + C for tp in tapas]
            li = [l @ Rt.T + C for l in lins]
            tp_ = C + R @ top
            if orb and C0 is not None:
                fi = w_arm * tsim
                lst = [_orbitar(p, C0, u0, fi) for p in lst]
                li = [_orbitar(p, C0, u0, fi) for p in li]
                tp_ = _orbitar(tp_, C0, u0, fi)
            coleccion.set_verts(lst)
            for ln, d in zip(lineas3d, li):
                ln.set_data_3d(d[:, 0], d[:, 1], d[:, 2])
            etiqueta.set_position_3d(tuple(tp_))
        movibles.append(mover)
        for p in polys:
            pts += [tuple(C + R @ np.array(x)) for x in p[:1]] + [tuple(C + R @ np.array(x)) for x in p[len(p) // 2:len(p) // 2 + 1]]
        pts += [tuple(C + R @ np.array([rad + 3.5, 0, 0])), tuple(C - R @ np.array([rad + 3.5, 0, 0])),
                tuple(C + R @ np.array([0, rad + 3.5, 0])), tuple(C - R @ np.array([0, rad + 3.5, 0])),
                tuple(C + R @ np.array([0, 0, W])), tuple(C - R @ np.array([0, 0, W]))]
        key = (id(L3["marcos"][L3["comp"][q]][0]), tuple(np.round(C - np.dot(C, u) * u, 3)))
        ejes_dib.setdefault(key, []).append((C, u, q))

    # ---- ejes con su flecha (+ = sentido positivo de giro)
    for lst in ejes_dib.values():
        u = lst[0][1]
        C0_ = lst[0][0]
        hs = [_dims(t, q_)[1] for _c, _u, q_ in lst]
        ts = [float(np.dot(c - C0_, u)) for c, _u, _q in lst]
        a0 = C0_ + u * (min(tq - hq for tq, hq in zip(ts, hs)) - 4)
        a1 = C0_ + u * (max(tq + hq for tq, hq in zip(ts, hs)) + 5)
        perp = np.cross(u, np.array([1.0, 0, 0]) if abs(u[0]) < 0.9 else np.array([0, 1.0, 0]))
        perp /= np.linalg.norm(perp)
        tip = a1 + u * 3.5
        e1 = np.cross(u, perp)
        eje_polys = []
        for k_ in range(12):
            t0_, t1_ = 2 * math.pi * k_ / 12, 2 * math.pi * (k_ + 1) / 12
            d0 = RADIO_EJE * (math.cos(t0_) * perp + math.sin(t0_) * e1)
            d1 = RADIO_EJE * (math.cos(t1_) * perp + math.sin(t1_) * e1)
            eje_polys.append(np.array([a0 + d0, a0 + d1, a1 + d1, a1 + d0]))
        col_eje = nueva_coleccion(facecolor="#6c757d", edgecolor="#495057", linewidths=0.2, alpha=0.95)
        segs = [(a0, a1), (a1 + perp * 1.4, tip), (a1 - perp * 1.4, tip)]
        lns = [ax.plot([p[0], q_[0]], [p[1], q_[1]], [p[2], q_[2]], color="#212529", lw=2.0 if k == 0 else 1.6)[0]
               for k, (p, q_) in enumerate(segs)]
        pts += [tuple(a0), tuple(tip)]
        planeta = any(q in planetas for _c, _u, q in lst)

        def mover_eje(tsim, segs=segs, lns=lns, planeta=planeta, eje_polys=eje_polys, col_eje=col_eje):
            col_eje.set_verts([_orbitar(pp, C0, u0, w_arm * tsim) for pp in eje_polys] if planeta and C0 is not None
                              else eje_polys)
            for ln, (p, q_) in zip(lns, segs):
                P = np.array([p, q_])
                if planeta and C0 is not None:
                    P = _orbitar(P, C0, u0, w_arm * tsim)
                ln.set_data_3d(P[:, 0], P[:, 1], P[:, 2])
        movibles.append(mover_eje)

    # ---- brazo: placa detrás de los planetas
    if b and C0 is not None:
        zb = min([float(np.dot(L3["g"][q][0] - C0, u0)) for q in planetas] + [0.0]) - W / 2 - 1.5
        placas = []
        ya = set()
        for q in sorted(planetas):
            Cq = L3["g"][q][0]
            if _clave_eje(t, q) in ya:
                continue
            ya.add(_clave_eje(t, q))
            d = Cq - C0 - u0 * float(np.dot(Cq - C0, u0))
            dn = np.linalg.norm(d)
            if dn < 1e-9:
                continue
            nx = np.cross(u0, d / dn) * 2.0
            A_ = C0 + u0 * zb
            B_ = Cq - u0 * float(np.dot(Cq - C0, u0)) + u0 * zb
            placas.append(np.array([A_ + nx, B_ + nx, B_ - nx, A_ - nx]))
        colp = nueva_coleccion(facecolor="#868e96", edgecolor="#495057", alpha=0.85)
        vb = n.get(b["n"])
        etb = ax.text(0, 0, 0, f"brazo {b['n']}" + (f"\n{_g(vb)} rpm" if vb is not None else ""), fontsize=8, ha="center",
                      va="top", color="#343a40")
        Tb = C0 + u0 * (zb - 1.0)
        for pl in placas:
            pts += [tuple(x) for x in pl]

        def mover_brazo(tsim):
            fi = w_arm * tsim
            colp.set_verts([_orbitar(pl, C0, u0, fi) for pl in placas])
            etb.set_position_3d(tuple(Tb))
        movibles.append(mover_brazo)

    P = np.array(pts)
    lo, hi = P.min(axis=0) - 4, P.max(axis=0) + 4
    ax.set_xlim(lo[0], hi[0])
    ax.set_ylim(lo[1], hi[1])
    ax.set_zlim(lo[2], hi[2])
    try:
        ax.set_box_aspect(tuple(np.maximum(hi - lo, 1.0)), zoom=1.25)
    except TypeError:
        ax.set_box_aspect(tuple(np.maximum(hi - lo, 1.0)))
    ax.set_position([0.0, 0.0, 1.0, 0.94])
    e0, a0_ = VISTAS_3D.get(vista, VISTAS_3D["Isométrica"])
    ax.view_init(elev=e0 if elev is None else elev, azim=a0_ if azim is None else azim)
    ax.set_axis_off()
    ax.set_title(f"Vista 3D esquemática: {vista}   (arrastra con el ratón para girar; la flecha del eje marca el giro +)",
                 fontsize=10)

    def _mover(tsim):
        for f in movibles:
            f(tsim)
    ax._mover = _mover
    _mover(0.0)
    for art in list(ax.lines) + list(ax.texts) + list(ax.collections):
        art.set_clip_on(False)
    return ax, ""


def guardar_gif_3d(t, res, ruta, vista="Isométrica", rev_por_s=0.4, segundos=6.0, fps=12, dientes=True, ancho=900,
                   alto=640):
    """Anima el tren en 3D y lo guarda como GIF.  El elemento más rápido da `rev_por_s` vueltas por segundo."""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from PIL import Image
    fig = Figure(figsize=(ancho / 100.0, alto / 100.0), dpi=100)
    FigureCanvasAgg(fig)
    ax, msg = fig_tren3d(t, res, fig, vista, dientes=dientes)
    if ax is None:
        raise TrenError(msg)
    esc = escala_tiempo(res, rev_por_s)
    cuadros = []
    N = int(segundos * fps)
    for k in range(N):
        ax._mover(k / fps * esc)
        fig.canvas.draw()
        im = Image.frombuffer("RGBA", fig.canvas.get_width_height(), fig.canvas.buffer_rgba(), "raw", "RGBA", 0, 1)
        cuadros.append(im.convert("P", palette=Image.ADAPTIVE))
    cuadros[0].save(ruta, save_all=True, append_images=cuadros[1:], duration=int(1000 / fps), loop=0, disposal=2)
    return ruta


# ----------------------------------------------------------------------------------------------------------
#  7. Ejemplo con sinfín y cadenas (Tema 5: rodillos A y B)
# ----------------------------------------------------------------------------------------------------------
def ejemplo_2():
    """Rodillos A (D = 20") y B (D = 15") que arrastran la lámina a 114.3 cm/s: ω_A = 114.3/25.4 = 4.5 rad/s."""
    t = nuevo()
    t["engranes"] = {
        2: _g_(15, eje="A"), 3: _g_(27, eje="B"), 7: _g_(2, eje="B"), 4: _g_(19, eje="C"), 5: _g_(12, eje="C"),
        6: _g_(40, eje="D"), 11: _g_(3, eje="D"), 8: _g_(60, eje="E"), 9: _g_(24, eje="E"), 10: _g_(20, eje="F"),
        12: _g_(45, eje="G"), 13: _g_(30, eje="G"), 14: _g_(16, eje="H")}
    t["engranes"][7]["forma"] = "sinfín izq"
    t["engranes"][11]["forma"] = "sinfín izq"
    t["conexiones"] = [
        {"tipo": "engrane", "i": 2, "j": 3}, {"tipo": "engrane", "i": 3, "j": 4}, {"tipo": "engrane", "i": 5, "j": 6},
        {"tipo": "unidos", "i": 3, "j": 7}, {"tipo": "unidos", "i": 4, "j": 5}, {"tipo": "unidos", "i": 6, "j": 11},
        {"tipo": "engrane", "i": 7, "j": 8}, {"tipo": "unidos", "i": 8, "j": 9}, {"tipo": "cadena", "i": 9, "j": 10},
        {"tipo": "engrane", "i": 11, "j": 12}, {"tipo": "unidos", "i": 12, "j": 13}, {"tipo": "cadena", "i": 13, "j": 14}]
    t["unidad_long"] = "in"
    t["engranes"][10]["D"] = 20.0                    # rodillo A
    t["engranes"][14]["D"] = 15.0                    # rodillo B
    t["datos"] = [{"elemento": 10, "valor": 114.3, "unidad_v": "cm/s"}]       # velocidad periférica de los rodillos
    return t


EJEMPLOS["ejemplo_2"] = {"nombre": "Ejemplo 2: sinfines y cadenas (rodillos A y B a 114.3 cm/s; hallar n₂; comprobar n₁₄ = 6 rad/s)",
                         "construir": ejemplo_2, "esperado_rad": {14: 6.0}}
