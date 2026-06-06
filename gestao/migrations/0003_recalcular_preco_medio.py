from django.db import migrations


def recalcular_preco_medio(apps, schema_editor):
    """Recalcula o preço de referência de todos os itens com o novo critério.

    A partir de agora ``preco_unitario_atual`` é a média do custo das últimas 3 compras
    (ver ``CompraItem.atualizar_preco_atual_do_item``). Esta migração aplica o novo cálculo
    aos itens já cadastrados, para que receitas e produtos passem a usar a média
    imediatamente, sem depender de uma nova compra.

    Usa os modelos reais (e não os históricos) porque o cálculo depende de propriedades de
    conversão de unidade/custo que só existem nas classes concretas. É uma operação pontual.
    """
    from gestao.models import Consumivel, CompraItem, Ingrediente

    for item in list(Ingrediente.objects.all()) + list(Consumivel.objects.all()):
        CompraItem.atualizar_preco_atual_do_item(item)


class Migration(migrations.Migration):

    dependencies = [
        ("gestao", "0002_alter_consumivel_preco_unitario_atual_and_more"),
    ]

    operations = [
        migrations.RunPython(recalcular_preco_medio, migrations.RunPython.noop),
    ]
