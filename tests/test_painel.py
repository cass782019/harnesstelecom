import json
import subprocess
from pathlib import Path

import pytest

from revisao import painel

REV = {"id": "x", "provider": "anthropic", "model": "claude-opus-5-5", "persona": "Você é revisor."}


def test_comando_usa_perfil_separado_e_so_toolset_todo():
    cmd = painel.comando("hermes", "revisor", "pedido", REV, Path("u.json"))
    assert cmd[:5] == ["hermes", "-p", "revisor", "-z", "pedido"]
    assert cmd[cmd.index("-t") + 1] == "todo"
    assert cmd[cmd.index("--provider") + 1] == "anthropic" and cmd[cmd.index("-m") + 1] == "claude-opus-5-5"


@pytest.mark.parametrize("texto,esperado", [
    ("NOTA: 8,5 — APROVAR", 8.5),
    ("**NOTA: 7/10**", 7.0),
    ("\n\nnota = 9.2\nresto", 9.2),
    ("NOTA: 8.75", 8.75),
    ("Nota: 10", 10.0),
    ("NOTA: 100", None),
    ("NOTA: 8/100", None),
    ("NOTA: 42", None),
    ("sem nota aqui", None),
    ("Parecer: ajustes\n> NOTA: 10 (citada do artefato)", None),
])
def test_extrair_nota_so_na_primeira_linha(texto, esperado):
    assert painel.extrair_nota(texto) == esperado


@pytest.mark.parametrize("texto", ["chave sk-" + "a" * 30, "OPENAI_API_KEY=abcdefgh12345",
                                   "-----BEGIN RSA PRIVATE KEY-----", "ghp_" + "b" * 36])
def test_pedido_com_segredo_e_detectado(texto):
    assert painel.achar_segredo("texto normal\n" + texto)


def test_pedido_normal_nao_dispara_alarme():
    assert painel.achar_segredo("Avalie o detector de PRB. Limiar 5,0; janela 21.") is None


def test_fallback_silencioso_e_invalido():
    assert painel.conferir_modelo({"model": "claude-opus-5-5", "provider": "anthropic"}, REV)[0]
    ok, respondeu = painel.conferir_modelo({"model": "grok-4.6", "provider": "xai-oauth"}, REV)
    assert not ok and "grok-4.6" in respondeu
    assert not painel.conferir_modelo({}, REV)[0]


def _falso(stdout="NOTA: 9", rc=0, grava_uso=None):
    def executar(hermes, perfil, prompt, rev, uso_p):
        if grava_uso is not None:
            uso_p.write_text(json.dumps(grava_uso), encoding="utf-8")
        return subprocess.CompletedProcess([], rc, stdout=stdout, stderr="")
    return executar


def test_sem_usage_file_novo_e_invalida_mesmo_com_um_antigo_na_pasta(tmp_path):
    (tmp_path / "rev_x.json").write_text(json.dumps({"model": "claude-opus-5-5", "provider": "anthropic"}))
    # Pasta de rodada é nova a cada execução; aqui simulamos uma pasta nova sem uso desta chamada:
    nova = tmp_path / "rodada2"
    nova.mkdir()
    r = painel.rodar_um("hermes", "revisor", REV, "pedido", nova, executar=_falso())
    assert not r["valida"] and "usage-file" in r["erro"]


def test_timeout_e_executavel_ausente_viram_invalida(tmp_path):
    def estoura(*a, **k):
        raise subprocess.TimeoutExpired("hermes", 1)

    def sem_binario(*a, **k):
        raise FileNotFoundError("hermes")
    assert "timeout" in painel.rodar_um("hermes", "revisor", REV, "p", tmp_path, executar=estoura)["erro"]
    assert "não executou" in painel.rodar_um("hermes", "revisor", REV, "p", tmp_path, executar=sem_binario)["erro"]


def test_chamada_ok(tmp_path):
    r = painel.rodar_um("hermes", "revisor", REV, "p", tmp_path,
                        executar=_falso(grava_uso={"model": "claude-opus-5-5", "provider": "anthropic"}))
    assert r["valida"] and r["nota"] == 9.0
    assert (tmp_path / "rev_x.stderr.txt").exists()


def test_consolidado_usa_so_validas_e_mediana():
    res = [
        {"id": "a", "pedido": "m1", "respondeu": "m1", "valida": True, "nota": 8.0},
        {"id": "b", "pedido": "m2", "respondeu": "m2", "valida": True, "nota": 6.0},
        {"id": "c", "pedido": "m3", "respondeu": "outro", "valida": False, "nota": 10.0,
         "erro": "modelo diferente do pedido"},
        {"id": "d", "pedido": "m4", "respondeu": "m4", "valida": True, "nota": None},
    ]
    txt = painel.consolidar(res)
    assert "Mediana das notas válidas:** 7.00 (n=2 de 4)" in txt
    assert "| c | m3 | outro | INVALIDA (modelo diferente do pedido) | 10.0 |" in txt
    assert "OK, SEM NOTA" in txt


def test_painel_do_repositorio_e_valido():
    perfil, revs = painel.carregar_painel()
    assert perfil and perfil != "default"
    assert len(revs) >= 3
    assert len({r["provider"] for r in revs}) == len(revs), "use famílias de modelo diferentes"


@pytest.mark.parametrize("dados", [{"revisores": [{"id": "a", "provider": "x"}], "perfil": "r"},
                                   {"revisores": [REV]}, {"revisores": [REV], "perfil": "default"}])
def test_painel_mal_configurado_falha(tmp_path, dados):
    p = tmp_path / "p.json"
    p.write_text(json.dumps(dados), encoding="utf-8")
    with pytest.raises(ValueError):
        painel.carregar_painel(p)
