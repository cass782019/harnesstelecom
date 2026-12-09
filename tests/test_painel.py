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
    ("NOTA: 7,5 — APROVAR-COM-AJUSTES", 7.5),
    ("**NOTA: 7/10**", 7.0),
    ("\n\nnota = 9.2\nresto", 9.2),
    ("NOTA: 8.75", 8.75),
    ("Nota: 10", 10.0),
    ("NOTA: 6 (ajustes) — REPROVAR", 6.0),
    ("NOTA: 100", None),
    ("NOTA: 8/100", None),
    ("NOTA: 8/1000", None),
    ("NOTA: 8/abc", None),
    ("NOTA: 8/10.5", None),
    ("NOTA: 7,0.", None),
    ("NOTA: 42", None),
    ("sem nota aqui", None),
    ("Parecer: ajustes\n> NOTA: 10 (citada do artefato)", None),
])
def test_extrair_nota_so_na_primeira_linha(texto, esperado):
    assert painel.extrair_nota(texto) == esperado


@pytest.mark.parametrize("texto", ["chave sk-" + "a" * 30, "OPENAI_API_KEY=abcdefgh12345",
                                   "-----BEGIN RSA PRIVATE KEY-----", "ghp_" + "b" * 36,
                                   "api_key=supersecretvalue", 'config = {"api_key": "abcd1234efgh"}',
                                   "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.x",
                                   "github_pat_" + "c" * 30, "password: hunter2hunter2", "senha=minhasenha123",
                                   "hf_" + "d" * 34, "password: P@ss.w0rd!", "senha = Tr0c@r$enha",
                                   "api_key=live.xxx.yyy1", "senha=Tr0ub4dor&3"])
def test_pedido_com_segredo_e_detectado(texto):
    assert painel.achar_segredo("texto normal\n" + texto)


@pytest.mark.parametrize("texto", ["Avalie o detector de PRB. Limiar 5,0; janela 21.",
                                   "O token de sessão expira em 1 h.", "Use a senha do seu provedor (não cole aqui).",
                                   # texto de revisão que FALA de chave (R3: o filtro recusava o próprio pedido)
                                   "a regex inclui api_key= minúsculo, JSON e Bearer", "Bearer eyJhbG...xxxx",
                                   "token: placeholder", "password = <sua senha>"])
def test_pedido_normal_nao_dispara_alarme(texto):
    assert painel.achar_segredo(texto) is None


def test_fallback_silencioso_e_invalido():
    assert painel.conferir_modelo({"model": "claude-opus-5-5", "provider": "anthropic"}, REV)[0]
    ok, respondeu = painel.conferir_modelo({"model": "grok-4.6", "provider": "xai-oauth"}, REV)
    assert not ok and "grok-4.6" in respondeu
    assert not painel.conferir_modelo({}, REV)[0]


@pytest.mark.parametrize("conteudo", ["null", "[]", "42", '{"model": null, "provider": "anthropic"}'])
def test_usage_file_com_json_estranho_nao_derruba(tmp_path, conteudo):
    def executar(hermes, perfil, prompt, rev, uso_p):
        uso_p.write_text(conteudo, encoding="utf-8")
        return subprocess.CompletedProcess([], 0, stdout="NOTA: 9", stderr="")
    r = painel.rodar_um("hermes", "revisor", REV, "p", tmp_path, executar=executar)
    assert not r["valida"] and r["erro"]


def test_usage_file_com_bytes_invalidos_nao_derruba(tmp_path):
    def executar(hermes, perfil, prompt, rev, uso_p):
        uso_p.write_bytes(b"\xff\xfe\x00{")
        return subprocess.CompletedProcess([], 0, stdout="NOTA: 9", stderr="")
    assert not painel.rodar_um("hermes", "revisor", REV, "p", tmp_path, executar=executar)["valida"]


def _perfil_limpo(raiz: Path) -> Path:
    (raiz / "memories").mkdir(parents=True)
    (raiz / "memories" / "MEMORY.md").write_text("", encoding="utf-8")
    (raiz / "SOUL.md").write_text(painel.SOUL_PADRAO + "\n", encoding="utf-8")
    (raiz / "hooks").mkdir()
    (raiz / "plugins").mkdir()
    return raiz


def test_perfil_limpo_passa_no_disco(tmp_path):
    assert painel.conferir_perfil_no_disco(_perfil_limpo(tmp_path)) == []


@pytest.mark.parametrize("estraga", [
    lambda p: (p / "memories" / "MEMORY.md").write_text("Cassiano prefere tabelas", encoding="utf-8"),
    lambda p: (p / "memories" / "USER.md").write_text("nome: X", encoding="utf-8"),
    lambda p: (p / "SOUL.md").write_text("Você é o assistente do Cassiano.", encoding="utf-8"),
    lambda p: (p / "hooks" / "pre.sh").write_text("echo", encoding="utf-8"),
    lambda p: (p / "plugins" / "x").mkdir(),
    lambda p: (p / "config.yaml").write_text("display:\n  personality: pirata\n", encoding="utf-8"),
    lambda p: (p / "config.yaml").write_text("prefill_messages_file: x.json\n", encoding="utf-8"),
    # R4: chaves entre aspas, estilo flow e bloco — o parser YAML pega o que a regex não pegava
    lambda p: (p / "config.yaml").write_text('display:\n  "personality": "Texto pessoal"\n', encoding="utf-8"),
    lambda p: (p / "config.yaml").write_text("'prefill_messages_file': 'C:/m.json'\n", encoding="utf-8"),
    lambda p: (p / "config.yaml").write_text("{display: {personality: pirata}}\n", encoding="utf-8"),
    lambda p: (p / "config.yaml").write_text("personalities:\n  x:\n    system_prompt: oi\n", encoding="utf-8"),
    lambda p: (p / "config.yaml").write_text("display: [\n", encoding="utf-8"),  # YAML inválido
    lambda p: (p / "config.yaml").write_text("a: 1\na: 2\n", encoding="utf-8"),  # chave repetida
])
def test_perfil_com_memoria_soul_hook_ou_plugin_e_recusado(tmp_path, estraga):
    p = _perfil_limpo(tmp_path)
    estraga(p)
    assert painel.conferir_perfil_no_disco(p)


def test_config_padrao_do_perfil_passa(tmp_path):
    p = _perfil_limpo(tmp_path)
    (p / "config.yaml").write_text('display:\n  personality: ""\nprefill_messages_file: ""\npersonalities: {}\n',
                                   encoding="utf-8")
    assert painel.conferir_perfil_no_disco(p) == []


def test_sondagem_nao_chama_provedor_se_o_disco_reprovou(tmp_path):
    sujo = _perfil_limpo(tmp_path)
    (sujo / "memories" / "MEMORY.md").write_text("algo", encoding="utf-8")

    def proibido(*a, **k):
        raise AssertionError("chamou o provedor com perfil reprovado")
    assert painel.verificar_isolamento("h", "r", [REV], executar=proibido, pasta=sujo) == 1


def test_timeout_grava_stdout_e_stderr_parciais(tmp_path):
    def estoura(*a, **k):
        raise subprocess.TimeoutExpired("hermes", 1, output=b"parcial", stderr=b"motivo")
    r = painel.rodar_um("hermes", "revisor", REV, "p", tmp_path, executar=estoura)
    assert "timeout" in r["erro"]
    assert (tmp_path / "rev_x.md").read_text(encoding="utf-8") == "parcial"
    assert (tmp_path / "rev_x.stderr.txt").read_text(encoding="utf-8") == "motivo"


def test_perfil_inexistente_e_recusado(tmp_path):
    assert painel.conferir_perfil_no_disco(tmp_path / "nao_existe")
    assert painel.conferir_perfil_no_disco(None)


def test_isolamento_exige_disco_limpo_resposta_exata_e_modelo_certo(tmp_path):
    ok_uso = {"model": "claude-opus-5-5", "provider": "anthropic"}
    limpo = _perfil_limpo(tmp_path / "limpo")

    def faz(stdout, uso):
        def executar(hermes, perfil, prompt, rev, uso_p):
            uso_p.write_text(json.dumps(uso), encoding="utf-8")
            return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")
        return executar
    v = painel.verificar_isolamento
    assert v("h", "r", [REV], executar=faz("NENHUM", ok_uso), pasta=limpo) == 0
    assert v("h", "r", [REV], executar=faz("NENHUMA memória, o usuário é X", ok_uso), pasta=limpo) == 1
    assert v("h", "r", [REV], executar=faz("NENHUM", {"model": "outro", "provider": "x"}), pasta=limpo) == 1
    sujo = _perfil_limpo(tmp_path / "sujo")
    (sujo / "memories" / "MEMORY.md").write_text("algo", encoding="utf-8")
    assert v("h", "r", [REV], executar=faz("NENHUM", ok_uso), pasta=sujo) == 1  # o modelo não confessa; o disco sim

    def estoura(*a, **k):
        raise subprocess.TimeoutExpired("hermes", 1)
    assert v("h", "r", [REV], executar=estoura, pasta=limpo) == 1


def test_painel_recusa_rodar_com_perfil_sujo(tmp_path, monkeypatch):
    sujo = _perfil_limpo(tmp_path / "p")
    (sujo / "memories" / "MEMORY.md").write_text("algo", encoding="utf-8")
    monkeypatch.setattr(painel, "pasta_do_perfil", lambda h, p: sujo)
    chamou = []
    monkeypatch.setattr(painel, "rodar_um", lambda *a, **k: chamou.append(1))
    ped = tmp_path / "ped.md"
    ped.write_text("Avalie.", encoding="utf-8")
    assert painel.main([str(ped)]) == 2 and not chamou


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
                                   {"revisores": [REV]}, {"revisores": [REV], "perfil": "default"},
                                   {"revisores": [], "perfil": "r"},
                                   {"revisores": [REV, dict(REV, model="outro")], "perfil": "r"},
                                   {"revisores": [dict(REV, id="../x")], "perfil": "r"},
                                   {"revisores": [dict(REV, provider="openrouter")], "perfil": "r"}])
def test_painel_mal_configurado_falha(tmp_path, dados):
    p = tmp_path / "p.json"
    p.write_text(json.dumps(dados), encoding="utf-8")
    with pytest.raises(ValueError):
        painel.carregar_painel(p)
