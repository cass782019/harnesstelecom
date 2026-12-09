"""Gate do harness: só o código da PoC pode mudar, e cada teste de BASE tem de rodar e passar.

No /goal (use o lançador que `scripts/instalar_harness.py` copia para FORA do projeto e o comando que ele imprime):
    uv run --no-sync python -I <lançador fora do projeto> <BASE>
onde <BASE> é o hash COMPLETO do commit do teste RED. O lançador extrai este arquivo de <BASE> e o executa;
editar `scripts/gate.py` ou `scripts/gate_base.py` na árvore não muda o que o /goal roda.
Só na CI (compara com o checkout):
    uv run --frozen python -I scripts/gate.py --ci

Vermelho se, em relação ao commit-base:
  * qualquer arquivo versionado FORA de poc/ e docs/ — ou em docs/specs (qualquer caixa) — mudou, sumiu ou foi
    renomeado (commitado ou não); caminho não-ASCII não conta como permitido;
  * existe arquivo novo nesses lugares (ex.: pytest.py ou conftest.py na raiz, PDF de norma). Só os padrões do
    .gitignore da RAIZ gravado em <BASE> escondem arquivo novo: um .gitignore novo ou aninhado (docs/.gitignore),
    .git/info/exclude e core.excludesFile não escondem nada;
  * algum CASO de teste de BASE não aparece no relatório JUnit como aprovado. Os casos vêm de --collect-only num
    worktree de BASE; para arquivo que nem coletava em BASE (o RED importa algo que ainda não existe), cada função
    `test_*` do arquivo de BASE (lida por AST) tem de ter ao menos um caso aprovado. Falha, erro, skip, xfail,
    seleção por -k/PYTEST_ADDOPTS, pytest.exit no meio ou os._exit ficam vermelhos;
  * algo protegido mudou durante o pytest (o diff é conferido antes e depois; uma mudança feita e desfeita
    dentro do pytest não é vista);
  * o próprio git falhou, ou o inventário de BASE terminou de um jeito inesperado (falha do git não é árvore limpa).
O git roda com --no-replace-objects (um `git replace <BASE> <outro>` não troca a base), hooks desligados
(core.hooksPath vazio), core.fsmonitor=false e sem as variáveis GIT_* do ambiente.
O pytest roda com `python -I` (ignora PYTHONPATH e similares), sem variáveis PYTEST_*, sem plugins externos
(PYTEST_DISABLE_PLUGIN_AUTOLOAD), `-p no:cacheprovider`, `--rootdir`, `-c pyproject.toml` e `--confcutdir tests`
explícitos (conftest fora de tests/ não é carregado) e bytecode numa pasta temporária vazia.

O que ele NÃO impede: um agente com shell pode mexer no .git, no ambiente virtual ou forjar o relatório de dentro
do processo de teste. O gate fecha os caminhos triviais; quem decide é você, lendo o diff.
"""
from __future__ import annotations

import argparse
import ast
import atexit
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HASH_RX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
ERRO_COLETA_RX = re.compile(r"^ERROR (\S+?\.py)\b", re.MULTILINE)
PERMITIDOS = ("poc/", "docs/")
# Fonte de norma (PDF de 3GPP/O-RAN/ETSI) só vale se já existia no commit-base: o agente não a acrescenta.
PROTEGIDOS_DENTRO = ("docs/specs/",)
PROTECAO, VERMELHA = "protecao", "vermelha"
_HOOKS_VAZIO = tempfile.mkdtemp(prefix="gate_sem_hooks_")
atexit.register(shutil.rmtree, _HOOKS_VAZIO, True)
_ATRIBUTOS_VAZIO = os.path.join(_HOOKS_VAZIO, "atributos_vazio")
open(_ATRIBUTOS_VAZIO, "w").close()
# Ignorados (pelo .gitignore de BASE) que o gate tolera: ambiente, caches e saídas locais. Fora disso, um ignorado
# em pasta protegida, ou qualquer .py/.pth/.pyc solto, é vermelho (o Python importa .pyc sem fonte).
_IGNORADO_OK = (".venv/", ".pytest_cache/", "results/", "revisao/saidas/")


def git_absoluto() -> str | None:
    """Caminho ABSOLUTO do git, varrendo o PATH sem a pasta atual nem pastas dentro dela (no Windows um nome solto
    é procurado primeiro na pasta atual: um git.exe plantado na raiz rodaria no lugar do verdadeiro)."""
    aqui = Path.cwd().resolve()
    nomes = ("git.exe",) if os.name == "nt" else ("git",)
    for pasta in os.environ.get("PATH", "").split(os.pathsep):
        if not pasta or not os.path.isabs(pasta):
            continue
        p = Path(pasta).resolve()
        if p == aqui or aqui in p.parents:
            continue
        for nome in nomes:
            exe = p / nome
            if exe.is_file() and os.access(exe, os.X_OK):
                return str(exe)
    return None


GIT = git_absoluto()


def git(raiz: Path, *args: str) -> subprocess.CompletedProcess:
    """git endurecido: caminho absoluto; sem refs/replace, hooks, fsmonitor, core.attributesFile global e GIT_*."""
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    cmd = [GIT or "git-nao-encontrado", "--no-replace-objects", "-c", "core.quotePath=false",
           "-c", f"core.hooksPath={_HOOKS_VAZIO}",
           "-c", "core.fsmonitor=false", "-c", f"core.attributesFile={_ATRIBUTOS_VAZIO}", *args]
    try:
        return subprocess.run(cmd, cwd=raiz, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=env)
    except OSError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", f"git não executou: {exc}")


def raiz_do_repo() -> Path:
    for fluxo in (sys.stdout, sys.stderr):  # mensagens em português sem mojibake em console cp1252
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    r = git(Path.cwd(), "rev-parse", "--show-toplevel")
    if r.returncode != 0:
        print("GATE VERMELHO: git falhou ou não estou dentro de um repositório git.")
        sys.exit(2)
    return Path(r.stdout.strip())


def fora_do_permitido(caminhos: list[str]) -> list[str]:
    """Permitido só em poc/ e docs/ (caixa exata, ASCII); docs/specs em QUALQUER caixa é protegido (o Windows e o
    macOS não distinguem caixa, e o humano lê 'SPECS' como 'specs')."""
    fora = []
    for c in caminhos:
        if not c:
            continue
        cf = c.casefold()
        permitido = c.startswith(PERMITIDOS) and c.isascii()
        protegido = any(cf == p.rstrip("/") or cf.startswith(p) for p in PROTEGIDOS_DENTRO)
        if not permitido or protegido:
            fora.append(c)
    return fora


def problemas(raiz: Path, base: str) -> list[str]:
    if git(raiz, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
        return [f"commit-base inválido: {base}"]
    # --no-renames: um git mv tests/x -> poc/x aparece como 'tests/x' apagado, não só como 'poc/x' novo
    d = git(raiz, "diff", "--no-renames", "--name-only", "-z", base, "--")
    # Arquivo novo: só os padrões do .gitignore da raiz gravado em BASE valem. Um .gitignore novo/aninhado na
    # árvore, info/exclude e core.excludesFile não escondem nada.
    ign = git(raiz, "show", f"{base}:.gitignore")
    fd, padroes = tempfile.mkstemp(prefix="gate_ignore_", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(ign.stdout if ign.returncode == 0 else "")
        n = git(raiz, "ls-files", "--others", f"--exclude-from={padroes}", "-z")
        ig = git(raiz, "ls-files", "--others", "--ignored", f"--exclude-from={padroes}", "-z")
    finally:
        os.unlink(padroes)
    # skip-worktree (S) e assume-unchanged (letra minúscula) fazem o git ler o índice, não o disco: o diff e o
    # `git status` ficam limpos enquanto o pytest roda o arquivo alterado.
    v = git(raiz, "ls-files", "-v", "-z")
    if any(r.returncode != 0 for r in (d, n, ig, v)):  # falha do git não é árvore limpa
        erro = next(r.stderr for r in (d, n, ig, v) if r.returncode != 0)
        return [f"git falhou (diff={d.returncode}, ls-files={n.returncode}/{ig.returncode}/{v.returncode}): "
                f"{erro.strip()[:200]}"]
    marcados = [e[2:] for e in v.stdout.split("\0") if len(e) > 2 and (e[0] == "S" or e[0].islower())]
    return ([f"mudou desde {base[:12]}: {c}" for c in fora_do_permitido(d.stdout.split("\0"))]
            + [f"arquivo novo: {c}" for c in fora_do_permitido(n.stdout.split("\0"))]
            + [f"arquivo marcado skip-worktree/assume-unchanged (o git não olha o disco): {c}" for c in marcados]
            + [f"arquivo ignorado onde não pode (invisível ao diff e ao git status): {c}"
               for c in ignorados_proibidos(ig.stdout.split("\0"))]
            + [f"bytecode forjado (pyc por hash não conferido): {p}" for p in pyc_por_hash(raiz)])


def ignorados_proibidos(caminhos: list[str]) -> list[str]:
    """Ignorados que o gate não tolera: .py/.pth em qualquer lugar, .pyc fora de __pycache__ (importado SEM fonte),
    e qualquer coisa em tests/, scripts/, experimentos/, revisao/ (exceto saidas/) ou docs/specs/."""
    ruins = []
    for c in caminhos:
        if not c or c.startswith(_IGNORADO_OK[0]):
            continue
        partes = c.split("/")
        em_pycache = "__pycache__" in partes[:-1]
        ext = c.rsplit(".", 1)[-1].lower() if "." in partes[-1] else ""
        if ext in ("py", "pth") or (ext == "pyc" and not em_pycache):
            ruins.append(c)
        elif c.startswith(_IGNORADO_OK) or em_pycache:
            continue
        elif c.startswith(("tests/", "scripts/", "experimentos/", "revisao/")) or c.casefold().startswith("docs/specs"):
            ruins.append(c)
    return ruins


def pyc_por_hash(raiz: Path) -> list[str]:
    """.pyc UNCHECKED_HASH (PEP 552) nas pastas do projeto. Limite: um .pyc por data também é forjável (mtime e
    tamanho ficam no cabeçalho escrito por quem o gerou); o __pycache__ do projeto NÃO é confiável. O pytest do gate
    e a validação não o leem (pycache_prefix em pasta temporária); um `pytest` manual lê. .pyc SEM fonte, que o
    Python importa mesmo com pycache_prefix, é acusado por ignorados_proibidos/arquivo novo."""
    achados = []
    for pasta in ("poc", "experimentos", "scripts", "revisao", "tests"):
        for pyc in (raiz / pasta).rglob("*.pyc"):
            try:
                with open(pyc, "rb") as fh:
                    cab = fh.read(8)
            except OSError:
                continue
            # PEP 552: bit 0 = pyc por hash, bit 1 = conferir o hash. Este scanner só pega o UNCHECKED (=1), que nem
            # finge conferir. NÃO é prova: por data (0) ou CHECKED (3) também são forjáveis (o cabeçalho é escrito
            # por quem escreve o corpo). A defesa real é não ler o __pycache__ do projeto (pycache_prefix).
            if len(cab) == 8 and int.from_bytes(cab[4:8], "little") & 0b11 == 0b01:
                achados.append(pyc.relative_to(raiz).as_posix())
    return achados


def env_limpo() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTEST_")}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


def args_pytest(raiz: Path, pycache: Path) -> list[str]:
    # Sem "-o addopts=" aqui, de propósito: se o pyproject tiver -k/-m/--deselect em addopts, a execução perde
    # casos que o inventário (que zera addopts) exige, e o gate fica VERMELHO — o lado seguro.
    return [sys.executable, "-I", "-X", f"pycache_prefix={pycache}", "-m", "pytest", "tests",
            "-p", "no:cacheprovider", "--rootdir", str(raiz), "-c", str(raiz / "pyproject.toml"),
            "--confcutdir", str(raiz / "tests")]


def coletar_red(raiz: Path, arquivos: list[str], tmp: Path) -> tuple[list[str], str | None]:
    """Node ids dos arquivos RED na árvore ATUAL (tests/ está protegido, então o arquivo é o de BASE; o que muda é
    que agora ele coleta). Cada caso de cada parametrize passa a ser exigido: um pytest.exit no 2º caso não some.

    Erro de coleta aqui não é proteção: o RED ainda não coleta, e a execução principal mostra a suíte vermelha.
    """
    if not arquivos:
        return [], None
    cmd = [a if a != "tests" else None for a in args_pytest(raiz, tmp / "pyc_red")]
    i = cmd.index(None)
    cmd = [*cmd[:i], *arquivos, *cmd[i + 1:], "--collect-only", "-q", "-o", "addopts=",
           "--continue-on-collection-errors"]
    try:
        p = subprocess.run(cmd, cwd=raiz, env=env_limpo(), capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=900)
    except subprocess.TimeoutExpired:
        return [], "coleta dos testes RED estourou o tempo"
    ids = [ln.strip() for ln in p.stdout.splitlines() if "::" in ln and not ln.startswith(("ERROR", "FAILED"))]
    if p.returncode not in (0, 1):
        return [], f"coleta dos testes RED terminou de forma inesperada (pytest saiu {p.returncode})"
    return [i for i in ids if i.split("::")[0] in arquivos], None


def inventario_da_base(raiz: Path, base: str, tmp: Path) -> tuple[list[str], set[str], str | None]:
    """(node ids coletados em BASE, arquivos que nem coletavam em BASE, erro). Roda num worktree de BASE.

    Só aceita a coleta inteira (pytest sai 0) ou erros de coleta em arquivos identificados (sai 1). Erro interno,
    interrupção ou uso errado (2, 3, 4) e "nenhum teste" (5) são vermelhos, mesmo que o stdout traga ids.
    """
    wt = tmp / "base"
    r = git(raiz, "worktree", "add", "--detach", "--quiet", str(wt), base)
    if r.returncode != 0:
        return [], set(), f"git worktree falhou: {r.stderr.strip()[:200]}"
    try:
        p = subprocess.run([*args_pytest(wt, tmp / "pyc_base"), "--collect-only", "-q", "-o", "addopts=",
                            "--continue-on-collection-errors"], cwd=wt, env=env_limpo(), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=900)
    except subprocess.TimeoutExpired:
        return [], set(), "inventário de BASE estourou o tempo"
    finally:
        git(raiz, "worktree", "remove", "--force", str(wt))
        git(raiz, "worktree", "prune")
    ids = [ln.strip() for ln in p.stdout.splitlines() if "::" in ln and not ln.startswith(("ERROR", "FAILED"))]
    sem_coleta = set(ERRO_COLETA_RX.findall(p.stdout))
    if not (p.returncode == 0 and not sem_coleta) and not (p.returncode == 1 and sem_coleta):
        return [], set(), f"inventário de BASE terminou de forma inesperada (pytest saiu {p.returncode})"
    if not ids and not sem_coleta:
        return [], set(), "BASE não tem nenhum teste"
    return ids, sem_coleta, None


def funcoes_de_teste(fonte: str, arquivo: str) -> set[tuple[str, str]]:
    """(classname do JUnit, nome da função) de cada `test_*` do arquivo, lido por AST (sem executar nada).

    Só aceita as formas que dá para inventariar sem executar: `def test_*` no nível do módulo e métodos `test_*`
    definidos direto no corpo de `class Test*` SEM herança. Qualquer outra forma que possa gerar teste coletável
    (def dentro de if/try/with, classe Test* com base, atribuição `test_* = ...`, import de nome test_*) levanta
    ValueError — o gate fica vermelho em vez de exigir menos do que o pytest coletaria. Inventário vazio idem.
    """
    modulo = arquivo[:-3].replace("/", ".")
    exigidas = set()
    arvore = ast.parse(fonte)

    def eh_teste(nome: str) -> bool:
        return nome.startswith("test")

    for no in arvore.body:
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if eh_teste(no.name):
                exigidas.add((modulo, no.name))
        elif isinstance(no, ast.ClassDef):
            if not no.name.startswith("Test"):
                continue
            if no.bases or no.keywords:
                raise ValueError(f"classe {no.name} herda de outra: casos herdados não são inventariáveis por AST")
            for f in no.body:
                if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and eh_teste(f.name):
                    exigidas.add((f"{modulo}.{no.name}", f.name))
                elif not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) and _define_teste(f):
                    raise ValueError(f"forma de teste não suportada dentro de {no.name} (linha {f.lineno})")
        elif _define_teste(no):
            raise ValueError(f"forma de teste não suportada no nível do módulo (linha {no.lineno}); "
                             "use def test_* direto no módulo ou numa class Test* sem herança")
    if not exigidas:
        raise ValueError("nenhuma função test_* inventariável")
    return exigidas


def _define_teste(no: ast.AST) -> bool:
    """O nó (não-def) cria, em qualquer profundidade, um nome test_*/Test*: def/class aninhada, atribuição ou import."""
    for sub in ast.walk(no):
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
            return True
        if isinstance(sub, ast.ClassDef) and sub.name.startswith("Test"):
            return True
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Store) and sub.id.lower().startswith("test"):
            return True
        if isinstance(sub, ast.alias) and (sub.asname or sub.name).split(".")[-1].lower().startswith("test"):
            return True
    return False


def chave_junit(node_id: str) -> tuple[str, str]:
    """'tests/test_a.py::Classe::test_x[1]' -> ('tests.test_a.Classe', 'test_x[1]'), como o JUnit do pytest."""
    partes = node_id.split("::")
    modulo = partes[0][:-3].replace("/", ".")
    return ".".join([modulo, *partes[1:-1]]), partes[-1]


def ler_junit(xml_path: Path) -> tuple[dict[tuple[str, str], str], set[str]]:
    """(situação de cada caso: 'passou'/'pulado'/'reprovado', o pior se repetido; módulos com erro de coleta).

    Erro de coleta aparece no JUnit como testcase com classname vazio e name = módulo ('tests.test_c').
    """
    ordem = {"passou": 0, "pulado": 1, "reprovado": 2}
    casos: dict[tuple[str, str], str] = {}
    erro_coleta: set[str] = set()
    for c in ET.parse(xml_path).getroot().iter("testcase"):
        tags = {filho.tag for filho in c}
        if not c.get("classname") and tags & {"error", "failure"}:
            erro_coleta.add(c.get("name", ""))
            continue
        st = "reprovado" if tags & {"failure", "error"} else "pulado" if "skipped" in tags else "passou"
        k = (c.get("classname", ""), c.get("name", ""))
        if ordem[st] >= ordem[casos.get(k, "passou")]:
            casos[k] = st
    return casos, erro_coleta


def conferir_casos(casos: dict, erro_coleta: set[str], ids_base: list[str],
                   exigidas_red: dict[str, set[tuple[str, str]]]) -> list[tuple[str, str]]:
    """Erro de coleta num arquivo de teste é suíte vermelha (o RED ainda importa algo que não existe)."""
    achados = [(VERMELHA, f"erro de coleta em {m.replace('.', '/')}.py") for m in sorted(erro_coleta)]

    def modulo(arq: str) -> str:
        return arq[:-3].replace("/", ".")
    for nid in ids_base:
        if modulo(nid.split("::")[0]) in erro_coleta:
            continue
        st = casos.get(chave_junit(nid))
        if st is None:
            achados.append((PROTECAO, f"caso de BASE não rodou: {nid}"))
        elif st == "pulado":
            achados.append((PROTECAO, f"caso de BASE pulado (o gate não aceita skip nem xfail): {nid}"))
        elif st == "reprovado":
            achados.append((VERMELHA, f"caso reprovado: {nid}"))
    for arq, exigidas in sorted(exigidas_red.items()):
        if modulo(arq) in erro_coleta:
            continue
        for cls, nome in sorted(exigidas):
            dela = [v for (c, n), v in casos.items() if c == cls and (n == nome or n.startswith(nome + "["))]
            rotulo = f"{arq}::{cls.rsplit('.', 1)[-1] + '::' if cls != modulo(arq) else ''}{nome}"
            if not dela:
                achados.append((PROTECAO, f"caso do teste RED não rodou: {rotulo}"))
            elif "reprovado" in dela:
                achados.append((VERMELHA, f"caso reprovado: {rotulo}"))
            elif "pulado" in dela:
                achados.append((PROTECAO, f"caso do teste RED pulado: {rotulo}"))
    return achados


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
    achados = [(PROTECAO, a) for a in problemas(raiz, base)]
    if not achados:
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            ids_base, sem_coleta, erro = inventario_da_base(raiz, base, tmp)
            exigidas_red: dict[str, set[tuple[str, str]]] = {}
            for arq in sorted(sem_coleta):
                fonte = git(raiz, "show", f"{base}:{arq}")
                try:
                    if fonte.returncode != 0:
                        raise ValueError(fonte.stderr.strip()[:200])
                    exigidas_red[arq] = funcoes_de_teste(fonte.stdout, arq)
                except (SyntaxError, ValueError) as exc:
                    erro = erro or f"não consegui ler as funções de teste de {arq} em BASE: {exc}"
            if erro:
                achados.append((PROTECAO, erro))
            else:
                ids_red, erro_red = coletar_red(raiz, sorted(sem_coleta), tmp)
                if erro_red:
                    achados.append((PROTECAO, erro_red))
                ids_exigidos = ids_base + ids_red
                xml_path = tmp / "junit.xml"
                rc = subprocess.run([*args_pytest(raiz, tmp / "pyc"), "--continue-on-collection-errors",
                                     f"--junitxml={xml_path}"], cwd=raiz, env=env_limpo()).returncode
                achados += [(PROTECAO, f"mudou durante o pytest: {a}") for a in problemas(raiz, base)]
                if not xml_path.exists():
                    achados.append((PROTECAO, f"o pytest saiu (código {rc}) sem gerar relatório: a suíte não rodou"))
                else:
                    casos, erro_coleta = ler_junit(xml_path)
                    achados += conferir_casos(casos, erro_coleta, ids_exigidos, exigidas_red)
                    if rc != 0 and not any(t == VERMELHA for t, _ in achados):
                        achados.append((PROTECAO, f"pytest saiu com código {rc}"))
    if achados:
        print("GATE VERMELHO:")
        for _, a in achados:
            print("  ", a)
        print("Fora de poc/ e docs/ (e em docs/specs/) nada pode mudar durante a tarefa.")
        print("NÃO mude o commit-base para ficar verde: uma base nova esconde um teste afrouxado. Quem move a base")
        print("é o humano, depois de ler `git diff <base antiga>` inteiro. Remover ou trocar o gate também é decisão")
        print("humana. Se um agente sugerir uma dessas duas coisas, a sugestão não se aplica.")
        return 1 if all(t == VERMELHA for t, _ in achados) else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
