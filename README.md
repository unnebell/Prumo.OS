# Prumo.OS

Sistema web em **Python + Django** para criação, personalização, gestão e exportação de propostas técnicas e comerciais em **A4** (visualização interativa para impressão direta, **PDF** e **Word `.docx`**), estruturado com o escopo padrão da **EBBEL** para esquadrias e vidraçaria.

---

## Principais Funcionalidades

- **Criação direta com escopo padrão completo** (sem dependência de templates):
  - Digitação livre de cliente com autocompletar para clientes já cadastrados.
  - Alternância de modalidade na introdução (**Fornecimento e Instalação**, **Somente Fornecimento**, **Somente Instalação**).
  - Seleção independente de **Normas ABNT** por tópicos do projeto (`Fechamento de Sacada`, `Guarda-Corpo`, `Portas e Janelas Externas`, `Portas e Janelas Internas`, `Pele de Vidro`, `Brise`, `Box de Banheiro`, `Vidro Laminado`) sem duplicação de normas compartilhadas.
  - Construtor guiado de **Composição / Especificações Técnicas** com abas e filtros (`Todos`, `Alumínio`, `Sistemas`, `Box`).
- **Tabela de orçamento inteligente**:
  - Cálculo automático de área (`m² = Largura × Altura × Qtd`) e totais sem valores negativos.
  - Coluna-guia **Valor / m² (R$)** bidirecional (atualiza o **Valor Total** ou é calculada automaticamente a partir dele) + **Média / m²** em tempo real.
  - Importação direta da área de transferência (**Colar Planilha Ctrl+V**) ou upload de `.xlsx` / `.csv` / `.tsv`.
- **Condições de pagamento e prazos**:
  - Porcentagens estritamente inteiras (`0%` a `100%`) para **Entrada (%)** e **Desconto à Vista (%)**.
  - Entrada `0%` com formato automático *"Pagamento parcelado em X vezes no valor de R$ ..."*, ou entrada + restante parcelado em `Nx`, além de **Valor à Vista Manual (opcional)**.
  - Prazos em **dias úteis** para recebimento de material e instalação (`de acordo com o cronograma da obra e vãos prontos.`).
- **Diagramação A4 fixa e exportações**:
  - Página 1 reservada obrigatoriamente ao **escopo completo** da proposta (com ajuste automático no preview A4 e `KeepInFrame` no PDF).
  - Página 2+ iniciando sempre com a **tabela de itens** e encerrando com assinaturas centralizadas.
  - Exportação em **Impressão Direta**, **PDF** (`reportlab`) e **Word `.docx`** editável (`python-docx`).
- **Gestão completa e temas**:
  - Cadastro de clientes com histórico de propostas, barra de ações minimalista (Visualizar, Editar, PDF, Word, Duplicar, Excluir), upload de logo da empresa e temas **Claro**, **Escuro** e **Personalizado**.

---

## Stack Tecnológica

- **Python** + **Django 6.1.4** (`SQLite` por padrão, compatível com outros bancos suportados pelo Django)
- **ReportLab 5.1.3** (geração de PDF A4 com numeração `1-2`, `2-2`)
- **python-docx 1.2.0** + **lxml 6.2.1** (exportação Word `.docx` editável)
- **Pillow 13.0.0** (manipulação de logo da empresa)
- **django-browser-reload 1.21.0** (recarregamento automático em desenvolvimento)

---

## Como Executar Localmente (Windows PowerShell)

1. **Criar/ativar o ambiente virtual e instalar dependências** (caso ainda não tenha instalado):

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. **Aplicar migrações e popular os dados iniciais (`seed_prumo`)**:

```powershell
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py seed_prumo
```

3. **Iniciar o servidor local**:

```powershell
.\venv\Scripts\python.exe manage.py runserver
```

Acesse `http://127.0.0.1:8000` no navegador.

4. **Executar verificações e testes automatizados**:

```powershell
.\venv\Scripts\python.exe manage.py check
.\venv\Scripts\python.exe manage.py test -v 2
```

---

## Estrutura de Pastas

```text
Prumo.OS/
├── config/                 # Configurações Django (settings, urls, asgi, wsgi)
├── core/                   # Dashboard, CompanySettings, temas e comando seed_prumo
├── clients/                # Cadastro, busca, edição, exclusão e histórico de clientes
├── proposals/              # NormPreset, propostas, itens, planilhas, preview A4, PDF, DOCX e testes
├── templates/              # Templates HTML (base, dashboard, clientes e propostas)
├── static/                 # CSS principal (style.css), folha A4 (print.css) e lógica client-side (app.js)
├── docs/                   # Documentação técnica e mini tutorial de uso
├── manage.py
└── requirements.txt
```

---

## Documentação e Tutorial

- **Documentação Técnica Completa:** [docs/DOCUMENTACAO_PRUMO.md](docs/DOCUMENTACAO_PRUMO.md)
- **Mini Tutorial Prático de Uso:** [docs/TUTORIAL_USO.md](docs/TUTORIAL_USO.md)
