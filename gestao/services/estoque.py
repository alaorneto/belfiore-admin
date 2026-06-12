"""Consultas de estoque para o painel e a tela de detalhe de cada item.

Reúne, para ingredientes, consumíveis, receitas e produtos, o saldo atual (soma dos
lotes disponíveis) e o extrato de movimentos (entradas por compra/produção e saídas
por produção/venda/perda), sempre formatados na unidade correta de cada tipo.
"""

from decimal import Decimal

from django.db.models import Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse

from gestao.models import Consumivel, Ingrediente, Produto, Receita
from gestao.utils.formatacao import formatar_lote, formatar_quantidade, quantidade_html, sigla_unidade


TIPOS_ESTOQUE = {
    "ingrediente": {
        "titulo": "Ingredientes",
        "modelo": Ingrediente,
        "tipo_label": "Ingrediente",
        "unidade": lambda item: item.unidade,
        "admin_url": "admin:gestao_ingrediente_change",
    },
    "consumivel": {
        "titulo": "Consumíveis",
        "modelo": Consumivel,
        "tipo_label": "Consumível",
        "unidade": lambda item: item.unidade,
        "admin_url": "admin:gestao_consumivel_change",
    },
    "receita": {
        "titulo": "Receitas",
        "modelo": Receita,
        "tipo_label": "Receita",
        "unidade": lambda item: item.rendimento_unidade,
        "admin_url": "admin:gestao_receita_change",
    },
    "produto": {
        "titulo": "Produtos",
        "modelo": Produto,
        "tipo_label": "Produto",
        "unidade": lambda item: "un",
        "admin_url": "admin:gestao_produto_change",
        # Kits não têm estoque próprio (na venda o estoque sai dos componentes);
        # listá-los aqui só geraria linhas eternas de "0,00 un".
        "filtro": {"eh_kit": False},
    },
}

ICONES_ESTOQUE = {
    "produto": "ramen_dining",
    "receita": "restaurant_menu",
    "ingrediente": "nutrition",
    "consumivel": "local_mall",
}


def lotes_disponiveis(item):
    return item.lotes.filter(quantidade_disponivel__gt=0).order_by("data_validade", "id")


def total_lotes(item):
    """Saldo total disponível de um item: soma do disponível de todos os seus lotes."""
    return sum((lote.quantidade_disponivel for lote in lotes_disponiveis(item)), Decimal("0"))


def linha_estoque(tipo, item, quantidade):
    unidade = TIPOS_ESTOQUE[tipo]["unidade"](item)
    return {
        "tipo": tipo,
        "tipo_label": TIPOS_ESTOQUE[tipo]["tipo_label"],
        "nome": item.nome,
        "item": item,
        "quantidade": quantidade,
        "quantidade_formatada": formatar_quantidade(quantidade),
        "quantidade_com_unidade": formatar_quantidade(quantidade, unidade),
        "quantidade_html": quantidade_html(quantidade, unidade),
        "unidade": sigla_unidade(unidade),
        "unidade_codigo": unidade,
        "detalhe_url": reverse("gestao_estoque_detalhe", args=[tipo, item.pk]),
    }


def linhas_estoque():
    """Linhas do painel de estoque (saldo de cada item por tipo).

    O saldo de cada item vem de uma **anotação agregada** (uma query por tipo, em vez
    de uma por item): soma do ``quantidade_disponivel`` dos lotes com saldo positivo —
    mesmo critério de :func:`total_lotes`, que segue servindo para a tela de detalhe.
    """
    linhas = []
    for tipo, config in TIPOS_ESTOQUE.items():
        itens = (
            config["modelo"]
            .objects.filter(**config.get("filtro", {}))
            .annotate(
                saldo_estoque=Sum(
                    "lotes__quantidade_disponivel",
                    filter=Q(lotes__quantidade_disponivel__gt=0),
                )
            )
            .order_by("nome")
        )
        for item in itens:
            linhas.append(linha_estoque(tipo, item, item.saldo_estoque or Decimal("0")))
    return linhas


def grupos_estoque():
    ordem = ["produto", "receita", "ingrediente", "consumivel"]
    linhas_por_tipo = {tipo: [] for tipo in ordem}
    for linha in linhas_estoque():
        linhas_por_tipo[linha["tipo"]].append(linha)
    return [
        {
            "tipo": tipo,
            "titulo": TIPOS_ESTOQUE[tipo]["titulo"],
            "icone": ICONES_ESTOQUE[tipo],
            "linhas": linhas_por_tipo[tipo],
        }
        for tipo in ordem
    ]


def lote_identificador(lote):
    return formatar_lote(lote)


def movimento(data, lote, descricao, origem, entrada=None, saida=None):
    entrada = Decimal(entrada or "0")
    saida = Decimal(saida or "0")
    return {
        "data": data,
        "lote": lote_identificador(lote),
        "data_validade": lote.data_validade,
        "descricao": descricao,
        "origem": origem,
        "entrada": entrada,
        "entrada_formatada": formatar_quantidade(entrada) if entrada else "-",
        "saida": saida,
        "saida_formatada": formatar_quantidade(saida) if saida else "-",
    }


def movimentos_ingrediente(item):
    movimentos = []
    for lote in item.lotes.select_related("compra_item__compra").all():
        if lote.compra_item_id:
            movimentos.append(movimento(
                lote.compra_item.compra.data_aquisicao,
                lote,
                "Entrada",
                f"Compra {lote.compra_item.compra_id}",
                entrada=lote.quantidade_inicial,
            ))
        for consumo in lote.consumos_receita.select_related("producao__receita").all():
            movimentos.append(movimento(
                consumo.producao.data_producao,
                lote,
                "Saída",
                f"Produção de receita: {consumo.producao.receita}",
                saida=consumo.quantidade,
            ))
        for consumo in lote.consumos_producao.select_related("producao__produto").all():
            movimentos.append(movimento(
                consumo.producao.data_producao,
                lote,
                "Saída",
                f"Produção de produto: {consumo.producao.produto}",
                saida=consumo.quantidade,
            ))
        for perda in lote.perdas.all():
            movimentos.append(movimento(perda.data, lote, "Saída", f"Perda: {perda.motivo}", saida=perda.quantidade))
    return movimentos


def movimentos_consumivel(item):
    movimentos = []
    for lote in item.lotes.select_related("compra_item__compra").all():
        if lote.compra_item_id:
            movimentos.append(movimento(
                lote.compra_item.compra.data_aquisicao,
                lote,
                "Entrada",
                f"Compra {lote.compra_item.compra_id}",
                entrada=lote.quantidade_inicial,
            ))
        for consumo in lote.consumos_producao.select_related("producao__produto").all():
            movimentos.append(movimento(
                consumo.producao.data_producao,
                lote,
                "Saída",
                f"Produção de produto: {consumo.producao.produto}",
                saida=consumo.quantidade,
            ))
        for perda in lote.perdas.all():
            movimentos.append(movimento(perda.data, lote, "Saída", f"Perda: {perda.motivo}", saida=perda.quantidade))
    return movimentos


def movimentos_receita(item):
    movimentos = []
    for lote in item.lotes.select_related("producao__receita").all():
        if lote.producao_id:
            movimentos.append(movimento(
                lote.producao.data_producao,
                lote,
                "Entrada",
                f"Produção de receita: {lote.producao.receita}",
                entrada=lote.quantidade_inicial,
            ))
        else:
            movimentos.append(movimento(lote.criado_em.date(), lote, "Entrada", "Lote manual", entrada=lote.quantidade_inicial))
        for consumo in lote.consumos_receita.select_related("producao__receita").all():
            movimentos.append(movimento(
                consumo.producao.data_producao,
                lote,
                "Saída",
                f"Produção de receita: {consumo.producao.receita}",
                saida=consumo.quantidade,
            ))
        for consumo in lote.consumos_produto.select_related("producao__produto").all():
            movimentos.append(movimento(
                consumo.producao.data_producao,
                lote,
                "Saída",
                f"Produção de produto: {consumo.producao.produto}",
                saida=consumo.quantidade,
            ))
        for perda in lote.perdas.all():
            movimentos.append(movimento(perda.data, lote, "Saída", f"Perda: {perda.motivo}", saida=perda.quantidade))
    return movimentos


def movimentos_produto(item):
    movimentos = []
    for lote in item.lotes.select_related("producao__produto").all():
        movimentos.append(movimento(
            lote.producao.data_producao,
            lote,
            "Entrada",
            f"Produção de produto: {lote.producao.produto}",
            entrada=lote.quantidade_inicial,
        ))
        for reserva in lote.reservas_venda.select_related("venda_item__venda").all():
            venda = reserva.venda_item.venda
            movimentos.append(movimento(
                venda.data_entrega or venda.data,
                lote,
                "Saída",
                f"Venda {venda.pk}",
                saida=reserva.quantidade,
            ))
        for perda in lote.perdas.all():
            movimentos.append(movimento(perda.data, lote, "Saída", f"Perda: {perda.motivo}", saida=perda.quantidade))
    return movimentos


def movimentos_estoque(tipo, item):
    """Extrato de movimentos do item, ordenado do mais recente ao mais antigo.

    Calcula o saldo corrente (running balance) andando de trás para frente: parte do
    saldo atual e, a cada movimento, desfaz a entrada e refaz a saída para obter o
    saldo após aquele movimento.
    """
    por_tipo = {
        "ingrediente": movimentos_ingrediente,
        "consumivel": movimentos_consumivel,
        "receita": movimentos_receita,
        "produto": movimentos_produto,
    }
    movimentos = sorted(
        por_tipo[tipo](item),
        key=lambda item: (item["data"], item["lote"], item["descricao"], item["origem"]),
        reverse=True,
    )
    unidade = TIPOS_ESTOQUE[tipo]["unidade"](item)
    saldo = total_lotes(item)
    for item_movimento in movimentos:
        item_movimento["saldo"] = saldo
        item_movimento["entrada_formatada"] = (
            formatar_quantidade(item_movimento["entrada"], unidade) if item_movimento["entrada"] else "-"
        )
        item_movimento["entrada_html"] = (
            quantidade_html(item_movimento["entrada"], unidade) if item_movimento["entrada"] else "-"
        )
        item_movimento["saida_formatada"] = (
            formatar_quantidade(item_movimento["saida"], unidade) if item_movimento["saida"] else "-"
        )
        item_movimento["saida_html"] = (
            quantidade_html(item_movimento["saida"], unidade) if item_movimento["saida"] else "-"
        )
        item_movimento["saldo_formatado"] = formatar_quantidade(saldo, unidade)
        item_movimento["saldo_html"] = quantidade_html(saldo, unidade)
        saldo = saldo - item_movimento["entrada"] + item_movimento["saida"]
    return movimentos


def lote_estoque(lote, unidade):
    return {
        "obj": lote,
        "identificador": lote_identificador(lote),
        "quantidade": lote.quantidade_disponivel,
        "quantidade_formatada": formatar_quantidade(lote.quantidade_disponivel),
        "quantidade_com_unidade": formatar_quantidade(lote.quantidade_disponivel, unidade),
        "quantidade_html": quantidade_html(lote.quantidade_disponivel, unidade),
        "data_validade": lote.data_validade,
        "esta_vencido": lote.esta_vencido,
    }


def detalhe_estoque(tipo, pk):
    """Monta o contexto da tela de detalhe de estoque de um item (lotes + movimentos + total)."""
    if tipo not in TIPOS_ESTOQUE:
        raise Http404("Tipo de estoque inexistente.")

    config = TIPOS_ESTOQUE[tipo]
    item = get_object_or_404(config["modelo"], pk=pk)
    unidade = config["unidade"](item)
    lotes = [lote_estoque(lote, unidade) for lote in lotes_disponiveis(item)]
    total = sum((lote["quantidade"] for lote in lotes), Decimal("0"))
    return {
        "tipo": tipo,
        "tipo_label": config["tipo_label"],
        "titulo": config["titulo"],
        "item": item,
        "lotes": lotes,
        "movimentos": movimentos_estoque(tipo, item),
        "total": total,
        "total_formatado": formatar_quantidade(total),
        "total_com_unidade": formatar_quantidade(total, unidade),
        "total_html": quantidade_html(total, unidade),
        "unidade": sigla_unidade(unidade),
        "unidade_codigo": unidade,
        "cadastro_url": reverse(config["admin_url"], args=[item.pk]),
    }
