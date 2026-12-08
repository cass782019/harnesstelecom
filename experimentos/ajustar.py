"""Escolhe janela e limiar olhando SÓ as sementes de ajuste (busca em grade).

Uso:  python -m experimentos.ajustar            # mostra a grade e a escolha
      python -m experimentos.ajustar --check    # sai com 1 se a escolha difere de PARAMS_JANELA
Critério: maior F1 nos picos; desempate por menos falsos positivos em séries sem pico, depois
janela menor. Copie o resultado para PARAMS_JANELA em experimentos/config.py.
Com 4 sementes (8 picos) o F1 anda em degraus grandes: a saída avisa quando há empate.
"""
from __future__ import annotations

import json
import sys

from experimentos.config import PARAMS_JANELA, SEMENTES_AJUSTE
from poc.detector import detectar_janela
from poc.kpi_sintetico import gerar_serie

JANELAS = (9, 13, 17, 21, 25)
LIMIARES = (3.5, 4.0, 5.0, 6.0)


def pontuar(janela: int, limiar: float) -> dict:
    vp = fp = fn = fp0 = 0
    for s in SEMENTES_AJUSTE:
        serie = gerar_serie(s)
        ach, gab = set(detectar_janela(serie.valores, janela, limiar)), set(serie.picos)
        vp, fp, fn = vp + len(ach & gab), fp + len(ach - gab), fn + len(gab - ach)
        fp0 += len(detectar_janela(gerar_serie(s, picos=()).valores, janela, limiar))
    f1 = 2 * vp / (2 * vp + fp + fn) if vp else 0.0
    return {"janela": janela, "limiar": limiar, "f1": round(f1, 4), "fp_sem_pico": fp0, "vp": vp, "fp": fp, "fn": fn}


def escolher() -> tuple[dict, list[dict], list[dict]]:
    """Retorna (escolha, grade completa, empatados com a escolha em F1 e FP sem pico)."""
    grade = [pontuar(j, l) for j in JANELAS for l in LIMIARES]
    melhor = max(grade, key=lambda r: (r["f1"], -r["fp_sem_pico"], -r["janela"]))
    empates = [r for r in grade if (r["f1"], r["fp_sem_pico"]) == (melhor["f1"], melhor["fp_sem_pico"])]
    return {"janela": melhor["janela"], "limiar": melhor["limiar"]}, grade, empates


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    escolha, grade, empates = escolher()
    for r in grade:
        print(json.dumps(r))
    print("ESCOLHA:", json.dumps(escolha))
    if len(empates) > 1:
        print(f"EMPATE em F1 e FP sem pico entre {len(empates)} combinações; decidido pela janela menor:",
              json.dumps([(r["janela"], r["limiar"]) for r in empates]))
    if "--check" in args and escolha != PARAMS_JANELA:
        print(f"DIVERGE: config.py usa {PARAMS_JANELA}, o ajuste escolhe {escolha}.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
