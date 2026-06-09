#!/usr/bin/env bash
#
# Backup consistente do banco SQLite + da mídia (uploads de fotos) da aplicação Belfiore.
#
# - Banco: usa "sqlite3 .backup", que gera uma cópia íntegra mesmo com a aplicação escrevendo
#   (lida com lock/WAL) — não é preciso parar o serviço. Verifica integridade e comprime (gzip).
# - Mídia: compacta a pasta de uploads em um .tar.gz (verificado). Se a pasta não existir ou
#   estiver vazia, apenas avisa e segue — não derruba o backup do banco.
# - Mantém apenas as últimas N cópias de cada um (banco e mídia, separadamente).
# - Os backups ficam em /srv/belfiore-admin/backups, fora das releases (persistem entre deploys).
#
# Variáveis de ambiente (opcionais) para sobrescrever os padrões:
#   BELFIORE_DB_PATH         caminho do banco            (padrão: /srv/belfiore-admin/shared/db.sqlite3)
#   BELFIORE_MEDIA_PATH      pasta de mídia (uploads)    (padrão: /srv/belfiore-admin/shared/media)
#   BELFIORE_BACKUP_DIR      destino dos backups         (padrão: /srv/belfiore-admin/backups)
#   BELFIORE_BACKUP_RETENTION quantas cópias manter      (padrão: 14)
#
# Envio offsite (opcional — só roda se a variável estiver definida): envia o backup do banco
# E o da mídia (quando houver).
#   BELFIORE_OFFSITE_RSYNC_DEST    destino rsync/scp, ex.: "user@host:/backups/belfiore/"
#   BELFIORE_OFFSITE_RCLONE_REMOTE remote rclone, ex.: "s3:meu-bucket/belfiore/"
# Essas variáveis costumam vir de /etc/belfiore-backup.env (ver belfiore-backup.service).
#
set -euo pipefail

DB_PATH="${BELFIORE_DB_PATH:-/srv/belfiore-admin/shared/db.sqlite3}"
MEDIA_PATH="${BELFIORE_MEDIA_PATH:-/srv/belfiore-admin/shared/media}"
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

echo "Backup do banco concluído: ${dest}.gz (mantendo até $RETENTION cópias em $BACKUP_DIR)"

# --- Backup da mídia (uploads de fotos) -----------------------------------------------
# Compacta a pasta de uploads. Se não existir ou estiver vazia, apenas avisa e segue —
# o backup do banco (acima) é o crítico e não pode falhar por causa da mídia.
media_archive=""
if [ -d "$MEDIA_PATH" ] && [ -n "$(ls -A "$MEDIA_PATH" 2>/dev/null)" ]; then
    media_archive="$BACKUP_DIR/media-$timestamp.tar.gz"
    # -C no diretório-pai para guardar caminhos relativos (ex.: media/fotos/...).
    tar -czf "$media_archive" -C "$(dirname "$MEDIA_PATH")" "$(basename "$MEDIA_PATH")"

    # Valida o gzip antes de rotacionar (não apaga cópias boas por causa de uma ruim).
    if gzip -t "$media_archive" 2>/dev/null; then
        ls -1t "$BACKUP_DIR"/media-*.tar.gz 2>/dev/null | tail -n +"$((RETENTION + 1))" | xargs -r rm -f
        echo "Backup da mídia concluído: $media_archive (mantendo até $RETENTION cópias)"
    else
        echo "ERRO: arquivo de mídia corrompido, descartando: $media_archive" >&2
        rm -f "$media_archive"
        media_archive=""
    fi
else
    echo "Mídia: nada a copiar (pasta vazia ou inexistente em $MEDIA_PATH) — pulando."
fi

# --- Envio offsite (opcional) ---------------------------------------------------------
# Protege contra perda do servidor inteiro. Só executa se o destino estiver configurado.
# Envia o backup do banco e, quando houver, o da mídia.
offsite_files=("${dest}.gz")
[ -n "$media_archive" ] && offsite_files+=("$media_archive")

if [ -n "${BELFIORE_OFFSITE_RSYNC_DEST:-}" ]; then
    echo "Enviando offsite via rsync para $BELFIORE_OFFSITE_RSYNC_DEST ..."
    rsync -az "${offsite_files[@]}" "$BELFIORE_OFFSITE_RSYNC_DEST"
fi

if [ -n "${BELFIORE_OFFSITE_RCLONE_REMOTE:-}" ]; then
    echo "Enviando offsite via rclone para $BELFIORE_OFFSITE_RCLONE_REMOTE ..."
    for arquivo in "${offsite_files[@]}"; do
        rclone copy "$arquivo" "$BELFIORE_OFFSITE_RCLONE_REMOTE"
    done
fi
