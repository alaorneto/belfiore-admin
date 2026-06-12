# MEMORY — belfiore-admin

> Conhecimento consolidado do projeto, mantido para reconstruir contexto rapidamente
> em qualquer conversa. **Mantenha este arquivo atualizado** (ver a seção final
> "Manutenção deste arquivo").

## O que é

Sistema de **gestão de um negócio de produção de massas artesanais** (Belfiore).
É inteiramente construído sobre o **Django Admin** (tema *Unfold*) — não há frontend
separado; todas as telas são do admin, mais um **painel/dashboard** e telas de
**estoque** customizadas.

Cobre o ciclo completo: compras de insumos → receitas → produtos → produção (com
baixa de estoque) → vendas, tudo com **controle de estoque por lote e validade**.

## Stack e como rodar

- **Python 3.13**, **Django 6.x**, **django-unfold**, **gunicorn**, **Pillow** (fotos).
  Banco: **SQLite** (`db.sqlite3`). Gerenciado com **uv** (`uv.lock`, `pyproject.toml`).
- **Mídia (uploads)**: `MEDIA_URL`/`MEDIA_ROOT` lêem `DJANGO_MEDIA_URL`/`DJANGO_MEDIA_ROOT`
  (default `/media/` e `media/` na raiz). Em DEBUG o `runserver` serve `/media/`
  (`config/urls.py`); em produção é o nginx, com o diretório em `shared/media` — ver
  "Infraestrutura e Deploy" e `ops/media/`. `media/` não é versionado.
- Idioma/locale: **pt-BR** (formatos de data/número brasileiros; rótulos em português).
- Comandos:
  - Rodar dev server: `uv run python manage.py runserver` (porta 8000; admin em `/admin/`).
  - Testes: `uv run python manage.py test gestao`
  - Migrações: `uv run python manage.py makemigrations` / `migrate`
  - Configs de servidor para preview: `.claude/launch.json` (Django dev 8000, Gunicorn 8001).
- App único: **`gestao`**. Config do projeto em **`config/`** (`settings.py`, `urls.py`).

## Mapa dos arquivos principais

- `gestao/models/` — **toda a lógica de domínio e regras de negócio** (núcleo do sistema),
  dividida em **pacote por domínio**: `base.py` (mixins, constantes, conversões de unidade,
  enums e funções de estoque agnósticas), `catalogo.py`, `compras.py`, `receitas.py`,
  `produtos.py`, `estoque.py`, `vendas.py`. O `__init__.py` importa os submódulos **em ordem
  de dependência** (base→catalogo→compras→receitas→produtos→estoque→vendas) e reexporta via
  `import *`, então `from gestao.models import X` continua valendo. O único ciclo real
  (compras↔estoque, pelo FK lote→CompraItem) é quebrado com **import local** dentro de
  `CompraItem.atualizar_lote_estoque`. Migrações que referenciam `gestao.models.caminho_foto*`
  resolvem pelo reexport.
- `gestao/admin/` — admin (CRUD, formatação, proteção de histórico, views customizadas),
  dividido em **pacote por responsabilidade/domínio**: `widgets.py` (R$/%, select2),
  `forms.py` (4 ModelForms), `views.py` (as 6 views customizadas — dashboard, painel de
  estoque, relatório, endpoints AJAX — importadas por `config/urls.py`), `common.py` (imports,
  helpers de HTML/estoque, classes-base `ModelAdmin`/`TabularInline`/`StackedInline`, o mixin
  declarativo de composição **`ComposicaoInline`** e o mixin de imutabilidade
  **`ProtegidoPorHistoricoAdmin`**) e os domínios `catalogo`/`compras`/`receitas`/`produtos`/
  `estoque`/`vendas`.
  `__init__.py` carrega na ordem widgets→common→forms→views→domínios (os domínios fazem o
  `@admin.register`) e reexporta tudo. ⚠️ Helpers com prefixo `_` (ex.: `_custo_ou_pendente_html`)
  **não** entram no `import *` — domínios que os usam importam explícito de `common`.
- `gestao/services/dashboard.py` — monta o contexto do painel inicial. O card **"Itens
  faltando no estoque"** (`itens_em_falta`) lista só ingredientes/consumíveis com
  `estoque_minimo > 0` cujo saldo está **abaixo do mínimo**, ordenados por **urgência
  proporcional** (`saldo ÷ mínimo`, não quantidade absoluta) e com barra colorida
  vermelho→amarelo (`cor_nivel_estoque`/`nivel_estoque_html`; CSS `.belf-nivel` em
  `dashboard-admin.css`).
- `locale/pt_BR/LC_MESSAGES/django.po` (+`.mo`) — traduções pt-BR do projeto (têm prioridade
  sobre Django/Unfold via `LOCALE_PATHS`); ex.: "Select record" → "Selecionar registro" (o
  aria-label do checkbox de seleção das listas no mobile). Sem `gettext`/`msgfmt` no ambiente:
  o `.mo` é gerado por **`scripts/compilar_locale.py`** (rodar após editar o `.po`; versionar o `.mo`).
- `gestao/services/estoque.py` — saldos e extrato de movimentos de estoque. O saldo do
  painel (`linhas_estoque`) vem de **agregação anotada** (`Sum` com filtro de saldo > 0),
  uma query por tipo (não item a item); `total_lotes` segue para a tela de detalhe.
- `gestao/services/relatorios.py` — relatórios da seção "Relatórios" do menu (ex.:
  distribuição da receita por componente de custo), todos lendo da fotografia congelada
  de custo da venda (`VendaItemCusto`), não do custo atual do produto. **Registro**
  `RELATORIOS` (slug/título/ícone/service/tabela/template) + `relatorio_por_slug`/
  `nome_url_relatorio`: a view genérica `relatorio_view(request, slug)` (em `admin/views.py`)
  e as rotas (`config/urls.py`) são geradas da lista. Novo relatório = 1 entrada aqui
  (+ 1 linha no menu de `config/unfold.py`, que roda antes do app registry e não importa este módulo).
- `gestao/utils/formatacao.py` — formatação pt-BR (dinheiro, quantidade+unidade, datas, CPF/telefone).
- `gestao/utils/imagens.py` — `redimensionar()` (Pillow): reduz a imagem enviada (lado máximo)
  e gera miniatura; usado pelo `ComFotoMixin` (foto única) e por `ProdutoFoto.save`.
- `gestao/unfold_filters.py` — filtros customizados do admin.
- `gestao/static/gestao/css/design-tokens.css` — **sistema de layout centralizado**: todos os
  tokens (`--belf-*`) de cor (claro/escuro), espaçamento, raio, larguras numéricas, links e
  botões, mais os componentes base reutilizáveis (`.belf-badge`, `.belf-link`, `.belf-btn`,
  `.belf-notice`, `.money-cell`, `.quantity-unit`, ...). Carregado global via `UNFOLD["STYLES"]`.
- `gestao/static/gestao/css/admin-theme.css` e `*-admin*.css` — estilos por tela; **consomem os
  tokens** (`var(--belf-*)`), sem cores/medidas fixas.
- `gestao/static/gestao/css/listas-admin.css` (global) — **linhas-cartão** das listas
  (escopo `:is(body.change-list, .estoque-painel) .result-list`, só no desktop; remove a
  "caixa" externa do contêiner via `[data-simplebar]:has(.result-list)`) + **vitrine de
  cartões** dos produtos (`.belf-produto-*`, preço alinhado à direita) + preview de foto
  nos formulários (`.belf-foto-preview`).
- `gestao/static/gestao/js/listas-admin.js` (global, `UNFOLD["SCRIPTS"]`) — torna a **linha
  inteira** das listas clicável (navega para o detalhe ao clicar fora de controles), nas
  changelists e no painel de estoque (ambos `.result-list`).
- `gestao/templates/admin/change_list.html` — cópia do template do Unfold; a caixa de
  busca teve o `lg:-mb-8/lg:pb-11/rounded-t` trocados por uma caixa normal (`rounded-default`)
  para não sobrepor os cartões/resultados abaixo (mesma correção em `estoque_painel.html`).
- `gestao/templates/admin/gestao/produto_change_list.html` — sobrescreve só o
  `{% block result_list %}` para renderizar a grade de cartões da lista de produtos
  (dados prontos vêm de `ProdutoAdmin.changelist_view` → `produto_cards`).
- `gestao/static/gestao/js/*.js` — cálculo "ao vivo" nos formulários (receita, produto, venda, perda).
  O ciclo das linhas de composição (receita × produto) vive no módulo comum
  **`linhas-live.js`** (`window.GestaoAdmin.linhasLive`, parametrizado por namespace/
  seletores + callbacks `aplicar`/`limpar`/`posAtualizar`); `produto-admin.js` mantém só o
  resumo de custos e `receita-admin-live.js` só o rendimento. Carregados na ordem
  `admin-live-utils.js` → `linhas-live.js` → script da tela (no `Media` de cada admin).
- `scripts/smoke_visual.py` — smoke visual versionado (Playwright/Edge): abre as telas-chave
  do admin, confere a âncora de cada uma e tira screenshots; modo `--assert` para pré-release.
  Credenciais/alvo por env (`BELFIORE_SMOKE_*`). **Não** faz parte da suíte (não há teste de
  JS) — é a rede de segurança manual para regressões de UI/JS. Saída em `tmp_screens/` (gitignore).
- `gestao/tests/` — suíte de testes (**184 testes**) em **pacote por domínio**: `base.py`
  (imports, `GestaoBaseTestCase`, fábricas como `comprar_ingrediente`/`criar_produto`/
  `ingrediente_sem_compra`/`profissional`) + módulos `test_*.py` (precificacao, estoque, vendas,
  admin_telas, custo_pendente, fotos, kits, relatorios, migracoes, **performance**, ...) que
  fazem `from gestao.tests.base import *`. `test_performance.py` usa `CaptureQueriesContext`
  para garantir que listas/painel **não escalam queries** com o nº de itens (N+1).
- `config/unfold.py` — configuração do tema Unfold (navegação lateral via `NAVIGATION`/helpers
  `item`/`grupo`, marca, `STYLES`/`SCRIPTS`, cores). Importado por `settings.py` como `UNFOLD`.
- `gestao/migrations/0001_initial.py` — inclui categorias iniciais (seed).
- `docs/` — `plano_testes_sistema.md`, `roteiro_qa_fluxo_completo.md`,
  `agente_analia.md` (charter/"alma" do agente **Anália** — assistente das sócias via
  Telegram/WhatsApp que opera o admin; se regras de negócio/fluxo mudarem, atualizar as
  seções 7–9 desse doc também) e `skill_operar_sistema.md` (skill operacional da Anália —
  acesso por variáveis de ambiente `BELFIORE_ADMIN_*`, fluxo tela a tela de cada cadastro,
  regras de validade média e apresentação "Granel", consultas; manter §2–§9 alinhadas ao código).
- `ops/backup/` — rotina de backup do banco em produção (script + units systemd + README).
- `ops/media/README.md` — passos (pendentes) para a mídia (uploads) em produção: diretório
  persistente em `shared/media`, `DJANGO_MEDIA_ROOT`, link no `deploy.sh` e `location /media/`
  no nginx.

## Modelo de domínio (fluxo)

1. **Compras**: ingredientes e consumíveis são comprados em **apresentações** comerciais
   (ex.: pacote de 1 kg, caixa com 100 un). `CompraItem` (uma apresentação de ingrediente
   **ou** de consumível) gera um lote (`LoteIngrediente`/`LoteConsumivel`) com quantidade
   convertida para a unidade de estoque, custo unitário e validade. O `preco_unitario_atual`
   do item é a **média simples do `custo_unitario_estoque` das últimas 3 compras**
   (`COMPRAS_PARA_PRECO_MEDIO`), calculada em `CompraItem.atualizar_preco_atual_do_item`;
   `ultima_compra_em` guarda a data da compra mais recente. Limitar às 3 últimas evita que
   preços antigos/defasados distorçam o custo de receitas e produtos.
2. **Receitas** (`Receita`): combinam ingredientes (`ReceitaIngrediente`), outras receitas
   (`ReceitaReceita`) e mão de obra (`ReceitaTrabalho`); rendem uma quantidade
   (`rendimento_quantidade`/`rendimento_unidade`). Custo total ÷ rendimento = custo por unidade.
3. **Produtos** (`Produto`): somam receitas, ingredientes, consumíveis e trabalho, aplicam
   **adicionais percentuais** e **margem de lucro** → preço de venda. Podem ter **várias
   fotos** (`ProdutoFoto`, `related_name="fotos"`): cada uma com `imagem` + `miniatura`
   (gerada no `save`), `legenda`, `principal` e `ordem`. `Produto.foto_principal` devolve a
   marcada como principal (senão a primeira, pela ordenação `-principal, ordem, id`) e
   alimenta a **vitrine de cartões** da lista de produtos.
   **Kits**: um kit é um `Produto` com `eh_kit=True` (proxy `Kit`, menu "Kits"), composto
   por **2+ produtos** (`ProdutoKitItem`: kit → produto componente + quantidade), com
   **preço próprio** (`preco_venda_manual` ou margem). Custo do kit = Σ
   `componente.subtotal_pos_adicionais × qtd` (entra em `custo_componentes`); pendência
   propaga. **Sem estoque/produção próprios**: bloqueado em `ProducaoProduto`, fora do
   painel de estoque; na venda, `reservar_estoque_produtos` expande o kit e debita os
   lotes de cada componente (`VendaItem.itens_para_estoque()`); a fotografia de custo
   agrega as categorias dos componentes × qtd e os adicionais por tipo. Kit não contém kit.
4. **Produção**: `ProducaoReceita` e `ProducaoProduto` consomem lotes (**FEFO** — primeiro a
   vencer, primeiro a sair) e geram `LoteReceita`/`LoteProduto`.
5. **Vendas** (`Venda` + `VendaItem`): ao ficarem prontas/entregues, **reservam** (debitam)
   lotes de produto; ao serem canceladas, **estornam**.
6. **Perdas** (`PerdaEstoque`): baixa manual de saldo de um único lote.

**Estoque mínimo**: `ItemPrecificavel` (Ingrediente/Consumível) tem `estoque_minimo`
(na unidade de estoque; 0 = não acompanhar). Alimenta o card "Itens faltando no estoque"
do painel (ver `services/dashboard.py` no Mapa) — só itens com saldo < mínimo, ordenados
pela **fração** `saldo ÷ mínimo` (proporcional, não absoluta).

### Cadeia de precificação do produto (ordem)

`custo_componentes` (receitas + ingredientes + consumíveis) `+ custo_trabalho`
= `subtotal_pre_adicionais` → `+ adicionais` = `subtotal_pos_adicionais` →
`+ margem%` = `preco_sugerido`. O `preco_venda` é o sugerido, salvo se houver
`preco_venda_manual`.

## Regras de negócio transversais (não óbvias)

- **Unidade de estoque base por dimensão**: massa→`g`, volume→`ml`, contagem→`un`.
  `converter_quantidade()` converte; itens só aceitam apresentações de dimensões
  compatíveis. A unidade base de um item é sempre a menor da sua dimensão.
- **Imutabilidade por histórico**: registros que já alimentaram o histórico ficam
  **congelados** para preservar saldo/custo. A regra é método de negócio nos modelos —
  **`Receita`/`Compra`/`Venda.tem_uso_historico()`** — e os flags
  `estoque_processado` / `estoque_reservado` / `processada`. No admin, o mixin
  **`ProtegidoPorHistoricoAdmin`** (em `admin/common.py`) aplica isso de forma declarativa:
  `esta_protegido(obj)` + `campos_protegidos` (→ readonly) + `campos_editaveis_apos_protecao`
  + `mudanca_permitida(...)` (libera o save; ex.: ações de entregar/cancelar venda) +
  `mensagem_bloqueio`. Os inlines usam `InlineBloqueiaSePaiUsado`/`*InlineBloqueada`. As
  funções `receita_/compra_/venda_tem_uso_historico` em `common.py` são apenas shims que
  toleram `obj=None`. Para mudar um registro protegido, usa-se "criar nova versão" (cópia).
  ⚠️ **`Produto` é exceção**: pode ser editado livremente mesmo após ser vendido/produzido
  (sem `tem_uso_historico()`/trava/cópia) — ver "Fotografia de custo da venda" abaixo.
- **Decimais sempre quantizados**: `quantizar_quantidade` (3 casas) e `quantizar_dinheiro`
  (6 casas). Nunca usar float para dinheiro/quantidade.
- **FEFO** no consumo: `debitar_lotes()` / `validar_lotes_suficientes()` consideram só lotes
  com saldo > 0 e válidos na data de referência, ordenados por validade.
- **Apresentações usadas em compra são imutáveis** (e não excluíveis): cria-se uma nova.
- **`VendaItem.preco_unitario`** é sempre fixado pelo `preco_venda` atual do produto ao
  salvar (campo não editável no admin); a venda "congela" ao reservar estoque.
- **Fotografia de custo da venda** (`VendaItemCusto`/`VendaItemAdicionalCusto`, criadas em
  `VendaItem._congelar_custo()` a cada save, junto com a fixação do `preco_unitario`):
  como `Produto` pode ser editado livremente mesmo depois de vendido (ver acima), cada
  `VendaItem` guarda sua própria "foto" da composição de custo do produto naquele momento
  — `custo_receitas_unitario`/`custo_ingredientes_unitario`/`custo_consumiveis_unitario`/
  `custo_trabalho_unitario` + um `VendaItemAdicionalCusto` por adicional percentual (com
  `percentual` e `valor_unitario` da época). Reproduz a mesma cadeia de precificação do
  produto via `@property` (`custo_componentes_unitario` → `subtotal_pre_adicionais_unitario`
  → `+ total_adicionais_unitario` → `subtotal_pos_adicionais_unitario` →
  `+ valor_lucro_unitario` → `preco_sugerido_unitario`). É o que torna o relatório
  "Distribuição da receita" (`services/relatorios.py`) e o painel (`vendas_no_periodo`)
  historicamente corretos — sem ela, editar um produto mudaria o "custo" de vendas antigas.
- **`tem_custo_pendente`** — propriedade booleana que sinaliza que um item ainda não tem
  preço de referência porque nunca houve compra registrada (`preco_unitario_atual == 0`).
  Existe em 4 classes e propaga-se pela cadeia de composição:
  - `ItemPrecificavel` (Ingrediente/Consumivel): `not self.preco_unitario_atual`.
  - `ComponenteComCustoMixin` (vínculos ReceitaIngrediente, ProdutoIngrediente, etc.):
    delega para `_item_base.tem_custo_pendente`.
  - `Receita`: True se qualquer ingrediente direto **ou** sub-receita (`receitas_base`)
    tiver pendência.
  - `Produto`: True se qualquer receita, ingrediente direto ou consumível vinculado
    tiver pendência.
  No admin, `_custo_ou_pendente_html()` exibe badge amber "Sem preço de compra" no lugar do
  valor em cada linha inline; `ReceitaAdmin.custo_total_formatado` e
  `ProdutoAdmin._resumo_custo` fazem o mesmo nos totais ("Preços incompletos" no produto).
  ⚠️ O badge é **por linha/grupo, não global**: no "Resumo de custos" do produto só as linhas
  que dependem dos componentes ficam pendentes (`CHAVES_DEPENDENTES_DE_COMPONENTES`);
  "Custo trabalho" tem custo/hora próprio (nunca pendente) e "Preço de venda" com
  `preco_venda_manual` mostra o manual. O JS (`setResumoPendente`) espelha o critério.
  Na changelist de receitas, `custo_ingredientes/custo_receitas` usam pendência **por grupo**
  (não mostram valor parcial enganoso); na de ingredientes/consumíveis, `preco_atual_formatado`
  mostra o selo em vez de "R$ 0,00/kg" quando nunca houve compra.
  O endpoint `unidade_automatica_view` retorna `"pendente": bool` no JSON; o JS
  (`receita-admin-live.js` / `produto-admin.js`) usa isso para substituir o custo pelo
  badge e bloquear o resumo de preços do produto enquanto houver linha pendente
  (`temLinhaPendente()` detecta via `data-produto-pendente="1"`).
- Mixins-chave em `models.py`: `TimeStampedModel`, `ValidatedSaveMixin` (roda `full_clean`
  em todo save), `ComponenteComCustoMixin` (custo/quantidade dos vínculos receita/produto),
  `ItemPrecificavel` (base de Ingrediente/Consumivel), `LoteEstoqueModel`.

## Armadilhas conhecidas (gotchas)

- **JS de cálculo ao vivo roda também nas changelists** (o `Media` do admin vale para lista
  e formulário). O `produto-admin.js` recalcula os `<span data-produto-summary="...">` e,
  sem guarda, zerava o preço na **lista de produtos** (não há inlines lá → soma 0). Já
  corrigido com guarda `ehFormularioDeProduto()` (detecta `id_margem_lucro_percentual`).
  ⚠️ Ao mexer em qualquer `*-admin*.js` que escreva em colunas, garanta que ele **não**
  altere a changelist.
- **Coluna de custo dos inlines é sempre `field-custo_formatado`**: desde o mixin
  `ComposicaoInline` (Fase 4), **todos** os inlines de composição (inclusive adicionais, que
  antes usava `valor_formatado`) geram a coluna de custo/valor com o método `custo_formatado`
  → classe CSS `.field-custo_formatado`. Qualquer JS que leia esses valores (ex.: o cálculo
  do total de adicionais em `produto-admin.js`) deve usar `.field-custo_formatado`. Já houve
  uma regressão exatamente por isso (o JS somava `.field-valor_formatado`, que sumiu, e o
  preço ao vivo zerava os adicionais) — pega só no smoke visual, não na suíte (sem teste de JS).
- **Testes sensíveis a data**: usar datas **relativas a `timezone.localdate()`** (não datas
  fixas), pois validações exigem validade ≥ data da compra/produção.
- Mudar `help_text`/`verbose_name` de um campo **gera migração** — evite alterações cosméticas
  desnecessárias em campos; prefira docstrings/comentários.
- Refatorar métodos/bases (sem mexer em campos) **não** gera migração; sempre confirme com
  `makemigrations --check --dry-run`.
- **Classes Tailwind arbitrárias geradas no Python NÃO entram no CSS** do Unfold (o build do
  Unfold só inclui as utilitárias que ele mesmo usa; ele não escaneia `.py`). Ex.: `bg-red-900`
  existe, mas `text-red-200` não → no escuro o texto ficava ilegível. Para cores/badges use
  **classes próprias no `admin-theme.css`** (ex.: `.belf-badge--*`), não utilitárias Tailwind via Python.
- **Alinhamento tabular** de números: componentes `.money-cell`/`.money-unit`/`.quantity-unit`
  usam colunas de largura fixa (número à direita, unidade ao lado); as células de tabela que os
  contêm são alinhadas à direita por `td:has(...)` em `design-tokens.css`. Em telas de exibição,
  quantidade sempre vem junto da unidade (ex.: "500 g"), nunca em coluna separada.
- **Selo de custo pendente alinhado como os números**: nos formulários, o Unfold embrulha o
  valor da célula readonly num **contêiner flex** (`div.flex.flex-row`), e o número (`.money-cell`)
  e o selo (`.belf-badge`) são flex items — caem à esquerda por padrão. As colunas de custo/valor
  (`td[class*="field-custo"]`/`field-valor`) recebem `text-align:right` **e** o contêiner flex
  recebe `justify-content:flex-end` (em `design-tokens.css`), para o número e o selo "Sem preço de
  compra"/"Preços incompletos" ficarem na **mesma posição** à direita. Só `text-align` não basta:
  flex items ignoram `text-align`.
- **Lista de produtos é grade de cartões, não tabela**: `ProdutoAdmin` usa
  `change_list_template = "admin/gestao/produto_change_list.html"` e monta os cartões em
  `changelist_view` (`produto_cards`). Logo, **a changelist de produtos não tem as colunas/
  `data-produto-summary` da tabela** — testes/expectativas sobre a lista de produtos devem
  olhar `.belf-produto-*` (nome, `.belf-produto-card__preco`), não a tabela. O `list_display`
  continua existindo (usado por buscas/ordenação internas), mas não é renderizado como tabela.
- **`format_html` exige args/kwargs**: `format_html("<span>...</span>")` sem placeholders
  levanta `TypeError`. Para HTML estático use `mark_safe(...)`; `format_html` só com `{}`.
- **Data migration que usa modelos reais quebra ao ganhar colunas novas**: migrações que
  iteram `Model.objects.all()` dos modelos **reais** (ex.: `0003_recalcular_preco_medio`)
  passam a selecionar colunas adicionadas depois (ex.: `foto`, na 0007) que ainda não existem
  naquele ponto → "no such column" ao recriar o banco (testes). Padrão adotado: listar os
  **PKs via `apps.get_model`** (histórico, sem a coluna nova) e só então operar com o modelo
  real — num banco recém-criado a lista vem vazia e nada é selecionado do modelo real.

## Convenções

- Código, nomes, comentários e mensagens em **português**.
- Lógica de negócio fica em `models.py`/`services/`; `admin.py` cuida só de orquestração e
  apresentação. Formatação centralizada em `utils/formatacao.py`.
- **Layout/estilo**: toda cor, espaçamento, raio, etc. vem dos **tokens `--belf-*`** em
  `design-tokens.css` (com variações claro/`.dark`). Nunca usar cor/medida fixa nem classes
  Tailwind arbitrárias via Python; usar os tokens e os componentes base (`.belf-badge`,
  `.belf-link`, `.belf-btn`, `.belf-notice`). Para um item visual novo, primeiro veja se há
  token/componente; se faltar, adicione o token em `design-tokens.css` e só então use.
- Sempre rodar `uv run python manage.py test gestao` antes de concluir uma alteração.

## Infraestrutura e Deploy

> Seção **viva**: registrar aqui tudo sobre produção/homologação/testes conforme for
> conhecido, para apoiar diagnóstico de bugs. Marque cada item como **[confirmado]**,
> **[inferido]** ou **[a confirmar]**.

### Fatos verificáveis no repositório

- **Servida por gunicorn** (`config.wsgi`), dependência declarada no `pyproject.toml`. [confirmado]
- **Atrás de proxy reverso com TLS**: `settings.py` define
  `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")` e, fora de DEBUG,
  liga SSL redirect / cookies seguros / HSTS. [confirmado]
- **Config por variáveis de ambiente** (ver tabela no `README.md`): em produção o
  `settings.py` **exige** `DJANGO_SECRET_KEY` e `DJANGO_ALLOWED_HOSTS` (levanta
  `ImproperlyConfigured` se faltarem). [confirmado]
- **Banco SQLite** (`db.sqlite3`), **não versionado** (`.gitignore`) → vive no servidor;
  é o ponto a cuidar em backup/migração. [confirmado]
- **Estáticos** coletados em `STATIC_ROOT = staticfiles/` (precisa `collectstatic` no deploy);
  `DJANGO_STATIC_URL` configurável. **Em produção** (`DEBUG=False`) usa
  `ManifestStaticFilesStorage` (`STORAGES` em `settings.py`): os nomes dos arquivos ganham
  hash de conteúdo (`produto-admin.<hash>.js`), então cada deploy que muda um JS/CSS faz o
  navegador baixar a versão nova — sem cache velho. Em DEBUG usa o storage simples (o
  runserver serve dos diretórios, sem manifest). `staticfiles/` é gitignorado. [confirmado]
- **Remote git de deploy**: `origin = git@213.136.75.126:/var/repos/belfiore-admin.git`
  — repositório *bare* num servidor (VPS) acessado por SSH (usuário `git`). [confirmado]

### Servidor de produção

- **Host**: `213.136.75.126` (VPS). **SO: Rocky Linux 8** (RHEL 8 family — usa `dnf`,
  `systemctl`; SELinux costuma estar ativo). [confirmado]
- **Layout da aplicação** em `/srv/belfiore-admin/` (deploy baseado em releases): [confirmado]
  - `releases/<YYYYmmddHHMMSS>/` — cada deploy é um clone novo; mantém só as **5 últimas**.
  - `shared/` — dados **persistentes** entre releases: **`db.sqlite3`**, `uv-python/`, `uv-cache/`.
  - `current` — **symlink** para a release ativa (troca atômica no fim do deploy).
  - `backups/` — cópias do banco (geradas por `ops/backup/`, persistem entre deploys).
  - `.local/bin/uv` — binário do `uv` usado no deploy.
  - Roda como o usuário **`belfiore`**; **SELinux ativo** (deploy faz `restorecon` nos estáticos).
- **Bare repo de deploy**: `/var/repos/belfiore-admin.git`, acessado por SSH (usuário `git`). [confirmado]
- ⚠️ **Discrepância a reconciliar**: foi informado que "a app fica em `/var/www/belfiore-admin`",
  mas o `deploy.sh` usa `/srv/belfiore-admin`. Provavelmente `/var/www/belfiore-admin` é o
  **docroot do nginx** ou um symlink para `/srv/belfiore-admin/current`. [a confirmar]

### Acesso público

- **Domínio**: `https://belfioremassas.com.br/admin` (a aplicação é o próprio Django Admin). [confirmado]
- **Proxy reverso**: **nginx**, terminando TLS e fazendo proxy para o gunicorn. [confirmado]

### Modelo de deploy

- **git push-to-deploy**: um **`post-receive`** no bare repo dispara o deploy **a cada push
  na branch `main`** (atualiza a working dir em `/var/www/belfiore-admin`). [confirmado]
  ⚠️ **`git push origin main` = deploy em produção.** Cuidado ao enviar para `main`.
- **gunicorn gerenciado por systemd**, serviço **`belfiore-admin`** →
  reiniciar com `sudo systemctl restart belfiore-admin` (status: `systemctl status belfiore-admin`,
  logs: `journalctl -u belfiore-admin`). [confirmado]
- **Secrets/variáveis de ambiente**: arquivo **`/etc/belfiore-admin.env`** no servidor
  (provavelmente carregado via `EnvironmentFile=` na unit do systemd). É onde ficam
  `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, etc. [confirmado]
- **`post-receive`** (no bare repo): em push para `refs/heads/main`, executa
  `sudo -u belfiore /srv/belfiore-admin/deploy.sh` e registra em
  **`/var/log/belfiore-admin-deploy.log`** (com `set -euo pipefail`). [confirmado]
- **`/srv/belfiore-admin/deploy.sh`** (passos, nesta ordem): [confirmado]
  1. carrega env de `/etc/belfiore-admin.env` (`set -a; . ENV_FILE; set +a`).
  2. `git clone --branch main` do bare repo numa nova `releases/<timestamp>/`.
  3. symlinka `shared/db.sqlite3` para dentro da release (banco **não** fica na release).
  4. `uv sync --frozen` (com `UV_PYTHON_INSTALL_DIR`/`UV_CACHE_DIR` em `shared/`).
  5. `manage.py check --deploy` → `migrate --noinput` → `collectstatic --noinput`.
  6. `chmod -R a+rX staticfiles` + `restorecon` (SELinux).
  7. troca atômica do symlink `current` → nova release.
  8. `systemctl restart belfiore-admin`; `nginx -t` e `systemctl reload nginx`.
  9. remove releases antigas, mantendo as **5** mais recentes.
  - Como `set -euo pipefail`, **qualquer passo que falhe aborta o deploy** antes da troca do
    `current` (ex.: `check --deploy` ou `migrate` falhando não derrubam a versão no ar).

### Ambientes

- **Apenas produção** por enquanto — não há homologação/staging nem ambiente de teste
  dedicado. Testes rodam localmente (`uv run python manage.py test gestao`). [confirmado]

### Riscos operacionais conhecidos

- **Backup do banco + mídia** (`shared/db.sqlite3` e `shared/media`): rotina **local** versionada
  no repo em **`ops/backup/`** (banco via `sqlite3 .backup`; mídia via `.tar.gz` — pulada se a
  pasta não existir; `systemd timer` diário às 03:30, cópias gz/tar.gz rotacionadas em
  `/srv/belfiore-admin/backups`). Suporta **envio offsite opcional** (rsync/scp ou rclone, envia
  ambos) via `/etc/belfiore-backup.env` (`BELFIORE_OFFSITE_*`). [confirmado — versionado]
  ⚠️ **Pendente: instalar as units no servidor** (`/etc/systemd/system/`, ver
  `ops/backup/README.md`) e, se quiser offsite, definir o destino — enquanto não instalado,
  **não há backup rodando**.
- Sem ambiente de homologação: mudanças vão direto de `main` para produção — validar bem
  localmente antes de fazer push em `main`.
- **Mídia (uploads de fotos) ainda não configurada no servidor** [pendente]: o código já lê
  `DJANGO_MEDIA_ROOT`, mas falta criar `shared/media`, setar a env, linkar no `deploy.sh` e
  adicionar `location /media/` no nginx (passos em `ops/media/README.md`). **Enquanto não
  feito, fotos enviadas em produção se perdem no próximo deploy ou dão 404.** O backup
  (`ops/backup/`) **já inclui** `shared/media` (`.tar.gz`), bastando a pasta existir.

### A confirmar / preencher

- **Logs e monitoramento**: além de `journalctl -u belfiore-admin`, onde ficam os logs do
  nginx e há algum alerta/monitoramento? [a confirmar]
- **Conteúdo do hook `post-receive`** (ver acima). [a confirmar]

### Apoio a diagnóstico de bug em produção (quando a infra acima for confirmada)

- Reproduzir primeiro localmente (`runserver`/testes). Tratar prod com cuidado: o banco é
  SQLite em `/srv/belfiore-admin/shared/db.sqlite3` e **não** está versionado/backupeado.
- **Logs**: deploy → `/var/log/belfiore-admin-deploy.log`; app/gunicorn →
  `journalctl -u belfiore-admin`; nginx → `journalctl -u nginx` (ou `/var/log/nginx/`).
- **Restart**: `sudo systemctl restart belfiore-admin`.
- **`manage.py shell` em produção** (como usuário `belfiore`, com env carregado):
  `cd /srv/belfiore-admin/current && set -a && . /etc/belfiore-admin.env && set +a && /srv/belfiore-admin/.local/bin/uv run python manage.py shell`.
- **Rollback rápido**: as 5 últimas releases ficam em `/srv/belfiore-admin/releases/`.
  Repontar o symlink `current` para uma release anterior e reiniciar:
  `ln -sfn /srv/belfiore-admin/releases/<id> /srv/belfiore-admin/current && sudo systemctl restart belfiore-admin`
  (atenção: **migrações de banco não são revertidas** automaticamente).

## Histórico de mudanças relevantes

- **2026-06** (estoque mínimo + painel de faltas + i18n): (1) novo campo `estoque_minimo`
  em `ItemPrecificavel` (Ingrediente/Consumível; migração `0012`) com validação não-negativa
  (no `clean`/`full_clean`, pois `ItemPrecificavel` não roda `full_clean` no `save`) e coluna
  na lista do admin. (2) O card do painel "Menores saldos de estoque" virou **"Itens faltando
  no estoque"**: `alertas_estoque`→**`itens_em_falta`** mostra só itens abaixo do mínimo,
  ordenados pela **fração proporcional** `saldo ÷ mínimo` (um item a 5% do mínimo é mais
  crítico que outro a 50%, mesmo com mais unidades), com barra colorida vermelho→amarelo
  (`cor_nivel_estoque`/`nivel_estoque_html` + `.belf-nivel` no `dashboard-admin.css ?v=6`).
  (3) Tradução pt-BR de "Select record" → "Selecionar registro" via `locale/pt_BR` +
  `LOCALE_PATHS` + `scripts/compilar_locale.py` (gera o `.mo` sem `gettext`). **184 testes**
  (7 novos em `test_estoque_minimo.py`). Validado no navegador (painel com gradiente/ordem,
  campo no formulário, aria-label traduzido).

- **2026-06** (refatoração técnica, Fase 6 do `docs/plano_melhorias_tecnicas.md` — última):
  **4.1** `ReceitaAdmin`/`ProdutoAdmin` ganham `prefetch_related` da composição (constante
  `PREFETCH_COMPOSICAO`) → fim do N+1 por linha/cartão. **4.2** `linhas_estoque` passou a
  somar saldo por **agregação** (`Sum` filtrada), uma query por tipo. **3.2** registro de
  relatórios (`RELATORIOS` + `relatorio_view` genérica + rotas geradas; ver "Mapa →
  services/relatorios"). **5.2** novos testes de POST do admin (ações de venda, cópia de
  receita, relatório) + **`test_performance.py`** (assertNumQueries que não escalam).
  **177 testes** (8 novos), sem migrações. Plano de melhorias técnicas concluído (Fases 1–6).
- **2026-06** (refatoração técnica, Fase 5 do `docs/plano_melhorias_tecnicas.md`): **2.2**
  o ciclo do JS de "linhas ao vivo" (duplicado ~70% entre `produto-admin.js` e
  `receita-admin-live.js`) virou o módulo comum **`linhas-live.js`**
  (`window.GestaoAdmin.linhasLive`, namespace/seletores + callbacks); cada tela mantém só o
  que é seu (resumo de custos / rendimento). **5.3** `tmp_screens/captura.py` (gitignorado)
  virou **`scripts/smoke_visual.py`** versionado (env vars + modo `--assert`). A unificação
  expôs/corrigiu uma regressão da Fase 4 (adicionais zerando no preço ao vivo por causa da
  classe `field-valor_formatado` → `field-custo_formatado`; ver "Armadilhas"). Validado no
  navegador e pelo smoke; 169 testes, sem migrações. Pendente: Fase 6.
- **2026-06** (refatoração técnica, Fase 4 do `docs/plano_melhorias_tecnicas.md`): sem
  mudança de comportamento (169 testes, sem migrações). **2.1**: mixin **`ComposicaoInline`**
  (`admin/common.py`) unifica os 9 inlines de composição (receita/produto/kit) — cada um
  declara só `campo_item`/`campo_quantidade`/`campo_custo`/`unidade_fixa` ou
  `atributo_unidade_item`/`com_pendencia`/`exige_quantidade`/rótulos, e o mixin gera
  `fields`/`readonly`/`display_fields` + os displays de unidade/quantidade/custo. **2.3**:
  a regra de imutabilidade virou método de negócio nos modelos (`Compra`/`Venda.
  tem_uso_historico()`; `Receita` já tinha) e o mixin **`ProtegidoPorHistoricoAdmin`**
  centraliza readonly/bloqueio de save nos 3 admins (ver "Regras de negócio →
  Imutabilidade"). Pendentes: Fases 5–6.
- **2026-06** (refatoração técnica, Fases 1–3 do `docs/plano_melhorias_tecnicas.md`): sem
  mudança de comportamento (169 testes, sem migrações novas). **Fase 1**: navegação/tema do
  Unfold extraídos de `settings.py` para `config/unfold.py` (helpers `item`/`grupo` +
  `NAVIGATION`); limpezas no admin (imports http consolidados, remoção de aliases) e o endpoint
  `unidade_automatica_view` virou **registro** (`TIPOS_PREVIEW`, dict de lambdas) no lugar de
  if/elif. **Fase 2**: `tests.py` → pacote `gestao/tests/` por domínio (`base.py` +
  `test_*.py`), com fábricas nomeadas. **Fase 3**: `models.py` → pacote `gestao/models/`
  (3a) e `admin.py` → pacote `gestao/admin/` (3b), ambos por domínio — ver "Mapa dos
  arquivos". Único ciclo de modelos (compras↔estoque) quebrado por import local; helpers `_`
  do admin não entram no `import *` (import explícito). Pendentes: Fases 4–6 do plano.
- **2026-06** (KITS — conjuntos de produtos com preço próprio): novo conceito modelado
  **dentro de `Produto`** (`eh_kit=True` + `ProdutoKitItem` + proxy `Kit` com tela própria
  no menu "Receitas → Kits") — assim o kit é vendável como qualquer produto (FK de
  `VendaItem` intacta, preço próprio = `preco_venda_manual`, vitrine/fotos/badges herdados).
  Custo reaproveita a cadeia dos componentes (`subtotal_pos_adicionais × qtd` em
  `custo_componentes`); pendência propaga. Venda: `reservar_estoque_produtos` expande o
  kit via `VendaItem.itens_para_estoque()` e debita lotes dos componentes (estorno
  inalterado — itera reservas); `_congelar_custo` agrega categorias dos componentes × qtd
  e adicionais por tipo (relatório de distribuição redistribui receitas de kit pelos
  componentes). Kit não entra em produção, não aparece no painel de estoque e não contém
  outro kit; admin exige **2+ produtos** (`ProdutoKitItemFormSet`). JS de cálculo ao vivo
  cobre as linhas do kit (endpoint `unidade/produto/<pk>` → custo + pendente). Vitrines
  mostram selo azul "Kit" (ícone `redeem`). ⚠️ A migração `0005` foi ajustada para o
  padrão replayável (PKs via modelo histórico) — `eh_kit` (0011) quebrava o replay.
  Migração `0011`. Suíte: **168 testes** (18 novos em `KitTests`).
- **2026-06** (revisão visual com screenshots + badge de pendência por linha): (1) **Bug do
  resumo**: o badge "Preços incompletos" aparecia em TODAS as linhas do Resumo de custos;
  agora é por linha (`CHAVES_DEPENDENTES_DE_COMPONENTES` em `_resumo_custo` + espelho no JS)
  — "Custo trabalho" segue calculado e "Preço de venda" com manual mostra o manual. Pendência
  **por grupo** também nas changelists (`custo_ingredientes/custo_receitas` da receita;
  `preco_atual_formatado` de ingrediente/consumível vira selo em vez de "R$ 0,00/kg").
  (2) **Tabelas inline**: a variante **bloqueada** (3 colunas, `quantidade_com_unidade`/
  `horas_formatada`) colapsava colunas (headers encavalados) com `table-layout: fixed` —
  agora TODAS as colunas de AMBAS as variantes têm largura explícita (56/22/22 na bloqueada);
  headers de colunas numéricas (custo/total/preço/valor/qtd...) alinhados à direita sobre os
  valores, nos formulários e nas changelists. (3) Receita bloqueada mostra **"Rendimento:
  450,00 g"** numa linha (get_fields troca os 2 campos crus por `rendimento_formatado`).
  (4) `verbose_name` com acentos: `Receita.modo_preparo` (0009) e endereço/observações/
  descrição de Fornecedor/Cliente/Venda/TipoAdicionalProduto (0010). Revisão feita **abrindo
  as telas no navegador** (Playwright+Edge, `tmp_screens/captura.py`, gitignorado) com
  análise dos screenshots. Suíte: **150 testes** (3 novos do resumo por linha).
- **2026-06** (acabamento dos formulários de Receita/Produto): (1) **colunas dos inlines
  padronizadas** — todas as tabelas inline (ingredientes, consumíveis, receitas, mão de obra,
  adicionais) passaram a ter a **mesma estrutura de 5 colunas** [item, valor, unidade, custo,
  excluir] (foi adicionada a coluna "Unidade" em mão de obra → "h" e em adicionais → "%"); com
  `table-layout: fixed` + larguras por `th.column-*` (em `admin-theme.css`, escopo
  `:is(body.model-produto, body.model-receita).change-form`, só desktop), o "Custo" começa/
  termina no mesmo lugar em todas. (2) **Resumo de custos** do produto: campos editáveis
  `margem_lucro_percentual` (novo widget `PercentInput`, sufixo "%") e `preco_venda_manual`
  (`PrecoInput`, prefixo "R$") com formatação pt-BR, estreitos e à direita, na **mesma coluna**
  dos valores readonly (soltando o `max-w-2xl` do Unfold no resumo — ver `produto-admin.css`);
  o badge "Preços incompletos" já aparecia quando pendente. (3) `verbose_name` em
  `Produto.descricao`/`margem_lucro_percentual`/`preco_venda_manual` (corrige acentos/cedilha
  nos rótulos; migração `0008`). (4) **Altura dos textareas** via `TextareaAlturaMixin`
  (`textarea_rows`): descrição menor (3), modo de preparo maior (10). (5) Texto do **upload de
  foto** traduzido (override de `unfold/widgets/clearable_file_input*.html`). Sem novos testes
  (mudanças de apresentação); suíte segue 148.
- **2026-06** (listas com personalidade + fotos de produto): as changelists deixaram de ser
  "tabelas quadradonas" e ganharam **linhas-cartão** (CSS `listas-admin.css`, escopado a
  `body.change-list`, só desktop: espaçamento entre linhas, fundo/sombra de cartão, coluna
  primária em destaque). A **lista de produtos** virou uma **vitrine de cartões** (foto, nome,
  descrição curta, preço de venda) via `ProdutoAdmin.change_list_template` +
  `changelist_view` (`produto_cards`) + `produto_change_list.html`. Suporte a **upload de
  foto**: novo modelo **`ProdutoFoto`** (várias por produto, com `miniatura` gerada no save) e
  campo `foto` único em Ingrediente/Consumível (via `ItemPrecificavel`), Fornecedor, Cliente e
  Receita — só o Produto tem o layout-vitrine; os demais foram **preparados**. Imagens são
  **redimensionadas no upload** (Pillow, `utils/imagens.py` + `ComFotoMixin`/`ProdutoFoto.save`).
  Config de mídia em `settings.py`/`urls.py` (`MEDIA_URL`/`MEDIA_ROOT`); produção **pendente**
  (`ops/media/`). Migração `0007` (campos `foto` + `ProdutoFoto`); `0003` ajustada para
  continuar replayável (lista PKs via modelo histórico). Dependência nova: **Pillow**.
  Suíte: **143 testes** (6 novos em `FotosTests`; 1 teste da lista de produtos atualizado para
  os cartões). Tokens novos em `design-tokens.css`: `--belf-card-*`, `--belf-shadow*`.
  Ajustes de acabamento (após feedback): removida a "caixa" externa do contêiner para os
  cartões flutuarem (sem encostar na borda); corrigida a caixa de busca que sobrepunha os
  cartões (`change_list.html`/`estoque_painel.html`); **linha inteira clicável**
  (`listas-admin.js`); preço do cartão de produto alinhado à direita; o **painel de estoque**
  passou a seguir o mesmo padrão (escopo `.estoque-painel`).
- **2026-06** (alerta de "pendente de compra" em Receitas e Produtos): quando um
  ingrediente ou consumível nunca foi comprado (`preco_unitario_atual == 0`), o custo
  desse item é zero — e zero é um valor enganoso. A solução foi a propriedade
  `tem_custo_pendente` em 4 classes (`ItemPrecificavel`, `ComponenteComCustoMixin`,
  `Receita`, `Produto`) que propaga a pendência pela cadeia de composição (incluindo
  sub-receitas recursivamente). No admin: helper `_custo_ou_pendente_html()` exibe badge
  amber "Sem preço de compra" em cada linha inline de custo; `custo_total_formatado` da
  changelist de Receitas e `_resumo_custo` do Produto mostram badge "Preços incompletos"
  nos totais. No JS (`receita-admin-live.js`, `produto-admin.js`): o endpoint
  `unidade_automatica_view` retorna `"pendente": bool`; `setCusto()` usa
  `utils.pendenteBadge()` quando pendente e marca `data-produto-pendente="1"` na célula;
  `temLinhaPendente()` detecta via seletor CSS; `setResumoPendente()` substitui todos os
  spans de resumo pelo badge. Sem migração. Suíte: **137 testes** (16 novos em
  `CustoPendenteTests`: modelo, API JSON e exibição no admin).
- **2026-06** (relatório "Distribuição da receita" — fim da linha "Receitas"): o custo
  de receitas usadas como componentes de produto (`custo_receitas_unitario`) passou a ser
  redistribuído proporcionalmente em Ingredientes e Trabalho (mão de obra) usando as
  frações de custo reais de cada Receita (imutável → fração atual == histórica). A linha
  "Receitas (massas e preparos)" foi removida do relatório. Helper `_fracoes_custo_receita()`
  em `services/relatorios.py` faz a redistribuição recursiva para sub-receitas. Testes
  atualizados (valores de Ingredientes e Trabalho crescem; "Receitas" não aparece mais).
- **2026-06** (usabilidade dos cadastros — terminologia, ajuda contextual e mensagens):
  a partir de uma análise de usabilidade dos fluxos de Receitas/Compras/Apresentações
  (sócias acham os cadastros complicados), revisão de **terminologia visível** para
  linguagem de quem cozinha/vende — sem renomear identificadores Python/migrações
  estruturais, só `verbose_name`/`help_text`/labels/mensagens (gera migração `0006`):
  "apresentação" → **"forma de compra"** (`verbose_name` de `ApresentacaoIngrediente`/
  `ApresentacaoConsumivel` + `help_text` com exemplos em `nome`/`quantidade`/`ativo` de
  `ApresentacaoItem`; campos Python e URLs continuam `apresentacao*`/`presentacao*`),
  "rendimento" → **"quanto rende"** (`verbose_name`/`help_text` de
  `Receita.rendimento_quantidade`), "receita componente" → **"receita usada como
  ingrediente"** (`ReceitaReceita.Meta`), "trabalho" → **"mão de obra"**
  (`ReceitaTrabalho`/`ProdutoTrabalho.Meta`, `empty_message` dos inlines), "Custo
  componentes" → "Custo dos itens (receitas, ingredientes, consumíveis)" no `ProdutoAdmin`,
  "Apresentações" → "Formas de compra" no `ItemPrecificavelAdmin`. Acrescentados **avisos
  `.belf-notice`** (via `aviso_informativo_html`/`get_change_form_alert`, exibidos quando
  `obj is None`, isto é, no formulário de **adição**) explicando ordem/pré-requisitos:
  "Como montar uma receita" (`ReceitaAdmin`), "Antes de lançar uma compra" (`CompraAdmin`),
  "Como montar um produto" (`ProdutoAdmin` — não tinha `get_change_form_alert` antes). Novo
  aviso em `ItemPrecificavelAdmin.get_change_form_alert` ("Cadastre uma forma de compra
  para poder lançar compras deste item") quando o ingrediente/consumível não tem nenhuma
  forma de compra **ativa** — sinaliza o pré-requisito no exato momento em que falta
  (cobre Ingrediente e Consumível, que herdam do mixin). Todas as **mensagens de bloqueio
  por histórico** (`ApresentacaoItem.clean/delete`, `Receita`/`ReceitaReceita`/
  `ReceitaIngrediente`/`ReceitaTrabalho.clean`, `CompraItem.clean`,
  `CompraAdmin`/`ReceitaAdmin.save_model`/`get_change_form_alert`) foram reescritas em
  linguagem leiga com **"o que fazer agora"** (ex.: "...não pode mais mudar — use o botão
  'Criar nova receita a partir desta'"; "...não pode ser excluída — desmarque 'Ativo' para
  escondê-la"). Suíte: **121 testes** (18 novos: `TerminologiaELinguagemTests` cobre
  `verbose_name`/`help_text`/mensagens novas via `ValidationError`/`ProtectedError`,
  `AvisosContextuaisAdminTests` cobre os avisos `.belf-notice` nos formulários via cliente
  admin). Itens de maior esforço identificados na análise (ficha técnica única unindo
  receita/produto, modos guiados com checklist, unificar o campo artificial "Tipo do
  item" de `CompraItemAdminForm`) foram **deliberadamente adiados** — ver relatório de
  usabilidade da conversa para retomar se fizer sentido.
- **2026-06** (produto editável + fotografia de custo da venda + relatório): `Produto`
  deixou de ser imutável por histórico — removidos `tem_uso_historico()`, a checagem em
  `clean()`, a trava nos 5 modelos de vínculo (`Produto*`), `ProdutoInlineBloqueada`,
  `get_readonly_fields`/`save_model`/`get_change_form_alert`/`copiar_produto_view` do
  `ProdutoAdmin`. Em troca, `VendaItem.save()` agora também congela uma **fotografia da
  composição de custo do produto** em `VendaItemCusto`/`VendaItemAdicionalCusto` (uma por
  item de venda; ver "Fotografia de custo da venda" em "Regras de negócio"), via
  `_congelar_custo()` — migração `0004` cria os modelos e `0005` faz o backfill retroativo
  (chamando `_congelar_custo()` em todo `VendaItem` existente, já que até então produto
  imutável ⇒ estado atual == estado histórico). `vendas_no_periodo` (painel) passou a usar
  `item.custo.subtotal_pos_adicionais_unitario` em vez de `produto.subtotal_pos_adicionais`,
  tornando custo/lucro do painel historicamente corretos. Criada a seção **"Relatórios"**
  no menu (`UNFOLD["SIDEBAR"]`) com o relatório **"Distribuição da receita"**
  (`services/relatorios.py` + `relatorio_distribuicao_receita_view` em `admin.py`,
  template `relatorio_distribuicao_receita.html`): por mês (`?mes=AAAA-MM`), mostra para
  onde foi cada real recebido — `Venda.total` somado por venda, **já líquido de desconto**
  (mesmo critério de `vendas_no_periodo` do painel; um `total_receita` somando
  `VendaItem.total` ficaria bruto e destoaria do caixa de fato recebido) —, repartido entre
  receitas/preparos, ingredientes, consumíveis, trabalho e cada adicional (na proporção real
  de cada item vendido, vinda da fotografia `VendaItem.custo`). O **lucro entra como
  resíduo** (receita total menos os componentes categorizados), o que garante que a soma
  sempre feche e faz qualquer desconto/preço manual recair inteiramente sobre a margem —
  como acontece na prática. Suíte: 103 testes passando (8 novos: 2 de `VendaItemCusto`
  congelando/preservando a composição de custo, 1 de produto editável pós-venda —
  substituiu `test_produto_historico_nao_permite_alterar_preco` —, e a classe
  `RelatorioDistribuicaoReceitaTests` com 5 testes do comportamento financeiro do relatório:
  conferência de cada categoria com fechamento da soma, preservação do histórico após editar
  o produto + coexistência de vendas com composições diferentes no mesmo relatório, desconto
  e preço manual caindo no lucro residual, quantidade > 1 escalando cada componente, e
  filtro por mês).
- **2026-06** (layout, rodada 4 — sistema centralizado): criado **`design-tokens.css`**
  (registrado em `UNFOLD["STYLES"]`, global) como fonte única de tokens `--belf-*` (cores
  claro/escuro, espaçamento, raio, larguras numéricas, links, botões) + componentes base
  reutilizáveis (`.belf-badge`, `.belf-link`, `.belf-btn`, `.belf-notice`, `.money-cell`,
  `.money-unit`, `.quantity-unit`, `.number-cell`). `admin-theme.css`, `dashboard-admin.css`
  e `estoque-admin.css` refatorados para consumir os tokens (removidos overrides `.dark`
  redundantes e cores fixas; cores do gráfico do painel agora via tokens). `aviso_informativo_html`
  passou a usar `.belf-notice` (antes classes Tailwind que falhavam no escuro). Telas revisadas
  em tema claro e escuro.
- **2026-06** (layout, rodada 3 + backup offsite): badges agora usam classes próprias
  `.belf-badge--*` (em `admin-theme.css`), com cores **legíveis em tema claro e escuro**
  (antes, classes Tailwind arbitrárias geradas no Python não entravam no build do Unfold →
  texto ilegível no escuro). `badge_html(texto, variante, icone)` refatorado; dashboard usa
  as mesmas variantes. **Alinhamento tabular** em todas as tabelas: `td:has(.money-cell/
  .money-unit/.quantity-unit/.number-cell)` → `text-align:right`; `.quantity-unit` e
  `.money-unit` com colunas de número e unidade de **largura fixa** (decimais alinhados).
  Inlines de receita/produto **bloqueados** passam a exibir quantidade+unidade numa coluna só
  ("275 g") via `display_fields` no mixin `InlineBloqueiaSePaiUsado` (sem a coluna "Unidade"
  separada). Backup ganhou **envio offsite opcional** (rsync/rclone) em `ops/backup/`.
- **2026-06** (layout, rodada 2): dinheiro passou a layout **tabular** — `.money-cell` usa
  coluna do número com **largura fixa** (`grid-template-columns: 1.5rem 5.5rem`) com cifrão à
  esquerda e número à direita, alinhando as casas decimais entre as linhas em listas, resumos
  e formulários (substitui o "juntos à direita" anterior). Lotes: `esta_vencido` virou badge
  colorido **"Vencido"/"Válido"** (`validade_status` em `LoteAdminBase`), corrigindo o ✓ verde
  que enganava. Painel: adicionado **Ticket médio** (receita ÷ nº de vendas) em "Operação no mês".
- **2026-06** (usabilidade): (1) lista de ingredientes/consumíveis mostra o preço de
  referência por **unidade cheia** (`R$/kg`, `R$/L`, `R$/un`) via `preco_por_unidade_html`,
  evitando `R$ 0,00` em itens por g/ml; (2) **status da venda** vira badge colorido
  (`badge_html` + `STATUS_VENDA_CLASSES`); (3) inline de compra bloqueada usa **coluna única**
  "Item" + "Tipo do item" (em vez de duas colunas de apresentação); rótulos padronizados
  ("Forma de pagamento", "Margem de lucro (%)"); (4) cards do **painel** comparam "mês até
  hoje" × "mesmo período do mês anterior" (em vez do mês inteiro), evitando o `-100%` vermelho
  no começo do mês. Helpers novos em `utils/formatacao.py`: `unidade_cheia`,
  `preco_por_unidade_html`, `badge_html`.
- **2026-06**: padronização de formatação de dinheiro — `.money-cell` (em `admin-theme.css`)
  passou a manter "R$" e valor **juntos, alinhados à direita**, sem o vão que aparecia em
  campos largos (resumo de custos do produto). Coluna "Última compra em" ganhou acento e
  formato pt-BR via método de exibição (`ultima_compra_formatada`, sem migração).
- **2026-06**: `preco_unitario_atual` passou a ser a **média das últimas 3 compras** do item
  (antes era o preço da última compra) — `CompraItem.atualizar_preco_atual_do_item` +
  constante `COMPRAS_PARA_PRECO_MEDIO`; migração `0002` (help_text) e `0003` (recálculo dos
  itens existentes). Rótulo no admin: "Preço médio (últimas 3 compras)".
- **2026-06**: corrigido bug do **preço zerado na lista de produtos** (guarda no
  `produto-admin.js`); corrigido teste de dashboard frágil (data relativa); adicionados
  **docstrings de regras de negócio** em models/services/admin/utils; refatoração DRY
  (`ComponenteComCustoMixin` nos 5 modelos de vínculo; remoção de `save()` redundantes;
  mixins/bases no admin: `CompraItemDisplayMixin`, `LoteAdminBase`, `VendaItemDisplayMixin`,
  helper `_resumo_custo`). Suíte: 95 testes passando, sem migrações novas.

---

## Manutenção deste arquivo

**Sempre que uma alteração mudar algo aqui descrito, atualize este `MEMORY.md` na mesma
tarefa**, antes de concluir. Em especial:

- Novo modelo/campo, mudança de regra de negócio ou de fluxo → atualizar as seções
  "Modelo de domínio" / "Regras de negócio".
- Nova armadilha descoberta (ex.: comportamento inesperado de JS/admin) → "Armadilhas".
- Mudança em como rodar/testar/deployar → "Stack e como rodar".
- Mudança estrutural de arquivos → "Mapa dos arquivos".
- Toda correção/refatoração significativa → uma linha em "Histórico de mudanças".
- **Qualquer informação de infraestrutura** descoberta ou confirmada (servidores, proxy,
  deploy, ambientes, backups, logs) → "Infraestrutura e Deploy", trocando o marcador de
  `[a confirmar]`/`[inferido]` para `[confirmado]`.

Mantenha o arquivo **conciso e factual** (o que não é óbvio lendo o código). Não duplique
detalhes que o próprio código/`git log` já registram; foque em *por quê* e em *invariantes*.
