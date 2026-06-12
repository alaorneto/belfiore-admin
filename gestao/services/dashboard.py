"""Montagem do contexto do painel inicial (dashboard).

Compara o mês atual com o anterior (compras, receita de vendas, lucro bruto e
margem), monta a série dos últimos 6 meses para o gráfico, e lista produtos mais
vendidos, alertas de estoque baixo e próximos vencimentos.

O "custo"/"lucro" usa a fotografia congelada de cada item (``VendaItem.custo``,
ver ``VendaItemCusto``), e não o custo *atual* de produção do produto — assim o
valor reflete o momento da venda mesmo que o produto tenha sido editado depois.
"""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
import json

from django.db.models import Q, Sum
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from gestao.models import Compra, Consumivel, Ingrediente, Produto, ProducaoProduto, ProducaoReceita, StatusVenda, Venda
from gestao.utils.formatacao import (
    badge_html,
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
    """Receita, custo congelado, lucro e margem das vendas não canceladas no período."""
    vendas = (
        Venda.objects.filter(data__gte=inicio, data__lt=fim)
        .exclude(status=StatusVenda.CANCELADA)
        .prefetch_related("itens__custo__adicionais")
    )
    receita = sum((venda.total for venda in vendas), Decimal("0"))
    custo = sum(
        (
            item.quantidade * item.custo.subtotal_pos_adicionais_unitario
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


def cor_nivel_estoque(fracao):
    """Cor da barra de nível conforme o saldo em relação ao mínimo (HSL).

    ``fracao`` = saldo ÷ mínimo, em [0, 1): quanto menor (mais vazio), mais vermelho;
    perto de 1 (quase no mínimo) fica amarelo. Vai do vermelho (0°) ao amarelo (~50°).
    """
    fracao = max(0.0, min(1.0, float(fracao)))
    matiz = int(round(fracao * 50))
    return f"hsl({matiz}, 85%, 45%)"


def nivel_estoque_html(fracao):
    """Barra proporcional (largura = % do mínimo) colorida pela severidade da falta."""
    percentual_minimo = max(0, min(100, int(round(float(fracao) * 100))))
    return format_html(
        '<span class="belf-nivel" title="{}% do mínimo">'
        '<span class="belf-nivel__trilha">'
        '<span class="belf-nivel__barra" style="width:{}%;background-color:{}"></span>'
        "</span>"
        '<span class="belf-nivel__valor">{}%</span>'
        "</span>",
        percentual_minimo,
        percentual_minimo,
        cor_nivel_estoque(fracao),
        percentual_minimo,
    )


def itens_em_falta(limite=10):
    """Ingredientes/consumíveis cujo saldo está **abaixo do estoque mínimo**.

    A urgência é **proporcional** (saldo ÷ mínimo), não absoluta: um item de mínimo
    1000 g com 50 g em estoque (5%) é mais crítico que um de mínimo 10 un com 5 un
    (50%), mesmo tendo mais unidades. A lista vem ordenada do mais crítico (menor
    fração) ao menos. Itens com mínimo 0 (não acompanhados) ficam de fora.
    """
    especificacoes = [
        (Ingrediente, "Ingrediente", "admin:gestao_ingrediente_change"),
        (Consumivel, "Consumível", "admin:gestao_consumivel_change"),
    ]
    linhas = []
    for modelo, tipo_label, url_name in especificacoes:
        itens = modelo.objects.filter(estoque_minimo__gt=0).annotate(
            saldo=Sum(
                "lotes__quantidade_disponivel",
                filter=Q(lotes__quantidade_disponivel__gt=0),
            )
        )
        for item in itens:
            saldo = item.saldo or Decimal("0")
            if saldo >= item.estoque_minimo:
                continue
            fracao = saldo / item.estoque_minimo
            linhas.append({
                "nome": item.nome,
                "tipo": tipo_label,
                "saldo": saldo,
                "minimo": item.estoque_minimo,
                "fracao": fracao,
                "saldo_html": quantidade_html(saldo, item.unidade),
                "minimo_html": quantidade_html(item.estoque_minimo, item.unidade),
                "url": reverse(url_name, args=[item.pk]),
            })
    linhas.sort(key=lambda linha: (linha["fracao"], linha["nome"]))
    return linhas[:limite]


def itens_em_falta_table(linhas):
    rows = [
        [
            format_html('<a class="text-important" href="{}">{}</a>', linha["url"], linha["nome"]),
            linha["saldo_html"],
            linha["minimo_html"],
            nivel_estoque_html(linha["fracao"]),
        ]
        for linha in linhas
    ]
    if not rows:
        rows = [[mark_safe('<span class="text-font-subtle-light dark:text-font-subtle-dark">Nenhum item abaixo do estoque mínimo.</span>'), "", "", ""]]
    return {
        "headers": ["Item", "Saldo", "Mínimo", "Nível"],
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
    variantes = {
        "ingrediente": "blue",
        "consumivel": "green",
        "receita": "purple",
        "produto": "amber",
    }
    icones = {
        "ingrediente": "spa",
        "consumivel": "local_shipping",
        "receita": "restaurant",
        "produto": "inventory_2",
    }
    return badge_html(
        linha["tipo_label"],
        variantes.get(linha["tipo"], "neutral"),
        icone=icones.get(linha["tipo"], "inventory_2"),
    )


def dias_vencimento_html(dias_restantes):
    if dias_restantes <= 1:
        variante = "red"
    elif dias_restantes <= 3:
        variante = "orange"
    else:
        variante = "yellow"
    return badge_html(str(dias_restantes), variante)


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

    # Comparação "mês até hoje" × "mesmo período do mês anterior": o mês corrente está em
    # curso, então comparar o mês inteiro contra o anterior faria tudo aparecer como queda
    # de -100% no começo do mês. Limitamos ambos os períodos ao mesmo número de dias.
    fim_atual_parcial = min(hoje + timedelta(days=1), fim_atual)
    dias_decorridos = (fim_atual_parcial - inicio_atual).days
    fim_anterior_parcial = min(inicio_anterior + timedelta(days=dias_decorridos), fim_anterior)

    compras_atual = compras_no_periodo(inicio_atual, fim_atual_parcial)
    compras_anterior = compras_no_periodo(inicio_anterior, fim_anterior_parcial)
    vendas_atual = vendas_no_periodo(inicio_atual, fim_atual_parcial)
    vendas_anterior = vendas_no_periodo(inicio_anterior, fim_anterior_parcial)
    producoes_atual = producoes_no_periodo(inicio_atual, fim_atual)
    producoes_anterior = producoes_no_periodo(inicio_anterior, fim_anterior)

    serie = serie_mensal(hoje)
    produtos = produtos_mais_vendidos(inicio_atual, fim_atual)
    faltando = itens_em_falta()
    vencimentos = proximos_vencimentos()

    return {
        "periodo": {
            "atual": formats.date_format(inicio_atual, "F Y"),
            "anterior": formats.date_format(inicio_anterior, "F Y"),
        },
        "cards": [
            card("Compras no mês", compras_atual, compras_anterior, "shopping_cart", "Comparado ao mesmo período do mês anterior"),
            card("Receita de vendas", vendas_atual["receita"], vendas_anterior["receita"], "point_of_sale", "Comparado ao mesmo período do mês anterior"),
            card("Lucro bruto", vendas_atual["lucro"], vendas_anterior["lucro"], "trending_up", "Receita menos custo estimado dos produtos"),
            card("Margem de lucro", vendas_atual["margem"], vendas_anterior["margem"], "percent", "Lucro bruto sobre receita de vendas"),
        ],
        "operacao": {
            "vendas": vendas_atual["quantidade"],
            "vendas_pendentes": vendas_atual["pendentes"],
            "ticket_medio": dinheiro_html(
                vendas_atual["receita"] / vendas_atual["quantidade"]
                if vendas_atual["quantidade"]
                else Decimal("0")
            ),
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
        "itens_em_falta": faltando,
        "itens_em_falta_table": itens_em_falta_table(faltando),
        "proximos_vencimentos": vencimentos,
        "proximos_vencimentos_table": proximos_vencimentos_table(vencimentos),
    }
