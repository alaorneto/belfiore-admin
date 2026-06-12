"""Admin de compras."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.forms import CompraItemAdminForm


class CompraItemDisplayMixin:
    """Colunas formatadas compartilhadas entre o inline e o admin de itens de compra."""

    @admin.display(description="Total")
    def total(self, obj):
        return dinheiro_html(obj.total)

    @admin.display(description="Entrada no estoque")
    def quantidade_estoque(self, obj):
        if not obj or not obj.item:
            return "-"
        return quantidade_html(obj.quantidade_estoque, obj.item.unidade)

    @admin.display(description="Lote", ordering="identificador_lote")
    def identificador_lote_formatado(self, obj):
        lote = getattr(obj, "lote_ingrediente", None) or getattr(obj, "lote_consumivel", None)
        if lote:
            return formatar_lote(lote)
        return formatar_codigo_lote(obj.identificador_lote, obj.pk)

    @admin.display(description="Preço unitário", ordering="preco_unitario")
    def preco_unitario_formatado(self, obj):
        return dinheiro_html(obj.preco_unitario)

    @admin.display(description="Tipo do item")
    def tipo_item_label(self, obj):
        if obj and obj.ingrediente_apresentacao_id:
            return "Ingrediente"
        if obj and obj.consumivel_apresentacao_id:
            return "Consumível"
        return "-"

    @admin.display(description="Item")
    def item_apresentacao(self, obj):
        return str(obj.apresentacao) if obj and obj.apresentacao else "-"

class CompraItemInline(CompraItemDisplayMixin, CompraInlineBloqueada, TabularInline):
    model = CompraItem
    form = CompraItemAdminForm
    readonly_fields = ["total", "quantidade_estoque"]
    fields = [
        "tipo_item",
        "ingrediente_apresentacao",
        "consumivel_apresentacao",
        "quantidade",
        "quantidade_estoque",
        "identificador_lote",
        "data_validade",
        "preco_unitario",
        "total",
    ]

    readonly_display_fields = [
        "tipo_item_label",
        "item_apresentacao",
        "quantidade_formatada",
        "quantidade_estoque",
        "identificador_lote_formatado",
        "data_validade",
        "preco_unitario_formatado",
        "total",
    ]

    def get_fields(self, request, obj=None):
        if compra_tem_uso_historico(obj):
            return self.readonly_display_fields
        return super().get_fields(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if compra_tem_uso_historico(obj):
            return self.readonly_display_fields
        return super().get_readonly_fields(request, obj)

    @admin.display(description="Quantidade comprada", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return numero_html(obj.quantidade)

@admin.register(Compra)
class CompraAdmin(ModelAdmin):
    list_display = ["data_aquisicao", "fornecedor", "total_formatado"]
    list_filter = [("data_aquisicao", RangeDateFilter), ("fornecedor", AutocompleteSelectFilter)]
    search_fields = ["fornecedor__nome", "fornecedor__identificador"]
    autocomplete_fields = ["fornecedor"]
    inlines = [CompraItemInline]

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if compra_tem_uso_historico(obj):
            for field in ["fornecedor", "data_aquisicao", "observacoes"]:
                if field not in readonly_fields:
                    readonly_fields.append(field)
        return readonly_fields

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if change and compra_tem_uso_historico(obj) and form.changed_data:
            messages.error(
                request,
                "Esta compra já gerou movimentos no estoque (entradas usadas ou ajustadas) e não "
                "pode mais ser alterada. Para corrigir um erro, registre uma nova compra com os "
                "dados certos — ou lance uma perda de estoque, se for o caso.",
            )
            return
        super().save_model(request, obj, form, change)

    def get_change_form_alert(self, request, obj=None):
        if obj is None:
            return aviso_informativo_html(
                "Antes de lançar uma compra",
                "Escolha o fornecedor e a data no topo. Em cada item da lista abaixo, marque se é "
                "ingrediente ou consumível e escolha a forma de compra (ex.: \"farinha — pacote 1 "
                "kg\"). Se ainda não existir, cadastre o ingrediente/consumível e a forma de compra "
                "dele primeiro — ou clique no \"+\" ao lado do campo para criar na hora.",
            )
        if not compra_tem_uso_historico(obj):
            return None
        return aviso_informativo_html(
            "Esta compra já alimentou estoque que foi consumido ou ajustado.",
            "Por isso o cabeçalho e os itens não podem mais ser alterados ou removidos — mudar "
            "agora bagunçaria o saldo e o custo já registrados. Para corrigir um erro, registre "
            "uma nova compra com os dados certos.",
        )

    @admin.display(description="Total")
    def total_formatado(self, obj):
        return dinheiro_html(obj.total)

@admin.register(CompraItem)
class CompraItemAdmin(CompraItemDisplayMixin, ModelAdmin):
    form = CompraItemAdminForm
    list_display = [
        "compra",
        "apresentacao",
        "identificador_lote_formatado",
        "quantidade_formatada",
        "quantidade_estoque",
        "preco_unitario_formatado",
        "data_validade",
        "total",
    ]
    list_filter = [("data_validade", RangeDateFilter), ("compra__data_aquisicao", RangeDateFilter)]
    search_fields = [
        "ingrediente_apresentacao__ingrediente__nome",
        "ingrediente_apresentacao__nome",
        "consumivel_apresentacao__consumivel__nome",
        "consumivel_apresentacao__nome",
        "compra__fornecedor__nome",
    ]
    autocomplete_fields = ["compra", "ingrediente_apresentacao", "consumivel_apresentacao"]
    fields = [
        "compra",
        "tipo_item",
        "ingrediente_apresentacao",
        "consumivel_apresentacao",
        "identificador_lote",
        "quantidade",
        "quantidade_estoque",
        "preco_unitario",
        "data_validade",
        "total",
    ]
    readonly_fields = ["quantidade_estoque", "total"]

    @admin.display(description="Quantidade", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return numero_html(obj.quantidade)
