---
name: validar-resultado-poc
description: Use antes de reportar número de PoC em texto, slide ou artigo. Exige validação separada e proveniência.
version: 1.2.0
---

# Validar resultado de PoC antes de reportar

## When to Use
Antes de qualquer número da PoC sair do repositório.

## Procedure
1. Gate verde: o comando do `/goal` impresso por `scripts/instalar_harness.py` (ou o gate da CI).
2. `uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.ajustar --check`: os parâmetros de `config.py` dos DOIS
   detectores (o proposto e o baseline) são os que o ajuste escolhe olhando SÓ as sementes de ajuste.
   Se houver EMPATE, diga isso no texto.
3. Faça commit. `uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.rodar_validacao` (a flag é obrigatória)
   recusa código sujo, não lê bytecode do projeto, calcula num processo novo e grava em `results/<data>_<commit>/`: `metricas.json` (com IC de Wilson a
   95%) e `proveniencia.json` (argumentos, sementes, commit completo, hash dos fontes e do `uv.lock`, Python, SO, uv).
4. Reporte o número citando a pasta de `results/` e o intervalo de confiança.

## Pitfalls
- Olhar a validação e voltar a mexer no parâmetro contamina a validação: troque as sementes de validação.
- Baseline com parâmetro fixo e proposta ajustada é comparação injusta: ajuste os dois do mesmo jeito.
- Precisão sem nenhuma detecção é indefinida (`null`), não zero.
- Dado sintético não transfere para traço de operadora: diga isso junto do número.
- Nunca digite um número à mão no texto: copie de `metricas.json`.

## Verification
- Rerodar a validação no mesmo commit dá o mesmo `metricas.json` (a suíte confere isso para `results/referencia/`).
