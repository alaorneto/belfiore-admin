# Backup do banco + mídia (produção)

Rotina de backup **local no servidor** do banco SQLite
(`/srv/belfiore-admin/shared/db.sqlite3`) **e da mídia** (uploads de fotos em
`/srv/belfiore-admin/shared/media`), via `systemd timer` diário, com cópias
comprimidas e rotacionadas em `/srv/belfiore-admin/backups`.

> ⚠️ Este backup é **local ao servidor** — protege contra corrupção/erro do banco e
> exclusões acidentais, mas **não** contra perda total do servidor. Para isso, configurar
> também um envio offsite (ver "Próximo passo" no fim).

## Arquivos

- `belfiore-backup.sh` — banco: cópia consistente (`sqlite3 .backup`), valida integridade e
  comprime; mídia: empacota a pasta de uploads num `.tar.gz` verificado (pulado se vazia/
  inexistente). Rotaciona cada um separadamente (mantém as 14 últimas por padrão) e, se
  configurado, envia ambos offsite.
- `belfiore-backup.service` — unit `oneshot` do systemd que executa o script.
- `belfiore-backup.timer` — agenda diária (03:30, com `Persistent=true`).

Os arquivos são versionados no repositório e chegam ao servidor a cada deploy em
`/srv/belfiore-admin/current/ops/backup/`. As units do systemd, porém, precisam ser
**copiadas para `/etc/systemd/system/`** uma única vez (passos abaixo).

## Instalação no servidor (uma vez)

Como `root` (ou com `sudo`) no servidor de produção:

```bash
# 1. Dependência: cliente sqlite3 (Rocky Linux 8)
sudo dnf install -y sqlite

# 2. Instalar as units do systemd (copiar, não symlinkar)
sudo cp /srv/belfiore-admin/current/ops/backup/belfiore-backup.service /etc/systemd/system/
sudo cp /srv/belfiore-admin/current/ops/backup/belfiore-backup.timer   /etc/systemd/system/
sudo systemctl daemon-reload

# 3. Habilitar e iniciar o timer
sudo systemctl enable --now belfiore-backup.timer

# 4. Testar uma execução manual agora
sudo systemctl start belfiore-backup.service
journalctl -u belfiore-backup.service --no-pager | tail -n 20
ls -lh /srv/belfiore-admin/backups

# 5. Conferir o próximo disparo agendado
systemctl list-timers belfiore-backup.timer
```

## Restaurar um backup

```bash
# Parar a aplicação para evitar escrita concorrente durante a restauração
sudo systemctl stop belfiore-admin

# Banco: descomprimir a cópia desejada e colocá-la no lugar do banco ativo
gunzip -c /srv/belfiore-admin/backups/db-AAAAMMDD-HHMMSS.sqlite3.gz \
  > /srv/belfiore-admin/shared/db.sqlite3
sudo chown belfiore:belfiore /srv/belfiore-admin/shared/db.sqlite3

# Mídia (se necessário): o .tar.gz guarda o caminho relativo "media/...". Extrair dentro de
# shared/ recria /srv/belfiore-admin/shared/media. Para uma restauração limpa, remova a pasta
# atual antes (cuidado: apaga as fotos atuais).
sudo -u belfiore tar -xzf /srv/belfiore-admin/backups/media-AAAAMMDD-HHMMSS.tar.gz \
  -C /srv/belfiore-admin/shared/
# SELinux: reaplicar o contexto para o nginx continuar servindo /media/
sudo restorecon -Rv /srv/belfiore-admin/shared/media

sudo systemctl start belfiore-admin
```

## Ajustes

- **Retenção**: definir `BELFIORE_BACKUP_RETENTION` em `/etc/belfiore-backup.env`.
- **Pasta de mídia**: se a mídia não estiver no padrão `shared/media`, definir
  `BELFIORE_MEDIA_PATH` em `/etc/belfiore-backup.env`.
- **Horário**: editar `OnCalendar=` no `.timer` (e `daemon-reload`).
- **SELinux** (ativo no servidor): se o serviço for bloqueado ao escrever em
  `/srv/belfiore-admin/backups`, investigar com `sudo ausearch -m AVC -ts recent` e, se
  necessário, ajustar o contexto (`restorecon -R /srv/belfiore-admin/backups`).

## Cópia offsite (recomendado)

O backup local protege contra corrupção/erro, mas **não** contra perda do servidor inteiro.
Para enviar cada backup para fora, configure `/etc/belfiore-backup.env` (o `.service` já o
carrega via `EnvironmentFile=-`):

```bash
sudo cp /srv/belfiore-admin/current/ops/backup/belfiore-backup.env.example /etc/belfiore-backup.env
sudo nano /etc/belfiore-backup.env
```

Escolha **uma** (ou ambas) as opções no arquivo:

- **rsync/scp para outro host** — exige uma **chave SSH** do usuário `belfiore` autorizada no
  destino:
  ```ini
  BELFIORE_OFFSITE_RSYNC_DEST=usuario@host-de-backup:/backups/belfiore/
  ```
  Preparar a chave (uma vez): `sudo -u belfiore ssh-keygen` e copiar a pública para o destino.

- **rclone para bucket S3/Backblaze/etc** — exige `rclone config` feito como `belfiore`:
  ```ini
  BELFIORE_OFFSITE_RCLONE_REMOTE=s3:meu-bucket/belfiore/
  ```
  Instalar: `sudo dnf install -y rclone`; configurar: `sudo -u belfiore rclone config`.

Teste após configurar:
```bash
sudo systemctl start belfiore-backup.service
journalctl -u belfiore-backup.service --no-pager | tail -n 20
```
O envio offsite roda automaticamente no fim de cada backup quando a variável está definida
(é ignorado silenciosamente se não estiver).
