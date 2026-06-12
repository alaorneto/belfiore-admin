"""Admin de clientes e vendas."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.forms import ClienteAdminForm


@admin.register(Cliente)
class ClienteAdmin(ModelAdmin):
    form = ClienteAdminForm
    list_display = ["nome", "email", "telefone_formatado", "cpf_formatado"]
    search_fields = ["nome", "email", "telefone", "cpf"]

    @admin.display(description="Telefone", ordering="telefone")
    def telefone_formatado(self, obj):
        return formatar_telefone(obj.telefone)

    @admin.display(description="CPF", ordering="cpf")
    def cpf_formatado(self, obj):
        return formatar_cpf(obj.cpf)

class VendaItemDisplayMixin:
    """Colunas de preço/total dos itens de venda, com ganchos para o venda-admin.js.

    Os atributos ``data-venda-item-*`` permitem que o JS recalcule preço e total ao
    trocar o produto ou a quantidade no formulário, antes de salvar.
    """

    def _preco_unitario_display(self, obj):
        valor = obj.preco_unitario if obj and obj.pk else Decimal("0")
        return format_html(
            '<span data-venda-item-preco-display data-venda-item-preco="{}">{}</span>',
            valor,
            dinheiro_html(valor) if obj and obj.pk else "-",
        )

    def _total_display(self, obj):
        return format_html(
            '<span data-venda-item-total-display>{}</span>',
            dinheiro_html(obj.total) if obj and obj.pk else "-",
        )

class VendaItemInline(VendaItemDisplayMixin, VendaInlineBloqueada, TabularInline):
    model = VendaItem
    autocomplete_fields = ["produto"]
    readonly_fields = ["preco_unitario_formatado", "total"]
    fields = ["produto", "quantidade", "preco_unitario_formatado", "total"]

    class Media:
        js = ("gestao/js/admin-live-utils.js", "gestao/js/venda-admin.js")

    @admin.display(description="Preço unitário")
    def preco_unitario_formatado(self, obj):
        return self._preco_unitario_display(obj)

    @admin.display(description="Total")
    def total(self, obj):
        return self._total_display(obj)

@admin.register(VendaItem)
class VendaItemAdmin(VendaItemDisplayMixin, ModelAdmin):
    list_display = ["venda", "produto", "quantidade_formatada", "preco_unitario_formatado", "total_formatado"]
    search_fields = ["venda__cliente__nome", "produto__nome"]
    autocomplete_fields = ["venda", "produto"]
    readonly_fields = ["preco_unitario_formatado", "total_formatado"]
    fields = ["venda", "produto", "quantidade", "preco_unitario_formatado", "total_formatado"]

    class Media:
        js = ("gestao/js/admin-live-utils.js", "gestao/js/venda-admin.js")

    @admin.display(description="Quantidade", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return quantidade_html(obj.quantidade, "un")

    @admin.display(description="Preço unitário", ordering="preco_unitario")
    def preco_unitario_formatado(self, obj):
        return self._preco_unitario_display(obj)

    @admin.display(description="Total")
    def total_formatado(self, obj):
        return self._total_display(obj)

@admin.register(Venda)
class VendaAdmin(ModelAdmin):
    list_display = [
        "data",
        "cliente",
        "data_entrega",
        "status_formatado",
        "forma_pagamento_formatada",
        "subtotal_formatado",
        "desconto_percentual_formatado",
        "total_formatado",
        "estoque_reservado",
    ]
    list_filter = [
        ("status", ChoicesDropdownFilter),
        ("data", RangeDateFilter),
        ("data_entrega", RangeDateFilter),
        ("forma_pagamento", ChoicesDropdownFilter),
        ("estoque_reservado", BooleanRadioFilter),
    ]
    search_fields = ["cliente__nome", "cliente__email", "cliente__cpf"]
    autocomplete_fields = ["cliente"]
    readonly_fields = ["estoque_reservado"]
    inlines = [VendaItemInline]
    actions = ["marcar_pronta_para_entrega", "marcar_entregue", "cancelar_vendas"]
    actions_submit_line = ["marcar_entregue_submit", "cancelar_venda_submit"]

    class Media:
        js = ("gestao/js/admin-live-utils.js", "gestao/js/venda-admin.js")

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:object_id>/cancelar/",
                self.admin_site.admin_view(self.cancelar_venda_view),
                name="gestao_venda_cancelar",
            ),
            path(
                "produto/<int:produto_id>/preco/",
                self.admin_site.admin_view(self.produto_preco_view),
                name="gestao_venda_produto_preco",
            ),
        ]
        return custom_urls + urls

    def produto_preco_view(self, request, produto_id):
        produto = get_object_or_404(Produto, pk=produto_id)
        return JsonResponse(
            {
                "preco": format(produto.preco_venda, "f"),
                "preco_formatado": dinheiro_html(produto.preco_venda),
            }
        )

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if venda_tem_uso_historico(obj):
            for field in ["cliente", "data", "data_entrega", "status", "desconto_percentual", "forma_pagamento", "observacoes"]:
                if field not in readonly_fields:
                    readonly_fields.append(field)
        return readonly_fields

    def get_actions_submit_line(self, request, object_id):
        venda = get_object_or_404(Venda, pk=object_id)
        if venda.status == StatusVenda.CANCELADA:
            return []
        prefixo_acao = f"{self.opts.app_label}_{self.opts.model_name}_"
        nomes_disponiveis = {f"{prefixo_acao}cancelar_venda_submit"}
        if venda.status == StatusVenda.PRONTA_ENTREGA:
            nomes_disponiveis.add(f"{prefixo_acao}marcar_entregue_submit")
        return [
            action
            for action in super().get_actions_submit_line(request, object_id)
            if action.action_name in nomes_disponiveis
        ]

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        cancelamento_solicitado = "gestao_venda_cancelar_venda_submit" in request.POST
        entrega_solicitada = "gestao_venda_marcar_entregue_submit" in request.POST
        if (
            change
            and venda_tem_uso_historico(obj)
            and form.changed_data
            and not cancelamento_solicitado
            and not entrega_solicitada
        ):
            messages.error(request, "Esta venda já movimentou estoque e não pode ser alterada.")
            return
        super().save_model(request, obj, form, change)

    def get_change_form_alert(self, request, obj=None):
        if not venda_tem_uso_historico(obj):
            return None
        titulo = "Esta venda foi cancelada." if obj.status == StatusVenda.CANCELADA else "Esta venda já reservou ou movimentou estoque."
        texto = (
            "O estoque foi estornado e a venda permanece no histórico comercial."
            if obj.status == StatusVenda.CANCELADA
            else "Por consistência do estoque e do histórico comercial, os itens e valores não podem ser alterados. Use as ações do rodapé para marcar como entregue ou cancelar e devolver os produtos ao estoque."
        )
        return aviso_informativo_html(titulo, texto)

    @action(description="Marcar como entregue", icon="check", variant=ActionVariant.SUCCESS)
    def marcar_entregue_submit(self, request, obj):
        try:
            obj.marcar_entregue()
        except ValidationError as exc:
            mensagens = exc.messages if hasattr(exc, "messages") else [str(exc)]
            for mensagem in mensagens:
                messages.error(request, mensagem)
        else:
            messages.success(request, "Venda marcada como entregue com sucesso.")

    @action(description="Cancelar venda e devolver estoque", icon="undo", variant=ActionVariant.DANGER)
    def cancelar_venda_submit(self, request, obj):
        try:
            obj.cancelar()
        except ValidationError as exc:
            mensagens = exc.messages if hasattr(exc, "messages") else [str(exc)]
            for mensagem in mensagens:
                messages.error(request, mensagem)
        else:
            messages.success(request, "Venda cancelada e estoque devolvido com sucesso.")

    def cancelar_venda_view(self, request, object_id):
        venda = get_object_or_404(Venda, pk=object_id)
        try:
            venda.cancelar()
        except ValidationError as exc:
            mensagens = exc.messages if hasattr(exc, "messages") else [str(exc)]
            for mensagem in mensagens:
                messages.error(request, mensagem)
        else:
            messages.success(request, "Venda cancelada e estoque devolvido com sucesso.")
        return HttpResponseRedirect(reverse("admin:gestao_venda_change", args=[venda.pk]))

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        venda = form.instance
        if venda.status in [StatusVenda.PRONTA_ENTREGA, StatusVenda.ENTREGUE]:
            venda.reservar_estoque_produtos()

    @admin.action(description="Marcar como pronta para entrega")
    def marcar_pronta_para_entrega(self, request, queryset):
        for venda in queryset:
            venda.status = StatusVenda.PRONTA_ENTREGA
            venda.save()

    @admin.action(description="Marcar como entregue")
    def marcar_entregue(self, request, queryset):
        for venda in queryset:
            venda.marcar_entregue()

    @admin.action(description="Cancelar venda e devolver estoque")
    def cancelar_vendas(self, request, queryset):
        canceladas = 0
        for venda in queryset:
            try:
                venda.cancelar()
            except ValidationError as exc:
                messages.error(request, f"{venda}: {'; '.join(exc.messages)}")
            else:
                canceladas += 1
        if canceladas:
            messages.success(request, f"{canceladas} venda(s) cancelada(s) e estoque devolvido.")

    @admin.display(description="Subtotal")
    def subtotal_formatado(self, obj):
        return dinheiro_html(obj.subtotal)

    @admin.display(description="Total")
    def total_formatado(self, obj):
        return dinheiro_html(obj.total)

    @admin.display(description="Desconto", ordering="desconto_percentual")
    def desconto_percentual_formatado(self, obj):
        return format_html('<span class="number-cell">{}</span>', formatar_percentual(obj.desconto_percentual))

    @admin.display(description="Status", ordering="status")
    def status_formatado(self, obj):
        return badge_html(obj.get_status_display(), STATUS_VENDA_VARIANTE.get(obj.status, "neutral"))

    @admin.display(description="Forma de pagamento", ordering="forma_pagamento")
    def forma_pagamento_formatada(self, obj):
        return obj.get_forma_pagamento_display()

@admin.register(ReservaVendaProduto)
class ReservaVendaProdutoAdmin(ModelAdmin):
    list_display = ["venda_item", "lote", "quantidade_formatada"]
    list_filter = [("lote__data_validade", RangeDateFilter), ("lote__produto", AutocompleteSelectFilter)]
    search_fields = ["venda_item__venda__cliente__nome", "lote__produto__nome"]
    autocomplete_fields = ["venda_item", "lote"]

    @admin.display(description="Quantidade", ordering="quantidade")
    def quantidade_formatada(self, obj):
        return quantidade_html(obj.quantidade, "un")
