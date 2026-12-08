"""Reprodutibilidade: rerodar a validação tem de dar exatamente o número publicado em results/referencia/."""
import json
import subprocess
import sys
from pathlib import Path

from experimentos import ajustar
from experimentos.config import PARAMS_GLOBAL, PARAMS_JANELA
from experimentos.metricas import f1, wilson
from experimentos.rodar_validacao import calcular

RAIZ = Path(__file__).resolve().parents[1]
REF = RAIZ / "results" / "referencia"


def test_numero_publicado_e_reproduzivel():
    ref = json.loads((REF / "metricas.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(calcular())) == ref


def test_referencia_gerada_com_codigo_commitado_e_sem_pyc():
    prov = json.loads((REF / "proveniencia.json").read_text(encoding="utf-8"))
    assert len(prov["commit"]) in (40, 64), "commit completo (SHA-1 ou SHA-256)"
    assert prov["flags_python"]["-B"] is True
    assert prov["sha256_fontes"], "hash dos fontes que entraram no número"


def test_ajuste_escolhe_os_parametros_publicados_dos_dois_detectores():
    res = ajustar.escolher()
    assert res["janela"]["escolha"] == PARAMS_JANELA
    assert res["global"]["escolha"] == PARAMS_GLOBAL


def test_validacao_recusa_rodar_sem_B():
    r = subprocess.run([sys.executable, "-m", "experimentos.rodar_validacao", "--saida", "results/_nao_grava"],
                       cwd=RAIZ, capture_output=True, text=True, env={"PYTHONDONTWRITEBYTECODE": "", **_env()})
    assert r.returncode == 1 and "-B" in r.stdout
    assert not (RAIZ / "results" / "_nao_grava").exists()


def _env():
    import os
    e = dict(os.environ)
    e.pop("PYTHONDONTWRITEBYTECODE", None)
    return e


def test_metricas_uma_implementacao():
    assert f1(0, 0, 0) is None
    assert f1(0, 0, 3) == 0.0
    assert wilson(0, 0) is None
    lo, hi = wilson(53, 60)
    assert lo < 53 / 60 < hi and 0 <= lo and hi <= 1
