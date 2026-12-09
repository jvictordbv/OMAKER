# 0017. BC5CDR somado ao treino do PURE

- **Status:** Descartada
- **Data:** 2026-12-09
- **Decidido por:** Gustavo, pelo resultado medido; a proposta de treinar com corpora do BigBio é do João Victor

## Contexto

O João Victor propôs usar os corpora do BigBio (Fries et al., 2022) para ampliar o treino do classificador de relações, hoje treinado só no BioRED (750 pares `causes`, 472 `treats`, 415 `no_relation` no treino). Dos corpora citados, o único que casa com os tipos do OMAKER sem mudar o escopo é o BC5CDR: química e doença, com a relação CID (substância que induz a doença), que corresponde a `causes`. ChemProt, DDI e GAD exigiriam genes ou pares droga com droga.

O BC5CDR não anota tratamento. Um par sem CID pode ser um tratamento, então seus pares sem relação não são negativos confiáveis.

## Decisão

Não somar o BC5CDR ao treino do PURE. O mecanismo fica no código como opção desligada (`extra_corpora`, MOD-30 e MOD-31), para reproduzir este resultado e para a variação em duas etapas descrita abaixo.

## Resultado

Treinos de 2026-12-09, BiomedBERT ([0016](0016-encoder-biomedico-no-pure.md)), mesma semente e hiperparâmetros, divisão oficial do BioRED. Do BC5CDR (revisão fixa do espelho do BigBio, treino, validação e teste somados) entram 1.434 resumos; 66 ficaram de fora por estarem na validação ou no teste do BioRED. Época escolhida pela validação.

| Medida | Só BioRED | + BC5CDR, só CID (4.185 `causes`) | + BC5CDR, CID e sem relação (+6.691 `no_relation`) |
|---|---|---|---|
| Micro-F1 na validação (453 pares) | 0,796 (IC 0,759 a 0,827) | 0,752 (IC 0,712 a 0,790) | 0,646 (IC 0,595 a 0,692) |
| Micro-F1 no teste (385 pares) | 0,851 (IC 0,815 a 0,884) | 0,807 (IC 0,766 a 0,848) | 0,711 (IC 0,657 a 0,758) |
| F1 `causes` / `treats` no teste | 0,861 / 0,831 | 0,824 / 0,766 | 0,854 / 0,238 |
| Precisão de `causes` na validação | 0,671 | 0,583 | 0,682 |

As duas variantes ficam abaixo do treino só com o BioRED, nas duas divisões. Leitura:

- **Só CID:** o treino passa a ter 6,6 vezes mais `causes` do que antes, e o modelo prevê `causes` demais (a precisão cai). A CID também é mais estreita que a `Positive_Correlation` do BioRED, que o OMAKER lê como `causes`: os dois rótulos não são a mesma coisa.
- **Com os pares sem relação:** `treats` cai para 0,238, porque muitos desses pares são tratamentos rotulados como "sem relação".

## Alternativas consideradas

- **Treino em duas etapas** (BC5CDR primeiro, depois ajuste fino só no BioRED): é a forma usual de aproveitar um corpus com rótulos diferentes. Exige iniciar o treino a partir de um checkpoint, o que o `train.py` ainda não faz. Fica como próxima variação.
- **Subamostrar o BC5CDR** até a proporção do BioRED: reduz o desequilíbrio, mas não a diferença entre CID e `Positive_Correlation`.
- **Usar o carregador do BigBio** (`datasets.load_dataset("bigbio/bc5cdr")`): o repositório ainda depende de script de carga, que o `datasets` 4 não executa. O zip original do mesmo repositório é lido pelo leitor PubTator do projeto.

## Consequências

### Positivas

- O checkpoint e a configuração padrão não mudam.
- O leitor PubTator passa a aceitar o formato do BC5CDR e fica com o separador de identificadores por corpus, o que já serve à camada de corpora planejada.
- Somar um corpus externo sempre tira os resumos da validação e do teste do BioRED, e o manifesto registra quantos.

### Negativas e riscos

- Um corpus a mais só ajuda se os rótulos tiverem o mesmo significado. Corpora rotulados automaticamente (GAD, EU-ADR) teriam o mesmo problema, maior.

## Andamento

- 2026-12-09: treino em duas etapas (`configs/pure_biored_duas_etapas.toml` com `--init-checkpoint`): ajuste fino só no BioRED a partir dos pesos de um treino com BioRED + BC5CDR.
  - A partir do treino com CID e pares sem relação: validação 0,774 (IC 0,732 a 0,812), teste 0,811 (IC 0,770 a 0,850), `treats` 0,685 no teste (`runs/20261209-031647-pure-biored-duas-etapas`).
  - A partir do treino só com CID: a execução parou na terceira época, sem mensagem de erro, com validação de 0,779 e 0,770 nas duas primeiras (`runs/20261209-031331-pure-biored-duas-etapas`, retomável com `--resume`).
  - Nenhuma passa os 0,796 de validação do BiomedBERT treinado só no BioRED. A decisão continua Descartada.

## Referências

- `omaker/relations/bc5cdr.py`, `omaker/relations/train.py` (`_with_extra_corpora`), `configs/pure_biored_bc5cdr.toml`, `configs/pure_biored_bc5cdr_negativos.toml`.
- Para reproduzir: `uv run python -m omaker.relations.bc5cdr --download`, depois `uv run python -m omaker.relations.train --config configs/pure_biored_bc5cdr.toml` (ou `pure_biored_bc5cdr_negativos.toml`).
- J. Li et al., "BioCreative V CDR task corpus: a resource for chemical disease relation extraction", Database 2016.
- J. A. Fries et al., "BigBIO: A Framework for Data-Centric Biomedical Natural Language Processing", NeurIPS 2022 Datasets and Benchmarks.
