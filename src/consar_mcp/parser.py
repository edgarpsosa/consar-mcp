"""Parte el texto de una norma en unidades citables.

Unidades:
  preambulo     lo que va antes de la primera unidad (fundamento y considerandos)
  articulo      "Artículo 12 bis.-"
  disposicion   normas que numeran con ordinales: "PRIMERA.-", "VIGÉSIMA SEGUNDA.-"
  transitorio   ordinales después de un encabezado TRANSITORIOS. Las compilaciones traen un bloque por cada
                modificación publicada, incluidos los artículos del decreto modificatorio; cada bloque se numera
  anexo         "ANEXO S bis"

Dentro de artículos, disposiciones y transitorios se separan fracciones (I., II.) e incisos (a), b)).
El texto viene de `pdftotext -layout`; no se quitan notas al pie ni números de página.
"""
import hashlib
import re
import unicodedata

UNIDADES = {"PRIMER": 1, "PRIMERO": 1, "PRIMERA": 1, "UNICO": 1, "UNICA": 1, "SEGUNDO": 2, "SEGUNDA": 2, "TERCER": 3, "TERCERO": 3, "TERCERA": 3,
            "CUARTO": 4, "CUARTA": 4, "QUINTO": 5, "QUINTA": 5, "SEXTO": 6, "SEXTA": 6, "SEPTIMO": 7, "SEPTIMA": 7, "SETIMO": 7, "SETIMA": 7,
            "OCTAVO": 8, "OCTAVA": 8, "NOVENO": 9, "NOVENA": 9}
DECENAS = {"DECIMO": 10, "DECIMA": 10, "UNDECIMO": 11, "UNDECIMA": 11, "DUODECIMO": 12, "DUODECIMA": 12, "VIGESIMO": 20, "VIGESIMA": 20,
           "TRIGESIMO": 30, "TRIGESIMA": 30, "CUADRAGESIMO": 40, "CUADRAGESIMA": 40, "QUINCUAGESIMO": 50, "QUINCUAGESIMA": 50,
           "SEXAGESIMO": 60, "SEXAGESIMA": 60, "SEPTUAGESIMO": 70, "SEPTUAGESIMA": 70, "OCTOGESIMO": 80, "OCTOGESIMA": 80,
           "NONAGESIMO": 90, "NONAGESIMA": 90, "CENTESIMO": 100, "CENTESIMA": 100, "DUCENTESIMO": 200, "DUCENTESIMA": 200,
           "TRICENTESIMO": 300, "TRICENTESIMA": 300}
SUFIJOS = r"bis|ter|qu[aá]ter|quinquies|sexies|septies|octies|nonies|decies"


def sin_acentos(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def normaliza(s):
    """Forma para comparar textos: sin acentos, minúsculas y un solo espacio."""
    return " ".join(sin_acentos(s).lower().split())


def huella(s):
    return hashlib.sha256(s.encode()).hexdigest()


def ordinal(texto):
    """'VIGÉSIMA SEGUNDA' -> 22, 'DECIMOPRIMERA' -> 11. None si no es un ordinal."""
    total, vistos = 0, 0
    for p in sin_acentos(texto).upper().split():
        if p in UNIDADES:
            total += UNIDADES[p]
        elif p in DECENAS:
            total += DECENAS[p]
        else:
            pegado = next((d for d in ("DECIMO", "DECIMA", "VIGESIMO", "VIGESIMA", "TRIGESIMO", "TRIGESIMA") if p.startswith(d) and p[len(d):] in UNIDADES), None)
            if not pegado:
                return None
            total += DECENAS[pegado] + UNIDADES[p[len(pegado):]]
        vistos += 1
    return total if vistos else None


_PAL = r"[A-Za-zÁÉÍÓÚáéíóúÑñ]{5,16}"
RE_ART_SIN_PUNTO = re.compile(r"^\s*art[íi]culo\s+(\d+)()\s+[A-ZÁÉÍÓÚ]", re.I)      # "Artículo 26 Las Administradoras..."
RE_ARTICULO = re.compile(rf"^\s*art[íi]culo\.?\s+(\d+)\s*(?:o\.?|º|°)?\s*((?:{SUFIJOS})(?:\s+\d+)?)?\s*\.?\s*[-–—.]", re.I)
RE_ART_ORDINAL = re.compile(rf"^\s*art[íi]culo\s+({_PAL}(?:\s+{_PAL})?)\s*(?:\.?\s*[-–—]|\.\s)", re.I)
RE_ORDINAL = re.compile(rf"^\s*({_PAL}(?:\s+{_PAL})?)(\s+(?:{SUFIJOS}))?\s*\.\s*[-–—]", re.I)
RE_TRANS = re.compile(r"^\s*(?:ART[ÍI]CULOS?\s+|DISPOSICI[ÓO]N(?:ES)?\s+)?TRANSITORI[OA]S?\s*\d*\s*$")
RE_ANEXO = re.compile(r"^\s*ANEXO\s+(?:[“\"]\s*)?([A-Z]{1,2}|\d{1,2})(?:\s*[”\"])?(\s+(?:BIS|Bis|bis|TER|Ter|ter))?[\d\s]*\.?$")
RE_ENCABEZADO = re.compile(r"^\s*(T[ÍI]TULO|CAP[ÍI]TULO|SECCI[ÓO]N|Secci[óo]n|Cap[íi]tulo|T[íi]tulo)\s+([A-ZÁÉÍÓÚÑ]+|\d+)(\s+(?:BIS|TER|Bis|Ter))?\.?\s*(.*)$")
RE_MARCA = re.compile(rf"^(?:[IVXLC]+(?:\s+(?:{SUFIJOS}))?\.|[a-z]\)|\d{{1,2}}\.|[ivx]+\.|[ivx]+\))\s", re.I)
RE_FRACCION = re.compile(rf"^([IVXLC]+)(?:\s+({SUFIJOS}))?\.\s+(.*)$", re.S | re.I)
RE_INCISO = re.compile(r"^([a-z])\)\s+(.*)$", re.S)
ROMANOS = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
NIVEL = {"TITULO": 0, "CAPITULO": 1, "SECCION": 2}


def romano(s):
    total = 0
    for a, b in zip(s, s[1:] + " "):
        v = ROMANOS[a]
        total += -v if b in ROMANOS and ROMANOS[b] > v else v
    return total


def a_romano(n):
    out = ""
    for v, s in ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + s, n - v
    return out


def reacomoda(lineas, conservar=False):
    """Une los renglones cortados del PDF en párrafos. En anexos (conservar) deja el renglón tal cual, por las tablas."""
    if conservar:
        texto = "\n".join(l.rstrip() for l in lineas)
        return re.sub(r"\n{3,}", "\n\n", texto).strip("\n")
    parrafos, actual = [], []
    for l in lineas:
        s = " ".join(l.split())
        if not s:
            if actual:
                parrafos.append(" ".join(actual)); actual = []
            continue
        if actual and RE_MARCA.match(s):
            parrafos.append(" ".join(actual)); actual = []
        actual.append(s)
    if actual:
        parrafos.append(" ".join(actual))
    return "\n".join(parrafos)


def nodos(texto):
    """Fracciones e incisos de una unidad. Una fracción sólo cuenta si sigue la secuencia (I, II, III...)."""
    salida, fr, ultimo, inciso = [], None, 0, None
    for p in texto.split("\n"):
        m = RE_FRACCION.match(p)
        if m and all(c in ROMANOS for c in m.group(1)) and a_romano(romano(m.group(1))) == m.group(1) and (
                romano(m.group(1)) == ultimo if m.group(2) else romano(m.group(1)) in (1, ultimo + 1)):
            suf = _sufijo(m.group(2))
            ultimo, fr, inciso = romano(m.group(1)), m.group(1) + (f"-{suf}" if suf else ""), None
            salida.append(dict(node_id=f"fr-{fr}", kind="fraccion", etiqueta=f"fracción {m.group(1)}" + (f" {suf}" if suf else ""), texto=p))
            continue
        m = RE_INCISO.match(p)
        if m and fr and (inciso is None and m.group(1) == "a" or inciso and ord(m.group(1)) == ord(inciso) + 1):
            inciso = m.group(1)
            salida.append(dict(node_id=f"fr-{fr}/inc-{inciso}", kind="inciso", etiqueta=f"fracción {fr}, inciso {inciso})", texto=p))
            continue
        if salida and not m:
            salida[-1]["texto"] += "\n" + p      # párrafo que continúa la fracción o el inciso
    return salida


def _sufijo(s):
    return sin_acentos(" ".join((s or "").lower().split())).replace(" ", "-")


RE_PAGINA = re.compile(r"^\s*(?:P[áa]gina\s+\d+\s+de\s+\d+|\d{1,4})\s*$")
RE_NOTA = re.compile(r"^\s*\d{1,3}\s+(?:Modificaci[óo]n(?:es)?|Adici[óo]n(?:es)?|Reforma(?:s|do|da)?|Adicionad[oa]s?|Modificad[oa]s?|Derogad[oa]s?|Publicad[oa]s?)\b.{0,160}\b(?:DOF|Diario Oficial)\b.*$", re.I)


def limpia(texto):
    """Quita números de página y las notas al pie de la compilación ("9 Modificaciones publicadas en el DOF el...").
    Devuelve los renglones y cuántas notas quitó."""
    lineas, notas = [], 0
    for l in texto.replace("\f", "\n").split("\n"):
        if RE_PAGINA.match(l):
            continue
        if RE_NOTA.match(l) and len(l.strip()) < 220:
            notas += 1
            continue
        lineas.append(l)
    return lineas, notas


def partir(texto):
    """Devuelve la lista de unidades de una norma, en orden."""
    lineas, _ = limpia(texto)
    unidades, ids = [], {}
    zona, bloque, ultimo_trans, ultimo_art = "cuerpo", 0, 0, 0
    ruta = [None, None, None]
    actual = dict(unit_id="preambulo", kind="preambulo", numero=None, etiqueta="Preámbulo", ruta="", lineas=[])
    estilo = None        # "articulo" u "ordinal": con qué numera el cuerpo de la norma

    def cierra():
        u = actual
        u["texto"] = reacomoda(u.pop("lineas"), conservar=u["kind"] == "anexo")
        if not u["texto"].strip():
            return
        previo = ids.get(u["unit_id"])
        if previo is not None:
            if len(unidades[previo]["texto"]) < 250 and len(u["texto"]) > len(unidades[previo]["texto"]):
                unidades[previo] = u      # la primera aparición era del índice
                return
            k = 2
            while f"{u['unit_id']}~{k}" in ids:
                k += 1
            u["unit_id"] = f"{u['unit_id']}~{k}"
            u["etiqueta"] += f" (aparición {k})"
        ids[u["unit_id"]] = len(unidades)
        unidades.append(u)

    def abre(unit_id, kind, numero, etiqueta, linea):
        nonlocal actual
        cierra()
        actual = dict(unit_id=unit_id, kind=kind, numero=numero, etiqueta=etiqueta, ruta=" › ".join(r for r in ruta if r) if kind in ("articulo", "disposicion") else "", lineas=[linea])

    i = 0
    while i < len(lineas):
        l = lineas[i]
        i += 1
        m = RE_ANEXO.match(l)
        if m and len(unidades) + (actual["kind"] != "preambulo") > 0:
            nombre = m.group(1) + (" " + m.group(2).strip().lower() if m.group(2) else "")
            zona = "anexo"
            abre("anexo-" + nombre.lower().replace(" ", "-"), "anexo", None, f"Anexo {nombre}", l)
            continue
        if zona == "anexo":
            actual["lineas"].append(l)
            continue
        if RE_TRANS.match(l):
            zona, bloque, ultimo_trans = "transitorios", bloque + 1, 0
            actual["lineas"].append("") if actual["kind"] != "preambulo" else None
            continue
        m = RE_ENCABEZADO.match(l)
        if m and zona == "cuerpo" and len(l.strip()) < 160:
            nivel = NIVEL[sin_acentos(m.group(1)).upper()]
            nombre = m.group(4).strip()
            j = i
            while not nombre and j < len(lineas) and j < i + 3:       # el nombre suele venir en el renglón siguiente
                s = lineas[j].strip()
                j += 1
                if s and not (RE_ARTICULO.match(s) or RE_ORDINAL.match(s) or RE_ENCABEZADO.match(s)) and len(s) < 160:
                    nombre = s
                    i = j
                elif s:
                    break
            ruta[nivel] = " ".join(f"{m.group(1)} {m.group(2)}{m.group(3) or ''}".split()) + (f". {nombre}" if nombre else "")
            ruta[nivel + 1:] = [None] * (2 - nivel)
            continue
        m = RE_ARTICULO.match(l)
        if not m and estilo == "articulo":
            m = RE_ART_SIN_PUNTO.match(l)
            m = m if m and int(m.group(1)) == ultimo_art + 1 else None
        if m and zona == "cuerpo" and estilo in (None, "articulo"):
            estilo = "articulo"
            suf, num = _sufijo(m.group(2)), m.group(1)
            # "Artículo 27130." es el 27 con la llamada de la nota 130 pegada: si el número salta y empieza con el que tocaba, es ése
            if not suf and int(num) != ultimo_art + 1 and len(num) > len(str(ultimo_art + 1)) and num.startswith(str(ultimo_art + 1)):
                num = str(ultimo_art + 1)
            ultimo_art = int(num)
            abre(f"art-{num}" + (f"-{suf}" if suf else ""), "articulo", int(num), f"Artículo {num}" + (f" {m.group(2).lower()}" if m.group(2) else ""), l)
            continue
        m = RE_ART_ORDINAL.match(l) or RE_ORDINAL.match(l)
        n = ordinal(m.group(1)) if m else None
        if n:
            suf = _sufijo(m.group(2)) if m.re is RE_ORDINAL and m.group(2) else ""
            nombre = " ".join(m.group(1).split()).capitalize() + (f" {suf}" if suf else "")
            if zona == "transitorios" or (zona == "cuerpo" and estilo == "articulo" and m.re is RE_ORDINAL and bloque):
                if n <= ultimo_trans:
                    bloque += 1
                zona, ultimo_trans = "transitorios", n
                abre(f"trans-{bloque}-{n}" + (f"-{suf}" if suf else ""), "transitorio", n, f"Transitorio {nombre} (bloque {bloque})", l)
                continue
            if zona == "cuerpo" and estilo in (None, "ordinal") and m.re is RE_ORDINAL:
                estilo = "ordinal"
                abre(f"disp-{n}" + (f"-{suf}" if suf else ""), "disposicion", n, f"Disposición {nombre}", l)
                continue
        actual["lineas"].append(l)
    cierra()

    for orden, u in enumerate(unidades):
        u["orden"] = orden
        cuerpo = re.sub(r"^\S.{0,60}?[-–—]\s*", "", u["texto"][:200], count=1) + u["texto"][200:]
        u["derogada"] = int(u["kind"] != "anexo" and len(cuerpo) < 120 and bool(re.search(r"\b(se\s+)?deroga(d[oa])?\b", cuerpo, re.I)))
        u["sha256"] = huella(u["texto"])
        u["norm_sha256"] = huella(normaliza(u["texto"]))
        u["nodos"] = nodos(u["texto"]) if u["kind"] in ("articulo", "disposicion", "transitorio") else []
        for k, nd in enumerate(u["nodos"]):
            nd["orden"], nd["sha256"] = k, huella(nd["texto"])
    return unidades


# ---------- remisiones ----------
_NUM = rf"\d+(?:\s*o\.)?(?:\s+(?:{SUFIJOS}))?"
RE_CITA_ART = re.compile(rf"\bart[íi]culos?\s+({_NUM}(?:\s*(?:,|y|e|o|al?)\s*{_NUM})*)", re.I)
RE_CITA_ANEXO = re.compile(r"\bAnexos?\s+((?:[“\"]?[A-Z]{1,2}[”\"]?(?:\s+bis)?)(?:\s*(?:,|y|e|o|al?)\s*[“\"]?[A-Z]{1,2}[”\"]?(?:\s+bis)?)*)(?![a-záéíóú])")
_ORD = r"(?:[A-ZÁÉÍÓÚ][a-záéíóú]{4,15})(?:\s+[A-Za-zÁÉÍÓÚáéíóú]{5,10})?"
RE_CITA_DISP = re.compile(rf"\b[Dd]isposici[óo]n(?:es)?\s+({_ORD}(?:\s*(?:,|y|e|o|al?)\s*{_ORD})*)")
RE_EXTERNA = re.compile(r"^\s*(?:,?\s*(?:fracci[óo]n(?:es)?|p[áa]rrafos?|incisos?|apartados?)[^.;]{0,60}?)?,?\s*(?:de|del)\s+(?:la|el|las|los)?\s*(Ley\b[^.;,]{0,70}|Reglamento\b[^.;,]{0,70}|C[óo]digo\b[^.;,]{0,50}|Constituci[óo]n\b[^.;,]{0,40}|presentes?\b|mism[oa]s?\b)", re.I)


_NOMBRE_PROPIO = re.compile(r"^(?:Ley|Reglamento|C[óo]digo|Constituci[óo]n)\s+(?:(?:de|del|para|sobre)\s+(?:la\s+|el\s+|los\s+|las\s+)?)?[A-ZÁÉÍÓÚ]")


def _destino_externo(frase):
    """En la normatividad de la CONSAR "la Ley" es la Ley del SAR y "el Reglamento", su reglamento."""
    f = normaliza(frase)
    if f.startswith(("present", "mism")):
        return None
    if f.startswith("ley"):
        return "lsar" if "sistemas de ahorro" in f or not _NOMBRE_PROPIO.match(frase.strip()) else "externa"
    if f.startswith("reglamento"):
        if "interior" in f:
            return "reglamento-interior"
        return "rlsar" if "sistemas de ahorro" in f or re.match(r"reglamento de la ley\s*$", f) or not _NOMBRE_PROPIO.match(frase.strip()) else "externa"
    return "externa"


def remisiones(unidad, estilo_ordinal):
    """Remisiones que salen de una unidad: (norma destino o None si es la misma, unidad destino o None, literal)."""
    t, salida = unidad["texto"], []
    for m in RE_CITA_ART.finditer(t):
        ext = RE_EXTERNA.match(t[m.end():m.end() + 160])
        destino = _destino_externo(ext.group(1)) if ext else None
        if destino is None and estilo_ordinal:
            destino = "externa"        # una norma que numera con ordinales no tiene artículos propios
        literal = t[m.start():m.end() + (ext.end() if ext else 0)].strip()
        for n in re.finditer(rf"(\d+)(?:\s*o\.)?(?:\s+({SUFIJOS}))?", m.group(1)):
            suf = _sufijo(n.group(2))
            salida.append((destino, f"art-{n.group(1)}" + (f"-{suf}" if suf else ""), literal[:200]))
    for m in RE_CITA_ANEXO.finditer(t):
        if RE_EXTERNA.match(t[m.end():m.end() + 160]) and _destino_externo(RE_EXTERNA.match(t[m.end():m.end() + 160]).group(1)):
            continue
        for n in re.finditer(r"([A-Z]{1,2})[”\"]?(\s+bis)?", m.group(1)):
            salida.append((None, "anexo-" + n.group(1).lower() + ("-bis" if n.group(2) else ""), t[m.start():m.end()][:200]))
    if estilo_ordinal:
        for m in RE_CITA_DISP.finditer(t):
            for trozo in re.split(r"\s*(?:,|\by\b|\be\b|\bo\b|\bal?\b)\s*", m.group(1)):
                n = ordinal(trozo) or ordinal(trozo.split()[0]) if trozo.strip() else None
                if n:
                    salida.append((None, f"disp-{n}", t[m.start():m.end()][:200]))
    vistos, unicas = set(), []
    for c in salida:
        if c[:2] not in vistos and not (c[0] is None and c[1] == unidad["unit_id"]):
            vistos.add(c[:2]); unicas.append(c)
    return unicas
