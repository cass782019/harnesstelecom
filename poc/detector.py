"""Detectores de anomalia em KPI de célula (z-score robusto: mediana e MAD)."""
from __future__ import annotations

import statistics

_K = 0.6745  # torna o MAD comparável ao desvio-padrão numa normal


def detectar_global(serie: list[float], limiar: float = 3.5) -> list[int]:
    """Z robusto com mediana/MAD do dia inteiro. Falha conhecida: a carga diurna infla o MAD."""
    if len(serie) < 3:
        raise ValueError("série curta demais (mínimo 3 amostras)")
    med = statistics.median(serie)
    mad = statistics.median(abs(x - med) for x in serie)
    if mad == 0:
        return [i for i, x in enumerate(serie) if x != med]
    return [i for i, x in enumerate(serie) if abs(_K * (x - med) / mad) > limiar]


def detectar_janela(serie: list[float], janela: int = 21, limiar: float = 5.0) -> list[int]:
    """Z robusto com mediana/MAD de uma janela centrada; o ponto avaliado fica fora da janela.

    Os padrões (21, 5.0) foram escolhidos nas sementes de AJUSTE (experimentos/config.py).
    O desempenho reportado vem só das sementes de VALIDAÇÃO (experimentos/rodar_validacao.py).
    Usa amostras futuras (janela centrada): serve para análise em lote, não para detecção on-line.
    Nas bordas a janela é deslocada (não centrada); o gerador nunca põe pico nas 12 primeiras/últimas amostras.
    Falha conhecida: pico perto da troca de carga (amostras ~36 e ~84) ou outro pico dentro da janela
    infla o MAD e o pico pode passar despercebido.
    """
    if janela < 3 or janela % 2 == 0:
        raise ValueError("janela deve ser ímpar e >= 3")
    if len(serie) < janela:
        raise ValueError("série menor que a janela")
    meio = janela // 2
    achados = []
    for i, x in enumerate(serie):
        ini = max(0, min(i - meio, len(serie) - janela))
        viz = [v for j, v in enumerate(serie[ini:ini + janela], start=ini) if j != i]
        med = statistics.median(viz)
        mad = statistics.median(abs(v - med) for v in viz)
        if mad == 0:
            if x != med:
                achados.append(i)
            continue
        if abs(_K * (x - med) / mad) > limiar:
            achados.append(i)
    return achados
