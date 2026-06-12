"""Configuração do tema Unfold (navegação lateral, marca, estilos, cores).

Extraído de ``settings.py`` para que o arquivo de settings fique só com
configuração de infraestrutura — toda tela nova mexe na navegação aqui, não nas
settings. Importado em ``settings.py`` como ``UNFOLD``.

A navegação é montada a partir de :data:`NAVIGATION` (lista de grupos), que por
sua vez usa :func:`item` para reduzir o boilerplate de cada link.
"""

from django.templatetags.static import static
from django.urls import reverse_lazy


def item(title, icon, viewname, *, admin=True):
    """Item de menu. ``admin=True`` usa a rota de changelist do admin do modelo."""
    link = reverse_lazy(f"admin:{viewname}_changelist" if admin else viewname)
    return {"title": title, "icon": icon, "link": link}


def grupo(title, items, *, separator=True, collapsible=False):
    return {"title": title, "separator": separator, "collapsible": collapsible, "items": items}


NAVIGATION = [
    grupo("Painel", [item("Painel", "dashboard", "gestao_dashboard", admin=False)], separator=False),
    grupo("Vendas", [
        item("Vendas", "point_of_sale", "gestao_venda"),
        item("Clientes", "group", "gestao_cliente"),
    ]),
    grupo("Receitas", [
        item("Receitas", "menu_book", "gestao_receita"),
        item("Produtos", "bakery_dining", "gestao_produto"),
        item("Kits", "redeem", "gestao_kit"),
        item("Adicionais de custo", "percent", "gestao_tipoadicionalproduto"),
    ]),
    grupo("Relatórios", [
        item("Distribuição da receita", "pie_chart", "gestao_relatorio_distribuicao_receita", admin=False),
    ]),
    grupo("Estoque", [
        item("Painel de estoque", "inventory_2", "gestao_estoque_painel", admin=False),
        item("Produção de receitas", "restaurant_menu", "gestao_producaoreceita"),
        item("Produção de produtos", "inventory", "gestao_producaoproduto"),
        item("Perdas de estoque", "remove_shopping_cart", "gestao_perdaestoque"),
    ]),
    grupo("Compras", [
        item("Compras", "shopping_cart", "gestao_compra"),
        item("Fornecedores", "local_shipping", "gestao_fornecedor"),
    ]),
    grupo("Cadastros básicos", [
        item("Ingredientes", "nutrition", "gestao_ingrediente"),
        item("Consumíveis", "inventory_2", "gestao_consumivel"),
        item("Profissionais", "groups", "gestao_profissional"),
        item("Categorias de ingredientes", "category", "gestao_categoriaingrediente"),
        item("Categorias de consumíveis", "category", "gestao_categoriaconsumivel"),
    ], collapsible=True),
    grupo("Administração e autorização", [
        item("Usuários", "person", "auth_user"),
        item("Grupos", "admin_panel_settings", "auth_group"),
    ], collapsible=True),
]


UNFOLD = {
    "SITE_TITLE": "Belfiore - Gestão do negócio",
    "SITE_HEADER": "Belfiore - massas artesanais",
    "SITE_SUBHEADER": "Gestão do negócio",
    "SITE_ICON": {
        "light": lambda request: static("gestao/img/nova_logo_icone.png"),
        "dark": lambda request: static("gestao/img/nova_logo_icone.png"),
    },
    "SITE_SYMBOL": "bakery_dining",
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": False,
    "BORDER_RADIUS": "6px",
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": False,
        "navigation": NAVIGATION,
    },
    "STYLES": [
        lambda request: static("gestao/css/design-tokens.css"),
        lambda request: static("gestao/css/admin-theme.css"),
        lambda request: static("gestao/css/listas-admin.css"),
    ],
    "SCRIPTS": [
        lambda request: static("gestao/js/admin-messages.js"),
        lambda request: static("gestao/js/listas-admin.js"),
    ],
    "COLORS": {
        "primary": {
            "50": "oklch(97.6% 0.018 145)",
            "100": "oklch(94.8% 0.038 145)",
            "200": "oklch(89.5% 0.070 145)",
            "300": "oklch(80.6% 0.118 145)",
            "400": "oklch(69.2% 0.145 145)",
            "500": "oklch(57.8% 0.132 145)",
            "600": "oklch(47.0% 0.108 145)",
            "700": "oklch(37.5% 0.082 145)",
            "800": "oklch(29.8% 0.062 145)",
            "900": "oklch(24.0% 0.046 145)",
            "950": "oklch(16.8% 0.034 145)",
        },
        "base": {
            "50": "oklch(98.7% 0.004 95)",
            "100": "oklch(96.5% 0.006 95)",
            "200": "oklch(91.8% 0.008 95)",
            "300": "oklch(84.8% 0.010 95)",
            "400": "oklch(68.0% 0.012 95)",
            "500": "oklch(53.5% 0.014 95)",
            "600": "oklch(43.5% 0.014 95)",
            "700": "oklch(35.0% 0.013 95)",
            "800": "oklch(26.0% 0.011 95)",
            "900": "oklch(20.5% 0.010 95)",
            "950": "oklch(14.5% 0.008 95)",
        },
        "font": {
            "subtle-light": "var(--color-base-500)",
            "subtle-dark": "var(--color-base-400)",
            "default-light": "var(--color-base-700)",
            "default-dark": "var(--color-base-300)",
            "important-light": "var(--color-base-900)",
            "important-dark": "var(--color-base-100)",
        },
    },
}
