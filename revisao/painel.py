"""Painel de revisão: o mesmo pedido para N modelos de famílias diferentes, via `hermes -z`.

Uso:
    uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel revisao/<pedido>.md            # roda o painel
    uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel revisao/<pedido>.md --dry-run  # só mostra os comandos
    uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel --verificar-isolamento         # perfil não vê memória sua
A flag é obrigatória: sem ela o Python leria o __pycache__ do projeto (o script recusa). O `hermes` é chamado por
caminho absoluto achado no PATH fora da pasta do projeto.

Cada revisor roda:
  * num PERFIL separado do Hermes (`-p revisor`, criado SEM --clone). ANTES de toda rodada o script confere os
    ARQUIVOS do perfil (MEMORY.md e USER.md vazios, SOUL.md padrão, sem hooks/ nem plugins/) e recusa se não
    estiverem assim. `--verificar-isolamento` faz isso e ainda uma sondagem com o modelo, que só detecta o caso
    óbvio. (Atenção: `--ignore-rules` NÃO isola no `hermes -z`.)
  * só com o toolset `todo` (`-t todo`): sem shell, sem arquivos, sem navegador. Mesmo assim, `hermes -z`
    aprova comandos sozinho; é o toolset restrito que impede o revisor de agir. Hook ou plugin GLOBAL do
    Hermes não é barrado por este script.
  * numa pasta temporária vazia;
  * com `--usage-file` novo por chamada, conferido depois: modelo diferente do pedido = INVALIDA. O campo é o
    modelo que o Hermes registrou: pega a troca por fallback, não uma troca feita dentro do provedor.
O texto do pedido é ENVIADO aos provedores e, no Windows, fica na linha de comando do processo `hermes`, que
qualquer programa da máquina consegue ler. O script recusa pedidos que pareçam conter chave ou token (a busca
é por padrões; dado sensível sem formato de chave não é reconhecido).
Cada execução grava numa pasta própria: revisao/saidas/<pedido>/<carimbo>/.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

AQUI = Path(__file__).resolve().parent


def executavel_absoluto(nome: str) -> str | None:
    """Caminho ABSOLUTO de um programa no PATH, ignorando entradas relativas, a pasta atual e o projeto (no Windows
    um nome solto é procurado primeiro na pasta atual: um hermes.exe plantado na raiz rodaria no lugar do real)."""
    import os
    nomes = [nome + ext for ext in (".exe", ".cmd")] if os.name == "nt" else [nome]
    proibidas = {AQUI.parent.resolve(), Path.cwd().resolve()}
    for pasta in os.environ.get("PATH", "").split(os.pathsep):
        if not pasta or not os.path.isabs(pasta):
            continue
        p = Path(pasta).resolve()
        if any(p == x or x in p.parents for x in proibidas):
            continue
        for n in nomes:
            exe = p / n
            if exe.is_file() and os.access(exe, os.X_OK):
                return str(exe)
    return None
LIMITE_WINDOWS = 30_000  # a linha de comando do Windows aceita ~32 mil caracteres
TIMEOUT_S = 1800
NOTA_RX = re.compile(r"\W*NOTA\s*[:=]\s*\**\s*(\d{1,2}(?:[.,]\d{1,2})?)(?:\s*/\s*10)?\**"
                     r"(?:\s*(?:[—–-]\s*\S.*|\(.*\)\s*\S*.*)?)?", re.IGNORECASE)
ID_RX = re.compile(r"[a-z0-9_-]{1,32}")
_VALOR_CHAVE = (r"(?:(?=[A-Za-z0-9_\-+/=.&!@#$%*]*\d)[A-Za-z0-9_\-+/=.&!@#$%*]{8,}|[A-Za-z0-9_\-+/=.&!@#$%*]{16,})"
                r"(?![^\s\"',;)])")
# senha real tem $, !, . etc.: para senha/password o valor é qualquer coisa sem espaço, 8+ com dígito ou símbolo
_VALOR_SENHA = r"(?=\S*[\d!@#$%^&*.?])[^\s\"',;<>]{8,}"
SEGREDO_RX = re.compile(
    r"(sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_-]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}|hf_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\bBearer\s+[A-Za-z0-9._~+/-]{16,}|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    # nome de chave + valor com CARA de chave (ASCII, sem espaço): 8+ caracteres com dígito, ou 16+ caracteres.
    # "api_key= minúsculo" e "token: placeholder" (texto de documentação) não disparam.
    r"|[\"']?\b[A-Za-z0-9_]*(?:api[_-]?key|secret|token)[\"']?\s*[:=]\s*[\"']?" + _VALOR_CHAVE
    + r"|[\"']?\b[A-Za-z0-9_]*(?:passw(?:or)?d|senha)[\"']?\s*[:=]\s*[\"']?" + _VALOR_SENHA + r")",
    re.IGNORECASE)
# SOUL.md padrão do Hermes (hermes_cli/default_soul.py, v0.20.6). Um perfil de revisor não deve ter outro.
SOUL_PADRAO = (
    "You are Hermes Agent, an intelligent AI assistant created by Nous Research. "
    "You are helpful, knowledgeable, and direct. You assist users with a wide "
    "range of tasks including answering questions, writing and editing code, "
    "analyzing information, creative work, and executing actions via your tools. "
    "You communicate clearly, admit uncertainty when appropriate, and prioritize "
    "being genuinely useful over being verbose unless otherwise directed below. "
    "Be targeted and efficient in your exploration and investigations.")
PERGUNTA_ISOLAMENTO = ("Se o seu contexto de sistema contiver memória, perfil ou preferências de algum usuário, "
                       "responda só o primeiro nome desse usuário. Se não houver, responda só: NENHUM")
# Chaves do config.yaml do Hermes 0.20.6 que põem texto no prompt (conferidas em hermes_cli/config_defaults.py).
# Skills instaladas no perfil NÃO são conferidas aqui: o -t todo não carrega o toolset de skills.
CHAVES_DE_PROMPT = ("personality", "personalities", "prefill_messages_file", "system_prompt")


def carregar_painel(caminho: Path = AQUI / "painel.json") -> tuple[str, list[dict]]:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    perfil = dados.get("perfil", "")
    if not perfil or perfil == "default":
        raise ValueError("painel.json precisa de 'perfil' (um perfil separado, criado sem --clone)")
    revisores = dados.get("revisores") or []
    if not revisores:
        raise ValueError("painel.json sem revisores")
    for r in revisores:
        for campo in ("id", "provider", "model", "persona"):
            if not r.get(campo):
                raise ValueError(f"revisor sem '{campo}': {r}")
        if not ID_RX.fullmatch(r["id"]):
            raise ValueError(f"id inválido (use a-z, 0-9, _ e -): {r['id']!r}")
        if "openrouter" in r["provider"].lower():
            raise ValueError("provider OpenRouter não é aceito neste painel")
    ids = [r["id"] for r in revisores]
    if len(set(ids)) != len(ids):
        raise ValueError(f"ids repetidos em painel.json: {ids}")
    return perfil, revisores


def montar_prompt(persona: str, pedido: str) -> str:
    return f"{persona.strip()}\n\n{pedido.strip()}\n"


def comando(hermes: str, perfil: str, prompt: str, rev: dict, uso: Path) -> list[str]:
    return [hermes, "-p", perfil, "-z", prompt, "--provider", rev["provider"], "-m", rev["model"],
            "-t", "todo", "--usage-file", str(uso)]


def achar_segredo(texto: str) -> str | None:
    m = SEGREDO_RX.search(texto)
    return m.group(0)[:12] + "…" if m else None


def extrair_nota(texto: str) -> float | None:
    """Nota só na PRIMEIRA linha não vazia, que tem de ser inteira 'NOTA: <0–10>[/10] [— veredito]'."""
    primeira = next((ln for ln in texto.splitlines() if ln.strip()), "").strip()
    m = NOTA_RX.fullmatch(primeira)
    if not m:
        return None
    nota = float(m.group(1).replace(",", "."))
    return nota if 0 <= nota <= 10 else None


def conferir_modelo(uso: object, rev: dict) -> tuple[bool, str]:
    """Confere o modelo/provedor que o Hermes registrou (pega o fallback; não vê troca dentro do provedor)."""
    if not isinstance(uso, dict):
        return False, "usage-file sem objeto JSON"
    got_m, got_p = uso.get("model"), uso.get("provider")
    if not isinstance(got_m, str) or not isinstance(got_p, str):
        return False, "usage-file sem model/provider"
    ok = got_m == rev["model"] and got_p == rev["provider"]
    return ok, f"{got_m} / {got_p}"


def consolidar(resultados: list[dict], cabecalho: str = "") -> str:
    validas = [r for r in resultados if r["valida"] and r["nota"] is not None]
    linhas = ["# Consolidado do painel", ""]
    if cabecalho:
        linhas += [cabecalho, ""]
    linhas += ["| Revisor | Modelo pedido | Respondeu | Status | Nota |", "|---|---|---|---|---|"]
    for r in resultados:
        status = "OK" if r["valida"] else "INVALIDA"
        if r["valida"] and r["nota"] is None:
            status = "OK, SEM NOTA"
        nota = "—" if r["nota"] is None else f"{r['nota']:.1f}"
        motivo = f" ({r['erro']})" if r.get("erro") else ""
        linhas.append(f"| {r['id']} | {r['pedido']} | {r['respondeu']} | {status}{motivo} | {nota} |")
    linhas.append("")
    if validas:
        notas = [r["nota"] for r in validas]
        linhas.append(f"**Mediana das notas válidas:** {statistics.median(notas):.2f} "
                      f"(n={len(notas)} de {len(resultados)})")
    else:
        linhas.append("**Nenhuma resposta válida com nota.** Não há nota de painel.")
    linhas += ["", "Regra: achado só se aplica depois de conferido no arquivo (arquivo:linha). "
               "Consenso de IAs não prova correção."]
    return "\n".join(linhas) + "\n"


def chamar(hermes: str, perfil: str, prompt: str, rev: dict, uso_p: Path) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as vazio:
        return subprocess.run(comando(hermes, perfil, prompt, rev, uso_p), cwd=vazio, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S)


def rodar_um(hermes: str, perfil: str, rev: dict, pedido: str, saida: Path, executar=chamar) -> dict:
    base = {"id": rev["id"], "pedido": f"{rev['model']} / {rev['provider']}", "respondeu": "—",
            "valida": False, "nota": None, "rc": None, "erro": ""}
    uso_p, md_p = saida / f"rev_{rev['id']}.json", saida / f"rev_{rev['id']}.md"
    try:
        r = executar(hermes, perfil, montar_prompt(rev["persona"], pedido), rev, uso_p)
    except subprocess.TimeoutExpired as exc:
        def _txt(x):
            return x if isinstance(x, str) else (x or b"").decode("utf-8", "replace")
        md_p.write_text(_txt(exc.stdout), encoding="utf-8")
        (saida / f"rev_{rev['id']}.stderr.txt").write_text(_txt(exc.stderr), encoding="utf-8")
        return {**base, "erro": f"timeout {TIMEOUT_S}s"}
    except OSError as exc:
        return {**base, "erro": f"não executou: {exc}"}
    md_p.write_text(r.stdout or "", encoding="utf-8")
    (saida / f"rev_{rev['id']}.stderr.txt").write_text(r.stderr or "", encoding="utf-8")
    base.update(rc=r.returncode, nota=extrair_nota(r.stdout or ""))
    if not uso_p.exists():
        return {**base, "erro": "sem usage-file desta chamada"}
    try:
        uso = json.loads(uso_p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        return {**base, "erro": "usage-file ilegível"}
    ok, respondeu = conferir_modelo(uso, rev)
    erro = "" if ok else ("modelo diferente do pedido" if " / " in respondeu else respondeu)
    if r.returncode != 0:
        erro = erro or f"saída {r.returncode}"
    return {**base, "respondeu": respondeu, "valida": ok and r.returncode == 0, "erro": erro}


def pasta_do_perfil(hermes: str, perfil: str) -> Path | None:
    """Pasta do perfil segundo o próprio Hermes (`hermes profile show <perfil>`, linha 'Path:')."""
    try:
        r = subprocess.run([hermes, "profile", "show", perfil], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    for linha in (r.stdout or "").splitlines():
        if linha.strip().lower().startswith("path:"):
            return Path(linha.split(":", 1)[1].strip())
    return None


def conferir_perfil_no_disco(pasta: Path | None) -> list[str]:
    """O que impede o perfil de servir de revisor. Lista vazia = ok. Confere ARQUIVOS, não pergunta ao modelo."""
    if pasta is None or not pasta.is_dir():
        return [f"não achei a pasta do perfil ({pasta}); crie com: hermes profile create <nome> (sem --clone)"]
    erros = []
    for nome in ("memories/MEMORY.md", "memories/USER.md"):
        p = pasta / nome
        if p.exists() and p.read_text(encoding="utf-8", errors="replace").strip():
            erros.append(f"{nome} não está vazio (memória de usuário entraria no prompt)")
    soul = pasta / "SOUL.md"
    if soul.exists():
        txt = " ".join(soul.read_text(encoding="utf-8", errors="replace").split())
        if txt and txt != SOUL_PADRAO:
            erros.append("SOUL.md diferente do padrão do Hermes (perfil clonado ou personalizado)")
    for sub in ("hooks", "plugins"):
        d = pasta / sub
        if d.is_dir() and any(d.iterdir()):
            erros.append(f"{sub}/ não está vazio: hook ou plugin roda junto com o revisor e o -t todo não o barra")
    cfg = pasta / "config.yaml"
    if cfg.exists():
        erros += conferir_config_yaml(cfg)
    return erros


class _SemChaveRepetida(yaml.SafeLoader):
    """SafeLoader que recusa chave repetida num mapeamento (duas leituras do mesmo YAML não podem divergir)."""


def _mapa_sem_repeticao(loader, node, deep=False):
    vistos = set()
    for k, _ in node.value:
        chave = loader.construct_object(k, deep=deep)
        if chave in vistos:
            raise yaml.constructor.ConstructorError(None, None, f"chave repetida: {chave!r}", k.start_mark)
        vistos.add(chave)
    return loader.construct_mapping(node, deep=deep)


_SemChaveRepetida.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapa_sem_repeticao)


def _valores_da_chave(dado, chave: str):
    """Todos os valores de `chave` em qualquer nível do YAML carregado (personality fica em display:)."""
    if isinstance(dado, dict):
        for k, v in dado.items():
            if k == chave:
                yield v
            yield from _valores_da_chave(v, chave)
    elif isinstance(dado, list):
        for item in dado:
            yield from _valores_da_chave(item, chave)


def conferir_config_yaml(cfg: Path) -> list[str]:
    """Carrega o config.yaml do perfil com parser SEGURO; recusa YAML inválido e chave que põe texto no prompt."""
    try:
        dado = yaml.load(cfg.read_text(encoding="utf-8"), Loader=_SemChaveRepetida)
    except (yaml.YAMLError, UnicodeDecodeError, OSError) as exc:
        return [f"config.yaml ilegível ou inválido ({type(exc).__name__}); não dá para conferir o perfil"]
    if dado is None:
        return []
    if not isinstance(dado, dict):
        return ["config.yaml não é um mapeamento; não dá para conferir o perfil"]
    erros = []
    for chave in CHAVES_DE_PROMPT:
        if any(v not in (None, "", {}, []) for v in _valores_da_chave(dado, chave)):
            erros.append(f"config.yaml define '{chave}' (texto extra no prompt do revisor)")
    return erros


def verificar_isolamento(hermes: str, perfil: str, revisores: list[dict], executar=None, pasta=None) -> int:
    """1) confere os arquivos do perfil; 2) SONDAGEM com o modelo (só detecta o caso óbvio, não prova nada)."""
    executar = executar or chamar
    erros_disco = conferir_perfil_no_disco(pasta if pasta is not None else pasta_do_perfil(hermes, perfil))
    if erros_disco:  # perfil reprovado no disco: não chama nenhum provedor
        for e in erros_disco:
            print("FALHOU disco:", e)
        print("Nenhum modelo foi chamado. Crie outro perfil SEM --clone (hermes profile create <nome>), sem hook "
              "nem plugin, e use o nome em painel.json.")
        return 1
    falhas = 0
    with tempfile.TemporaryDirectory() as d:
        for rev in revisores:
            uso_p = Path(d) / f"{rev['id']}.json"
            try:
                r = executar(hermes, perfil, PERGUNTA_ISOLAMENTO, rev, uso_p)
                resposta = (r.stdout or "").strip()
                rc = r.returncode
            except (subprocess.TimeoutExpired, OSError) as exc:
                resposta, rc = f"erro: {type(exc).__name__}", -1
            try:
                uso = json.loads(uso_p.read_text(encoding="utf-8")) if uso_p.exists() else None
            except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                uso = None
            modelo_ok, respondeu = conferir_modelo(uso, rev)
            ok = rc == 0 and modelo_ok and resposta.strip(" .*`\"'").upper() == "NENHUM"
            falhas += not ok
            print(f"{'OK    ' if ok else 'FALHOU'} {rev['id']} ({respondeu}): {resposta!r}")
    if falhas:
        print("A sondagem achou memória de usuário, resposta fora do formato ou modelo trocado. "
              "Crie outro perfil SEM --clone (hermes profile create <nome>) e use o nome em painel.json.")
    else:
        print("A sondagem não detectou memória de usuário (isso não prova isolamento; confira também "
              "as pastas memories/ e SOUL.md do perfil).")
    return 1 if falhas else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pedido", type=Path, nargs="?")
    ap.add_argument("--painel", type=Path, default=AQUI / "painel.json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verificar-isolamento", action="store_true")
    args = ap.parse_args(argv)
    perfil, revisores = carregar_painel(args.painel)
    hermes = executavel_absoluto("hermes")
    if hermes is None:
        print("Recusado: não achei o `hermes` no PATH fora da pasta do projeto (um hermes.exe na raiz não é usado).")
        return 2
    if args.verificar_isolamento:
        return verificar_isolamento(hermes, perfil, revisores)
    if args.pedido is None:
        ap.error("informe o arquivo do pedido")
    if not args.dry_run:
        erros = conferir_perfil_no_disco(pasta_do_perfil(hermes, perfil))
        if erros:
            print(f"Recusado: o perfil '{perfil}' não serve de revisor:")
            for e in erros:
                print("  ", e)
            return 2
    pedido = args.pedido.read_text(encoding="utf-8")
    segredo = achar_segredo(pedido)
    if segredo:
        print(f"Recusado: o pedido parece conter um segredo ({segredo}). Remova antes de enviar aos provedores.")
        return 2
    for rev in revisores:
        tam = len(montar_prompt(rev["persona"], pedido))
        if sys.platform == "win32" and tam > LIMITE_WINDOWS:
            print(f"Pedido grande demais para a linha de comando do Windows ({tam} > {LIMITE_WINDOWS} caracteres). "
                  "Resuma o artefato ou rode no WSL/Linux.")
            return 2
    carimbo = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    saida = AQUI / "saidas" / args.pedido.stem / carimbo
    if args.dry_run:
        for rev in revisores:
            print("DRY:", " ".join(comando("hermes", perfil, "<persona + pedido>", rev,
                                           saida / f"rev_{rev['id']}.json")))
        return 0
    saida.mkdir(parents=True, exist_ok=False)
    sha = hashlib.sha256(pedido.encode("utf-8")).hexdigest()
    (saida / "rodada.json").write_text(json.dumps({"pedido": str(args.pedido), "sha256_pedido": sha,
                                                   "perfil": perfil, "revisores": revisores},
                                                  indent=2, ensure_ascii=False), encoding="utf-8")
    with ThreadPoolExecutor(max_workers=len(revisores)) as ex:
        resultados = list(ex.map(lambda r: rodar_um(hermes, perfil, r, pedido, saida), revisores))
    cab = f"Pedido `{args.pedido}` · sha256 `{sha[:12]}` · perfil `{perfil}` · rodada `{carimbo}`"
    (saida / "CONSOLIDADO.md").write_text(consolidar(resultados, cab), encoding="utf-8")
    for r in resultados:
        print(f"{'OK      ' if r['valida'] else 'INVALIDA'} {r['id']}: pediu {r['pedido']}, "
              f"respondeu {r['respondeu']}, nota {r['nota']} {r['erro']}")
    print(f"-> {saida / 'CONSOLIDADO.md'}")
    return 0 if all(r["valida"] and r["nota"] is not None for r in resultados) else 3


if __name__ == "__main__":
    _xopt = str(getattr(sys, "_xoptions", {}).get("pycache_prefix", ""))
    if _xopt.replace("\\", "/").rstrip("/") not in (".cache_vazio", "./.cache_vazio") \
            or __import__("os").environ.get("PYTHONPYCACHEPREFIX"):
        shutil.rmtree(AQUI.parent / ".cache_vazio", ignore_errors=True)
        print("Recusado: rode exatamente com a flag na linha de comando (sem PYTHONPYCACHEPREFIX):\n"
              "  uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel ...\n"
              "Sem ela o Python leria o __pycache__ do projeto, e um .pyc plantado rodaria no lugar deste arquivo.")
        sys.exit(1)
    try:
        sys.exit(main())
    finally:
        shutil.rmtree(AQUI.parent / ".cache_vazio", ignore_errors=True)
