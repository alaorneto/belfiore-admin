"""Admin de produtos e kits."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.common import _custo_ou_pendente_html
from gestao.admin.widgets import PercentInput, PrecoInput


@admin.register(TipoAdicionalProduto)
class TipoAdicionalProdutoAdmin(ModelAdmin):
    search_fields = ["nome", "descricao"]

class ProdutoReceitaInline(TabularInline):
    model = ProdutoReceita
    empty_message = "Este produto não possui receitas."
    autocomplete_fields = ["receita"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["receita", "quantidade", "unidade_automatica", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return sigla_unidade(obj.receita.rendimento_unidade) if obj and obj.receita_id else "-"

    @admin.display(description="Quantidade")
    def quantidade_com_unidade(self, obj):
        if obj and obj.receita_id:
            return quantidade_html(obj.quantidade, obj.receita.rendimento_unidade)
        return "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        if obj and obj.receita_id and obj.quantidade:
            return _custo_ou_pendente_html(obj.custo, obj.tem_custo_pendente)
        return "-"

class ProdutoIngredienteInline(TabularInline):
    model = ProdutoIngrediente
    empty_message = "Este produto não possui ingredientes."
    autocomplete_fields = ["ingrediente"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["ingrediente", "quantidade", "unidade_automatica", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return sigla_unidade(obj.ingrediente.unidade) if obj and obj.ingrediente_id else "-"

    @admin.display(description="Quantidade")
    def quantidade_com_unidade(self, obj):
        if obj and obj.ingrediente_id:
            return quantidade_html(obj.quantidade, obj.ingrediente.unidade)
        return "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        if obj and obj.ingrediente_id and obj.quantidade:
            return _custo_ou_pendente_html(obj.custo, obj.tem_custo_pendente)
        return "-"

class ProdutoConsumivelInline(TabularInline):
    model = ProdutoConsumivel
    empty_message = "Este produto não possui consumíveis."
    autocomplete_fields = ["consumivel"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["consumivel", "quantidade", "unidade_automatica", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return sigla_unidade(obj.consumivel.unidade) if obj and obj.consumivel_id else "-"

    @admin.display(description="Quantidade")
    def quantidade_com_unidade(self, obj):
        if obj and obj.consumivel_id:
            return quantidade_html(obj.quantidade, obj.consumivel.unidade)
        return "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        if obj and obj.consumivel_id and obj.quantidade:
            return _custo_ou_pendente_html(obj.custo, obj.tem_custo_pendente)
        return "-"

class ProdutoTrabalhoInline(TabularInline):
    model = ProdutoTrabalho
    empty_message = "Este produto não tem mão de obra registrada."
    autocomplete_fields = ["profissional"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["profissional", "horas", "unidade_automatica", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return "h" if obj and obj.profissional_id else "-"

    @admin.display(description="Horas")
    def horas_formatada(self, obj):
        return quantidade_html(obj.horas, "h") if obj and obj.pk else "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        return dinheiro_html(obj.custo) if obj and obj.profissional_id and obj.horas else "-"

class ProdutoAdicionalPercentualInline(TabularInline):
    model = ProdutoAdicionalPercentual
    empty_message = "Este produto não possui adicionais."
    autocomplete_fields = ["tipo"]
    readonly_fields = ["unidade_automatica", "valor_formatado"]
    fields = ["tipo", "percentual", "unidade_automatica", "valor_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return "%" if obj and obj.tipo_id else "-"

    @admin.display(description="Percentual")
    def percentual_formatado(self, obj):
        return format_html('<span class="number-cell">{}</span>', formatar_percentual(obj.percentual)) if obj and obj.pk else "-"

    @admin.display(description="Valor")
    def valor_formatado(self, obj):
        return dinheiro_html(obj.valor) if obj and obj.tipo_id else "-"

class ProdutoKitItemFormSet(forms.BaseInlineFormSet):
    """Garante que um kit tenha pelo menos 2 produtos (senão não é um kit)."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        componentes = [
            form
            for form in self.forms
            if getattr(form, "cleaned_data", None)
            and not form.cleaned_data.get("DELETE")
            and form.cleaned_data.get("produto_componente")
        ]
        if len(componentes) < 2:
            raise ValidationError("Um kit precisa de pelo menos 2 produtos. Adicione os produtos que o compõem.")

class ProdutoKitItemInline(TabularInline):
    model = ProdutoKitItem
    fk_name = "produto"
    formset = ProdutoKitItemFormSet
    empty_message = "Este kit ainda não tem produtos."
    verbose_name_plural = "Produtos do kit"
    autocomplete_fields = ["produto_componente"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["produto_componente", "quantidade", "unidade_automatica", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return "un" if obj and obj.produto_componente_id else "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        if obj and obj.produto_componente_id and obj.quantidade:
            return _custo_ou_pendente_html(obj.custo, obj.tem_custo_pendente)
        return "-"

class LoteProdutoInline(TabularInline):
    model = LoteProduto
    extra = 0
    can_delete = False
    readonly_fields = [
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "custo_unitario_formatado",
    ]
    fields = [
        "quantidade_inicial_formatada",
        "quantidade_disponivel_formatada",
        "data_validade",
        "custo_unitario_formatado",
    ]

    @admin.display(description="Quantidade inicial")
    def quantidade_inicial_formatada(self, obj):
        return quantidade_html(obj.quantidade_inicial, "un") if obj and obj.pk else "-"

    @admin.display(description="Quantidade disponível")
    def quantidade_disponivel_formatada(self, obj):
        return quantidade_html(obj.quantidade_disponivel, "un") if obj and obj.pk else "-"

    @admin.display(description="Custo unitário")
    def custo_unitario_formatado(self, obj):
        return dinheiro_html(obj.custo_unitario) if obj and obj.pk else "-"

class ProdutoFotoInline(StackedInline):
    model = ProdutoFoto
    fields = ["preview", "imagem", "legenda", "principal", "ordem"]
    readonly_fields = ["preview"]

    @admin.display(description="Pré-visualização")
    def preview(self, obj):
        if obj and obj.pk:
            return foto_preview_html(obj.miniatura or obj.imagem, obj.legenda)
        return foto_preview_html(None)

@admin.register(Produto)
class ProdutoAdmin(TextareaAlturaMixin, ModelAdmin):
    change_list_template = "admin/gestao/produto_change_list.html"
    textarea_rows = {"descricao": 3, "modo_preparo": 10}

    # Linhas do "Resumo de custos" que dependem do custo dos componentes — só elas
    # exibem "Preços incompletos" quando há item sem preço de compra (ver _resumo_custo).
    CHAVES_DEPENDENTES_DE_COMPONENTES = {
        "custo_componentes",
        "subtotal_pre_adicionais",
        "total_adicionais",
        "subtotal_pos_adicionais",
        "preco_sugerido",
    }

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        # No "Resumo de custos": preço com R$ e margem com % (e formatação pt-BR),
        # para os campos editáveis combinarem com as colunas de valor à direita.
        widgets = {"preco_venda_manual": PrecoInput, "margem_lucro_percentual": PercentInput}
        if db_field.name in widgets and formfield is not None:
            formfield.widget = widgets[db_field.name](attrs=formfield.widget.attrs)
        return formfield
    list_display = [
        "nome",
        "custo_componentes_formatado",
        "custo_trabalho_formatado",
        "subtotal_pos_adicionais_formatado",
        "margem_lucro_formatada",
        "preco_sugerido_formatado",
        "preco_venda_formatado",
        "ativo",
    ]
    list_filter = [("ativo", BooleanRadioFilter)]
    search_fields = ["nome", "descricao"]
    readonly_fields = [
        "custo_componentes_formatado",
        "custo_trabalho_formatado",
        "subtotal_pre_adicionais_formatado",
        "total_adicionais_formatado",
        "subtotal_pos_adicionais_formatado",
        "preco_sugerido_formatado",
        "preco_venda_formatado",
    ]
    fieldsets = (
        (None, {"fields": ("nome", "descricao", "modo_preparo", "ativo")}),
        (
            "Resumo de custos",
            {
                "classes": ("produto-resumo-custos",),
                "fields": (
                    "custo_componentes_formatado",
                    "custo_trabalho_formatado",
                    "subtotal_pre_adicionais_formatado",
                    "total_adicionais_formatado",
                    "subtotal_pos_adicionais_formatado",
                    "margem_lucro_percentual",
                    "preco_sugerido_formatado",
                    "preco_venda_manual",
                    "preco_venda_formatado",
                )
            },
        ),
    )
    inlines = [
        ProdutoFotoInline,
        ProdutoReceitaInline,
        ProdutoIngredienteInline,
        ProdutoConsumivelInline,
        ProdutoTrabalhoInline,
        ProdutoAdicionalPercentualInline,
    ]

    # Inlines usados quando o produto é um KIT (composição por produtos; sem
    # receitas/ingredientes/consumíveis próprios — o estoque sai dos componentes).
    inlines_kit = [
        ProdutoFotoInline,
        ProdutoKitItemInline,
        ProdutoTrabalhoInline,
        ProdutoAdicionalPercentualInline,
    ]

    class Media:
        css = {"all": ("gestao/css/produto-admin.css",)}
        js = ("gestao/js/admin-live-utils.js", "gestao/js/produto-admin.js")

    def get_queryset(self, request):
        # As fotos alimentam a grade de cartões da lista; prefetch evita N+1.
        return super().get_queryset(request).prefetch_related("fotos")

    def get_inlines(self, request, obj=None):
        # Um kit aberto pela tela de Produtos mostra a composição certa (produtos
        # componentes), igual à tela de Kits.
        if obj is not None and obj.eh_kit:
            return self.inlines_kit
        return super().get_inlines(request, obj)

    def changelist_view(self, request, extra_context=None):
        """Acrescenta ao contexto os dados já prontos de cada cartão de produto.

        A lista de produtos é renderizada como uma **vitrine de cartões** (foto, nome,
        descrição e preço) — ver ``produto_change_list.html``. Aqui montamos, a partir
        da página atual de resultados (``cl.result_list``), os dados que o template
        consome, com o preço já formatado em pt-BR e a URL da miniatura. Vale também
        para a tela de Kits (proxy), que herda este admin.
        """
        response = super().changelist_view(request, extra_context=extra_context)
        cl = getattr(response, "context_data", {}).get("cl") if hasattr(response, "context_data") else None
        if cl is None:
            return response

        url_change = f"admin:{self.opts.app_label}_{self.opts.model_name}_change"
        cartoes = []
        for obj in cl.result_list:
            foto = obj.foto_principal
            thumb = (foto.miniatura or foto.imagem) if foto else None
            cartoes.append({
                "obj": obj,
                "url": reverse(url_change, args=[obj.pk]),
                "thumb_url": thumb.url if thumb else "",
                "preco": formatar_dinheiro(obj.preco_venda),
                "pendente": obj.tem_custo_pendente,
            })
        response.context_data["produto_cards"] = cartoes
        return response

    def get_change_form_alert(self, request, obj=None):
        if obj is not None:
            return None
        return aviso_informativo_html(
            "Como montar um produto",
            "Preencha o nome e salve. Depois, nas listas abaixo, monte a composição — receitas, "
            "ingredientes avulsos, consumíveis (embalagens, etiquetas) e mão de obra — e configure "
            "os adicionais e a margem de lucro em \"Resumo de custos\" para chegar ao preço de venda.",
        )

    def _resumo_custo(self, obj, chave):
        """Renderiza um valor da cadeia de custo/preço do produto.

        O ``<span data-produto-summary="chave">`` é o gancho usado pelo produto-admin.js
        para atualizar o valor em tempo real *dentro do formulário* enquanto o usuário
        edita os componentes. Na lista de produtos não há inlines, então o JS não
        recalcula (ver guarda em produto-admin.js) e o valor do servidor permanece.

        Quando há componente sem preço de compra o cálculo é impossível — exibe
        badge de "Preços incompletos" em vez do valor (que seria incorretamente R$ 0,00).
        O badge vale só para as linhas que de fato dependem dos componentes:
        "Custo trabalho" tem custo/hora próprio (nunca fica pendente) e "Preço de venda"
        com preço manual definido mostra o manual (vale por si).
        """
        pendente = bool(obj and obj.tem_custo_pendente)
        if pendente and (
            chave in self.CHAVES_DEPENDENTES_DE_COMPONENTES
            or (chave == "preco_venda" and obj.preco_venda_manual is None)
        ):
            return format_html(
                '<span data-produto-summary="{}">{}</span>',
                chave,
                badge_html("Preços incompletos", "amber"),
            )
        valor = getattr(obj, chave) if obj else Decimal("0")
        return format_html('<span data-produto-summary="{}">{}</span>', chave, dinheiro_html(valor))

    @admin.display(description="Custo dos itens (receitas, ingredientes, consumíveis)")
    def custo_componentes_formatado(self, obj):
        return self._resumo_custo(obj, "custo_componentes")

    @admin.display(description="Custo trabalho")
    def custo_trabalho_formatado(self, obj):
        return self._resumo_custo(obj, "custo_trabalho")

    @admin.display(description="Custo de produção do produto")
    def subtotal_pre_adicionais_formatado(self, obj):
        return self._resumo_custo(obj, "subtotal_pre_adicionais")

    @admin.display(description="Total adicionais")
    def total_adicionais_formatado(self, obj):
        return self._resumo_custo(obj, "total_adicionais")

    @admin.display(description="Total após adicionais")
    def subtotal_pos_adicionais_formatado(self, obj):
        return self._resumo_custo(obj, "subtotal_pos_adicionais")

    @admin.display(description="Preço sugerido")
    def preco_sugerido_formatado(self, obj):
        return self._resumo_custo(obj, "preco_sugerido")

    @admin.display(description="Preço de venda")
    def preco_venda_formatado(self, obj):
        return self._resumo_custo(obj, "preco_venda")

    @admin.display(description="Margem de lucro (%)", ordering="margem_lucro_percentual")
    def margem_lucro_formatada(self, obj):
        return format_html('<span class="number-cell">{}</span>', formatar_percentual(obj.margem_lucro_percentual))

@admin.register(Kit)
class KitAdmin(ProdutoAdmin):
    """Tela própria para kits (conjuntos de produtos com preço próprio).

    Um kit é um ``Produto`` com ``eh_kit=True`` (proxy ``Kit``): herda toda a
    mecânica do produto — vitrine de cartões, fotos, resumo de custos, badges de
    pendência, venda — trocando a composição por **produtos componentes**.
    """

    fieldsets = (
        (None, {"fields": ("nome", "descricao", "ativo")}),
        (
            "Resumo de custos",
            {
                "classes": ("produto-resumo-custos",),
                "fields": (
                    "custo_componentes_formatado",
                    "custo_trabalho_formatado",
                    "subtotal_pre_adicionais_formatado",
                    "total_adicionais_formatado",
                    "subtotal_pos_adicionais_formatado",
                    "margem_lucro_percentual",
                    "preco_sugerido_formatado",
                    "preco_venda_manual",
                    "preco_venda_formatado",
                )
            },
        ),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).filter(eh_kit=True)

    def get_inlines(self, request, obj=None):
        return self.inlines_kit

    def save_model(self, request, obj, form, change):
        obj.eh_kit = True
        super().save_model(request, obj, form, change)

    def get_change_form_alert(self, request, obj=None):
        if obj is not None:
            return None
        return aviso_informativo_html(
            "Como montar um kit",
            "Preencha o nome e o preço de venda do kit (em \"Resumo de custos\" — pode ser um "
            "preço manual, independente da soma dos produtos). Na lista \"Produtos do kit\", "
            "escolha 2 ou mais produtos e a quantidade de cada um. O kit não tem estoque "
            "próprio: ao vender, o estoque sai de cada produto que o compõe.",
        )

    @admin.display(description="Custo dos itens (produtos do kit)")
    def custo_componentes_formatado(self, obj):
        return self._resumo_custo(obj, "custo_componentes")
