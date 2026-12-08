"""Reprodutibilidade: rerodar a validação tem de dar exatamente o número publicado em results/referencia/."""
import json
from pathlib import Path

from experimentos import ajustar
from experimentos.config import PARAMS_JANELA
from experimentos.rodar_validacao import calcular, wilson

REF = Path(__file__).resolve().parents[1] / "results" / "referencia"


def test_numero_publicado_e_reproduzivel():
    ref = json.loads((REF / "metricas.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(calcular())) == ref


def test_referencia_gerada_com_codigo_commitado():
    prov = json.loads((REF / "proveniencia.json").read_text(encoding="utf-8"))
    assert len(prov["commit"]) in (40, 64), "commit completo (SHA-1 ou SHA-256)"
    assert "codigo_com_mudancas_nao_commitadas" not in prov or not prov["codigo_com_mudancas_nao_commitadas"]


def test_ajuste_escolhe_os_parametros_publicados():
    escolha, _, _ = ajustar.escolher()
    assert escolha == PARAMS_JANELA


def test_wilson():
    assert wilson(0, 0) is None
    lo, hi = wilson(53, 60)
    assert lo < 53 / 60 < hi and 0 <= lo and hi <= 1
