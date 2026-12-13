# Configuração

## Propósito

Concentrar num só lugar o que muda o comportamento do OMAKER sem mudar o código: variáveis de ambiente para o motor, o treino e a avaliação (`omaker/config.py`), e preferências da interface gravadas pelo próprio programa. As variáveis são lidas na hora do uso, e um valor errado só falha onde é usado.

## Requisitos

### Requisito: Leitura na hora do uso (CFG-01)

O sistema DEVE ler as variáveis de ambiente no momento em que cada valor é usado, e não na importação dos módulos, de modo que uma mudança feita depois de importar o programa seja vista.

Fonte: `omaker/config.py` ; Verificado por: `tests/test_config.py::test_env_change_after_import_is_seen`

#### Cenário: endereço mudado depois da importação

- **DADO** o programa já importado
- **QUANDO** `OLLAMA_HOST` passa a ser `http://outra-maquina:11434` e um cliente do Ollama é criado
- **ENTÃO** o cliente usa `http://outra-maquina:11434`

### Requisito: Endereço do Ollama (CFG-02)

O sistema DEVE usar `OLLAMA_HOST` como endereço do Ollama, com o padrão `http://localhost:11434` quando a variável estiver vazia ou ausente, e DEVE acrescentar `http://` a um endereço sem esquema.

Fonte: `omaker/config.py` ; Verificado por: `tests/test_config.py::test_defaults`, `tests/test_config.py::test_host_without_scheme_gets_http`

#### Cenário: endereço sem esquema

- **DADO** `OLLAMA_HOST=127.0.0.1:11434`
- **QUANDO** o endereço é lido
- **ENTÃO** o valor usado é `http://127.0.0.1:11434`

### Requisito: Fonte das entidades (CFG-03)

O sistema DEVE aceitar em `OMAKER_ENTITIES` os valores `ner`, `llm` e `both`, sem diferenciar maiúsculas e ignorando espaços, com `both` como padrão para valor vazio ou ausente; um valor inválido DEVE falhar só quando as entidades forem extraídas, antes de qualquer chamada ao LLM, e NÃO DEVE afetar o treino, o caminho do checkpoint nem o cliente do Ollama.

Fonte: `omaker/config.py`, `omaker/pipeline/engine.py` ; Verificado por: `tests/test_config.py::test_entity_source_is_normalized`, `tests/test_config.py::test_empty_entity_source_defaults_to_both`, `tests/test_config.py::test_invalid_entity_source_raises`, `tests/test_config.py::test_bad_entity_source_does_not_break_checkpoint_or_client`, `tests/test_config.py::test_bad_entity_source_reported_when_generating`

#### Cenário: valor normalizado

- **DADO** `OMAKER_ENTITIES=" NER "`
- **QUANDO** a fonte é lida
- **ENTÃO** o valor usado é `ner`

#### Cenário: erro de digitação

- **DADO** `OMAKER_ENTITIES=nerr`
- **QUANDO** o usuário gera uma ontologia
- **ENTÃO** a geração falha com uma mensagem que cita `OMAKER_ENTITIES` e os valores aceitos
- **E** o LLM não é chamado

### Requisito: Caminho do checkpoint (CFG-04)

O sistema DEVE usar `OMAKER_CHECKPOINT` como caminho do checkpoint do PURE quando a variável estiver definida; sem ela, o caminho DEVE ser `omaker_pure.pt` na raiz do repositório, ou, no executável, `%LOCALAPPDATA%\OMAKER\models\omaker_pure.pt` ([DIS-07](../distribuicao/spec.md)).

Fonte: `omaker/config.py`, `omaker/paths.py` ; Verificado por: `tests/test_config.py::test_checkpoint_from_env`, `tests/test_paths.py::test_checkpoint_env_override`, `tests/test_paths.py::test_checkpoint_path_independent_of_cwd`

#### Cenário: checkpoint em outro lugar

- **DADO** `OMAKER_CHECKPOINT=D:\modelos\x.pt`
- **QUANDO** o pipeline procura o checkpoint
- **ENTÃO** o caminho usado é `D:\modelos\x.pt`

### Requisito: Semente do LLM (CFG-05)

O sistema DEVE ler `OMAKER_LLM_SEED` como número inteiro e, quando ela estiver vazia ou ausente, NÃO DEVE enviar semente ao Ollama ([LLM-08](../integracao-com-llm/spec.md)).

Fonte: `omaker/config.py` ; Verificado por: `tests/test_e2e.py::test_llm_seed_sent_to_ollama`

#### Cenário: semente definida

- **DADO** `OMAKER_LLM_SEED=7`
- **QUANDO** um pedido vai ao Ollama
- **ENTÃO** ele leva a semente 7

### Requisito: Download automático desligável (CFG-06)

O sistema DEVE desligar o download automático do checkpoint quando `OMAKER_NO_DOWNLOAD` tiver qualquer valor diferente de vazio e de `0` ([MOD-24](../modelo-de-relacoes/spec.md)); a suíte de testes DEVE definir essa variável para que nenhum teste baixe o modelo.

Fonte: `omaker/relations/download.py`, `tests/conftest.py` ; Verificado por: `tests/test_download.py::test_ensure_skips_when_disabled_or_present`

#### Cenário: máquina sem internet

- **DADO** `OMAKER_NO_DOWNLOAD=1`
- **QUANDO** o checkpoint falta
- **ENTÃO** nenhum download é tentado e as relações vêm do LLM

### Requisito: Java do HermiT (CFG-07)

O sistema DEVE usar o `java.exe` indicado em `OMAKER_JAVA` antes de qualquer outro, desde que o arquivo exista; se não existir, a busca DEVE continuar pelas outras opções ([ONT-14](../geracao-de-ontologia/spec.md)).

Fonte: `omaker/ontology/java.py` ; Verificado por: `tests/test_java_locator.py::test_omaker_java_wins`, `tests/test_java_locator.py::test_missing_omaker_java_falls_through`

#### Cenário: Java escolhido pelo usuário

- **DADO** `OMAKER_JAVA` com um `java.exe` existente e outro Java no `PATH`
- **QUANDO** o Java é procurado
- **ENTÃO** o resultado é o de `OMAKER_JAVA`

### Requisito: Preferências gravadas (CFG-08)

O sistema DEVE gravar nas configurações do usuário (`QSettings` "MeuMestrado" / "OntoGenApp", no registro do Windows) o modelo do LLM, a lista de modelos, a temperatura, a pasta de destino, o caminho do Protégé (sem aspas em volta), o nome do autor e a URI base, e DEVE relê-los ao abrir o programa.

Fonte: `omaker/ui/pages/settings.py`, `omaker/ui/pages/metadata.py` ; Verificado por: `tests/test_ui_pages.py::test_settings_readers`

#### Cenário: temperatura

- **DADO** o controle de temperatura na posição 25 (de 0 a 100)
- **QUANDO** as páginas de trabalho leem a temperatura
- **ENTÃO** o valor é 0,25

#### Cenário: URI base vazia

- **DADO** a URI base gravada vazia
- **QUANDO** a URI base é lida
- **ENTÃO** o valor é `http://www.mestrado.edu/ontologias/`

### Requisito: Valores padrão das preferências (CFG-09)

Sem preferências gravadas, o sistema DEVE usar o modelo `qwen3:8b`, a temperatura 0,10, a URI base `http://www.mestrado.edu/ontologias/`, o caminho do Protégé vazio e, como pasta de destino, `Documentos/OMAKER` na pasta do usuário (`default_output_dir` em `omaker/paths.py`), nunca a pasta corrente.

Fonte: `omaker/ui/pages/settings.py`, `omaker/llm/client.py` ; Verificado por: `tests/test_ui_pages.py::test_settings_keeps_default_model_when_only_gemini_saved` (modelo padrão), `tests/test_ui_pages.py::test_default_export_folder_does_not_depend_on_the_current_folder` (pasta de destino); os demais padrões não têm teste automatizado, `tests/test_ui_pages.py::test_first_run_uses_the_default_model_temperature_uri_and_protege_path`

#### Cenário: primeira execução

- **DADO** nenhuma preferência gravada
- **QUANDO** a página de Configurações abre
- **ENTÃO** o modelo selecionado é `qwen3:8b` e a temperatura é 0,10

### Requisito: Restos de versões antigas (CFG-10)

O sistema DEVE descartar da lista de modelos os nomes que começam com "gemini" (de versões antigas que usavam um serviço externo), voltando a `qwen3:8b` se nada sobrar, e DEVE apagar a chave `api_key` gravada ao salvar as configurações; a página NÃO DEVE ter campo de chave de API.

Fonte: `omaker/ui/pages/settings.py` ; Verificado por: `tests/test_ui_pages.py::test_settings_drops_old_gemini_models`, `tests/test_ui_pages.py::test_settings_keeps_default_model_when_only_gemini_saved`, `tests/test_ui_pages.py::test_settings_has_no_api_key_field`

#### Cenário: configurações de uma versão antiga

- **DADO** as preferências com `modelo=gemini-2.5-flash`, a lista ["gemini-2.5-flash", "qwen3:8b", "Gemini-Pro"] e uma `api_key`
- **QUANDO** a página de Configurações abre e o usuário salva
- **ENTÃO** a lista de modelos é ["qwen3:8b"] e o modelo selecionado é `qwen3:8b`
- **E** a chave `api_key` não existe mais nas preferências

### Requisito: Modelo informado pelo usuário (CFG-11)

O sistema DEVE permitir acrescentar à lista um modelo digitado pelo usuário (o nome exato do `ollama list`), sem duplicar nomes já presentes, e DEVE selecioná-lo.

Fonte: `omaker/ui/pages/settings.py` ; Verificado por: `tests/test_ui_pages.py::test_typed_model_is_added_to_the_list_and_selected`, `tests/test_ui_pages.py::test_typed_model_already_in_the_list_is_not_duplicated`, `tests/test_ui_pages.py::test_typed_model_already_in_the_list_is_selected`, `tests/test_ui_pages.py::test_blank_model_name_is_not_added`, `tests/test_ui_pages.py::test_added_model_is_saved_with_the_list`

#### Cenário: modelo quantizado

- **DADO** o usuário digita `qwen3:8b-q4_K_M` e clica no botão de acrescentar
- **QUANDO** a lista é atualizada
- **ENTÃO** `qwen3:8b-q4_K_M` aparece na lista e fica selecionado

### Requisito: Prompt de relações escolhido por variável (CFG-12)

O sistema DEVE ler `OMAKER_LLM_PROMPT` na hora do uso, aceitando `default` (ou vazio) e `optimized`, e DEVE recusar qualquer outro valor com uma mensagem que diga os valores válidos.

Fonte: `omaker/config.py` (`llm_prompt`) ; Verificado por: `tests/test_config.py::test_llm_prompt_defaults_to_handwritten`, `tests/test_config.py::test_invalid_llm_prompt_raises`, `tests/test_llm_relations_prompt.py::test_env_is_read_at_call_time`

#### Cenário: valor digitado errado

- **DADO** `OMAKER_LLM_PROMPT=otimizado`
- **QUANDO** o LLM vai classificar relações
- **ENTÃO** a execução falha com a mensagem "use default ou optimized"

### Requisito: NER escolhido por variável (CFG-13)

O sistema DEVE ler `OMAKER_NER_MODEL` quando o NER é criado, aceitando `d4data` (ou vazio, o padrão: `d4data/biomedical-ner-all`) e `bc5cdr` (`judithrosell/BC5CDR_PubMedBERT_NER`, cada um na sua revisão fixa), e DEVE recusar qualquer outro valor com uma mensagem que diga os valores válidos.

Fonte: `omaker/config.py`, `omaker/nlp/ner.py`, `omaker/domain/labels.py` ; Verificado por: `tests/test_config.py::test_ner_model_defaults_to_d4data`, `tests/test_config.py::test_invalid_ner_model_raises_with_the_valid_values`, `tests/test_ner_model.py::test_default_ner_is_d4data_with_its_pinned_revision`, `tests/test_ner_model.py::test_bc5cdr_uses_its_name_and_pinned_revision`, `tests/test_ner_model.py::test_ner_model_is_read_when_the_ner_is_created`, `tests/test_ner_model.py::test_invalid_ner_model_raises_when_the_ner_is_created`

#### Cenário: testar o NER do BC5CDR

- **DADO** `OMAKER_NER_MODEL=bc5cdr`
- **QUANDO** o pipeline detecta as entidades
- **ENTÃO** usa o `judithrosell/BC5CDR_PubMedBERT_NER` na revisão fixada

#### Cenário: sem a variável

- **DADO** `OMAKER_NER_MODEL` vazio
- **QUANDO** o pipeline detecta as entidades
- **ENTÃO** usa o NER de sempre, sem nenhuma diferença

### Requisito: Ligação ao MeSH escolhida por variável (CFG-14)

O sistema DEVE ler `OMAKER_LINKING` na hora da extração, aceitando `mesh` (ou vazio, o padrão) e `off`, e DEVE recusar qualquer outro valor com uma mensagem que diga os valores válidos. Com `off`, o dicionário NÃO DEVE ser lido.

Fonte: `omaker/config.py`, `omaker/pipeline/engine.py` ; Verificado por: `tests/test_config.py::test_linking_is_on_by_default_and_normalized`, `tests/test_config.py::test_invalid_linking_raises_with_the_valid_values`, `tests/test_linking.py::test_engine_without_linking_never_loads_the_dictionary`, `tests/test_linking.py::test_engine_reads_linking_from_the_environment`, `tests/test_linking.py::test_invalid_linking_option_is_refused`

#### Cenário: ligação desligada

- **DADO** `OMAKER_LINKING=off`
- **QUANDO** o sistema extrai as relações
- **ENTÃO** o dicionário não é lido, e nenhum nome recebe código

### Requisito: Ligação ao MeSH na tela de Configurações (CFG-15)

A tela de Configurações DEVE ter uma opção para ligar e desligar a ligação ao MeSH, marcada por padrão. A escolha gravada DEVE valer para o Gerador e para o Atualizador, mesmo que `OMAKER_LINKING` diga outra coisa. Sem escolha gravada, vale a variável.

Fonte: `omaker/ui/pages/settings.py`, `omaker/ui/pages/generator.py`, `omaker/ui/pages/updater.py`, `omaker/pipeline/engine.py` ; Verificado por: `tests/test_ui_pages.py::test_linking_is_checked_on_the_first_run_and_left_to_the_environment`, `tests/test_ui_pages.py::test_first_run_shows_the_linking_turned_off_by_the_environment`, `tests/test_ui_pages.py::test_saved_linking_choice_is_kept_and_wins_over_the_environment`, `tests/test_ui_pages.py::test_linking_text_is_readable_on_the_white_card`, `tests/test_ui_generation.py::test_pages_pass_the_linking_choice_to_the_engine`, `tests/test_linking.py::test_public_methods_pass_the_choice_to_the_extraction`

#### Cenário: opção desmarcada

- **DADO** a opção desmarcada e gravada
- **QUANDO** uma ontologia é gerada
- **ENTÃO** nenhum nome recebe código nem marca
