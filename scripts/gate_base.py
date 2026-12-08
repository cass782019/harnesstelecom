"""Lançador do gate para o /goal: roda o scripts/gate.py gravado no commit-base. Sem pipe.

Não rode este arquivo de dentro do projeto no /goal: o agente pode editá-lo. `scripts/instalar_harness.py` copia
este lançador para FORA do projeto (~/.harnesstelecom/gate_base-<sha256>.py) e imprime o comando do /goal:
    uv run --no-sync python -I <lançador copiado> <BASE>
`--no-sync`: o uv não reinstala dependências a partir de um pyproject.toml/uv.lock que o agente tenha mudado.
Se a extração do gate.py de <BASE> falhar, fica vermelho.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if len(argv) != 1:
        print("uso: python -I gate_base.py <BASE>")
        return 2
    base = argv[0]
    raiz = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if raiz.returncode != 0:
        print("GATE VERMELHO: não estou dentro de um repositório git.")
        return 2
    codigo = subprocess.run(["git", "show", f"{base}:scripts/gate.py"], cwd=raiz.stdout.strip(),
                            capture_output=True)
    if codigo.returncode != 0 or not codigo.stdout.strip():
        print(f"GATE VERMELHO: não consegui ler scripts/gate.py no commit-base {base!r}.")
        print(codigo.stderr.decode("utf-8", "replace").strip())
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        alvo = Path(tmp) / "gate_base.py"
        alvo.write_bytes(codigo.stdout)
        return subprocess.run([sys.executable, "-I", str(alvo), "--base", base], cwd=raiz.stdout.strip(),
                              env=dict(__import__("os").environ, PYTHONIOENCODING="utf-8")).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
