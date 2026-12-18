"""Construye data/consar.sqlite a partir del catálogo y de los textos.

    python -m consar_mcp.build            # PDF de data/raw -> data/texto/<id>.txt -> base
    python -m consar_mcp.build --texto    # sólo desde data/texto (lo que corre en CI; no necesita los PDF)

Los textos extraídos sí van a git: así la base se reconstruye igual en cualquier máquina sin volver a
consultar a la CONSAR. Dos corridas sobre los mismos textos dejan la misma base, byte por byte.
"""
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import __version__
from . import historia
from .parser import huella, limpia, normaliza, partir, remisiones
from .sinor import DATA, PORTAL, RAW

TEXTO, BASE, MANIFIESTO = DATA / "texto", DATA / "consar.sqlite", DATA / "manifest.json"
TIPOS = {"Disposiciones y circulares": "disposicion", "Reglas, Acuerdos y Lineamientos.": "regla", "Reglamentos": "reglamento",
         "Resoluciones de PLD.": "resolucion", "Leyes": "ley"}
# Leyes generales que el SINOR lista y que no son normatividad del SAR; se consultan mejor en un corpus de leyes.
FUERA = {1115, 1116, 1123, 1124, 1184, 1221, 1222, 1224, 1245}   # 1245 son formatos de trámite, no una norma
CORTOS = {
    1114: ("lsar", "LSAR", "Ley de los Sistemas de Ahorro para el Retiro"),
    1235: ("rlsar", "RLSAR", "Reglamento de la Ley de los Sistemas de Ahorro para el Retiro"),
    1147: ("reglamento-interior", "RI-CONSAR", "Reglamento Interior de la CONSAR"),
    1159: ("cuf", "CUF", "Disposiciones en materia financiera (CUF)"),
    1161: ("cuo", "CUO", "Disposiciones en materia de operaciones (CUO)"),
    1183: ("ri", "RI", "Régimen de inversión de las Siefores"),
    1165: ("cus", "CUS", "Disposiciones en materia de servicio a los usuarios (CUS)"),
    1172: ("cua", "CUA", "Disposiciones sobre agentes promotores (CUA)"),
    1170: ("contabilidad", None, "Disposiciones sobre contabilidad y estados financieros"),
    1168: ("contralores", None, "Disposiciones aplicables a los contralores normativos"),
    1171: ("retiros-programados", None, "Disposiciones aplicables a los retiros programados"),
    1173: ("publicidad", None, "Disposiciones en materia de publicidad y promoción"),
    1175: ("planes-pensiones", None, "Disposiciones aplicables a los planes de pensiones"),
    1177: ("regimen-patrimonial", None, "Régimen patrimonial y reserva especial"),
    1178: ("comisiones-procesar", None, "Régimen de comisiones de las empresas operadoras"),
    1160: ("irn", "IRN", "Indicadores de rendimiento neto"),
    1162: ("modelos-novedosos", None, "Disposiciones sobre modelos novedosos (Ley Fintech)"),
    1163: ("autocorreccion", None, "Disposiciones sobre programas de autocorrección"),
    1167: ("controladoras", None, "Disposiciones aplicables a sociedades controladoras de grupos financieros"),
    1182: ("circular-19-8", None, "Circular CONSAR 19-8 (información que se entrega a la Comisión)"),
    1180: ("circular-54-1", None, "Circular CONSAR 54-1"),
    1179: ("circular-16-2", None, "Circular CONSAR 16-2"),
}
ESQUEMA = """
create table normas(law_id text primary key, sinor_id integer, titulo text, corto text, sigla text, tipo text, fecha_dof text, archivo text,
                    fuente_url text, sha256_texto text, caracteres integer, unidades integer, notas_quitadas integer, estilo text, orden integer);
create table unidades(law_id text, unit_id text, kind text, numero integer, etiqueta text, ruta text, texto text, sha256 text, norm_sha256 text,
                      derogada integer, orden integer, primary key(law_id, unit_id));
create table nodos(law_id text, unit_id text, node_id text, kind text, etiqueta text, texto text, sha256 text, orden integer, primary key(law_id, unit_id, node_id));
create table citas(law_id text, unit_id text, destino_law text, destino_unit text, literal text, resuelta integer);
create index citas_origen on citas(law_id, unit_id);
create index citas_destino on citas(destino_law, destino_unit);
create table ediciones(law_id text, asociado_id integer, titulo text, fecha_dof text, archivo text, liga text, clase text, texto text, sha256 text, clausula text);
create table ediciones_unidades(law_id text, asociado_id integer, unit_id text, accion text, vigente integer);
create index eu_unidad on ediciones_unidades(law_id, unit_id);
create table sin_texto(sinor_id integer, titulo text, tipo text, fecha_dof text, motivo text);
create table meta(k text primary key, v text);
create virtual table unidades_fts using fts5(etiqueta, texto, law_id unindexed, unit_id unindexed, tokenize="unicode61 remove_diacritics 2");
"""


def a_texto(n):
    """Extrae el PDF a data/texto si hace falta y devuelve el texto, o None si no hay de dónde."""
    pdf, txt = RAW / f"{n['id']}.pdf", TEXTO / f"{n['id']}.txt"
    if "--texto" not in sys.argv and pdf.exists():
        t = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        t = "\n".join(l.rstrip() for l in t.replace("\r", "").split("\n")).strip() + "\n"
        if len(t) > 2000 and (not txt.exists() or txt.read_text() != t):
            TEXTO.mkdir(exist_ok=True)
            txt.write_text(t)
    return txt.read_text() if txt.exists() else None


def a_texto_asociado(a):
    pdf, txt = RAW / "asociados" / f"{a['id']}.pdf", TEXTO / "asociados" / f"{a['id']}.txt"
    if "--texto" not in sys.argv and pdf.exists():
        t = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        t = "\n".join(l.rstrip() for l in t.replace("\r", "").split("\n")).strip() + "\n"
        if len(t) > 1500 and (not txt.exists() or txt.read_text() != t):
            txt.parent.mkdir(parents=True, exist_ok=True)
            txt.write_text(t)
    return txt.read_text() if txt.exists() else None


def construir():
    catalogo = json.loads((DATA / "catalogo.json").read_text())
    BASE.unlink(missing_ok=True)
    con = sqlite3.connect(BASE)
    con.executescript(ESQUEMA)
    resumen, pendientes = [], []
    for n in sorted(catalogo, key=lambda n: n["id"]):
        tipo = TIPOS.get(n["tipo"])
        if not tipo or n["id"] in FUERA or (tipo == "ley" and n["id"] not in CORTOS):
            continue
        t = a_texto(n)
        if t is None:
            motivo = "PDF escaneado, sin capa de texto" if (RAW / f"{n['id']}.pdf").exists() or n["archivo"] else "el SINOR sólo da una liga externa"
            con.execute("insert into sin_texto values(?,?,?,?,?)", (n["id"], n["titulo"], tipo, n["fecha_dof"], motivo))
            continue
        law_id, sigla, corto = CORTOS.get(n["id"], (f"sinor-{n['id']}", None, n["titulo"][:90]))
        unidades = partir(t)
        estilo = "ordinal" if any(u["kind"] == "disposicion" for u in unidades) else "articulo"
        con.execute("insert into normas values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (law_id, n["id"], n["titulo"], corto, sigla, tipo, n["fecha_dof"], n["archivo"], n["liga"] or PORTAL, huella(t), len(t), len(unidades), limpia(t)[1], estilo, n["posicion"]))
        for u in unidades:
            con.execute("insert into unidades values(?,?,?,?,?,?,?,?,?,?,?)",
                        (law_id, u["unit_id"], u["kind"], u["numero"], u["etiqueta"], u["ruta"], u["texto"], u["sha256"], u["norm_sha256"], u["derogada"], u["orden"]))
            con.execute("insert into unidades_fts values(?,?,?,?)", (u["etiqueta"], u["texto"], law_id, u["unit_id"]))
            for nd in u["nodos"]:
                con.execute("insert or ignore into nodos values(?,?,?,?,?,?,?,?)", (law_id, u["unit_id"], nd["node_id"], nd["kind"], nd["etiqueta"], nd["texto"], nd["sha256"], nd["orden"]))
            pendientes += [(law_id, u["unit_id"], d or law_id, du, lit) for d, du, lit in remisiones(u, estilo == "ordinal")]
        propias = {u["unit_id"] for u in unidades}
        primera = min((a["fecha_dof"] or "9") for a in n["asociados"]) if n["asociados"] else None
        for a in n["asociados"]:
            ta = a_texto_asociado(a) if a["archivo"] else None
            original = historia.es_original(a["titulo"]) and a["fecha_dof"] == primera
            clau = historia.clausula(ta) if ta and not original else None
            con.execute("insert into ediciones values(?,?,?,?,?,?,?,?,?,?)", (law_id, a["id"], a["titulo"], a["fecha_dof"], a["archivo"], a["liga"],
                        "publicacion original" if original else "modificacion", "\n".join(limpia(ta)[0]).strip() if ta else None, huella(ta) if ta else None, clau))
            for uid, accion in historia.tocadas(clau, estilo) if clau else []:
                con.execute("insert into ediciones_unidades values(?,?,?,?,?)", (law_id, a["id"], uid, accion, int(uid in propias)))
        resumen.append(dict(law_id=law_id, sinor_id=n["id"], fecha_dof=n["fecha_dof"], sha256_texto=huella(t), unidades=len(unidades),
                            historial=[r_[0] for r_ in con.execute("select coalesce(sha256, '') from ediciones where law_id=? order by asociado_id", (law_id,))]))
    existe = {(a, b) for a, b in con.execute("select law_id, unit_id from unidades")}
    con.executemany("insert into citas values(?,?,?,?,?,?)", [(*c, int((c[2], c[3]) in existe)) for c in pendientes])
    huella_corpus = hashlib.sha256(json.dumps(resumen, sort_keys=True).encode()).hexdigest()
    ultima = max(r["fecha_dof"] or "" for r in resumen)
    meta = dict(api_version=__version__, release=f"v{ultima}-{huella_corpus[:8]}", ultima_publicacion=ultima, manifest_sha256=huella_corpus, fuente=PORTAL)
    con.executemany("insert into meta values(?,?)", meta.items())
    con.commit()
    con.execute("vacuum")
    cuenta = lambda q: con.execute(q).fetchone()[0]
    meta.update(normas=len(resumen), unidades=cuenta("select count(*) from unidades"), nodos=cuenta("select count(*) from nodos"), citas=cuenta("select count(*) from citas"),
                citas_resueltas=cuenta("select count(*) from citas where resuelta"), sin_texto=cuenta("select count(*) from sin_texto"),
                ediciones=cuenta("select count(*) from ediciones"), ediciones_con_texto=cuenta("select count(*) from ediciones where texto is not null"),
                unidades_con_historia=cuenta("select count(*) from (select distinct law_id, unit_id from ediciones_unidades where vigente)"), detalle=resumen)
    con.close()
    MANIFIESTO.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    return meta


def main():
    m = construir()
    print(f"{BASE.relative_to(DATA.parent)}: {m['normas']} normas, {m['unidades']} unidades, {m['nodos']} fracciones e incisos, "
          f"{m['citas']} remisiones ({m['citas_resueltas']} resueltas), {m['sin_texto']} sin texto; {m['ediciones']} publicaciones en el historial "
          f"({m['ediciones_con_texto']} con texto, {m['unidades_con_historia']} unidades con modificaciones ubicadas). Versión {m['release']}")


if __name__ == "__main__":
    main()
