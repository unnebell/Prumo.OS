# Prumo.OS — Documentação Técnica do Sistema

Documentação completa de arquitetura, autenticação, modelos de dados, regras de negócio, fluxo em etapas, Ordem de Serviço (OS), rotas, geração de documentos e testes do sistema **Prumo.OS**.

- **Stack:** Python + Django `6.1.4`, ReportLab `5.1.3`, python-docx `1.2.0`, Pillow `13.0.0`, lxml `6.2.1`, django-browser-reload `1.21.0`.
- **Banco padrão:** SQLite (`db.sqlite3`).
- **Manual do Usuário (passo a passo):** [TUTORIAL_USO.md](TUTORIAL_USO.md).

---

## 1. Arquitetura e Organização de Apps

| Diretório / App | Responsabilidade | Principais arquivos |
|---|---|---|
| `config/` | Configuração global, localização `pt-br`, rotas raiz e mídia | [settings.py](../config/settings.py), [urls.py](../config/urls.py) |
| `core/` | Autenticação, gestão de usuários (`UserProfile`), painel inicial, configurações da empresa (`CompanySettings`), temas por usuário e comando `seed_prumo` | [models.py](../core/models.py), [forms.py](../core/forms.py), [views.py](../core/views.py), [context_processors.py](../core/context_processors.py), [seed_prumo.py](../core/management/commands/seed_prumo.py) |
| `clients/` | CRUD de Clientes, Construtoras (`ConstructionCompany`) e Empreendimentos (`Enterprise`), com histórico de propostas | [models.py](../clients/models.py), [forms.py](../clients/forms.py), [views.py](../clients/views.py), [urls.py](../clients/urls.py), [builder_urls.py](../clients/builder_urls.py) |
| `proposals/` | Normas ABNT (`NormPreset`), propostas em 3 etapas, múltiplas tabelas (`ProposalTable`), destinatários (`ProposalRecipient`), itens (`ProposalItem`), auditoria (`ProposalLog`), importação de planilhas, preview A4, PDF, DOCX e Ordem de Serviço | [models.py](../proposals/models.py), [forms.py](../proposals/forms.py), [views.py](../proposals/views.py), [services.py](../proposals/services.py), [prumo_format.py](../proposals/templatetags/prumo_format.py), [tests.py](../proposals/tests.py) |
| `templates/` | Páginas HTML e parciais reutilizáveis (`_proposal_stepper.html`, `_proposal_actions.html`) | [base.html](../templates/base.html), [proposal_form.html](../templates/proposals/proposal_form.html), [proposal_tables_form.html](../templates/proposals/proposal_tables_form.html), [proposal_payment_form.html](../templates/proposals/proposal_payment_form.html), [proposal_preview.html](../templates/proposals/proposal_preview.html), [service_order_preview.html](../templates/proposals/service_order_preview.html) |
| `static/` | Folhas de estilo (`style.css`), layout A4 de impressão (`print.css`) e interações client-side (`app.js`) | [style.css](../static/css/style.css), [print.css](../static/css/print.css), [app.js](../static/js/app.js) |

---

## 2. Autenticação, Usuários e Permissões

- **Acesso autenticado:** O sistema possui tela de login (`/entrar/`) e logout (`/sair/`).
- **`core.models.UserProfile`:** Estende o usuário Django com:
  - `code`: identificador numérico único (`00`, `01`, `02`, etc.).
  - `theme_mode`: preferência individual de tema (`light`, `dark`, `custom`).
- **Usuários iniciais (`seed_prumo`):** Cria/garante os usuários padrão (`00 - admin` como superusuário, além de `01 - Silvio`, `02 - Marcilene`, `03 - Kauã`, `04 - Solange`).
- **Controle de acesso administrativo:** Apenas o administrador (`is_superuser`, ex.: `00 - admin`) pode criar, editar ou excluir usuários em `/usuarios/` e limpar o histórico de logs em `/propostas/logs/limpar/`. Não é permitido excluir ou desativar o próprio administrador logado nem excluir outro superusuário.
- **Numeração automática por usuário (`_next_reference_code`):** Gera códigos sequenciais usando a inicial do `username` e o ano atual com 2 dígitos (ex.: `000A_26`, `001A_26`). Ao duplicar uma proposta, `_next_duplicate_reference_code` gera sufixos `_2`, `_3`, etc.

---

## 3. Modelos de Dados e Regras de Negócio

### 3.1 `core.models.CompanySettings` (Singleton)
Gerencia identidade visual e preferências globais da empresa via `CompanySettings.get_solo()` (`pk=1`), injetadas em todas as páginas por `core.context_processors.company_settings`.
- Campos principais: `company_name` (padrão `EBBEL`), `logo`, `default_city` (padrão `Ananindeua`), `signature_label` (padrão `EBBEL`).
- Temas suportados: `light` (**Claro**), `dark` (**Escuro**) e `custom` (**Personalizado**, com 4 tokens hex configuráveis: `primary_color`, `secondary_color`, `background_color`, `text_color` e ação `reset_custom_colors`).

### 3.2 `clients.models` (`Client`, `ConstructionCompany`, `Enterprise`)
- **`Client`:** Dados de contato e obra do cliente (`name`, `document`, `email`, `phone`, `building_or_reference`, `address`, `neighborhood`, `city`, `state`, `notes`).
  - Vínculo `PROTECT` a partir de `Proposal.client`, impedindo exclusão acidental de clientes com propostas salvas.
  - Propriedade `reference_display`: exibe `Obra > Condomínio - Apartamento (da proposta mais recente) > Endereço`.
  - No editor de propostas, o cliente pode ser digitado diretamente (criando ou atualizando via `_resolve_or_create_client`) ou autocompletado pelo `datalist` de clientes existentes.
- **`ConstructionCompany` (Construtora):** Cadastro de construtoras (`name`, `cnpj`, `email`, `phone`, `address`, `neighborhood`, `city`, `state`, `notes`).
- **`Enterprise` (Empreendimento / Obra):** Vinculado a uma `ConstructionCompany` (`CASCADE`, `related_name='enterprises'`), permitindo organizar obras por construtora e vinculá-las às propostas.

### 3.3 `proposals.models`
Toda proposta nasce com o escopo padrão (`DEFAULT_INTRO_TEXT`, `DEFAULT_COMPOSITION_TEXT`, `DEFAULT_IMPORTANT_NOTES`, `table_title='Esquadrias'` e `has_dimensions_columns=True`).

- **`NormPreset`:** 8 tópicos de projeto selecionáveis no editor de normas ABNT (`slug`, `name`, `norms_text`, `order`):
  1. `fechamento_sacada` (**Fechamento de Sacada**): `ABNT NBR 16259`, `ABNT NBR 7199`, `ABNT NBR 14697/2001`
  2. `guarda_corpo` (**Guarda-Corpo**): `ABNT NBR 14718`, `ABNT NBR 7199`, `ABNT NBR 14697/2001`
  3. `portas_janelas_externas` (**Portas e Janelas Externas**): `ABNT NBR 10821`, `ABNT NBR 7199`
  4. `portas_janelas_internas` (**Portas e Janelas Internas**): `ABNT NBR 10821`, `ABNT NBR 7199`
  5. `pele_de_vidro` (**Pele de Vidro**): `ABNT NBR 10821`, `ABNT NBR 7199`, `ABNT NBR 14697/2001`
  6. `brise` (**Brise**): `ABNT NBR 10821`
  7. `box_banheiro` (**Box de Banheiro**): `ABNT NBR 14207`, `ABNT NBR 7199`
  8. `vidro_laminado` (**Vidro Laminado**): `ABNT NBR 14697/2001`
- **`COMPOSITION_PRESETS`:** Opções guiadas de **Linha Especificada Utilizada** (`hydro_lines`, `glass_systems`, `box_lines`), **Acabamento Superficial** (`finish_types`, `finish_colors`) e **Acessórios Utilizados** (`accessories`).
- **`Proposal`:**
  - **Vínculos e Obra:** `client`, `construction_company` (opcional), `enterprise` (opcional), `responsible_company_name`, `responsible_company_cnpj`, `condominium_name`, `apartment_number`.
  - **Ciclo de Vida e Ordem de Serviço:** `status` (`draft` = Rascunho, `sent` = Enviada, `approved` = Aprovada, `rejected` = Recusada), `is_service_order` (`bool`), `acceptance_date`, `observations` e `service_order_observations`.
  - **Auditoria interna:** `created_by`, `updated_by`, `created_at`, `updated_at`.
  - **Condições Financeiras:**
    - `entry_percent` e `cash_discount_percent` limitados a **números inteiros entre `0` e `100`**.
    - Parcelamento (`installments_count`, mínimo `1`): gera texto automático para `0%` de entrada, entrada + parcela única na entrega, ou entrada + restante dividido em `Nx`.
    - `custom_cash_value` (opcional): sobrescreve o cálculo automático de valor total/desconto à vista quando preenchido.
  - **Prazos em dias úteis (`material_deadline_days`, `installation_deadline_days`):**
    - Material: `{dias} dias úteis após o aceite.`
    - Instalação: `{dias} dias úteis após recebimento de material, de acordo com o cronograma da obra e vãos prontos.`
- **`ProposalRecipient`:** Múltiplos destinatários por proposta (`prefix` padrão `At.`, `name`, `phone`, `email`, `order`).
- **`ProposalTable`:** Permite múltiplas tabelas na mesma proposta (`order`, `title`, `has_dimensions_columns`, `role`):
  - `main` (**Principal - soma fixa**): compõe o valor base da proposta.
  - `option` (**Variação / Opção**): gera automaticamente cenários comparativos (`OPÇÃO 1`, `OPÇÃO 2`...) combinando as tabelas principais com cada variação nas condições de pagamento (`get_proposal_option_scenarios`).
- **`ProposalItem`:** Vinculado à `Proposal` e opcionalmente a uma `ProposalTable`. Garante valores não-negativos (`width`, `height`, `total_price`), calcula `area_m2 = width * height * quantity` e expõe `price_per_m2`.
- **`ProposalLog`:** Registro de auditoria persistente (mantido mesmo após exclusão da proposta via `SET_NULL`) para ações `created`, `updated`, `approved`, `duplicated` e `deleted`.

### 3.4 Variáveis Dinâmicas nos Textos (`render_proposal_text`)
Os campos de texto da proposta suportam placeholders no formato `{{variavel}}`:
- `{{cliente_nome}}`, `{{empresa_nome}}`, `{{referencia}}`, `{{valor_total}}`, `{{valor_entrada}}`, `{{valor_avista}}`, `{{validade_dias}}`, `{{cidade}}`, `{{data_extenso}}`, `{{modalidade_servico}}`.

---

## 4. Fluxo em Etapas, Editor Interativo e Ordem de Serviço

O cadastro e edição de propostas é organizado em **3 etapas** (navegáveis pelo componente `_proposal_stepper.html`):
1. **Etapa 1 — Documentação da Proposta (`/propostas/nova/` e `/propostas/<id>/editar/`):**
   - Dados gerais, cliente (com autocompletar), construtora/empreendimento, condomínio/apartamento, múltiplos destinatários, introdução por modalidade, seleção independente de normas ABNT (sem duplicação de normas compartilhadas), composição guiada (abas + filtros `Todos`, `Alumínio`, `Sistemas`, `Box`), informações importantes e observações.
2. **Etapa 2 — Produtos e Serviços (`/propostas/<id>/tabelas/`):**
   - Gerenciamento de múltiplas tabelas (`Principal` ou `Variação / Opção`), alternância de colunas de dimensão (`Largura`, `Altura`, `m²`), cálculo bidirecional entre `Valor Total (R$)` e `Valor / m² (R$)`, barra fixa com totais e **Média / m²**, além de **Colar Planilha (Ctrl+V)** e upload de `.xlsx`/`.csv`/`.tsv` (`POST /propostas/importar-planilha/`).
3. **Etapa 3 — Pagamento e Prazos (`/propostas/<id>/pagamento/`):**
   - Configuração de entrada, parcelas, desconto à vista, valor manual opcional e prazos em dias úteis, com simulação automática para cenários com variações.

### Ordem de Serviço (OS)
- Ao clicar em **Aprovar / Gerar OS** (`POST /propostas/<id>/aprovar/`), a proposta recebe `status = 'approved'`, `is_service_order = True` e `acceptance_date` (data atual caso não preenchida), registrando log `approved`.
- A visualização da OS (`/propostas/<id>/ordem-servico/`) exibe escopo técnico, prazos, dados da obra e **tabelas sem valores financeiros**, permitindo editar **Observações da Ordem de Serviço** e exportar em **PDF** e **Word (`.docx`)**.

---

## 5. Diagramação A4, Impressão, PDF e Word (`.docx`)

Nos três canais de saída da proposta, o documento segue a mesma regra estrutural:
1. **Cabeçalho por página:** `Ref.: Proposta Técnica/Comercial. nº <código>` à esquerda e contador `1-2`, `2-2` à direita.
2. **Página 1 obrigatória para todo o escopo:**
   - **HTML/Impressão (`paginateA4Preview` em `app.js` + `print.css`):** reúne logo, cliente/destinatários, data, título, introdução, normas, composição, condição de pagamento, informações importantes e observações na Página 1 com ajuste automático de escala quando necessário.
   - **PDF (`generate_proposal_pdf` em `services.py`):** envolve o escopo em `KeepInFrame(..., mode='shrink')` seguido de `PageBreak()`.
   - **Word `.docx` (`generate_proposal_docx` em `services.py`):** página A4 (`210mm × 297mm`), espaçamento compacto no escopo e quebra de página antes das tabelas de itens.
3. **Página 2+:** inicia com as tabelas de itens (repetição de cabeçalho quando há múltiplas páginas) e termina com as assinaturas centralizadas (`CLIENTE` e `company.signature_label`).

---

## 6. Mapa Completo de Rotas

| App | Rota | Nome da URL | Função |
|---|---|---|---|
| `core` | `/` | `core:dashboard` | Painel inicial, estatísticas e propostas recentes |
| `core` | `/entrar/` | `core:login` | Autenticação de usuário |
| `core` | `/sair/` | `core:logout` | Encerramento de sessão |
| `core` | `/usuarios/` | `core:users` | Listagem e cadastro de usuários (admin) |
| `core` | `/usuarios/<id>/editar/` | `core:user_edit` | Edição de usuário (admin) |
| `core` | `/usuarios/<id>/excluir/` | `core:user_delete` | Exclusão de usuário (admin, `POST`) |
| `core` | `/configuracoes/` | `core:settings` | Nome da empresa, logo, cidade padrão, assinatura e cores |
| `core` | `/tema/` | `core:switch_theme` | Alterna tema individual do usuário (`light`, `dark`, `custom`) |
| `core` | `/tema/resetar-personalizado/` | `core:reset_custom_theme` | Restaura cores padrão do tema personalizado |
| `clients` | `/clientes/` | `clients:list` | Listagem e busca de clientes |
| `clients` | `/clientes/novo/` | `clients:create` | Cadastro de cliente |
| `clients` | `/clientes/<id>/` | `clients:detail` | Detalhes do cliente e suas propostas |
| `clients` | `/clientes/<id>/editar/` | `clients:edit` | Edição de cliente |
| `clients` | `/clientes/<id>/excluir/` | `clients:delete` | Exclusão protegida de cliente (`POST`) |
| `builders` | `/construtoras/` | `builders:list` | Listagem de construtoras |
| `builders` | `/construtoras/nova/` | `builders:create` | Cadastro de construtora |
| `builders` | `/construtoras/<id>/` | `builders:detail` | Detalhes da construtora e seus empreendimentos |
| `builders` | `/construtoras/<id>/editar/` | `builders:edit` | Edição de construtora |
| `builders` | `/construtoras/<id>/excluir/` | `builders:delete` | Exclusão de construtora (`POST`) |
| `builders` | `/construtoras/<builder_pk>/empreendimentos/novo/` | `builders:enterprise_create` | Cadastro de empreendimento |
| `builders` | `/construtoras/empreendimentos/<id>/editar/` | `builders:enterprise_edit` | Edição de empreendimento |
| `builders` | `/construtoras/empreendimentos/<id>/excluir/` | `builders:enterprise_delete` | Exclusão de empreendimento (`POST`) |
| `proposals` | `/propostas/` | `proposals:list` | Lista filtrável de propostas |
| `proposals` | `/propostas/nova/` | `proposals:create` | Etapa 1: nova proposta |
| `proposals` | `/propostas/<id>/editar/` | `proposals:edit` | Etapa 1: edição da documentação da proposta |
| `proposals` | `/propostas/<id>/tabelas/` | `proposals:tables_edit` | Etapa 2: tabelas de produtos/serviços e orçamento |
| `proposals` | `/propostas/<id>/pagamento/` | `proposals:payment_edit` | Etapa 3: condições de pagamento e prazos |
| `proposals` | `/propostas/importar-planilha/` | `proposals:import_spreadsheet` | Endpoint JSON para colar ou enviar `.xlsx`/`.csv`/`.tsv` |
| `proposals` | `/propostas/<id>/preview/` | `proposals:preview` | Visualização A4 e impressão direta da proposta |
| `proposals` | `/propostas/<id>/pdf/` | `proposals:pdf` | Download do PDF A4 da proposta |
| `proposals` | `/propostas/<id>/docx/` | `proposals:docx` | Download do Word `.docx` da proposta |
| `proposals` | `/propostas/<id>/aprovar/` | `proposals:approve` | Aprova a proposta e gera Ordem de Serviço (`POST`) |
| `proposals` | `/propostas/<id>/ordem-servico/` | `proposals:service_order_preview` | Visualização A4 da Ordem de Serviço |
| `proposals` | `/propostas/<id>/ordem-servico/observacoes/` | `proposals:service_order_observations` | Atualiza observações da OS (`POST`) |
| `proposals` | `/propostas/<id>/ordem-servico/pdf/` | `proposals:service_order_pdf` | Download do PDF A4 da Ordem de Serviço |
| `proposals` | `/propostas/<id>/ordem-servico/docx/` | `proposals:service_order_docx` | Download do Word `.docx` da Ordem de Serviço |
| `proposals` | `/propostas/<id>/duplicar/` | `proposals:duplicate` | Duplicação da proposta (`POST`) |
| `proposals` | `/propostas/<id>/excluir/` | `proposals:delete` | Exclusão da proposta (`POST`) |
| `proposals` | `/propostas/logs/` | `proposals:logs` | Histórico de auditoria das propostas |
| `proposals` | `/propostas/logs/limpar/` | `proposals:logs_clear` | Limpeza dos logs (admin, `POST`) |

---

## 7. Comandos Úteis e Suíte de Testes

### Popular / atualizar normas ABNT e usuários padrão
```powershell
.\venv\Scripts\python.exe manage.py seed_prumo
```
O comando é idempotente: atualiza `NormPreset` via `update_or_create`, garante `CompanySettings` (`pk=1`) e cria os usuários padrão caso ainda não existam.

### Verificações e testes automatizados
```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test -v 2
```
