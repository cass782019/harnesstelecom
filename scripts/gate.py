"""Gate do harness: só o código da PoC pode mudar, e a suíte tem de passar.

Uso direto (CI e dia a dia):
    uv run --frozen python -P scripts/gate.py                 # compara com HEAD
Uso como gate do /goal (recomendado): rode o gate DA VERSÃO DO COMMIT-BASE, não a da pasta,
para que editar este arquivo não adiante:
    git show <BASE>:scripts/gate.py | uv run --frozen python -P - --base <BASE>
onde <BASE> é o commit do teste RED (git rev-parse HEAD logo depois de commitar o teste).

Vermelho se, em relação ao commit-base:
  * qualquer arquivo versionado FORA de poc/ e docs/ mudou (commitado ou não) — inclui tests/,
    este gate, pyproject.toml, uv.lock, experimentos/config.py e results/referencia/;
  * existe arquivo novo não ignorado fora de poc/ e docs/ (ex.: um pytest.py ou conftest.py na raiz);
  * o pytest falha.
`-P` impede que um arquivo da pasta atual se passe pelo módulo pytest; `-B` não usa nem grava .pyc
(um .pyc antigo com o mesmo tamanho e segundo pode mascarar a edição recém-feita).

O que ele NÃO impede: um agente com shell pode apagar o histórico, mexer no .git ou no
ambiente. O gate detecta mudanças; quem decide é você, lendo o diff.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PERMITIDOS = ("poc/", "docs/")


def git(raiz: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True)


def raiz_do_repo() -> Path:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("GATE VERMELHO: não estou dentro de um repositório git.")
    return Path(r.stdout.strip())


def fora_do_permitido(caminhos: list[str]) -> list[str]:
    return [c for c in caminhos if c and not c.startswith(PERMITIDOS)]


def problemas(raiz: Path, base: str) -> list[str]:
    if git(raiz, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
        return [f"commit-base inválido: {base}"]
    mudados = git(raiz, "diff", "--name-only", base, "--").stdout.splitlines()
    novos = git(raiz, "ls-files", "--others", "--exclude-standard").stdout.splitlines()
    return ([f"mudou desde {base[:12]}: {c}" for c in fora_do_permitido(mudados)]
            + [f"arquivo novo: {c}" for c in fora_do_permitido(novos)])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gate do harness")
    ap.add_argument("--base", default="HEAD", help="commit de referência (padrão: HEAD)")
    args = ap.parse_args(argv)
    raiz = raiz_do_repo()
    achados = problemas(raiz, args.base)
    if achados:
        print("GATE VERMELHO: fora de poc/ e docs/ nada pode mudar durante a tarefa.")
        for a in achados:
            print("  ", a)
        print("Se a mudança é sua e intencional: faça commit e use o novo commit como base.")
        print("Remover ou trocar o gate é decisão sua, não do agente.")
        return 2
    return subprocess.run([sys.executable, "-P", "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                          cwd=raiz).returncode


if __name__ == "__main__":
    sys.exit(main())
