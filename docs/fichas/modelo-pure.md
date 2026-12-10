# Ficha de modelo: PURE `pure-biored-v2`

Classificador de relações publicado na Release `pure-biored-v2` e baixado no primeiro uso (`omaker/relations/download.py`). Substitui o `pure-biored-v1` (SpanBERT), descrito no fim desta ficha.

| Campo | Valor |
|---|---|
| Tarefa | Dado uma frase e um par de entidades marcadas, classificar a relação em `treats`, `causes`, `prevents` ou `no_relation` (`REL2ID` em `omaker/domain/labels.py`) |
| Arquitetura | PURE com marcadores tipados (Zhong e Chen, 2021): marcadores de sujeito e objeto por tipo em volta das menções, encoder, concatenação dos vetores dos dois marcadores de início e uma camada linear ([0004](../decisoes/0004-classificador-pure-marcadores-tipados.md)) |
| Encoder | `microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext` (PubMedBERT), revisão `e1354b7a3a09615f6aba48dfad4b7a613eef7062`, licença MIT ([0016](../decisoes/0016-encoder-biomedico-no-pure.md)) |
| Dados de treino | BioRED, divisão oficial ([ficha](dados-biored.md)): 1.637 pares de treino, 453 de validação |
| Configuração | `configs/pure_biored_biomedbert.toml`: 5 épocas, AdamW com lr 2e-5 no encoder e 1e-3 no classificador, weight decay 0,01, lote 8, semente 42; época escolhida pela validação (a 3) |
| Calibração | Temperatura 4,31 e limite de confiança 0,35, ajustados na validação; ECE de 0,161 para 0,060 ([0007](../decisoes/0007-calibracao-por-temperatura.md)) |
| Arquivos | `omaker_pure.pt` (cerca de 443 MB, sha256 `ee1cc1a1d885b5404a7d2413e8ab9a6ee3cee8644a173be0f91d7a918999fbe1`) e `omaker_pure.calibration.json` (sha256 `522bcaed5a28bdc55e649502b5d0be614672ec8553e6be466e77fb7cc278cbc4`); gravado localmente como `omaker_pure_v2.pt` |
| Privacidade | O checkpoint guarda só o sha256 das frases de treino, não o texto ([0009](../decisoes/0009-checkpoint-publicado-sem-texto.md)) |

## Desempenho

**Classificador** (pares de frase do BioRED, rótulos do OMAKER, micro-F1 com IC 95% por bootstrap):

| Divisão | Micro-F1 | F1 `causes` / `treats` |
|---|---|---|
| Validação (453 pares) | 0,796 (0,759 a 0,827) | |
| Teste (385 pares) | 0,851 (0,815 a 0,884) | 0,861 / 0,831 |

Variação entre sementes (5 treinos com a mesma configuração, sementes 1, 2, 3, 4 e 42): micro-F1 no teste 0,831 ± 0,035 (0,771 a 0,859), contra 0,729 ± 0,016 (0,710 a 0,745) do SpanBERT. O modelo publicado é o da semente 42. A variação vem sobretudo de `treats` e da época escolhida pela validação.

**Ponta a ponta** (sistema `pure`, NER do BC5CDR, teste do BioRED, F1 estrito de triplas, IC 95% por bootstrap de documentos):

| Resumos | F1 |
|---|---|
| 100 | 0,52 (0,44 a 0,60) |
| 79 que o NER do BC5CDR não viu | 0,50 (0,36 a 0,61) |

O micro-F1 do classificador não se compara com os números publicados do BioRED, que avaliam relações por documento e entre conceitos (R-04).

## Uso pretendido

- Extrair relações entre fármacos, doenças e sintomas em texto biomédico em inglês, para montar ontologias OWL no OMAKER.
- Não serve para decisão clínica. As triplas são candidatas para um especialista revisar.

## Limitações

- **Rótulo sem dados de treino:** `prevents` existe no esquema, mas o BioRED não tem exemplos dele. Na prática, o modelo só aprendeu `causes`, `treats` e `no_relation`, e só entre DRUG e DISEASE.
- **Supervisão distante:** o rótulo vem do documento, não da frase (R-03).
- **Só frases:** relações que atravessam frases não são vistas.
- **Só inglês** ([0001](../decisoes/0001-pipeline-em-ingles.md)).

## Modelo anterior: `pure-biored-v1`

Ajuste fino do `SpanBERT/spanbert-base-cased` (revisão `b436fe68816aa04256692ce7e27711bf6be15513`), com a mesma configuração (`configs/pure_biored.toml`). Micro-F1 0,743 (0,701 a 0,782) na validação e 0,739 (0,694 a 0,785) no teste; de ponta a ponta, 0,13 com o NER `d4data` e 0,45 com o do BC5CDR. O repositório do SpanBERT declara a licença Creative Commons Attribution-NonCommercial 4.0, o que deixava em dúvida o uso comercial do checkpoint (R-14). Arquivo local `omaker_pure.pt`, sha256 `28d480da0038bfde17bb8037a463d1f9a90087f7fa1f835cf347c2b851504aa9`; depois que o v2 é baixado, ele é apagado da pasta, só se o sha256 conferir (`PREVIOUS_MODELS` em `omaker/relations/download.py`).
