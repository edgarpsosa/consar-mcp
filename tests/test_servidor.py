"""Pruebas sobre el corpus real (data/texto) y sobre el servidor hablado por el protocolo."""
import json
import sqlite3

import pytest

from consar_mcp import build, server


@pytest.fixture(scope="session", autouse=True)
def base():
    if not build.BASE.exists():
        build.construir()
    return sqlite3.connect(build.BASE)


def test_corpus(base):
    uno = lambda q: base.execute(q).fetchone()[0]
    assert uno("select count(*) from normas") >= 45
    for law_id, minimo in (("cuf", 200), ("cuo", 500), ("ri", 25), ("lsar", 120), ("rlsar", 150)):
        assert uno(f"select count(*) from unidades where law_id='{law_id}' and kind in ('articulo','disposicion')") >= minimo, law_id
    assert uno("select count(*) from unidades where texto = '' or texto is null") == 0
    assert uno("select count(*) from (select law_id, unit_id from unidades group by 1, 2 having count(*) > 1)") == 0
    assert uno("select count(*) from citas where resuelta") > 1500
    # la numeración del cuerpo no tiene huecos grandes: señal de que el lector no se saltó artículos
    # (el manual de organización, sinor-1185, no es un articulado; la de controladoras empieza en el artículo 42)
    for (law_id,) in base.execute("select law_id from normas where estilo='articulo' and law_id <> 'sinor-1185'").fetchall():
        nums = sorted({r[0] for r in base.execute("select numero from unidades where law_id=? and kind='articulo' and unit_id not like '%~%'", (law_id,))})
        faltan = set(range(nums[0], nums[-1] + 1)) - set(nums) if nums else set()
        assert not faltan, (law_id, sorted(faltan)[:20])


def test_manifiesto_coincide_con_la_base(base):
    m = json.loads(build.MANIFIESTO.read_text())
    assert m["unidades"] == base.execute("select count(*) from unidades").fetchone()[0]
    assert m["release"] == dict(base.execute("select k, v from meta"))["release"]


def test_buscar_y_resolver():
    r = server.search_laws("CUF")
    assert r["laws"][0]["law_id"] == "cuf"
    r = server.search_text("instrumentos estructurados", law_id="ri", limit=5)
    assert r["returned"] == 5 and all(x["law_id"] == "ri" for x in r["results"])
    u = server.resolve_urn(law_id="RI", unit_id="Cuarta")["unit"]
    assert u["unit_id"] == "disp-4" and u["text"].startswith("CUARTA.-") and "calificaciones mínimas" in u["text"]
    assert server.resolve_urn(law_id="cuf", unit_id="Artículo 60")["unit"]["derogada"] is True
    assert server.resolve_urn(urn="urn:consar:cuf:art-2#fr-I")["unit"]["text"].startswith("I. ")
    assert server.resolve_urn(law_id="ri", unit_id="Anexo S bis")["unit"]["unit_id"] == "anexo-s-bis"


def test_errores_orientan():
    assert server.resolve_urn(law_id="no-existe")["error_code"] == "norma_no_encontrada"
    r = server.resolve_urn(law_id="cuf", unit_id="art-9999")
    assert r["error_code"] == "unidad_no_encontrada" and r["suggested_tool"] == "list_units"
    assert server.resolve_urn(urn="cualquier cosa")["error_code"] == "urn_invalida"
    assert server.search_text("zzzzqqqq")["error_code"] == "no_matches"


def test_remisiones():
    entrantes = server.citations_to(law_id="ri", unit_id="anexo-s", limit=50)["cited_by"]
    assert any(c["law_id"] == "ri" and c["unit_id"].startswith("disp-") for c in entrantes)
    assert server.citations_to(law_id="lsar", unit_id="art-43", limit=50)["returned"] > 3, "varias disposiciones se fundan en el 43 de la Ley"
    salientes = server.citations_from(law_id="ri", unit_id="disp-4")["cites"]
    assert {"anexo-a", "anexo-f"} <= {c["unit_id"] for c in salientes}


def test_cotejo_de_texto():
    t = server.resolve_urn(law_id="cuf", unit_id="art-1")["unit"]["text"]
    assert server.verify_text_hash(t, law_id="cuf", unit_id="art-1")["literal_match"] is True
    r = server.verify_text_hash(t.upper().replace("  ", " "), law_id="cuf", unit_id="art-1")
    assert r["literal_match"] is False and r["normalized_match"] is True
    assert server.verify_text_hash(t + " y algo inventado", law_id="cuf", unit_id="art-1")["contained"] is False


def test_historial():
    r = server.list_editions("ri")
    assert r["returned"] >= 8 and r["editions"][0]["published_at"] <= r["editions"][-1]["published_at"]
    assert r["editions"][0]["kind"] == "publicacion original"
    del_30 = server.list_editions("cuf", "Artículo 30")
    assert 1 <= del_30["returned"] < server.list_editions("cuf")["returned"] and all(e["accion"] == "modifica" for e in del_30["editions"])
    e = server.resolve_edition("cuf", del_30["editions"][-1]["edition_id"])["edition"]
    assert "art-30" in {u["unit_id"] for u in e["units_changed"]} and "Se MODIFICAN" in e["clausula"] and len(e["text"]) > 1000
    assert server.resolve_edition("cuf", 1)["error_code"] == "edicion_no_encontrada"


@pytest.mark.anyio
async def test_protocolo():
    """El servidor responde por MCP: lista de herramientas y una llamada."""
    from mcp.client import Client
    async with Client(server.mcp) as c:
        herramientas = {t.name for t in (await c.list_tools()).tools}
        assert {"search_laws", "search_text", "resolve_urn", "resolve_many", "list_units", "list_subarticles", "citations_to", "citations_from",
                "list_editions", "resolve_edition", "verify_text_hash"} <= herramientas
        r = await c.call_tool("resolve_urn", {"law_id": "cuf", "unit_id": "art-1"})
        assert not r.is_error and (r.structured_content or json.loads(r.content[0].text))["unit"]["unit_id"] == "art-1"


@pytest.fixture
def anyio_backend():
    return "asyncio"
