from poc.kpi_sintetico import AMOSTRAS_POR_DIA, gerar_serie


def test_deterministica_por_semente():
    assert gerar_serie(7) == gerar_serie(7)
    assert gerar_serie(7).valores != gerar_serie(8).valores


def test_tamanho_e_faixa():
    s = gerar_serie(1)
    assert len(s.valores) == AMOSTRAS_POR_DIA
    assert all(0.0 <= v <= 100.0 for v in s.valores)


def test_picos_no_gabarito_e_longe_das_bordas():
    for semente in range(20):
        s = gerar_serie(semente)
        assert len(s.picos) == 2
        assert all(12 <= p < AMOSTRAS_POR_DIA - 12 for p in s.picos)
        assert all(s.valores[p] >= 92.0 for p in s.picos)


def test_sem_pico_quando_pedido():
    s = gerar_serie(3, picos=())
    assert s.picos == ()
    assert max(s.valores) < 92.0
