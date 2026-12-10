# 0016. Encoder biomédico (BiomedBERT) no PURE

- **Status:** Proposta
- **Data:** 2026-12-09
- **Decidido por:** proposta do Gustavo; publicar um checkpoint novo como padrão é decisão do João Victor

## Contexto

O registro [0004](0004-classificador-pure-marcadores-tipados.md) escolheu o `SpanBERT/spanbert-base-cased`, treinado em texto de domínio geral, e deixou "encoder biomédico" como variação a testar, sem comparação registrada. Os resultados publicados do BioRED (Luo et al., 2022) e o BioREx (Lai et al., 2023) usam PubMedBERT, pré-treinado em resumos do PubMed, como os que o OMAKER processa.

## Decisão

Proposta:

- Trocar o encoder do PURE por `microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext` (nome atual do PubMedBERT; licença MIT), com revisão fixa (`BIOMED_MODEL_REVISION`).
- Publicar o checkpoint treinado com ele, já calibrado, numa nova Release (por exemplo `pure-biored-v2`) e apontar o download para ela.

Já feito neste registro, sem mudar o padrão: a revisão fixa do encoder (`ENCODER_REVISIONS`) e a configuração `configs/pure_biored_biomedbert.toml`, igual à `configs/pure_biored.toml` exceto pelo encoder e pelo nome. O checkpoint grava o nome do encoder, então carregar um checkpoint com BiomedBERT não exige configuração.

## Resultado

Treino de 2026-12-08 (`runs/20261208-235330-pure-biored-biomedbert`, GPU RTX 3050 6 GB, cerca de 10 min): mesmos dados, divisão oficial do BioRED, semente e hiperparâmetros do modelo publicado; época escolhida pela validação (3 de 5).

| Medida | SpanBERT (`pure-biored-v1`) | BiomedBERT |
|---|---|---|
| Micro-F1 na validação (453 pares) | 0,743 (IC 0,701 a 0,782) | 0,796 (IC 0,759 a 0,827) |
| Micro-F1 no teste (385 pares) | 0,739 (IC 0,694 a 0,785) | 0,851 (IC 0,815 a 0,884) |
| F1 `causes` / `treats` no teste | 0,795 / 0,633 | 0,861 / 0,831 |
| Calibração: temperatura e limite | 4,33 e 0,35 | 4,31 e 0,35 (ECE de 0,161 para 0,060) |

De ponta a ponta, sistema `pure` com o NER do BC5CDR ([0014](0014-troca-do-ner-bc5cdr.md)), teste do BioRED, F1 estrito com IC 95% por bootstrap de documentos:

| Resumos | SpanBERT | BiomedBERT |
|---|---|---|
| 100 | 0,45 (0,36 a 0,53) | 0,52 (0,44 a 0,60) |
| 79, sem os vistos pelo NER (`biored_test_em_bc5cdr.txt`) | 0,40 (0,28 a 0,52) | 0,50 (0,36 a 0,61) |

Nenhuma frase do gabarito está no treino do PURE (verificação de contaminação do `e2e`).

No classificador, os intervalos não se sobrepõem: o ganho é maior que o ruído. De ponta a ponta, o ganho aparece nos dois recortes, mas os intervalos se sobrepõem, porque o gabarito tem só 164 pares.

## Alternativas consideradas

- **BioLinkBERT-base** (Apache-2.0): o preprint do PubTator 3 cita ganho com LinkBERT no BioREx. Não testado; fica como próxima variação.
- **Manter o SpanBERT**: perde 11 pontos de micro-F1 no teste sem ganho em troca.

## Consequências

### Positivas

- `treats`, a classe mais fraca, sobe de 0,633 para 0,831 no teste.
- Vocabulário do PubMed: termos como "nephrotoxicity" viram um token só, em vez de pedaços.

### Negativas e riscos

- O BiomedBERT é sem diferenciação de maiúsculas (uncased); os marcadores continuam como tokens únicos (conferido com o tokenizador).
- O checkpoint tem o mesmo tamanho (cerca de 438 MB), e a primeira carga baixa a configuração e o tokenizador do BiomedBERT, como hoje acontece com o SpanBERT.
- Trocar o padrão exige subir o checkpoint e a calibração numa Release nova e atualizar `PURE_MODEL` em `omaker/relations/download.py` com os sha256.

## Andamento

- 2026-12-09: BioLinkBERT-base (`michiyasunaga/BioLinkBERT-base`, revisão fixa, `configs/pure_biored_biolinkbert.toml`), mesmos dados e hiperparâmetros. Validação 0,785 (IC 0,744 a 0,821) e teste 0,843 (IC 0,808 a 0,878), contra 0,796 e 0,851 do BiomedBERT; `causes` / `treats` no teste 0,869 / 0,788. Empate dentro do ruído, com `treats` pior: o BiomedBERT continua a proposta (`runs/20261209-030423-pure-biored-biolinkbert`).

- 2026-12-10: cinco sementes por encoder (1, 2, 3, 4 e 42), mesma configuração. Teste: BiomedBERT 0,831 ± 0,035 (0,771 a 0,859), SpanBERT 0,729 ± 0,016 (0,710 a 0,745); validação: 0,786 ± 0,008 contra 0,732 ± 0,005. A pior semente do BiomedBERT supera a melhor do SpanBERT; o 0,851 da semente 42 fica um pouco acima da média.
- 2026-12-10: implementação pronta, junto com o registro 0014, à espera do OK do João Victor: o NER do BC5CDR como padrão (`OMAKER_NER_MODEL`, `omaker/config.py`) e o checkpoint `pure-biored-v2`, com o BiomedBERT (`omaker/relations/download.py`). O status passa a Aceita com o OK dele.

## Referências

- `omaker/domain/labels.py` (`BIOMED_MODEL_NAME`, `ENCODER_REVISIONS`), `omaker/relations/model.py`, `configs/pure_biored_biomedbert.toml`.
- Testes: `tests/test_model_revisions.py::test_pure_pins_the_biomedical_encoder_revision`, `tests/test_training.py::test_biomedbert_config_differs_from_the_spanbert_one_only_in_encoder_and_name`.
- Para reproduzir: `uv run python -m omaker.relations.train --config configs/pure_biored_biomedbert.toml`, depois `uv run python -m omaker.relations.calibration --run runs/<pasta>`. A ponta a ponta: `OMAKER_NER_MODEL=bc5cdr OMAKER_CHECKPOINT=runs/<pasta>/model.pt uv run python -m omaker.evaluation.e2e --systems pure --gold-biored [--exclude-pmids omaker/evaluation/gold/biored_test_em_bc5cdr.txt]` (o `--exclude-pmids` vem do PR #39).
- Y. Gu et al., "Domain-Specific Language Model Pretraining for Biomedical Natural Language Processing", ACM HEALTH 2021 (PubMedBERT).
- L. Luo et al., "BioRED: a rich biomedical relation extraction dataset", Briefings in Bioinformatics 2022.
