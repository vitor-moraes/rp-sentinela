import pytest

from sentinela.ingestion.pii import CPF_MASK, is_valid_cpf, mask_cpf

VALID_CPF = "529.982.247-25"


def test_check_digits():
    assert is_valid_cpf("52998224725")
    assert not is_valid_cpf("52998224726")
    assert not is_valid_cpf("11111111111")


@pytest.mark.parametrize(
    "hidden",
    [
        "259.***.***-78",
        "***.532.188-**",
        "xxx.641.218-xx",
        "xxx.095.018.xx",
        "326******44",
        "***.245.058 - -**",
        "** * .235.888 -**",
        "700.***.***- 63",
    ],
)
def test_partially_hidden_cpfs_are_masked(hidden):
    assert mask_cpf(f"Sr.(a) FULANO, C.P.F. nº {hidden}, código") == (
        f"Sr.(a) FULANO, C.P.F. nº {CPF_MASK}, código"
    )


def test_full_valid_cpf_is_masked():
    assert mask_cpf(f"CPF {VALID_CPF} e mais") == f"CPF {CPF_MASK} e mais"


def test_bare_digits_masked_only_after_cpf_label():
    assert mask_cpf("CPF nº 52998224725") == f"CPF nº {CPF_MASK}"
    assert mask_cpf("Proposta nº 52998224725") == "Proposta nº 52998224725"


def test_cpf_split_across_lines_is_masked():
    assert mask_cpf("inscrito no CPF ***.349.928-\n**, Agente") == f"inscrito no CPF {CPF_MASK}, Agente"


@pytest.mark.parametrize(
    "text",
    [
        "CNPJ: 26.348.501/0001-57 - Inscrição Estadual: 141.348.651.118",
        "Processo Digital nº 2026/220937",
        "529.982.247-26",  # wrong check digits: not a CPF
        "R$ 2.896.635,30",
    ],
)
def test_other_numbers_are_kept(text):
    assert mask_cpf(text) == text
