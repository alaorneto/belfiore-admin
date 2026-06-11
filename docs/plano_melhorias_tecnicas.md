# Plano de melhorias técnicas — belfiore-admin

> Revisão de código feita em 2026-06 cobrindo `models.py`, `admin.py`, `services/`,
> JS/CSS, templates, migrações, testes e `settings.py`. **Somente análise** — nada
> aqui foi implementado. Cada item traz: problema (com referência), por que importa,
> proposta, impacto/risco e esforço (**P** ≤ 2 h · **M** ½–1 dia · **G** 1–3 dias).
>
> Números de referência: `tests.py` 3.005 linhas · `admin.py` 2.363 (88 classes/
> funções, 6 views custom, 9 forms/widgets) · `models.py` 2.335 · `settings.py` 414.

## Como ler as prioridades

- **Alta** — dor já presente: dificulta navegar, revisar e estender hoje.
- **Média** — não dói ainda, mas é a próxima fronteira (crescimento de dados/telas).
- **Baixa** — acabamento; fazer quando tocar no arquivo por outro motivo.

---

## Tema 1 — Modularização (arquivos grandes demais)

### 1.1 (ALTA) Dividir `gestao/models.py` em pacote por domínio
- **Problema**: 2.335 linhas num arquivo só, misturando 6 domínios distintos —
  catálogo (Ingrediente/Consumível/Apresentação), compras, receitas, produtos/kits,
  estoque/produção e vendas — mais mixins/helpers (`converter_quantidade`,
  `debitar_lotes`, `TimeStampedModel`...).
- **Por que importa**: cada feature nova (ex.: kits) força navegar um arquivo
  gigante; conflitos de merge concentram-se nele; recém-chegados não enxergam o mapa
  do domínio.
- **Proposta**: pacote `gestao/models/` com `base.py` (mixins/validadores/conversões),
  `catalogo.py`, `compras.py`, `receitas.py`, `produtos.py` (incl. kits/fotos),
  `estoque.py` (lotes/produções/perdas), `vendas.py` — e `__init__.py` reexportando
  **tudo** (`from .produtos import *` etc.).
- **Impacto/risco**: **baixo** se o `__init__.py` reexportar todos os nomes:
  `from gestao.models import X` continua válido (migrações antigas usam o app
  registry, não caminhos de módulo; `upload_to=gestao.models.caminho_foto` na 0007
  continua resolvendo pelo reexport). Não gera migração (sem mudança de campos) —
  confirmar com `makemigrations --check`. Rodar a suíte inteira após o split.
- **Esforço**: **G** (mecânico, mas exige cuidado com ordem de imports circulares —
  ex.: `VendaItem` ↔ `Produto`).

### 1.2 (ALTA) Dividir `gestao/admin.py` em pacote
- **Problema**: 2.363 linhas misturando: widgets (`MoneyInput`, `DecimalInput`,
  `PrecoInput`, `PercentInput`, `ApresentacaoSelect` — linhas ~460–608), 5 forms,
  6 views custom (`dashboard_view`, `relatorio_*`, `painel_estoque_view`,
  `unidade_automatica_view`, `perda_lote_info_view`, `detalhe_estoque_view` —
  linhas 128–2357), helpers de HTML (`aviso_informativo_html`,
  `_custo_ou_pendente_html`, `foto_preview_html`) e ~30 ModelAdmins/inlines.
  Sintoma do inchaço: `from django.http import ...` aparece **3×** (linhas 25–27).
- **Por que importa**: `config/urls.py` importa *views* de `gestao.admin` — um módulo
  de admin servindo de módulo de views é responsabilidade trocada; achar qualquer
  coisa exige busca textual.
- **Proposta**: pacote `gestao/admin/` com `widgets.py`, `forms.py`, `helpers.py`
  (badges/avisos/fotos), `views.py` (as 6 views custom; `urls.py` passa a importar
  de `gestao.admin.views`), e módulos por domínio (`catalogo.py`, `compras.py`,
  `receitas.py`, `produtos.py`, `estoque.py`, `vendas.py`); `__init__.py` importa
  todos (necessário para o `@admin.register` rodar).
- **Impacto/risco**: baixo; testes importam `from .admin import CompraItemAdminForm,
  ... , unidade_automatica_view` — manter reexports no `__init__.py`.
- **Esforço**: **G**.

### 1.3 (ALTA) Dividir `gestao/tests.py` em pacote
- **Problema**: 3.005 linhas, 18 classes de teste num arquivo (precificação, estoque,
  admin, dashboard, relatório, fotos, kits...).
- **Por que importa**: é o arquivo mais editado a cada feature; achar o teste certo
  e evitar duplicação de fixtures fica cada vez mais difícil.
- **Proposta**: pacote `gestao/tests/` com `base.py` (`GestaoBaseTestCase` + helpers
  `comprar_*`/`criar_produto`/`produzir_*`), e módulos `test_precificacao.py`,
  `test_receitas.py`, `test_produtos.py`, `test_kits.py`, `test_estoque.py`,
  `test_vendas.py`, `test_relatorios.py`, `test_admin_telas.py`, `test_fotos.py`,
  `test_formatacao.py`. `uv run python manage.py test gestao` segue funcionando.
- **Impacto/risco**: quase nulo (descoberta de testes por pacote é nativa).
- **Esforço**: **M**.

### 1.4 (MÉDIA) Extrair a navegação UNFOLD de `settings.py`
- **Problema**: `settings.py` tem 414 linhas; ~250 são o dicionário `UNFOLD`
  (sidebar com 8 grupos + cores). Toda tela nova mexe em settings (ex.: item "Kits").
- **Proposta**: `config/unfold.py` (ou `gestao/navigation.py`) exportando
  `UNFOLD = {...}`; `settings.py` faz `from config.unfold import UNFOLD`.
- **Impacto/risco**: nenhum em runtime; diffs de settings ficam só com configuração
  de verdade.
- **Esforço**: **P**.

---

## Tema 2 — Reuso / DRY

### 2.1 (ALTA) Unificar os inlines de composição num mixin/factory
- **Problema**: `ReceitaIngredienteInline`, `ReceitaReceitaInline`,
  `ReceitaTrabalhoInline`, `ProdutoReceitaInline`, `ProdutoIngredienteInline`,
  `ProdutoConsumivelInline`, `ProdutoTrabalhoInline`, `ProdutoKitItemInline` e
  `ProdutoAdicionalPercentualInline` repetem o mesmo esqueleto: `autocomplete_fields`,
  `readonly_fields = ["unidade_automatica", "custo_formatado"]`, `fields` de 4 itens,
  `unidade_automatica()` e `custo_formatado()` quase idênticos (~20 linhas × 9).
- **Por que importa**: o bug “coluna Unidade faltando em mão de obra/adicionais”
  aconteceu exatamente porque cada inline reimplementa o padrão; a próxima
  composição nova (ex.: kit) repete tudo de novo.
- **Proposta**: mixin `ComposicaoInline` com atributos declarativos —
  `campo_item`, `campo_quantidade`, `unidade_fixa` (ex.: `"h"`, `"%"`, `"un"`) ou
  `unidade_de(obj)` — gerando `fields`/`readonly_fields`/displays automaticamente;
  os 9 inlines viram 3–6 linhas cada.
- **Impacto/risco**: médio-baixo; os testes de tela existentes cobrem a renderização.
- **Esforço**: **M**.

### 2.2 (ALTA) Unificar o JS de “linhas ao vivo” (receita × produto)
- **Problema**: `produto-admin.js` (309 l) e `receita-admin-live.js` (214 l)
  duplicam ~70%: `tipoDoSelect`, `campoQuantidade`, `atualizarLinha` (fetch no
  mesmo endpoint), `bindLinhas`, eventos delegados, monitor. Já divergiram uma vez
  (o flag `pendente` foi tratado primeiro num e depois no outro).
- **Proposta**: módulo comum `linhas-live.js` (parametrizado por seletores/namespace
  e callback pós-atualização) usado pelos dois; `produto-admin.js` mantém apenas
  `recalcularResumo`/`moverResumoParaFinal`; o de receita praticamente desaparece.
- **Impacto/risco**: médio — comportamento coberto só por verificação manual/visual
  (não há testes de JS; ver item 5.3). Fazer com validação Playwright nas duas telas.
- **Esforço**: **M**.

### 2.3 (MÉDIA) Formalizar a política de imutabilidade num mixin de admin
- **Problema**: a regra “registro com histórico fica readonly” está espalhada:
  funções soltas `receita_tem_uso_historico`/`compra_tem_uso_historico`/
  `venda_tem_uso_historico` (admin.py ~342–357), `InlineBloqueiaSePaiUsado`,
  e `get_readonly_fields`/`save_model`/`get_change_form_alert` reimplementados à mão
  em `ReceitaAdmin`, `CompraAdmin` e `VendaAdmin` com pequenas variações.
- **Proposta**: mixin `ProtegidoPorHistoricoAdmin` com pontos declarativos:
  `def esta_protegido(obj)`, `campos_sempre_editaveis = [...]`,
  `mensagem_bloqueio`, `alerta_bloqueio(obj)` — os 3 admins só declaram as
  diferenças. As funções `*_tem_uso_historico` migram para os modelos (são regra de
  negócio, hoje vivem no admin — separação de responsabilidade errada).
- **Impacto/risco**: médio; bem coberto por testes (`TerminologiaELinguagemTests`,
  bloqueios de receita/compra/venda).
- **Esforço**: **M**.

### 2.4 (MÉDIA) Helper único para campos de foto
- **Problema**: o `ImageField` de foto é declarado 5× com os mesmos kwargs
  (`ItemPrecificavel`, `Fornecedor`, `Cliente`, `Receita` — `upload_to=caminho_foto`,
  `null/blank`, mesmo `help_text`), e o redimensionamento existe em dois lugares
  (`ComFotoMixin._processar_campo_foto` e `ProdutoFoto.save`).
- **Proposta**: função `campo_foto(**overrides)` que retorna o `ImageField`
  configurado; `ProdutoFoto.save` passa a reusar o mesmo processamento do mixin
  (parametrizando o campo de miniatura).
- **Impacto/risco**: baixo. ⚠️ Trocar a *função* `upload_to` por outra referência
  gera migração trivial; manter `caminho_foto` como está evita isso.
- **Esforço**: **P**.

### 2.5 (BAIXA) Limpezas pontuais no `admin.py`
- **Problema**: imports triplicados de `django.http`; `dinheiro()` é alias de
  `formatar_dinheiro` (linha ~166) usado de forma inconsistente com `dinheiro_html`;
  `LoteAdminBase`/`CompraItemDisplayMixin` ficam longe das classes que os usam.
- **Proposta**: consolidar imports, remover o alias (usar `formatar_dinheiro`
  direto) e reagrupar mixins junto dos usos no split do item 1.2.
- **Esforço**: **P** (fazer junto com 1.2).

---

## Tema 3 — Expansibilidade

### 3.1 (MÉDIA) Registry de tipos no endpoint `unidade_automatica_view`
- **Problema**: a view (admin.py ~2301) é um `if/elif` por tipo (`ingrediente`,
  `consumivel`, `receita`, `profissional`, `produto`) repetindo o trio
  modelo/unidade/custo. Cada tipo novo = mais um ramo (o de kit foi o 5º).
- **Proposta**: dict `TIPOS_PREVIEW = {"ingrediente": {modelo, unidade(item),
  custo(item, qtd), pendente(item)}, ...}` no mesmo espírito do `TIPOS_ESTOQUE`
  de `services/estoque.py` (bom padrão da casa — replicá-lo).
- **Impacto/risco**: baixo; endpoint coberto por testes (`CustoPendenteTests`,
  `KitTests`, `ReceitaAdminPreviewTests`).
- **Esforço**: **P**.

### 3.2 (MÉDIA) Registro de relatórios (menu + rota + service)
- **Problema**: adicionar um relatório hoje exige tocar 4 lugares: service em
  `services/relatorios.py`, view + template em `admin.py`/`templates/`, rota em
  `config/urls.py` e item de menu em `settings.py`. Com 1 relatório está ok; o
  segundo/terceiro repetirão o boilerplate de mês/navegação (`?mes=AAAA-MM`,
  `mes_anterior/seguinte`) que hoje vive dentro da view.
- **Proposta**: lista `RELATORIOS = [{slug, titulo, icone, service, template}]` em
  `services/relatorios.py`; uma view genérica resolve slug→service e o helper de
  período vira função reutilizável; menu e URLs são gerados da lista.
- **Impacto/risco**: baixo (refactor de 1 relatório existente + teste).
- **Esforço**: **M**.

### 3.3 (MÉDIA) Diretriz formal para data migrations replayáveis
- **Problema**: `0003` e `0005` usavam modelos reais e quebraram o replay **duas
  vezes** (colunas `foto` e `eh_kit` adicionadas depois). O padrão de correção (PKs
  via `apps.get_model` + operação com modelo real) está só no `MEMORY.md`.
- **Proposta**: docstring-padrão + comentário-guia nas próprias migrações corrigidas
  já existe; acrescentar ao `MEMORY.md` um checklist “antes de escrever data
  migration” e considerar um teste que recria o banco do zero (`migrate` em DB
  vazio) — a suíte já faz isso implicitamente; explicitar num teste nomeado para
  falhar com mensagem clara.
- **Esforço**: **P**.

### 3.4 (BAIXA) “Tipos de produto” futuros
- **Problema**: `eh_kit` como flag booleano é simples e correto para 2 tipos; um
  terceiro tipo (ex.: serviço, brinde) levaria a flags paralelos.
- **Proposta**: nada agora. Se surgir o 3º tipo, migrar para
  `tipo = CharField(choices=...)` (kit = um dos valores) — registrar a decisão aqui
  para não esquecer a migração de dados (`eh_kit=True` → `tipo="kit"`).
- **Esforço**: futuro (**M** quando acontecer).

---

## Tema 4 — Desempenho (changelists e cartões)

### 4.1 (MÉDIA) N+1 nas propriedades de custo/pendência das listas
- **Problema**: as colunas calculadas iteram a composição **por linha**:
  `ReceitaAdmin.custo_total_formatado` → `custo_total` percorre ingredientes/
  sub-receitas/trabalhos; `tem_custo_pendente` percorre de novo;
  `ProdutoAdmin.changelist_view` chama `preco_venda` + `tem_custo_pendente` por
  cartão (cada um varre receitas→ingredientes recursivamente). Com dezenas de
  receitas/produtos, a changelist fará centenas de queries.
- **Por que importa**: hoje (poucos registros) é invisível; é o tipo de problema
  que aparece “de repente” quando o catálogo crescer.
- **Proposta** (em ordem de custo/benefício):
  1. `get_queryset` das changelists com `prefetch_related` profundo padronizado
     (constante única reutilizada — produto: `receitas__receita__ingredientes__
     ingrediente`, `itens_kit__produto_componente__...`, etc.);
  2. memoizar por instância (`cached_property` nas propriedades puras de leitura —
     atenção: só nas usadas em contexto request-curto);
  3. medir antes/depois com `django-debug-toolbar` ou `assertNumQueries` em testes.
- **Impacto/risco**: médio — prefetch profundo é fácil de errar; cobrir com
  `assertNumQueries` nas duas changelists.
- **Esforço**: **M**.

### 4.2 (BAIXA) `linhas_estoque()` soma lotes em Python por item
- **Problema**: `services/estoque.py` faz 1 query de lotes **por item**
  (`total_lotes`) para montar o painel.
- **Proposta**: anotação agregada (`Sum("lotes__quantidade_disponivel")` com filtro
  de validade/saldo) numa query por tipo.
- **Esforço**: **P/M**.

---

## Tema 5 — Testes

### 5.1 (MÉDIA) Fixtures repetidas → factories nomeadas
- **Problema**: o trio “comprar farinha → criar receita → criar produto” se repete
  com pequenas variações em ~8 classes (`CustoPendenteTests._receita_parcialmente_
  pendente`, `KitTests._produtos_para_kit`, `RelatorioDistribuicaoReceitaTests`...),
  cada uma com números mágicos próprios.
- **Proposta**: no `tests/base.py` (item 1.3), helpers nomeados com preços
  declarados — `produto_completo(custo="3.00", margem="50")`,
  `ingrediente_sem_compra()`, `estocar(produto, qtd)` — documentando os valores
  esperados uma única vez.
- **Impacto/risco**: baixo; refactor incremental classe a classe.
- **Esforço**: **M** (junto com 1.3).

### 5.2 (MÉDIA) Cobertura dirigida dos fluxos de admin que mutam estado
- **Problema**: as ações de venda (`marcar_entregue`, `cancelar` via POST das
  actions), `copiar_receita_view` e o fluxo completo de criação de kit pelo admin
  têm cobertura parcial (uma parte é testada via model, não via tela).
- **Proposta**: ampliar os testes de POST do admin (já há padrão em
  `test_admin_exige_pelo_menos_dois_produtos_no_kit`) para as ações de venda e a
  cópia de receita.
- **Esforço**: **M**.

### 5.3 (BAIXA) JS sem testes — institucionalizar o smoke visual
- **Problema**: os 5 scripts de cálculo ao vivo não têm teste algum; regressões só
  aparecem na verificação manual (aconteceu com o preço zerado na changelist).
- **Proposta**: promover o `tmp_screens/captura.py` (hoje gitignorado) a
  `scripts/smoke_visual.py` versionado, com credenciais via env var, e um modo
  “assert” mínimo (página carrega + elemento-chave presente + screenshot). Rodar
  manualmente antes de releases de UI; não acoplar à suíte unitária.
- **Esforço**: **P/M**.

---

## Tema 6 — Consistência e acabamento (baixa)

### 6.1 (BAIXA) Nomenclatura
- `eh_kit` destoa levemente do padrão dos demais booleanos (`ativo`,
  `estoque_processado`); aceitável — registrar a convenção (“flags de estado no
  particípio; flags de tipo com `eh_*`”) no `MEMORY.md` em vez de renomear (renomear
  campo = migração sem ganho).
- `apresentacao*` nos identificadores × “forma de compra” nos rótulos: decisão
  consciente (2026-06); manter, mas documentar no topo de `catalogo.py` no split.

### 6.2 (BAIXA) `window.GestaoAdmin` como namespace global
- `admin-live-utils.js` pendura helpers em `window`. Funciona; ao unificar o JS
  (2.2), considerar IIFE + `data-*` config em vez de global compartilhado.

### 6.3 (BAIXA) Templates copiados do Unfold
- `change_list.html` e `clearable_file_input*.html` são forks de templates do
  Unfold — atualizações do pacote podem divergir silenciosamente. Anotar no topo de
  cada fork a versão do Unfold de origem (0.92.0) e conferir nos upgrades.

---

## Roteiro sugerido (ordem de execução)

| Fase | Itens | Esforço total | Observação |
|---|---|---|---|
| 1 | 1.4 + 2.5 + 3.1 + 3.3 | ~1 dia | ganhos rápidos, risco ~zero |
| 2 | 1.3 + 5.1 | ~1 dia | destrava as fases seguintes (testes navegáveis) |
| 3 | 1.1 + 1.2 | 2–3 dias | o split grande; fazer em 2 commits separados |
| 4 | 2.1 + 2.3 | ~1 dia | DRY de inlines + imutabilidade |
| 5 | 2.2 + 5.3 | ~1 dia | JS unificado com smoke visual de rede de segurança |
| 6 | 4.1 + 4.2 + 3.2 + 5.2 | ~1–2 dias | performance + 2º relatório quando surgir |

Regras de ouro para a execução: uma fase por commit (ou menos), suíte completa +
`makemigrations --check` após cada passo, e validação visual (Playwright) nas fases
que tocam admin/JS. Nenhuma fase muda comportamento de negócio.
