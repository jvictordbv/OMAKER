# 0018. Ligação dos nomes ao MeSH

- **Status:** Aceita como opção desligada; ligar por padrão depende do João Victor
- **Data:** 2026-12-12
- **Decidido por:** Gustavo (implementar como opção)

## Contexto

O mesmo conceito aparece no texto com vários nomes ("type 2 diabetes", "T2D"), e cada nome virava um indivíduo separado na ontologia. Os fatos ficavam repetidos, e nada no arquivo dizia a que conceito de um vocabulário da área o indivíduo corresponde.

## Decisão

Com `OMAKER_LINKING=mesh`, procurar cada nome num dicionário do MeSH 2026 que vai junto com o programa. Os nomes do mesmo conceito viram um indivíduo só, com o código do MeSH e os outros nomes como sinônimos (requisitos ENT-16, ENT-17, ONT-18, ATU-11 e CFG-14). O padrão continua `off`, e nele nada muda.

A busca usa só regras: nome igual (sem maiúsculas, acentos e pontuação), sigla definida no próprio texto, plural e outra ordem das palavras. Nome que não está no dicionário fica como está, sem palpite.

O dicionário (`omaker/resources/mesh.tsv.gz`, 1,2 MB) é gerado por `python -m omaker.nlp.mesh_build`, só com arquivos do MeSH.

## Resultado

Medido com o NER do BC5CDR e o PURE com BiomedBERT, com as regras escolhidas na validação. O teste do BioRED já tinha sido usado em medições anteriores, então não é um conjunto nunca visto.

| Medida | Validação (100 resumos) | Teste (100 resumos) |
|---|---|---|
| Nomes juntados corretamente, dos que o gabarito permite conferir | 63 de 64 | 74 de 74 |
| Pares de nomes iguais que foram juntados | 36% | 43% |
| Indivíduos, antes e depois | 817 e 748 | 850 e 777 |
| Indivíduos com código | 55% | 54% |
| F1 das relações sem ligação, contagem oficial | 0,521 | 0,544 |
| F1 das relações com ligação, contagem oficial | 0,524 | 0,556 |
| Intervalo de 95% da diferença | -0,011 a 0,015 | -0,005 a 0,028 |

Leitura:

- As junções são confiáveis, e o ganho certo é na ontologia: menos indivíduos repetidos e um código para conferir.
- Nas relações, a diferença do F1 pode ser zero nas duas divisões. Não dá para afirmar que a ligação melhora a extração.
- Mais da metade dos pares de nomes iguais ainda fica separada. A regra prefere deixar separado a juntar errado.

## Alternativas consideradas

- **Somar ao dicionário os nomes anotados no BioRED Train e no BC5CDR** (2.665 nomes): junta mais (49% e 54% dos pares iguais) e chega a 0,564 de F1 no teste, mas a 0,519 na validação. Ficou de fora porque o BioRED não tem licença declarada, e o projeto não publica conteúdo dele ([0009](0009-checkpoint-publicado-sem-texto.md)).
- **MeSH inteiro, com os compostos suplementares** (786 mil nomes, 12 MB): liga mais químicos (83% contra 73% das menções anotadas na validação), mas o F1 das relações na validação foi o mesmo.
- **Modelo de similaridade, como o SapBERT:** acha nomes parecidos que as regras não acham, mas também junta conceitos vizinhos, e exige baixar outro modelo. Fica para depois.
- **Serviço na internet (por exemplo, a API do UMLS):** o OMAKER funciona sem internet, e o texto do usuário não deve sair da máquina.

## Consequências

- Juntar um sintoma com uma doença deixa o indivíduo com um tipo só. Por isso pode aparecer uma relação `causes` entre duas doenças, que sem a ligação não aparece (nenhum caso nos 200 resumos medidos). `treats` e `prevents` continuam saindo só de fármacos.
- A cada ano o MeSH muda. Para atualizar, é preciso gerar o dicionário de novo e trocar o ano no cabeçalho.
- O MeSH é da National Library of Medicine dos Estados Unidos, que permite a redistribuição com a fonte e a versão informadas. As duas estão na primeira linha do arquivo. A NLM não endossa o OMAKER.
