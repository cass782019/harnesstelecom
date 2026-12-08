---
name: validar-resultado-poc
description: Use antes de reportar número de PoC em texto, slide ou artigo. Exige validação separada e proveniência.
version: 1.2.0
---

# Validar resultado de PoC antes de reportar

## When to Use
Antes de qualquer número da PoC sair do repositório.

## Procedure
1. Gate verde: `uv run --frozen python -P scripts/gate_base.py <hash do commit RED>` (ou o gate da CI).
2. `uv run --frozen python -B -m experimentos.ajustar --check`: os parâmetros de `config.py` dos DOIS
   detectores (o proposto e o baseline) são os que o ajuste escolhe olhando SÓ as sementes de ajuste.
   Se houver EMPATE, diga isso no texto.
3. Faça commit. `uv run --frozen python -B -m experimentos.rodar_validacao` recusa rodar sem `-B` ou com código
   sujo e grava em `results/<data>_<commit>/`: `metricas.json` (com IC de Wilson a 95%) e `proveniencia.json`
   (argumentos reais, sementes, commit completo, hash dos fontes e do `uv.lock`, versão do Python).
4. Reporte o número citando a pasta de `results/` e o intervalo de confiança.

## Pitfalls
- Olhar a validação e voltar a mexer no parâmetro contamina a validação: troque as sementes de validação.
- Baseline com parâmetro fixo e proposta ajustada é comparação injusta: ajuste os dois do mesmo jeito.
- Precisão sem nenhuma detecção é indefinida (`null`), não zero.
- Dado sintético não transfere para traço de operadora: diga isso junto do número.
- Nunca digite um número à mão no texto: copie de `metricas.json`.

## Verification
- Rerodar a validação no mesmo commit dá o mesmo `metricas.json` (a suíte confere isso para `results/referencia/`).
