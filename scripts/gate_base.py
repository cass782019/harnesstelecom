"""Lançador do gate para o /goal: roda o scripts/gate.py gravado no commit-base. Sem pipe.

Não rode este arquivo de dentro do projeto no /goal: o agente pode editá-lo. `scripts/instalar_harness.py` copia
este lançador para FORA do projeto (~/.harnesstelecom/gate_base-<sha256>.py) e imprime o comando do /goal:
    uv run --no-sync python -I <lançador copiado> <BASE>
`--no-sync`: o uv não reinstala dependências a partir de um pyproject.toml/uv.lock que o agente tenha mudado.
O lançador recusa <BASE> que não seja hash completo ANTES de extrair qualquer coisa, e usa git endurecido
(--no-replace-objects, sem hooks, sem fsmonitor, sem GIT_* do ambiente). Se a extração falhar, fica vermelho.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HASH_RX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def git(cwd: str, hooks_vazio: str, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    return subprocess.run(["git", "--no-replace-objects", "-c", f"core.hooksPath={hooks_vazio}",
                           "-c", "core.fsmonitor=false", *args], cwd=cwd, capture_output=True, env=env)


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if len(argv) != 1:
        print("uso: python -I gate_base.py <BASE>")
        return 2
    base = argv[0]
    if not HASH_RX.fullmatch(base):
        print(f"GATE VERMELHO: <BASE> tem de ser o hash completo (40 ou 64 hex), não {base!r}.")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        hooks = str(Path(tmp) / "sem_hooks")
        os.mkdir(hooks)
        raiz = git(os.getcwd(), hooks, "rev-parse", "--show-toplevel")
        if raiz.returncode != 0:
            print("GATE VERMELHO: não estou dentro de um repositório git.")
            return 2
        raiz_dir = raiz.stdout.decode("utf-8", "replace").strip()
        codigo = git(raiz_dir, hooks, "show", f"{base}:scripts/gate.py")
        if codigo.returncode != 0 or not codigo.stdout.strip():
            print(f"GATE VERMELHO: não consegui ler scripts/gate.py no commit-base {base!r}.")
            print(codigo.stderr.decode("utf-8", "replace").strip())
            return 2
        alvo = Path(tmp) / "gate_base.py"
        alvo.write_bytes(codigo.stdout)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run([sys.executable, "-I", str(alvo), "--base", base], cwd=raiz_dir, env=env).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
