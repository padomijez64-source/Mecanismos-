#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GUARDAR Y ABRIR PROYECTOS  (complemento de mecanismos.py / cinematica.py)

Un proyecto es un archivo de texto .json (legible, se puede abrir con cualquier editor) que guarda:
   · el mecanismo completo (unidades, puntos, eslabones, apoyos, collarines, engranes, etc.)
   · los datos de entrada del análisis (ω, α, velocidades de puntos…) y sus opciones (soldaduras, engranes unidos)
   · datos auxiliares de la aplicación (trayectorias usadas, puntos creados por soldadura)

Uso:
    import proyecto as PR
    PR.guardar(m, "mi_problema.json", analisis=m_analisis, app={...})
    m, analisis, app = PR.cargar("mi_problema.json")
"""
import datetime
import json
import os

import mecanismos as M

FORMATO = "mecanismos-proyecto"
VERSION = 1


class ProyectoError(Exception):
    """Problema al guardar o abrir un proyecto (mensaje listo para mostrar)."""


# ---------------------------------------------------------------- codificación sin pérdida de tipos
def _enc(x):
    """Convierte a algo que JSON entiende, marcando tuplas, conjuntos y diccionarios con llaves no-texto."""
    if x is None or isinstance(x, (bool, str)):
        return x
    if isinstance(x, int):
        return x
    if isinstance(x, float):
        if x != x or x in (float("inf"), float("-inf")):
            return {"__t": "float", "v": repr(x)}
        return x
    if hasattr(x, "item") and not isinstance(x, (list, tuple, dict, set)):      # escalares de numpy
        return _enc(x.item())
    if isinstance(x, tuple):
        return {"__t": "tuple", "v": [_enc(i) for i in x]}
    if isinstance(x, (set, frozenset)):
        return {"__t": "set", "v": [_enc(i) for i in sorted(x, key=repr)]}
    if isinstance(x, list):
        return [_enc(i) for i in x]
    if isinstance(x, dict):
        if all(isinstance(k, str) and k != "__t" for k in x):
            return {k: _enc(v) for k, v in x.items()}
        return {"__t": "dict", "v": [[_enc(k), _enc(v)] for k, v in x.items()]}
    raise TypeError(f"tipo no guardable: {type(x).__name__}")


def _dec(x):
    if isinstance(x, list):
        return [_dec(i) for i in x]
    if isinstance(x, dict):
        t = x.get("__t")
        if t == "tuple":
            return tuple(_dec(i) for i in x["v"])
        if t == "set":
            return set(_dec(i) for i in x["v"])
        if t == "dict":
            return {_hashable(_dec(k)): _dec(v) for k, v in x["v"]}
        if t == "float":
            return float(x["v"])
        return {k: _dec(v) for k, v in x.items()}
    return x


def _hashable(k):
    return tuple(_hashable(i) for i in k) if isinstance(k, list) else k


# ---------------------------------------------------------------- mecanismo <-> dict
def mecanismo_a_dict(m):
    """Todos los atributos públicos del mecanismo (los que empiezan con «_» son temporales y no se guardan)."""
    out = {}
    for k, v in vars(m).items():
        if k.startswith("_"):
            continue
        try:
            out[k] = _enc(v)
        except TypeError:
            continue                                   # algo temporal que no se puede guardar: se omite
    return out


def mecanismo_de_dict(d):
    m = M.Mechanism()
    for k, v in d.items():
        setattr(m, k, _dec(v))
    # coherencia mínima: lo que el programa da por hecho que existe
    if not isinstance(m.points, dict):
        raise ProyectoError("El archivo no tiene una lista de puntos válida.")
    m.points = {q: (float(p[0]), float(p[1])) for q, p in m.points.items()}
    m.fixed = set(m.fixed)
    m.links = {int(k): v for k, v in m.links.items()}
    m.order = [q for q in m.order if q in m.points] + [q for q in m.points if q not in m.order]
    return m


def validar(m):
    """Lista de problemas encontrados en el mecanismo (vacía si todo cuadra)."""
    pr = []
    for q in m.fixed:
        if q not in m.points:
            pr.append(f"El punto fijo {q} no existe.")
    for n, d in m.links.items():
        pts = list(d.get("pts", [])) + [d[k] for k in ("pivot", "pt") if k in d] + list(d.get("ends", []))
        for q in pts:
            if q not in m.points:
                pr.append(f"El eslabón {n} usa el punto {q}, que no existe.")
    return pr


# ---------------------------------------------------------------- archivo
def guardar(m, ruta, analisis=None, app=None):
    """Guarda el proyecto. Escribe primero a un archivo temporal para no dañar uno existente si algo falla."""
    if not m.points:
        raise ProyectoError("Aún no hay nada que guardar: el mecanismo no tiene puntos.")
    if not str(ruta).lower().endswith(".json"):
        ruta = str(ruta) + ".json"
    doc = {"formato": FORMATO, "version": VERSION,
           "guardado": datetime.datetime.now().isoformat(timespec="seconds"),
           "mecanismo": mecanismo_a_dict(m),
           "analisis": _enc(analisis) if analisis else None,
           "app": _enc(app) if app else None}
    tmp = ruta + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, ruta)
    except (OSError, TypeError, ValueError) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise ProyectoError(f"No se pudo guardar el proyecto: {e}") from e
    return ruta


def cargar(ruta):
    """Devuelve (mecanismo, analisis | None, app | None). Lanza ProyectoError con un mensaje claro."""
    try:
        with open(ruta, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        raise ProyectoError(f"No existe el archivo:\n{ruta}") from None
    except (OSError, UnicodeDecodeError) as e:
        raise ProyectoError(f"No se pudo leer el archivo: {e}") from e
    except json.JSONDecodeError as e:
        raise ProyectoError(f"El archivo no es un proyecto válido (JSON dañado en la línea {e.lineno}).") from e
    if not isinstance(doc, dict) or doc.get("formato") != FORMATO:
        raise ProyectoError("Este archivo no es un proyecto de este programa.")
    if int(doc.get("version", 0)) > VERSION:
        raise ProyectoError("El proyecto se guardó con una versión más nueva del programa. Actualiza los archivos.")
    try:
        m = mecanismo_de_dict(doc["mecanismo"])
    except ProyectoError:
        raise
    except (KeyError, TypeError, ValueError, IndexError) as e:
        raise ProyectoError(f"El proyecto está incompleto o dañado ({type(e).__name__}: {e}).") from e
    pr = validar(m)
    if pr:
        raise ProyectoError("El proyecto tiene inconsistencias:\n - " + "\n - ".join(pr))
    an = _dec(doc.get("analisis")) if doc.get("analisis") else None
    app = _dec(doc.get("app")) if doc.get("app") else None
    return m, an, app


def resumen(m):
    return (f"{m.n_links} eslabones · {len(m.order)} puntos ({len(m.fixed)} fijos) · unidades: {m.unit}")
