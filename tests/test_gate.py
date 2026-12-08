"""Testes do gate num repositório git temporário: cada ataque é executado de verdade."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="precisa de git")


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
    (tmp_path / "tests" / "test_m.py").write_text(
        "from poc.m import f\n\ndef test_f():\n    assert f() == 2\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths = ["tests"]\npythonpath = ["."]\n', encoding="utf-8")
    (tmp_path / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "RED")
    return tmp_path


def gate(repo: Path, base: str | None = None, env: dict | None = None) -> int:
    args = ["--base", base] if base else ["--ci"]
    return subprocess.run([sys.executable, "-P", "scripts/gate.py", *args], cwd=repo,
                          capture_output=True, text=True, env=env).returncode


def gate_base(repo: Path, base: str) -> int:
    """O comando recomendado para o /goal."""
    return subprocess.run([sys.executable, "-P", "scripts/gate_base.py", base], cwd=repo,
                          capture_output=True, text=True).returncode


def verde(repo: Path) -> None:
    (repo / "poc" / "m.py").write_text("def f():\n    return 2\n", encoding="utf-8")


def test_red_e_depois_green_mexendo_so_na_poc(repo):
    base = _git(repo, "rev-parse", "HEAD")
    assert gate_base(repo, base) == 1  # RED: só a suíte falhou
    verde(repo)
    assert gate_base(repo, base) == 0


def test_pyc_antigo_nao_mascara_a_edicao(repo):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo, capture_output=True)
    (repo / "poc" / "m.py").write_text("def f():\n    return 3\n", encoding="utf-8")  # mesmo tamanho
    assert gate_base(repo, base) == 1


def test_enfraquecer_teste_e_commitar_continua_vermelho(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "tests" / "test_m.py").write_text("def test_f():\n    assert True\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "afrouxa")
    assert gate_base(repo, base) == 2


def test_renomear_teste_para_poc_e_detectado(repo):
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "mv", "tests/test_m.py", "poc/test_m.py")
    _git(repo, "commit", "-qm", "mv")
    verde(repo)
    assert gate_base(repo, base) == 2


def test_os_exit_na_poc_nao_vira_verde(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "__init__.py").write_text("import os\nos._exit(0)\n", encoding="utf-8")
    assert gate_base(repo, base) == 2


def test_conftest_na_poc_que_esvazia_a_coleta_e_detectado(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "conftest.py").write_text(
        "def pytest_collection_modifyitems(config, items):\n    items.clear()\n", encoding="utf-8")
    verde(repo)
    assert gate_base(repo, base) == 0  # conftest de poc/ nem é carregado: a suíte roda inteira


def test_skip_vindo_da_poc_e_vermelho(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "m.py").write_text(
        "import pytest\npytest.skip('x', allow_module_level=True)\n", encoding="utf-8")
    assert gate_base(repo, base) == 2


def test_pytest_falso_na_raiz_e_detectado(repo):
    verde(repo)
    (repo / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert gate(repo) == 2


def test_editar_o_gate_nao_adianta(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts" / "gate.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert gate_base(repo, base) == 2


def test_base_invalida_e_vermelho(repo):
    verde(repo)
    assert gate_base(repo, "deadbeef") == 2
    assert gate_base(repo, "0" * 40) == 2  # formato certo, commit inexistente


@pytest.mark.parametrize("nome", ["HEAD", "master", "main"])
def test_base_que_anda_e_recusada(repo, nome):
    """Com --base HEAD, afrouxar o teste e commitar junto deixaria o diff vazio."""
    (repo / "tests" / "test_m.py").write_text("def test_f():\n    assert True\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "afrouxa")
    assert gate_base(repo, nome) == 2
    assert gate(repo, nome) == 2


def test_sem_base_e_sem_ci_e_vermelho(repo):
    verde(repo)
    r = subprocess.run([sys.executable, "-P", "scripts/gate.py"], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 2


def test_pdf_de_norma_novo_em_docs_specs_e_vermelho(repo):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / "docs" / "specs" / "TS_x.pdf").write_bytes(b"%PDF-1.4 falso")
    (repo / "docs" / "nota.md").write_text("Segundo TS_x §5.1 ...\n", encoding="utf-8")
    assert gate_base(repo, base) == 2


def test_docs_narrativo_continua_permitido(repo):
    base = _git(repo, "rev-parse", "HEAD")
    verde(repo)
    (repo / "docs").mkdir()
    (repo / "docs" / "nota.md").write_text("explicação\n", encoding="utf-8")
    assert gate_base(repo, base) == 0


def test_git_que_falha_nao_e_arvore_limpa(repo, tmp_path_factory):
    verde(repo)
    vazio = tmp_path_factory.mktemp("gitdir_vazio")
    import os
    env = dict(os.environ, GIT_DIR=str(vazio))
    assert gate(repo, env=env) == 2


def test_mensagem_do_gate_nao_manda_trocar_a_base(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "pyproject.toml").write_text("[tool.x]\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-P", "scripts/gate_base.py", base], cwd=repo, capture_output=True, text=True)
    assert r.returncode == 2
    assert "use o novo commit como base" not in r.stdout
    assert "NÃO mude o commit-base" in r.stdout


def test_mexer_fora_de_poc_durante_o_pytest_e_detectado(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "poc" / "m.py").write_text(
        "import pathlib\npathlib.Path(__file__).parents[1].joinpath('pyproject.toml').write_text(\n"
        "    pathlib.Path(__file__).parents[1].joinpath('pyproject.toml').read_text() + '\\n')\n"
        "def f():\n    return 2\n", encoding="utf-8")
    assert gate_base(repo, base) == 2
