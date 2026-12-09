"""Escolhe os parâmetros dos DOIS detectores olhando SÓ as sementes de ajuste (busca em grade).

Uso:  uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.ajustar            # grade e escolha
      uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.ajustar --check    # 1 se difere de config.py
A flag é obrigatória (sem ela o Python leria o __pycache__ do projeto; o script recusa).
Critério (igual para os dois): maior F1 nos picos; desempate por menos falsos positivos em séries sem pico,
depois janela menor / limiar maior. Copie o resultado para PARAMS_JANELA e PARAMS_GLOBAL em config.py.
O baseline (detector global) passa pelo mesmo ajuste para a comparação ser justa.
Com 4 sementes (8 picos) o F1 anda em degraus grandes: a saída avisa quando há empate.
"""
from __future__ import annotations

import json
import sys

from experimentos._isolado import exigir_cache_vazio, limpar_cache_vazio, no_filho_isolado, rodar_isolado

if __name__ == "__main__":
    exigir_cache_vazio("experimentos.ajustar")

from experimentos.config import PARAMS_GLOBAL, PARAMS_JANELA, SEMENTES_AJUSTE  # noqa: E402
from experimentos.metricas import contar, f1  # noqa: E402
from poc.detector import detectar_global, detectar_janela  # noqa: E402
from poc.kpi_sintetico import gerar_serie  # noqa: E402

JANELAS = (9, 13, 17, 21, 25)
LIMIARES = (2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0)
# O z do detector global é menor (o MAD do dia inteiro é inflado pela carga diurna): a grade dele desce mais.
# Declarado: esta grade foi estendida para baixo DEPOIS de ver revocação 0 com 3,5 na validação. A escolha (1,5)
# continua feita só nas sementes de ajuste e fica no interior da grade, mas o desenho da grade viu a validação.
LIMIARES_GLOBAL = (0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 3.5)


def pontuar(detectar, params: dict) -> dict:
    vp = fp = fn = fp0 = 0
    for s in SEMENTES_AJUSTE:
        serie = gerar_serie(s)
        c = contar(detectar(serie.valores, **params), serie.picos)
        vp, fp, fn = vp + c["vp"], fp + c["fp"], fn + c["fn"]
        fp0 += len(detectar(gerar_serie(s, picos=()).valores, **params))
    f = f1(vp, fp, fn)
    return {**params, "f1": round(f, 4) if f is not None else 0.0, "fp_sem_pico": fp0, "vp": vp, "fp": fp, "fn": fn}


def _escolher(grade: list[dict], chave) -> tuple[dict, list[dict]]:
    melhor = max(grade, key=chave)
    empates = [r for r in grade if (r["f1"], r["fp_sem_pico"]) == (melhor["f1"], melhor["fp_sem_pico"])]
    return melhor, empates


def escolher() -> dict:
    g_jan = [pontuar(detectar_janela, {"janela": j, "limiar": l}) for j in JANELAS for l in LIMIARES]
    m_jan, e_jan = _escolher(g_jan, lambda r: (r["f1"], -r["fp_sem_pico"], -r["janela"], r["limiar"]))
    g_glo = [pontuar(detectar_global, {"limiar": l}) for l in LIMIARES_GLOBAL]
    m_glo, e_glo = _escolher(g_glo, lambda r: (r["f1"], -r["fp_sem_pico"], r["limiar"]))
    return {
        "janela": {"escolha": {"janela": m_jan["janela"], "limiar": m_jan["limiar"]}, "grade": g_jan, "empates": e_jan},
        "global": {"escolha": {"limiar": m_glo["limiar"]}, "grade": g_glo, "empates": e_glo},
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else list(argv)
    if argv is None and not no_filho_isolado():  # pela linha de comando: processo novo, cache de bytecode vazio
        try:
            return rodar_isolado("experimentos.ajustar", args)
        finally:
            limpar_cache_vazio()
    res = escolher()
    rc = 0
    for nome, publicado in (("janela", PARAMS_JANELA), ("global", PARAMS_GLOBAL)):
        r = res[nome]
        for linha in r["grade"]:
            print(nome, json.dumps(linha))
        print(f"ESCOLHA {nome}:", json.dumps(r["escolha"]))
        if len(r["empates"]) > 1:
            print(f"EMPATE ({nome}) em F1 e FP sem pico entre {len(r['empates'])} combinações; "
                  "decidido pelo desempate fixo:",
                  json.dumps([{k: v for k, v in e.items() if k in ("janela", "limiar")} for e in r["empates"]]))
        if "--check" in args and r["escolha"] != publicado:
            print(f"DIVERGE ({nome}): config.py usa {publicado}, o ajuste escolhe {r['escolha']}.")
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
