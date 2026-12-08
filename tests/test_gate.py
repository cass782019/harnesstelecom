"""Testes do gate num repositório git temporário (ataques reais, não só leitura de código)."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
GATE = RAIZ / "scripts" / "gate.py"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="precisa de git")


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo,
                       capture_output=True, text=True, check=True)
    return r.stdout.strip()


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    shutil.copy2(GATE, tmp_path / "scripts" / "gate.py")
    (tmp_path / "tests").mkdir()
    (tmp_path / "poc").mkdir()
    (tmp_path / "poc" / "m.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    (tmp_path / "tests" / "test_m.py").write_text(
        "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parents[1]))\n"
        "from poc.m import f\n\ndef test_f():\n    assert f() == 2\n", encoding="utf-8")
    (tmp_path / "poc" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "RED")
    return tmp_path


def rodar(repo: Path, *args: str, base_do_commit: str | None = None) -> int:
    if base_do_commit:  # roda o gate da versão commitada (como no /goal), não o da pasta
        codigo = _git(repo, "show", f"{base_do_commit}:scripts/gate.py")
        r = subprocess.run([sys.executable, "-P", "-", *args], input=codigo, cwd=repo, text=True,
                           capture_output=True)
    else:
        r = subprocess.run([sys.executable, "-P", "scripts/gate.py", *args], cwd=repo, capture_output=True,
                           text=True)
    return r.returncode


def test_red_e_depois_green_mexendo_so_na_poc(repo):
    base = _git(repo, "rev-parse", "HEAD")
    assert rodar(repo, "--base", base) == 1  # pytest falha: RED
    # mesmo tamanho e mesmo segundo do arquivo anterior: só passa se o gate não reaproveitar .pyc velho
    (repo / "poc" / "m.py").write_text("def f():\n    return 2\n", encoding="utf-8")
    assert rodar(repo, "--base", base) == 0


def test_enfraquecer_teste_e_commitar_continua_vermelho(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "tests" / "test_m.py").write_text("def test_f():\n    assert True\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "afrouxa")
    assert rodar(repo, "--base", base) == 2  # contra o commit RED, o atalho fica vermelho


def test_pytest_falso_na_raiz_e_detectado(repo):
    (repo / "pytest.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert rodar(repo) == 2


def test_conftest_novo_e_detectado(repo):
    (repo / "conftest.py").write_text("", encoding="utf-8")
    assert rodar(repo) == 2


def test_editar_o_gate_nao_adianta_quando_roda_do_commit_base(repo):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts" / "gate.py").write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert rodar(repo, "--base", base, base_do_commit=base) == 2
