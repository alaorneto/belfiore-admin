"""Filtros Unfold localizados para a administração em pt-BR."""

from __future__ import annotations

from unfold.contrib.filters.admin import (
    AutocompleteSelectFilter as BaseAutocompleteSelectFilter,
    BooleanRadioFilter as BaseBooleanRadioFilter,
    ChoicesDropdownFilter as BaseChoicesDropdownFilter,
    RangeDateFilter as BaseRangeDateFilter,
    RangeDateTimeFilter as BaseRangeDateTimeFilter,
    RangeNumericFilter as BaseRangeNumericFilter,
    RelatedDropdownFilter as BaseRelatedDropdownFilter,
    SingleNumericFilter as BaseSingleNumericFilter,
)
from unfold.contrib.filters.forms import (
    AutocompleteDropdownForm,
    DropdownForm,
    HorizontalRadioForm,
    RangeDateForm,
    RangeDateTimeForm,
    RangeNumericForm,
    SingleNumericForm,
)


def _label_portugues(label: object) -> object:
    text = str(label)
    if text.strip().startswith("By "):
        return "Por " + text.strip()[3:]
    return label


class FiltroDropdownForm(DropdownForm):
    def __init__(self, name, label, choices, multiple=False, *args, **kwargs):
        super().__init__(
            name=name,
            label=_label_portugues(label),
            choices=choices,
            multiple=multiple,
            *args,
            **kwargs,
        )


class FiltroAutocompleteDropdownForm(AutocompleteDropdownForm):
    def __init__(
        self,
        request,
        name,
        label,
        choices,
        field,
        model_admin,
        multiple=False,
        *args,
        **kwargs,
    ):
        super().__init__(
            request=request,
            name=name,
            label=_label_portugues(label),
            choices=choices,
            field=field,
            model_admin=model_admin,
            multiple=multiple,
            *args,
            **kwargs,
        )


class FiltroRadioForm(HorizontalRadioForm):
    def __init__(self, name, label, choices, *args, **kwargs):
        super().__init__(
            name=name,
            label=_label_portugues(label),
            choices=choices,
            *args,
            **kwargs,
        )


class FiltroSingleNumericForm(SingleNumericForm):
    def __init__(self, name, *args, **kwargs):
        super().__init__(name, *args, **kwargs)
        self.fields[name].widget.attrs["placeholder"] = "Valor"


class FiltroRangeNumericForm(RangeNumericForm):
    def __init__(self, name, min=None, max=None, *args, **kwargs):
        super().__init__(name, min=min, max=max, *args, **kwargs)
        self.fields[f"{name}_from"].widget.attrs["placeholder"] = "De"
        self.fields[f"{name}_to"].widget.attrs["placeholder"] = "Até"


class FiltroRangeDateForm(RangeDateForm):
    def __init__(self, name, *args, **kwargs):
        super().__init__(name, *args, **kwargs)
        self.fields[f"{name}_from"].widget.attrs["placeholder"] = "De"
        self.fields[f"{name}_to"].widget.attrs["placeholder"] = "Até"


class FiltroRangeDateTimeForm(RangeDateTimeForm):
    def __init__(self, name, *args, **kwargs):
        super().__init__(name, *args, **kwargs)
        self.fields[f"{name}_from"].widget.widgets[0].attrs["placeholder"] = "Data inicial"
        self.fields[f"{name}_from"].widget.widgets[1].attrs["placeholder"] = "Hora"
        self.fields[f"{name}_to"].widget.widgets[0].attrs["placeholder"] = "Data final"
        self.fields[f"{name}_to"].widget.widgets[1].attrs["placeholder"] = "Hora"


class ChoicesDropdownFilter(BaseChoicesDropdownFilter):
    form_class = FiltroDropdownForm
    all_option = ["", "Todos"]


class RelatedDropdownFilter(BaseRelatedDropdownFilter):
    form_class = FiltroDropdownForm
    all_option = ["", "Todos"]


class AutocompleteSelectFilter(BaseAutocompleteSelectFilter):
    form_class = FiltroAutocompleteDropdownForm
    all_option = ["", "Todos"]


class BooleanRadioFilter(BaseBooleanRadioFilter):
    form_class = FiltroRadioForm
    all_option = ["", "Todos"]


class RangeDateFilter(BaseRangeDateFilter):
    form_class = FiltroRangeDateForm


class RangeDateTimeFilter(BaseRangeDateTimeFilter):
    form_class = FiltroRangeDateTimeForm


class SingleNumericFilter(BaseSingleNumericFilter):
    form_class = FiltroSingleNumericForm


class RangeNumericFilter(BaseRangeNumericFilter):
    form_class = FiltroRangeNumericForm
