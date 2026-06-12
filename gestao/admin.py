"""Configuração do Django Admin (tema Unfold) para a gestão da Belfiore.

Além do CRUD, concentra as regras de *apresentação* e de *proteção do histórico*:

* Registros que já movimentaram estoque/custo (ver os ``*_tem_uso_historico``) têm
  campos tornados somente-leitura e exclusão bloqueada com mensagem amigável.
* Diversas colunas são formatadas em HTML (dinheiro, quantidade com unidade) e
  algumas embutem ganchos ``data-*`` usados pelos scripts de cálculo ao vivo nos
  formulários de receita, produto e venda.

A lógica de negócio em si vive em ``models.py`` e ``services/``; aqui ficam só a
orquestração do admin e a formatação.
"""

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django import forms
from django.contrib import admin
from django.contrib.admin.actions import delete_selected
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.deletion import ProtectedError
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import formats, timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.utils.http import unquote
from unfold.admin import ModelAdmin as UnfoldModelAdmin
from unfold.admin import StackedInline as UnfoldStackedInline
from unfold.admin import TabularInline as UnfoldTabularInline
from .unfold_filters import (
    AutocompleteSelectFilter,
    BooleanRadioFilter,
    ChoicesDropdownFilter,
    RangeDateFilter,
    RangeDateTimeFilter,
    RelatedDropdownFilter,
)
from unfold.decorators import action
from unfold.enums import ActionVariant
from unfold.widgets import UnfoldAdminSelect2Widget, UnfoldAdminTextInputWidget

from .services.dashboard import adicionar_meses, dashboard_context, intervalo_mes, primeiro_dia_mes
from .services.estoque import detalhe_estoque, grupos_estoque
from .services.relatorios import distribuicao_receita_por_componente, distribuicao_receita_table
from .utils.formatacao import (
    dinheiro_html,
    formatar_codigo_lote,
    formatar_cpf,
    formatar_data_br,
    formatar_dinheiro,
    formatar_lote,
    formatar_percentual,
    formatar_quantidade,
    formatar_telefone,
    badge_html,
    numero_html,
    preco_por_unidade_html,
    quantidade_html,
    sigla_unidade,
)
from .models import (
    CategoriaConsumivel,
    CategoriaIngrediente,
    Cliente,
    Compra,
    CompraItem,
    Consumivel,
    ApresentacaoConsumivel,
    ApresentacaoIngrediente,
    Fornecedor,
    Ingrediente,
    LoteConsumivel,
    LoteIngrediente,
    LoteProduto,
    LoteReceita,
    PerdaEstoque,
    Kit,
    Produto,
    ProdutoAdicionalPercentual,
    ProdutoConsumivel,
    ProdutoFoto,
    ProdutoKitItem,
    ProdutoIngrediente,
    ProdutoReceita,
    ProdutoTrabalho,
    ProducaoConsumoConsumivel,
    ProducaoConsumoIngrediente,
    ProducaoConsumoReceita,
    ProducaoProduto,
    ProducaoReceita,
    ProducaoReceitaConsumoIngrediente,
    ProducaoReceitaConsumoReceita,
    Profissional,
    Receita,
    ReceitaIngrediente,
    ReceitaReceita,
    ReceitaTrabalho,
    ReservaVendaProduto,
    StatusVenda,
    TipoAdicionalProduto,
    Venda,
    VendaItem,
)


admin.site.site_header = "Belfiore - massas artesanais"
admin.site.site_title = "Administração Belfiore"
admin.site.index_title = "Belfiore - massas artesanais"


# Variantes de cor dos selos de status (ver .belf-badge--* em admin-theme.css).
STATUS_VENDA_VARIANTE = {
    StatusVenda.RECEBIDO: "blue",
    StatusVenda.PRONTA_ENTREGA: "amber",
    StatusVenda.ENTREGUE: "green",
    StatusVenda.CANCELADA: "red",
}


def dashboard_view(request):
    context = {
        **admin.site.each_context(request),
        "title": "Painel",
        "dashboard": dashboard_context(),
    }
    return TemplateResponse(request, "admin/gestao/dashboard.html", context)


def mes_referencia_do_parametro(valor, padrao):
    """Converte ``?mes=AAAA-MM`` no primeiro dia daquele mês; usa ``padrao`` se ausente/inválido."""
    if valor:
        try:
            ano, mes = (int(parte) for parte in valor.split("-", 1))
            return date(ano, mes, 1)
        except (TypeError, ValueError):
            pass
    return primeiro_dia_mes(padrao)


def relatorio_distribuicao_receita_view(request):
    hoje = timezone.localdate()
    referencia = mes_referencia_do_parametro(request.GET.get("mes"), hoje)
    inicio, fim = intervalo_mes(referencia)
    relatorio = distribuicao_receita_por_componente(inicio, fim)

    mes_seguinte = adicionar_meses(inicio, 1)
    context = {
        **admin.site.each_context(request),
        "title": "Distribuição da receita",
        "relatorio": relatorio,
        "tabela": distribuicao_receita_table(relatorio),
        "periodo": formats.date_format(inicio, "F \\d\\e Y"),
        "mes_atual": inicio.strftime("%Y-%m"),
        "mes_anterior": adicionar_meses(inicio, -1).strftime("%Y-%m"),
        "mes_seguinte": mes_seguinte.strftime("%Y-%m"),
        "permite_avancar": mes_seguinte <= primeiro_dia_mes(hoje),
    }
    return TemplateResponse(request, "admin/gestao/relatorio_distribuicao_receita.html", context)


def _custo_ou_pendente_html(custo, pendente):
    """HTML do custo, ou badge 'Sem preço de compra' quando o item nunca foi comprado."""
    if pendente:
        return badge_html("Sem preço de compra", "amber")
    return dinheiro_html(custo)


def foto_preview_html(field_file, alt=""):
    """Miniatura ``<img>`` de um campo de imagem, ou um espaço "Sem imagem"."""
    if not field_file:
        return mark_safe('<span class="belf-foto-preview belf-foto-preview--vazia">Sem imagem</span>')
    return format_html('<img src="{}" alt="{}" class="belf-foto-preview">', field_file.url, alt)


def unidade_lote(lote):
    """Unidade de exibição de um lote conforme o tipo do item que ele guarda."""
    if getattr(lote, "ingrediente_id", None):
        return lote.ingrediente.unidade
    if getattr(lote, "consumivel_id", None):
        return lote.consumivel.unidade
    if getattr(lote, "receita_id", None):
        return lote.receita.rendimento_unidade
    if getattr(lote, "produto_id", None):
        return "un"
    return None


def tipo_lote(lote):
    if getattr(lote, "ingrediente_id", None):
        return "ingrediente"
    if getattr(lote, "consumivel_id", None):
        return "consumivel"
    if getattr(lote, "receita_id", None):
        return "receita"
    if getattr(lote, "produto_id", None):
        return "produto"
    return ""


def estoque_lote_formatado(lote):
    if not lote:
        return "-"
    return formatar_quantidade(lote.quantidade_disponivel, unidade_lote(lote))


def decimal_parametro(valor):
    """Converte um parâmetro textual em pt-BR (ex.: "1.234,56") para ``Decimal``."""
    if valor in (None, ""):
        return Decimal("0")
    texto = str(valor).strip().replace(".", "").replace(",", ".")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return Decimal("0")


class LocalizedAdminFieldsMixin:
    formfield_overrides = {
        models.DecimalField: {"localize": True},
        models.DateField: {"localize": True},
    }

    def traduzir_opcoes_vazias(self, formfield):
        if getattr(formfield, "empty_label", None) == "Select value":
            formfield.empty_label = "Selecione"

        if hasattr(formfield, "choices") and not hasattr(formfield.choices, "field"):
            choices = list(formfield.choices)
            if choices:
                formfield.choices = [
                    (value, "Selecione" if str(label) == "Select value" else label)
                    for value, label in choices
                ]

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        if isinstance(db_field, models.DecimalField):
            attrs = {key: value for key, value in formfield.widget.attrs.items() if key not in {"class", "step"}}
            formfield.widget = DecimalInput(attrs=attrs)
            formfield.localize = True
            formfield.widget.is_localized = True
        elif isinstance(db_field, models.DateField):
            formfield.localize = True
            formfield.widget.is_localized = True
        self.traduzir_opcoes_vazias(formfield)
        return formfield


class TextareaAlturaMixin:
    """Ajusta a altura (``rows``) de campos de texto por nome, via ``textarea_rows``.

    Ex.: ``textarea_rows = {"descricao": 3, "modo_preparo": 10}`` deixa a descrição
    baixa e o modo de preparo alto, sem mexer no modelo.
    """

    textarea_rows = {}

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        formfield = super().formfield_for_dbfield(db_field, request, **kwargs)
        rows = self.textarea_rows.get(db_field.name)
        if rows and formfield is not None and hasattr(formfield.widget, "attrs"):
            formfield.widget.attrs["rows"] = rows
        return formfield


class ModelAdmin(LocalizedAdminFieldsMixin, UnfoldModelAdmin):
    """Admin base do projeto: localização pt-BR e exclusão protegida com aviso amigável.

    Em vez de mostrar o erro cru de integridade, intercepta exclusões bloqueadas
    (objetos protegidos por FK ``PROTECT`` ou histórico) e exibe uma mensagem
    explicando por que o registro não pode ser removido, preservando o histórico.
    """

    delete_confirmation_template = "admin/gestao/delete_confirmation.html"
    delete_selected_confirmation_template = "admin/gestao/delete_selected_confirmation.html"
    change_form_before_template = "admin/gestao/includes/change_form_alert.html"
    list_filter_submit = True

    def get_list_filter(self, request):
        filtros = super().get_list_filter(request)
        if filtros:
            return filtros
        if any(field.name == "criado_em" for field in self.model._meta.fields):
            return [("criado_em", RangeDateTimeFilter)]
        return filtros

    def get_change_form_alert(self, request, obj=None):
        return None

    def render_change_form(self, request, context, add=False, change=False, form_url="", obj=None):
        context["belfiore_admin_alert"] = self.get_change_form_alert(request, obj)
        return super().render_change_form(request, context, add=add, change=change, form_url=form_url, obj=obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            description = actions["delete_selected"][2]
            actions["delete_selected"] = (type(self).delete_selected_com_aviso, "delete_selected", description)
        return actions

    def mensagem_exclusao_bloqueada(self, objeto=None, quantidade=None):
        alvo = f'"{objeto}"' if objeto is not None else "os registros selecionados"
        sufixo = ""
        if quantidade:
            sufixo = f" Foram encontrados {quantidade} vínculo(s) que impedem a remoção."
        return (
            f"Não foi possível excluir {alvo}, porque já foi utilizado ou está associado a outros registros. "
            f"Para preservar o histórico de estoque, custos, compras, produções e vendas, essa operação não pode ser feita.{sufixo}"
        )

    def avisar_exclusao_bloqueada(self, request, objeto=None, quantidade=None):
        self.message_user(
            request,
            self.mensagem_exclusao_bloqueada(objeto=objeto, quantidade=quantidade),
            level=messages.ERROR,
            extra_tags="belfiore-delete-blocked",
        )

    def url_retorno_exclusao_bloqueada(self, request, obj=None):
        referer = request.META.get("HTTP_REFERER")
        if referer and "/delete/" not in referer:
            return referer
        if obj and obj.pk:
            return reverse(f"admin:{self.opts.app_label}_{self.opts.model_name}_change", args=[obj.pk])
        return reverse(f"admin:{self.opts.app_label}_{self.opts.model_name}_changelist")

    def delete_view(self, request, object_id, extra_context=None):
        obj = self.get_object(request, unquote(object_id))
        if obj is not None:
            _, _, perms_needed, protected = self.get_deleted_objects([obj], request)
            if perms_needed or protected:
                self.avisar_exclusao_bloqueada(request, objeto=obj, quantidade=len(protected) + len(perms_needed))
                return HttpResponseRedirect(self.url_retorno_exclusao_bloqueada(request, obj))
        try:
            return super().delete_view(request, object_id, extra_context=extra_context)
        except ProtectedError:
            self.avisar_exclusao_bloqueada(request, objeto=obj)
            return HttpResponseRedirect(self.url_retorno_exclusao_bloqueada(request, obj))

    def delete_selected_com_aviso(self, request, queryset):
        _, _, perms_needed, protected = self.get_deleted_objects(queryset, request)
        if perms_needed or protected:
            self.avisar_exclusao_bloqueada(request, quantidade=len(protected) + len(perms_needed))
            return HttpResponseRedirect(request.get_full_path())
        try:
            return delete_selected(self, request, queryset)
        except ProtectedError:
            self.avisar_exclusao_bloqueada(request)
            return HttpResponseRedirect(request.get_full_path())

    delete_selected_com_aviso.allowed_permissions = ("delete",)
    delete_selected_com_aviso.short_description = "Remover selecionados"


class TabularInline(LocalizedAdminFieldsMixin, UnfoldTabularInline):
    extra = 0


class StackedInline(LocalizedAdminFieldsMixin, UnfoldStackedInline):
    extra = 0


def receita_tem_uso_historico(receita):
    return bool(receita and receita.tem_uso_historico())


def compra_tem_uso_historico(compra):
    if not compra or not compra.pk:
        return False
    for item in compra.itens.all():
        lote = getattr(item, "lote_ingrediente", None) or getattr(item, "lote_consumivel", None)
        if lote and (lote.quantidade_disponivel != lote.quantidade_inicial or lote.perdas.exists()):
            return True
    return False


def venda_tem_uso_historico(venda):
    return bool(venda and venda.pk and (venda.estoque_reservado or venda.status == StatusVenda.CANCELADA))


def aviso_informativo_html(titulo, texto, link_texto=None, link_url=None):
    """Caixa de aviso informativo (azul) usando o componente central ``.belf-notice``."""
    link = ""
    if link_texto and link_url:
        link = format_html('<a class="belf-notice__link" href="{}">{}</a>', link_url, link_texto)
    return format_html(
        '<div class="belf-notice">'
        '<span class="belf-notice__icon material-symbols-outlined md-18">info</span>'
        '<div><p class="belf-notice__title">{}</p><p class="belf-notice__text">{}</p>{}</div>'
        "</div>",
        titulo,
        texto,
        link,
    )


class InlineBloqueiaSePaiUsado:
    """Mixin de inline que desabilita adicionar/alterar/excluir quando o pai está protegido.

    Subclasses definem ``pai_bloqueado(obj)`` (ex.: receita/produto/compra/venda com
    uso histórico) para congelar os componentes daquele registro.

    Opcionalmente, ``display_fields`` define um conjunto de colunas **somente leitura** usado
    quando o pai está bloqueado — útil para trocar campos de edição (input de quantidade +
    coluna de unidade) por uma exibição tabular consolidada (ex.: "275 g" numa só coluna).
    """

    display_fields = None

    def pai_bloqueado(self, obj):
        return False

    def get_fields(self, request, obj=None):
        if self.display_fields and self.pai_bloqueado(obj):
            return self.display_fields
        return super().get_fields(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if self.display_fields and self.pai_bloqueado(obj):
            return self.display_fields
        return super().get_readonly_fields(request, obj)

    def has_add_permission(self, request, obj=None):
        return False if self.pai_bloqueado(obj) else super().has_add_permission(request, obj)

    def has_change_permission(self, request, obj=None):
        return False if self.pai_bloqueado(obj) else super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False if self.pai_bloqueado(obj) else super().has_delete_permission(request, obj)


class ReceitaInlineBloqueada(InlineBloqueiaSePaiUsado):
    def pai_bloqueado(self, obj):
        return receita_tem_uso_historico(obj)


class CompraInlineBloqueada(InlineBloqueiaSePaiUsado):
    def pai_bloqueado(self, obj):
        return compra_tem_uso_historico(obj)


class VendaInlineBloqueada(InlineBloqueiaSePaiUsado):
    def pai_bloqueado(self, obj):
        return venda_tem_uso_historico(obj)


class MoneyInput(UnfoldAdminTextInputWidget):
    template_name = "gestao/widgets/money_input.html"


class DecimalInput(UnfoldAdminTextInputWidget):
    input_type = "text"

    def format_value(self, value):
        if isinstance(value, Decimal):
            value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            return formats.number_format(value, decimal_pos=2, force_grouping=True)
        return super().format_value(value)


class PrecoInput(DecimalInput):
    """Campo de preço com prefixo R$ e formatação pt-BR (ex.: resumo do produto)."""

    template_name = "gestao/widgets/money_input.html"


class PercentInput(DecimalInput):
    """Campo de percentual com sufixo % e formatação pt-BR (ex.: margem de lucro)."""

    template_name = "gestao/widgets/percent_input.html"


class ClienteAdminForm(forms.ModelForm):
    class Meta:
        model = Cliente
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "cpf" in self.fields:
            self.fields["cpf"].label = "CPF"
        if self.instance and self.instance.pk and not self.is_bound:
            if "telefone" in self.fields:
                self.initial["telefone"] = formatar_telefone(self.instance.telefone)
            if "cpf" in self.fields:
                self.initial["cpf"] = formatar_cpf(self.instance.cpf)

    def clean_cpf(self):
        cpf = self.cleaned_data.get("cpf")
        return cpf.upper() if cpf else cpf


class FornecedorAdminForm(forms.ModelForm):
    class Meta:
        model = Fornecedor
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk and not self.is_bound and "telefone" in self.fields:
            self.initial["telefone"] = formatar_telefone(self.instance.telefone)


class PerdaEstoqueAdminForm(forms.ModelForm):
    TIPO_INGREDIENTE = "ingrediente"
    TIPO_CONSUMIVEL = "consumivel"
    TIPO_RECEITA = "receita"
    TIPO_PRODUTO = "produto"

    LOTE_POR_TIPO = {
        TIPO_INGREDIENTE: "lote_ingrediente",
        TIPO_CONSUMIVEL: "lote_consumivel",
        TIPO_RECEITA: "lote_receita",
        TIPO_PRODUTO: "lote_produto",
    }

    tipo_item = forms.ChoiceField(
        label="Tipo do item",
        choices=[
            ("", "Selecione o tipo do item"),
            (TIPO_INGREDIENTE, "Ingrediente"),
            (TIPO_CONSUMIVEL, "Consumível"),
            (TIPO_RECEITA, "Receita"),
            (TIPO_PRODUTO, "Produto"),
        ],
        required=False,
        widget=UnfoldAdminSelect2Widget(attrs={"data-perda-tipo": "true", "data-minimum-results-for-search": "Infinity"}),
    )
    estoque_atual = forms.CharField(
        label="Quantidade atual em estoque",
        required=False,
        disabled=True,
        widget=UnfoldAdminTextInputWidget(attrs={"data-perda-estoque-atual": "true"}),
    )

    class Meta:
        model = PerdaEstoque
        fields = "__all__"

    class Media:
        js = (
            "admin/js/vendor/jquery/jquery.js",
            "admin/js/vendor/select2/select2.full.js",
            "admin/js/jquery.init.js",
            "unfold/js/select2.init.js",
            "gestao/js/perda-estoque-admin.js",
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for tipo, field_name in self.LOTE_POR_TIPO.items():
            self.fields[field_name].label = "Lote"
            self.fields[field_name].required = False
            self.fields[field_name].widget.attrs["data-perda-lote-field"] = tipo

        tipo_inicial = self.data.get("tipo_item") if self.is_bound else tipo_lote(self.instance.lote)
        self.fields["tipo_item"].initial = tipo_inicial
        self.fields["estoque_atual"].initial = estoque_lote_formatado(self.instance.lote)

    def clean(self):
        cleaned_data = super().clean()
        tipo_item = cleaned_data.get("tipo_item")
        field_name = self.LOTE_POR_TIPO.get(tipo_item)

        if not field_name:
            self.add_error("tipo_item", "Selecione o tipo do item.")
            return cleaned_data

        lote_selecionado = cleaned_data.get(field_name)
        for other_field in self.LOTE_POR_TIPO.values():
            if other_field != field_name:
                cleaned_data[other_field] = None

        if not lote_selecionado:
            self.add_error(field_name, "Selecione o lote.")

        return cleaned_data


class ApresentacaoSelect(UnfoldAdminSelect2Widget):
    def __init__(self, *args, apresentacoes=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.apresentacoes = apresentacoes or {}

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex=subindex, attrs=attrs)
        if value:
            apresentacao = self.apresentacoes.get(str(value))
            if apresentacao:
                option["attrs"]["data-estoque-quantidade"] = format(apresentacao["quantidade"], "f")
                option["attrs"]["data-estoque-unidade"] = apresentacao["unidade"]
        return option


class CompraItemAdminForm(forms.ModelForm):
    TIPO_INGREDIENTE = "ingrediente"
    TIPO_CONSUMIVEL = "consumivel"

    tipo_item = forms.ChoiceField(
        label="Tipo do item",
        choices=[
            ("", "Selecione o tipo do item"),
            (TIPO_INGREDIENTE, "Ingrediente"),
            (TIPO_CONSUMIVEL, "Consumível"),
        ],
        required=False,
        widget=UnfoldAdminSelect2Widget(
            attrs={"data-minimum-results-for-search": "Infinity"},
        ),
    )

    class Meta:
        model = CompraItem
        fields = "__all__"
        widgets = {
            "preco_unitario": MoneyInput(),
        }

    class Media:
        css = {"all": ("gestao/css/compra-item-admin.css",)}
        js = (
            "admin/js/vendor/jquery/jquery.js",
            "admin/js/vendor/select2/select2.full.js",
            "admin/js/jquery.init.js",
            "unfold/js/select2.init.js",
            "gestao/js/compra-item-admin.js",
        )

    def aplicar_widget_apresentacao(self, field_name, apresentacoes):
        field = self.fields[field_name]
        attrs = {}
        if hasattr(field.widget, "widget"):
            attrs.update(field.widget.widget.attrs)
        else:
            attrs.update(field.widget.attrs)

        widget = ApresentacaoSelect(apresentacoes=apresentacoes)
        widget.attrs.update(attrs)
        widget.attrs["data-theme"] = "admin-autocomplete"
        widget.attrs["class"] = " ".join(
            [
                "unfold-admin-autocomplete",
                *(class_name for class_name in widget.attrs.get("class", "").split() if class_name != "unfold-admin-autocomplete"),
            ]
        )
        widget.choices = field.choices

        if hasattr(field.widget, "widget"):
            field.widget.widget = widget
        else:
            field.widget = widget

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "ingrediente_apresentacao" in self.fields:
            self.fields["ingrediente_apresentacao"].label = "Item"
            self.fields["ingrediente_apresentacao"].queryset = (
                ApresentacaoIngrediente.objects.filter(ativo=True).select_related("ingrediente")
            )
        if "consumivel_apresentacao" in self.fields:
            self.fields["consumivel_apresentacao"].label = "Item"
            self.fields["consumivel_apresentacao"].queryset = (
                ApresentacaoConsumivel.objects.filter(ativo=True).select_related("consumivel")
            )
        if "quantidade" in self.fields:
            self.fields["quantidade"].label = "Quantidade"
        if "preco_unitario" in self.fields:
            self.fields["preco_unitario"].label = "Preço unitário"
        for field_name in ["quantidade", "preco_unitario"]:
            if field_name in self.fields:
                self.fields[field_name].localize = True
                self.fields[field_name].widget.is_localized = True
        if "ingrediente_apresentacao" in self.fields:
            self.aplicar_widget_apresentacao(
                "ingrediente_apresentacao",
                {
                    str(apresentacao.pk): {
                        "quantidade": apresentacao.quantidade_estoque_para_compra(1),
                        "unidade": apresentacao.ingrediente.unidade,
                    }
                    for apresentacao in self.fields["ingrediente_apresentacao"].queryset
                },
            )

        if "consumivel_apresentacao" in self.fields:
            self.aplicar_widget_apresentacao(
                "consumivel_apresentacao",
                {
                    str(apresentacao.pk): {
                        "quantidade": apresentacao.quantidade_estoque_para_compra(1),
                        "unidade": apresentacao.consumivel.unidade,
                    }
                    for apresentacao in self.fields["consumivel_apresentacao"].queryset
                },
            )
        if self.instance and self.instance.pk and "tipo_item" in self.fields:
            if self.instance.ingrediente_apresentacao_id:
                self.fields["tipo_item"].initial = self.TIPO_INGREDIENTE
            elif self.instance.consumivel_apresentacao_id:
                self.fields["tipo_item"].initial = self.TIPO_CONSUMIVEL

    def clean(self):
        cleaned_data = super().clean()
        tipo_item = cleaned_data.get("tipo_item")
        ingrediente_apresentacao = cleaned_data.get("ingrediente_apresentacao")
        consumivel_apresentacao = cleaned_data.get("consumivel_apresentacao")

        campos_relevantes = {
            "tipo_item",
            "ingrediente_apresentacao",
            "consumivel_apresentacao",
            "quantidade",
            "preco_unitario",
            "data_validade",
        }
        if not self.instance.pk and not any(campo in self.changed_data for campo in campos_relevantes):
            return cleaned_data

        if tipo_item == self.TIPO_INGREDIENTE:
            cleaned_data["consumivel_apresentacao"] = None
            if not ingrediente_apresentacao:
                self.add_error("ingrediente_apresentacao", "Selecione a apresentação do ingrediente.")
        elif tipo_item == self.TIPO_CONSUMIVEL:
            cleaned_data["ingrediente_apresentacao"] = None
            if not consumivel_apresentacao:
                self.add_error("consumivel_apresentacao", "Selecione a apresentação do consumível.")
        elif ingrediente_apresentacao and not consumivel_apresentacao:
            cleaned_data["tipo_item"] = self.TIPO_INGREDIENTE
        elif consumivel_apresentacao and not ingrediente_apresentacao:
            cleaned_data["tipo_item"] = self.TIPO_CONSUMIVEL
        else:
            self.add_error("tipo_item", "Selecione se o item é ingrediente ou consumível.")

        return cleaned_data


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
    list_display = ["nome", "categoria", "apresentacoes_formatadas", "preco_atual_formatado", "ultima_compra_formatada"]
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


@admin.register(Profissional)
class ProfissionalAdmin(ModelAdmin):
    list_display = ["nome", "custo_hora_formatado", "ativo"]
    list_filter = [("ativo", BooleanRadioFilter)]
    search_fields = ["nome"]

    @admin.display(description="Custo hora", ordering="custo_hora")
    def custo_hora_formatado(self, obj):
        return dinheiro_html(obj.custo_hora)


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


def painel_estoque_view(request):
    context = {
        **admin.site.each_context(request),
        "title": "Painel de estoque",
        "grupos": grupos_estoque(),
    }
    return TemplateResponse(request, "admin/gestao/estoque_painel.html", context)


# Tipos suportados pelo preview de custo ao vivo das linhas de receita/produto/kit.
# Cada tipo declara: modelo, unidade de exibição, cálculo do custo p/ uma quantidade
# e se está pendente de preço de compra. Adicionar um tipo = só mais uma entrada aqui
# (mesmo padrão do TIPOS_ESTOQUE em services/estoque.py).
TIPOS_PREVIEW = {
    "ingrediente": {
        "modelo": Ingrediente,
        "unidade": lambda item: sigla_unidade(item.unidade),
        "custo": lambda item, qtd: item.custo_para_quantidade(qtd),
        "pendente": lambda item: item.tem_custo_pendente,
    },
    "consumivel": {
        "modelo": Consumivel,
        "unidade": lambda item: sigla_unidade(item.unidade),
        "custo": lambda item, qtd: item.custo_para_quantidade(qtd),
        "pendente": lambda item: item.tem_custo_pendente,
    },
    "receita": {
        "modelo": Receita,
        "unidade": lambda item: sigla_unidade(item.rendimento_unidade),
        "custo": lambda item, qtd: item.custo_para_quantidade(qtd),
        "pendente": lambda item: item.tem_custo_pendente,
    },
    "profissional": {
        "modelo": Profissional,
        "unidade": lambda item: "h",
        "custo": lambda item, qtd: item.custo_hora * qtd,
        "pendente": lambda item: False,
    },
    # "Produtos do kit": o custo do componente é o custo de produção completo do
    # produto (itens + mão de obra + adicionais) × quantidade.
    "produto": {
        "modelo": Produto,
        "unidade": lambda item: "un",
        "custo": lambda item, qtd: item.subtotal_pos_adicionais * qtd,
        "pendente": lambda item: item.tem_custo_pendente,
    },
}


def unidade_automatica_view(request, tipo, pk):
    config = TIPOS_PREVIEW.get(tipo)
    if config is None:
        raise Http404("Tipo de unidade inexistente.")
    quantidade = decimal_parametro(request.GET.get("quantidade"))
    item = get_object_or_404(config["modelo"], pk=pk)
    return JsonResponse({
        "unidade": config["unidade"](item) or "-",
        "custo": formatar_dinheiro(config["custo"](item, quantidade)),
        "pendente": config["pendente"](item),
    })


def perda_lote_info_view(request, tipo, pk):
    modelos = {
        "ingrediente": LoteIngrediente,
        "consumivel": LoteConsumivel,
        "receita": LoteReceita,
        "produto": LoteProduto,
    }
    modelo = modelos.get(tipo)
    if not modelo:
        raise Http404("Tipo de lote inexistente.")

    lote = get_object_or_404(modelo, pk=pk)
    return JsonResponse(
        {
            "estoque": estoque_lote_formatado(lote),
            "lote": formatar_lote(lote),
        }
    )


def detalhe_estoque_view(request, tipo, pk):
    context = {
        **admin.site.each_context(request),
        "title": "Detalhe do estoque",
        "detalhe": detalhe_estoque(tipo, pk),
    }
    return TemplateResponse(request, "admin/gestao/estoque_detalhe.html", context)
