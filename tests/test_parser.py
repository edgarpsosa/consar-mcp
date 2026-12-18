from consar_mcp.parser import a_romano, normaliza, nodos, ordinal, partir, remisiones, romano

NORMA_ARTICULOS = """
DISPOSICIONES de carácter general de prueba.

   El Presidente de la Comisión, con fundamento en el artículo 5 de la Ley de los Sistemas de Ahorro para el Retiro

                                   TÍTULO I
                            DISPOSICIONES GENERALES
                                 CAPÍTULO ÚNICO

    Artículo 1.- Las presentes disposiciones tienen por objeto regular lo previsto en el
artículo 43 de la Ley, así como en el artículo 2 bis de las presentes y el Anexo A.

    Artículo 2.- Para los efectos de estas disposiciones se entenderá por:
    I. Administradoras, a las administradoras de fondos;
    I bis. Activo, al activo total;
    II. Comisión, a la Comisión Nacional:
    a) en pleno, y
    b) en comités.

    Artículo 2 bis.- Se Deroga.
                                                        3
                                TRANSITORIOS
    PRIMERO.- Entrarán en vigor al día siguiente de su publicación.
    SEGUNDO.- Se abroga la circular anterior.
9 Modificaciones publicadas en el DOF el 04 de noviembre de 2025.
    PRIMERO.- Se MODIFICA el artículo 1.
                                TRANSITORIO
    ÚNICO.- La presente modificación entra en vigor hoy.

                                 ANEXO A
    Tabla de límites            10%      20%
    Artículo 99.- esto es texto del anexo, no un artículo.
"""

NORMA_ORDINALES = """
CIRCULAR de prueba
                                  CAPÍTULO I
    PRIMERA.- Objeto de las reglas.
    SEGUNDA.- Para efectos de la disposición Primera y de las disposiciones Décima Tercera y Vigésima, se estará al artículo 79 de la Ley
y al artículo 151 de la Ley del Impuesto sobre la Renta.
    DÉCIMA TERCERA.- Límites del Anexo S bis.
    VIGÉSIMA.- Otra regla.
                                TRANSITORIAS
    PRIMERA.- Vigencia.
                                 ANEXO S bis103
    contenido
"""


def test_ordinales():
    assert ordinal("PRIMERA") == 1 and ordinal("Vigésima Segunda") == 22 and ordinal("DECIMOPRIMERA") == 11 and ordinal("ÚNICO") == 1
    assert ordinal("Trigésima novena") == 39 and ordinal("CENTÉSIMA DÉCIMA") == 110
    assert ordinal("Las presentes") is None and ordinal("Comisión") is None


def test_romanos():
    assert [a_romano(n) for n in (1, 4, 9, 14, 40, 90, 148)] == ["I", "IV", "IX", "XIV", "XL", "XC", "CXLVIII"]
    assert all(romano(a_romano(n)) == n for n in range(1, 300))


def test_norma_con_articulos():
    u = {x["unit_id"]: x for x in partir(NORMA_ARTICULOS)}
    assert list(u) == ["preambulo", "art-1", "art-2", "art-2-bis", "trans-1-1", "trans-1-2", "trans-2-1", "trans-3-1", "anexo-a"]
    assert u["art-1"]["ruta"] == "TÍTULO I. DISPOSICIONES GENERALES › CAPÍTULO ÚNICO"
    assert u["art-2-bis"]["derogada"] == 1 and u["art-1"]["derogada"] == 0
    assert "Modificaciones publicadas" not in u["trans-1-2"]["texto"], "la nota al pie de la compilación se quita"
    assert "Artículo 99" in u["anexo-a"]["texto"], "dentro de un anexo no se abren unidades"
    assert "10%      20%" in u["anexo-a"]["texto"], "el anexo conserva la alineación de sus tablas"
    assert u["art-1"]["texto"].startswith("Artículo 1.- Las presentes disposiciones tienen por objeto regular lo previsto en el artículo 43")


def test_fracciones_e_incisos():
    u = {x["unit_id"]: x for x in partir(NORMA_ARTICULOS)}
    assert [n["node_id"] for n in u["art-2"]["nodos"]] == ["fr-I", "fr-I-bis", "fr-II", "fr-II/inc-a", "fr-II/inc-b"]
    assert nodos("Texto.\nC. Juan Pérez, presidente.") == [], "una letra romana suelta no es fracción si no sigue la secuencia"


def test_remisiones_articulos():
    u = {x["unit_id"]: x for x in partir(NORMA_ARTICULOS)}
    r = {(d, t) for d, t, _ in remisiones(u["art-1"], False)}
    assert r == {("lsar", "art-43"), (None, "art-2-bis"), (None, "anexo-a")}


def test_norma_con_ordinales():
    lista = partir(NORMA_ORDINALES)
    assert [x["unit_id"] for x in lista] == ["preambulo", "disp-1", "disp-2", "disp-13", "disp-20", "trans-1-1", "anexo-s-bis"]
    r = {(d, t) for d, t, _ in remisiones(lista[2], True)}
    assert r == {(None, "disp-1"), (None, "disp-13"), (None, "disp-20"), ("lsar", "art-79"), ("externa", "art-151")}
    assert (None, "anexo-s-bis") in {(d, t) for d, t, _ in remisiones(lista[3], True)}


def test_normaliza():
    assert normaliza("  Régimen   de\nINVERSIÓN ") == "regimen de inversion"


def test_nota_al_pie_pegada_al_numero():
    t = "\n".join(f"    Artículo {n}. Texto del artículo {i}." for i, n in enumerate(["1", "2", "3130", "4", "5", "699", "7"], 1))
    assert [u["unit_id"] for u in partir(t)] == [f"art-{i}" for i in range(1, 8)]


def test_clausula_de_un_decreto():
    from consar_mcp.historia import clausula, es_original, tocadas
    decreto = """
MODIFICACIONES y adiciones a las Disposiciones de prueba.
    El Presidente de la Comisión, con fundamento en el artículo 5 de la Ley, ha tenido a bien expedir las siguientes:
    ÚNICO. Se MODIFICAN: los artículos 2, fracciones III bis y XIV, 30, 182 Quáter, los Anexos B y “S”, se ADICIONAN
los artículos 36 bis y 66 quinquies y el Anexo “AA”, y se DEROGA el artículo 60, todos de las “Disposiciones de carácter general
de prueba”, publicadas en el Diario Oficial de la Federación el 18 de septiembre de 2019, para quedar en los siguientes términos:
    Artículo 2.- ...
"""
    c = clausula(decreto)
    assert c.startswith("ÚNICO. Se MODIFICAN")
    assert tocadas(c, "articulo") == [("anexo-b", "modifica"), ("anexo-s", "modifica"), ("art-2", "modifica"), ("art-30", "modifica"), ("art-182-quater", "modifica"),
                                      ("anexo-aa", "adiciona"), ("art-36-bis", "adiciona"), ("art-66-quinquies", "adiciona"), ("art-60", "deroga")]
    ordinales = "PRIMERO.- Se MODIFICAN las disposiciones Segunda, fracción XXXI, Cuarta y Décima Sexta, y se ADICIONA el Anexo U de las Disposiciones de carácter general"
    assert tocadas(clausula(ordinales), "ordinal") == [("disp-2", "modifica"), ("disp-4", "modifica"), ("disp-16", "modifica"), ("anexo-u", "adiciona")]
    assert es_original("DISPOSICIONES de carácter general en materia financiera") and not es_original("MODIFICACIONES y adiciones de la CUF")
