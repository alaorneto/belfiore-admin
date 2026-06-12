"""Admin de lotes, produções e perdas."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.forms import PerdaEstoqueAdminForm


class LoteAdminBase(ModelAdmin):
    """Base para os admins de lotes de estoque.

    Centraliza a formatação de quantidades (na unidade correta de cada tipo de lote,
    via :func:`unidade_lote`) e do identificador do lote, evitando repetir esses
    métodos em cada admin de lote.
    """

    @admin.display(description="Quantidade inicial", ordering="quantidade_inicial")
    def quantidade_inicial_formatada(self, obj):
        return quantidade_html(obj.quantidade_inicial, unidade_lote(obj))

    @admin.display(description="Quantidade disponível", ordering="quantidade_disponivel")
    def quantidade_disponivel_formatada(self, obj):
        return quantidade_html(obj.quantidade_disponivel, unidade_lote(obj))

    @admin.display(description="Lote")
    def lote_formatado(self, obj):
        return formatar_lote(obj)

    @admin.display(description="Situação", ordering="data_validade")
    def validade_status(self, obj):
        if obj.esta_vencido:
            return badge_html("Vencido", "red", icone="warning")
        return badge_html("Válido", "green", icone="check_circle")

@admin.register(LoteIngrediente)
class LoteIngredienteAdmin(LoteAdminBase):
    list_display = [
        "ingrediente",
        "lote_formatado",
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "validade_status",
    ]
    list_filter = [("data_validade", RangeDateFilter), ("ingrediente", AutocompleteSelectFilter)]
    search_fields = ["ingrediente__nome"]
    autocomplete_fields = ["ingrediente", "compra_item"]
    readonly_fields = ["compra_item"]

    # Sobrescrito apenas para permitir ordenar a coluna pelo identificador do lote.
    @admin.display(description="Lote", ordering="identificador_lote")
    def lote_formatado(self, obj):
        return formatar_lote(obj)

@admin.register(LoteConsumivel)
class LoteConsumivelAdmin(LoteAdminBase):
    list_display = [
        "consumivel",
        "lote_formatado",
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "validade_status",
    ]
    list_filter = [("data_validade", RangeDateFilter), ("consumivel", AutocompleteSelectFilter)]
    search_fields = ["consumivel__nome"]
    autocomplete_fields = ["consumivel", "compra_item"]
    readonly_fields = ["compra_item"]

    # Sobrescrito apenas para permitir ordenar a coluna pelo identificador do lote.
    @admin.display(description="Lote", ordering="identificador_lote")
    def lote_formatado(self, obj):
        return formatar_lote(obj)

@admin.register(LoteReceita)
class LoteReceitaAdmin(LoteAdminBase):
    list_display = [
        "receita",
        "lote_formatado",
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "custo_unitario_formatado",
        "validade_status",
    ]
    list_filter = [("data_validade", RangeDateFilter), ("receita", AutocompleteSelectFilter)]
    search_fields = ["receita__nome"]
    autocomplete_fields = ["receita", "producao"]
    readonly_fields = [
        "receita",
        "producao",
        "lote_formatado",
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "custo_unitario_formatado",
    ]
    fields = [
        "receita",
        "producao",
        "lote_formatado",
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "custo_unitario_formatado",
    ]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Custo unitário")
    def custo_unitario_formatado(self, obj):
        return dinheiro_html(obj.custo_unitario) if obj and obj.pk else "-"

class ConsumoEstoqueReadonlyInline(TabularInline):
    extra = 0
    can_delete = False
    readonly_fields = ["lote", "quantidade_formatada"]
    fields = ["lote", "quantidade_formatada"]

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description="Quantidade")
    def quantidade_formatada(self, obj):
        return quantidade_html(obj.quantidade, unidade_lote(obj.lote)) if obj and obj.pk else "-"

class ProducaoConsumoIngredienteInline(ConsumoEstoqueReadonlyInline):
    model = ProducaoConsumoIngrediente

class ProducaoReceitaConsumoIngredienteInline(ConsumoEstoqueReadonlyInline):
    model = ProducaoReceitaConsumoIngrediente

class ProducaoReceitaConsumoReceitaInline(ConsumoEstoqueReadonlyInline):
    model = ProducaoReceitaConsumoReceita

@admin.register(ProducaoReceita)
class ProducaoReceitaAdmin(ModelAdmin):
    list_display = [
        "data_producao",
        "lote_formatado",
        "receita",
        "quantidade_formatada",
        "quantidade_estoque",
        "data_validade",
        "estoque_processado",
    ]
    list_filter = [
        ("data_producao", RangeDateFilter),
        ("data_validade", RangeDateFilter),
        ("estoque_processado", BooleanRadioFilter),
        ("receita", AutocompleteSelectFilter),
    ]
    search_fields = ["receita__nome", "observacoes"]
    autocomplete_fields = ["receita"]
    readonly_fields = ["quantidade_estoque", "estoque_processado"]
    fields = ["receita", "quantidade", "quantidade_estoque", "data_producao", "data_validade", "observacoes", "estoque_processado"]
    inlines = [ProducaoReceitaConsumoReceitaInline, ProducaoReceitaConsumoIngredienteInline]

    @admin.display(description="Entrada no estoque")
    def quantidade_estoque(self, obj):
        if not obj or not obj.receita_id:
            return "-"
        return quantidade_html(obj.quantidade_estoque, obj.receita.rendimento_unidade)

    @admin.display(description="Quantidade de receitas", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return numero_html(obj.quantidade)

    @admin.display(description="Lote")
    def lote_formatado(self, obj):
        return formatar_lote(getattr(obj, "lote_receita", None))

class ProducaoConsumoConsumivelInline(ConsumoEstoqueReadonlyInline):
    model = ProducaoConsumoConsumivel

class ProducaoConsumoReceitaInline(ConsumoEstoqueReadonlyInline):
    model = ProducaoConsumoReceita

@admin.register(ProducaoProduto)
class ProducaoProdutoAdmin(ModelAdmin):
    list_display = ["data_producao", "lote_formatado", "produto", "quantidade_formatada", "data_validade", "estoque_processado"]
    list_filter = [
        ("data_producao", RangeDateFilter),
        ("data_validade", RangeDateFilter),
        ("estoque_processado", BooleanRadioFilter),
        ("produto", AutocompleteSelectFilter),
    ]
    search_fields = ["produto__nome", "observacoes"]
    autocomplete_fields = ["produto"]
    readonly_fields = ["estoque_processado"]
    inlines = [ProducaoConsumoReceitaInline, ProducaoConsumoIngredienteInline, ProducaoConsumoConsumivelInline]

    @admin.display(description="Quantidade", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return quantidade_html(obj.quantidade, "un")

    @admin.display(description="Lote")
    def lote_formatado(self, obj):
        return formatar_lote(getattr(obj, "lote_produto", None))

@admin.register(LoteProduto)
class LoteProdutoAdmin(LoteAdminBase):
    list_display = [
        "produto",
        "lote_formatado",
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "validade_status",
    ]
    list_filter = [("data_validade", RangeDateFilter), ("produto", AutocompleteSelectFilter)]
    search_fields = ["produto__nome"]
    autocomplete_fields = ["produto", "producao"]
    readonly_fields = ["producao", "lote_formatado"]

@admin.register(PerdaEstoque)
class PerdaEstoqueAdmin(ModelAdmin):
    form = PerdaEstoqueAdminForm
    list_display = [
        "data",
        "tipo_item_formatado",
        "lote_formatado",
        "data_validade_lote",
        "quantidade_formatada",
        "processada",
    ]
    list_filter = [("data", RangeDateFilter), ("processada", BooleanRadioFilter)]
    search_fields = [
        "motivo",
        "lote_ingrediente__ingrediente__nome",
        "lote_consumivel__consumivel__nome",
        "lote_receita__receita__nome",
        "lote_produto__produto__nome",
    ]
    autocomplete_fields = ["lote_ingrediente", "lote_consumivel", "lote_receita", "lote_produto"]
    readonly_fields = ["processada"]
    fields = [
        "tipo_item",
        "lote_ingrediente",
        "lote_consumivel",
        "lote_receita",
        "lote_produto",
        "estoque_atual",
        "quantidade",
        "data",
        "motivo",
        "processada",
    ]

    @admin.display(description="Quantidade", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return quantidade_html(obj.quantidade, unidade_lote(obj.lote))

    @admin.display(description="Lote")
    def lote_formatado(self, obj):
        lote = obj.lote
        if not lote:
            return "-"
        if getattr(lote, "ingrediente_id", None):
            nome = lote.ingrediente
        elif getattr(lote, "consumivel_id", None):
            nome = lote.consumivel
        elif getattr(lote, "receita_id", None):
            nome = lote.receita
        elif getattr(lote, "produto_id", None):
            nome = lote.produto
        else:
            nome = ""
        return f"{formatar_lote(lote)} - {nome}" if nome else formatar_lote(lote)

    @admin.display(description="Data de validade")
    def data_validade_lote(self, obj):
        return formatar_data_br(getattr(obj.lote, "data_validade", None))

    @admin.display(description="Tipo do item")
    def tipo_item_formatado(self, obj):
        return {
            "ingrediente": "Ingrediente",
            "consumivel": "Consumível",
            "receita": "Receita",
            "produto": "Produto",
        }.get(tipo_lote(obj.lote), "-")
