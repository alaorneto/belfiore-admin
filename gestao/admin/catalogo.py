"""Admin de cadastros básicos."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.forms import FornecedorAdminForm


@admin.register(Fornecedor)
class FornecedorAdmin(ModelAdmin):
    form = FornecedorAdminForm
    list_display = ["identificador", "nome", "telefone_formatado", "pessoa_contato"]
    search_fields = ["nome", "identificador", "telefone", "pessoa_contato"]

    @admin.display(description="Telefone", ordering="telefone")
    def telefone_formatado(self, obj):
        return formatar_telefone(obj.telefone)

@admin.register(CategoriaIngrediente)
class CategoriaIngredienteAdmin(ModelAdmin):
    search_fields = ["nome"]

@admin.register(CategoriaConsumivel)
class CategoriaConsumivelAdmin(ModelAdmin):
    search_fields = ["nome"]

class ApresentacaoIngredienteInline(TabularInline):
    model = ApresentacaoIngrediente
    fields = ["nome", "quantidade", "unidade", "ativo"]

class ApresentacaoAdmin(ModelAdmin):
    @admin.display(description="Quantidade", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return quantidade_html(obj.quantidade, obj.unidade, converter_unidade=False)

@admin.register(ApresentacaoIngrediente)
class ApresentacaoIngredienteAdmin(ApresentacaoAdmin):
    list_display = ["ingrediente", "nome", "quantidade_formatada", "ativo"]
    list_filter = [
        ("ativo", BooleanRadioFilter),
        ("unidade", ChoicesDropdownFilter),
        ("ingrediente", AutocompleteSelectFilter),
    ]
    search_fields = ["nome", "ingrediente__nome"]
    autocomplete_fields = ["ingrediente"]

class ItemPrecificavelAdmin(ModelAdmin):
    exclude = ["unidade", "quantidade_por_item", "unidade_por_item", "preco_unitario_atual"]
    list_display = ["nome", "categoria", "apresentacoes_formatadas", "preco_atual_formatado", "estoque_minimo_formatado", "ultima_compra_formatada"]
    list_filter = [("categoria", RelatedDropdownFilter)]
    search_fields = ["nome", "categoria__nome"]
    readonly_fields = ["preco_atual_formatado", "ultima_compra_formatada"]
    autocomplete_fields = ["categoria"]
    inlines = [ApresentacaoIngredienteInline]

    def get_change_form_alert(self, request, obj=None):
        if obj is None or obj.apresentacoes.filter(ativo=True).exists():
            return None
        return aviso_informativo_html(
            "Cadastre uma forma de compra para poder lançar compras deste item.",
            "É a partir dela que o sistema sabe quanto vem em cada embalagem (ex.: \"pacote 1 kg\" "
            "= 1000 g) e converte para o estoque. Adicione pelo menos uma na lista abaixo.",
        )

    @admin.display(description="Formas de compra")
    def apresentacoes_formatadas(self, obj):
        apresentacoes = obj.apresentacoes.filter(ativo=True).order_by("nome")
        return ", ".join(apresentacao.nome for apresentacao in apresentacoes) or "-"

    @admin.display(description="Preço médio (últimas 3 compras)")
    def preco_atual_formatado(self, obj):
        if obj.tem_custo_pendente:
            # Nunca houve compra: "R$ 0,00/kg" seria enganoso — mostra o selo.
            return badge_html("Sem preço de compra", "amber")
        return preco_por_unidade_html(obj.preco_unitario_atual, obj.unidade)

    @admin.display(description="Estoque mínimo", ordering="estoque_minimo")
    def estoque_minimo_formatado(self, obj):
        if not obj.estoque_minimo:
            return "-"
        return quantidade_html(obj.estoque_minimo, obj.unidade)

    @admin.display(description="Última compra em", ordering="ultima_compra_em")
    def ultima_compra_formatada(self, obj):
        return formatar_data_br(obj.ultima_compra_em)

@admin.register(Ingrediente)
class IngredienteAdmin(ItemPrecificavelAdmin):
    autocomplete_fields = ["categoria"]
    inlines = [ApresentacaoIngredienteInline]

class ApresentacaoConsumivelInline(TabularInline):
    model = ApresentacaoConsumivel
    fields = ["nome", "quantidade", "unidade", "ativo"]

@admin.register(ApresentacaoConsumivel)
class ApresentacaoConsumivelAdmin(ApresentacaoAdmin):
    list_display = ["consumivel", "nome", "quantidade_formatada", "ativo"]
    list_filter = [
        ("ativo", BooleanRadioFilter),
        ("unidade", ChoicesDropdownFilter),
        ("consumivel", AutocompleteSelectFilter),
    ]
    search_fields = ["nome", "consumivel__nome"]
    autocomplete_fields = ["consumivel"]

@admin.register(Consumivel)
class ConsumivelAdmin(ItemPrecificavelAdmin):
    autocomplete_fields = ["categoria"]
    inlines = [ApresentacaoConsumivelInline]

@admin.register(Profissional)
class ProfissionalAdmin(ModelAdmin):
    list_display = ["nome", "custo_hora_formatado", "ativo"]
    list_filter = [("ativo", BooleanRadioFilter)]
    search_fields = ["nome"]

    @admin.display(description="Custo hora", ordering="custo_hora")
    def custo_hora_formatado(self, obj):
        return dinheiro_html(obj.custo_hora)
