"""Widgets de formulário do admin (R$/%, select2 de apresentação)."""

from decimal import Decimal, ROUND_HALF_UP

from django.utils import formats
from unfold.widgets import UnfoldAdminSelect2Widget, UnfoldAdminTextInputWidget

from gestao.models import ApresentacaoIngrediente, ApresentacaoConsumivel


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
