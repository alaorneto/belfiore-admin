#!/bin/sh

set -eu

echo "Coletando arquivos estáticos..."
python manage.py collectstatic --noinput --clear

echo "Verificando configuração do Django..."
python manage.py check

echo "Iniciando aplicação..."
exec "$@"
