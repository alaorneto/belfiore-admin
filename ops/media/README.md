# Arquivos de mídia (uploads) em produção

As fotos enviadas no admin (produtos e demais cadastros) são gravadas pelo Django num
diretório de **mídia** (`MEDIA_ROOT`). Em desenvolvimento isso é só `media/` na raiz do
projeto e o próprio `runserver` serve os arquivos. Em **produção** há dois cuidados:

1. **Persistência entre releases.** Cada deploy é um clone novo em
   `releases/<timestamp>/`; só o `shared/` sobrevive (igual ao `db.sqlite3`). Portanto a
   mídia precisa morar em **`/srv/belfiore-admin/shared/media`** e ser apontada por
   `DJANGO_MEDIA_ROOT`, senão as fotos somem a cada deploy.
2. **Serviço dos arquivos.** Gunicorn não serve mídia; o **nginx** deve servir `/media/`
   direto do diretório acima.

> ⚠️ **Pendente de aplicar no servidor.** Enquanto os passos abaixo não forem feitos,
> uploads em produção ou se perdem no deploy seguinte, ou retornam 404. O código da
> aplicação já está pronto (`MEDIA_URL`/`MEDIA_ROOT` em `config/settings.py`, lendo
> `DJANGO_MEDIA_URL`/`DJANGO_MEDIA_ROOT`).

## Passos (uma vez, no servidor)

### 1. Criar o diretório persistente
```bash
sudo -u belfiore mkdir -p /srv/belfiore-admin/shared/media
# SELinux (Rocky 8): permitir o nginx ler e o gunicorn escrever
sudo semanage fcontext -a -t httpd_sys_content_t "/srv/belfiore-admin/shared/media(/.*)?"
sudo restorecon -Rv /srv/belfiore-admin/shared/media
```

### 2. Apontar a aplicação para ele
Acrescentar em **`/etc/belfiore-admin.env`**:
```
DJANGO_MEDIA_ROOT=/srv/belfiore-admin/shared/media
# (DJANGO_MEDIA_URL já tem default /media/; defina só se quiser outro prefixo)
```
e reiniciar: `sudo systemctl restart belfiore-admin`.

### 3. `deploy.sh` — (OPCIONAL) symlink da mídia dentro da release
**Não é necessário.** Como `DJANGO_MEDIA_ROOT` é um caminho **absoluto**
(`/srv/belfiore-admin/shared/media`), a app lê/grava direto lá — não há ganho funcional
em criar um symlink dentro da release. **Pule este passo** a menos que queira o caminho do
projeto (`current/media`) apontando para a mídia por conveniência.

> ⚠️ Se for fazer, **reutilize as variáveis que o próprio `deploy.sh` já define** para o
> diretório `shared` e para a nova release — **não invente nomes**. O script roda com
> `set -euo pipefail`, então referenciar uma variável inexistente (ex.: `$SHARED`) aborta o
> deploy com *"unbound variable"*. O jeito seguro é **espelhar a linha que já symlinka o
> banco**, trocando `db.sqlite3` por `media`. Exemplo (use os MESMOS nomes da sua linha do
> banco — aqui são só ilustrativos):
> ```bash
> # se a linha do banco for:   ln -sfn "$shared/db.sqlite3" "$release/db.sqlite3"
> # então a da mídia fica:      ln -sfn "$shared/media"       "$release/media"
> ```

### 4. nginx — servir `/media/`
No `server { ... }` do site (mesmo bloco do `/static/`), adicionar:
```nginx
location /media/ {
    alias /srv/belfiore-admin/shared/media/;
    expires 7d;
    access_log off;
}
```
e recarregar: `sudo nginx -t && sudo systemctl reload nginx`.

## Backup
As fotos são dado de produção e **já entram no backup**: o script `ops/backup/` empacota
`shared/media` num `.tar.gz` (além do banco) e, se o offsite estiver configurado, envia os
dois. Basta a pasta existir (passo 1). Detalhes e restauração em `ops/backup/README.md`.
