from django.db import migrations


def recalcular_preco_medio(apps, schema_editor):
    """Recalcula o preço de referência de todos os itens com o novo critério.

    A partir de agora ``preco_unitario_atual`` é a média do custo das últimas 3 compras
    (ver ``CompraItem.atualizar_preco_atual_do_item``). Esta migração aplica o novo cálculo
    aos itens já cadastrados, para que receitas e produtos passem a usar a média
    imediatamente, sem depender de uma nova compra.

    O cálculo em si usa os modelos reais (o recálculo depende de propriedades de conversão
    de unidade/custo que só existem nas classes concretas). Mas a *listagem* dos itens usa
    os modelos históricos (``apps.get_model``) para obter só os PKs — assim a migração não
    seleciona colunas que ainda não existem neste ponto do histórico (ex.: ``foto``, criada
    numa migração posterior) e continua replayável num banco recém-criado. É pontual.
    """
    from gestao.models import Consumivel, CompraItem, Ingrediente

    HistIngrediente = apps.get_model("gestao", "Ingrediente")
    HistConsumivel = apps.get_model("gestao", "Consumivel")

    for pk in list(HistIngrediente.objects.values_list("pk", flat=True)):
        CompraItem.atualizar_preco_atual_do_item(Ingrediente.objects.get(pk=pk))
    for pk in list(HistConsumivel.objects.values_list("pk", flat=True)):
        CompraItem.atualizar_preco_atual_do_item(Consumivel.objects.get(pk=pk))


class Migration(migrations.Migration):

    dependencies = [
        ("gestao", "0002_alter_consumivel_preco_unitario_atual_and_more"),
    ]

    operations = [
        migrations.RunPython(recalcular_preco_medio, migrations.RunPython.noop),
    ]
