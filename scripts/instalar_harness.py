"""Instala o harness num projeto: copia o AGENTS.md e as skills dos modelos para os lugares que o Hermes lê.

Uso (na raiz do projeto, RODADO POR VOCÊ):
    python scripts/instalar_harness.py            # mostra o que vai fazer e pede confirmação
    python scripts/instalar_harness.py --sim      # faz sem perguntar
    python scripts/instalar_harness.py --check    # só confere se está instalado e igual aos modelos

Copia:
    templates/AGENTS.md.modelo        -> AGENTS.md
    templates/skills/<nome>/SKILL.md  -> .hermes/skills/<nome>/SKILL.md
Nunca sobrescreve arquivo diferente sem --forcar. Depois, libere as skills: `hermes skills trust .`
"""
from __future__ import annotations

import argparse
import filecmp
import shutil
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def plano(raiz: Path = RAIZ) -> list[tuple[Path, Path]]:
    pares = [(raiz / "templates" / "AGENTS.md.modelo", raiz / "AGENTS.md")]
    for skill in sorted((raiz / "templates" / "skills").glob("*/SKILL.md")):
        pares.append((skill, raiz / ".hermes" / "skills" / skill.parent.name / "SKILL.md"))
    return pares


def estado(origem: Path, destino: Path) -> str:
    if not destino.exists():
        return "falta"
    return "igual" if filecmp.cmp(origem, destino, shallow=False) else "diferente"


def main(argv: list[str] | None = None, raiz: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sim", action="store_true", help="não pede confirmação")
    ap.add_argument("--forcar", action="store_true", help="sobrescreve arquivos diferentes")
    ap.add_argument("--check", action="store_true", help="só confere")
    args = ap.parse_args(argv)
    raiz = raiz or RAIZ
    pares = plano(raiz)
    estados = [(o, d, estado(o, d)) for o, d in pares]
    for o, d, e in estados:
        print(f"  [{e:9}] {d.relative_to(raiz)}  <-  {o.relative_to(raiz)}")
    if args.check:
        return 0 if all(e == "igual" for _, _, e in estados) else 1
    bloqueados = [d for _, d, e in estados if e == "diferente" and not args.forcar]
    if bloqueados:
        print("\nArquivos diferentes dos modelos (não sobrescrevo sem --forcar):")
        for d in bloqueados:
            print("  ", d.relative_to(raiz))
        return 2
    if not args.sim and input("\nCopiar? [s/N] ").strip().lower() != "s":
        print("Nada foi feito.")
        return 1
    for o, d, e in estados:
        if e != "igual":
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(o, d)
    print("\nPronto. Agora libere as skills do projeto:  hermes skills trust .")
    return 0


if __name__ == "__main__":
    sys.exit(main())
