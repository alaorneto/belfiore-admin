"""Funções de formatação para exibição em pt-BR (dinheiro, quantidades, datas, documentos).

Centraliza a conversão de ``Decimal`` para texto com separadores brasileiros, a
escolha de unidade de exibição (ex.: mostrar kg quando a quantidade em g passa de
1000) e os fragmentos de HTML usados nas listas e telas do admin.
"""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from django.utils.html import format_html


DUAS_CASAS = Decimal("0.01")

UNIDADE_SIGLAS = {
    "g": "g",
    "kg": "kg",
    "un": "un",
    "ml": "ml",
    "l": "L",
    "pct": "pct",
    "cx": "cx",
}

UNIDADE_SUPERIOR = {
    "g": ("kg", Decimal("1000")),
    "ml": ("l", Decimal("1000")),
}


def decimalizar(valor):
    if valor in (None, ""):
        return Decimal("0")
    if isinstance(valor, Decimal):
        return valor
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def formatar_numero(valor, casas=2):
    valor_decimal = decimalizar(valor)
    quantizador = Decimal("1") if casas == 0 else Decimal("1").scaleb(-casas)
    valor_decimal = valor_decimal.quantize(quantizador, rounding=ROUND_HALF_UP)
    negativo = valor_decimal < 0
    valor_absoluto = abs(valor_decimal)
    texto = f"{valor_absoluto:,.{casas}f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"-{texto}" if negativo else texto


def formatar_dinheiro(valor):
    return f"R$ {formatar_numero(valor, 2)}"


def formatar_percentual(valor):
    return f"{formatar_numero(valor, 2)}%"


class LoteFormatter:
    @staticmethod
    def codigo_automatico(pk):
        if not pk:
            return "#000000"
        return f"#{int(pk):06d}"

    @classmethod
    def formatar_codigo(cls, identificador="", pk=None):
        identificador = str(identificador or "").strip()
        if not identificador:
            return cls.codigo_automatico(pk)
        digitos_extraidos = apenas_digitos(identificador)
        if digitos_extraidos:
            return f"#{digitos_extraidos.zfill(6)}"
        if identificador.startswith("#"):
            digitos = identificador[1:]
            if digitos.isdigit():
                return f"#{digitos.zfill(6)}"
        return cls.codigo_automatico(pk)

    @classmethod
    def formatar(cls, lote):
        if lote is None:
            return "-"
        identificador = getattr(lote, "identificador_lote", "")
        return cls.formatar_codigo(identificador, getattr(lote, "pk", None))


def formatar_lote(lote):
    return LoteFormatter.formatar(lote)


def formatar_codigo_lote(identificador="", pk=None):
    return LoteFormatter.formatar_codigo(identificador, pk)


def formatar_data_br(data):
    if not data:
        return "-"
    return data.strftime("%d/%m/%Y")


def apenas_digitos(valor):
    return "".join(caractere for caractere in str(valor or "") if caractere.isdigit())


def formatar_cpf(valor):
    digitos = apenas_digitos(valor)
    if len(digitos) != 11:
        return str(valor or "").upper() or "-"
    return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}"


def formatar_telefone(valor):
    digitos = apenas_digitos(valor)
    if len(digitos) == 11:
        return f"({digitos[:2]}) {digitos[2:7]}-{digitos[7:]}"
    if len(digitos) == 10:
        return f"({digitos[:2]}) {digitos[2:6]}-{digitos[6:]}"
    return str(valor or "") or "-"


def sigla_unidade(unidade):
    return UNIDADE_SIGLAS.get(str(unidade or ""), str(unidade or ""))


def unidade_para_exibicao(valor, unidade):
    """Promove a unidade para a superior quando o valor a justifica (ex.: g→kg a partir de 1000 g)."""
    valor_decimal = decimalizar(valor)
    unidade_texto = str(unidade or "")
    unidade_superior = UNIDADE_SUPERIOR.get(unidade_texto)
    if unidade_superior and abs(valor_decimal) >= unidade_superior[1]:
        return valor_decimal / unidade_superior[1], unidade_superior[0]
    return valor_decimal, unidade_texto


def formatar_quantidade(valor, unidade=None, converter_unidade=True):
    if unidade:
        quantidade, unidade_exibicao = (
            unidade_para_exibicao(valor, unidade)
            if converter_unidade
            else (decimalizar(valor), str(unidade))
        )
        return f"{formatar_numero(quantidade, 2)} {sigla_unidade(unidade_exibicao)}"
    return formatar_numero(valor, 2)


def unidade_cheia(unidade):
    """Retorna ``(fator, unidade_exibicao)`` para exibir preço por uma unidade "cheia".

    Massa (base g) → por **kg** (×1000); volume (base ml) → por **L** (×1000);
    contagem (base un) → por **un** (×1). Usado para que itens baratos por g/ml não
    apareçam como R$ 0,00 ao formatar com 2 casas.
    """
    superior = UNIDADE_SUPERIOR.get(str(unidade or ""))
    if superior:
        return superior[1], superior[0]
    return Decimal("1"), str(unidade or "")


def numero_html(valor):
    return format_html('<span class="number-cell">{}</span>', formatar_numero(valor, 2))


def dinheiro_html(valor):
    return format_html(
        '<span class="money-cell"><span class="money-cell__currency">R$</span><span class="money-cell__value">{}</span></span>',
        formatar_numero(valor, 2),
    )


def preco_por_unidade_html(valor, unidade):
    """Renderiza um preço de referência por unidade cheia (ex.: ``R$ 3,80 / kg``).

    Converte o preço por unidade de estoque (g/ml/un) para a unidade legível e acrescenta
    o sufixo da unidade, evitando os ``R$ 0,00`` de itens baratos medidos em g/ml.
    """
    fator, unidade_exibicao = unidade_cheia(unidade)
    valor_convertido = decimalizar(valor) * fator
    return format_html(
        '<span class="money-unit">{}<span class="money-unit__unit">/ {}</span></span>',
        dinheiro_html(valor_convertido),
        sigla_unidade(unidade_exibicao),
    )


def badge_html(texto, variante="neutral", icone=None):
    """Selo (pill) colorido reutilizável para status e rótulos curtos no admin.

    ``variante`` é uma das cores definidas em ``admin-theme.css`` (``red``, ``green``,
    ``blue``, ``amber``, ``yellow``, ``orange``, ``purple``, ``neutral``) — com contraste
    adequado em tema claro e escuro. ``icone`` opcional é um nome de Material Symbol.
    """
    icone_html = format_html('<span class="material-symbols-outlined md-16">{}</span>', icone) if icone else ""
    return format_html(
        '<span class="belf-badge belf-badge--{}">{}{}</span>',
        variante,
        icone_html,
        texto,
    )


def quantidade_html(valor, unidade=None, converter_unidade=True):
    if not unidade:
        return numero_html(valor)
    quantidade, unidade_exibicao = (
        unidade_para_exibicao(valor, unidade)
        if converter_unidade
        else (decimalizar(valor), str(unidade))
    )
    return format_html(
        '<span class="quantity-unit"><span class="quantity-unit__number">{}</span><span class="quantity-unit__unit">{}</span></span>',
        formatar_numero(quantidade, 2),
        sigla_unidade(unidade_exibicao),
    )
