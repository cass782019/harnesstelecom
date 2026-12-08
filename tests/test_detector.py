import pytest

from experimentos.config import PARAMS_JANELA, SEMENTES_AJUSTE, SEMENTES_VALIDACAO
from poc.detector import detectar_global, detectar_janela
from poc.kpi_sintetico import gerar_serie


def test_ajuste_e_validacao_nao_se_misturam():
    assert not set(SEMENTES_AJUSTE) & set(SEMENTES_VALIDACAO)
    assert len(SEMENTES_VALIDACAO) >= 30


def test_serie_curta_e_janela_invalida_falham_alto():
    with pytest.raises(ValueError):
        detectar_global([1.0, 2.0])
    with pytest.raises(ValueError):
        detectar_janela([1.0] * 30, janela=4)
    with pytest.raises(ValueError):
        detectar_janela([1.0] * 5, janela=21)


def test_serie_constante_sem_anomalia():
    assert detectar_global([50.0] * 10) == []
    assert detectar_janela([50.0] * 30, janela=9) == []


def test_global_acha_picos_sem_ciclo_diurno():
    s = gerar_serie(5, picos=(30, 71), ciclo_diurno=False)
    assert detectar_global(s.valores) == [30, 71]


def test_limitacao_conhecida_global_perde_pico_com_ciclo_diurno():
    # Com o limiar usual de z robusto, a carga diurna infla o MAD global e o pico some:
    # é o motivo de existir a versão por janela (o ajuste baixa o limiar do global para 1,5).
    s = gerar_serie(1)
    assert not set(detectar_global(s.valores, limiar=3.5)) & set(s.picos)


def test_janela_sem_falso_positivo_nas_sementes_de_ajuste():
    for semente in SEMENTES_AJUSTE:
        serie = gerar_serie(semente)
        achados = set(detectar_janela(serie.valores, **PARAMS_JANELA))
        assert achados <= set(serie.picos), (semente, achados, serie.picos)
        assert detectar_janela(gerar_serie(semente, picos=()).valores, **PARAMS_JANELA) == []
