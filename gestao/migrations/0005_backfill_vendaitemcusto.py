from decimal import Decimal

from django.db import migrations


def preencher_custos_historicos(apps, schema_editor):
    """Cria a fotografia de custo dos itens de venda já existentes.

    Até aqui, ``Produto`` era imutável após ser vendido — então o estado *atual* do
    produto **é** o estado histórico, e dá para fotografar com exatidão a partir dele.
    Esta é a última janela em que isso é possível: a partir desta migração, produtos
    passam a poder ser editados livremente, e cada novo ``VendaItem`` já grava sua
    própria fotografia em ``VendaItem.save()`` (ver ``_congelar_custo``).

    O cálculo usa o modelo real (depende de propriedades que só existem na classe
    concreta), mas a *listagem* dos itens usa o modelo histórico (``apps.get_model``)
    para obter só os PKs — assim a migração não seleciona colunas criadas em migrações
    posteriores (ex.: ``Produto.eh_kit``, da 0011) e continua replayável num banco
    recém-criado. Mesmo critério da ``0003_recalcular_preco_medio``.
    """
    from gestao.models import VendaItem

    HistVendaItem = apps.get_model("gestao", "VendaItem")
    for pk in list(HistVendaItem.objects.values_list("pk", flat=True)):
        VendaItem.objects.get(pk=pk)._congelar_custo()


def remover_custos_historicos(apps, schema_editor):
    apps.get_model("gestao", "VendaItemCusto").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("gestao", "0004_vendaitemcusto_vendaitemadicionalcusto"),
    ]

    operations = [
        migrations.RunPython(preencher_custos_historicos, remover_custos_historicos),
    ]
