# Ficha de dados: BioRED

| Campo | Valor |
|---|---|
| Referência | L. Luo et al., "BioRED: a rich biomedical relation extraction dataset", Briefings in Bioinformatics, 2022 |
| Origem | `https://ftp.ncbi.nlm.nih.gov/pub/lu/BioRED/BIORED.zip` (NCBI), baixado por `python -m omaker.relations.biored --download` |
| Versão usada | Arquivos `Train.PubTator`, `Dev.PubTator` e `Test.PubTator`; sha256 dos três concatenados `c82775be77f4853ca256f3bef47ad1980d06397e28825c274f9d6fed7b9f2ded` (gravado em cada manifesto de divisão) |
| Licença | Não declarada pelo NCBI. Por isso o checkpoint publicado não carrega as frases de treino ([0009](../decisoes/0009-checkpoint-publicado-sem-texto.md)) |
| Idioma e domínio | Inglês; resumos do PubMed |
| No repositório | Não versionado (`data/` está no `.gitignore`) |

## Conteúdo

Checagem de `python -m omaker.corpora.integrity`:

| Divisão oficial | Resumos | Menções | Relações (por documento) |
|---|---|---|---|
| Treino | 400 | 13.351 | 4.178 |
| Validação | 100 | 3.533 | 1.162 |
| Teste | 100 | 3.535 | 1.163 |

Avisos conhecidos: 4 relações de um gene com ele mesmo (3 no treino, 1 na validação), fora dos pares químico e doença.

## Uso no OMAKER

- **Conversão** (`omaker/relations/biored.py`, [0005](../decisoes/0005-biored-como-dados-de-treino.md)):
  - `ChemicalEntity` vira DRUG e `DiseaseOrPhenotypicFeature` vira DISEASE;
  - `Positive_Correlation` vira `causes` e `Negative_Correlation` vira `treats`;
  - cada par químico e doença na mesma frase gera um exemplo;
  - par com relação de outro tipo é descartado; par sem relação vira `no_relation`.
- **Pares por divisão:**

  | Divisão | `causes` | `treats` | `no_relation` | Total |
  |---|---|---|---|---|
  | Treino | 750 | 472 | 415 | 1.637 |
  | Validação | 167 | 130 | 156 | 453 |
  | Teste | 170 | 80 | 135 | 385 |

- **Avaliação de ponta a ponta:** o teste oficial é o gabarito ([0006](../decisoes/0006-avaliacao-com-teste-do-biored.md), `omaker/evaluation/biored_gold.py`).

## Sobreposição com outros corpora

- 34 resumos de teste do BioRED também estão no BC5CDR. Desses, 21 estão no treino ou na validação do BC5CDR, em que o NER opcional foi treinado.
- A lista dos 21 fica em `omaker/evaluation/gold/biored_test_em_bc5cdr.txt` e é conferida no CI.
- As avaliações sem vazamento usam `--exclude-pmids` com essa lista.
- O treino recusa qualquer resumo em mais de uma divisão (MOD-29) e tira de corpora extras os resumos da validação e do teste (MOD-31).

## Limitações

- **Supervisão distante (R-03):** o rótulo vem do documento, então uma frase que cita os dois conceitos pode não afirmar a relação.
- **Rótulos aproximados:** `Negative_Correlation` é uma aproximação de `treats`, e não há exemplos de `prevents` nem de pares doença e sintoma.
- **Conferência manual pendente:** a amostra de 100 pares (`--review-sample 100`) ainda não foi conferida.
