# Manual do Usuário — Prumo.OS (Passo a Passo)

Guia simples e prático para usar o **Prumo.OS** no dia a dia: do login até a emissão da proposta em PDF/Word e da Ordem de Serviço (OS).

---

## Passo 1 — Abrir o sistema e fazer login

1. No computador onde o sistema está instalado, abra o terminal na pasta do projeto e inicie o servidor:
   ```powershell
   .\venv\Scripts\python.exe manage.py runserver
   ```
2. Abra o navegador e acesse: `http://127.0.0.1:8000`
3. Na tela de **Entrar**, digite seu **usuário** e **senha** e clique em **Entrar**.
   - Se desejar, alterne entre **Tema Claro** (sol) e **Tema Escuro** (lua) no canto superior direito. Cada usuário mantém sua própria preferência de tema.

---

## Passo 2 — Configurar a empresa e os usuários (primeira vez)

### Configurar dados e logo da empresa
1. No menu lateral esquerdo, clique em **Empresa & Temas**.
2. Preencha o **Nome da Empresa**, a **Cidade Padrão** e o **Rótulo da Assinatura** (ex.: `EBBEL`).
3. Envie a **Logo** da empresa (ela aparecerá no topo de todas as propostas e ordens de serviço).
4. Se quiser personalizar as cores do sistema, escolha o tema **Personalizado** e ajuste as cores. Depois, clique em **Salvar**.

### Cadastrar ou editar usuários *(somente Administrador `00 - admin`)*
1. No menu lateral, clique em **Usuários**.
2. Preencha o código (ex.: `05`), nome de usuário e senha e clique em **Cadastrar Usuário**.
3. Para alterar senha, código ou ativar/desativar um usuário existente, clique em **Editar** na linha correspondente.

---

## Passo 3 — Cadastrar Clientes, Construtoras e Empreendimentos *(opcional)*

Você pode cadastrar antes ou direto na hora de fazer a proposta:
- **Clientes:** no menu **Clientes → + Novo Cliente**, informe nome/razão social, CPF/CNPJ, telefone, e-mail, endereço e empreendimento/complemento.
- **Construtoras e Obras:** no menu **Construtoras**, cadastre a construtora e, dentro dela, adicione os **Empreendimentos / Obras** vinculados.

---

## Passo 4 — Criar uma nova proposta (em 3 etapas)

Em qualquer tela, clique em **+ Nova Proposta**. O sistema já abre a proposta preenchida com o texto padrão da empresa, pronta para você ajustar apenas o necessário.

### Etapa 1 — Documentação da Proposta
1. **Dados Gerais:** informe o **Título da Proposta** (ex.: *Esquadrias*), **Cidade** e **Data de Emissão**. O **Nº de Referência** é gerado automaticamente com a sua inicial e o ano (ex.: `000K_26`).
2. **Cliente e Obra:**
   - Digite o nome do **Cliente** (se já existir, selecione na lista para preencher os dados automaticamente; se for novo, basta digitar e ele será salvo junto com a proposta).
   - Se aplicável, informe **Construtora**, **Empreendimento**, **Condomínio** e **Apartamento**.
   - Em **Destinatários**, adicione uma ou mais pessoas de contato (ex.: `At. João`, telefone e e-mail).
3. **Introdução:** clique na modalidade desejada (**Fornecimento e Instalação**, **Somente Fornecimento** ou **Somente Instalação**) para atualizar o texto automaticamente.
4. **Normas Regulamentadoras (ABNT):** clique nos tópicos do projeto (*Fechamento de Sacada*, *Guarda-Corpo*, *Portas e Janelas Externas*, etc.). O sistema adiciona as normas correspondentes sem repetir normas iguais.
5. **Composição / Especificações Técnicas:** use as 3 abas (**1. Linha Especificada**, **2. Acabamento Superficial**, **3. Acessórios Utilizados**) para montar a especificação com um clique.
6. **Informações Importantes e Observações:** revise as cláusulas padrão (bloco retrátil) e adicione observações se precisar.
7. Clique em **Salvar e Avançar para Produtos e Serviços**.

---

### Etapa 2 — Produtos e Serviços (Tabelas e Orçamento)

Nesta etapa você monta uma ou mais tabelas de itens:

1. **Tipos de Tabela:**
   - **Principal (soma fixa):** entra sempre no valor total da proposta.
   - **Variação / Opção:** ideal quando você quer oferecer alternativas para o cliente (ex.: *Opção 1: Vidro Temperado*, *Opção 2: Vidro Laminado*). O sistema calculará automaticamente as condições de pagamento para cada opção.
   - Para serviços sem dimensões (ex.: mão de obra ou taxa), desmarque **Exibir Largura, Altura e m²?**.

2. **Como preencher os itens (3 formas):**
   - **Digitação manual:** preencha `Largura`, `Altura`, `Qtd` e `Descrição`. A área (`m²`) é calculada na hora. Você pode digitar o **Valor Total (R$)** (e ver quanto deu por m²) **ou** digitar o **Valor / m² (R$)** para calcular o total automaticamente.
   - **Colar do Excel / Google Sheets:** copie as linhas da sua planilha (`Ctrl+C`) e clique em **Colar Planilha (Ctrl+V)**.
   - **Importar arquivo:** clique em **Importar Planilha (.xlsx / .csv)** e selecione o arquivo.

3. Acompanhe o **Total** e a **Média / m²** na barra fixa inferior e clique em **Salvar e Avançar para Pagamento e Prazos**.

---

### Etapa 3 — Pagamento e Prazos

1. **Entrada (%) e Desconto à Vista (%):** digite apenas números inteiros de `0` a `100`.
   - Se colocar **Entrada = `0`** e **Parcelas = `4`**, o texto sai automaticamente como *"Pagamento parcelado em 4 vezes no valor de R$ ..."*.
   - Se colocar **Entrada > `0`** (ex.: `50%`) e **Parcelas = `1`**, sai *"Entrada de 50% no ato do aceite... e restante (50%) na entrega"*.
   - Se quiser definir um valor à vista fechado manualmente, preencha **Valor à Vista Manual (opcional)**.
2. **Prazos e Validade:** informe os dias úteis para **Recebimento de Material**, **Instalação** e a **Validade da Proposta**.
3. Clique em **Salvar e Visualizar Proposta**.

---

## Passo 5 — Visualizar em A4, Imprimir, Baixar, Duplicar ou Excluir

Na tela de visualização da proposta:
- A **Página 1** concentra todo o escopo técnico e comercial (ajustando-se para caber inteira na primeira folha).
- A **Página 2 em diante** mostra as tabelas de orçamento e as assinaturas centralizadas.
- No topo da tela, você pode:
  - **Imprimir** diretamente pelo navegador;
  - **Baixar PDF** pronto para enviar ao cliente;
  - **Baixar Word (.docx)** caso precise fazer algum ajuste manual no Word;
  - **Editar** qualquer uma das 3 etapas;
  - **Duplicar** a proposta para reaproveitar em outro orçamento (cria um novo código `_2`, `_3`, etc.);
  - **Excluir** a proposta (com confirmação).

> **Dica:** Na lista de **Propostas**, no **Início** e na ficha do **Cliente**, a barra de ações rápida também oferece esses botões com um clique.

---

## Passo 6 — Aprovar Proposta e Gerar Ordem de Serviço (OS)

Quando o cliente fechar o negócio:
1. Abra a proposta (na visualização ou na lista) e clique em **Aprovar / Gerar OS**.
2. O sistema marca a proposta como **Aprovada**, registra a **Data do Aceite** e abre a **Ordem de Serviço (OS)**.
3. A **Ordem de Serviço** traz todos os dados da obra, normas, composição, prazos e itens **sem exibir os valores financeiros**, ideal para enviar para a equipe de produção e instalação.
4. Você pode escrever **Observações da Ordem de Serviço** (instruções de obra/montagem) direto na tela da OS e baixar a OS em **PDF** ou **Word (.docx)**.

---

## Passo 7 — Acompanhar o Histórico (Logs)

No menu lateral, clique em **Logs** para ver o registro de quem **criou**, **editou**, **aprovou (OS)**, **duplicou** ou **excluiu** cada proposta, com data e hora.
