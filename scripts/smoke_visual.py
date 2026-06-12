"""Smoke visual do admin: abre as telas-chave, confere que carregam e tira screenshots.

Não faz parte da suíte unitária (não há testes de JS) — é uma **rede de segurança
manual** para rodar antes de releases que mexem em UI/JS de cálculo ao vivo, onde uma
regressão (ex.: preço zerado na changelist) só aparece no navegador.

Como rodar (com o dev server de pé em outra aba):

    uv run python manage.py runserver            # 1) sobe o servidor
    uv run --with playwright python scripts/smoke_visual.py          # 2) captura tudo
    uv run --with playwright python scripts/smoke_visual.py --assert # 3) só valida (CI/pré-release)
    uv run --with playwright python scripts/smoke_visual.py produto_detalhe receita_editavel

Credenciais e alvo vêm de variáveis de ambiente (com defaults para o ambiente local):

    BELFIORE_SMOKE_URL       (default http://localhost:8000)
    BELFIORE_SMOKE_USER      (default previewbelf)
    BELFIORE_SMOKE_PASSWORD  (default preview12345)
    BELFIORE_SMOKE_CHANNEL   (default msedge — usa o Edge do sistema, sem baixar browser)

Cada página declara um **seletor-âncora** que precisa existir depois do carregamento;
no modo ``--assert`` o script sai com código ≠ 0 se qualquer página falhar (não
carregou ou a âncora sumiu). As imagens vão para ``tmp_screens/`` (gitignorado).
"""

import argparse
import os
import sys
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

BASE = os.environ.get("BELFIORE_SMOKE_URL", "http://localhost:8000").rstrip("/")
USER = os.environ.get("BELFIORE_SMOKE_USER", "previewbelf")
PASSWORD = os.environ.get("BELFIORE_SMOKE_PASSWORD", "preview12345")
CHANNEL = os.environ.get("BELFIORE_SMOKE_CHANNEL", "msedge")
OUT = Path(__file__).resolve().parent.parent / "tmp_screens"

# Cada entrada: nome -> (caminho, seletor-âncora que deve existir após carregar).
# A âncora prova que a tela renderizou o que importa, usando seletores estáveis do
# admin Django: todo formulário de mudança tem ``<form id="<modelo>_form">`` e toda
# changelist tem ``<form id="changelist-form">``. A lista de produtos é a exceção
# (grade de cartões): a âncora é o próprio cartão. Páginas com pk fixo dependem de o
# banco ter esses registros (ver os pks no docstring/seed local).
PAGINAS = {
    "painel": ("/admin/", "#content, .dashboard"),
    "produto_detalhe": ("/admin/gestao/produto/1/change/", "#id_margem_lucro_percentual"),
    "produto_pendente": ("/admin/gestao/produto/4/change/", "#id_margem_lucro_percentual"),
    "produto_lista": ("/admin/gestao/produto/", ".belf-produto-card"),
    "receita_editavel": ("/admin/gestao/receita/4/change/", "#receita_form"),
    "receita_bloqueada": ("/admin/gestao/receita/1/change/", "#receita_form"),
    "receita_lista": ("/admin/gestao/receita/", "#changelist-form"),
    "compra_lista": ("/admin/gestao/compra/", "#changelist-form"),
    "compra_detalhe": ("/admin/gestao/compra/1/change/", "#compra_form"),
    "estoque_painel": ("/admin/gestao/estoque/", ".estoque-painel, #content"),
    "ingrediente_lista": ("/admin/gestao/ingrediente/", "#changelist-form"),
    "ingrediente_detalhe": ("/admin/gestao/ingrediente/1/change/", "#ingrediente_form"),
    "venda_lista": ("/admin/gestao/venda/", "#changelist-form"),
    "venda_detalhe": ("/admin/gestao/venda/1/change/", "#venda_form"),
    "venda_kit": ("/admin/gestao/venda/2/change/", "#venda_form"),
    "cliente_lista": ("/admin/gestao/cliente/", "#changelist-form"),
    "kit_lista": ("/admin/gestao/kit/", "#changelist-form"),
    "kit_add": ("/admin/gestao/kit/add/", "#kit_form"),
    "kit_change": ("/admin/gestao/kit/3/change/", "#kit_form"),
}


def parse_args():
    parser = argparse.ArgumentParser(description="Smoke visual do admin Belfiore.")
    parser.add_argument("paginas", nargs="*", help="Nomes a verificar (default: todas).")
    parser.add_argument("--assert", dest="modo_assert", action="store_true",
                        help="Só valida (sem salvar screenshots); sai ≠ 0 se algo falhar.")
    parser.add_argument("--list", action="store_true", help="Lista os nomes disponíveis e sai.")
    return parser.parse_args()


def login(page):
    page.goto(f"{BASE}/admin/login/")
    page.fill("#id_username", USER)
    page.fill("#id_password", PASSWORD)
    page.click('button[type="submit"], input[type="submit"]')
    page.wait_for_load_state("networkidle")
    if "/login" in page.url:
        raise SystemExit(
            f"Login falhou para o usuário '{USER}'. Confira BELFIORE_SMOKE_USER/PASSWORD "
            f"e se esse usuário existe no banco de {BASE}."
        )


def verificar_pagina(page, nome, caminho, ancora, modo_assert):
    resposta = page.goto(f"{BASE}{caminho}")
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(900)  # dá tempo ao JS de cálculo ao vivo de preencher as linhas

    if resposta is not None and resposta.status >= 400:
        return False, f"HTTP {resposta.status}"
    try:
        page.wait_for_selector(ancora, timeout=2500, state="attached")
    except PlaywrightTimeout:
        return False, f"âncora ausente ({ancora})"

    if not modo_assert:
        OUT.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(OUT / f"{nome}.png"), full_page=True)
    return True, "ok"


def main():
    args = parse_args()
    if args.list:
        print("\n".join(PAGINAS))
        return 0

    nomes = args.paginas or list(PAGINAS)
    desconhecidos = [n for n in nomes if n not in PAGINAS]
    if desconhecidos:
        raise SystemExit(f"Nomes desconhecidos: {', '.join(desconhecidos)} (use --list).")

    falhas = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=CHANNEL, headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 950})
        login(page)
        for nome in nomes:
            caminho, ancora = PAGINAS[nome]
            ok, detalhe = verificar_pagina(page, nome, caminho, ancora, args.modo_assert)
            print(f"{'PASS' if ok else 'FALHOU'}: {nome} ({detalhe})")
            if not ok:
                falhas.append(nome)
        browser.close()

    if falhas:
        print(f"\n{len(falhas)} página(s) falharam: {', '.join(falhas)}", file=sys.stderr)
        return 1
    print(f"\nTodas as {len(nomes)} páginas OK.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
