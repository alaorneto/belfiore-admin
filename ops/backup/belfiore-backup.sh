#!/usr/bin/env bash
#
# Backup consistente do banco SQLite da aplicação Belfiore.
#
# - Usa "sqlite3 .backup", que gera uma cópia íntegra mesmo com a aplicação escrevendo
#   (lida com lock/WAL) — não é preciso parar o serviço.
# - Verifica a integridade da cópia, comprime com gzip e mantém apenas as últimas N cópias.
# - Os backups ficam em /srv/belfiore-admin/backups, fora das releases (persistem entre deploys).
#
# Variáveis de ambiente (opcionais) para sobrescrever os padrões:
#   BELFIORE_DB_PATH         caminho do banco            (padrão: /srv/belfiore-admin/shared/db.sqlite3)
#   BELFIORE_BACKUP_DIR      destino dos backups         (padrão: /srv/belfiore-admin/backups)
#   BELFIORE_BACKUP_RETENTION quantas cópias manter      (padrão: 14)
#
# Envio offsite (opcional — só roda se a variável estiver definida):
#   BELFIORE_OFFSITE_RSYNC_DEST    destino rsync/scp, ex.: "user@host:/backups/belfiore/"
#   BELFIORE_OFFSITE_RCLONE_REMOTE remote rclone, ex.: "s3:meu-bucket/belfiore/"
# Essas variáveis costumam vir de /etc/belfiore-backup.env (ver belfiore-backup.service).
#
set -euo pipefail

DB_PATH="${BELFIORE_DB_PATH:-/srv/belfiore-admin/shared/db.sqlite3}"
BACKUP_DIR="${BELFIORE_BACKUP_DIR:-/srv/belfiore-admin/backups}"
RETENTION="${BELFIORE_BACKUP_RETENTION:-14}"

if [ ! -f "$DB_PATH" ]; then
    echo "ERRO: banco não encontrado em $DB_PATH" >&2
    exit 1
fi

mkdir -p "$BACKUP_DIR"

timestamp="$(date +%Y%m%d-%H%M%S)"
dest="$BACKUP_DIR/db-$timestamp.sqlite3"

# Cópia consistente do banco.
sqlite3 "$DB_PATH" ".backup '$dest'"

# Falha cedo se a cópia estiver corrompida (não rotaciona em cima de um backup ruim).
if ! sqlite3 "$dest" "PRAGMA integrity_check;" | grep -q '^ok$'; then
    echo "ERRO: integrity_check falhou para $dest" >&2
    rm -f "$dest"
    exit 1
fi

gzip -f "$dest"

# Rotação: mantém as RETENTION cópias mais recentes e remove o restante.
ls -1t "$BACKUP_DIR"/db-*.sqlite3.gz 2>/dev/null | tail -n +"$((RETENTION + 1))" | xargs -r rm -f

echo "Backup concluído: ${dest}.gz (mantendo até $RETENTION cópias em $BACKUP_DIR)"

# --- Envio offsite (opcional) ---------------------------------------------------------
# Protege contra perda do servidor inteiro. Só executa se o destino estiver configurado.
if [ -n "${BELFIORE_OFFSITE_RSYNC_DEST:-}" ]; then
    echo "Enviando offsite via rsync para $BELFIORE_OFFSITE_RSYNC_DEST ..."
    rsync -az "${dest}.gz" "$BELFIORE_OFFSITE_RSYNC_DEST"
fi

if [ -n "${BELFIORE_OFFSITE_RCLONE_REMOTE:-}" ]; then
    echo "Enviando offsite via rclone para $BELFIORE_OFFSITE_RCLONE_REMOTE ..."
    rclone copy "${dest}.gz" "$BELFIORE_OFFSITE_RCLONE_REMOTE"
fi
