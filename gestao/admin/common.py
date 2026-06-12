"""Base do admin: imports, helpers de HTML/estoque, classes-base e mixins comuns.

Domínios fazem ``from gestao.admin.common import *``."""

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
from gestao.unfold_filters import (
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

from gestao.services.dashboard import adicionar_meses, dashboard_context, intervalo_mes, primeiro_dia_mes
from gestao.services.estoque import detalhe_estoque, grupos_estoque
from gestao.services.relatorios import (
    RELATORIOS,
    distribuicao_receita_por_componente,
    distribuicao_receita_table,
    nome_url_relatorio,
    relatorio_por_slug,
)
from gestao.utils.formatacao import (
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
from gestao.models import (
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
from gestao.admin.widgets import DecimalInput


STATUS_VENDA_VARIANTE = {
    StatusVenda.RECEBIDO: "blue",
    StatusVenda.PRONTA_ENTREGA: "amber",
    StatusVenda.ENTREGUE: "green",
    StatusVenda.CANCELADA: "red",
}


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

# A regra de imutabilidade por histórico vive nos modelos (Receita/Compra/Venda.
# tem_uso_historico — é regra de negócio); estas funções só toleram ``obj=None``.
def receita_tem_uso_historico(receita):
    return bool(receita and receita.tem_uso_historico())

def compra_tem_uso_historico(compra):
    return bool(compra and compra.tem_uso_historico())

def venda_tem_uso_historico(venda):
    return bool(venda and venda.tem_uso_historico())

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

class ComposicaoInline(TabularInline):
    """Base declarativa dos inlines de composição (receita/produto/kit).

    Os inlines de ingredientes, receitas, consumíveis, mão de obra, adicionais e itens
    de kit repetiam o mesmo esqueleto (``autocomplete_fields``, ``readonly_fields``,
    ``fields`` de 4 itens e os displays de unidade/custo). Aqui cada inline concreto só
    declara o que muda; o esqueleto e os três displays (``unidade_automatica``,
    ``quantidade_com_unidade`` e ``custo_formatado``) são gerados a partir dos atributos:

    - ``campo_item``: FK do item da linha (``ingrediente``, ``receita``, ``profissional``,
      ``tipo``, ``produto_componente``...).
    - ``campo_quantidade``: campo numérico da linha (``quantidade``, ``horas``, ``percentual``).
    - ``campo_custo``: atributo do obj com o valor a exibir (``custo`` ou ``valor``).
    - ``unidade_fixa`` (ex.: ``"h"``, ``"%"``, ``"un"``) **ou** ``atributo_unidade_item``
      (ex.: ``"unidade"``, ``"rendimento_unidade"``) quando a unidade vem do item.
    - ``com_pendencia``: usa o selo "Sem preço de compra" quando o custo é pendente.
    - ``exige_quantidade``: só mostra o custo quando há quantidade > 0.
    - ``rotulo_custo`` / ``rotulo_quantidade_display``: rótulos das colunas geradas.
    """

    campo_item = None
    campo_quantidade = "quantidade"
    campo_custo = "custo"
    atributo_unidade_item = None
    unidade_fixa = None
    com_pendencia = True
    exige_quantidade = True
    rotulo_custo = "Custo"
    rotulo_quantidade_display = "Quantidade"

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        if not cls.campo_item:
            return
        cls.autocomplete_fields = [cls.campo_item]
        cls.readonly_fields = ["unidade_automatica", "custo_formatado"]
        cls.fields = [cls.campo_item, cls.campo_quantidade, "unidade_automatica", "custo_formatado"]
        # display_fields: usado pelos inlines bloqueáveis (InlineBloqueiaSePaiUsado) para
        # exibir "275 g" numa coluna só quando o pai está protegido. Inofensivo nos demais.
        cls.display_fields = [cls.campo_item, "quantidade_com_unidade", "custo_formatado"]
        # Métodos de display por subclasse, para honrar os rótulos declarados.
        cls.unidade_automatica = admin.display(description="Unidade")(
            lambda self, obj: self._unidade_display(obj)
        )
        cls.quantidade_com_unidade = admin.display(description=cls.rotulo_quantidade_display)(
            lambda self, obj: self._quantidade_display(obj)
        )
        cls.custo_formatado = admin.display(description=cls.rotulo_custo)(
            lambda self, obj: self._custo_display(obj)
        )

    def _item_id(self, obj):
        return getattr(obj, f"{self.campo_item}_id", None) if obj else None

    def _unidade(self, obj):
        if self.unidade_fixa:
            return self.unidade_fixa
        return sigla_unidade(getattr(getattr(obj, self.campo_item), self.atributo_unidade_item))

    def _unidade_display(self, obj):
        return self._unidade(obj) if self._item_id(obj) else "-"

    def _quantidade_display(self, obj):
        if not self._item_id(obj):
            return "-"
        return quantidade_html(getattr(obj, self.campo_quantidade), self._unidade(obj))

    def _custo_display(self, obj):
        if not self._item_id(obj):
            return "-"
        if self.exige_quantidade and not getattr(obj, self.campo_quantidade):
            return "-"
        valor = getattr(obj, self.campo_custo)
        if self.com_pendencia:
            return _custo_ou_pendente_html(valor, obj.tem_custo_pendente)
        return dinheiro_html(valor)

class ReceitaInlineBloqueada(InlineBloqueiaSePaiUsado):
    def pai_bloqueado(self, obj):
        return receita_tem_uso_historico(obj)

class CompraInlineBloqueada(InlineBloqueiaSePaiUsado):
    def pai_bloqueado(self, obj):
        return compra_tem_uso_historico(obj)

class VendaInlineBloqueada(InlineBloqueiaSePaiUsado):
    def pai_bloqueado(self, obj):
        return venda_tem_uso_historico(obj)

class ProtegidoPorHistoricoAdmin:
    """Mixin para admins cujo objeto fica imutável depois de entrar no histórico.

    Centraliza o padrão antes repetido (com variações) em ``ReceitaAdmin``,
    ``CompraAdmin`` e ``VendaAdmin``: quando ``esta_protegido(obj)``, os
    ``campos_protegidos`` viram somente leitura e ``save_model`` bloqueia mudanças —
    exceto os ``campos_editaveis_apos_protecao`` e os casos liberados por
    ``mudanca_permitida`` (ex.: as ações de entregar/cancelar venda) —, avisando com
    ``mensagem_bloqueio``. Cada admin só declara o que muda.
    """

    campos_protegidos = []
    campos_editaveis_apos_protecao = ()
    mensagem_bloqueio = "Este registro já entrou no histórico e não pode mais ser alterado."

    def esta_protegido(self, obj):
        raise NotImplementedError

    def mudanca_permitida(self, request, obj, form):
        """Hook: retornar True libera o save apesar da proteção (ex.: ações de venda)."""
        return False

    def get_readonly_fields(self, request, obj=None):
        readonly_fields = list(super().get_readonly_fields(request, obj))
        if self.esta_protegido(obj):
            for field in self.campos_protegidos:
                if field not in readonly_fields:
                    readonly_fields.append(field)
        return readonly_fields

    def save_model(self, request, obj, form, change):
        if change and self.esta_protegido(obj) and not self.mudanca_permitida(request, obj, form):
            campos_bloqueados = set(form.changed_data) - set(self.campos_editaveis_apos_protecao)
            if campos_bloqueados:
                messages.error(request, self.mensagem_bloqueio)
                return
        super().save_model(request, obj, form, change)
