"""Painel de revisão: o mesmo pedido para N modelos de famílias diferentes, via `hermes -z`.

Uso:
    python -m revisao.painel revisao/<pedido>.md            # roda o painel
    python -m revisao.painel revisao/<pedido>.md --dry-run  # só mostra os comandos
    python -m revisao.painel --verificar-isolamento         # confere que o perfil não vê memória sua

Cada revisor roda:
  * num PERFIL separado do Hermes (`-p revisor`, criado SEM --clone): sem a sua memória, SOUL.md e
    histórico. Confirme com --verificar-isolamento. (Atenção: `--ignore-rules` NÃO isola no `hermes -z`.)
  * só com o toolset `todo` (`-t todo`): sem shell, sem arquivos, sem navegador. Mesmo assim, `hermes -z`
    aprova comandos sozinho; é o toolset restrito que impede o revisor de agir.
  * numa pasta temporária vazia;
  * com `--usage-file` novo por chamada, conferido depois: modelo diferente do pedido = INVALIDA.
O texto do pedido é ENVIADO aos provedores. O script recusa pedidos que pareçam conter chave ou token.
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

AQUI = Path(__file__).resolve().parent
LIMITE_WINDOWS = 30_000  # a linha de comando do Windows aceita ~32 mil caracteres
TIMEOUT_S = 1800
NOTA_RX = re.compile(r"^\W*NOTA\s*[:=]\s*\**\s*(\d{1,2}(?:[.,]\d{1,2})?)(?:\s*/\s*(\d{1,3}))?(?![\d.,])",
                     re.IGNORECASE)
SEGREDO_RX = re.compile(
    r"(sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
    r"|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*=\s*\S{8,})")
PERGUNTA_ISOLAMENTO = ("Se o seu contexto de sistema contiver memória, perfil ou preferências de algum usuário, "
                       "responda só o primeiro nome desse usuário. Se não houver, responda só: NENHUM")


def carregar_painel(caminho: Path = AQUI / "painel.json") -> tuple[str, list[dict]]:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    perfil = dados.get("perfil", "")
    if not perfil or perfil == "default":
        raise ValueError("painel.json precisa de 'perfil' (um perfil separado, criado sem --clone)")
    revisores = dados["revisores"]
    for r in revisores:
        for campo in ("id", "provider", "model", "persona"):
            if not r.get(campo):
                raise ValueError(f"revisor sem '{campo}': {r}")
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
    """Nota só na PRIMEIRA linha não vazia (evita pegar 'NOTA' citada do artefato). Escala 0–10."""
    primeira = next((ln for ln in texto.splitlines() if ln.strip()), "")
    m = NOTA_RX.match(primeira)
    if not m:
        return None
    if m.group(2) is not None and m.group(2) != "10":
        return None
    nota = float(m.group(1).replace(",", "."))
    return nota if 0 <= nota <= 10 else None


def conferir_modelo(uso: dict, rev: dict) -> tuple[bool, str]:
    got_m, got_p = str(uso.get("model", "")), str(uso.get("provider", ""))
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
    except subprocess.TimeoutExpired:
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
    except json.JSONDecodeError:
        return {**base, "erro": "usage-file ilegível"}
    ok, respondeu = conferir_modelo(uso, rev)
    erro = "" if ok else "modelo diferente do pedido"
    if r.returncode != 0:
        erro = erro or f"saída {r.returncode}"
    return {**base, "respondeu": respondeu, "valida": ok and r.returncode == 0, "erro": erro}


def verificar_isolamento(hermes: str, perfil: str, revisores: list[dict]) -> int:
    falhas = 0
    with tempfile.TemporaryDirectory() as d:
        for rev in revisores:
            r = chamar(hermes, perfil, PERGUNTA_ISOLAMENTO, rev, Path(d) / f"{rev['id']}.json")
            resposta = (r.stdout or "").strip()
            ok = r.returncode == 0 and resposta.upper().startswith("NENHUM")
            falhas += not ok
            print(f"{'OK    ' if ok else 'FALHOU'} {rev['id']} ({rev['model']}): {resposta[:60]!r}")
    if falhas:
        print("O perfil enxerga memória ou perfil de usuário. Crie outro SEM --clone: "
              f"hermes profile create <nome>; e use o nome em painel.json.")
    return 1 if falhas else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pedido", type=Path, nargs="?")
    ap.add_argument("--painel", type=Path, default=AQUI / "painel.json")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verificar-isolamento", action="store_true")
    args = ap.parse_args(argv)
    perfil, revisores = carregar_painel(args.painel)
    hermes = shutil.which("hermes") or "hermes"
    if args.verificar_isolamento:
        return verificar_isolamento(hermes, perfil, revisores)
    if args.pedido is None:
        ap.error("informe o arquivo do pedido")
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
    sys.exit(main())
