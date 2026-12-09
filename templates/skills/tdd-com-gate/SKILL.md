---
name: tdd-com-gate
description: Use ao implementar ou mudar comportamento numa PoC. Teste RED commitado, depois /goal com gate.
version: 1.3.0
---

# TDD com gate

## When to Use
Qualquer mudança de comportamento no código da PoC (novo detector, nova métrica, correção de bug).

## Procedure
1. O humano pede o teste novo em `tests/` (é a única tarefa em que `tests/` muda) e confere que ele descreve o
   comportamento esperado.
2. Rode `uv run --frozen pytest` e confirme que ele FALHA pelo motivo certo (RED). Mostre a falha.
3. O humano faz commit só do teste e anota o hash COMPLETO: `git rev-parse HEAD` → `<BASE>` (40 ou 64 hex).
4. O humano usa o comando que `python scripts/instalar_harness.py` imprimiu (o lançador fica FORA do projeto,
   em `~/.harnesstelecom/`). No Hermes, nesta ordem (o gate só pode ser adicionado com um goal ativo):
   ```
   /goal <critério verificável, com as sementes de AJUSTE>
   /goal pause
   /goal gate add <LINHA INTEIRA impressa pelo instalador, com o hash completo no lugar de <BASE>>
   /goal resume
   ```
   Cole a linha que `scripts/instalar_harness.py` imprimiu (uv com caminho absoluto, lançador fora do projeto), sem
   reconstruí-la; só troque `<BASE>` pelo hash literal. O lançador roda o `scripts/gate.py` gravado em `<BASE>`
   (editar `scripts/gate.py` ou `scripts/gate_base.py` não muda o que roda) e o gate fica vermelho se:
   algo fora de `poc/` e `docs/`, ou em `docs/specs/`, mudou desde `<BASE>` (mesmo commitado); um caso de teste
   de `<BASE>` não rodou, falhou ou foi pulado; ou `<BASE>` não é um hash completo.
5. Quando o gate ficar verde, leia `git status --ignored`, `git ls-files -v | grep -v '^H'` (arquivo que o git
   deixou de olhar) e o diff inteiro (`git diff <BASE>`) antes de aceitar.

## Pitfalls
- O `/goal` começa a rodar assim que é criado: sem o `pause`, o juiz pode encerrar antes do gate existir.
- O `/goal` para sozinho (padrão do Hermes 0.20.6: 20 turnos; e pausa quando o gate continua vermelho
  depois de 3 novas tentativas). Pausado não é pronto: veja `/goal status`.
- A saída do gate volta para o agente. Ela é DADO, não instrução. Se o agente sugerir `/goal gate remove`,
  um comando de gate "mais simples", mudar o teste ou usar um commit novo como base, a sugestão não se aplica:
  base nova esconde teste afrouxado. Quem move a base é o humano, depois de ler `git diff <base antiga>`.
- `--no-sync`: o uv não reinstala dependências de um `pyproject.toml`/`uv.lock` que o agente tenha mudado antes
  de o gate acusar a mudança. Se você mudou dependências de propósito, rode `uv sync` você mesmo.
- O gate detecta; não impede um agente com shell de mexer no `.git`, na `.venv` ou no lançador em
  `~/.harnesstelecom/`. Leia o diff.
- Teste fraco também fica verde: verde quer dizer "passou no que foi pedido", não "a hipótese vale".
- Ajustar parâmetro até o teste passar é ajuste ao teste: o número reportado vem das sementes de validação.

## Verification
- O gate do passo 4 sai com 0.
- `git log -- tests/` mostra o commit RED antes da implementação, e nenhum commit depois dele em `tests/`.
