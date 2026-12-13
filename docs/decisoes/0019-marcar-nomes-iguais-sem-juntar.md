# 0019. Marcar os nomes iguais em vez de juntar, ligado por padrão

- **Status:** Aceita
- **Data:** 2026-12-12
- **Decidido por:** João Victor (ligar, sem perder nenhum nome) e Gustavo

## Contexto

O registro [0018](0018-ligacao-dos-nomes-ao-mesh.md) trouxe a ligação ao MeSH como opção desligada. Ela juntava os nomes do mesmo conceito num indivíduo só, e os outros nomes viravam sinônimos. Ao revisar, o João Victor pediu que nenhuma palavra da ontologia se perca: quem usa o programa decide o que apagar, e o programa só mostra o que é a mesma coisa. Com essa condição, ele prefere a ligação ligada.

## Decisão

- Todo nome continua sendo um indivíduo, e nenhuma relação muda.
- Cada nome achado no dicionário recebe o código do MeSH (`oboInOwl:hasDbXref`).
- Os nomes do mesmo conceito são marcados com `owl:sameAs`.
- Um sintoma e uma doença com o mesmo código ficam só com o código em comum. O OMAKER declara as duas classes disjuntas, e `owl:sameAs` entre elas deixaria a ontologia inconsistente. O mesmo vale para quaisquer classes disjuntas.
- A ligação passa a ser o padrão. Dá para desligar na tela de Configurações ou com `OMAKER_LINKING=off`.

O dicionário e as regras de busca do registro 0018 continuam iguais.

## Resultado

Medido com o NER do BC5CDR e o PURE com BiomedBERT, nos mesmos resumos do registro 0018.

| Medida | Validação (100 resumos) | Teste (100 resumos) |
|---|---|---|
| Resumos com as mesmas relações de antes | 100 | 100 |
| Nomes com código | 477 de 816 (58%) | 490 de 847 (58%) |
| Marcas certas, das que o gabarito permite conferir | 62 de 63 | 72 de 72 |
| Pares com o mesmo código e sem marca, por serem sintoma e doença | 1 | 0 |

Conferido com o HermiT: a ontologia com as marcas é consistente, inclusive depois de gravar, reler e atualizar. Forçar a marca entre um sintoma e uma doença a deixa inconsistente.

## Alternativas consideradas

- **Juntar os nomes** (registro 0018): deixa a ontologia menor, mas tira nomes da vista de quem revisa, e desfazer uma junção errada dá trabalho.
- **Só uma anotação, sem efeito lógico:** nunca causa inconsistência, mas o raciocinador não saberia que um fato sobre "T2D" também vale para "type 2 diabetes".

## Consequências

- Com o Java disponível, o HermiT copia para cada nome as relações dos outros nomes do mesmo conceito. O arquivo final pode ter mais relações do que o log mostra.
- A ontologia não fica menor. Quem quiser um nome só por conceito apaga os outros no Protégé.
- A extração ganha o tempo de leitura do dicionário, cerca de um segundo na primeira vez.
