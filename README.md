# harnesstelecom

Harness de P&D com agentes de IA ([Hermes Agent](https://hermes-agent.nousresearch.com/docs)) para **PoCs de telecom**:
regras de projeto (`AGENTS.md`), skills, TDD com gate que o agente não burla, separação ajuste × validação,
resultados com proveniência e **revisão por painel de 3 IAs** com conferência do modelo que respondeu.

> Exemplo didático do grupo de pesquisa do Prof. Cristiano Both (PPGCA/UNISINOS).
> A PoC usa **apenas dados sintéticos**. Nenhum dado de operadora.

## O que é um harness

O modelo de IA é o raciocínio; o *harness* é tudo em volta dele que faz o agente errar menos:

| Peça | Neste repositório | O que evita |
|---|---|---|
| Regras do projeto | `templates/AGENTS.md.modelo` → `AGENTS.md` | Agente inventar API, citar norma de memória, usar dado real |
| Skills | `templates/skills/*/SKILL.md` → `.hermes/skills/` | Repetir o mesmo erro de procedimento |
| Gate | `scripts/gate.py` | Declarar "pronto" sem teste, ou enfraquecer o teste para ficar verde |
| Ajuste × validação | `experimentos/config.py` | Reportar número ajustado ao próprio teste |
| Proveniência | `results/<data>_<commit>/` | Número sem comando, semente e commit |
| Painel de revisão | `revisao/painel.py` + `painel.json` | Autor revisar a si mesmo; resposta de modelo trocado em silêncio |
| CI | `.github/workflows/gate.yml` | Funcionar só na máquina de quem fez |

## Começar

Pré-requisitos: Python ≥ 3.10, [uv](https://docs.astral.sh/uv/), git e, para o painel, o Hermes instalado com login
em três provedores (veja o tutorial de instalação do grupo).

```bash
git clone https://github.com/cass782019/harnesstelecom.git
cd harnesstelecom
uv sync                                   # ambiente com dependências travadas (uv.lock)
uv run pytest                             # 25 testes
python scripts/instalar_harness.py        # copia AGENTS.md e skills para onde o Hermes lê (pede confirmação)
hermes skills trust .                     # você libera as skills do projeto
```

`instalar_harness.py` nunca sobrescreve um arquivo seu diferente do modelo (só com `--forcar`);
`--check` só confere.

## A PoC de exemplo

Detecção de picos em **utilização de PRB (%)** de uma célula, amostrada a cada 15 min, com dados sintéticos
(`poc/kpi_sintetico.py`): carga diurna, ruído e dois picos em posições conhecidas (gabarito).

| Detector | Ideia | Limitação |
|---|---|---|
| `detectar_global` | z-score robusto (mediana/MAD) do dia inteiro | A carga diurna infla o MAD e o pico some |
| `detectar_janela` | mesmo z-score numa janela centrada | Usa amostras futuras: análise em lote, não on-line |

### Ajuste e validação nunca se misturam

```bash
python -m experimentos.ajustar            # busca janela/limiar SÓ nas sementes de ajuste (1, 2, 3, 7)
python -m experimentos.rodar_validacao    # avalia nas 30 sementes de validação (101–130)
```

Resultado de referência (`results/referencia/metricas.json`, conferido por teste a cada execução da suíte):

| Detector | Parâmetros | Precisão | Revocação | VP / FP / FN | FP em séries sem pico |
|---|---|---|---|---|---|
| janela | janela 21, limiar 5,0 | 1,0000 | 0,8833 | 53 / 0 / 7 | 1 |
| global | limiar 3,5 | 0,0000 | 0,0000 | 0 / 0 / 60 | 0 |

Os números valem para **estes dados sintéticos**. Não transferem para traço de operadora.

## Fluxo de trabalho com o agente

1. **Planejar**: no Hermes, `/plan <objetivo>`; o plano vai para o painel antes de qualquer código.
2. **Teste antes (RED)**: escreva o teste, veja falhar, faça commit só do teste.
3. **Implementar com gate** (skill `tdd-com-gate`):
   ```
   /goal <critério verificável>
   /goal pause
   /goal gate add python scripts/gate.py
   /goal resume
   ```
   O gate fica vermelho se `tests/` mudou desde o último commit ou se o `pytest` falha.
   O `/goal` pausa sozinho após 20 turnos ou 3 falhas do gate.
4. **Validar** (skill `validar-resultado-poc`): `python -m experimentos.rodar_validacao`.
5. **Revisar** (skill `revisao-por-painel`): copie `revisao/pedido_modelo.md`, cole o artefato e rode
   ```bash
   python -m revisao.painel revisao/<pedido>.md          # --dry-run mostra os comandos
   ```
   Cada revisor roda com `hermes -z` **sem ferramentas** (`-t todo`), **sem memória nem AGENTS.md**
   (`--ignore-rules`) e numa pasta vazia. O `--usage-file` de cada um é conferido: se respondeu um modelo
   diferente do pedido (fallback), a resposta sai `INVALIDA`. O `CONSOLIDADO.md` traz a mediana das notas válidas.
   Edite `revisao/painel.json` com os modelos que você tem.

## Regras que valem para qualquer PoC do grupo

- Consenso de IAs não prova correção: todo achado é conferido no arquivo antes de ser aplicado.
- Norma (3GPP, O-RAN, ETSI) só é citada depois de aberta no PDF em `docs/specs/` (skill `citar-norma-telecom`).
- `hermes -z` executa comandos sem pedir aprovação: o painel roda os revisores sem ferramentas por isso.
- Chaves e `.env` nunca entram no git (`.gitignore`).

## Estrutura

```
AGENTS.md, .hermes/skills/   criados por scripts/instalar_harness.py a partir de templates/
poc/                         código da PoC (gerador sintético e detectores)
tests/                       o gate: suíte que o agente não pode alterar sem você
experimentos/                ajuste (sementes 1, 2, 3, 7) e validação (101–130)
results/referencia/          resultado publicado, conferido por teste
revisao/                     painel de IAs: painel.py, painel.json, pedido_modelo.md
scripts/                     gate.py, instalar_harness.py
templates/                   AGENTS.md.modelo e as skills
```

## Licença

MIT. Hermes Agent é da Nous Research (MIT). Nomes institucionais não são cobertos pela licença.
