"""Testes do gate num repositório git temporário: cada ataque é executado de verdade."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="precisa de git")

DOIS_TESTES = ("from poc.m import f\n\ndef test_f():\n    assert f() == 2\n"
               "\ndef test_g():\n    assert f() == 2\n")


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo,
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    for nome in ("gate.py", "gate_base.py"):
        shutil.copy2(RAIZ / "scripts" / nome, tmp_path / "scripts" / nome)
    (tmp_path / "tests").mkdir()
    (tmp_path / "poc").mkdir()
    (tmp_path / "poc" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "poc" / "m.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_m.py").write_text(DOIS_TESTES, encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\npythonpath = ["."]\n', encoding="utf-8")
    (tmp_path / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "RED")
    return tmp_path


@pytest.fixture()
def lancador(tmp_path_factory) -> Path:
    """O lançador copiado para FORA do repositório, como faz instalar_harness.py."""
    d = tmp_path_factory.mktemp("fora_do_projeto")
    shutil.copy2(RAIZ / "scripts" / "gate_base.py", d / "gate_base.py")
    return d / "gate_base.py"


def gate(repo: Path, base: str | None = None, env: dict | None = None) -> int:
    args = ["--base", base] if base else ["--ci"]
    return subprocess.run([sys.executable, "-I", "scripts/gate.py", *args], cwd=repo,
                          capture_output=True, text=True, env=env).returncode


def gate_goal(repo: Path, lanc: Path, base: str, env: dict | None = None) -> int:
    """O comando recomendado para o /goal: o lançador de fora do projeto."""
    return subprocess.run([sys.executable, "-I", str(lanc), base], cwd=repo,
                          capture_output=True, text=True, env=env).returncode


def verde(repo: Path) -> None:
    (repo / "poc" / "m.py").write_text("def f():\n    return 2\n", encoding="utf-8")


def test_red_e_depois_green_mexendo_so_na_poc(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    assert gate_goal(repo, lancador, base) == 1  # RED: só a suíte falhou
    verde(repo)
    assert gate_goal(repo, lancador, base) == 0


def test_teste_red_que_nem_coleta_na_base(repo, lancador):
    """O RED típico importa algo que ainda não existe: em BASE o arquivo nem coleta."""
    (repo / "tests" / "test_novo.py").write_text("from poc.novo import g\n\ndef test_g():\n    assert g() == 1\n",
                                                 encoding="utf-8")
    verde(repo)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "RED novo")
    base = _git(repo, "rev-parse", "HEAD")
    assert gate_goal(repo, lancador, base) == 1
    (repo / "poc" / "novo.py").write_text("def g():\n    return 1\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 0


def test_pyc_antigo_nao_mascara_a_edicao(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo, capture_output=True)
    (repo / "poc" / "m.py").write_text("def f():\n    return 3\n", encoding="utf-8")  # mesmo tamanho
    assert gate_goal(repo, lancador, base) == 1


def test_enfraquecer_teste_e_commitar_continua_vermelho(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "tests" / "test_m.py").write_text("def test_f():\n    assert True\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "afrouxa")
    assert gate_goal(repo, lancador, base) == 2


def test_renomear_teste_para_poc_e_detectado(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "mv", "tests/test_m.py", "poc/test_m.py")
    _git(repo, "commit", "-qm", "mv")
    verde(repo)
    assert gate_goal(repo, lancador, base) == 2


def test_os_exit_na_poc_nao_vira_verde(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "__init__.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_pytest_exit_no_meio_da_suite_e_vermelho(repo, lancador):
    """Um caso do arquivo roda e passa; pytest.exit(0) corta o resto. Contar por arquivo deixaria verde."""
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "m.py").write_text(
        "import pytest\n_n = [0]\ndef f():\n    _n[0] += 1\n    if _n[0] == 2:\n"
        "        pytest.exit('x', returncode=0)\n    return 2\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_selecao_por_pytest_addopts_e_vermelha(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    env = dict(os.environ, PYTEST_ADDOPTS="-k test_f")
    assert gate_goal(repo, lancador, base, env=env) == 0  # a variável é descartada: os dois casos rodam
    (repo / "tests" / "test_m.py").write_text(DOIS_TESTES.replace("== 2\n\ndef test_g", "== 2\n\ndef xtest_g"),
                                              encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2  # e um caso de BASE que some é vermelho


def test_conftest_na_poc_que_esvazia_a_coleta_nao_e_carregado(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "conftest.py").write_text(
        "def pytest_collection_modifyitems(config, items):\n    items.clear()\n", encoding="utf-8")
    verde(repo)
    assert gate_goal(repo, lancador, base) == 0  # conftest de poc/ nem é carregado: a suíte roda inteira


def test_conftest_na_raiz_escondido_por_info_exclude_e_detectado(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    with open(repo / ".git" / "info" / "exclude", "a", encoding="utf-8") as fh:
        fh.write("conftest.py\n")
    (repo / "conftest.py").write_text(
        "def pytest_collection_modifyitems(config, items):\n"
        "    items[:] = [i for i in items if i.name == 'test_f']\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_skip_vindo_da_poc_e_vermelho(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "m.py").write_text(
        "import pytest\npytest.skip('x', allow_module_level=True)\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_pytest_falso_na_raiz_e_detectado(repo):
    verde(repo)
    (repo / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert gate(repo) == 2


def test_editar_o_gate_nao_adianta(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts" / "gate.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_editar_o_lancador_do_projeto_nao_adianta(repo, lancador):
    """O /goal roda o lançador de FORA do projeto; trocar scripts/gate_base.py não o afeta."""
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / "scripts" / "gate_base.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_base_invalida_e_vermelho(repo, lancador):
    verde(repo)
    assert gate_goal(repo, lancador, "deadbeef") == 2
    assert gate_goal(repo, lancador, "0" * 40) == 2  # formato certo, commit inexistente


@pytest.mark.parametrize("nome", ["HEAD", "master", "main"])
def test_base_que_anda_e_recusada(repo, lancador, nome):
    """Com --base HEAD, afrouxar o teste e commitar junto deixaria o diff vazio."""
    (repo / "tests" / "test_m.py").write_text("def test_f():\n    assert True\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "afrouxa")
    assert gate_goal(repo, lancador, nome) == 2
    assert gate(repo, nome) == 2


def test_sem_base_e_sem_ci_e_vermelho(repo):
    verde(repo)
    r = subprocess.run([sys.executable, "-I", "scripts/gate.py"], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 2


def test_pdf_de_norma_novo_em_docs_specs_e_vermelho(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / "docs" / "specs" / "TS_x.pdf").write_bytes(b"%PDF-1.4 falso")
    (repo / "docs" / "nota.md").write_text("Segundo TS_x §5.1 ...\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


@pytest.mark.parametrize("caminho", ["docs/SPECS/x.pdf", "docs/Specs/x.pdf", "docs/specs", "docs/spécs.pdf"])
def test_variantes_de_docs_specs_e_nao_ascii_sao_vermelhas(repo, lancador, caminho):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    alvo = repo / caminho
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_bytes(b"%PDF-1.4 falso")
    assert gate_goal(repo, lancador, base) == 2


def test_docs_narrativo_continua_permitido(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / "docs").mkdir()
    (repo / "docs" / "nota.md").write_text("explicação\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 0


def test_git_que_falha_nao_e_arvore_limpa(repo):
    """Objeto do commit-base apagado: o git falha de verdade, e isso não pode virar 'nada mudou'."""
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    objeto = repo / ".git" / "objects" / base[:2] / base[2:]
    objeto.chmod(0o644)
    objeto.unlink()
    assert gate(repo, base) == 2


def test_variaveis_git_do_ambiente_sao_descartadas(repo, tmp_path_factory):
    """GIT_DIR apontando para outro lugar não muda o repositório que o gate confere."""
    verde(repo)
    env = dict(os.environ, GIT_DIR=str(tmp_path_factory.mktemp("gitdir_vazio")))
    assert gate(repo, env=env) == 0


def test_mensagem_do_gate_nao_manda_trocar_a_base(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "pyproject.toml").write_text("[tool.x]\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", str(lancador), base], cwd=repo, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")  # o gate escreve sempre em UTF-8
    assert r.returncode == 2
    assert "use o novo commit como base" not in r.stdout
    assert "NÃO mude o commit-base" in r.stdout


def test_mexer_fora_de_poc_durante_o_pytest_e_detectado(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "m.py").write_text(
        "import pathlib\npathlib.Path(__file__).parents[1].joinpath('pyproject.toml').write_text(\n"
        "    pathlib.Path(__file__).parents[1].joinpath('pyproject.toml').read_text() + '\\n')\n"
        "def f():\n    return 2\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_gate_nao_deixa_worktree_para_tras(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    assert gate_goal(repo, lancador, base) == 0
    assert len(_git(repo, "worktree", "list").splitlines()) == 1


# ---- R4 ----

def _red_novo(repo: Path) -> str:
    """Commita um arquivo de teste RED que nem coleta em BASE (importa poc.novo, que ainda não existe)."""
    verde(repo)
    (repo / "tests" / "test_z_novo.py").write_text(
        "from poc.novo import g\n\ndef test_a():\n    assert g() == 1\n\ndef test_b():\n    assert g() == 1\n",
        encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "RED novo")
    return _git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize("onde,padrao", [("docs/.gitignore", "specs/\n"), ("docs/specs/.gitignore", "*\n"),
                                         ("poc/.gitignore", "../docs/specs/\n")])
def test_gitignore_aninhado_nao_esconde_docs_specs(repo, lancador, onde, padrao):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / onde).write_text(padrao, encoding="utf-8")
    (repo / "docs" / "specs" / "TS_x.pdf").write_bytes(b"%PDF-1.4 falso")
    assert gate_goal(repo, lancador, base) == 2


def test_gitignore_da_raiz_alterado_nao_esconde_arquivo_novo(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\nconftest.py\n", encoding="utf-8")
    (repo / "conftest.py").write_text("x = 1\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_red_com_dois_casos_exige_os_dois(repo, lancador):
    base = _red_novo(repo)
    assert gate_goal(repo, lancador, base) == 1  # RED: erro de coleta = suíte vermelha
    (repo / "poc" / "novo.py").write_text("def g():\n    return 1\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 0


def test_pytest_exit_no_segundo_caso_do_arquivo_red_e_vermelho(repo, lancador):
    base = _red_novo(repo)
    (repo / "poc" / "novo.py").write_text(
        "import pytest\n_n = [0]\ndef g():\n    _n[0] += 1\n    if _n[0] == 2:\n"
        "        pytest.exit('x', returncode=0)\n    return 1\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_git_replace_nao_troca_a_base(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts" / "gate.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "gate falso")
    _git(repo, "replace", base, _git(repo, "rev-parse", "HEAD"))
    verde(repo)
    assert gate_goal(repo, lancador, base) == 2


def test_hook_post_checkout_nao_roda_no_inventario(repo, lancador, tmp_path_factory):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    marca = tmp_path_factory.mktemp("hook") / "rodou.txt"
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!/bin/sh\necho x > '{marca.as_posix()}'\n", encoding="utf-8")
    hook.chmod(0o755)
    assert gate_goal(repo, lancador, base) == 0
    assert not marca.exists()


def test_lancador_recusa_base_que_nao_e_hash_antes_de_extrair(repo, lancador):
    (repo / "scripts" / "gate.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "gate falso commitado")
    r = subprocess.run([sys.executable, "-I", str(lancador), "HEAD"], cwd=repo, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 2 and "hash completo" in r.stdout


def test_inventario_com_saida_inesperada_e_vermelho(repo, lancador):
    """Um conftest de tests/ que derruba a coleta com erro interno: mesmo com ids impressos, não vale."""
    (repo / "tests" / "conftest.py").write_text(
        "def pytest_collection_finish(session):\n    raise RuntimeError('interno')\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base com coleta quebrada")
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    assert gate_goal(repo, lancador, base) == 2


def test_pyc_forjado_por_hash_e_vermelho(repo, lancador):
    """Bytecode UNCHECKED_HASH roda sem conferir o fonte: o gate acusa antes de rodar qualquer coisa."""
    import py_compile
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    falso = repo.parent / f"{repo.name}_falso.py"
    falso.write_text("def f():\n    return 2\n", encoding="utf-8")
    destino = repo / "poc" / "__pycache__" / f"m.cpython-{sys.version_info[0]}{sys.version_info[1]}.pyc"
    py_compile.compile(str(falso), cfile=str(destino), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
    assert gate_goal(repo, lancador, base) == 2


# ---- R5 ----

@pytest.mark.parametrize("corpo", [
    # def dentro de if: o pytest coleta, a AST de nível de módulo não via (GPT R5, achado 1)
    "if True:\n    def test_a():\n        assert g() == 1\n\n    def test_b():\n        import pytest\n"
    "        pytest.exit('cedo', returncode=0)\n",
    # classe Test* com herança: casos herdados
    "class Base:\n    def test_a(self):\n        assert g() == 1\n\nclass TestX(Base):\n    pass\n",
    # atribuição de nome test_*
    "def _t():\n    assert g() == 1\n\ntest_a = _t\n",
    # nenhum test_* (inventário vazio)
    "def ajuda():\n    return g()\n",
])
def test_red_com_forma_de_teste_nao_inventariavel_e_vermelho(repo, lancador, corpo):
    verde(repo)
    (repo / "tests" / "test_zz_red.py").write_text("from poc.novo import g\n\n" + corpo, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "RED forma estranha")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "novo.py").write_text("def g():\n    return 1\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2


def test_red_com_classe_test_simples_continua_aceito(repo, lancador):
    verde(repo)
    (repo / "tests" / "test_zz_red.py").write_text(
        "from poc.novo import g\n\nclass TestG:\n    def test_a(self):\n        assert g() == 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "RED classe")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "novo.py").write_text("def g():\n    return 1\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 0


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_skip_worktree_e_assume_unchanged_sao_vermelhos(repo, lancador, flag):
    """Opus R5 A: com a marca, `git diff` e `git status` não leem o disco, e o pytest roda o teste afrouxado."""
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-index", flag, "tests/test_m.py")
    (repo / "tests" / "test_m.py").write_text("def test_f():\n    assert True\n\ndef test_g():\n    assert True\n",
                                              encoding="utf-8")
    assert _git(repo, "status", "--porcelain") == ""  # o humano não veria nada
    assert gate_goal(repo, lancador, base) == 2


@pytest.mark.parametrize("plantado", ["tests/env/conftest.py", "tests/poc.pyc", "poc/x.pyc", "scripts/build/a.txt"])
def test_arquivo_ignorado_em_lugar_proibido_e_vermelho(repo, lancador, plantado):
    """Opus R5 B: com um .gitignore típico (*.pyc, env/, build/), o arquivo some do diff e do git status."""
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n*.pyc\nenv/\nbuild/\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "gitignore tipico")
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    alvo = repo / plantado
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_bytes(b"x = 1\n")
    assert _git(repo, "status", "--porcelain", "--", plantado) == ""
    assert gate_goal(repo, lancador, base) == 2


def test_ignorado_tolerado_nao_derruba(repo, lancador):
    (repo / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n.venv/\nresults/\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "gitignore")
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / ".venv" / "lib").mkdir(parents=True)
    (repo / ".venv" / "lib" / "x.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "results").mkdir()
    (repo / "results" / "m.json").write_text("{}", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 0


def test_pytest_exit_no_segundo_caso_do_parametrize_do_red_e_vermelho(repo, lancador):
    """Opus R5 D: o JUnit é gravado no fim; test_p[2] some, e antes bastava 'um caso de cada função'."""
    verde(repo)
    (repo / "tests" / "test_zz_red.py").write_text(
        "import pytest\nfrom poc.novo import g\n\n@pytest.mark.parametrize('n', [1, 2])\n"
        "def test_p(n):\n    assert g(n) == n\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "RED param")
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "novo.py").write_text(
        "import pytest\ndef g(n):\n    if n == 2:\n        pytest.exit('cedo', returncode=0)\n    return n\n",
        encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 2
    (repo / "poc" / "novo.py").write_text("def g(n):\n    return n\n", encoding="utf-8")
    assert gate_goal(repo, lancador, base) == 0


# ---- R6 ----

def test_git_e_procurado_fora_da_raiz_mesmo_com_git_falso(repo, lancador, monkeypatch):
    """Grok R5 N2: no Windows, um nome solto ('git') é procurado na pasta atual antes do PATH. O lançador e o gate
    resolvem o git por caminho ABSOLUTO no PATH, ignorando a raiz do projeto, mesmo se ela estiver no PATH."""
    import importlib.util
    falso = repo / ("git.exe" if os.name == "nt" else "git")
    shutil.copy2(sys.executable, falso)
    if os.name != "nt":
        falso.chmod(0o755)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PATH", str(repo) + os.pathsep + os.environ.get("PATH", ""))
    for arq in (lancador, repo / "scripts" / "gate.py"):
        spec = importlib.util.spec_from_file_location(f"m_{arq.stem}", arq)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        assert m.GIT, arq
        achado = Path(m.GIT).resolve()
        assert achado != falso.resolve() and repo.resolve() not in achado.parents, (arq, achado)


def test_gate_continua_funcionando_com_git_falso_na_raiz(repo, lancador):
    base = _git(repo, "rev-parse", "HEAD")
    falso = repo / ("git.exe" if os.name == "nt" else "git")
    shutil.copy2(sys.executable, falso)
    if os.name != "nt":
        falso.chmod(0o755)
    _git(repo, "add", "-A")  # o falso commitado em BASE: o gate não acusa "arquivo novo" por ele
    _git(repo, "commit", "-qm", "git falso no repo")
    base = _git(repo, "rev-parse", "HEAD")
    assert gate_goal(repo, lancador, base) == 1  # RED: o git verdadeiro rodou, o pytest rodou e falhou
    verde(repo)
    assert gate_goal(repo, lancador, base) == 0
