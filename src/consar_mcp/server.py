"""Servidor MCP de la normatividad de la CONSAR.

    consar-mcp                     # stdio, para Claude Code, Claude Desktop, Cursor
    consar-mcp --http --port 8000  # HTTP (streamable), sin estado, en /mcp

Las herramientas llevan los mismos nombres y la misma forma de respuesta que las de Radar Normativo MX
(search_laws, search_text, resolve_urn...), para que un asistente que ya sabe usar aquél use éste igual.
"""
import argparse
import re
import sqlite3
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from . import __version__
from .parser import huella, normaliza
from .sinor import DATA, PORTAL

BASE = DATA / "consar.sqlite"
AVISO = ("Texto de consulta tomado de las compilaciones que publica la CONSAR en su sistema de normatividad (SINOR). "
         "No es versión oficial: la oficial es la del Diario Oficial de la Federación. No es asesoría legal.")
INSTRUCCIONES = (
    "Normatividad vigente de la CONSAR (Sistema de Ahorro para el Retiro de México): Ley del SAR y su reglamento, las disposiciones de carácter general "
    "(CUF financiera, CUO operaciones, régimen de inversión, servicios, agentes promotores, contabilidad y otras), circulares, reglas y acuerdos. "
    "Empieza con search_laws para ubicar la norma y su law_id, o con search_text para buscar por contenido. Lee el texto exacto con resolve_urn antes de citar; "
    "no cites de memoria. Cita siempre norma, unidad y fecha de publicación en el DOF de la compilación. "
    "Las normas que numeran con ordinales (régimen de inversión, circulares) usan unit_id 'disp-4' para la disposición Cuarta; las demás, 'art-30'. "
    "Los anexos son 'anexo-s-bis'. Para saber cuándo y cómo cambió una unidad usa list_editions con unit_id y lee el decreto con resolve_edition. " + AVISO)
MAX_TEXTO = 60_000

mcp = MCPServer("consar-normativo", title="Normatividad CONSAR", version=__version__, instructions=INSTRUCCIONES, website_url=PORTAL)
_con = None


def con():
    global _con
    if _con is None:
        if not BASE.exists():
            from .build import construir
            construir()
        _con = sqlite3.connect(f"file:{BASE}?mode=ro&immutable=1", uri=True, check_same_thread=False)
        _con.row_factory = sqlite3.Row
    return _con


def meta():
    return dict(con().execute("select k, v from meta").fetchall())


def sobre(**datos):
    m = meta()
    return dict(api_version=m["api_version"], release=m["release"], **datos, notice=AVISO)


def falla(codigo, pista, herramienta=None, argumentos=None):
    return sobre(error_code=codigo, hint=pista, retryable=False, **({"suggested_tool": herramienta, "suggested_arguments": argumentos or {}} if herramienta else {}))


def urn(law_id, unit_id=None, node_id=None):
    return "urn:consar:" + law_id + (f":{unit_id}" if unit_id else "") + (f"#{node_id}" if node_id else "")


def parte_urn(u):
    m = re.fullmatch(r"urn:consar:([a-z0-9-]+)(?::([a-z0-9~-]+))?(?:#(.+))?", u.strip())
    return m.groups() if m else (None, None, None)


def ficha_norma(n):
    return dict(law_id=n["law_id"], urn=urn(n["law_id"]), short_title=n["corto"], sigla=n["sigla"], title=n["titulo"], tipo=n["tipo"], numeracion=n["estilo"],
                edition_published_at=n["fecha_dof"], unidades=n["unidades"], source_url=n["fuente_url"], sinor_id=n["sinor_id"])


def cita_humana(n, u):
    return f"{u['etiqueta']}, {n['sigla'] or n['corto']} (compilación con DOF {n['fecha_dof']})"


def ficha_unidad(n, u, compact=True, hashes=False, texto=True, desde=0):
    d = dict(law_id=u["law_id"], unit_id=u["unit_id"], urn=urn(u["law_id"], u["unit_id"]), kind=u["kind"], label=u["etiqueta"], cita=cita_humana(n, u),
             edition_published_at=n["fecha_dof"])
    if u["ruta"]:
        d["ubicacion"] = u["ruta"]
    if u["derogada"]:
        d["derogada"] = True
    if texto:
        t = u["texto"]
        d["text"] = t[desde:desde + MAX_TEXTO]
        if len(t) > MAX_TEXTO or desde:
            d["total_chars"], d["text_offset"] = len(t), desde
            d["next_text_offset"] = desde + MAX_TEXTO if desde + MAX_TEXTO < len(t) else None
            d["hint"] = "Texto largo, entregado por tramos: pide el siguiente con text_offset. Para ubicar un pasaje usa search_text con law_id, o list_subarticles para leer por fracción."
    if hashes or not compact:
        d["sha256"], d["norm_sha256"] = u["sha256"], u["norm_sha256"]
    if not compact:
        d["source_url"] = n["fuente_url"]
    return d


def norma(law_id):
    return con().execute("select * from normas where law_id = ? or lower(sigla) = lower(?)", (law_id, law_id)).fetchone()


def unidad(law_id, unit_id):
    return con().execute("select * from unidades where law_id = ? and unit_id = ?", (law_id, unit_id)).fetchone()


def identifica(urn_, law_id, unit_id):
    """Devuelve (norma, unidad, nodo, error). Acepta una URN o law_id con unit_id; unit_id tolera 'Artículo 30', 'art 30 bis', 'Anexo S'."""
    nodo = None
    if urn_:
        law_id, unit_id, nodo = parte_urn(urn_)
        if not law_id:
            return None, None, None, falla("urn_invalida", "Forma esperada: urn:consar:<law_id>:<unit_id>, por ejemplo urn:consar:cuf:art-30.", "search_laws")
    if not law_id:
        return None, None, None, falla("falta_identificador", "Da una urn, o law_id (y unit_id para una unidad).", "search_laws")
    n = norma(law_id)
    if not n:
        return None, None, None, falla("norma_no_encontrada", f"No hay norma '{law_id}'. Búscala por nombre o siglas.", "search_laws", {"query": law_id})
    if not unit_id:
        return n, None, None, None
    u = unidad(n["law_id"], unit_id) or unidad(n["law_id"], a_unit_id(unit_id, n["estilo"]))
    if not u:
        return n, None, None, falla("unidad_no_encontrada", f"'{unit_id}' no existe en {n['law_id']}. Revisa el índice de la norma.", "list_units", {"law_id": n["law_id"]})
    return n, u, nodo, None


def a_unit_id(s, estilo):
    from .parser import ordinal, sin_acentos
    t = sin_acentos(s).lower().strip().rstrip(".")
    m = re.match(r"(?:art(?:iculo)?\.?\s*)?(\d+)\s*(?:o\.?)?\s*(bis|ter|quater|quinquies|sexies)?$", t)
    if m:
        return ("disp-" if estilo == "ordinal" and not t.startswith("art") else "art-") + m.group(1) + (f"-{m.group(2)}" if m.group(2) else "")
    m = re.match(r"anexo\s+([a-z]{1,2}|\d{1,2})(\s+bis|\s+ter)?$", t)
    if m:
        return "anexo-" + m.group(1) + (m.group(2) or "").replace(" ", "-")
    n = ordinal(re.sub(r"^(disposicion|regla)\s+", "", t))
    return f"disp-{n}" if n else s


Limite = Annotated[int, Field(ge=1, le=50)]
Desde = Annotated[int, Field(ge=0, le=5000)]
Consulta = Annotated[str, Field(min_length=1, max_length=200)]
TIPO = Literal["ley", "reglamento", "disposicion", "regla", "resolucion"]
CLASE = Literal["articulo", "disposicion", "transitorio", "anexo", "preambulo"]
LECTURA = dict(readOnlyHint=True, idempotentHint=True, openWorldHint=False)


@mcp.tool(annotations=LECTURA)
def search_laws(query: Consulta | None = None, tipo: TIPO | None = None, offset: Desde = 0, limit: Limite = 20, include_guide: bool = False) -> dict[str, Any]:
    """Busca normas de la CONSAR por nombre o siglas (CUF, CUO, RI, LSAR) y devuelve su law_id. Sin query lista todo el registro.
    Usa include_guide para ver cobertura, reglas de identificadores y ejemplos."""
    filas = con().execute("select * from normas order by (sigla is null), orden desc").fetchall()
    if tipo:
        filas = [n for n in filas if n["tipo"] == tipo]
    if query:
        q = normaliza(query).split()
        peso = lambda n: sum((3 if p == normaliza(n["sigla"] or "") or p == n["law_id"] else 1) for p in q if p in normaliza(f"{n['titulo']} {n['corto']} {n['sigla'] or ''} {n['law_id']}"))
        filas = sorted([n for n in filas if peso(n) >= max(1, len(q) - 1)], key=lambda n: -peso(n))
    r = sobre(total_matches=len(filas), returned=len(filas[offset:offset + limit]), offset=offset,
              next_offset=offset + limit if offset + limit < len(filas) else None, laws=[ficha_norma(n) for n in filas[offset:offset + limit]])
    if not filas:
        r.update(error_code="no_matches", hint="Quita filtros o busca por contenido con search_text.", suggested_tool="search_text", suggested_arguments={"query": query or ""})
    if include_guide:
        m, c = meta(), con()
        r["guide"] = dict(
            cobertura=[dict(r_) for r_ in c.execute("select tipo, count(*) normas, sum(unidades) unidades from normas group by tipo order by 2 desc")],
            fuente=m["fuente"], ultima_publicacion=m["ultima_publicacion"],
            identificadores={"articulo": "art-30, art-2-bis", "disposicion (normas con ordinales)": "disp-4 = Cuarta", "transitorio": "trans-<bloque>-<número>; cada modificación publicada es un bloque",
                             "anexo": "anexo-s, anexo-s-bis", "fracción o inciso": "urn:consar:cuf:art-30#fr-I/inc-a"},
            sin_texto=[dict(r_) for r_ in c.execute("select sinor_id, titulo, motivo from sin_texto")],
            limites=["El texto por unidad es el de la compilación vigente. El historial trae el texto de cada decreto modificatorio y qué unidades tocó, no la norma completa a cada fecha.",
                     "Las notas al pie de la compilación y los números de página se quitan; fórmulas y tablas de los anexos pueden salir desalineadas.",
                     "No incluye criterios del CAR, oficios, ni las disposiciones de Banxico o de la CNBV."],
            ejemplos=[{"tool": "search_text", "arguments": {"query": "instrumentos estructurados límite", "law_id": "ri"}},
                      {"tool": "resolve_urn", "arguments": {"law_id": "cuf", "unit_id": "art-30"}},
                      {"tool": "citations_to", "arguments": {"law_id": "ri", "unit_id": "anexo-s"}},
                      {"tool": "list_editions", "arguments": {"law_id": "cuf", "unit_id": "art-30"}}])
    return r


@mcp.tool(annotations=LECTURA)
def search_text(query: Consulta, mode: Literal["bm25", "literal"] = "bm25", law_id: str | None = None, unit_kind: CLASE | None = None,
                include_repealed: bool = False, offset: Desde = 0, limit: Limite = 10) -> dict[str, Any]:
    """Busca texto dentro de artículos, disposiciones, transitorios y anexos, sin distinguir acentos ni mayúsculas.
    bm25 ordena por relevancia (todas las palabras; entre comillas busca la frase); literal busca la cadena exacta. Acota con law_id."""
    c, filtros, args = con(), [], []
    if law_id:
        n = norma(law_id)
        if not n:
            return falla("norma_no_encontrada", f"No hay norma '{law_id}'.", "search_laws", {"query": law_id})
        filtros.append("u.law_id = ?"); args.append(n["law_id"])
    if unit_kind:
        filtros.append("u.kind = ?"); args.append(unit_kind)
    if not include_repealed:
        filtros.append("u.derogada = 0")
    donde = (" and " + " and ".join(filtros)) if filtros else ""
    if mode == "bm25":
        frases = re.findall(r'"([^"]+)"', query)
        sueltas = re.findall(r"[0-9A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", re.sub(r'"[^"]+"', " ", query))
        consulta = " ".join([f'"{f}"' for f in frases] + [f'"{p}"' for p in sueltas if len(p) > 1])
        if not consulta:
            return falla("consulta_vacia", "Escribe al menos una palabra de dos letras o más.")
        sql = (f"select u.*, snippet(unidades_fts, 1, '«', '»', ' … ', 28) frag, bm25(unidades_fts, 4.0, 1.0) rango from unidades_fts f "
               f"join unidades u on u.law_id = f.law_id and u.unit_id = f.unit_id where unidades_fts match ?{donde} order by rango limit ? offset ?")
        filas = c.execute(sql, (consulta, *args, limit + 1, offset)).fetchall()
    else:
        aguja = normaliza(query)
        candidatas = c.execute(f"select u.* from unidades u where 1=1{donde} order by u.law_id, u.orden", args).fetchall()
        todas = []
        for u in candidatas:
            t = normaliza(u["texto"])
            i = t.find(aguja)
            if i >= 0:
                todas.append((u, "… " + t[max(0, i - 120):i] + "«" + t[i:i + len(aguja)] + "»" + t[i + len(aguja):i + len(aguja) + 120] + " …"))
        filas = [dict(**dict(u), frag=f) for u, f in todas[offset:offset + limit + 1]]
    normas = {n["law_id"]: n for n in c.execute("select * from normas")}
    res = [dict(**ficha_unidad(normas[u["law_id"]], u, texto=False), snippet=" ".join(u["frag"].split()), chars=len(u["texto"])) for u in filas[:limit]]
    r = sobre(mode=mode, returned=len(res), offset=offset, next_offset=offset + limit if len(filas) > limit else None, results=res)
    if not res:
        r.update(error_code="no_matches", hint="Prueba menos palabras, sinónimos, o quita law_id. Con mode=bm25 deben aparecer todas las palabras en la misma unidad.")
    return r


@mcp.tool(annotations=LECTURA)
def resolve_urn(urn: str | None = None, law_id: str | None = None, unit_id: str | None = None, compact: bool = True, include_hashes: bool = False,
                text_offset: Annotated[int, Field(ge=0, le=5_000_000)] = 0) -> dict[str, Any]:
    """Devuelve el texto vigente de una unidad (artículo, disposición, transitorio o anexo), de una fracción o inciso, o la ficha de una norma.
    Acepta la urn, o law_id con unit_id ('art-30', 'Artículo 30', 'disp-4', 'Cuarta', 'Anexo S bis')."""
    n, u, nodo, err = identifica(urn, law_id, unit_id)
    if err:
        return err
    if not u:
        return sobre(law=ficha_norma(n), hint="Usa list_units para ver el índice de la norma.")
    if nodo:
        nd = con().execute("select * from nodos where law_id=? and unit_id=? and node_id=?", (u["law_id"], u["unit_id"], nodo)).fetchone()
        if not nd:
            return falla("nodo_no_encontrado", f"'{nodo}' no existe en {u['unit_id']}.", "list_subarticles", {"law_id": u["law_id"], "unit_id": u["unit_id"]})
        d = ficha_unidad(n, u, compact, include_hashes, texto=False)
        d.update(urn=f"urn:consar:{u['law_id']}:{u['unit_id']}#{nodo}", node_id=nodo, label=f"{u['etiqueta']}, {nd['etiqueta']}", text=nd["texto"])
        d["cita"] = f"{u['etiqueta']}, {nd['etiqueta']}, {n['sigla'] or n['corto']} (compilación con DOF {n['fecha_dof']})"
        if include_hashes or not compact:
            d["sha256"] = nd["sha256"]
        return sobre(unit=d)
    return sobre(unit=ficha_unidad(n, u, compact, include_hashes, desde=text_offset))


@mcp.tool(annotations=LECTURA)
def resolve_many(items: Annotated[list[dict[str, str]], Field(min_length=1, max_length=25)], compact: bool = True, include_hashes: bool = False) -> dict[str, Any]:
    """Resuelve de 1 a 25 identificadores en orden. Cada elemento lleva urn, o law_id y unit_id. Los errores se indican por elemento."""
    salida = []
    for it in items:
        r = resolve_urn(it.get("urn"), it.get("law_id"), it.get("unit_id"), compact, include_hashes, 0)
        salida.append({k: r[k] for k in ("unit", "law", "error_code", "hint") if k in r})
    return sobre(returned=len(salida), items=salida)


@mcp.tool(annotations=LECTURA)
def list_units(law_id: str, unit_kind: CLASE | None = None, offset: Desde = 0, limit: Annotated[int, Field(ge=1, le=300)] = 150) -> dict[str, Any]:
    """Índice de una norma: sus unidades en orden, con título o capítulo donde están y las primeras palabras de cada una."""
    n = norma(law_id)
    if not n:
        return falla("norma_no_encontrada", f"No hay norma '{law_id}'.", "search_laws", {"query": law_id})
    filas = con().execute("select * from unidades where law_id = ?" + (" and kind = ?" if unit_kind else "") + " order by orden", (n["law_id"], *([unit_kind] if unit_kind else []))).fetchall()
    unidades = [dict(unit_id=u["unit_id"], label=u["etiqueta"], kind=u["kind"], ubicacion=u["ruta"] or None, derogada=bool(u["derogada"]) or None, chars=len(u["texto"]),
                     inicio=" ".join(u["texto"][:140].split())) for u in filas[offset:offset + limit]]
    return sobre(law=ficha_norma(n), total=len(filas), returned=len(unidades), offset=offset, next_offset=offset + limit if offset + limit < len(filas) else None,
                 units=[{k: v for k, v in u.items() if v is not None} for u in unidades])


@mcp.tool(annotations=LECTURA)
def list_subarticles(urn: str | None = None, law_id: str | None = None, unit_id: str | None = None, include_text: bool = True, include_hashes: bool = False) -> dict[str, Any]:
    """Lista las fracciones e incisos de una unidad, con su texto. Sirve para leer por partes un artículo largo, como el de definiciones."""
    n, u, _, err = identifica(urn, law_id, unit_id)
    if err or not u:
        return err or falla("falta_identificador", "Indica la unidad.", "list_units", {"law_id": n["law_id"]})
    nodos = con().execute("select * from nodos where law_id=? and unit_id=? order by orden", (u["law_id"], u["unit_id"])).fetchall()
    lista = [dict(node_id=x["node_id"], urn=f"urn:consar:{u['law_id']}:{u['unit_id']}#{x['node_id']}", kind=x["kind"], label=x["etiqueta"],
                  **({"text": x["texto"]} if include_text else {"inicio": " ".join(x["texto"][:120].split())}), **({"sha256": x["sha256"]} if include_hashes else {})) for x in nodos]
    presupuesto, corta = MAX_TEXTO, len(lista)
    for i, x in enumerate(lista):
        presupuesto -= len(x.get("text", ""))
        if presupuesto < 0:
            corta = i
            break
    r = sobre(unit=ficha_unidad(n, u, texto=False), total=len(lista), returned=corta, nodes=lista[:corta])
    if corta < len(lista):
        r["hint"] = "Lista recortada por tamaño. Pide include_text=false para ver todas las fracciones y luego resuelve la que necesites con su urn."
    if not lista:
        r["hint"] = "La unidad no tiene fracciones detectadas; léela completa con resolve_urn."
    return r


def _citas(sql, args, n, u, offset, limit, clave):
    c = con()
    filas = c.execute(sql + " limit ? offset ?", (*args, limit + 1, offset)).fetchall()
    normas = {x["law_id"]: x for x in c.execute("select * from normas")}
    res = []
    for f in filas[:limit]:
        otra = unidad(f["o_law"], f["o_unit"]) if f["o_law"] in normas else None
        res.append({k: v for k, v in dict(law_id=f["o_law"] if f["o_law"] != "externa" else None, unit_id=f["o_unit"], literal=f["literal"], resuelta=bool(otra),
                                           urn=urn(f["o_law"], f["o_unit"]) if otra else None, cita=cita_humana(normas[f["o_law"]], otra) if otra else None).items() if v is not None})
    return sobre(unit=ficha_unidad(n, u, texto=False), returned=len(res), offset=offset, next_offset=offset + limit if len(filas) > limit else None, **{clave: res})


@mcp.tool(annotations=LECTURA)
def citations_to(urn: str | None = None, law_id: str | None = None, unit_id: str | None = None, offset: Desde = 0, limit: Limite = 30) -> dict[str, Any]:
    """Remisiones entrantes: qué unidades del corpus citan a esta unidad (por ejemplo, quién remite al Anexo S del régimen de inversión o al artículo 43 de la Ley)."""
    n, u, _, err = identifica(urn, law_id, unit_id)
    if err or not u:
        return err or falla("falta_identificador", "Indica la unidad.", "list_units", {"law_id": n["law_id"]})
    return _citas("select c.law_id o_law, c.unit_id o_unit, c.literal from citas c join unidades s on s.law_id=c.law_id and s.unit_id=c.unit_id "
                  "where c.destino_law=? and c.destino_unit=? and s.derogada=0 order by (c.law_id<>?), c.law_id, s.orden", (u["law_id"], u["unit_id"], u["law_id"]), n, u, offset, limit, "cited_by")


@mcp.tool(annotations=LECTURA)
def citations_from(urn: str | None = None, law_id: str | None = None, unit_id: str | None = None, target_law_id: str | None = None,
                   offset: Desde = 0, limit: Limite = 30) -> dict[str, Any]:
    """Remisiones salientes: a qué artículos, disposiciones, anexos o leyes remite esta unidad. Las que apuntan fuera del corpus salen con resuelta=false y su literal."""
    n, u, _, err = identifica(urn, law_id, unit_id)
    if err or not u:
        return err or falla("falta_identificador", "Indica la unidad.", "list_units", {"law_id": n["law_id"]})
    sql, args = "select destino_law o_law, destino_unit o_unit, literal from citas where law_id=? and unit_id=?", [u["law_id"], u["unit_id"]]
    if target_law_id:
        sql += " and destino_law=?"; args.append(target_law_id)
    return _citas(sql + " order by rowid", args, n, u, offset, limit, "cites")


@mcp.tool(annotations=LECTURA)
def list_editions(law_id: str, unit_id: str | None = None) -> dict[str, Any]:
    """Historial de una norma: la publicación original y cada modificación, con su fecha en el DOF y cuántas unidades tocó.
    Con unit_id devuelve sólo las modificaciones que tocaron ese artículo, disposición o anexo, y si lo modificaron, adicionaron o derogaron.
    El texto de cada decreto se lee con resolve_edition. La lista de unidades sale de leer por reglas la cláusula del decreto: orienta, no garantiza estar completa."""
    n, u, _, err = identifica(None, law_id, unit_id)
    if err:
        return err
    c = con()
    filas = c.execute("select e.*, (select count(*) from ediciones_unidades x where x.law_id=e.law_id and x.asociado_id=e.asociado_id) tocadas from ediciones e "
                      "where e.law_id=? order by e.fecha_dof, e.asociado_id", (n["law_id"],)).fetchall()
    acciones = {r_["asociado_id"]: r_["accion"] for r_ in c.execute("select asociado_id, accion from ediciones_unidades where law_id=? and unit_id=?", (n["law_id"], u["unit_id"]))} if u else {}
    eds = [{k: v for k, v in dict(edition_id=e["asociado_id"], published_at=e["fecha_dof"], kind=e["clase"], titulo=e["titulo"], has_text=e["texto"] is not None,
                                  units_changed=e["tocadas"] or None, accion=acciones.get(e["asociado_id"]), url=e["liga"]).items() if v is not None}
           for e in filas if not u or e["asociado_id"] in acciones]
    r = sobre(law=ficha_norma(n), vigente=dict(published_at=n["fecha_dof"], archivo=n["archivo"]), returned=len(eds), editions=eds)
    if u:
        r["unit"] = ficha_unidad(n, u, texto=False)
        r["hint"] = ("Modificaciones cuya cláusula menciona esta unidad. " if eds else "Ninguna cláusula de modificación menciona esta unidad; puede venir de la publicación original. ") + \
                    "Lee el decreto con resolve_edition para ver el texto que publicó."
    else:
        r["hint"] = f"Lee un decreto con resolve_edition. Los PDF originales se descargan en {PORTAL}."
    return r


@mcp.tool(annotations=LECTURA)
def resolve_edition(law_id: str, edition_id: int, text_offset: Annotated[int, Field(ge=0, le=5_000_000)] = 0, include_text: bool = True) -> dict[str, Any]:
    """Texto de una publicación del historial (la original o un decreto modificatorio), su cláusula operativa y las unidades que modificó, adicionó o derogó.
    El decreto trae sólo lo que cambia, con puntos suspensivos en lo que deja igual; no es una versión completa de la norma a esa fecha. Textos largos se entregan por tramos."""
    n = norma(law_id)
    if not n:
        return falla("norma_no_encontrada", f"No hay norma '{law_id}'.", "search_laws", {"query": law_id})
    e = con().execute("select * from ediciones where law_id=? and asociado_id=?", (n["law_id"], edition_id)).fetchone()
    if not e:
        return falla("edicion_no_encontrada", f"No hay publicación {edition_id} en el historial de {n['law_id']}.", "list_editions", {"law_id": n["law_id"]})
    d = dict(edition_id=e["asociado_id"], published_at=e["fecha_dof"], kind=e["clase"], titulo=e["titulo"], has_text=e["texto"] is not None)
    if e["clausula"]:
        d["clausula"] = e["clausula"]
    d["units_changed"] = [dict(unit_id=x["unit_id"], accion=x["accion"], **({"urn": urn(n["law_id"], x["unit_id"])} if x["vigente"] else {"en_compilacion_vigente": False}))
                          for x in con().execute("select * from ediciones_unidades where law_id=? and asociado_id=? order by rowid", (n["law_id"], edition_id))]
    if e["texto"] is None:
        d["hint"] = f"Sin texto: el PDF viene escaneado o es una liga externa. Descárgalo en {e['liga'] or PORTAL}."
    elif include_text:
        t = e["texto"]
        d["text"], d["total_chars"], d["text_offset"] = t[text_offset:text_offset + MAX_TEXTO], len(t), text_offset
        d["next_text_offset"] = text_offset + MAX_TEXTO if text_offset + MAX_TEXTO < len(t) else None
        d["sha256_fuente"] = e["sha256"]
    return sobre(law=ficha_norma(n), edition=d)


@mcp.tool(annotations=LECTURA)
def verify_text_hash(text: Annotated[str, Field(min_length=1, max_length=200_000)], urn: str | None = None, law_id: str | None = None, unit_id: str | None = None) -> dict[str, Any]:
    """Coteja un texto contra la unidad o fracción vigente: dice si coincide literal, si coincide salvo acentos, mayúsculas y espacios, o si es un fragmento contenido en ella."""
    n, u, nodo, err = identifica(urn, law_id, unit_id)
    if err or not u:
        return err or falla("falta_identificador", "Indica la unidad.", "list_units", {"law_id": n["law_id"]})
    vigente = u["texto"]
    if nodo:
        nd = con().execute("select texto from nodos where law_id=? and unit_id=? and node_id=?", (u["law_id"], u["unit_id"], nodo)).fetchone()
        if not nd:
            return falla("nodo_no_encontrado", f"'{nodo}' no existe en {u['unit_id']}.", "list_subarticles", {"law_id": u["law_id"], "unit_id": u["unit_id"]})
        vigente = nd["texto"]
    dado = text.strip()
    return sobre(unit=ficha_unidad(n, u, texto=False), literal_match=huella(dado) == huella(vigente.strip()), normalized_match=normaliza(dado) == normaliza(vigente),
                 contained=normaliza(dado) in normaliza(vigente), sha256_given=huella(dado), sha256_current=huella(vigente.strip()), chars_given=len(dado), chars_current=len(vigente))


def main():
    p = argparse.ArgumentParser(description="Servidor MCP de la normatividad de la CONSAR")
    p.add_argument("--http", action="store_true", help="sirve por HTTP en /mcp en vez de stdio")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    con()
    if a.http:
        mcp.run("streamable-http", host=a.host, port=a.port, json_response=True, stateless_http=True)
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
