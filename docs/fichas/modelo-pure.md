# Ficha de modelo: PURE `pure-biored-v1`

Classificador de relações publicado na Release `pure-biored-v1` e baixado no primeiro uso (`omaker/relations/download.py`).

| Campo | Valor |
|---|---|
| Tarefa | Dado uma frase e um par de entidades marcadas, classificar a relação em `treats`, `causes`, `prevents` ou `no_relation` (`REL2ID` em `omaker/domain/labels.py`) |
| Arquitetura | PURE com marcadores tipados (Zhong e Chen, 2021): marcadores de sujeito e objeto por tipo em volta das menções, encoder, concatenação dos vetores dos dois marcadores de início e uma camada linear ([0004](../decisoes/0004-classificador-pure-marcadores-tipados.md)) |
| Encoder | `SpanBERT/spanbert-base-cased`, revisão `b436fe68816aa04256692ce7e27711bf6be15513` |
| Dados de treino | BioRED, divisão oficial ([ficha](dados-biored.md)): 1.637 pares de treino, 453 de validação |
| Configuração | `configs/pure_biored.toml`: 5 épocas, AdamW com lr 2e-5 no encoder e 1e-3 no classificador, weight decay 0,01, lote 8, semente 42; época escolhida pela validação |
| Calibração | Temperatura 4,33 e limite de confiança 0,35, ajustados na validação ([0007](../decisoes/0007-calibracao-por-temperatura.md)) |
| Arquivos | `omaker_pure.pt` (cerca de 438 MB, sha256 `28d480da0038bfde17bb8037a463d1f9a90087f7fa1f835cf347c2b851504aa9`) e `omaker_pure.calibration.json` (sha256 `b1d8a41bb24837db6e0f5d7497da62598a3fab1299807ae29ca6a9857de783a7`) |
| Privacidade | O checkpoint guarda só o sha256 das frases de treino, não o texto ([0009](../decisoes/0009-checkpoint-publicado-sem-texto.md)) |

## Desempenho

**Classificador** (pares de frase do BioRED, rótulos do OMAKER, micro-F1 com IC 95% por bootstrap):

| Divisão | Micro-F1 | F1 `causes` / `treats` |
|---|---|---|
| Validação (453 pares) | 0,743 (0,701 a 0,782) | |
| Teste (385 pares) | 0,739 (0,694 a 0,785) | 0,795 / 0,633 |

**Ponta a ponta** (sistema `pure`, teste do BioRED, F1 estrito de triplas, IC 95% por bootstrap de documentos):

| NER | 100 resumos | 79 resumos que o NER do BC5CDR não viu |
|---|---|---|
| `d4data/biomedical-ner-all` (padrão) | 0,13 (0,07 a 0,19) | 0,09 (0,04 a 0,15) |
| BC5CDR | 0,45 (0,36 a 0,53) | 0,40 (0,28 a 0,52) |

O micro-F1 do classificador não se compara com os números publicados do BioRED, que avaliam relações por documento e entre conceitos (R-04).

## Uso pretendido

- Extrair relações entre fármacos, doenças e sintomas em texto biomédico em inglês, para montar ontologias OWL no OMAKER.
- Não serve para decisão clínica. As triplas são candidatas para um especialista revisar.

## Limitações

- **Rótulo sem dados de treino:** `prevents` existe no esquema, mas o BioRED não tem exemplos dele. Na prática, o modelo só aprendeu `causes`, `treats` e `no_relation`, e só entre DRUG e DISEASE.
- **Supervisão distante:** o rótulo vem do documento, não da frase (R-03).
- **Só frases:** relações que atravessam frases não são vistas.
- **Só inglês** ([0001](../decisoes/0001-pipeline-em-ingles.md)).
- **Licença do encoder:** o repositório do SpanBERT (`facebookresearch/SpanBERT`) declara a licença Creative Commons Attribution-NonCommercial 4.0. Os pesos publicados são derivados dele, então o uso comercial do checkpoint fica em dúvida (R-14).

## Candidato a substituto

O BiomedBERT (`microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext`, licença MIT) chegou a 0,851 (0,815 a 0,884) no teste e a 0,52 de ponta a ponta com o NER do BC5CDR. Ele também resolve a restrição de licença. A troca é proposta no registro [0016](../decisoes/0016-encoder-biomedico-no-pure.md) e depende de uma Release nova.
