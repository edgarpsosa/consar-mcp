"""Historia de cada norma: el texto de cada modificación publicada y qué unidades tocó.

El SINOR guarda, junto a la compilación vigente, la publicación original y cada decreto modificatorio. De cada
decreto se lee la cláusula operativa ("ÚNICO.- Se MODIFICAN los artículos 2, fracción III, 30... se ADICIONAN...
y se DEROGA... para quedar como sigue") y de ahí sale la lista de unidades modificadas, adicionadas o derogadas.

Es una lectura por reglas de una oración larga: sirve para ubicar qué decreto tocó un artículo, no para afirmar
que la lista está completa. El texto del decreto queda disponible para cotejar.
"""
import re

from .parser import SUFIJOS, _sufijo, limpia, ordinal, reacomoda, sin_acentos

RE_VERBO = re.compile(r"\bse\s+(modifican?|reforman?|adicionan?|derogan?|abrogan?)\b", re.I)
RE_FIN = re.compile(r"para\s+quedar|en\s+los\s+siguientes\s+t[ée]rminos|como\s+sigue|,?\s*tod[oa]s\s+(?:ell[oa]s\s+)?de\s+l[ao]s|\bde\s+las\s+[“\"]?Disposiciones|\bpublicad[ao]s?\s+en\s+el", re.I)
RE_ARABIGO = re.compile(rf"(?<![\w/.-])([1-9]\d{{0,2}})(?:\s*o\.)?(?:\s+({SUFIJOS}))?(?![\w/%]|\s*(?:de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)))", re.I)
RE_ANEXOS = re.compile(r"\bAnexos?\s+((?:[“\"]?[A-Z]{1,2}[”\"]?(?:\s+bis)?(?:\s*(?:,|y|e)\s*)?)+)")
RE_ORDINALES = re.compile(r"\b((?:[A-ZÁÉÍÓÚ][a-záéíóú]{4,15})(?:\s+[A-Za-zÁÉÍÓÚáéíóú]{5,10})?)\b")
ACCION = {"modific": "modifica", "reform": "modifica", "adicion": "adiciona", "derog": "deroga", "abrog": "deroga"}
ORIGINAL = re.compile(r"^\s*(modificaci|adici|reforma|acuerdo|resoluci|decreto|fe de erratas|compilaci|criterio)", re.I)


def clausula(texto):
    """El párrafo operativo del decreto, o None."""
    for p in reacomoda(limpia(texto)[0]).split("\n"):
        for m in RE_VERBO.finditer(p):
            antes = p[max(0, m.start() - 45):m.start()]
            marca = re.search(r"(?:art[íi]culo\s+)?\b(?:[úu]nico|primer[oa]|segund[oa]|tercer[oa])\s*\.?\s*[-–—]?\s*$", antes, re.I)
            if marca:
                return p[max(0, m.start() - 45) + marca.start():][:6000]
    return None


def tocadas(operativa, estilo):
    """[(unit_id, acción)] que menciona la cláusula operativa, en orden y sin repetir."""
    salida, vistos = [], set()
    cortes = [(m.start(), m.group(1)) for m in RE_VERBO.finditer(operativa)]
    for (ini, verbo), fin in zip(cortes, [c[0] for c in cortes[1:]] + [len(operativa)]):
        tramo = operativa[ini:fin]
        corte = RE_FIN.search(tramo)
        tramo = tramo[:corte.start()] if corte else tramo
        accion = next(v for k, v in ACCION.items() if sin_acentos(verbo).lower().startswith(k))
        tramo_sin_trans = re.sub(r"\b[Aa]rt[íi]culos?\s+[\wÁÉÍÓÚáéíóú ,y]{3,80}?[Tt]ransitori[oa]s?", " ", tramo)
        ids = []
        for m in RE_ANEXOS.finditer(tramo_sin_trans):
            ids += ["anexo-" + a.group(1).lower() + ("-bis" if a.group(2) else "") for a in re.finditer(r"([A-Z]{1,2})[”\"]?(\s+bis)?", m.group(1))]
        if estilo == "ordinal":
            for m in RE_ORDINALES.finditer(tramo_sin_trans):
                n = ordinal(m.group(1)) or ordinal(m.group(1).split()[0])
                if n:
                    ids.append(f"disp-{n}")
        else:
            sin_anexos = RE_ANEXOS.sub(" ", tramo_sin_trans)
            for m in RE_ARABIGO.finditer(sin_anexos):
                suf = _sufijo(m.group(2))
                ids.append(f"art-{m.group(1)}" + (f"-{suf}" if suf else ""))
        for u in ids:
            if u not in vistos:
                vistos.add(u); salida.append((u, accion))
    return salida


def es_original(titulo):
    return not ORIGINAL.match(titulo)
