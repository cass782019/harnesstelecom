"""Sementes e parâmetros do experimento. Ajuste e validação NUNCA se misturam."""

SEMENTES_AJUSTE = (1, 2, 3, 7)            # usadas para escolher os parâmetros dos dois detectores
SEMENTES_VALIDACAO = tuple(range(101, 131))  # 30 sementes novas: só daqui sai o número reportado

# Escolhidos por `python -m experimentos.ajustar` (mesmo critério e mesmas sementes para os dois).
PARAMS_JANELA = {"janela": 21, "limiar": 5.0}
PARAMS_GLOBAL = {"limiar": 1.5}
# Acerto só no índice exato do pico (sem tolerância de vizinhança).
