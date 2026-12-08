"""Métricas de detecção usadas no ajuste E na validação (uma só implementação)."""
from __future__ import annotations

import math


def contar(achados, gabarito) -> dict:
    """Casamento exato de índice: VP, FP e FN."""
    a, g = set(achados), set(gabarito)
    return {"vp": len(a & g), "fp": len(a - g), "fn": len(g - a)}


def precisao(vp: int, fp: int) -> float | None:
    """Indefinida (None) quando não houve nenhuma detecção."""
    return vp / (vp + fp) if vp + fp else None


def revocacao(vp: int, fn: int) -> float | None:
    return vp / (vp + fn) if vp + fn else None


def f1(vp: int, fp: int, fn: int) -> float | None:
    """Indefinido (None) sem nenhum pico e nenhuma detecção."""
    return 2 * vp / (2 * vp + fp + fn) if vp + fp + fn else None


def wilson(sucessos: int, n: int, z: float = 1.96) -> list[float] | None:
    """Intervalo de Wilson a 95% para uma proporção; None se n = 0."""
    if n == 0:
        return None
    p = sucessos / n
    den = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / den
    meia = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, centro - meia), 4), round(min(1.0, centro + meia), 4)]
