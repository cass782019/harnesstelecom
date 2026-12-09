---
name: revisao-por-painel
description: Use antes de dar um plano, código ou texto por pronto. Revisão por 3 famílias de modelo.
version: 1.2.0
---

# Revisão por painel de IAs

## When to Use
Plano de PoC antes de codar; código antes de reportar resultado; texto de artigo antes de submeter.

## Procedure
1. Uma vez: `hermes profile create revisor` (SEM `--clone`) e login em cada provedor do painel
   (`hermes -p revisor auth add <provider>` ou `hermes -p revisor model`). Não instale hook nem plugin nele.
   Confira: `uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel --verificar-isolamento`. Ele olha os ARQUIVOS do perfil (MEMORY.md e
   USER.md vazios, SOUL.md padrão, sem hooks/ nem plugins/, sem `personality`/`prefill_messages_file` no
   config.yaml) e, só se eles passarem, faz uma sondagem com cada modelo, que tem de responder exatamente NENHUM.
   O painel também recusa rodar se os arquivos do perfil não estiverem assim.
2. Monte o pedido: copie `revisao/pedido_modelo.md` para `revisao/<nome>.md` e cole SÓ a versão desta rodada.
3. Rode `uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel revisao/<nome>.md` (a flag é obrigatória). Cada revisor roda no perfil `revisor`, só com o
   toolset `todo`, numa pasta vazia; o `--usage-file` confere o modelo que o Hermes registrou.
4. Leia `revisao/saidas/<nome>/<carimbo>/CONSOLIDADO.md`: notas, mediana e status de cada um.
5. Para cada achado: confirme no arquivo (arquivo:linha) antes de aplicar. Achado que você não reproduz não se aplica.

## Pitfalls
- O texto do pedido VAI para os provedores e, no Windows, fica na linha de comando do `hermes`, legível por
  qualquer programa da máquina. Nada de dado de operadora, pessoal ou chave (o script recusa padrões de chave,
  inclusive `api_key=`, JSON e `Bearer`, mas não reconhece dado sensível sem formato de chave).
- `--ignore-rules` não isola o `hermes -z`: a sua memória entra no prompt. O que isola é o perfil separado.
- A sondagem do modelo não prova isolamento (um modelo pode não confessar); a conferência dos arquivos é a trava.
- `hermes -z` aprova comandos sozinho; é o toolset `todo` que impede o revisor de agir. Hook ou plugin GLOBAL
  do Hermes não é barrado por este script.
- O usage-file pega troca de modelo por fallback do Hermes, não uma troca feita dentro do provedor.
- Consenso de IAs não é verdade: três podem concordar num erro, e um sozinho pode achar o erro real.
- Para calibrar o painel, plante um bug conhecido e veja quantos revisores acham.
- No Windows, prompt acima de ~30 mil caracteres não passa pela linha de comando: o script recusa e avisa.

## Verification
- Todas as respostas usadas estão `OK` no consolidado (modelo conferido) e têm nota.
- Cada achado aplicado tem arquivo:linha conferido.
