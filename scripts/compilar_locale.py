"""Compila os .po do projeto em .mo, sem depender de gettext/msgfmt.

O ambiente (Windows, sem gettext) não tem `msgfmt`, então este script faz o mínimo:
lê cada ``locale/**/LC_MESSAGES/django.po``, monta o catálogo (msgid→msgstr) e grava
o ``django.mo`` no formato GNU MO ao lado. Rode após editar qualquer .po:

    uv run python scripts/compilar_locale.py

Mantenha os .mo versionados (produção carrega o .mo, não o .po).
"""

import array
import struct
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
LOCALE = RAIZ / "locale"


def ler_po(caminho):
    """Parser mínimo de .po: devolve {msgid: msgstr} (inclui o header de msgid "")."""
    entradas = {}
    chave = valor = None
    alvo = None  # "id" ou "str" — para onde vão as linhas de continuação ""...""
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        if linha.startswith("msgid "):
            if chave is not None:
                entradas[chave] = valor
            chave = _descodificar(linha[len("msgid "):])
            valor = ""
            alvo = "id"
        elif linha.startswith("msgstr "):
            valor = _descodificar(linha[len("msgstr "):])
            alvo = "str"
        elif linha.startswith('"'):
            trecho = _descodificar(linha)
            if alvo == "id":
                chave += trecho
            elif alvo == "str":
                valor += trecho
    if chave is not None:
        entradas[chave] = valor
    return entradas


def _descodificar(token):
    token = token.strip()
    if token.startswith('"') and token.endswith('"'):
        token = token[1:-1]
    return token.encode("utf-8").decode("unicode_escape").encode("latin-1").decode("utf-8")


def escrever_mo(entradas, destino):
    chaves = sorted(entradas.keys())
    ids = b""
    strs = b""
    offsets = []
    for chave in chaves:
        id_bytes = chave.encode("utf-8")
        str_bytes = entradas[chave].encode("utf-8")
        offsets.append((len(ids), len(id_bytes), len(strs), len(str_bytes)))
        ids += id_bytes + b"\x00"
        strs += str_bytes + b"\x00"

    inicio_chaves = 7 * 4 + 16 * len(chaves)
    inicio_valores = inicio_chaves + len(ids)
    tabela = []
    for offset_id, tam_id, _, _ in offsets:
        tabela += [tam_id, inicio_chaves + offset_id]
    for _, _, offset_str, tam_str in offsets:
        tabela += [tam_str, inicio_valores + offset_str]

    saida = struct.pack(
        "Iiiiiii", 0x950412DE, 0, len(chaves), 7 * 4, 7 * 4 + len(chaves) * 8, 0, 0
    )
    saida += array.array("i", tabela).tobytes()
    saida += ids + strs
    destino.write_bytes(saida)


def main():
    arquivos = list(LOCALE.glob("*/LC_MESSAGES/django.po"))
    if not arquivos:
        print("Nenhum .po encontrado em locale/.")
        return
    for po in arquivos:
        entradas = ler_po(po)
        mo = po.with_suffix(".mo")
        escrever_mo(entradas, mo)
        traduzidas = sum(1 for chave, valor in entradas.items() if chave and valor)
        print(f"{po.relative_to(RAIZ)} -> {mo.name} ({traduzidas} traducao(oes))")


if __name__ == "__main__":
    main()
