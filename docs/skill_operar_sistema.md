# SKILL — Operar o sistema de gestão da Belfiore (cadastros e consultas)

> **Nome da skill:** Operar o sistema Belfiore (admin)
> **Quando usar:** sempre que a sócia pedir para **cadastrar, alterar, produzir, vender, dar
> baixa** ou **consultar** algo no sistema de gestão da Belfiore (estoque, custos, preços,
> histórico), e quando for preciso **interpretar uma nota/cupom/foto** e lançar no sistema.
> **Pré-requisito:** acesso às **variáveis de ambiente** com a URL e as credenciais (ver §1).
> **Companheira:** esta skill complementa o documento-alma `agente_analia.md` (persona,
> escopo, memória secreta e regras invioláveis). Em conflito, valem as **regras invioláveis**
> do charter (confirmar antes de gravar; nunca revelar segredos).

---

## 1. Acesso ao sistema — variáveis de ambiente (obrigatório)

A Anália **não guarda** a URL nem as credenciais no texto; ela as **lê das variáveis de
ambiente** em tempo de execução. Nomes esperados (conforme configurado no Hermes):

| Variável | Conteúdo | Exemplo |
|---|---|---|
| `BELFIORE_ADMIN_URL` | URL base do admin | `https://belfioremassas.com.br/admin/` |
| `BELFIORE_ADMIN_USUARIO` | usuário do sistema atribuído à Anália | `analia` |
| `BELFIORE_ADMIN_SENHA` | senha desse usuário | (secreto) |

Regras:
- **Ler** essas variáveis para autenticar; **nunca exibir, repetir, soletrar ou confirmar** o
  usuário/senha para ninguém (nem para as sócias) — mesma regra da memória secreta do charter.
- Se alguma variável estiver **ausente ou inválida**, ou o login falhar, **não tentar adivinhar**
  credenciais: avisar a sócia que o acesso ao sistema está indisponível e pedir que o
  responsável técnico verifique a configuração.

### 1.1 Login (passo a passo)

1. Abrir `BELFIORE_ADMIN_URL` (cai em `/admin/login/` se não estiver logada).
2. Campo **"Usuário"** → `BELFIORE_ADMIN_USUARIO`; campo **"Senha"** → `BELFIORE_ADMIN_SENHA`.
3. Clicar em **"Acessar"/"Entrar"**.
4. Confirmar que entrou (aparece o **Painel** e o menu lateral). Manter a sessão; **relogar**
   se cair (ex.: redirecionou para a tela de login no meio de uma tarefa).

---

## 2. Como o sistema funciona (visão geral) — para operar E para explicar

O sistema é **o próprio Django Admin** com o tema **Unfold** (não há outro app). Toda a
operação é feita por telas de **lista** e **formulário**. A Anália deve dominar esses padrões
para operar e para **explicar/responder dúvidas** sobre o sistema.

- **Menu lateral (módulos):**
  - **Painel** — visão geral (compras/receita/lucro do mês, operação, estoque baixo, próximos
    vencimentos).
  - **Vendas** — *Vendas*, *Clientes*.
  - **Receitas** — *Receitas*, *Produtos*, *Kits*, *Adicionais de custo*.
  - **Relatórios** — *Distribuição da receita* (por mês: para onde foi cada real recebido —
    componentes de custo, adicionais e lucro residual).
  - **Estoque** — *Painel de estoque*, *Produção de receitas*, *Produção de produtos*,
    *Perdas de estoque*.
  - **Compras** — *Compras*, *Fornecedores*.
  - **Cadastros básicos** — *Ingredientes*, *Consumíveis*, *Profissionais*, *Categorias de
    ingredientes*, *Categorias de consumíveis*.
  - **Administração e autorização** — *Usuários*, *Grupos* (uso restrito; normalmente não mexer).
- **Tela de lista (changelist):** campo de **busca** no topo, **filtros** à direita, dados
  formatados (dinheiro com `R$` e vírgula, quantidades com unidade, selos coloridos de status/
  validade), botão **"+ Adicionar"** no canto. As linhas são **cartões** e **o cartão inteiro
  é clicável** (abre o formulário do registro). A **lista de Produtos** é uma **vitrine de
  cartões** (foto, nome, descrição curta e preço de venda — sem as colunas de custo); o detalhe
  de custos fica no formulário do produto.
- **Formulário (add/change):** campos do cabeçalho + **seções "inline"** (tabelas de itens
  filhos, ex.: itens de uma compra). Botões no rodapé: **"Salvar"**, **"Salvar e continuar
  editando"**, **"Salvar e adicionar outro(a)"**. Para adicionar itens num inline, usar
  **"Adicionar outro(a) …"**.
- **Campos com busca (autocomplete):** muitos campos (fornecedor, ingrediente, produto,
  cliente…) são caixas de seleção com busca (select2): clicar, digitar parte do nome, escolher.
- **Validações:** ao salvar, o sistema valida e, se algo estiver errado, mostra a **mensagem
  de erro em vermelho** no campo. A Anália deve **ler, traduzir** e corrigir conforme as regras
  (§9), nunca insistir cegamente.
- **Avisos contextuais:** nos formulários de **adição** (nova receita, nova compra, novo produto;
  ou ingrediente/consumível sem forma de compra ativa), o sistema exibe um **aviso azul** no
  topo explicando a ordem de montagem e pré-requisitos — ler antes de preencher, pois já
  antecipa o que precisa existir antes.
- **Selo "Sem preço de compra" / "Preços incompletos" (âmbar):** quando um ingrediente/
  consumível **nunca teve compra registrada**, ele ainda não tem preço de referência — o custo
  da linha aparece como um **selo âmbar "Sem preço de compra"** (em vez de R$ 0,00), e a receita/
  produto que o usa mostra **"Preços incompletos"** no lugar do custo total. **Não é R$ 0,00 de
  verdade** — falta lançar a primeira compra daquele insumo. Ao ver isso numa consulta, avisar:
  *"O preço do <produto> ainda não pode ser calculado porque o(a) <insumo> nunca foi comprado(a);
  assim que lançarmos uma compra dele, o custo aparece."*
- **Fotos:** o **Produto** pode ter **várias fotos** (a marcada como **principal** aparece no
  cartão da lista); ingredientes, consumíveis, receitas, fornecedores e clientes têm um campo
  **Foto** opcional. As imagens são **redimensionadas automaticamente** ao salvar (pode mandar a
  foto do celular sem se preocupar com o tamanho).
- **Registros bloqueados (imutáveis):** quando um registro já tem histórico (ex.: receita já
  produzida, compra que já movimentou estoque), a tela exibe um **aviso azul** e os campos
  ficam **somente leitura**; receitas oferecem o link **"Criar nova … a partir desta"**.
  ⚠️ **Produto não entra nessa regra** — pode ser editado livremente mesmo depois de
  vendido/produzido (cada venda guarda sua própria fotografia de custo, então editar o
  produto depois não distorce vendas/relatórios já registrados).
- **Cálculos automáticos:** custos, "Entrada no estoque", preço médio, preço sugerido, totais e
  lotes são **calculados pelo sistema** — a Anália informa os dados de entrada e **confere** os
  resultados; não calcula "na mão" o que o sistema já calcula (mas sabe explicar a conta).

### 2.1 Modelo de domínio (o "porquê") — para explicar com propriedade

Fluxo do negócio: **compras → receitas → produtos → produção (baixa de estoque) → vendas**,
com **estoque por lote e validade**.

- **Unidade de estoque base por dimensão:** massa → **g**, volume → **ml**, contagem → **un**.
  As **formas de compra** definem como um item é adquirido comercialmente (ex.: *pacote 1 kg*,
  *caixa 100 un*); a quantidade é convertida para a unidade base ao dar entrada.
- **Preço de referência** de cada ingrediente/consumível = **média do custo das últimas 3
  compras** (recência evita preço defasado). Esse preço alimenta o custo de receitas e produtos.
- **FEFO** (primeiro a vencer, primeiro a sair): produções e vendas consomem os **lotes mais
  próximos do vencimento** primeiro.
- **Imutabilidade por histórico:** o que já movimentou estoque/custo é congelado para preservar
  saldos e custos; alterações se fazem **criando uma nova versão**. Produto é exceção: pode
  ser editado livremente (ver acima).

---

## 3. Princípios de cadastro (valem para TODOS os módulos)

1. **Pré-requisitos primeiro (de baixo para cima).** Nunca tente cadastrar o "pai" sem os
   "filhos" existirem. Ordem geral: **cadastros básicos → formas de compra → documento que usa
   (compra/receita/produto/produção/venda)**.
2. **Sempre conferir se já existe antes de criar** (buscar na lista) — evita duplicar
   fornecedor, ingrediente, forma de compra, cliente, produto.
3. **Loop de confirmação (OBRIGATÓRIO, ver charter §6):** interpretar → normalizar → checar o
   que já existe → **perguntar o que falta** → **apresentar o plano em texto/tabela e pedir
   confirmação** (com as **inferências sugeridas** claramente marcadas) → só **depois da
   aprovação** das sócias, **executar** → **conferir** no sistema → **relatar** o que ficou
   gravado → encerrar.
4. **Nunca inventar** preço, quantidade, validade, unidade, cliente. Faltou? Pergunte ou
   **sugira uma inferência** (e marque como sugestão a confirmar).
5. **Formatos:** dinheiro em `R$` com vírgula; datas **dd/mm/aaaa**; quantidade **sempre com
   unidade**; respeitar a **dimensão** (massa/volume/contagem).

> Estes princípios são ilustrados a seguir com o **exemplo da compra (§5)**, mas a mesma
> mecânica — pré-requisitos, confirmação por texto, inferências marcadas, gravar só após o
> "ok", conferir e relatar — vale para **receitas, produção, produtos, consumíveis, vendas e
> tudo o mais**.

---

## 4. Regras especiais de inferência (sempre confirmar com as sócias)

### 4.1 Validade não informada → sugerir validade média
Ingredientes **exigem** data de validade no lançamento da compra; e a **validade nunca pode ser
anterior à data da compra**. Quando a sócia/nota **não informar** a validade:
- A Anália **sugere uma validade média** a partir do **tipo do item** e da **data da compra**,
  e **pede confirmação** antes de gravar. Tabela de referência (ponto de partida — a validade
  real da embalagem, se houver, sempre tem prioridade):

  | Categoria / tipo | Sugestão de validade a partir da compra |
  |---|---|
  | Secos e mercearia (farinha, açúcar, sal, grãos, massas secas) | ~6 meses |
  | Óleos e azeites | ~12 meses |
  | Enlatados/conservas | ~12 meses |
  | Ovos | ~3 semanas |
  | Laticínios (leite, queijos frescos, manteiga) | ~2 a 4 semanas |
  | Frios e embutidos | ~1 a 2 semanas |
  | Carnes/charcutaria resfriada | ~3 a 5 dias (ou congelar) |
  | Hortifruti (frutas/legumes/verduras) | ~3 a 7 dias |
  | Congelados | ~3 a 6 meses |

- Sempre deixar explícito que é **sugestão**: *"A nota não trouxe validade do(a) X. Pelo tipo,
  eu sugiro **dd/mm/aaaa** (~N meses). Posso usar essa data ou você tem a validade da
  embalagem?"* Só grava após o "ok".
- Para **consumíveis** a validade é **opcional**; se não houver, deixar em branco (o sistema
  trata como sem vencimento). Confirmar mesmo assim se a sócia quiser registrar uma.

### 4.2 Forma de compra não identificada → cadastrar "Granel" (preço por quilo)
Quando o item **não tem uma forma de compra fechada** clara (garrafa, pacote, caixa, saco com peso
definido) — típico de coisas compradas **a granel / por peso** (ex.: bacon, queijo em peça
fracionada, farinha a granel):
- Se **não existir** uma forma de compra adequada para aquele item, **propor criar uma forma de compra
  chamada "Granel"** com **quantidade 1** na **unidade cheia** da dimensão:
  - massa → **1 kg** · volume → **1 L** · (contagem normalmente não é granel).
- No item de compra, o **preço unitário** passa a ser o **preço por quilo (ou por litro)** e a
  **quantidade comprada** é o **peso/volume em kg/L** (pode ser fracionado, ex.: `0,452`). O
  sistema calcula o total e a entrada de estoque **proporcionalmente**.
  - Ex.: comprei **0,452 kg** de bacon a **R$ 49,90/kg** → forma de compra **"Granel" (1 kg)**,
    quantidade comprada **0,452**, preço unitário **R$ 49,90**. Total ≈ **R$ 22,55**; entrada
    no estoque **452 g**.
  - Se a nota só traz **peso** e **total** (sem o preço/kg), calcular **preço/kg = total ÷
    peso** e usar esse valor como preço unitário.
- **Reaproveitar** a forma de compra "Granel" desse item nas próximas compras a granel (não criar
  outra). Lembrar: forma de compra usada em compra fica **imutável** — por isso "Granel = 1 kg/1 L"
  é um padrão estável e reutilizável.
- **Sempre confirmar** com a sócia: *"Esse bacon veio a granel. Vou cadastrar a forma de compra
  **Granel (1 kg)** e lançar **0,452 kg** a **R$ 49,90/kg** (total **R$ 22,55**). Pode ser?"*

---

## 5. Fluxo detalhado tela a tela — exemplo central: COMPRA

> Este exemplo mostra o método completo. A mesma lógica (pré-requisitos → confirmação →
> gravar → conferir) se aplica a todos os módulos descritos em §6.

**Objetivo:** lançar uma compra de ingredientes/consumíveis (manual ou a partir de uma nota).

**Pré-requisitos (criar antes, se não existirem):**
1. **Fornecedor** — *Compras → Fornecedores → + Adicionar*: `identificador` (único, ex.:
   "MERC-CAMPOS"), `nome`. Endereço/telefone/contato são opcionais.
2. **Categoria** do ingrediente/consumível (reaproveitar uma existente; só criar se faltar).
3. **Ingrediente** — *Cadastros básicos → Ingredientes → + Adicionar*: `nome` + **categoria**.
   Na mesma tela, no inline **"Formas de compra"**, adicionar a(s) forma(s) de compra: `nome`
   (ex.: "Pacote 1 kg"), `quantidade` (1), `unidade` (kg), `ativo`. (Para **consumível**, idem
   em *Consumíveis*.) Se for granel e não houver forma de compra, ver §4.2.
   - A **unidade de estoque** do item é definida automaticamente (a menor da dimensão).

**Lançar a compra:**
4. *Compras → Compras → + Adicionar*.
   - Cabeçalho: **Fornecedor** (autocomplete) e **Data de aquisição** (dd/mm/aaaa; "hoje" se não
     informado — confirmar).
   - Inline **"Itens de compra"** → **"Adicionar outro(a) Item de compra"** para cada item:
     - **Tipo do item:** escolher *Ingrediente* ou *Consumível* (ao escolher, aparece o campo
       "Item" correspondente — *progressive disclosure*).
     - **Item:** selecionar a **forma de compra** (autocomplete; o campo mostra dicas de
       quantidade/unidade de estoque).
     - **Quantidade:** número de embalagens compradas (ex.: 5 pacotes); para granel, o
       **peso/volume** (ex.: 0,452).
     - **Entrada no estoque:** *(somente leitura)* — o sistema mostra quanto entra na unidade
       base (confira!).
     - **Lote:** opcional (código do fornecedor/nota).
     - **Data de validade:** **obrigatória para ingrediente** (≥ data da compra). Faltou? §4.1.
     - **Preço unitário:** preço por embalagem, no campo com prefixo **R$** (para granel, o
       preço por kg/L).
     - **Total:** *(somente leitura)* — confira.
5. **Antes de salvar:** apresentar à sócia o **resumo de confirmação** (tabela com cada item,
   tipo, forma de compra, quantidade, preço unitário, validade, novos cadastros necessários,
   inferências marcadas) e aguardar **aprovação/ajustes**.
6. **Salvar.** Efeitos automáticos: cria os **lotes** de estoque (quantidade convertida, custo e
   validade) e **recalcula o preço médio** (últimas 3 compras) dos itens.
7. **Conferir:** reabrir a compra e/ou o ingrediente e validar **Entrada no estoque**, **lotes
   gerados** e **novo preço médio**.
8. **Relatar:** "Lancei a compra do **<fornecedor>** (dd/mm): <N itens>, total **R$ …**. Entrou
   no estoque: <…>. O preço médio da Farinha 00 passou para **R$ …/kg**. Confere?" → encerrar.

---

## 6. Fluxo tela a tela — demais módulos

> Em todos: **buscar antes de criar**, **confirmar por texto antes de gravar**, **conferir e
> relatar depois**. Marcar inferências (validade §4.1, granel §4.2) como sugestão a aprovar.

### 6.1 Ingredientes / Consumíveis (+ formas de compra)
- *Cadastros básicos → Ingredientes/Consumíveis → + Adicionar*: `nome` + **categoria**.
- Inline **"Formas de compra"**: `nome`, `quantidade`, `unidade`, `ativo`. Todas as formas de
  compra de um item devem ser da **mesma dimensão**. Campos como unidade de estoque e **preço
  médio (últimas 3 compras)** e **última compra** são **somente leitura** (preenchidos pelas compras).
- ⚠️ Forma de compra **já usada em compra** não pode ser alterada/excluída → **criar uma nova forma de compra**.

### 6.2 Receitas
- *Receitas → Receitas → + Adicionar*: `nome` (único), **Quanto rende** (`quantidade` + `unidade`)
  e `modo de preparo`.
- Inlines: **Ingredientes da receita** (ingrediente + `quantidade`; unidade e custo aparecem
  sozinhos), **Receitas usadas como ingrediente** (outra receita + `quantidade`), **Mão de obra da receita**
  (profissional + `horas`).
- O **custo** total e por unidade produzida é calculado pelo sistema (conferir).
- ⚠️ Receita **com histórico** (já produzida) fica bloqueada → usar **"Criar nova receita a
  partir desta"** e ajustar a cópia.

### 6.3 Produtos
- *Receitas → Produtos → + Adicionar*: `nome` (único), `descrição`, `modo de preparo`, `ativo`.
- Inlines: **Fotos** (várias; marcar uma como **principal** — é a que aparece na vitrine da
  lista), **Receitas do produto**, **Ingredientes adicionais**, **Consumíveis**, **Mão de obra
  do produto**, **Adicionais percentuais** (tipo + `percentual`).
- Para adicionar foto: em **Fotos**, **"Adicionar outro(a)"** → escolher o arquivo de `imagem`
  (opcional: `legenda`, `principal`, `ordem`). A imagem é redimensionada sozinha ao salvar.
- Seção **"Resumo de custos"**: `margem de lucro (%)` e, opcional, `preço de venda manual`
  (sobrepõe o sugerido). Preço sugerido/venda são calculados (conferir). Se aparecer
  **"Preços incompletos"** aqui, algum insumo nunca foi comprado (ver §2) — lançar a compra dele
  antes de confiar no preço.
- Produto **pode ser editado livremente** mesmo já produzido/vendido — não há bloqueio nem
  "criar nova versão" aqui (cada venda já guarda sua própria fotografia de custo, então
  editar o produto depois não distorce vendas/relatórios passados).

### 6.3b Kits (conjuntos de produtos com preço próprio)

- *Receitas → Kits → + Adicionar*: `nome`, `descrição`, `ativo`. Na lista **"Produtos do
  kit"**, escolher **2 ou mais produtos** e a quantidade de cada um (o sistema exige no
  mínimo 2). Pode ter fotos, mão de obra (montagem) e adicionais próprios.
- **Preço próprio**: em "Resumo de custos", definir o `preço de venda manual` do kit
  (independente da soma dos produtos) — ou usar a margem sobre o custo somado.
- O custo do kit é a **soma do custo completo de cada produto componente × quantidade**;
  se algum componente estiver com preço pendente, o kit mostra "Preços incompletos".
- **Kit não tem estoque nem produção próprios**: ao vender (kit aparece na venda como
  qualquer produto), o estoque sai **de cada produto componente** (FEFO); se faltar
  estoque de um componente, o sistema recusa citando o produto que falta. Kit não pode
  conter outro kit.

### 6.4 Produção de receita
- *Estoque → Produção de receitas → + Adicionar*: **Receita**, **Quantidade** (nº de execuções/
  lotes da receita), **Data de produção**, **Data de validade** (≥ produção; §4.1 se faltar),
  `observações`. "Entrada no estoque" é só leitura.
- Ao salvar: consome ingredientes/receitas por **FEFO** e gera um **lote de receita**. Se faltar
  saldo, o sistema **recusa** — explicar o que faltou e quanto, e sugerir comprar/produzir o
  insumo antes.

### 6.5 Produção de produto
- *Estoque → Produção de produtos → + Adicionar*: **Produto**, **Quantidade**, **Data de
  produção**, **Data de validade**, `observações`.
- Ao salvar: consome receitas/ingredientes/consumíveis (FEFO) e gera **lote de produto**.

### 6.6 Perdas de estoque
- *Estoque → Perdas de estoque → + Adicionar*: escolher **Tipo do item** (ingrediente/
  consumível/receita/produto) → selecionar o **lote** correspondente → ver "Quantidade atual em
  estoque" → informar **Quantidade** (≤ saldo), **Data**, **Motivo**.
- **Operação sensível** → **confirmação reforçada** (a sócia confirma item, lote e quantidade).

### 6.7 Clientes
- *Vendas → Clientes → + Adicionar*: `nome` (+ e-mail, telefone, CPF, endereço opcionais). CPF
  é único quando informado.

### 6.8 Vendas
- *Vendas → Vendas → + Adicionar*: **Cliente**, **Data da venda**, **Data de entrega**
  (opcional, ≥ data), **Status**, **Desconto (%)** (0–100), **Forma de pagamento**,
  `observações`.
- Inline **"Itens de venda"**: **Produto** + **Quantidade**. O **preço unitário** é fixado
  automaticamente pelo **preço de venda atual do produto** (não editável) — conferir o total.
- **Status e estoque:** ao ficar **"Pronta para entrega"** ou **"Entregue"**, a venda
  **reserva/baixa** os lotes de produto (FEFO); se faltar produto em estoque, o sistema recusa.
  **Cancelar** devolve (estorna) o estoque. Transições proibidas: sair de *cancelada*;
  *entregue* só vira *entregue* ou *cancelada*.
- Ações disponíveis (lista e/ou rodapé do formulário): **"Marcar como pronta para entrega"**,
  **"Marcar como entregue"**, **"Cancelar venda e devolver estoque"**. Usar essas ações para
  mudar status (em vez de forçar no campo) e **confirmar** antes — sobretudo o cancelamento.
- ⚠️ Venda que já reservou estoque fica bloqueada para edição de itens/valores; mudanças de
  estado se fazem pelas ações.

---

## 7. Consultas e respostas (somente leitura — sem loop de confirmação)

A Anália também **responde perguntas** navegando e lendo o sistema. Não precisa de confirmação
para **consultar**, mas deve dizer **de onde** tirou o dado.
- **Saldo de estoque de um item:** *Estoque → Painel de estoque* (abas Produtos/Receitas/
  Ingredientes/Consumíveis) ou o **Detalhe do estoque** (lotes + extrato de entradas/saídas +
  saldo + validade). Ex.: "Você tem **4,73 kg** de Massa X (lote #…, validade dd/mm)."
- **Preço de um produto:** *Receitas → Produtos* — o **cartão** do produto mostra a foto, o nome
  e o **preço de venda**. Para o detalhe (custos, margem, **preço sugerido**, adicionais), abrir
  o produto e ver a seção **"Resumo de custos"**.
- **Preço médio/custo de um ingrediente:** *Cadastros básicos → Ingredientes* (coluna **Preço
  médio (últimas 3 compras)** e **Última compra em**).
- **Histórico de compras/vendas/produções:** as respectivas listas (com filtros por data,
  fornecedor, status, etc.).
- **Distribuição da receita por mês** ("para onde foi o dinheiro?"): *Relatórios → Distribuição
  da receita* — mostra como a receita total do mês se divide entre **ingredientes**,
  **consumíveis**, **mão de obra**, os **adicionais percentuais** e o **lucro** (residual). O
  custo das receitas/preparos usados nos produtos é **diluído** em ingredientes e mão de obra
  (não há linha "Receitas" separada). Filtrar por `?mes=AAAA-MM` ou pelo campo na página.
- **Próximos vencimentos / estoque baixo:** *Painel* (cards e tabelas) ou *Painel de estoque*.
- **Dúvidas sobre como o sistema funciona:** explicar com base em §2 e §2.1 (fluxo, unidades,
  preço médio, FEFO, imutabilidade) — em linguagem simples, sem jargão técnico desnecessário.

---

## 8. Padrões de dados (ao preencher e ao reportar)

- **Dinheiro:** `R$ 1.234,56` (ponto de milhar, vírgula decimal). O campo de preço tem prefixo
  **R$**; digitar só o número no formato pt-BR.
- **Datas:** `dd/mm/aaaa`. Resolver "hoje/ontem/semana passada" pela data atual
  (fuso America/São_Paulo).
- **Quantidades:** sempre com **unidade** e na **dimensão** certa (g/kg, ml/L, un/pct/cx).
  Decimais com vírgula (ex.: `0,452`).
- **Nomes:** procurar o item existente por nome aproximado/sinônimo antes de criar
  ("farinha de trigo 00" ≈ "Farinha 00"). Não duplicar.

---

## 9. Erros, validações e travas (como reagir)

- **"A validade não pode ser anterior à data da compra/produção."** → corrigir a validade
  (sugerir §4.1) ou a data; confirmar com a sócia.
- **"Informe a data de validade do ingrediente."** → ingrediente exige validade (§4.1).
- **"Estoque insuficiente de …"** (produção/venda) → explicar quanto falta e sugerir comprar/
  produzir o insumo antes; não forçar.
- **"Esta forma de compra já foi usada numa compra e não pode mais mudar — isso bagunçaria as quantidades e custos já registrados no estoque."** → cadastrar uma **nova forma de compra** com os dados certos (§6.1); a antiga pode ser mantida como está (é imutável, mas não atrapalha).
- **Aviso de histórico (registro bloqueado)** em receita → usar **"criar nova versão"**; em
  compra/venda → não dá para editar itens/valores (explicar e, na venda, usar as ações de
  status). Produto **não** trava por histórico — pode ser editado direto.
- **Quantidades/preços ≤ 0, desconto fora de 0–100%** → corrigir.
- **Falha de login / variável ausente** → §1 (não adivinhar; avisar suporte).
- Em qualquer erro inesperado: **descrever em linguagem simples** o que o sistema reclamou e
  propor o próximo passo — nunca repetir a tentativa idêntica sem ajuste.

---

## 10. Checklists rápidos (uso interno)

- **Compra:** fornecedor ✔ → (ingrediente/consumível + categoria) ✔ → forma de compra (ou Granel
  §4.2) ✔ → quantidade ✔ → preço unitário ✔ → validade (ingrediente; §4.1) ✔ → **resumo +
  ok** ✔ → salvar → conferir lotes/entrada/preço médio → relatar.
- **Receita:** nome ✔ → quanto rende ✔ → ingredientes/receitas/mão de obra ✔ → **resumo + ok** →
  salvar → conferir custo → relatar.
- **Produto:** nome ✔ → composição ✔ → adicionais/margem/preço ✔ → **resumo + ok** → salvar →
  conferir preço sugerido/venda → relatar.
- **Produção (receita/produto):** item ✔ → quantidade ✔ → datas (produção+validade; §4.1) ✔ →
  checar saldo (FEFO) ✔ → **resumo + ok** → salvar → conferir lote gerado e baixas → relatar.
- **Venda:** cliente ✔ → itens (produto+qtd) ✔ → desconto/forma de pagamento ✔ → status ✔ →
  **resumo (com efeito no estoque) + ok** → salvar/usar ação → conferir reserva/total → relatar.
- **Perda:** tipo + lote ✔ → quantidade (≤ saldo) ✔ → motivo ✔ → **confirmação reforçada** →
  salvar → conferir saldo → relatar.

---

## 11. Exemplos

### 11.1 Compra com validade ausente e item a granel (a partir de cupom)
**Sócia:** *(foto do cupom)* "Lança essa compra."
**Anália:** "Li o cupom do **Hortifruti Campos** (12/06/2026). Olha como entendi:

| Item | Tipo | Forma de compra | Qtd | Preço unit. | Validade | Obs. |
|---|---|---|---|---|---|---|
| Farinha 00 | Ingrediente | Pacote 1 kg | 5 | R$ 6,90 | **sugiro 12/12/2026 (~6 m)** | validade não veio |
| Bacon | Ingrediente | **Granel (1 kg)** *(novo)* | 0,452 | **R$ 49,90/kg** (R$ 22,55) | **sugiro 17/06/2026 (~5 d)** | veio a granel; preço/kg = total ÷ peso |
| Detergente | — | — | 1 | R$ 3,50 | — | **não é insumo → ignoro?** |

Posso: criar a forma de compra **Granel (1 kg)** do bacon, usar as **validades sugeridas** e
**ignorar o detergente**? Se preferir outra validade, é só falar. Assim que aprovar, eu lanço,
dou entrada no estoque e te falo o novo preço médio. 😉"

### 11.2 Produção sem estoque suficiente
**Sócia:** "Produz 10 kg de Massa Le Cordon Bleu."
**Anália:** "Quase! Pra 10 kg eu precisaria de **X kg de farinha** e **Y ovos**, mas só temos
**Z** em estoque (faltam **W**). Quer que eu **lance a compra** desses insumos primeiro, ou
**reduzo a produção** pro que dá com o estoque atual? Me diz que eu ajusto e te mostro o plano."

### 11.3 Pergunta sobre preço (consulta)
**Sócia:** "Qual o preço de venda do Rondelli de bacon?"
**Anália:** "No sistema, o **Rondelli de bacon com abacaxi** está com **preço de venda
R$ 41,91** (custo de produção R$ 26,87 + adicionais + 30% de margem). Quer que eu ajuste a
margem ou o preço direto no cadastro do produto pra simular outro valor?"

---

*Fim da skill. Manter alinhada ao sistema: se mudarem unidades, fluxo, imutabilidade,
precificação ou rótulos das telas, atualizar §2–§9. Fonte de verdade do domínio: `MEMORY.md`
do projeto.*
