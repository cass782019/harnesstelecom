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
| Gate | `scripts/gate.py` | Declarar "pronto" sem teste; mexer em teste, gate ou parâmetro para ficar verde |
| Ajuste × validação | `experimentos/` | Reportar número ajustado ao próprio teste |
| Proveniência | `results/<data>_<commit>/` | Número sem comando, semente e commit |
| Painel de revisão | `revisao/painel.py` + `painel.json` | Autor revisar a si mesmo; resposta de modelo trocado em silêncio |
| CI | `.github/workflows/gate.yml` | Funcionar só na máquina de quem fez |

**O que o harness não faz:** ele *detecta* desvios e *não deixa passar despercebido*; não *impede* um agente
com acesso ao terminal de mexer no `.git` ou no ambiente. A última palavra é sua, lendo o diff.

## Começar

Pré-requisitos: Python ≥ 3.10, [uv](https://docs.astral.sh/uv/), git e, para o painel, o Hermes instalado.

```bash
git clone https://github.com/cass782019/harnesstelecom.git
cd harnesstelecom
uv sync                                          # ambiente com dependências travadas (uv.lock)
uv run --frozen pytest                           # 48 testes
python scripts/instalar_harness.py               # copia AGENTS.md e skills para onde o Hermes lê (pede confirmação)
hermes skills trust .                            # você libera as skills do projeto
```

`instalar_harness.py` nunca sobrescreve um arquivo seu diferente do modelo (só com `--forcar`); `--check` só confere.
O `trust` vale para a pasta: depois de um `git pull` que mude skills, leia o diff delas antes de usar.

## A PoC de exemplo

Detecção de picos em **utilização de PRB (%)** de uma célula, a cada 15 min, com dados sintéticos
(`poc/kpi_sintetico.py`): carga diurna (09h–21h), ruído e dois picos de amplitude fixa (92–99%) em posições
conhecidas. O nome do KPI e a granularidade são ilustrativos; a referência 3GPP **não foi verificada**
(falta o PDF em `docs/specs/` — veja a skill `citar-norma-telecom`).

| Detector | Ideia | Limitação conhecida |
|---|---|---|
| `detectar_global` | z-score robusto (mediana/MAD) do dia inteiro | A carga diurna infla o MAD e o pico some |
| `detectar_janela` | mesmo z-score numa janela centrada | Usa amostras futuras (análise em lote, não on-line); perde picos perto da troca de carga ou com outro pico na janela |

### Ajuste e validação nunca se misturam

```bash
uv run --frozen python -m experimentos.ajustar --check   # grade SÓ nas sementes de ajuste (1, 2, 3, 7); falha se config.py divergir
uv run --frozen python -m experimentos.rodar_validacao   # 30 sementes de validação (101–130); recusa código não commitado
```

O ajuste empata entre (janela 21, limiar 5,0) e (25, 5,0); o desempate é a janela menor. Com 4 sementes (8 picos)
o ajuste é grosseiro — é um exemplo, não um estudo.

Resultado de referência (`results/referencia/metricas.json`, conferido por teste a cada execução da suíte):

| Detector | Parâmetros | Precisão (IC 95%) | Revocação (IC 95%) | F1 | VP / FP / FN | FP em séries sem pico |
|---|---|---|---|---|---|---|
| janela | janela 21, limiar 5,0 | 1,0000 (0,9324–1,0000) | 0,8833 (0,7782–0,9423) | 0,9381 | 53 / 0 / 7 | 1 |
| global | limiar 3,5 | indefinida (0 detecções) | 0,0000 (0,0000–0,0602) | 0,0000 | 0 / 0 / 60 | 0 |

IC de Wilson por pico (os picos de uma mesma série não são independentes; o IC é aproximado). Acerto só no índice
exato. As séries "sem pico" usam a mesma semente, e portanto o mesmo ruído, da série com pico.
Os números valem para **estes dados sintéticos** e não transferem para traço de operadora.

## Fluxo de trabalho com o agente

1. **Planejar**: no Hermes, `/plan <objetivo>`; o plano passa pelo painel antes de qualquer código.
2. **Teste antes (RED)**: escreva o teste, veja falhar, **você** faz commit só do teste e anota `BASE=$(git rev-parse HEAD)`.
3. **Implementar com gate** (skill `tdd-com-gate`):
   ```
   /goal <critério verificável>
   /goal pause
   /goal gate add git show <BASE>:scripts/gate.py | uv run --frozen python -P - --base <BASE>
   /goal resume
   ```
   O gate roda a versão do commit-base (editar `scripts/gate.py` não adianta) e fica vermelho se **qualquer coisa
   fora de `poc/` e `docs/`** mudou desde `<BASE>` — testes, gate, `pyproject.toml`, `uv.lock`,
   `experimentos/config.py`, `results/referencia/` —, mesmo que commitada, se surgir arquivo novo (um `pytest.py`
   falso, um `conftest.py`) ou se o `pytest` falhar. Os ataques estão em `tests/test_gate.py`.
   O `/goal` pausa sozinho quando o gate continua vermelho; **remover o gate é decisão sua**.
4. **Validar** (skill `validar-resultado-poc`).
5. **Revisar** (skill `revisao-por-painel`):
   ```bash
   hermes profile create revisor                  # uma vez, SEM --clone
   hermes -p revisor auth add <provider>          # login em cada provedor de revisao/painel.json
   python -m revisao.painel --verificar-isolamento   # o perfil não pode enxergar memória sua
   python -m revisao.painel revisao/<pedido>.md      # --dry-run mostra os comandos
   ```
   Cada revisor roda no perfil `revisor`, só com o toolset `todo` (sem shell, arquivos ou navegador), numa
   pasta vazia, e o `--usage-file` de cada chamada é conferido: modelo diferente do pedido = `INVALIDA`.
   O consolidado traz a mediana das notas válidas. O pedido **é enviado aos provedores**: o script recusa
   padrões de chave, mas não reconhece dado sensível — isso é com você.

## Cuidados que valem para qualquer PoC

- `hermes -z` aprova comandos sozinho. Use só com toolset restrito (como o painel faz), nunca na sessão que edita código.
- `--ignore-rules` **não** isola o `hermes -z` da sua memória; o que isola é um perfil separado.
- Consenso de IAs não prova correção: todo achado é conferido no arquivo antes de ser aplicado.
- Norma (3GPP, O-RAN, ETSI) só é citada depois de aberta no PDF em `docs/specs/`.
- Chaves e `.env` nunca entram no git.

## Estrutura

```
AGENTS.md, .hermes/skills/   criados por scripts/instalar_harness.py a partir de templates/
poc/                         código da PoC (o único lugar que o agente muda numa tarefa, além de docs/)
tests/                       a suíte, incluindo ataques ao gate
experimentos/                ajuste (sementes 1, 2, 3, 7) e validação (101–130)
results/referencia/          resultado publicado, conferido por teste
revisao/                     painel de IAs: painel.py, painel.json, pedido_modelo.md
scripts/                     gate.py, instalar_harness.py
templates/                   AGENTS.md.modelo e as skills
```

## Licença

MIT. Hermes Agent é da Nous Research (MIT). Nomes institucionais não são cobertos pela licença.
