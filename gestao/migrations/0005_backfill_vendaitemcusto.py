from decimal import Decimal

from django.db import migrations


def preencher_custos_historicos(apps, schema_editor):
    """Cria a fotografia de custo dos itens de venda já existentes.

    Até aqui, ``Produto`` era imutável após ser vendido — então o estado *atual* do
    produto **é** o estado histórico, e dá para fotografar com exatidão a partir dele.
    Esta é a última janela em que isso é possível: a partir desta migração, produtos
    passam a poder ser editados livremente, e cada novo ``VendaItem`` já grava sua
    própria fotografia em ``VendaItem.save()`` (ver ``_congelar_custo``).

    Usa os modelos reais (e não os históricos) porque o cálculo depende de
    propriedades de custo que só existem nas classes concretas — mesmo critério da
    migração ``0003_recalcular_preco_medio``.
    """
    from gestao.models import VendaItem

    for item in VendaItem.objects.select_related("produto").prefetch_related("produto__adicionais__tipo"):
        item._congelar_custo()


def remover_custos_historicos(apps, schema_editor):
    apps.get_model("gestao", "VendaItemCusto").objects.all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("gestao", "0004_vendaitemcusto_vendaitemadicionalcusto"),
    ]

    operations = [
        migrations.RunPython(preencher_custos_historicos, remover_custos_historicos),
    ]
