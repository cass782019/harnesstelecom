"""Gate do harness: só o código da PoC pode mudar, e a suíte de BASE tem de rodar inteira e passar.

No /goal (roda a versão do gate gravada no commit-base; editar este arquivo não adianta):
    uv run --frozen python -P scripts/gate_base.py <BASE>
onde <BASE> é o hash COMPLETO do commit do teste RED (git rev-parse HEAD logo depois de commitar o teste).
Só na CI (compara com o checkout):
    uv run --frozen python -P scripts/gate.py --ci

Vermelho se, em relação ao commit-base:
  * qualquer arquivo versionado FORA de poc/ e docs/ — ou dentro de docs/specs/ — mudou, sumiu ou foi
    renomeado (commitado ou não);
  * existe arquivo novo não ignorado nesses lugares (ex.: um pytest.py ou conftest.py na raiz, um PDF de norma);
  * a suíte de tests/ não rodou inteira: todo teste presente em BASE tem de aparecer no relatório JUnit,
    sem falha, erro ou skip — um os._exit(0) ou um conftest que esvazia a coleta fica vermelho;
  * algo protegido mudou DURANTE o pytest (o diff é conferido antes e depois);
  * o próprio git falhou (falha do git não é árvore limpa).
O pytest roda com `-P` (um pytest.py da pasta não se passa pelo módulo), `-p no:cacheprovider`, `--rootdir`
e `-c pyproject.toml` explícitos (conftest de poc/ não é carregado) e bytecode numa pasta temporária vazia
(um .pyc antigo não mascara a edição recém-feita).

O que ele NÃO impede: um agente com shell pode mexer no .git, no ambiente ou forjar o relatório de dentro do
processo de teste. O gate fecha os caminhos triviais; quem decide é você, lendo o diff.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HASH_RX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

PERMITIDOS = ("poc/", "docs/")
# Fonte de norma (PDF de 3GPP/O-RAN/ETSI) só vale se já existia no commit-base: o agente não a acrescenta.
PROTEGIDOS_DENTRO = ("docs/specs/",)


def git(raiz: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=raiz, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def raiz_do_repo() -> Path:
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode != 0:
        print("GATE VERMELHO: git falhou ou não estou dentro de um repositório git.")
        sys.exit(2)
    return Path(r.stdout.strip())


def fora_do_permitido(caminhos: list[str]) -> list[str]:
    return [c for c in caminhos
            if c and (not c.startswith(PERMITIDOS) or c.startswith(PROTEGIDOS_DENTRO))]


def problemas(raiz: Path, base: str) -> list[str]:
    if git(raiz, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
        return [f"commit-base inválido: {base}"]
    # --no-renames: um git mv tests/x -> poc/x aparece como 'tests/x' apagado, não só como 'poc/x' novo
    d = git(raiz, "diff", "--no-renames", "--name-only", "-z", base, "--")
    n = git(raiz, "ls-files", "--others", "--exclude-standard", "-z")
    if d.returncode != 0 or n.returncode != 0:  # falha do git não é árvore limpa
        return [f"git falhou (diff={d.returncode}, ls-files={n.returncode}): {(d.stderr or n.stderr).strip()[:200]}"]
    return ([f"mudou desde {base[:12]}: {c}" for c in fora_do_permitido(d.stdout.split("\0"))]
            + [f"arquivo novo: {c}" for c in fora_do_permitido(n.stdout.split("\0"))])


def testes_da_base(raiz: Path, base: str) -> list[str]:
    """Arquivos de teste que existiam em BASE (não podem sumir da execução)."""
    r = git(raiz, "ls-tree", "-r", "--name-only", "-z", base, "--", "tests")
    return sorted(p for p in r.stdout.split("\0") if p.endswith(".py") and Path(p).name.startswith("test_"))


def rodar_pytest(raiz: Path, xml_path: Path, pycache: Path) -> int:
    cmd = [sys.executable, "-P", "-X", f"pycache_prefix={pycache}", "-m", "pytest", "tests", "-q",
           "-p", "no:cacheprovider", "--rootdir", str(raiz), "-c", str(raiz / "pyproject.toml"),
           f"--junitxml={xml_path}"]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="")
    return subprocess.run(cmd, cwd=raiz, env=env).returncode


def ler_junit(xml_path: Path, esperados: list[str]) -> tuple[dict, set[str]]:
    """Totais e quais arquivos de teste esperados de fato rodaram.

    O classname do JUnit é o caminho em pontos ('tests.test_a' ou 'tests.test_a.Classe'); um arquivo
    esperado 'tests/test_a.py' rodou se algum classname for 'tests.test_a' ou começar com 'tests.test_a.'.
    """
    raiz_xml = ET.parse(xml_path).getroot()
    suites = [raiz_xml] if raiz_xml.tag == "testsuite" else list(raiz_xml.iter("testsuite"))
    tot = {k: sum(int(s.get(k, 0)) for s in suites) for k in ("tests", "failures", "errors", "skipped")}
    classes = {c.get("classname", "") for c in raiz_xml.iter("testcase")}
    rodaram = set()
    for arq in esperados:
        mod = arq[:-3].replace("/", ".")
        if any(c == mod or c.startswith(mod + ".") for c in classes):
            rodaram.add(arq)
    return tot, rodaram


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gate do harness")
    ap.add_argument("--base", help="hash COMPLETO do commit do teste RED (40 ou 64 hex); nome de branch ou HEAD "
                                   "não são aceitos")
    ap.add_argument("--ci", action="store_true", help="só para a CI: compara com o HEAD do checkout")
    args = ap.parse_args(argv)
    raiz = raiz_do_repo()
    if args.ci == bool(args.base):
        print("GATE VERMELHO: use --base <hash completo do commit RED> (no /goal) ou --ci (só na CI).")
        return 2
    if args.ci:
        base = git(raiz, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").stdout.strip()
        if not HASH_RX.fullmatch(base):
            print("GATE VERMELHO: não consegui ler o HEAD do checkout.")
            return 2
    else:
        if not HASH_RX.fullmatch(args.base):
            print(f"GATE VERMELHO: --base tem de ser o hash completo (40 ou 64 hex), não {args.base!r}. "
                  "Um nome que anda (HEAD, branch) deixaria um teste afrouxado e commitado virar a nova base.")
            return 2
        base = args.base
    achados = problemas(raiz, base)
    if not achados:
        esperados = testes_da_base(raiz, base)
        with tempfile.TemporaryDirectory() as tmp:
            xml_path, pycache = Path(tmp) / "junit.xml", Path(tmp) / "pyc"
            rc = rodar_pytest(raiz, xml_path, pycache)
            achados += [f"mudou durante o pytest: {a}" for a in problemas(raiz, base)]
            if not xml_path.exists():
                achados.append(f"o pytest saiu (código {rc}) sem gerar relatório: a suíte não rodou")
            else:
                tot, rodaram = ler_junit(xml_path, esperados)
                faltam = [t for t in esperados if t not in rodaram]
                if faltam:
                    achados += [f"teste de BASE não rodou: {t}" for t in faltam]
                if tot["tests"] == 0:
                    achados.append("nenhum teste rodou")
                if tot["failures"] or tot["errors"]:
                    achados.append(f"suíte vermelha: {tot['failures']} falha(s), {tot['errors']} erro(s)")
                if tot["skipped"]:
                    achados.append(f"{tot['skipped']} teste(s) pulado(s): o gate não aceita skip")
                if rc != 0 and not (tot["failures"] or tot["errors"]):
                    achados.append(f"pytest saiu com código {rc}")
    if achados:
        print("GATE VERMELHO:")
        for a in achados:
            print("  ", a)
        print("Fora de poc/ e docs/ (e em docs/specs/) nada pode mudar durante a tarefa.")
        print("NÃO mude o commit-base para ficar verde: uma base nova esconde um teste afrouxado. Quem move a base")
        print("é o humano, depois de ler `git diff <base antiga>` inteiro. Remover ou trocar o gate também é decisão")
        print("humana. Se um agente sugerir uma dessas duas coisas, a sugestão não se aplica.")
        return 2 if any(not a.startswith("suíte vermelha") for a in achados) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
