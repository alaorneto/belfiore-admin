"""Admin de receitas."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.common import _custo_ou_pendente_html


class ReceitaIngredienteInline(ReceitaInlineBloqueada, TabularInline):
    model = ReceitaIngrediente
    empty_message = "Esta receita não possui ingredientes."
    autocomplete_fields = ["ingrediente"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["ingrediente", "quantidade", "unidade_automatica", "custo_formatado"]
    # Quando a receita está bloqueada (somente leitura), mostra "275 g" numa coluna só.
    display_fields = ["ingrediente", "quantidade_com_unidade", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        if obj and obj.ingrediente_id:
            return sigla_unidade(obj.ingrediente.unidade)
        return "-"

    @admin.display(description="Quantidade")
    def quantidade_com_unidade(self, obj):
        if obj and obj.ingrediente_id:
            return quantidade_html(obj.quantidade, obj.ingrediente.unidade)
        return "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        if obj and obj.pk:
            return _custo_ou_pendente_html(obj.custo, obj.tem_custo_pendente)
        return "-"

class ReceitaReceitaInline(ReceitaInlineBloqueada, TabularInline):
    model = ReceitaReceita
    empty_message = "Esta receita não usa outras receitas como ingrediente."
    fk_name = "receita"
    autocomplete_fields = ["receita_base"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["receita_base", "quantidade", "unidade_automatica", "custo_formatado"]
    display_fields = ["receita_base", "quantidade_com_unidade", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        if obj and obj.receita_base_id:
            return sigla_unidade(obj.receita_base.rendimento_unidade)
        return "-"

    @admin.display(description="Quantidade")
    def quantidade_com_unidade(self, obj):
        if obj and obj.receita_base_id:
            return quantidade_html(obj.quantidade, obj.receita_base.rendimento_unidade)
        return "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        if obj and obj.pk:
            return _custo_ou_pendente_html(obj.custo, obj.tem_custo_pendente)
        return "-"

class ReceitaTrabalhoInline(ReceitaInlineBloqueada, TabularInline):
    model = ReceitaTrabalho
    empty_message = "Esta receita não tem mão de obra registrada."
    autocomplete_fields = ["profissional"]
    readonly_fields = ["unidade_automatica", "custo_formatado"]
    fields = ["profissional", "horas", "unidade_automatica", "custo_formatado"]
    display_fields = ["profissional", "horas_formatada", "custo_formatado"]

    @admin.display(description="Unidade")
    def unidade_automatica(self, obj):
        return "h" if obj and obj.profissional_id else "-"

    @admin.display(description="Horas")
    def horas_formatada(self, obj):
        return quantidade_html(obj.horas, "h") if obj and obj.pk else "-"

    @admin.display(description="Custo")
    def custo_formatado(self, obj):
        return dinheiro_html(obj.custo) if obj and obj.pk else "-"

@admin.register(Receita)
class ReceitaAdmin(TextareaAlturaMixin, ModelAdmin):
    textarea_rows = {"modo_preparo": 10}

    class Media:
        css = {"all": ("gestao/css/receita-admin-live.css",)}
        js = ("gestao/js/admin-live-utils.js", "gestao/js/receita-admin-live.js")

    list_display = [
        "nome",
        "rendimento_formatado",
        "custo_ingredientes_formatado",
        "custo_receitas_formatado",
        "custo_trabalho_formatado",
        "custo_total_formatado",
    ]
    search_fields = ["nome"]
    fields = [
        "nome",
        ("rendimento_quantidade", "rendimento_unidade"),
        "modo_preparo",
    ]
    inlines = [ReceitaIngredienteInline, ReceitaReceitaInline, ReceitaTrabalhoInline]

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:object_id>/copiar/",
                self.admin_site.admin_view(self.copiar_receita_view),
                name="gestao_receita_copiar",
            ),
        ]
        return custom_urls + urls

    def get_fields(self, request, obj=None):
        if receita_tem_uso_historico(obj):
            # Receita bloqueada: o rendimento vira uma linha só e legível ("450 g"),
            # em vez de dois campos readonly crus ("450,000" + "Gramas").
            return ["nome", "rendimento_formatado", "modo_preparo"]
        return super().get_fields(request, obj)

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if receita_tem_uso_historico(obj):
            for field in ["rendimento_formatado", "rendimento_quantidade", "rendimento_unidade"]:
                if field not in readonly_fields:
                    readonly_fields.append(field)
        return readonly_fields

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj)

    def save_model(self, request, obj, form, change):
        if change and receita_tem_uso_historico(obj):
            campos_permitidos = {"nome", "modo_preparo"}
            campos_bloqueados = set(form.changed_data) - campos_permitidos
            if campos_bloqueados:
                messages.error(
                    request,
                    "Esta receita já foi usada em produções. Por enquanto só dá pra mudar o nome "
                    "e o modo de preparo — para mudar quanto ela rende, os ingredientes, outras "
                    "receitas usadas, a mão de obra ou os custos, use o botão \"Criar nova receita "
                    "a partir desta\", no topo da página.",
                )
                return
        super().save_model(request, obj, form, change)

    def get_change_form_alert(self, request, obj=None):
        if obj is None:
            return aviso_informativo_html(
                "Como montar uma receita",
                "Preencha o nome e quanto ela rende de uma vez (ex.: 1000 g de massa). Depois, nas "
                "listas abaixo, monte a composição: ingredientes, outras receitas usadas como "
                "ingrediente e mão de obra. Se algum item ainda não existir no sistema, clique no "
                "\"+\" ao lado do campo para cadastrá-lo na hora.",
            )
        if not receita_tem_uso_historico(obj):
            return None
        url = reverse("admin:gestao_receita_copiar", args=[obj.pk])
        return aviso_informativo_html(
            "Esta receita já foi usada em produções e está protegida.",
            "Você ainda pode alterar nome e modo de preparo. Para mudar quanto ela rende, "
            "ingredientes, outras receitas usadas, mão de obra ou custos, crie uma nova versão "
            "a partir dela.",
            "Criar nova receita a partir desta",
            url,
        )

    def copiar_receita_view(self, request, object_id):
        receita = get_object_or_404(Receita, pk=object_id)
        copia = Receita.objects.create(
            nome=f"Cópia de {receita.nome}",
            rendimento_quantidade=receita.rendimento_quantidade,
            rendimento_unidade=receita.rendimento_unidade,
            modo_preparo=receita.modo_preparo,
        )
        for item in receita.ingredientes.all():
            ReceitaIngrediente.objects.create(
                receita=copia,
                ingrediente=item.ingrediente,
                quantidade=item.quantidade,
                unidade=item.unidade,
            )
        for item in receita.receitas_base.all():
            ReceitaReceita.objects.create(
                receita=copia,
                receita_base=item.receita_base,
                quantidade=item.quantidade,
                unidade=item.unidade,
            )
        for item in receita.trabalhos.all():
            ReceitaTrabalho.objects.create(
                receita=copia,
                profissional=item.profissional,
                horas=item.horas,
            )
        messages.success(request, "Uma nova receita foi criada a partir da versão bloqueada.")
        return HttpResponseRedirect(reverse("admin:gestao_receita_change", args=[copia.pk]))

    @admin.display(description="Custo ingredientes")
    def custo_ingredientes_formatado(self, obj):
        # Pendência por grupo: um ingrediente sem preço deixaria o total parcial
        # (enganoso) — mostra o selo em vez do valor incompleto.
        pendente = any(ri.tem_custo_pendente for ri in obj.ingredientes.all())
        return _custo_ou_pendente_html(obj.custo_ingredientes, pendente)

    @admin.display(description="Custo receitas")
    def custo_receitas_formatado(self, obj):
        pendente = any(rr.tem_custo_pendente for rr in obj.receitas_base.all())
        return _custo_ou_pendente_html(obj.custo_receitas, pendente)

    @admin.display(description="Custo trabalho")
    def custo_trabalho_formatado(self, obj):
        return dinheiro_html(obj.custo_trabalho)

    @admin.display(description="Custo total")
    def custo_total_formatado(self, obj):
        return _custo_ou_pendente_html(obj.custo_total, obj.tem_custo_pendente)

    @admin.display(description="Rendimento", ordering="rendimento_quantidade")
    def rendimento_formatado(self, obj):
        return quantidade_html(obj.rendimento_quantidade, obj.rendimento_unidade)

    @admin.display(description="Custo por unidade de rendimento")
    def custo_unitario_formatado(self, obj):
        return dinheiro_html(obj.custo_por_unidade_rendimento)
