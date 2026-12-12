from sentinela.ingestion.acts import act_title_type, split_acts
from sentinela.ingestion.parse import Line


def body(text, page=1, bold=False):
    return Line(page=page, text=text, size=6.8, bold=bold, centered=False)


def title(text, page=1):
    return Line(page=page, text=text, size=6.8, bold=True, centered=True)


SECTION = Line(page=1, text="PODER EXECUTIVO", size=9.0, bold=True, centered=True)
DEPARTMENT = Line(page=1, text="Gabinete do Prefeito", size=8.4, bold=True, centered=True)


def test_act_title_needs_bold_centered_uppercase_keyword():
    assert act_title_type(title("PORTARIA Nº 1763")) == "portaria"
    assert act_title_type(title("EXTRATO DO TERMO Nº 03/2026")) == "extrato"
    assert act_title_type(body("PORTARIA Nº 1763", bold=True)) is None  # not centered
    assert act_title_type(title("CAPÍTULO I")) is None  # sub-heading inside an act
    assert act_title_type(title("LOTE | ITEM | QTDE")) is None  # table header
    assert act_title_type(title("Portaria de pessoal")) is None  # not upper-case


def test_split_acts_tracks_section_department_and_pages():
    lines = [
        SECTION,
        DEPARTMENT,
        title("PORTARIA Nº 1"),
        body("DE 26 DE OUTUBRO DE 2026"),
        body("Nomeia fulano."),
        title("DECRETO Nº 2"),
        body("Art. 1º Fica aprovado."),
        body("Art. 2º Revogam-se as disposições.", page=2),
    ]
    acts = split_acts(lines)

    assert [(a.act_type, a.title) for a in acts] == [
        ("portaria", "PORTARIA Nº 1"),
        ("decreto", "DECRETO Nº 2"),
    ]
    decree = acts[1]
    assert (decree.section, decree.department) == ("PODER EXECUTIVO", "Gabinete do Prefeito")
    assert (decree.page_start, decree.page_end) == (1, 2)
    assert decree.content.splitlines()[0] == "DECRETO Nº 2"
    assert [a.seq for a in acts] == [0, 1]


def test_text_before_any_title_becomes_an_other_act():
    acts = split_acts([DEPARTMENT, body("Republica-se por incorreção.")])
    assert len(acts) == 1
    assert acts[0].act_type == "other"
    assert acts[0].title == "Gabinete do Prefeito"


def test_title_without_body_is_dropped():
    acts = split_acts([DEPARTMENT, title("COMUNICADO"), DEPARTMENT])
    assert acts == []
