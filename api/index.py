"""Entrada para Vercel: el mismo servidor MCP, por HTTP y sin estado, en /mcp. La portada (/) explica cómo conectarse."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from starlette.responses import HTMLResponse, JSONResponse  # noqa: E402

from consar_mcp import server  # noqa: E402

REPO = "https://github.com/edgarpsosa/consar-mcp"


@server.mcp.custom_route("/", methods=["GET"])
async def portada(request):
    m = server.meta()
    url = str(request.url).rstrip("/").replace("http://", "https://") + "/mcp"
    return HTMLResponse(f"""<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Normatividad CONSAR · servidor MCP</title>
<style>body{{font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif;max-width:680px;margin:48px auto;padding:0 18px;color:#111;background:#fafaf8}}
@media (prefers-color-scheme: dark){{body{{color:#eee;background:#111}} code,pre{{background:#222!important}}}}
code,pre{{background:#eeede8;border-radius:6px;padding:2px 6px;font-size:14px}} pre{{padding:12px 14px;overflow-x:auto}} h1{{font-size:26px;margin-bottom:4px}} small{{color:#777}}</style>
<h1>Normatividad CONSAR</h1><small>Servidor MCP · versión {m["release"]} · última publicación en DOF {m["ultima_publicacion"]}</small>
<p>Ley del SAR, su reglamento y las disposiciones, circulares, reglas y acuerdos vigentes de la CONSAR, para que un asistente los consulte con el texto exacto de cada artículo, disposición o anexo.</p>
<p>Dirección del servidor, sin cuenta ni llave:</p><pre>{url}</pre>
<p>En Claude Code:</p><pre>claude mcp add --transport http consar-normativo {url}</pre>
<p>Código, cobertura y límites: <a href="{REPO}">{REPO.removeprefix("https://")}</a>.</p>
<p><small>Texto de consulta tomado de las compilaciones que publica la CONSAR. No es versión oficial: la oficial es la del Diario Oficial de la Federación. Este sitio no es de la CONSAR ni está avalado por ella, y no da asesoría legal.</small></p></html>""")


@server.mcp.custom_route("/salud", methods=["GET"])
async def salud(request):
    return JSONResponse({k: server.meta()[k] for k in ("api_version", "release", "ultima_publicacion")})


_app = server.mcp.streamable_http_app(streamable_http_path="/mcp", json_response=True, stateless_http=True,
                                     transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


async def app(scope, receive, send):
    """En Vercel la reescritura entrega todo en /api/index; la ruta pedida viaja en el parámetro `ruta` (ver vercel.json)."""
    if scope["type"] == "http":
        from urllib.parse import parse_qsl, urlencode
        q = parse_qsl(scope.get("query_string", b"").decode(), keep_blank_values=True)
        ruta = next((v for k, v in q if k == "ruta"), None)
        if ruta is not None:
            ruta = "/" + ruta.strip("/")
            scope = dict(scope, path=ruta, raw_path=ruta.encode(), query_string=urlencode([(k, v) for k, v in q if k != "ruta"]).encode())
        if scope["path"] == "/mcp" and scope["method"] == "GET":
            # Sin estado no hay nada que empujar al cliente: el canal de eventos sólo mandaría "ping" hasta agotar la función.
            # A un navegador se le manda a la portada; a un cliente MCP, el 405 que prevé el protocolo.
            acepta = dict(scope["headers"]).get(b"accept", b"").decode()
            if "text/html" in acepta:
                await send({"type": "http.response.start", "status": 307, "headers": [(b"location", b"/")]})
            else:
                await send({"type": "http.response.start", "status": 405, "headers": [(b"allow", b"POST"), (b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b"" if "text/html" in acepta else b'{"error":"Este servidor MCP atiende por POST; no abre canal de eventos."}'})
            return
    await _app(scope, receive, send)
