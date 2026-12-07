# Mini Tutorial de Uso — Prumo.OS

Guia prático passo a passo para criar, personalizar, calcular e exportar propostas no **Prumo.OS**.

---

## Etapa 1 — Abrir o sistema e configurar a empresa

1. No terminal (pasta do projeto), inicie o servidor:
   ```powershell
   .\venv\Scripts\python.exe manage.py runserver
   ```
2. Abra `http://127.0.0.1:8000` no navegador.
3. No menu lateral, clique em **Empresa & Temas**:
   - Envie a **logo da empresa** (ela aparece no cabeçalho da página 1 no preview, PDF e Word).
   - Confira o **Nome da Empresa**, **Cidade Padrão** e **Rótulo da Assinatura**.
   - Se quiser, alterne entre os temas **Claro**, **Escuro** ou **Personalizado** pela barra superior.

---

## Etapa 2 — Criar uma nova proposta

Em qualquer tela do sistema, clique em **+ Nova Proposta** no topo ou no painel inicial:
- Toda nova proposta já abre preenchida com o **escopo padrão completo** (introdução ABNT, composição padrão, informações importantes e tabela `Esquadrias`), pronta para ajustar apenas o necessário.

Na seção **1. Dados Gerais e Cliente**:
1. Preencha o **Título da Proposta** (placeholder `Ex: Esquadrias`), **Cidade** e **Data de Emissão**.
2. Em **Cliente**, digite o nome diretamente. Se for um cliente já cadastrado, selecione na lista para preencher endereço e empreendimento automaticamente; se for novo, basta digitar os dados e ele será salvo junto com a proposta.

---

## Etapa 3 — Montar o conteúdo técnico e normas ABNT

Na seção **2. Conteúdo Técnico e Comercial**:

1. **Introdução**: clique no tipo de serviço desejado (**Fornecimento e Instalação**, **Somente Fornecimento** ou **Somente Instalação**) para atualizar o texto automaticamente mantendo o padrão ABNT.
2. **Normas Regulamentadoras**: clique nos tópicos do projeto (*Fechamento de Sacada*, *Guarda-Corpo*, *Portas e Janelas Externas*, *Portas e Janelas Internas*, *Pele de Vidro*, *Brise*, *Box de Banheiro*, *Vidro Laminado*).
   - Cada tópico é independente: ao clicar em um, os demais **não** são ativados sozinhos e normas compartilhadas nunca se repetem no texto.
   - Para remover as normas exclusivas de um tópico, clique nele novamente para desmarcar.
3. **Composição / Especificações Técnicas**: use as 3 abas (**1. Linha Especificada**, **2. Acabamento Superficial**, **3. Acessórios Utilizados**). Na aba 1, você pode filtrar rapidamente entre **Todos**, **Alumínio**, **Sistemas** e **Box**.
4. **Informações Importantes / Cláusulas**: já vêm preenchidas com o texto padrão da EBBEL e podem ser editadas dentro do bloco retrátil quando necessário.

---

## Etapa 4 — Preencher itens e orçamento (com guia de Valor / m²)

Na seção **3. Itens e Orçamento**, você tem **3 formas** de montar a tabela:

- **Forma A — Digitar manualmente e usar a guia de `Valor / m² (R$)`:**
  1. Informe `Largura`, `Altura` e `Qtd` — a coluna `m²` calcula a área na hora.
  2. Se preencher **Valor Total (R$)**, o campo **Valor / m² (R$)** mostra quanto está sendo cobrado por metro quadrado.
  3. Se preferir precificar pelo metro quadrado, digite diretamente em **Valor / m² (R$)** que o **Valor Total (R$)** será calculado automaticamente (`Valor/m² × m²`).
  4. Na barra fixa inferior, acompanhe o **Total** da proposta e a **Média / m²**.
- **Forma B — Colar direto do Excel / Google Sheets:**
  1. Copie as linhas da sua planilha (`Ctrl+C`) e clique em **Colar Planilha (Ctrl+V)**.
  2. Se o navegador liberar a área de transferência, os itens entram automaticamente na tabela (caso contrário, cole na caixa exibida e clique em **Aplicar na Tabela**).
- **Forma C — Importar arquivo:**
  - Clique em **Importar Planilha (.xlsx / .csv)** e selecione o arquivo.

> **Dica:** Para serviços sem medidas, desmarque a opção **Exibir colunas Largura, Altura e m²** acima da tabela.

---

## Etapa 5 — Condições de pagamento e prazos

Na seção **4. Condições de Pagamento e Prazos**:

1. **Entrada (%)** e **Desconto à Vista (%)** aceitam **apenas números inteiros** (ex.: `0`, `5`, `15`, `50`).
   - Se colocar **Entrada = `0`** e **Parcelas do Restante = `4`**, a proposta gera automaticamente: *"Pagamento parcelado em 4 vezes no valor de R$ ..."*.
   - Se colocar **Entrada > `0`** (ex.: `50%`) e **Parcelas = `1`**, gera *"Entrada de 50% no ato do aceite ... e restante (50%) na entrega"*; se **Parcelas > `1`**, divide o restante igualmente.
   - Caso queira definir manualmente o valor à vista sem usar o percentual de desconto, preencha **Valor à Vista Manual (opcional)**.
2. **Prazos e Validade**: informe os dias úteis de recebimento de material e de instalação. O sistema exibe somente os dias úteis (com a cláusula *", de acordo com o cronograma da obra e vãos prontos."* na instalação).
3. Clique em **Salvar e Visualizar Proposta**.

---

## Etapa 6 — Visualizar em A4, Exportar, Duplicar ou Excluir

Na tela de visualização A4:
- A **Página 1** concentra todo o escopo técnico e comercial (ajustando-se automaticamente para nunca quebrar no meio), e a **Página 2** inicia diretamente com a **tabela de itens** e as **assinaturas centralizadas**.
- Use os botões do topo para **Imprimir Direto**, **Baixar PDF**, **Baixar Word (.docx)**, **Editar Proposta**, **Duplicar** ou **Excluir**.

Nas listagens (**Propostas**, **Início** e ficha do **Cliente**), a barra de ações compacta permite com um clique:
- **Visualizar** | **Editar** | **PDF** | **Word** | ícone de **Duplicar** | ícone de **Excluir** (com confirmação).

---

## Dicas Rápidas de Manutenção

- **Atualizar pré-definições de normas ABNT no banco:**
  ```powershell
  .\venv\Scripts\python.exe manage.py seed_prumo
  ```
- **Rodar a suíte de testes após alterações no código:**
  ```powershell
  .\venv\Scripts\python.exe manage.py test -v 2
  ```
