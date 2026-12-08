"""Roda os detectores nas sementes de VALIDAÇÃO e grava o resultado com proveniência.

Uso:  python -m experimentos.rodar_validacao [--saida results/<nome>] [--sobrescrever]
Grava em results/<data>_<commit>/: metricas.json (números) e proveniencia.json (como reproduzir).
Recusa rodar com mudanças não commitadas em poc/ ou experimentos/ (o número não teria commit).
Recusa sobrescrever uma pasta que já tem resultado, salvo --sobrescrever.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import platform
import subprocess
import sys
from pathlib import Path

from experimentos.config import PARAMS_GLOBAL, PARAMS_JANELA, SEMENTES_AJUSTE, SEMENTES_VALIDACAO
from poc.detector import detectar_global, detectar_janela
from poc.kpi_sintetico import gerar_serie

RAIZ = Path(__file__).resolve().parents[1]


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], capture_output=True, text=True, cwd=RAIZ)
    return r.stdout.strip() if r.returncode == 0 else "desconhecido"


def wilson(sucessos: int, n: int, z: float = 1.96) -> list[float] | None:
    """Intervalo de Wilson a 95% para uma proporção; None se n = 0."""
    if n == 0:
        return None
    p = sucessos / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    meia = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, centro - meia), 4), round(min(1.0, centro + meia), 4)]


def avaliar(detector, params: dict, sementes) -> dict:
    """Casamento exato de índice com o gabarito. Séries 'sem pico' usam a mesma semente (mesmo ruído)."""
    vp = fp = fn = 0
    fp_sem_pico = 0
    for s in sementes:
        serie = gerar_serie(s)
        achados = set(detector(serie.valores, **params))
        gab = set(serie.picos)
        vp += len(achados & gab)
        fp += len(achados - gab)
        fn += len(gab - achados)
        fp_sem_pico += len(detector(gerar_serie(s, picos=()).valores, **params))
    precisao = round(vp / (vp + fp), 4) if vp + fp else None  # indefinida sem nenhuma detecção
    revocacao = round(vp / (vp + fn), 4) if vp + fn else None
    f1 = round(2 * vp / (2 * vp + fp + fn), 4) if vp + fp + fn else None
    return {"vp": vp, "fp": fp, "fn": fn, "precisao": precisao, "revocacao": revocacao, "f1": f1,
            "ic95_precisao": wilson(vp, vp + fp), "ic95_revocacao": wilson(vp, vp + fn),
            "falsos_positivos_em_series_sem_pico": fp_sem_pico, "n_series": len(sementes)}


def calcular() -> dict:
    return {
        "detector_janela": {"params": PARAMS_JANELA, **avaliar(detectar_janela, PARAMS_JANELA, SEMENTES_VALIDACAO)},
        "detector_global": {"params": PARAMS_GLOBAL, **avaliar(detectar_global, PARAMS_GLOBAL, SEMENTES_VALIDACAO)},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=None)
    ap.add_argument("--sobrescrever", action="store_true")
    args = ap.parse_args(argv)
    if _git("status", "--porcelain", "--", "poc", "experimentos"):
        print("Recusado: há mudanças não commitadas em poc/ ou experimentos/. Faça commit e rode de novo.")
        return 1
    commit = _git("rev-parse", "HEAD")
    saida = Path(args.saida) if args.saida else RAIZ / "results" / f"{dt.date.today():%Y-%m-%d}_{commit[:12]}"
    if (saida / "metricas.json").exists() and not args.sobrescrever:
        print(f"Recusado: {saida} já tem resultado. Use outra --saida ou --sobrescrever.")
        return 1
    saida.mkdir(parents=True, exist_ok=True)
    metricas = calcular()
    lock = RAIZ / "uv.lock"
    prov = {
        "comando": "python -m experimentos.rodar_validacao" + (f" --saida {args.saida}" if args.saida else ""),
        "sementes_validacao": list(SEMENTES_VALIDACAO),
        "sementes_ajuste_excluidas": list(SEMENTES_AJUSTE),
        "commit": commit,
        "uv_lock_sha256": __import__("hashlib").sha256(lock.read_bytes()).hexdigest() if lock.exists() else None,
        "python": platform.python_version(),
        "dados": "sintéticos (poc/kpi_sintetico.py); nenhum dado de operadora",
    }
    (saida / "metricas.json").write_text(json.dumps(metricas, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (saida / "proveniencia.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(metricas, ensure_ascii=False))
    print(f"-> {saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
