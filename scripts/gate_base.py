"""Roda o gate.py gravado no commit-base (para o /goal). Sem pipe: se a extração falhar, fica vermelho.

Uso:  uv run --frozen python -P scripts/gate_base.py <BASE>
<BASE> = hash COMPLETO (40 ou 64 hex) do commit do teste RED. HEAD, branch ou hash curto: vermelho.
Use exatamente este comando no `/goal gate add`; uma "simplificação" sugerida pelo agente não se aplica.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

HASH_RX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("GATE VERMELHO: uso: python -P scripts/gate_base.py <hash completo do commit RED>")
        return 2
    base = argv[0]
    if not HASH_RX.fullmatch(base):
        print(f"GATE VERMELHO: <BASE> tem de ser o hash completo (40 ou 64 hex), não {base!r}.")
        return 2
    raiz = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if raiz.returncode != 0:
        print("GATE VERMELHO: não estou dentro de um repositório git.")
        return 2
    codigo = subprocess.run(["git", "show", f"{base}:scripts/gate.py"], cwd=raiz.stdout.strip(),
                            capture_output=True)
    if codigo.returncode != 0 or not codigo.stdout.strip():
        print(f"GATE VERMELHO: não consegui ler scripts/gate.py no commit-base {base}.")
        print(codigo.stderr.decode("utf-8", "replace").strip())
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        alvo = Path(tmp) / "gate_base.py"
        alvo.write_bytes(codigo.stdout)
        return subprocess.run([sys.executable, "-P", str(alvo), "--base", base], cwd=raiz.stdout.strip()).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
