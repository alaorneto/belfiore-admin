"""Relatórios financeiros e gerenciais (seção "Relatórios" do menu).

Diferente do painel inicial — que mistura indicadores operacionais com uma visão
geral —, esta seção concentra relatórios de leitura mais analítica/contábil.

Usam a fotografia congelada de custo de cada item de venda (``VendaItem.custo``,
ver ``VendaItemCusto``/``VendaItemAdicionalCusto``), e não o custo *atual* de
produção do produto: assim os valores refletem exatamente o que foi cobrado e
produzido no momento da venda, mesmo que os produtos tenham sido editados depois
(produtos podem ser editados livremente — só a venda é congelada).
"""

from collections import OrderedDict
from decimal import Decimal

from gestao.models import StatusVenda, Venda
from gestao.utils.formatacao import dinheiro_html, formatar_dinheiro, formatar_percentual


def _linha_componente(nome, valor, total_receita, icone=None):
    percentual = (valor * Decimal("100") / total_receita) if total_receita else Decimal("0")
    return {
        "nome": nome,
        "valor": valor,
        "valor_formatado": formatar_dinheiro(valor),
        "valor_html": dinheiro_html(valor),
        "percentual": percentual,
        "percentual_formatado": formatar_percentual(percentual),
        "icone": icone,
    }


def distribuicao_receita_por_componente(inicio, fim):
    """Para que destino foi cada real recebido em vendas no período.

    Quebra a receita total (soma do ``total`` dos itens de venda não cancelados)
    nos componentes de custo do produto — receitas/preparos, ingredientes,
    consumíveis, trabalho e cada adicional percentual — na proporção em que
    efetivamente contribuíram para o preço cobrado de cada item.

    O **lucro entra como resíduo**: é o que sobra da receita total — ``Venda.total``,
    já líquida de desconto, como em ``vendas_no_periodo`` do painel — depois de
    descontar todos os componentes de custo identificados (que não mudam com o
    desconto: são o custo de produzir/entregar o que foi vendido). Isso garante que
    a soma das partes sempre feche exatamente com o total recebido, e faz qualquer
    desconto dado recair inteiramente sobre a margem — exatamente como acontece na
    prática.
    """
    vendas = (
        Venda.objects.filter(data__gte=inicio, data__lt=fim)
        .exclude(status=StatusVenda.CANCELADA)
        .prefetch_related("itens__custo__adicionais__tipo")
    )

    total_receita = Decimal("0")
    total_receitas_componente = Decimal("0")
    total_ingredientes = Decimal("0")
    total_consumiveis = Decimal("0")
    total_trabalho = Decimal("0")
    adicionais_por_tipo = OrderedDict()
    quantidade_itens = 0

    for venda in vendas:
        total_receita += venda.total
        for item in venda.itens.all():
            quantidade = item.quantidade
            custo = item.custo
            total_receitas_componente += quantidade * custo.custo_receitas_unitario
            total_ingredientes += quantidade * custo.custo_ingredientes_unitario
            total_consumiveis += quantidade * custo.custo_consumiveis_unitario
            total_trabalho += quantidade * custo.custo_trabalho_unitario
            quantidade_itens += 1
            for adicional in custo.adicionais.all():
                dados = adicionais_por_tipo.setdefault(
                    adicional.tipo_id, {"nome": adicional.tipo.nome, "valor": Decimal("0")}
                )
                dados["valor"] += quantidade * adicional.valor_unitario

    total_adicionais = sum((dados["valor"] for dados in adicionais_por_tipo.values()), Decimal("0"))
    total_categorizado = (
        total_receitas_componente
        + total_ingredientes
        + total_consumiveis
        + total_trabalho
        + total_adicionais
    )
    lucro = total_receita - total_categorizado

    componentes = [
        _linha_componente("Receitas (massas e preparos)", total_receitas_componente, total_receita, "menu_book"),
        _linha_componente("Ingredientes", total_ingredientes, total_receita, "nutrition"),
        _linha_componente("Consumíveis", total_consumiveis, total_receita, "inventory_2"),
        _linha_componente("Trabalho (mão de obra)", total_trabalho, total_receita, "engineering"),
    ]
    componentes.extend(
        _linha_componente(f"Adicional — {dados['nome']}", dados["valor"], total_receita, "percent")
        for dados in adicionais_por_tipo.values()
    )
    linha_lucro = _linha_componente("Lucro", lucro, total_receita, "trending_up")
    componentes.append(linha_lucro)

    return {
        "total_receita": total_receita,
        "total_receita_formatada": formatar_dinheiro(total_receita),
        "total_receita_html": dinheiro_html(total_receita),
        "quantidade_itens": quantidade_itens,
        "componentes": componentes,
        "lucro": lucro,
        "lucro_formatado": linha_lucro["valor_formatado"],
        "lucro_html": linha_lucro["valor_html"],
        "lucro_percentual_formatado": linha_lucro["percentual_formatado"],
    }


def distribuicao_receita_table(relatorio):
    return {
        "headers": ["Componente", "Valor", "% da receita"],
        "rows": [
            [
                componente["nome"],
                componente["valor_html"],
                componente["percentual_formatado"],
            ]
            for componente in relatorio["componentes"]
        ],
    }
