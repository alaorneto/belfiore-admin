# CLAUDE.md

Este arquivo é carregado automaticamente em toda sessão. O conhecimento consolidado
do projeto está em `MEMORY.md`, importado abaixo.

@MEMORY.md

## Regra permanente

- Leia o `MEMORY.md` antes de planejar qualquer alteração — ele é a fonte de contexto.
- **Mantenha o `MEMORY.md` atualizado**: sempre que uma mudança afetar algo descrito lá
  (regras de negócio, fluxo, modelos, forma de rodar/testar, armadilhas), atualize o
  arquivo na mesma tarefa, antes de concluir. Veja a seção "Manutenção deste arquivo".
- **Registre conhecimento de infraestrutura** assim que descobri-lo/confirmá-lo (servidores,
  proxy, procedimento de deploy, ambientes de produção/homologação/teste, backups, logs) na
  seção "Infraestrutura e Deploy" do `MEMORY.md`, atualizando os marcadores
  `[a confirmar]`/`[inferido]` → `[confirmado]`.
- Antes de finalizar qualquer alteração de código, rode `uv run python manage.py test gestao`
  e `uv run python manage.py makemigrations --check --dry-run`.
