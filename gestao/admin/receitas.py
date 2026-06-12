"""Admin de receitas."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.common import _custo_ou_pendente_html


class ReceitaIngredienteInline(ReceitaInlineBloqueada, ComposicaoInline):
    model = ReceitaIngrediente
    empty_message = "Esta receita não possui ingredientes."
    campo_item = "ingrediente"
    atributo_unidade_item = "unidade"
    exige_quantidade = False  # mostra o custo de toda linha salva (mesmo sem qtd)

class ReceitaReceitaInline(ReceitaInlineBloqueada, ComposicaoInline):
    model = ReceitaReceita
    empty_message = "Esta receita não usa outras receitas como ingrediente."
    fk_name = "receita"
    campo_item = "receita_base"
    atributo_unidade_item = "rendimento_unidade"
    exige_quantidade = False

class ReceitaTrabalhoInline(ReceitaInlineBloqueada, ComposicaoInline):
    model = ReceitaTrabalho
    empty_message = "Esta receita não tem mão de obra registrada."
    campo_item = "profissional"
    campo_quantidade = "horas"
    unidade_fixa = "h"
    com_pendencia = False  # mão de obra tem custo/hora próprio, nunca pendente
    exige_quantidade = False
    rotulo_quantidade_display = "Horas"

@admin.register(Receita)
class ReceitaAdmin(ProtegidoPorHistoricoAdmin, TextareaAlturaMixin, ModelAdmin):
    textarea_rows = {"modo_preparo": 10}
    campos_protegidos = ["rendimento_formatado", "rendimento_quantidade", "rendimento_unidade"]
    campos_editaveis_apos_protecao = {"nome", "modo_preparo"}
    mensagem_bloqueio = (
        "Esta receita já foi usada em produções. Por enquanto só dá pra mudar o nome "
        "e o modo de preparo — para mudar quanto ela rende, os ingredientes, outras "
        "receitas usadas, a mão de obra ou os custos, use o botão \"Criar nova receita "
        "a partir desta\", no topo da página."
    )

    def esta_protegido(self, obj):
        return receita_tem_uso_historico(obj)

    class Media:
        css = {"all": ("gestao/css/receita-admin-live.css",)}
        js = ("gestao/js/admin-live-utils.js", "gestao/js/linhas-live.js", "gestao/js/receita-admin-live.js")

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

    # Prefetch da composição usada pelas colunas de custo/pendência da lista (custo por
    # ingredientes/receitas/trabalho e total), evitando N+1 por linha.
    PREFETCH_COMPOSICAO = [
        "ingredientes__ingrediente",
        "trabalhos__profissional",
        "receitas_base__receita_base__ingredientes__ingrediente",
        "receitas_base__receita_base__trabalhos__profissional",
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related(*self.PREFETCH_COMPOSICAO)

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
