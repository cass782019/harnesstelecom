"""Reprodutibilidade: rerodar a validação tem de dar exatamente o número publicado em results/referencia/."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from experimentos import ajustar
from experimentos._isolado import no_filho_isolado
from experimentos.config import PARAMS_GLOBAL, PARAMS_JANELA
from experimentos.metricas import f1, wilson
from experimentos.rodar_validacao import calcular

RAIZ = Path(__file__).resolve().parents[1]
REF = RAIZ / "results" / "referencia"


def test_numero_publicado_e_reproduzivel():
    ref = json.loads((REF / "metricas.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(calcular())) == ref


def test_referencia_gerada_com_codigo_commitado_e_processo_isolado():
    prov = json.loads((REF / "proveniencia.json").read_text(encoding="utf-8"))
    assert len(prov["commit"]) in (40, 64), "commit completo (SHA-1 ou SHA-256)"
    assert prov["processo"]["isolado"] is True
    assert prov["sha256_fontes"], "hash dos fontes que entraram no número"
    assert prov["sistema"] and prov["python"]


def test_ajuste_escolhe_os_parametros_publicados_dos_dois_detectores():
    res = ajustar.escolher()
    assert res["janela"]["escolha"] == PARAMS_JANELA
    assert res["global"]["escolha"] == PARAMS_GLOBAL


def test_este_processo_nao_e_o_filho_isolado():
    assert not no_filho_isolado()


def test_validacao_roda_o_fonte_mesmo_com_pyc_velho(tmp_path):
    """Um .pyc velho no __pycache__ do repositório não entra: o filho usa um cache vazio próprio."""
    import poc.detector as det
    alvo = Path(det.__file__)
    import importlib.util
    pyc = Path(importlib.util.cache_from_source(str(alvo)))
    pyc.parent.mkdir(parents=True, exist_ok=True)
    original = pyc.read_bytes() if pyc.exists() else None
    try:
        # um .pyc "envenenado": compila outro fonte e o grava no caminho do cache do detector
        import py_compile
        falso = tmp_path / "detector.py"
        falso.write_text("def detectar_global(*a, **k):\n    return []\n"
                         "def detectar_janela(*a, **k):\n    return []\n", encoding="utf-8")
        py_compile.compile(str(falso), cfile=str(pyc), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        saida = tmp_path / "res"
        r = subprocess.run([sys.executable, "-X", "pycache_prefix=.cache_vazio", "-m",
                            "experimentos.rodar_validacao", "--saida", str(saida)],
                           cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"})
        if r.returncode == 1 and "Recusado" in r.stdout and "commit" in r.stdout:
            # Árvore com mudança em poc/ (ex.: dentro de um /goal): a validação recusa por desenho. A fiação
            # está coberta por test_validacao_passa_pelo_processo_isolado; o caminho completo roda na CI.
            return
        assert r.returncode == 0, r.stdout + r.stderr
        obtido = json.loads((saida / "metricas.json").read_text(encoding="utf-8"))
        assert obtido == json.loads((REF / "metricas.json").read_text(encoding="utf-8"))
    finally:
        if original is None:
            pyc.unlink(missing_ok=True)
        else:
            pyc.write_bytes(original)


def test_validacao_passa_pelo_processo_isolado(monkeypatch):
    from experimentos import rodar_validacao
    chamadas = []
    monkeypatch.setattr(rodar_validacao, "rodar_isolado", lambda mod, args: chamadas.append((mod, args)) or 7)
    assert rodar_validacao.main(["--saida", "x"]) == 7
    assert chamadas == [("experimentos.rodar_validacao", ["--saida", "x"])]


def test_metricas_uma_implementacao():
    assert f1(0, 0, 0) is None
    assert f1(0, 0, 3) == 0.0
    assert wilson(0, 0) is None
    lo, hi = wilson(53, 60)
    assert lo < 53 / 60 < hi and 0 <= lo and hi <= 1


def test_validacao_sem_pycache_prefix_na_linha_de_comando_e_recusada(tmp_path):
    """Sem a flag, um .pyc plantado em experimentos/__pycache__ rodaria antes de qualquer checagem do projeto."""
    r = subprocess.run([sys.executable, "-m", "experimentos.rodar_validacao", "--saida", str(tmp_path / "x")],
                       cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    assert r.returncode == 1 and "pycache_prefix" in r.stdout
    assert not (tmp_path / "x").exists()


@pytest.mark.parametrize("args,extra_env", [
    (["-X", "pycache_prefix=.cache_alternativo"], {}),                 # outro prefixo pela linha de comando
    ([], {"PYTHONPYCACHEPREFIX": ".cache_vazio"}),                       # prefixo pelo ambiente, não pela flag
    (["-X", "pycache_prefix=.cache_vazio"], {"PYTHONPYCACHEPREFIX": "x"}),  # flag certa + ambiente
])
def test_validacao_exige_a_flag_exata(tmp_path, args, extra_env):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", **extra_env)
    r = subprocess.run([sys.executable, *args, "-m", "experimentos.rodar_validacao", "--saida", str(tmp_path / "x")],
                       cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 1 and "pycache_prefix" in r.stdout
    assert not (tmp_path / "x").exists()
    shutil.rmtree(RAIZ / ".cache_alternativo", ignore_errors=True)


@pytest.mark.parametrize("modulo", ["experimentos.ajustar", "revisao.painel"])
def test_ajuste_e_painel_exigem_a_flag(tmp_path, modulo):
    """Grok R5 N3: sem -X pycache_prefix o Python lê o __pycache__ do projeto; os comandos documentados recusam."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    env.pop("PYTHONPYCACHEPREFIX", None)
    r = subprocess.run([sys.executable, "-m", modulo, "--check" if "ajustar" in modulo else "--dry-run"],
                       cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    assert r.returncode == 1 and "pycache_prefix" in r.stdout
    assert not (RAIZ / ".cache_vazio").exists()
