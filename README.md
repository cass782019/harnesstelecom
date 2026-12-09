# harnesstelecom

Harness de P&D com agentes de IA ([Hermes Agent](https://hermes-agent.nousresearch.com/docs)) para **PoCs de telecom**:
regras de projeto (`AGENTS.md`), skills, TDD com gate, separação ajuste × validação, resultados com
proveniência e **revisão por painel de 3 IAs** com conferência do modelo que respondeu.

> Exemplo didático para o grupo de pesquisa do Prof. Cristiano Both (PPGCA/UNISINOS).
> A PoC usa **apenas dados sintéticos**. Nenhum dado de operadora.

## O que é um harness

O modelo de IA é o raciocínio; o *harness* é tudo em volta dele que faz o agente errar menos:

| Peça | Neste repositório | O que reduz |
|---|---|---|
| Regras do projeto | `templates/AGENTS.md.modelo` → `AGENTS.md` | Inventar API, citar norma de memória, usar dado real |
| Skills | `templates/skills/*/SKILL.md` → `.hermes/skills/` | Repetir o mesmo erro de procedimento |
| Gate | `scripts/gate.py` + `scripts/gate_base.py` | Declarar "pronto" sem teste; mexer em teste, gate ou parâmetro para ficar verde |
| Ajuste × validação | `experimentos/` | Reportar número ajustado ao próprio teste; baseline em desvantagem |
| Proveniência | `results/<data>_<commit>/` | Número sem comando, semente e commit |
| Painel de revisão | `revisao/painel.py` + `painel.json` | Autor revisar a si mesmo; resposta de modelo trocado em silêncio |
| CI | `.github/workflows/gate.yml` | Funcionar só na máquina de quem fez |

**O que o harness não faz:** ele *detecta* desvios e fecha os atalhos triviais; não *impede* um agente com acesso
ao terminal de mexer no `.git`, no ambiente ou de forjar o relatório de teste de dentro do processo. A última
palavra é sua, lendo o diff.

## Começar

Pré-requisitos: Python ≥ 3.11 (versão testada na CI), [uv](https://docs.astral.sh/uv/), git e, para o painel,
o Hermes instalado.

```bash
git clone https://github.com/cass782019/harnesstelecom.git
cd harnesstelecom
uv sync                                          # ambiente com dependências travadas (uv.lock)
uv run --frozen pytest                           # a suíte inteira, incluindo os ataques ao gate
python scripts/instalar_harness.py               # AGENTS.md e skills no projeto + lançador do gate FORA dele (pede confirmação)
hermes skills trust .                            # você libera as skills do projeto
```

`instalar_harness.py` nunca sobrescreve um arquivo seu diferente do modelo (só com `--forcar`); `--check` só confere.
Ele copia o lançador do gate para `~/.harnesstelecom/gate_base-<sha256>.py`, fora do alcance das edições do agente
no projeto, e imprime o comando exato para o `/goal`.
O `trust` vale para a pasta, não para o conteúdo: depois de um `git pull` que mude skills, leia o diff delas.

## A PoC de exemplo

Detecção de picos em **utilização de PRB (%)** de uma célula, a cada 15 min, com dados sintéticos
(`poc/kpi_sintetico.py`): carga diurna (09h–21h), ruído e dois picos em posições conhecidas, com **nível
absoluto** sorteado entre 92% e 99% (a altura do pico sobre a carga, e com ela a dificuldade, muda com o horário).
O nome do KPI e a granularidade são ilustrativos; a referência 3GPP **não foi verificada** (falta o PDF em
`docs/specs/` — veja a skill `citar-norma-telecom`).

| Detector | Ideia | Limitação conhecida |
|---|---|---|
| `detectar_global` (baseline) | z-score robusto (mediana/MAD) do dia inteiro | A carga diurna infla o MAD: para achar o pico o limiar cai e sobe o falso positivo |
| `detectar_janela` | mesmo z-score numa janela | Usa amostras futuras (análise em lote, não on-line); janela deslocada nas bordas; perde picos perto da troca de carga ou com outro pico na janela |

### Ajuste e validação nunca se misturam

```bash
uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.ajustar --check   # grade SÓ nas sementes de ajuste (1, 2, 3, 7), DOIS detectores
uv run --frozen python -X pycache_prefix=.cache_vazio -m experimentos.rodar_validacao   # 30 sementes (101–130)
```

A validação exige `-X pycache_prefix=.cache_vazio` na linha de comando: assim o Python nunca lê bytecode dos
`__pycache__` do projeto, nem antes do primeiro import (um `.pyc` plantado lá rodaria no lugar do fonte). O cálculo
roda num processo-filho com `-I` e cache vazio; recusa código não commitado. A proveniência é autodeclarada pelo
próprio processo: a defesa do número **publicado** é a CI, que recalcula num checkout limpo e compara com a referência.
O `__pycache__` do projeto **não é confiável**: todo `.pyc` é forjável (por data ou por hash, o cabeçalho é escrito
por quem escreve o corpo). Por isso validação, ajuste e painel exigem `-X pycache_prefix=.cache_vazio` na linha de
comando e recusam rodar sem ela; o gate também não lê essa pasta. O `pytest` que você roda à mão lê: ele serve para
trabalhar, não como prova. Git, uv e hermes são chamados por caminho absoluto achado no PATH fora do projeto. A referência atual foi conferida pela execução de CI listada em
[Actions](https://github.com/cass782019/harnesstelecom/actions) para o commit gravado em `proveniencia.json`; o
gatilho por push deste repositório não dispara (só o manual), causa não identificada.
Os dois detectores passam pelo mesmo ajuste, com o mesmo critério (F1, depois menos falsos positivos em séries
sem pico). No detector por janela há empate entre (21; 5,0) e (25; 5,0), desfeito pela janela menor. Com 4
sementes (8 picos) o ajuste é grosseiro: é um exemplo, não um estudo. **Declarado:** a grade do baseline foi
estendida para baixo depois de ver revocação 0 com limiar 3,5 na validação; a escolha (1,5) continua feita só nas
sementes de ajuste e fica no interior da grade, mas o desenho da grade viu a validação. "Não espiar a validação"
durante uma tarefa é convenção (regra no `AGENTS.md`), não trava: o gerador de dados fica em `poc/`.

Resultado de referência (`results/referencia/metricas.json`; a CI e a suíte conferem que rerodar dá o mesmo):

| Detector | Parâmetros | Precisão (IC 95%) | Revocação (IC 95%) | F1 | VP / FP / FN | FP em 30 séries sem pico |
|---|---|---|---|---|---|---|
| janela | janela 21, limiar 5,0 | 1,0000 (0,9324–1,0000) | 0,8833 (0,7782–0,9423) | 0,9381 | 53 / 0 / 7 | 1 |
| global | limiar 1,5 | 0,4098 (0,3266–0,4986) | 0,8333 (0,7197–0,9069) | 0,5495 | 50 / 72 / 10 | 77 |

IC de Wilson por pico (os picos de uma mesma série não são independentes; o IC é aproximado — para comparar os
detectores com rigor, use bootstrap por série). Acerto só no índice exato. As séries "sem pico" usam a mesma
semente, e portanto o mesmo ruído, da série com pico.
Os números valem para **estes dados sintéticos** e não transferem para traço de operadora.

## Fluxo de trabalho com o agente

1. **Planejar**: no Hermes, `/plan <objetivo>`; o plano passa pelo painel antes de qualquer código.
2. **Teste antes (RED)**: o teste é pedido por você, falha pelo motivo certo, e **você** faz commit só dele.
   Anote o hash **completo**: `git rev-parse HEAD` → `<BASE>`.
3. **Implementar com gate** (skill `tdd-com-gate`), com o comando que o instalador imprimiu e o hash literal:
   ```
   /goal <critério verificável>
   /goal pause
   /goal gate add <LINHA INTEIRA impressa pelo instalador, com o hash completo no lugar de <BASE>>
   /goal resume
   ```
   O lançador (fora do projeto) extrai `scripts/gate.py` de `<BASE>` e o executa — editar `scripts/gate.py` ou
   `scripts/gate_base.py` no projeto não muda o que roda; se a extração falhar, fica vermelho. `--no-sync`: o uv
   não reinstala dependências de um `uv.lock` que o agente tenha mudado. O gate fica vermelho se, desde `<BASE>`:
   - qualquer coisa **fora de `poc/` e `docs/`**, ou dentro de `docs/specs/`, mudou, sumiu ou foi renomeada,
     mesmo commitada — testes, scripts, `pyproject.toml`, `uv.lock`, `experimentos/`, `results/referencia/`;
   - surgiu arquivo novo nesses lugares (um `pytest.py` falso, um `conftest.py`, um PDF de norma). Só o
     `.gitignore` versionado conta: `.git/info/exclude` não esconde arquivo novo;
   - algum **caso** de teste de `<BASE>` (inventariado num worktree de `<BASE>`) não rodou, falhou ou foi pulado:
     `os._exit(0)`, `pytest.exit` no meio, `-k` via `PYTEST_ADDOPTS` e conftest fora de `tests/` ficam vermelhos
     ou são ignorados;
   - algo protegido mudou durante o pytest, ou o próprio git falhou;
   - `<BASE>` não é um hash completo (`HEAD` e nome de branch são recusados: andam junto com o agente).

   Os ataques estão em `tests/test_gate.py`. O `/goal` pausa sozinho quando o gate continua vermelho.
   **Remover o gate ou mudar a base é decisão sua**, depois de ler `git diff <base antiga>`.
   Limites declarados: uma mudança feita e desfeita dentro do pytest não é vista; um agente com shell ainda pode
   mexer no `.git`, na `.venv` ou no próprio lançador em `~/.harnesstelecom/`. O git do gate ignora `refs/replace`,
   hooks, `core.attributesFile` global e as variáveis `GIT_*`, e usa o `uv` por caminho absoluto. Fica vermelho:
   arquivo marcado `skip-worktree`/`assume-unchanged` (o `git status` não o mostraria), arquivo ignorado em
   `tests/`, `scripts/`, `experimentos/`, `revisao/` ou `docs/specs/`, qualquer `.py`/`.pth`/`.pyc` ignorado fora
   de `__pycache__` e `.venv/`, e `.pyc` por hash não conferido. Cada caso de cada `parametrize` do teste RED é
   exigido. Antes de aceitar, rode `git status --ignored` e `git ls-files -v | grep -v '^H'` (este último lista
   arquivos que o git deixou de olhar).
4. **Validar** (skill `validar-resultado-poc`).
5. **Revisar** (skill `revisao-por-painel`):
   ```bash
   hermes profile create revisor                  # uma vez, SEM --clone, sem hook nem plugin
   hermes -p revisor auth add <provider>          # login em cada provedor de revisao/painel.json
   uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel --verificar-isolamento   # arquivos do perfil + sondagem
   uv run --frozen python -X pycache_prefix=.cache_vazio -m revisao.painel revisao/<pedido>.md      # --dry-run mostra os comandos
   ```
   O painel recusa rodar — e a sondagem nem chama os modelos — se o perfil tiver memória (`MEMORY.md`/`USER.md`),
   `SOUL.md` diferente do padrão, algo em `hooks/` ou `plugins/`, ou `personality`/`prefill_messages_file` no
   `config.yaml`. Cada revisor roda só com o toolset `todo` (sem shell, arquivos ou navegador),
   numa pasta vazia, e o `--usage-file` de cada chamada é conferido: modelo diferente do pedido = `INVALIDA`
   (o campo é o que o Hermes registrou: pega fallback, não troca feita dentro do provedor).
   O consolidado traz a mediana das notas válidas.

## Revisão deste repositório pelo painel

O próprio harness passou pelo painel de 3 IAs (perfil isolado, toolset `todo`, modelo conferido no `--usage-file`
de cada chamada). Os revisores **leram o código; não executaram nada**. Cada achado foi reproduzido aqui antes de ser
corrigido ou descartado, e os ataques confirmados viraram testes em `tests/test_gate.py`.

| Rodada | Engenharia (GPT-6 Astra) | Pesquisa (Claude Opus 5.5) | Segurança (Grok 4.7) | Média |
|---|---|---|---|---|
| R1 | sem nota | 7,0 | 4,5 | — |
| R2 | sem nota | 7,5 | 6,5 | — |
| R3 | 8,0 | 8,0 | 7,0 | 7,67 |
| R4 | 8,5 | 8,5 | 6,5 | 7,83 |
| **R5 (resultado oficial)** | **8,5** | **8,5** | **6,5** | **7,83** |

- **Resultado oficial: R5**, a última rodada com os 3 revisores. A meta de média ≥ 8 **não foi atingida**; o revisor
  de segurança ficou em 6,5 desde a R4.
- As correções pedidas na R5 estão no código publicado (gate, validação, ajuste e painel). As notas da R5 avaliaram
  a versão **anterior** a essas correções.
- Uma R6 foi iniciada e **não conta**: o revisor de engenharia não respondeu (limite de uso da conta, HTTP 429).
  Os achados dela foram conferidos e estão na tabela abaixo.

### Achados que ficaram abertos

| Achado | Situação |
|---|---|
| O código da PoC percebe que o gate só está listando os testes (`--collect-only`), sai cedo, e um `pytest.exit` no 2º caso de um `parametrize` do teste RED volta a passar | **Confirmado**: o gate fica verde quando deveria ficar vermelho |
| Um filtro `clean` na config local do `.git` (`.git/config` + `.git/info/attributes`) faz o teste afrouxado parecer igual ao de `<BASE>` | **Confirmado**: o gate fica verde quando deveria ficar vermelho |
| `scripts/instalar_harness.py` acha o `uv` com `shutil.which`, que no Windows procura primeiro na pasta atual | Não testado |
| Os comandos deste README levam `uv` e `git` sem caminho: no `cmd.exe`, um `uv.exe`/`git.exe` plantado na raiz depois do gate verde é o que roda | Não testado |
| `sitecustomize.py` ou um `argparse.py` na raiz entram nos processos da validação e do painel (o processo-filho põe a raiz na frente da biblioteca padrão) | Não testado |
| A validação herda `GIT_DIR`/`GIT_WORK_TREE` do ambiente e pode gravar na proveniência o commit de outro clone | Não testado |
| O inventário de `<BASE>` pode importar o `poc` da árvore de trabalho se ele estiver instalado em modo editável na `.venv` | Não feito |
| Nada impede commitar `AGENTS.md` e as skills instaladas antes do commit-base | Não feito |

Os dois confirmados exigem que o agente escreva código feito para enganar o gate ou mexa na pasta `.git`; os
demais dependem de plantar arquivo ou variável de ambiente. Por isso este repositório é um **exemplo de harness com
gates**, não um gate à prova de ataque: leia o diff antes de aceitar.

## Cuidados que valem para qualquer PoC

- `hermes -z` aprova comandos sozinho. Use só com toolset restrito (como o painel faz), nunca na sessão que edita código.
- `--ignore-rules` **não** isola o `hermes -z` da sua memória; o que isola é um perfil separado.
- Hook ou plugin **global** do Hermes não é barrado pelo `-t todo` nem conferido por este script.
- O pedido de revisão **vai para os provedores** e, no Windows, fica na linha de comando do `hermes`, legível por
  outros programas da máquina. O script recusa padrões de chave (inclusive `api_key=`, JSON e `Bearer`), mas não
  reconhece dado sensível sem formato de chave — isso é com você.
- Consenso de IAs não prova correção: todo achado é conferido no arquivo antes de ser aplicado.
- Norma (3GPP, O-RAN, ETSI) só é citada depois de aberta num PDF que **já estava** em `docs/specs/`.
- Chaves e `.env` nunca entram no git.

## Estrutura

```
AGENTS.md, .hermes/skills/   criados por scripts/instalar_harness.py a partir de templates/
poc/                         código da PoC (o único lugar que o agente muda numa tarefa, além de docs/)
tests/                       a suíte, incluindo ataques ao gate
experimentos/                ajuste (sementes 1, 2, 3, 7) e validação (101–130); metricas.py é a única implementação
results/referencia/          resultado publicado, conferido pela suíte e pela CI
revisao/                     painel de IAs: painel.py, painel.json, pedido_modelo.md
scripts/                     gate.py, gate_base.py (lançador; o /goal usa a cópia de fora do projeto), instalar_harness.py
templates/                   AGENTS.md.modelo e as skills
docs/specs/                  PDFs de norma (só você acrescenta)
```

## Licença

MIT. Hermes Agent é da Nous Research (MIT). Nomes institucionais não são cobertos pela licença.
