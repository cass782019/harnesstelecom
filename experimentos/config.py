"""Sementes e parâmetros do experimento. Ajuste e validação NUNCA se misturam."""

SEMENTES_AJUSTE = (1, 2, 3, 7)            # usadas para escolher janela e limiar
SEMENTES_VALIDACAO = tuple(range(101, 131))  # 30 sementes novas: só daqui sai o número reportado

PARAMS_JANELA = {"janela": 21, "limiar": 5.0}
PARAMS_GLOBAL = {"limiar": 3.5}
# Acerto só no índice exato do pico (sem tolerância de vizinhança).
