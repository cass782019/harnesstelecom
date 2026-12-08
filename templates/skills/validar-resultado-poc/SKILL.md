---
name: validar-resultado-poc
description: Use antes de reportar número de PoC em texto, slide ou artigo. Exige validação separada e proveniência.
version: 1.1.0
---

# Validar resultado de PoC antes de reportar

## When to Use
Antes de qualquer número da PoC sair do repositório.

## Procedure
1. `uv run --frozen python -P scripts/gate.py` verde.
2. `uv run --frozen python -m experimentos.ajustar --check`: os parâmetros de `config.py` são os que o
   ajuste escolhe olhando SÓ as sementes de ajuste. Se houver EMPATE, diga isso no texto.
3. Faça commit. `uv run --frozen python -m experimentos.rodar_validacao` recusa rodar com código sujo e grava
   em `results/<data>_<commit>/`: `metricas.json` (com IC de Wilson a 95%) e `proveniencia.json`
   (comando, sementes, commit completo, hash do `uv.lock`, versão do Python).
4. Reporte o número citando a pasta de `results/` e o intervalo de confiança.

## Pitfalls
- Olhar a validação e voltar a mexer no parâmetro contamina a validação: troque as sementes de validação.
- Precisão sem nenhuma detecção é indefinida (`null`), não zero.
- Dado sintético não transfere para traço de operadora: diga isso junto do número.
- Nunca digite um número à mão no texto: copie de `metricas.json`.

## Verification
- Rerodar o comando de `proveniencia.json` no mesmo commit dá o mesmo `metricas.json`.
