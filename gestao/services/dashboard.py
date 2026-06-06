"""Montagem do contexto do painel inicial (dashboard).

Compara o mês atual com o anterior (compras, receita de vendas, lucro bruto e
margem), monta a série dos últimos 6 meses para o gráfico, e lista produtos mais
vendidos, alertas de estoque baixo e próximos vencimentos.

Observação: o "lucro" usa o custo *atual* de produção dos produtos
(``subtotal_pos_adicionais``), não o custo histórico no momento da venda — é uma
estimativa gerencial, não um valor contábil.
"""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
import json

from django.urls import reverse
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from gestao.models import Compra, Produto, ProducaoProduto, ProducaoReceita, StatusVenda, Venda
from gestao.services.estoque import linhas_estoque
from gestao.utils.formatacao import (
    dinheiro_html,
    formatar_dinheiro,
    formatar_lote,
    formatar_percentual,
    formatar_quantidade,
    quantidade_html,
)


def dinheiro(valor):
    return formatar_dinheiro(valor)


def percentual(valor):
    return formatar_percentual(valor)


def primeiro_dia_mes(referencia):
    return date(referencia.year, referencia.month, 1)


def adicionar_meses(referencia, meses):
    ano = referencia.year + ((referencia.month - 1 + meses) // 12)
    mes = ((referencia.month - 1 + meses) % 12) + 1
    dia = min(referencia.day, monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def intervalo_mes(referencia):
    inicio = primeiro_dia_mes(referencia)
    fim = adicionar_meses(inicio, 1)
    return inicio, fim


def variacao_percentual(atual, anterior):
    """Variação percentual entre dois períodos. ``None`` quando não há base de comparação."""
    atual = Decimal(atual or "0")
    anterior = Decimal(anterior or "0")
    if anterior == 0:
        return None if atual else Decimal("0")
    return (atual - anterior) * Decimal("100") / anterior


def compras_no_periodo(inicio, fim):
    compras = Compra.objects.filter(data_aquisicao__gte=inicio, data_aquisicao__lt=fim).prefetch_related("itens")
    return sum((compra.total for compra in compras), Decimal("0"))


def vendas_no_periodo(inicio, fim):
    """Receita, custo estimado, lucro e margem das vendas não canceladas no período."""
    vendas = (
        Venda.objects.filter(data__gte=inicio, data__lt=fim)
        .exclude(status=StatusVenda.CANCELADA)
        .prefetch_related("itens__produto")
    )
    receita = sum((venda.total for venda in vendas), Decimal("0"))
    custo = sum(
        (
            item.quantidade * item.produto.subtotal_pos_adicionais
            for venda in vendas
            for item in venda.itens.all()
        ),
        Decimal("0"),
    )
    lucro = receita - custo
    margem = lucro * Decimal("100") / receita if receita else Decimal("0")
    return {
        "receita": receita,
        "custo": custo,
        "lucro": lucro,
        "margem": margem,
        "quantidade": vendas.count(),
        "pendentes": vendas.exclude(status=StatusVenda.ENTREGUE).count(),
    }


def producoes_no_periodo(inicio, fim):
    return {
        "receitas": ProducaoReceita.objects.filter(data_producao__gte=inicio, data_producao__lt=fim).count(),
        "produtos": ProducaoProduto.objects.filter(data_producao__gte=inicio, data_producao__lt=fim).count(),
    }


def card(titulo, valor, anterior, icone, detalhe=None):
    variacao = variacao_percentual(valor, anterior)
    return {
        "titulo": titulo,
        "valor": valor,
        "valor_formatado": dinheiro(valor) if not titulo.startswith("Margem") else percentual(valor),
        "anterior_formatado": dinheiro(anterior) if not titulo.startswith("Margem") else percentual(anterior),
        "variacao": variacao,
        "variacao_formatada": percentual(variacao) if variacao is not None else "—",
        "icone": icone,
        "detalhe": detalhe,
    }


def serie_mensal(referencia, meses=6):
    inicio_base = primeiro_dia_mes(adicionar_meses(referencia, -(meses - 1)))
    pontos = []

    for indice in range(meses):
        inicio = adicionar_meses(inicio_base, indice)
        fim = adicionar_meses(inicio, 1)
        compras = compras_no_periodo(inicio, fim)
        vendas_data = vendas_no_periodo(inicio, fim)
        vendas = vendas_data["receita"]
        lucro = vendas_data["lucro"]

        pontos.append({
            "label": formats.date_format(inicio, "M/Y"),
            "compras": compras,
            "vendas": vendas,
            "lucro": lucro,
        })

    maior_valor = Decimal("0")
    for ponto in pontos:
        maior_valor = max(maior_valor, ponto["compras"], ponto["vendas"], ponto["lucro"])

    for ponto in pontos:
        ponto["compras_formatado"] = dinheiro(ponto["compras"])
        ponto["vendas_formatado"] = dinheiro(ponto["vendas"])
        ponto["lucro_formatado"] = dinheiro(ponto["lucro"])
        ponto["compras_percentual"] = int((ponto["compras"] / maior_valor) * 100) if maior_valor else 0
        ponto["vendas_percentual"] = int((ponto["vendas"] / maior_valor) * 100) if maior_valor else 0
        ponto["lucro_percentual"] = int((ponto["lucro"] / maior_valor) * 100) if maior_valor else 0
    return pontos


def produtos_mais_vendidos(inicio, fim):
    totais = {}
    itens = (
        Venda.objects.filter(data__gte=inicio, data__lt=fim)
        .exclude(status=StatusVenda.CANCELADA)
        .prefetch_related("itens__produto")
    )
    for venda in itens:
        for item in venda.itens.all():
            produto = item.produto
            if produto not in totais:
                totais[produto] = {"quantidade": Decimal("0"), "receita": Decimal("0")}
            totais[produto]["quantidade"] += item.quantidade
            totais[produto]["receita"] += item.total
    linhas = sorted(totais.items(), key=lambda item: item[1]["receita"], reverse=True)[:5]
    return [
        {
            "produto": produto,
            "quantidade": quantidade_html(dados["quantidade"], "un"),
            "receita": dinheiro(dados["receita"]),
            "receita_html": dinheiro_html(dados["receita"]),
            "url": reverse("admin:gestao_produto_change", args=[produto.pk]),
        }
        for produto, dados in linhas
    ]


def produtos_mais_vendidos_table(linhas):
    rows = [
        [
            format_html('<a class="text-important" href="{}">{}</a>', linha["url"], linha["produto"]),
            linha["quantidade"],
            linha["receita_html"],
        ]
        for linha in linhas
    ]
    if not rows:
        rows = [[mark_safe('<span class="text-font-subtle-light dark:text-font-subtle-dark">Nenhuma venda no período.</span>'), "", ""]]
    return {
        "headers": ["Produto", "Quantidade", "Receita"],
        "rows": rows,
    }


def alertas_estoque(limite=5):
    linhas = sorted(linhas_estoque(), key=lambda linha: (linha["quantidade"], linha["nome"]))[:limite]
    return [
        {
            "nome": linha["nome"],
            "tipo": linha["tipo_label"],
            "quantidade": linha["quantidade_html"],
            "url": linha["detalhe_url"],
        }
        for linha in linhas
    ]


def alertas_estoque_table(linhas):
    rows = [
        [
            format_html('<a class="text-important" href="{}">{}</a>', linha["url"], linha["nome"]),
            linha["tipo"],
            linha["quantidade"],
        ]
        for linha in linhas
    ]
    if not rows:
        rows = [[mark_safe('<span class="text-font-subtle-light dark:text-font-subtle-dark">Nenhum item cadastrado no estoque.</span>'), "", ""]]
    return {
        "headers": ["Item", "Tipo", "Saldo"],
        "rows": rows,
    }


def proximos_vencimentos(dias=7, limite=10):
    """Lotes com saldo que vencem nos próximos ``dias``, ordenados do mais urgente."""
    from gestao.models import LoteIngrediente, LoteConsumivel, LoteReceita, LoteProduto

    hoje = timezone.localdate()
    data_limite = hoje + timedelta(days=dias)
    
    vencimentos = []
    
    # Coletar todos os lotes que vencerão nos próximos 7 dias
    for lote_ing in LoteIngrediente.objects.filter(
        data_validade__gte=hoje,
        data_validade__lte=data_limite,
        quantidade_disponivel__gt=0
    ).select_related("ingrediente"):
        vencimentos.append({
            "tipo": "ingrediente",
            "tipo_label": "Ingrediente",
            "nome": str(lote_ing.ingrediente),
            "data_validade": lote_ing.data_validade,
            "dias_restantes": (lote_ing.data_validade - hoje).days,
            "quantidade": quantidade_html(lote_ing.quantidade_disponivel, lote_ing.ingrediente.unidade),
            "identificador": formatar_lote(lote_ing),
            "url": reverse("admin:gestao_loteingrediente_change", args=[lote_ing.pk]),
        })
    
    for lote_cons in LoteConsumivel.objects.filter(
        data_validade__gte=hoje,
        data_validade__lte=data_limite,
        quantidade_disponivel__gt=0
    ).select_related("consumivel"):
        vencimentos.append({
            "tipo": "consumivel",
            "tipo_label": "Consumível",
            "nome": str(lote_cons.consumivel),
            "data_validade": lote_cons.data_validade,
            "dias_restantes": (lote_cons.data_validade - hoje).days,
            "quantidade": quantidade_html(lote_cons.quantidade_disponivel, lote_cons.consumivel.unidade),
            "identificador": formatar_lote(lote_cons),
            "url": reverse("admin:gestao_loteconsumivel_change", args=[lote_cons.pk]),
        })
    
    for lote_rec in LoteReceita.objects.filter(
        data_validade__gte=hoje,
        data_validade__lte=data_limite,
        quantidade_disponivel__gt=0
    ).select_related("receita"):
        vencimentos.append({
            "tipo": "receita",
            "tipo_label": "Receita",
            "nome": str(lote_rec.receita),
            "data_validade": lote_rec.data_validade,
            "dias_restantes": (lote_rec.data_validade - hoje).days,
            "quantidade": quantidade_html(lote_rec.quantidade_disponivel, lote_rec.receita.rendimento_unidade),
            "identificador": formatar_lote(lote_rec),
            "url": reverse("admin:gestao_lotereceita_change", args=[lote_rec.pk]),
        })
    
    for lote_prod in LoteProduto.objects.filter(
        data_validade__gte=hoje,
        data_validade__lte=data_limite,
        quantidade_disponivel__gt=0
    ).select_related("produto"):
        vencimentos.append({
            "tipo": "produto",
            "tipo_label": "Produto",
            "nome": str(lote_prod.produto),
            "data_validade": lote_prod.data_validade,
            "dias_restantes": (lote_prod.data_validade - hoje).days,
            "quantidade": quantidade_html(lote_prod.quantidade_disponivel, lote_prod.produto.unidade),
            "identificador": formatar_lote(lote_prod),
            "url": reverse("admin:gestao_loteproduto_change", args=[lote_prod.pk]),
        })
    
    # Ordenar por dias restantes (mais próximo primeiro) e depois por data
    vencimentos.sort(key=lambda v: (v["dias_restantes"], v["data_validade"]))
    
    return vencimentos[:limite]


def tipo_vencimento_html(linha):
    classes = {
        "ingrediente": "bg-blue-100 text-blue-700 dark:bg-blue-900 dark:text-blue-200",
        "consumivel": "bg-green-100 text-green-700 dark:bg-green-900 dark:text-green-200",
        "receita": "bg-purple-100 text-purple-700 dark:bg-purple-900 dark:text-purple-200",
        "produto": "bg-amber-100 text-amber-700 dark:bg-amber-900 dark:text-amber-200",
    }
    icones = {
        "ingrediente": "spa",
        "consumivel": "local_shipping",
        "receita": "restaurant",
        "produto": "inventory_2",
    }
    return format_html(
        '<span class="inline-flex items-center gap-1 px-2 py-1 rounded-default text-xs font-medium {}">'
        '<span class="material-symbols-outlined md-16">{}</span>{}</span>',
        classes.get(linha["tipo"], "bg-base-100 text-font-default-light dark:bg-base-800 dark:text-font-default-dark"),
        icones.get(linha["tipo"], "inventory_2"),
        linha["tipo_label"],
    )


def dias_vencimento_html(dias_restantes):
    if dias_restantes <= 1:
        classes = "bg-red-100 text-red-700 dark:bg-red-900 dark:text-red-200"
    elif dias_restantes <= 3:
        classes = "bg-orange-100 text-orange-700 dark:bg-orange-900 dark:text-orange-200"
    else:
        classes = "bg-yellow-100 text-yellow-700 dark:bg-yellow-900 dark:text-yellow-200"
    return format_html(
        '<span class="inline-flex items-center justify-center px-2 py-1 rounded-default text-xs font-bold {}">{}</span>',
        classes,
        dias_restantes,
    )


def proximos_vencimentos_table(linhas):
    rows = [
        [
            formats.date_format(linha["data_validade"], "SHORT_DATE_FORMAT"),
            format_html('<a class="text-important" href="{}">{}</a>', linha["url"], linha["nome"]),
            tipo_vencimento_html(linha),
            dias_vencimento_html(linha["dias_restantes"]),
            linha["quantidade"],
        ]
        for linha in linhas
    ]
    if not rows:
        rows = [[mark_safe('<span class="text-font-subtle-light dark:text-font-subtle-dark">Nenhum item com vencimento nos próximos 7 dias.</span>'), "", "", "", ""]]
    return {
        "headers": ["Validade", "Item", "Tipo", "Dias", "Quantidade"],
        "rows": rows,
    }


def valor_grafico(valor):
    return None if Decimal(valor or "0") == 0 else float(valor)


def dataset_barra_mensal(label, pontos, chave, cor):
    return {
        "label": label,
        "data": [valor_grafico(ponto[chave]) for ponto in pontos],
        "backgroundColor": cor,
        "borderColor": cor,
        "grouped": True,
        "categoryPercentage": 0.7,
        "barPercentage": 0.75,
        "maxBarThickness": 14,
        "borderRadius": 2,
        "borderSkipped": "start",
        "minBarLength": 3,
        "maxTicksXLimit": 4,
        "displayYAxis": True,
    }


def serie_mensal_chart(pontos):
    return json.dumps({
        "labels": [ponto["label"] for ponto in pontos],
        "datasets": [
            dataset_barra_mensal("Compras", pontos, "compras", "rgb(220, 38, 38)"),
            dataset_barra_mensal("Receita", pontos, "vendas", "rgb(22, 163, 74)"),
            dataset_barra_mensal("Lucro", pontos, "lucro", "rgb(37, 99, 235)"),
        ],
    })


def serie_mensal_table(pontos):
    linhas = list(reversed(pontos))
    return {
        "headers": ["Mês", "Compras", "Receita de vendas", "Lucro bruto"],
        "rows": [
            [
                mark_safe(f'<span class="font-medium text-font-important-light dark:text-font-important-dark">{ponto["label"]}</span>'),
                dinheiro_html(ponto["compras"]),
                dinheiro_html(ponto["vendas"]),
                dinheiro_html(ponto["lucro"]),
            ]
            for ponto in linhas
        ],
    }


def dashboard_context():
    """Contexto completo do painel: cards comparativos, série mensal, rankings e alertas."""
    hoje = timezone.localdate()
    inicio_atual, fim_atual = intervalo_mes(hoje)
    inicio_anterior, fim_anterior = intervalo_mes(adicionar_meses(inicio_atual, -1))

    compras_atual = compras_no_periodo(inicio_atual, fim_atual)
    compras_anterior = compras_no_periodo(inicio_anterior, fim_anterior)
    vendas_atual = vendas_no_periodo(inicio_atual, fim_atual)
    vendas_anterior = vendas_no_periodo(inicio_anterior, fim_anterior)
    producoes_atual = producoes_no_periodo(inicio_atual, fim_atual)
    producoes_anterior = producoes_no_periodo(inicio_anterior, fim_anterior)

    serie = serie_mensal(hoje)
    produtos = produtos_mais_vendidos(inicio_atual, fim_atual)
    alertas = alertas_estoque()
    vencimentos = proximos_vencimentos()

    return {
        "periodo": {
            "atual": formats.date_format(inicio_atual, "F Y"),
            "anterior": formats.date_format(inicio_anterior, "F Y"),
        },
        "cards": [
            card("Compras no mês", compras_atual, compras_anterior, "shopping_cart", "Comparado ao mês anterior"),
            card("Receita de vendas", vendas_atual["receita"], vendas_anterior["receita"], "point_of_sale", "Vendas registradas no mês"),
            card("Lucro bruto", vendas_atual["lucro"], vendas_anterior["lucro"], "trending_up", "Receita menos custo estimado dos produtos"),
            card("Margem de lucro", vendas_atual["margem"], vendas_anterior["margem"], "percent", "Lucro bruto sobre receita de vendas"),
        ],
        "operacao": {
            "vendas": vendas_atual["quantidade"],
            "vendas_pendentes": vendas_atual["pendentes"],
            "producao_receitas": producoes_atual["receitas"],
            "producao_produtos": producoes_atual["produtos"],
            "producao_receitas_anterior": producoes_anterior["receitas"],
            "producao_produtos_anterior": producoes_anterior["produtos"],
            "produtos_ativos": Produto.objects.filter(ativo=True).count(),
        },
        "serie_mensal": serie,
        "serie_mensal_chart": serie_mensal_chart(serie),
        "serie_mensal_table": serie_mensal_table(serie),
        "produtos_mais_vendidos": produtos,
        "produtos_mais_vendidos_table": produtos_mais_vendidos_table(produtos),
        "alertas_estoque": alertas,
        "alertas_estoque_table": alertas_estoque_table(alertas),
        "proximos_vencimentos": vencimentos,
        "proximos_vencimentos_table": proximos_vencimentos_table(vencimentos),
    }
