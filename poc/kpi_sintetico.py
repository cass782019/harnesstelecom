"""Gerador de KPI sintético de célula: utilização de PRB (%) a cada 15 min.

Nenhum dado de operadora. A série imita um dia com carga diurna, ruído gaussiano e picos
injetados em posições conhecidas, para que o detector possa ser avaliado contra um gabarito.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

AMOSTRAS_POR_DIA = 96  # 24 h × 4 amostras de 15 min


@dataclass(frozen=True)
class Serie:
    valores: list[float]
    picos: tuple[int, ...]  # gabarito: índices onde um pico foi injetado
    semente: int


def gerar_serie(semente: int, n: int = AMOSTRAS_POR_DIA, picos: tuple[int, ...] | None = None,
                n_picos: int = 2, ciclo_diurno: bool = True) -> Serie:
    """Série determinística por semente.

    picos=None sorteia ``n_picos`` posições (afastadas das bordas); picos=() gera série sem pico.
    """
    rng = random.Random(semente)
    valores = []
    for i in range(n):
        base = 45.0 + (25.0 if ciclo_diurno and 36 <= i <= 84 else 0.0)  # 09h–21h mais carregado
        valores.append(round(min(100.0, max(0.0, base + rng.gauss(0, 3))), 2))
    if picos is None:
        picos = tuple(sorted(rng.sample(range(12, n - 12), n_picos)))
    for p in picos:
        valores[p] = round(rng.uniform(92.0, 99.0), 2)
    return Serie(valores=valores, picos=tuple(picos), semente=semente)
