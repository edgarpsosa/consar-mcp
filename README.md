# consar-mcp

Servidor MCP con la normatividad vigente de la CONSAR: la Ley de los Sistemas de Ahorro para el Retiro, su reglamento y las
disposiciones de carácter general, circulares, reglas y acuerdos que la Comisión publica en su sistema de normatividad (SINOR).

Sirve para que un asistente (Claude, Cursor, ChatGPT o cualquier cliente MCP) conteste preguntas sobre la regulación del SAR
leyendo el texto exacto de cada artículo, disposición o anexo, en vez de citarlo de memoria.

Sigue el modelo de [Radar Normativo MX](https://radar-normativo.com.mx/), que cubre leyes y reglamentos pero no las disposiciones
de la CONSAR. Las herramientas llevan los mismos nombres y la misma forma de respuesta, y está hecho con lo mismo: Python, el SDK
oficial de MCP y SQLite con búsqueda de texto completo.

**Servidor público, sin cuenta ni llave:** `https://consar-mcp.vercel.app/mcp`

```
claude mcp add --transport http consar-normativo https://consar-mcp.vercel.app/mcp
```

## Qué trae

50 normas, 2,419 unidades citables (artículos, disposiciones, transitorios y anexos), 4,328 fracciones e incisos y 2,836
remisiones entre unidades, 2,122 de ellas resueltas dentro del corpus. Las principales:

| `law_id` | Siglas | Norma | DOF de la compilación |
|---|---|---|---|
| `lsar` | LSAR | Ley de los Sistemas de Ahorro para el Retiro | 2024-01-24 |
| `rlsar` | RLSAR | Reglamento de la Ley del SAR | 2024-09-27 |
| `cuf` | CUF | Disposiciones en materia financiera | 2025-07-21 |
| `cuo` | CUO | Disposiciones en materia de operaciones | 2026-12-03 |
| `ri` | RI | Régimen de inversión de las Siefores | 2025-11-04 |
| `cus` | CUS | Servicio a los usuarios | 2024-02-14 |
| `cua` | CUA | Agentes promotores | 2025-11-05 |
| `contabilidad` | | Contabilidad y estados financieros | 2024-06-13 |
| `regimen-patrimonial` | | Régimen patrimonial y reserva especial | 2021-12-31 |
| `irn` | IRN | Indicadores de rendimiento neto | 2024-04-23 |

El resto (contralores normativos, retiros programados, planes de pensiones, publicidad, circulares 19-8, 54-1 y 16-2, resoluciones
de PLD, reglas y acuerdos) sale con `search_laws`. `data/manifest.json` trae la lista completa con la huella de cada texto.

## Herramientas

| Herramienta | Para qué |
|---|---|
| `search_laws` | Ubicar una norma por nombre o siglas. Con `include_guide` explica cobertura, identificadores y límites |
| `search_text` | Buscar por contenido, por relevancia (`bm25`) o cadena exacta (`literal`), sin distinguir acentos |
| `resolve_urn` | Texto vigente de una unidad, fracción o inciso. Acepta `art-30`, `Artículo 30`, `Cuarta`, `Anexo S bis` |
| `resolve_many` | Hasta 25 unidades en una llamada |
| `list_units` | Índice de una norma, con título y capítulo de cada unidad |
| `list_subarticles` | Fracciones e incisos de una unidad, para leer por partes un artículo largo |
| `citations_to` | Quién remite a una unidad (por ejemplo, al Anexo S del régimen de inversión o al artículo 43 de la Ley) |
| `citations_from` | A qué remite una unidad |
| `list_editions` | Historial de una norma: publicación original y cada modificación. Con `unit_id`, sólo las que tocaron ese artículo |
| `resolve_edition` | Texto de un decreto modificatorio, su cláusula y las unidades que modificó, adicionó o derogó |
| `verify_text_hash` | Cotejar una cita contra el texto vigente |

Identificadores: `urn:consar:<law_id>:<unit_id>`, por ejemplo `urn:consar:cuf:art-30` o `urn:consar:ri:disp-4` (disposición
Cuarta; el régimen de inversión y las circulares numeran con ordinales). Anexos: `anexo-s-bis`. Fracciones:
`urn:consar:cuf:art-2#fr-III`. Los transitorios van por bloque, `trans-<bloque>-<número>`, porque las compilaciones traen los de
cada modificación.

## Uso

```
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/consar-mcp-build --texto     # arma data/consar.sqlite desde data/texto, unos segundos
.venv/bin/pytest -q
```

Claude Code, dentro de esta carpeta, toma el servidor de `.mcp.json`. Para tenerlo en cualquier carpeta:

```
claude mcp add --scope user consar-normativo -- /ruta/a/consar-mcp/.venv/bin/consar-mcp
```

Por HTTP, para clientes remotos o para publicarlo detrás de un proxy:

```
.venv/bin/consar-mcp --http --host 127.0.0.1 --port 8000      # queda en http://127.0.0.1:8000/mcp
```

## Actualizar el corpus

```
.venv/bin/python -m consar_mcp.sinor catalogo    # data/catalogo.json: normas vigentes y sus modificaciones
.venv/bin/python -m consar_mcp.sinor pdf --asociados   # data/raw/<id>.pdf y los decretos del historial, sólo los que falten;
                                                 # borra antes el PDF de la norma que cambió
.venv/bin/consar-mcp-build                       # PDF -> data/texto -> data/consar.sqlite y data/manifest.json
.venv/bin/pytest -q
vercel deploy --prod                             # publica la base nueva en el servidor
```

Necesita `pdftotext` (poppler). `git diff data/` después de construir muestra exactamente qué texto cambió. La descarga va en serie
y con pausa: el SINOR es un servidor público.

## Cómo está hecho

| Archivo | Qué hace |
|---|---|
| `src/consar_mcp/sinor.py` | Cliente del SINOR: catálogo, documentos asociados y PDF |
| `src/consar_mcp/parser.py` | Parte el texto en unidades, fracciones e incisos, y extrae las remisiones |
| `src/consar_mcp/historia.py` | Lee la cláusula de cada decreto modificatorio y saca qué unidades tocó |
| `api/index.py`, `vercel.json` | Entrada para Vercel: el mismo servidor por HTTP, con una portada |
| `src/consar_mcp/build.py` | Arma la base SQLite y el manifiesto. Dos corridas dan la misma base |
| `src/consar_mcp/server.py` | Las herramientas MCP, por stdio o HTTP |
| `data/catalogo.json`, `data/texto/` | Lo que va a git: el catálogo y el texto extraído de cada norma |
| `data/raw/`, `data/consar.sqlite` | Lo que no va a git: los PDF y la base, que se reconstruye |

La integración continua construye la base desde los textos, corre las pruebas, levanta el servidor por HTTP y guarda la base como
artefacto. Al empujar una etiqueta `v*` la adjunta a una versión de GitHub.

## Fuente y avisos

Los textos son las compilaciones que la CONSAR publica en el [SINOR](https://www.consar.gob.mx/gobmx/aplicativo/SINORconsar); la
Ley del SAR viene de la Cámara de Diputados. **No son versión oficial: la oficial es la del Diario Oficial de la Federación.** Este
proyecto no es de la CONSAR ni está avalado por ella, y lo que entrega no es asesoría legal.

Límites conocidos:

- El texto por unidad es el de la compilación vigente. El historial trae el texto de cada decreto modificatorio y las unidades que
  su cláusula dice modificar, adicionar o derogar; no reconstruye la norma completa a cada fecha, y esa lista se lee por reglas de
  una oración larga, así que orienta pero no garantiza estar completa.
- El texto sale de `pdftotext`. Se quitan números de página y notas al pie de la compilación; en algunos encabezados de anexo queda
  pegada la llamada de una nota ("ANEXO S bis103"). Fórmulas y tablas de los anexos pueden salir desalineadas.
- Cuatro lineamientos vienen escaneados y no entran todavía: coordinación de facultades, adquisiciones, límite de participación de
  mercado y designación de instituciones educativas. `search_laws` con `include_guide` los lista.
- Las remisiones se detectan con reglas. "La Ley" se resuelve a la Ley del SAR y "el Reglamento" a su reglamento; lo que apunta a
  otras leyes queda como remisión externa, con su literal.
- No incluye criterios del Comité de Análisis de Riesgos, oficios ni las disposiciones de Banxico o de la CNBV.
