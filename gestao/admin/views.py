"""Views customizadas do admin (painel, relatório, estoque, endpoints AJAX)."""

from gestao.admin.common import *  # noqa: F401,F403


def dashboard_view(request):
    context = {
        **admin.site.each_context(request),
        "title": "Painel",
        "dashboard": dashboard_context(),
    }
    return TemplateResponse(request, "admin/gestao/dashboard.html", context)

def mes_referencia_do_parametro(valor, padrao):
    """Converte ``?mes=AAAA-MM`` no primeiro dia daquele mês; usa ``padrao`` se ausente/inválido."""
    if valor:
        try:
            ano, mes = (int(parte) for parte in valor.split("-", 1))
            return date(ano, mes, 1)
        except (TypeError, ValueError):
            pass
    return primeiro_dia_mes(padrao)

def relatorio_view(request, slug):
    """View genérica dos relatórios da seção "Relatórios" (registro em
    ``services/relatorios.py``): resolve o slug, calcula o mês de referência
    (``?mes=AAAA-MM``) e a navegação por mês, e renderiza o template do relatório.
    """
    relatorio_def = relatorio_por_slug(slug)
    if relatorio_def is None:
        raise Http404("Relatório inexistente.")

    hoje = timezone.localdate()
    referencia = mes_referencia_do_parametro(request.GET.get("mes"), hoje)
    inicio, fim = intervalo_mes(referencia)
    relatorio = relatorio_def["service"](inicio, fim)

    mes_seguinte = adicionar_meses(inicio, 1)
    context = {
        **admin.site.each_context(request),
        "title": relatorio_def["titulo"],
        "relatorio": relatorio,
        "tabela": relatorio_def["tabela"](relatorio),
        "periodo": formats.date_format(inicio, "F \\d\\e Y"),
        "mes_atual": inicio.strftime("%Y-%m"),
        "mes_anterior": adicionar_meses(inicio, -1).strftime("%Y-%m"),
        "mes_seguinte": mes_seguinte.strftime("%Y-%m"),
        "permite_avancar": mes_seguinte <= primeiro_dia_mes(hoje),
    }
    return TemplateResponse(request, relatorio_def["template"], context)

def painel_estoque_view(request):
    context = {
        **admin.site.each_context(request),
        "title": "Painel de estoque",
        "grupos": grupos_estoque(),
    }
    return TemplateResponse(request, "admin/gestao/estoque_painel.html", context)


# Tipos suportados pelo preview de custo ao vivo das linhas de receita/produto/kit.
# Cada tipo declara: modelo, unidade de exibição, cálculo do custo p/ uma quantidade
# e se está pendente de preço de compra. Adicionar um tipo = só mais uma entrada aqui
# (mesmo padrão do TIPOS_ESTOQUE em services/estoque.py).
TIPOS_PREVIEW = {
    "ingrediente": {
        "modelo": Ingrediente,
        "unidade": lambda item: sigla_unidade(item.unidade),
        "custo": lambda item, qtd: item.custo_para_quantidade(qtd),
        "pendente": lambda item: item.tem_custo_pendente,
    },
    "consumivel": {
        "modelo": Consumivel,
        "unidade": lambda item: sigla_unidade(item.unidade),
        "custo": lambda item, qtd: item.custo_para_quantidade(qtd),
        "pendente": lambda item: item.tem_custo_pendente,
    },
    "receita": {
        "modelo": Receita,
        "unidade": lambda item: sigla_unidade(item.rendimento_unidade),
        "custo": lambda item, qtd: item.custo_para_quantidade(qtd),
        "pendente": lambda item: item.tem_custo_pendente,
    },
    "profissional": {
        "modelo": Profissional,
        "unidade": lambda item: "h",
        "custo": lambda item, qtd: item.custo_hora * qtd,
        "pendente": lambda item: False,
    },
    # "Produtos do kit": o custo do componente é o custo de produção completo do
    # produto (itens + mão de obra + adicionais) × quantidade.
    "produto": {
        "modelo": Produto,
        "unidade": lambda item: "un",
        "custo": lambda item, qtd: item.subtotal_pos_adicionais * qtd,
        "pendente": lambda item: item.tem_custo_pendente,
    },
}

def unidade_automatica_view(request, tipo, pk):
    config = TIPOS_PREVIEW.get(tipo)
    if config is None:
        raise Http404("Tipo de unidade inexistente.")
    quantidade = decimal_parametro(request.GET.get("quantidade"))
    item = get_object_or_404(config["modelo"], pk=pk)
    return JsonResponse({
        "unidade": config["unidade"](item) or "-",
        "custo": formatar_dinheiro(config["custo"](item, quantidade)),
        "pendente": config["pendente"](item),
    })

def perda_lote_info_view(request, tipo, pk):
    modelos = {
        "ingrediente": LoteIngrediente,
        "consumivel": LoteConsumivel,
        "receita": LoteReceita,
        "produto": LoteProduto,
    }
    modelo = modelos.get(tipo)
    if not modelo:
        raise Http404("Tipo de lote inexistente.")

    lote = get_object_or_404(modelo, pk=pk)
    return JsonResponse(
        {
            "estoque": estoque_lote_formatado(lote),
            "lote": formatar_lote(lote),
        }
    )

def detalhe_estoque_view(request, tipo, pk):
    context = {
        **admin.site.each_context(request),
        "title": "Detalhe do estoque",
        "detalhe": detalhe_estoque(tipo, pk),
    }
    return TemplateResponse(request, "admin/gestao/estoque_detalhe.html", context)
