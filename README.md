# Belfiore — Gestão do negócio

Sistema de **gestão de um negócio de produção de massas artesanais** (compras de
insumos, receitas, produtos, produção com baixa de estoque por lote/validade e
vendas). Construído inteiramente sobre o **Django Admin** (tema *django-unfold*),
com um painel e telas de estoque customizadas.

> Para o contexto completo de domínio e regras de negócio, veja **[MEMORY.md](MEMORY.md)**.

## Requisitos

- **Python 3.13+**
- **[uv](https://docs.astral.sh/uv/)** (gerenciador de dependências/venv)

## Configuração e execução (desenvolvimento)

```bash
# instalar dependências (cria o .venv automaticamente)
uv sync

# aplicar migrações (cria o db.sqlite3)
uv run python manage.py migrate

# criar um usuário administrador
uv run python manage.py createsuperuser

# rodar o servidor de desenvolvimento
uv run python manage.py runserver        # http://127.0.0.1:8000/admin/
```

Rodar os testes:

```bash
uv run python manage.py test gestao
```

Antes de concluir qualquer alteração, verifique também migrações pendentes:

```bash
uv run python manage.py makemigrations --check --dry-run
```

## Estrutura do projeto

```
config/            # projeto Django (settings, urls, wsgi/asgi, formatos pt-BR)
gestao/            # app único com toda a aplicação
  models.py        # domínio e regras de negócio (núcleo)
  admin.py         # telas do admin, formatação e views customizadas
  services/        # dashboard.py (painel) e estoque.py (saldos/movimentos)
  utils/           # formatacao.py (dinheiro, quantidade, datas, documentos)
  static/, templates/
  tests.py
docs/              # plano de testes e roteiro de QA
```

## Banco de dados

- **SQLite** (`db.sqlite3` na raiz; **não versionado** — está no `.gitignore`).
- Categorias iniciais são criadas pela migração `gestao/migrations/0001_initial.py`.

## Configuração por variáveis de ambiente

Os valores padrão servem para desenvolvimento. **Em produção** (`DJANGO_DEBUG=false`)
o `settings.py` **exige** `DJANGO_SECRET_KEY` e `DJANGO_ALLOWED_HOSTS`.

| Variável | Padrão (dev) | Descrição |
|---|---|---|
| `DJANGO_DEBUG` | `true` | Liga/desliga o modo debug. **`false` em produção.** |
| `DJANGO_SECRET_KEY` | chave insegura | Obrigatória e secreta em produção. |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Lista separada por vírgula; obrigatória em produção. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | vazio | Origens confiáveis (ex.: `https://app.exemplo.com`). |
| `DJANGO_SECURE_SSL_REDIRECT` | `not DEBUG` | Redireciona HTTP→HTTPS. |
| `DJANGO_SESSION_COOKIE_SECURE` | `not DEBUG` | Cookie de sessão só por HTTPS. |
| `DJANGO_CSRF_COOKIE_SECURE` | `not DEBUG` | Cookie CSRF só por HTTPS. |
| `DJANGO_SECURE_HSTS_SECONDS` | `31536000` (prod) | HSTS. |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | `not DEBUG` | HSTS em subdomínios. |
| `DJANGO_SECURE_HSTS_PRELOAD` | `not DEBUG` | HSTS preload. |
| `DJANGO_STATIC_URL` | `/static/` | URL base dos arquivos estáticos. |

O `settings.py` define `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`,
ou seja, espera estar **atrás de um proxy reverso que termina o TLS**.

## Produção / Deploy

A aplicação é servida por **gunicorn** (`config.wsgi`) atrás de um proxy reverso, com
os arquivos estáticos coletados em `staticfiles/` (`collectstatic`).

Passos típicos de deploy no servidor:

```bash
uv sync --no-dev
uv run python manage.py migrate
uv run python manage.py collectstatic --noinput
# reiniciar o processo gunicorn (gerenciado por systemd/supervisor)
```

> ⚠️ Os detalhes concretos da infraestrutura (servidor, proxy, gerenciador de processo,
> ambientes de homologação/teste, backups) estão documentados e mantidos em
> **[MEMORY.md → "Infraestrutura e Deploy"](MEMORY.md)**. Atualize-os lá conforme forem
> conhecidos/confirmados.
