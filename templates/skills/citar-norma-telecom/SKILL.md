---
name: citar-norma-telecom
description: Use antes de afirmar algo sobre 3GPP, O-RAN, ETSI ou IETF. Só cita o que foi aberto no PDF.
version: 1.0.0
---

# Citar norma de telecom sem inventar

## When to Use
Qualquer frase que dependa de uma norma: nome de KPI, interface (E2, A1, O1, N1/N2...), procedimento,
cláusula, valor de parâmetro, número de TS/TR.

## Procedure
1. Procure o documento em `docs/specs/` (nome = documento + versão exata, ex.: `TS_28.552_v<X.Y.Z>.pdf`).
2. Abra o PDF e localize a seção. Copie o trecho literal necessário.
3. Cite no formato: `3GPP TS <número> <versão/release>, §<seção>` ou `O-RAN.WG<n>.<doc>-v<versão>, §<seção>`.
4. Se o documento não estiver em `docs/specs/`, escreva **"não verificado"** e peça o PDF. Não cite de memória
   e não acrescente o PDF você mesmo: `docs/specs/` é do humano (o gate fica vermelho se ele mudar na tarefa).

## Pitfalls
- Modelos de linguagem misturam releases e inventam números de seção com frequência.
- Nome de KPI muda entre releases: confira na versão que a PoC diz seguir.
- Especificação O-RAN tem versões por grupo de trabalho: cite a versão exata do arquivo.
- PDF que apareceu em `docs/specs/` depois do commit-base não conta como verificado.

## Verification
- Todo documento citado no texto existe em `docs/specs/` desde antes da tarefa e a seção citada contém o trecho usado.
