# Ficha de modelos: NER

O pipeline acha as entidades com um modelo de reconhecimento de entidades (NER) do Hugging Face, escolhido por `OMAKER_NER_MODEL` (`omaker/config.py`). As revisões são fixas (`omaker/domain/labels.py`, RNF-24).

| Campo | `d4data/biomedical-ner-all` (padrão) | `judithrosell/BC5CDR_PubMedBERT_NER` (`OMAKER_NER_MODEL=bc5cdr`) |
|---|---|---|
| Revisão | `015a4050c9ac99722e61c547aa9b4282bcbedc7f` | `50659916e648f1bff80db87000ff646d2b85f22c` |
| Licença | Apache-2.0 | MIT |
| Base e dados | DistilBERT com 84 rótulos BIO; os exemplos do cartão do modelo são casos clínicos | PubMedBERT (`microsoft/BiomedNLP-PubMedBERT-base-uncased-abstract-fulltext`) ajustado no BC5CDR (químicos e doenças, resumos do PubMed) |
| Tipos usados pelo OMAKER | `Medication`, `Disease_disorder` e `Sign_symptom`, mapeados para DRUG, DISEASE e SYMPTOM | `Chemical` para DRUG e `Disease` para DISEASE; uma doença que está na Symptom Ontology vira SYMPTOM |
| F1 de menção no teste do BioRED (100 resumos) | 0,409 (0,361 a 0,456) | 0,814 (0,777 a 0,845) |
| Idem, 79 resumos que o NER do BC5CDR não viu no treino | 0,371 (0,317 a 0,424) | 0,780 (0,734 a 0,818) |

Medida por `python -m omaker.evaluation.ner_biored`, com IC 95% por bootstrap de documentos; os 79 resumos excluem `omaker/evaluation/gold/biored_test_em_bc5cdr.txt`.

## Limitações

- **d4data:** voltado a casos clínicos, erra muito em resumos científicos (R-01).
- **BC5CDR:** só reconhece químicos e doenças. 21 resumos de teste do BioRED estão no treino ou na validação dele, então a medida justa é a dos 79 resumos.
- **Proposta pendente:** a troca do padrão para o BC5CDR está no registro [0014](../decisoes/0014-troca-do-ner-bc5cdr.md) e depende do João.
