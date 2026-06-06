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

- **Python 3.13**, **Django 6.x**, **django-unfold**, **gunicorn**. Banco: **SQLite**
  (`db.sqlite3`). Gerenciado com **uv** (`uv.lock`, `pyproject.toml`).
- Idioma/locale: **pt-BR** (formatos de data/número brasileiros; rótulos em português).
- Comandos:
  - Rodar dev server: `uv run python manage.py runserver` (porta 8000; admin em `/admin/`).
  - Testes: `uv run python manage.py test gestao`
  - Migrações: `uv run python manage.py makemigrations` / `migrate`
  - Configs de servidor para preview: `.claude/launch.json` (Django dev 8000, Gunicorn 8001).
- App único: **`gestao`**. Config do projeto em **`config/`** (`settings.py`, `urls.py`).

## Mapa dos arquivos principais

- `gestao/models.py` — **toda a lógica de domínio e regras de negócio** (núcleo do sistema).
- `gestao/admin.py` — admin (CRUD, formatação, proteção de histórico, views customizadas
  como dashboard, painel de estoque, cópia de receita/produto, ações de venda).
- `gestao/services/dashboard.py` — monta o contexto do painel inicial.
- `gestao/services/estoque.py` — saldos e extrato de movimentos de estoque.
- `gestao/utils/formatacao.py` — formatação pt-BR (dinheiro, quantidade+unidade, datas, CPF/telefone).
- `gestao/unfold_filters.py` — filtros customizados do admin.
- `gestao/static/gestao/js/*.js` — cálculo "ao vivo" nos formulários (receita, produto, venda, perda).
- `gestao/tests.py` — suíte de testes (≈95 testes; cobre precificação, estoque, admin, dashboard).
- `gestao/migrations/0001_initial.py` — inclui categorias iniciais (seed).
- `docs/` — `plano_testes_sistema.md`, `roteiro_qa_fluxo_completo.md`.

## Modelo de domínio (fluxo)

1. **Compras**: ingredientes e consumíveis são comprados em **apresentações** comerciais
   (ex.: pacote de 1 kg, caixa com 100 un). `CompraItem` (uma apresentação de ingrediente
   **ou** de consumível) gera um lote (`LoteIngrediente`/`LoteConsumivel`) com quantidade
   convertida para a unidade de estoque, custo unitário e validade. A compra **mais recente**
   define o `preco_unitario_atual` do item.
2. **Receitas** (`Receita`): combinam ingredientes (`ReceitaIngrediente`), outras receitas
   (`ReceitaReceita`) e mão de obra (`ReceitaTrabalho`); rendem uma quantidade
   (`rendimento_quantidade`/`rendimento_unidade`). Custo total ÷ rendimento = custo por unidade.
3. **Produtos** (`Produto`): somam receitas, ingredientes, consumíveis e trabalho, aplicam
   **adicionais percentuais** e **margem de lucro** → preço de venda.
4. **Produção**: `ProducaoReceita` e `ProducaoProduto` consomem lotes (**FEFO** — primeiro a
   vencer, primeiro a sair) e geram `LoteReceita`/`LoteProduto`.
5. **Vendas** (`Venda` + `VendaItem`): ao ficarem prontas/entregues, **reservam** (debitam)
   lotes de produto; ao serem canceladas, **estornam**.
6. **Perdas** (`PerdaEstoque`): baixa manual de saldo de um único lote.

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
  **congelados** para preservar saldo/custo. Procurar por `tem_uso_historico()` (Receita,
  Produto), `compra_tem_uso_historico`, `venda_tem_uso_historico`, e os flags
  `estoque_processado` / `estoque_reservado` / `processada`. No admin isso vira campos
  readonly + exclusão bloqueada com aviso; para mudar, usa-se "criar nova versão" (cópia).
- **Decimais sempre quantizados**: `quantizar_quantidade` (3 casas) e `quantizar_dinheiro`
  (6 casas). Nunca usar float para dinheiro/quantidade.
- **FEFO** no consumo: `debitar_lotes()` / `validar_lotes_suficientes()` consideram só lotes
  com saldo > 0 e válidos na data de referência, ordenados por validade.
- **Apresentações usadas em compra são imutáveis** (e não excluíveis): cria-se uma nova.
- **`VendaItem.preco_unitario`** é sempre fixado pelo `preco_venda` atual do produto ao
  salvar (campo não editável no admin); a venda "congela" ao reservar estoque.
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
- **Testes sensíveis a data**: usar datas **relativas a `timezone.localdate()`** (não datas
  fixas), pois validações exigem validade ≥ data da compra/produção.
- Mudar `help_text`/`verbose_name` de um campo **gera migração** — evite alterações cosméticas
  desnecessárias em campos; prefira docstrings/comentários.
- Refatorar métodos/bases (sem mexer em campos) **não** gera migração; sempre confirme com
  `makemigrations --check --dry-run`.

## Convenções

- Código, nomes, comentários e mensagens em **português**.
- Lógica de negócio fica em `models.py`/`services/`; `admin.py` cuida só de orquestração e
  apresentação. Formatação centralizada em `utils/formatacao.py`.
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
  `DJANGO_STATIC_URL` configurável. [confirmado]
- **Remote git de deploy**: `origin = git@213.136.75.126:/var/repos/belfiore-admin.git`
  — repositório *bare* num servidor (VPS) acessado por SSH (usuário `git`). [confirmado]

### Servidor de produção

- **Host**: `213.136.75.126` (VPS). **SO: Rocky Linux 8** (RHEL 8 family — usa `dnf`,
  `systemctl`; SELinux costuma estar ativo). [confirmado]
- **Layout da aplicação** em `/srv/belfiore-admin/` (deploy baseado em releases): [confirmado]
  - `releases/<YYYYmmddHHMMSS>/` — cada deploy é um clone novo; mantém só as **5 últimas**.
  - `shared/` — dados **persistentes** entre releases: **`db.sqlite3`**, `uv-python/`, `uv-cache/`.
  - `current` — **symlink** para a release ativa (troca atômica no fim do deploy).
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

- ⚠️ **Sem backup do banco**: o banco real é **`/srv/belfiore-admin/shared/db.sqlite3`**
  (persistido em `shared/`, fora das releases). **Não tem rotina de backup** e não é
  versionado → perda total dos dados em caso de falha do servidor. **Recomendado** backup
  periódico (ex.: `sqlite3 .backup` diário desse arquivo, enviado para outro local/offsite).
  [confirmado — pendente de implementação]
- Sem ambiente de homologação: mudanças vão direto de `main` para produção — validar bem
  localmente antes de fazer push em `main`.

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
