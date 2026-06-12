"""Formulários do admin (cliente, fornecedor, perda, item de compra)."""

from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.widgets import ApresentacaoSelect, DecimalInput, MoneyInput, PrecoInput, PercentInput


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
