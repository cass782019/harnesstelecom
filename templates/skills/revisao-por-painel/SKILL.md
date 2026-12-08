---
name: revisao-por-painel
description: Use antes de dar um plano, código ou texto por pronto. Revisão por 3 famílias de modelo.
version: 1.1.0
---

# Revisão por painel de IAs

## When to Use
Plano de PoC antes de codar; código antes de reportar resultado; texto de artigo antes de submeter.

## Procedure
1. Uma vez: `hermes profile create revisor` (SEM `--clone`) e login em cada provedor do painel
   (`hermes -p revisor auth add <provider>` ou `hermes -p revisor model`).
   Confira: `python -m revisao.painel --verificar-isolamento` tem de responder NENHUM para todos.
2. Monte o pedido: copie `revisao/pedido_modelo.md` para `revisao/<nome>.md` e cole SÓ a versão desta rodada.
3. Rode `python -m revisao.painel revisao/<nome>.md`. Cada revisor roda no perfil `revisor`, só com o
   toolset `todo`, numa pasta vazia; o `--usage-file` confere o modelo que respondeu.
4. Leia `revisao/saidas/<nome>/<carimbo>/CONSOLIDADO.md`: notas, mediana e status de cada um.
5. Para cada achado: confirme no arquivo (arquivo:linha) antes de aplicar. Achado que você não reproduz não se aplica.

## Pitfalls
- O texto do pedido VAI para os provedores. Nada de dado de operadora, pessoal ou chave (o script recusa
  padrões de chave, mas não reconhece dado sensível).
- `--ignore-rules` não isola o `hermes -z`: a sua memória entra no prompt. O que isola é o perfil separado.
- `hermes -z` aprova comandos sozinho; é o toolset `todo` que impede o revisor de agir.
- Consenso de IAs não é verdade: três podem concordar num erro, e um sozinho pode achar o erro real.
- Para calibrar o painel, plante um bug conhecido e veja quantos revisores acham.
- No Windows, prompt acima de ~30 mil caracteres não passa pela linha de comando: o script recusa e avisa.

## Verification
- Todas as respostas usadas estão `OK` no consolidado (modelo conferido) e têm nota.
- Cada achado aplicado tem arquivo:linha conferido.
