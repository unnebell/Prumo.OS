# Prumo.OS — Documentação Técnica do Sistema

Documentação de arquitetura, modelos de dados, regras de negócio, rotas, geração de documentos e testes do sistema **Prumo.OS**.

- **Stack:** Python + Django `6.1.4`, ReportLab `5.1.3`, python-docx `1.2.0`, Pillow `13.0.0`, lxml `6.2.1`, django-browser-reload `1.21.0`.
- **Banco padrão:** SQLite (`db.sqlite3`).
- **Guia rápido para usuários finais:** [TUTORIAL_USO.md](TUTORIAL_USO.md).

---

## 1. Arquitetura e Organização de Apps

| Diretório / App | Responsabilidade | Principais arquivos |
|---|---|---|
| `config/` | Configuração global, localização `pt-br`, rotas raiz e mídia | [settings.py](../config/settings.py), [urls.py](../config/urls.py) |
| `core/` | Painel inicial, configurações da empresa (logo, assinatura, temas) e seed inicial | [models.py](../core/models.py), [views.py](../core/views.py), [context_processors.py](../core/context_processors.py), [seed_prumo.py](../core/management/commands/seed_prumo.py) |
| `clients/` | CRUD completo de clientes e histórico de propostas vinculadas | [models.py](../clients/models.py), [forms.py](../clients/forms.py), [views.py](../clients/views.py) |
| `proposals/` | Normas ABNT (`NormPreset`), propostas, itens, cálculos financeiros/m², importação de planilhas, preview A4, PDF, DOCX e testes | [models.py](../proposals/models.py), [forms.py](../proposals/forms.py), [views.py](../proposals/views.py), [services.py](../proposals/services.py), [prumo_format.py](../proposals/templatetags/prumo_format.py), [tests.py](../proposals/tests.py) |
| `templates/` | Páginas HTML e parcial reutilizável da barra de ações | [base.html](../templates/base.html), [_proposal_actions.html](../templates/proposals/_proposal_actions.html), [proposal_form.html](../templates/proposals/proposal_form.html), [proposal_preview.html](../templates/proposals/proposal_preview.html) |
| `static/` | Folhas de estilo, layout A4 de impressão e interações JS | [style.css](../static/css/style.css), [print.css](../static/css/print.css), [app.js](../static/js/app.js) |

---

## 2. Modelos de Dados e Regras de Negócio

### 2.1 `core.models.CompanySettings` (Singleton)
Gerencia identidade visual e preferências globais da empresa via `CompanySettings.get_solo()` (`pk=1`), injetadas em todas as páginas por `core.context_processors.company_settings`.
- Campos principais: `company_name` (padrão `EBBEL`), `logo`, `default_city` (padrão `Ananindeua`), `signature_label` (padrão `EBBEL`).
- Temas suportados (`theme_mode`): `light` (**Claro**, com contraste de fundo `#f1f5f9` / seção `#f8fafc` para destacar inputs brancos), `dark` (**Escuro**) e `custom` (**Personalizado**, com 4 tokens hex configuráveis e botão `reset_custom_colors`).

### 2.2 `clients.models.Client`
Armazena dados de contato e obra do cliente (`name`, `building_or_reference`, `address`, `neighborhood`, `city`, `state`, `document`, `phone`, `email`, `notes`).
- Possui vínculo `PROTECT` a partir de `Proposal.client`, impedindo exclusão acidental de clientes que já possuem propostas salvas.
- No editor de propostas, o cliente pode ser digitado diretamente (criando ou atualizando o registro via `_resolve_or_create_client`) ou autocompletado pelo `datalist` de clientes existentes.

### 2.3 `proposals.models` (`NormPreset`, `Proposal` e `ProposalItem`)
Toda proposta criada no Prumo.OS nasce diretamente com o escopo padrão (`DEFAULT_INTRO_TEXT`, `DEFAULT_COMPOSITION_TEXT`, `DEFAULT_IMPORTANT_NOTES`, `table_title='Esquadrias'` e `has_dimensions_columns=True`).

- **`NormPreset`**: armazena os 8 tópicos de projeto selecionáveis no editor de normas ABNT (`slug`, `name`, `norms_text`, `order`):
  1. `fechamento_sacada` (**Fechamento de Sacada**): `ABNT NBR 16259`, `ABNT NBR 7199`, `ABNT NBR 14697/2001`
  2. `guarda_corpo` (**Guarda-Corpo**): `ABNT NBR 14718`, `ABNT NBR 7199`, `ABNT NBR 14697/2001`
  3. `portas_janelas_externas` (**Portas e Janelas Externas**): `ABNT NBR 10821`, `ABNT NBR 7199`
  4. `portas_janelas_internas` (**Portas e Janelas Internas**): `ABNT NBR 10821`, `ABNT NBR 7199`
  5. `pele_de_vidro` (**Pele de Vidro**): `ABNT NBR 10821`, `ABNT NBR 7199`, `ABNT NBR 14697/2001`
  6. `brise` (**Brise**): `ABNT NBR 10821`
  7. `box_banheiro` (**Box de Banheiro**): `ABNT NBR 14207`, `ABNT NBR 7199`
  8. `vidro_laminado` (**Vidro Laminado**): `ABNT NBR 14697/2001`
- **`COMPOSITION_PRESETS`**: opções guiadas de **Linha Especificada Utilizada** (`hydro_lines`, `glass_systems`, `box_lines`), **Acabamento Superficial** (`finish_types`, `finish_colors`) e **Acessórios Utilizados** (`accessories`).
- **`Proposal`**:
  - Porcentagens (`entry_percent`, `cash_discount_percent`) limitadas a **números inteiros entre `0` e `100`** tanto no formulário (`forms.IntegerField` + bloqueio no front-end) quanto no `Proposal.save()`.
  - Parcelamento (`installments_count`, mínimo `1`):
    - Se `entry_percent <= 0`: gera *"2.1 Pagamento parcelado em X vez(es) no valor de R$ ..."*.
    - Se `entry_percent > 0` e `installments_count > 1`: gera *"2.1 Entrada de X% no ato do aceite no valor de R$ ... e restante (R$ ...) dividido em Yx de R$ ..."*.
    - Se `entry_percent > 0` e `installments_count == 1`: gera *"2.1 Entrada de X% no ato do aceite no valor de R$ ... e restante (Y%) na entrega."*.
  - `custom_cash_value` (opcional): sobrescreve o cálculo automático de desconto à vista quando preenchido.
  - Prazos em dias úteis (`material_deadline_days`, `installation_deadline_days`):
    - Material: `{dias} dias úteis após o aceite.`
    - Instalação: `{dias} dias úteis após recebimento de material, de acordo com o cronograma da obra e vãos prontos.`
    - Helper `add_business_days` calcula datas em dias úteis (segunda a sexta), sem exibir datas de previsão no documento final.
  - Propriedades financeiras: `total_value`, `entry_value`, `remaining_value`, `installment_value`, `cash_value`.
- **`ProposalItem`**:
  - Garante no `save()` que `width`, `height` e `total_price` nunca fiquem negativos e calcula `area_m2 = width * height * quantity` (2 casas decimais) quando largura e altura existirem.
  - Propriedade `price_per_m2`: retorna `(total_price / area_m2)` arredondado em 2 casas decimais (ou `None` se não houver área válida).

---

## 3. Editor Interativo, Importação de Planilhas e Barra de Ações

### 3.1 Comportamento Client-Side (`static/js/app.js`)
- **Seleção independente de tópicos ABNT**: `selectedSlugs` rastreia explicitamente quais botões estão selecionados; clicar em um tópico nunca ativa outro automaticamente, remove duplicatas pelo código `NBR` e ao desmarcar remove apenas normas que não pertençam a outro tópico ativo.
- **Composição guiada**: painel com 3 abas (`Linha Especificada`, `Acabamento Superficial`, `Acessórios Utilizados`) e filtros por categoria (`Todos`, `Alumínio`, `Sistemas`, `Box`).
- **Tabela de orçamento e Valor / m²**:
  - Formatação automática de milhar brasileira (`1.250,00` e `1,400` para dimensões) em `blur` e digitação.
  - Cálculo bidirecional em `recalculateProposal()`: alterar `Valor Total (R$)` recalcula `Valor / m² (R$)` e alterar `Valor / m² (R$)` recalcula `Valor Total (R$)`; a barra fixa inferior exibe **Total**, **Média / m²**, **Entrada/Parcelado** e **À Vista**.
- **Importação de planilhas (`POST /propostas/importar-planilha/`)**:
  - `parse_spreadsheet_rows()` em `proposals/services.py` aceita texto colado da área de transferência (TSV/CSV de Excel ou Google Sheets) e upload de `.xlsx` (leitura nativa via `zipfile` + `xml.etree.ElementTree`) ou `.csv`/`.tsv`, ignorando cabeçalhos e linhas de total.

### 3.2 Barra de Ações e Exclusão
- O parcial [_proposal_actions.html](../templates/proposals/_proposal_actions.html) unifica a barra de ações nas listagens de propostas, painel inicial e página do cliente: **Visualizar**, **Editar**, grupo segmentado **PDF | Word**, ícone **Duplicar** e ícone **Excluir** (com confirmação JS).
- `proposal_delete` aceita somente `POST`, remove a proposta e valida o parâmetro opcional `next` com `url_has_allowed_host_and_scheme` antes de redirecionar.

---

## 4. Diagramação A4, Impressão, PDF e Word (`.docx`)

Nos três canais de saída, o documento segue a mesma regra estrutural:
1. **Cabeçalho por página**: `Ref.: Proposta Técnica/Comercial. nº <código>` à esquerda e contador `1-2`, `2-2` à direita.
2. **Página 1 obrigatória para todo o escopo**:
   - **HTML/Impressão (`paginateA4Preview` em `app.js` + `print.css`)**: reúne logo, cliente, data, título, introdução (com recuo de parágrafo `12.5mm`), normas, composição, condição de pagamento e informações importantes (`9.5pt`, espaçamento `1.0`) na Página 1; aplica `.a4-scope-compact` e escala proporcional automática se o texto exceder a altura útil A4.
   - **PDF (`generate_proposal_pdf` em `services.py`)**: envolve o escopo em `KeepInFrame(doc.width - 12, doc.height - 12, scope_story, mode='shrink')` seguido de `PageBreak()`.
   - **Word `.docx` (`generate_proposal_docx` em `services.py`)**: usa página A4 (`210mm × 297mm`), espaçamento compacto no escopo e `doc.add_page_break()` antes da tabela de itens.
3. **Página 2+**: inicia com a tabela de itens (título centralizado, repetição de cabeçalho quando há múltiplas páginas) e termina com as assinaturas centralizadas (`CLIENTE` e `company.signature_label`).

---

## 5. Mapa de Rotas Principais

| App | Rota | Nome da URL | Função |
|---|---|---|---|
| `core` | `/` | `core:dashboard` | Painel inicial, estatísticas e propostas recentes |
| `core` | `/configuracoes/` | `core:settings` | Nome da empresa, logo, cidade padrão, assinatura e cores de tema |
| `core` | `/tema/` | `core:switch_theme` | Alterna tema (`light`, `dark`, `custom`) |
| `clients` | `/clientes/` | `clients:list` | Listagem e busca de clientes |
| `clients` | `/clientes/novo/` | `clients:create` | Cadastro de cliente |
| `clients` | `/clientes/<id>/` | `clients:detail` | Detalhes do cliente e suas propostas |
| `clients` | `/clientes/<id>/editar/` | `clients:edit` | Edição de cliente |
| `clients` | `/clientes/<id>/excluir/` | `clients:delete` | Exclusão protegida de cliente |
| `proposals` | `/propostas/` | `proposals:list` | Lista filtrável de propostas |
| `proposals` | `/propostas/nova/` | `proposals:create` | Nova proposta (carregada com o escopo padrão) |
| `proposals` | `/propostas/importar-planilha/` | `proposals:import_spreadsheet` | Endpoint JSON para colar ou enviar `.xlsx`/`.csv` |
| `proposals` | `/propostas/<id>/editar/` | `proposals:edit` | Editor completo da proposta |
| `proposals` | `/propostas/<id>/preview/` | `proposals:preview` | Visualização fiel em folhas A4 e impressão direta |
| `proposals` | `/propostas/<id>/pdf/` | `proposals:pdf` | Download do PDF A4 |
| `proposals` | `/propostas/<id>/docx/` | `proposals:docx` | Download do Word `.docx` |
| `proposals` | `/propostas/<id>/duplicar/` | `proposals:duplicate` | Duplicação da proposta (`POST`) |
| `proposals` | `/propostas/<id>/excluir/` | `proposals:delete` | Exclusão da proposta (`POST`) |

---

## 6. Comandos Úteis e Suíte de Testes

### Popular / atualizar normas ABNT
```powershell
.\venv\Scripts\python.exe manage.py seed_prumo
```
O comando é idempotente: atualiza os registros de `NormPreset` via `update_or_create` e garante a configuração inicial da empresa sem criar clientes ou propostas fictícias.

### Testes automatizados (`proposals/tests.py`)
A suíte `PrumoSystemTests` executa **8 testes** integrados cobrindo:
1. `test_seed_creates_norms_and_sample_proposal`
2. `test_dashboard_and_theme_switching`
3. `test_client_crud`
4. `test_proposal_create_and_price_per_m2` (incluindo cálculo de `price_per_m2` e fallback por `item_price_m2[]`)
5. `test_preview_pdf_and_docx_exports` (incluindo upload de logo, escopo em 1 página no PDF mesmo com textos longos e quebra de página no `.docx` antes da tabela)
6. `test_non_negative_validation_business_days_and_norm_presets` (incluindo rejeição de porcentagens fracionárias, dias úteis e normas `NBR 14697/2001`)
7. `test_import_spreadsheet_clipboard_and_xlsx`
8. `test_proposal_delete_flow_and_action_bar` (barra de ações, exclusão e redirecionamento seguro com `next`)

Para rodar:
```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test -v 2
```
