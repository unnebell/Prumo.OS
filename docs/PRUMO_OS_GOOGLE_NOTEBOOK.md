# Prumo.OS — Documento Mestre para Google Notebook

> **Como usar este arquivo no Google Notebook (`https://notebook.google.com/`):**
> 1. Acesse [https://notebook.google.com/](https://notebook.google.com/) e crie um novo notebook (ou abra um existente).
> 2. Clique em **Adicionar fonte** (*Add source*) → **Fazer upload de arquivo** (*Upload file*).
> 3. Selecione este arquivo (`PRUMO_OS_GOOGLE_NOTEBOOK.md`).
> 4. Use o chat, o Guia de Estudo, o Mapa Mental ou o Resumo em Áudio do Google Notebook para revisar regras, fluxos e planejar os próximos ajustes do sistema.

---

## Parte 1 — Visão Geral do Projeto

O **Prumo.OS** é um sistema web desenvolvido em **Python + Django (6.1.4)** para criação, personalização, gestão e exportação de **Propostas Técnicas e Comerciais** e **Ordens de Serviço (OS)** em formato **A4** (impressão direta pelo navegador, **PDF** via ReportLab e **Word `.docx`** editável via python-docx), estruturado para o segmento de esquadrias e vidraçaria (padrão **EBBEL**).

### Stack Tecnológica
- **Backend:** Python + Django `6.1.4`, banco padrão SQLite (`db.sqlite3`).
- **Geração de PDF:** ReportLab `5.1.3`.
- **Geração de Word (`.docx`):** python-docx `1.2.0` + lxml `6.2.1`.
- **Imagens:** Pillow `13.0.0`.
- **Desenvolvimento:** django-browser-reload `1.21.0`.

---

## Parte 2 — Arquitetura e Módulos do Sistema

1. **`config/`**: Configurações globais (`settings.py`, `urls.py`, idioma `pt-br`, mídia e arquivos estáticos).
2. **`core/`**:
   - Autenticação (`/entrar/`, `/sair/`).
   - `UserProfile`: código sequencial de usuário (`00`, `01`, `02`...) e preferência individual de tema (`light`, `dark`, `custom`).
   - Gestão de usuários (`/usuarios/`): exclusiva do administrador (`00 - admin` / `is_superuser`).
   - `CompanySettings` (singleton `pk=1`): nome da empresa, logo, cidade padrão, rótulo de assinatura e cores do tema personalizado.
   - Comando `seed_prumo`: popula configurações iniciais, 8 tópicos de normas ABNT (`NormPreset`) e usuários padrão (`admin`, `Silvio`, `Marcilene`, `Kauã`, `Solange`).
3. **`clients/`**:
   - `Client`: cadastro de clientes com proteção contra exclusão (`PROTECT`) quando há propostas vinculadas e autocompletar no editor de propostas.
   - `ConstructionCompany` (Construtoras) e `Enterprise` (Empreendimentos / Obras vinculados às construtoras).
4. **`proposals/`**:
   - `NormPreset`: 8 tópicos ABNT independentes sem duplicação de normas compartilhadas.
   - `Proposal`: fluxo em 3 etapas, campos de obra (`condominium_name`, `apartment_number`, `construction_company`, `enterprise`, `responsible_company_name`, `responsible_company_cnpj`), status (`draft`, `sent`, `approved`, `rejected`) e conversão em Ordem de Serviço (`is_service_order`, `acceptance_date`, `service_order_observations`).
   - `ProposalRecipient`: múltiplos destinatários por proposta (`At.`, nome, telefone, e-mail).
   - `ProposalTable`: múltiplas tabelas por proposta com papel `main` (soma fixa) ou `option` (Variação / Opção, gerando cenários combinados `OPÇÃO 1`, `OPÇÃO 2` nas condições de pagamento).
   - `ProposalItem`: cálculo automático de `area_m2` e `price_per_m2`, garantindo valores não-negativos.
   - `ProposalLog`: histórico de auditoria (`created`, `updated`, `approved`, `duplicated`, `deleted`).

---

## Parte 3 — Regras de Negócio Principais

### 1. Numeração Automática de Propostas
- Cada nova proposta recebe `reference_code` no formato `<sequencial 3 dígitos><inicial do usuário>_<ano 2 dígitos>` (ex.: `000K_26`).
- Ao duplicar uma proposta, o sistema gera sufixos `_2`, `_3`, etc.

### 2. Normas ABNT e Composição Técnica
- **Normas:** Os 8 tópicos (*Fechamento de Sacada*, *Guarda-Corpo*, *Portas e Janelas Externas*, *Portas e Janelas Internas*, *Pele de Vidro*, *Brise*, *Box de Banheiro*, *Vidro Laminado*) são independentes; normas compartilhadas (`NBR 7199`, `NBR 10821`, `NBR 14697/2001`) nunca se repetem no texto.
- **Composição:** Construtor guiado em 3 abas (*Linha Especificada*, *Acabamento Superficial*, *Acessórios Utilizados*) com filtros (*Todos*, *Alumínio*, *Sistemas*, *Box*).
- **Variáveis Dinâmicas:** Suporte a `{{cliente_nome}}`, `{{empresa_nome}}`, `{{referencia}}`, `{{valor_total}}`, `{{valor_entrada}}`, `{{valor_avista}}`, `{{validade_dias}}`, `{{cidade}}`, `{{data_extenso}}`, `{{modalidade_servico}}`.

### 3. Orçamento, Importação e Tabelas de Opção
- Cálculo bidirecional entre `Valor Total (R$)` e `Valor / m² (R$)`.
- Importação de itens via **Colar Planilha (Ctrl+V)** (Excel / Google Sheets) ou upload de `.xlsx` / `.csv` / `.tsv`.
- Quando há tabelas com tipo **Variação / Opção**, o sistema calcula automaticamente os cenários combinados (Principal + cada Opção) nas condições de pagamento.

### 4. Condições de Pagamento e Prazos
- `Entrada (%)` e `Desconto à Vista (%)` aceitam apenas inteiros de `0` a `100`.
- `Entrada = 0%` gera texto de parcelamento integral; `Entrada > 0%` gera texto de entrada + restante na entrega (`1x`) ou parcelado (`Nx`).
- `Valor à Vista Manual (opcional)` sobrescreve o cálculo automático quando preenchido.
- Prazos de material e instalação expressos em dias úteis.

### 5. Diagramação A4 e Ordem de Serviço (OS)
- **Proposta A4 (HTML, PDF e DOCX):** Página 1 reservada obrigatoriamente para todo o escopo técnico e comercial; Página 2+ para as tabelas de itens e assinaturas centralizadas.
- **Ordem de Serviço (OS):** Gerada ao aprovar a proposta (`Aprovar / Gerar OS`). Exibe dados da obra, normas, composição, prazos, observações da OS e itens **sem valores financeiros**, com exportação em PDF e Word (`.docx`).

---

## Parte 4 — Manual do Usuário (Resumo Passo a Passo)

1. **Login e Tema:** Iniciar o servidor (`.\venv\Scripts\python.exe manage.py runserver`), acessar `http://127.0.0.1:8000`, entrar com usuário/senha e escolher tema Claro ou Escuro no topo.
2. **Empresa e Usuários:** Em **Empresa & Temas**, configurar nome, cidade padrão, assinatura e logo. Em **Usuários** (apenas `00 - admin`), criar/editar usuários.
3. **Clientes e Construtoras:** Cadastrar clientes em **Clientes** (ou direto na proposta) e construtoras/empreendimentos em **Construtoras**.
4. **Criar Proposta (3 Etapas):**
   - *Etapa 1 (Documentação):* Preencher dados gerais, cliente/obra, destinatários, modalidade da introdução, normas ABNT, composição técnica e observações.
   - *Etapa 2 (Produtos e Serviços):* Montar tabelas (`Principal` ou `Variação / Opção`), preencher itens manualmente (ou colar/importar planilha) e conferir total e Média/m².
   - *Etapa 3 (Pagamento e Prazos):* Definir entrada, parcelas, desconto à vista (ou valor manual) e prazos em dias úteis.
5. **Visualizar e Exportar:** Conferir o preview A4, imprimir direto ou baixar PDF / Word (`.docx`).
6. **Aprovar e Gerar OS:** Clicar em **Aprovar / Gerar OS**, adicionar observações de obra se necessário e baixar a Ordem de Serviço em PDF ou Word.
7. **Auditoria:** Acompanhar todas as ações em **Logs**.

---

## Parte 5 — Guia Rápido de Onde Fazer Ajustes no Código

Use esta referência no Google Notebook para planejar e solicitar ajustes futuros:

| O que você quer ajustar | Arquivo(s) principal(is) |
|---|---|
| Textos padrão (introdução, composição, cláusulas importantes) e linhas/acabamentos (`COMPOSITION_PRESETS`) | `proposals/models.py` |
| Pré-definições de normas ABNT (`NORM_PRESETS_DATA`) e usuários iniciais (`FIXED_USERS_DATA`) | `core/management/commands/seed_prumo.py` |
| Regras de cálculo financeiro, cenários de opção e textos de pagamento/prazos | `proposals/models.py` e `proposals/services.py` |
| Layout e estilo do **PDF** e **Word (`.docx`)** (Proposta e Ordem de Serviço) | `proposals/services.py` |
| Layout da visualização **A4 na tela e impressão** | `templates/proposals/proposal_preview.html`, `templates/proposals/service_order_preview.html`, `static/css/print.css`, `static/js/app.js` |
| Formulários e validações das 3 etapas da proposta | `proposals/forms.py` e `proposals/views.py` |
| Aparência geral do sistema, cores e temas (Claro/Escuro/Personalizado) | `static/css/style.css` e `templates/base.html` |
| Campos e telas de Clientes, Construtoras e Empreendimentos | `clients/models.py`, `clients/forms.py`, `clients/views.py` |
| Controle de usuários, login e configurações da empresa | `core/models.py`, `core/forms.py`, `core/views.py` |
