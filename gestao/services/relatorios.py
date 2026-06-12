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


def _fracoes_custo_receita(receita, _visitados=None):
    """(frac_ingredientes, frac_trabalho) dada a composição atual da receita.

    Como receitas são imutáveis após terem sido usadas em produções, a composição
    atual reflete exatamente o estado no momento da venda.

    frac_ingredientes + frac_trabalho = 1 sempre (receitas não têm consumíveis).
    """
    if _visitados is None:
        _visitados = set()
    if receita.pk in _visitados:
        return Decimal("0"), Decimal("0")
    _visitados.add(receita.pk)

    total = receita.custo_total
    if not total:
        return Decimal("1"), Decimal("0")

    frac_ing = receita.custo_ingredientes / total
    frac_trab = receita.custo_trabalho / total
    for rr in receita.receitas_base.all():
        sub_custo = rr.custo
        if sub_custo:
            f_ing_sub, f_trab_sub = _fracoes_custo_receita(rr.receita_base, _visitados)
            frac_ing += sub_custo / total * f_ing_sub
            frac_trab += sub_custo / total * f_trab_sub

    return frac_ing, frac_trab


def distribuicao_receita_por_componente(inicio, fim):
    """Para que destino foi cada real recebido em vendas no período.

    Quebra a receita total (soma do ``total`` dos itens de venda não cancelados)
    nos componentes de custo do produto — ingredientes, consumíveis, trabalho e
    cada adicional percentual — na proporção em que efetivamente contribuíram para
    o preço cobrado de cada item.

    O custo das receitas (``custo_receitas_unitario``) é redistribuído entre
    Ingredientes e Trabalho usando as frações de composição atual das receitas
    (que são imutáveis após uso em produção, refletindo o estado histórico).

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
        .prefetch_related(
            "itens__custo__adicionais__tipo",
            "itens__produto__receitas__receita__ingredientes__ingrediente",
            "itens__produto__receitas__receita__trabalhos__profissional",
            "itens__produto__receitas__receita__receitas_base__receita_base__ingredientes__ingrediente",
            "itens__produto__receitas__receita__receitas_base__receita_base__trabalhos__profissional",
        )
    )

    total_receita = Decimal("0")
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
            custo_receitas = quantidade * custo.custo_receitas_unitario
            total_ingredientes += quantidade * custo.custo_ingredientes_unitario
            total_consumiveis += quantidade * custo.custo_consumiveis_unitario
            total_trabalho += quantidade * custo.custo_trabalho_unitario
            quantidade_itens += 1

            if custo_receitas:
                # Pares (receita, peso em R$) usados para redistribuir o custo de
                # receitas em Ingredientes/Trabalho. Para um produto comum, as receitas
                # do próprio produto; para um KIT, as receitas de cada produto
                # componente, ponderadas pela quantidade do componente no kit.
                if item.produto.eh_kit:
                    receitas_pesos = [
                        (pr.receita, pr.custo * kp.quantidade)
                        for kp in item.produto.itens_kit.all()
                        for pr in kp.produto_componente.receitas.all()
                    ]
                else:
                    receitas_pesos = [(pr.receita, pr.custo) for pr in item.produto.receitas.all()]
                custo_atual_receitas = sum((peso for _, peso in receitas_pesos), Decimal("0"))
                if custo_atual_receitas:
                    for receita, peso_valor in receitas_pesos:
                        if peso_valor:
                            peso = peso_valor / custo_atual_receitas
                            f_ing, f_trab = _fracoes_custo_receita(receita)
                            total_ingredientes += custo_receitas * peso * f_ing
                            total_trabalho += custo_receitas * peso * f_trab
                else:
                    total_trabalho += custo_receitas

            for adicional in custo.adicionais.all():
                dados = adicionais_por_tipo.setdefault(
                    adicional.tipo_id, {"nome": adicional.tipo.nome, "valor": Decimal("0")}
                )
                dados["valor"] += quantidade * adicional.valor_unitario

    total_adicionais = sum((dados["valor"] for dados in adicionais_por_tipo.values()), Decimal("0"))
    total_categorizado = (
        total_ingredientes
        + total_consumiveis
        + total_trabalho
        + total_adicionais
    )
    lucro = total_receita - total_categorizado

    componentes = [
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


# Registro de relatórios: cada entrada descreve um relatório por completo (slug,
# rótulo/ícone do menu, função-serviço que recebe (inicio, fim) e devolve o dicionário
# do relatório, função que monta a tabela, e o template). A view genérica
# ``relatorio_view`` (em admin/views.py) resolve o slug aqui e cuida da navegação por
# mês; ``config/urls.py`` gera as rotas desta lista. Adicionar um relatório novo =
# uma entrada aqui (+ 1 linha no menu de `config/unfold.py`, que não pode importar
# este módulo por rodar antes do app registry).
RELATORIOS = [
    {
        "slug": "distribuicao-receita",
        "titulo": "Distribuição da receita",
        "icone": "pie_chart",
        "service": distribuicao_receita_por_componente,
        "tabela": distribuicao_receita_table,
        "template": "admin/gestao/relatorio_distribuicao_receita.html",
    },
]


def nome_url_relatorio(slug):
    """Nome da rota de um relatório a partir do slug (hífens viram underscore)."""
    return f"gestao_relatorio_{slug.replace('-', '_')}"


def relatorio_por_slug(slug):
    return next((relatorio for relatorio in RELATORIOS if relatorio["slug"] == slug), None)
