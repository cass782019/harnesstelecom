"""Roda os detectores nas sementes de VALIDAÇÃO e grava o resultado com proveniência.

Uso (da raiz do repositório):
    uv run --frozen python -m experimentos.rodar_validacao [--saida results/<nome>] [--sobrescrever]
O cálculo roda num processo novo com cache de bytecode vazio (experimentos/_isolado.py): um .pyc velho não entra
no número. Grava em results/<data>_<commit>/: metricas.json (números) e proveniencia.json (o que de fato rodou).
Recusa rodar com mudanças não commitadas em poc/ ou experimentos/ (o número não teria commit). Uma mudança não
commitada no uv.lock não é recusada: fica registrada pelo hash do uv.lock na proveniência.
Recusa sobrescrever uma pasta que já tem resultado, salvo --sobrescrever.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from experimentos._isolado import no_filho_isolado, rodar_isolado
from experimentos.config import PARAMS_GLOBAL, PARAMS_JANELA, SEMENTES_AJUSTE, SEMENTES_VALIDACAO
from experimentos.metricas import contar, f1, precisao, revocacao, wilson
from poc.detector import detectar_global, detectar_janela
from poc.kpi_sintetico import gerar_serie

RAIZ = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str | None:
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=RAIZ)
    return r.stdout.strip() if r.returncode == 0 else None


def _r(x: float | None) -> float | None:
    return round(x, 4) if x is not None else None


def avaliar(detector, params: dict, sementes) -> dict:
    """Casamento exato de índice com o gabarito. Séries 'sem pico' usam a mesma semente (mesmo ruído)."""
    vp = fp = fn = fp_sem_pico = 0
    for s in sementes:
        serie = gerar_serie(s)
        c = contar(detector(serie.valores, **params), serie.picos)
        vp, fp, fn = vp + c["vp"], fp + c["fp"], fn + c["fn"]
        fp_sem_pico += len(detector(gerar_serie(s, picos=()).valores, **params))
    return {"vp": vp, "fp": fp, "fn": fn, "precisao": _r(precisao(vp, fp)), "revocacao": _r(revocacao(vp, fn)),
            "f1": _r(f1(vp, fp, fn)), "ic95_precisao": wilson(vp, vp + fp), "ic95_revocacao": wilson(vp, vp + fn),
            "falsos_positivos_em_series_sem_pico": fp_sem_pico, "n_series_sem_pico": len(sementes),
            "n_series": len(sementes)}


def calcular() -> dict:
    return {
        "detector_janela": {"params": PARAMS_JANELA, **avaliar(detectar_janela, PARAMS_JANELA, SEMENTES_VALIDACAO)},
        "detector_global": {"params": PARAMS_GLOBAL, **avaliar(detectar_global, PARAMS_GLOBAL, SEMENTES_VALIDACAO)},
    }


def _hash_fontes() -> dict:
    """sha256 dos .py que entram no número (poc/ e experimentos/, recursivo)."""
    arqs = sorted(list((RAIZ / "poc").rglob("*.py")) + list((RAIZ / "experimentos").rglob("*.py")))
    return {p.relative_to(RAIZ).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in arqs}


def _versao_uv() -> str | None:
    uv = shutil.which("uv")
    if not uv:
        return None
    r = subprocess.run([uv, "--version"], capture_output=True, text=True)
    return r.stdout.strip() or None


def main(argv: list[str] | None = None) -> int:
    args_app = sys.argv[1:] if argv is None else list(argv)
    if not no_filho_isolado():
        return rodar_isolado("experimentos.rodar_validacao", args_app)
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=None)
    ap.add_argument("--sobrescrever", action="store_true")
    args = ap.parse_args(args_app)
    import poc.detector
    if Path(poc.detector.__file__).resolve().parents[1] != RAIZ:
        print(f"Recusado: poc.detector veio de outro lugar ({poc.detector.__file__}).")
        return 1
    sujo = _git("status", "--porcelain", "--", "poc", "experimentos")
    commit = _git("rev-parse", "HEAD")
    if sujo is None or commit is None:
        print("Recusado: git indisponível; o número não teria commit.")
        return 1
    if sujo:
        print("Recusado: há mudanças não commitadas em poc/ ou experimentos/. Faça commit e rode de novo.")
        return 1
    saida = Path(args.saida) if args.saida else RAIZ / "results" / f"{dt.date.today():%Y-%m-%d}_{commit[:12]}"
    if not saida.is_absolute():
        saida = RAIZ / saida
    if (saida / "metricas.json").exists() and not args.sobrescrever:
        print(f"Recusado: {saida} já tem resultado. Use outra --saida ou --sobrescrever.")
        return 1
    saida.mkdir(parents=True, exist_ok=True)
    metricas = calcular()
    lock = RAIZ / "uv.lock"
    prov = {
        "argumentos": args_app,
        "processo": {"executavel": Path(sys.executable).name, "isolado": bool(sys.flags.isolated),
                     "cache_de_bytecode": "pasta temporária vazia (experimentos/_isolado.py)"},
        "sementes_validacao": list(SEMENTES_VALIDACAO),
        "sementes_ajuste_excluidas": list(SEMENTES_AJUSTE),
        "commit": commit,
        "sha256_fontes": _hash_fontes(),
        "uv_lock_sha256": hashlib.sha256(lock.read_bytes()).hexdigest() if lock.exists() else None,
        "python": platform.python_version(),
        "sistema": platform.system(),
        "uv": _versao_uv(),
        "dados": "sintéticos (poc/kpi_sintetico.py); nenhum dado de operadora",
    }
    (saida / "metricas.json").write_text(json.dumps(metricas, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (saida / "proveniencia.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(metricas, ensure_ascii=False))
    print(f"-> {saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
