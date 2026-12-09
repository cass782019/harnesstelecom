"""Instala o harness num projeto: copia o AGENTS.md e as skills dos modelos para os lugares que o Hermes lê.

Uso (na raiz do projeto, RODADO POR VOCÊ):
    python scripts/instalar_harness.py            # mostra o que vai fazer e pede confirmação
    python scripts/instalar_harness.py --sim      # faz sem perguntar
    python scripts/instalar_harness.py --check    # só confere se está instalado e igual aos modelos

Copia:
    templates/AGENTS.md.modelo        -> AGENTS.md
    templates/skills/<nome>/SKILL.md  -> .hermes/skills/<nome>/SKILL.md
    scripts/gate_base.py              -> ~/.harnesstelecom/gate_base-<sha256>.py   (FORA do projeto: o agente não
                                         o edita; o nome muda se o conteúdo mudar)
e imprime o comando exato do /goal. Nunca sobrescreve arquivo diferente sem --forcar.
Depois, libere as skills: `hermes skills trust .`
"""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PASTA_LANCADOR = Path.home() / ".harnesstelecom"


def lancador(raiz: Path = RAIZ, pasta: Path = PASTA_LANCADOR) -> tuple[Path, Path]:
    """(origem, destino) do lançador do gate; o destino leva o sha256 do conteúdo no nome."""
    origem = raiz / "scripts" / "gate_base.py"
    sha = hashlib.sha256(origem.read_bytes()).hexdigest()[:16]
    return origem, pasta / f"gate_base-{sha}.py"


def comando_goal(destino: Path) -> str | None:
    """Comando do /goal com caminho ABSOLUTO do uv: no Windows o cmd.exe acharia um uv.bat da pasta atual antes
    do PATH. Sem uv no PATH devolve None: não imprimimos um comando relativo como se fosse o endurecido."""
    uv = shutil.which("uv")
    if not uv:
        return None
    return f'/goal gate add "{Path(uv).resolve().as_posix()}" run --no-sync python -I "{destino.as_posix()}" <BASE>'


def plano(raiz: Path = RAIZ) -> list[tuple[Path, Path]]:
    pares = [(raiz / "templates" / "AGENTS.md.modelo", raiz / "AGENTS.md")]
    for skill in sorted((raiz / "templates" / "skills").glob("*/SKILL.md")):
        pares.append((skill, raiz / ".hermes" / "skills" / skill.parent.name / "SKILL.md"))
    return pares


def estado(origem: Path, destino: Path) -> str:
    if not destino.exists():
        return "falta"
    return "igual" if filecmp.cmp(origem, destino, shallow=False) else "diferente"


def main(argv: list[str] | None = None, raiz: Path | None = None, pasta_lancador: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sim", action="store_true", help="não pede confirmação")
    ap.add_argument("--forcar", action="store_true", help="sobrescreve arquivos diferentes")
    ap.add_argument("--check", action="store_true", help="só confere")
    args = ap.parse_args(argv)
    raiz = raiz or RAIZ
    pares = plano(raiz)
    if (raiz / "scripts" / "gate_base.py").exists():
        pares.append(lancador(raiz, pasta_lancador or PASTA_LANCADOR))
    estados = [(o, d, estado(o, d)) for o, d in pares]

    def nome(p: Path) -> str:
        return str(p.relative_to(raiz)) if p.is_relative_to(raiz) else str(p)
    for o, d, e in estados:
        print(f"  [{e:9}] {nome(d)}  <-  {nome(o)}")
    if args.check:
        return 0 if all(e == "igual" for _, _, e in estados) else 1
    bloqueados = [d for _, d, e in estados if e == "diferente" and not args.forcar]
    if bloqueados:
        print("\nArquivos diferentes dos modelos (não sobrescrevo sem --forcar):")
        for d in bloqueados:
            print("  ", nome(d))
        return 2
    if not args.sim and input("\nCopiar? [s/N] ").strip().lower() != "s":
        print("Nada foi feito.")
        return 1
    for o, d, e in estados:
        if e != "igual":
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(o, d)
    print("\nPronto. Agora libere as skills do projeto:  hermes skills trust .")
    if any(d.name.startswith("gate_base-") for _, d in pares):
        lanc = [d for _, d in pares if d.name.startswith("gate_base-")][0]
        cmd = comando_goal(lanc)
        if cmd is None:
            print("ATENÇÃO: não achei o `uv` no PATH. Instale o uv e rode este instalador de novo: o comando do\n"
                  "/goal precisa do caminho ABSOLUTO do uv, e não vou imprimir uma versão relativa.")
            return 3
        print("Comando do gate no /goal — COLE ESTA LINHA INTEIRA, só trocando <BASE> pelo hash completo do RED:")
        print("  " + cmd)
    return 0


if __name__ == "__main__":
    sys.exit(main())
