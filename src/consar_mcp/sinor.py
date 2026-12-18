"""Cliente del SINOR, el sistema público de normatividad de la CONSAR.

Baja el catálogo de normas en estado "Publicación", sus documentos asociados (modificaciones, compilaciones
anteriores, acuerdos) y el PDF vigente de cada norma. Todo queda en data/raw, que no va a git.

    python -m consar_mcp.sinor catalogo      # data/catalogo.json
    python -m consar_mcp.sinor pdf           # data/raw/<id>.pdf de cada norma con archivo
    python -m consar_mcp.sinor pdf --asociados   # también los asociados, a data/raw/asociados/<id>.pdf

Va en serie y con pausa entre llamadas: es un servidor público y no hay prisa.
"""
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path

API = "https://www.consar.gob.mx/APIs/SINORApi/"
PORTAL = "https://www.consar.gob.mx/gobmx/aplicativo/SINORconsar"
RAIZ = Path(__file__).resolve().parents[2]
DATA, RAW = RAIZ / "data", RAIZ / "data" / "raw"
PAUSA = 1.5
AGENTE = "Mozilla/5.0 (compatible; consar-mcp; consulta de normatividad publica)"


def post(ruta, cuerpo, intentos=3):
    req = urllib.request.Request(API + ruta, data=json.dumps(cuerpo).encode(),
                                 headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": AGENTE})
    for i in range(intentos):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception as e:  # red lenta o corte: se reintenta con espera
            if i == intentos - 1:
                raise
            print(f"  reintento {i + 1} de {ruta}: {str(e)[:80]}", flush=True)
            time.sleep(5 * (i + 1))
        finally:
            time.sleep(PAUSA)


def fecha(s):
    """'21/07/2025' o '21/07/2025 16:30:59' -> '2025-07-21'."""
    if not s or s == "None":
        return None
    d, m, a = s[:10].split("/")
    return f"{a}-{m}-{d}"


def catalogo():
    normas = post("api/Normatividad/GetNormatividadIdEdo", {"I_CVE_NORMATIVIDAD": -1, "I_CVE_ESTADO_NORMA": 2, "I_CVE_ESTADO_ASOC": 1})
    salida = []
    for n in sorted(normas, key=lambda x: int(x["I_CVE_NORMATIVIDAD"])):
        clave = int(n["I_CVE_NORMATIVIDAD"])
        asociados = []
        if int(n.get("TIENEASOC") or 0):
            for a in post("Api/Asociacion/GetAsocIdNorma", {"I_CVE_NORMATIVIDAD": clave, "I_CVE_ESTADO_NORMA": 2, "I_CVE_ESTADO_ASO": 1}):
                asociados.append(dict(id=int(a["I_CVE_INF_ASOCIADA"]), titulo=" ".join(a["T_DSC_INF_ASOCIADA"].split()), fecha_dof=fecha(a["F_FECH_DOF_ASO"]),
                                      archivo=a.get("T_DSC_ARCHIVO") or None, liga=a.get("T_DSC_URL_REDIRIGE") or None))
        salida.append(dict(id=clave, titulo=" ".join(n["T_DSC_NORMATIVIDAD"].split()), tipo=n["T_DSC_TIPO_NORMA"].strip(), fecha_dof=fecha(n["F_FECH_DOF_NORMA"]),
                           registro=fecha(n["F_FECH_REGISTRO"]), posicion=int(n["I_NUM_POSICION"]), archivo=n.get("T_DSC_ARCHIVO") or None,
                           liga=n.get("T_DSC_URL_REDIRIGE") or None, asociados=sorted(asociados, key=lambda a: (a["fecha_dof"] or "", a["id"]))))
        print(f"{clave} {len(asociados):2d} asociados  {salida[-1]['titulo'][:90]}", flush=True)
    (DATA / "catalogo.json").write_text(json.dumps(salida, ensure_ascii=False, indent=1) + "\n")
    print(f"data/catalogo.json: {len(salida)} normas, {sum(len(n['asociados']) for n in salida)} asociados")


def baja(tipo, clave, destino):
    if destino.exists() and destino.stat().st_size > 1000:
        return "ya"
    r = post("api/ArchivoPDF/GetArchivoPdfId", {"TipoArchivoPDF": tipo, "CVE_DOCTO": clave})
    if not r or not r[0].get("G_DOC_ARCHIVO_BASE64"):
        return "vacío"
    b = base64.b64decode(r[0]["G_DOC_ARCHIVO_BASE64"])
    if b[:4] != b"%PDF":
        return f"no es PDF ({r[0].get('T_DSC_ARCHIVO')})"
    destino.write_bytes(b)
    return f"{len(b) / 1e6:.1f} MB"


LIGAS = {1114}   # normas que el SINOR sólo enlaza y que sí entran al corpus: la Ley del SAR (Cámara de Diputados)


def baja_liga(url, destino):
    if destino.exists() and destino.stat().st_size > 1000:
        return "ya"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENTE}), timeout=600) as r:
        b = r.read()
    time.sleep(PAUSA)
    if b[:4] != b"%PDF":
        return "no es PDF"
    destino.write_bytes(b)
    return f"{len(b) / 1e6:.1f} MB"


def pdf(asociados=False):
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "asociados").mkdir(exist_ok=True)
    for n in json.loads((DATA / "catalogo.json").read_text()):
        if n["id"] in LIGAS and n["liga"]:
            print(n["id"], baja_liga(n["liga"], RAW / f"{n['id']}.pdf"), n["titulo"][:70], flush=True)
        if n["archivo"]:
            print(n["id"], baja(1, n["id"], RAW / f"{n['id']}.pdf"), n["titulo"][:70], flush=True)
        for a in n["asociados"] if asociados else []:
            if a["archivo"]:
                print("  ", a["id"], baja(2, a["id"], RAW / "asociados" / f"{a['id']}.pdf"), a["titulo"][:60], flush=True)


if __name__ == "__main__":
    orden = sys.argv[1] if len(sys.argv) > 1 else ""
    if orden == "catalogo":
        catalogo()
    elif orden == "pdf":
        pdf("--asociados" in sys.argv)
    else:
        sys.exit(__doc__)
