# Ficha de dados: BC5CDR

| Campo | Valor |
|---|---|
| Referência | J. Li et al., "BioCreative V CDR task corpus: a resource for chemical disease relation extraction", Database, 2016 |
| Origem | `CDR_Data.zip` (CDR.Corpus.v010516) do repositório `bigbio/bc5cdr` no Hugging Face, revisão `6ba1463320d003e8232dfa0c3ee9aaa2559998ec`, baixado por `python -m omaker.relations.bc5cdr --download` |
| Integridade | sha256 do zip `0a359a7f038d283a7b05b084fa73de014e7410e1f5d7034bf3fd01f016fc2444`, conferido no download |
| Licença | Marcada como "other" no repositório do BigBio; os termos são os do BioCreative V |
| Idioma e domínio | Inglês; resumos do PubMed |
| No repositório | Não versionado (`data/` está no `.gitignore`) |

## Conteúdo

| Divisão | Resumos | Menções | Relações CID |
|---|---|---|---|
| Treino | 500 | 9.385 | 1.038 |
| Validação | 500 | 9.591 | 1.012 |
| Teste | 500 | 9.809 | 1.066 |

Avisos conhecidos: 226 menções sem id de conceito (`-1`), em 100 resumos.

## Uso no OMAKER

- **NER opcional:** `judithrosell/BC5CDR_PubMedBERT_NER` (`OMAKER_NER_MODEL=bc5cdr`) foi treinado nesse corpus. Ver [modelos de NER](modelos-ner.md).
- **Dado extra de treino do PURE** (`extra_corpora = ["bc5cdr"]`), desligado por padrão:
  - mapeamento: `Chemical` vira DRUG, `Disease` vira DISEASE e `CID` vira `causes`;
  - somado ao BioRED, piorou o classificador, e o treino em duas etapas também não superou o treino só no BioRED ([0017](../decisoes/0017-bc5cdr-somado-ao-treino-do-pure.md)).

## Limitações

- **Sem tratamento anotado:** um par sem CID pode ser um tratamento, então os pares sem relação não são negativos confiáveis.
- **CID não equivale à `Positive_Correlation` do BioRED:** CID é mais estreita.
- **Sobreposição com o BioRED:** 34 resumos de teste do BioRED estão aqui (ver [BioRED](dados-biored.md)).
