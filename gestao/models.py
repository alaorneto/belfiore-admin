from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from .utils.formatacao import formatar_data_br, formatar_lote


class TimeStampedModel(models.Model):
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ValidatedSaveMixin:
    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


QUANTIDADE_ESTOQUE = Decimal("0.001")
CASAS_DECIMAIS_DINHEIRO = Decimal("0.000001")


def quantizar_quantidade(valor):
    return Decimal(valor or "0").quantize(QUANTIDADE_ESTOQUE, rounding=ROUND_HALF_UP)


def quantizar_dinheiro(valor):
    return Decimal(valor or "0").quantize(CASAS_DECIMAIS_DINHEIRO, rounding=ROUND_HALF_UP)


def validar_positivo(valor, campo, mensagem):
    if valor is not None and valor <= 0:
        raise ValidationError({campo: mensagem})


def validar_nao_negativo(valor, campo, mensagem):
    if valor is not None and valor < 0:
        raise ValidationError({campo: mensagem})


def validar_data_nao_anterior(data_final, data_inicial, campo, mensagem):
    if data_final and data_inicial and data_final < data_inicial:
        raise ValidationError({campo: mensagem})


def somar_quantidade_por_item(destino, item, quantidade):
    destino[item] = destino.get(item, Decimal("0")) + quantidade


FATORES_CONVERSAO = {
    "g": ("massa", Decimal("1")),
    "kg": ("massa", Decimal("1000")),
    "ml": ("volume", Decimal("1")),
    "l": ("volume", Decimal("1000")),
    "un": ("unidade", Decimal("1")),
    "pct": ("unidade", Decimal("1")),
    "cx": ("unidade", Decimal("1")),
}


def converter_quantidade(quantidade, unidade_origem, unidade_destino):
    quantidade = Decimal(quantidade or "0")
    if unidade_origem == unidade_destino:
        return quantidade

    origem = FATORES_CONVERSAO.get(unidade_origem)
    destino = FATORES_CONVERSAO.get(unidade_destino)
    if not origem or not destino or origem[0] != destino[0]:
        raise ValidationError(f"Unidades incompatíveis: {unidade_origem} e {unidade_destino}.")

    return quantidade * origem[1] / destino[1]


def unidade_base_para_unidades(unidades):
    fatores = [FATORES_CONVERSAO[unidade] for unidade in unidades if unidade]
    if not fatores:
        return UnidadeMedida.GRAMA

    dimensoes = {dimensao for dimensao, _ in fatores}
    if len(dimensoes) != 1:
        raise ValidationError("As apresentações precisam usar unidades compatíveis entre si.")

    dimensao_base = next(iter(dimensoes))
    menor_fator = min(fator for dimensao, fator in FATORES_CONVERSAO.values() if dimensao == dimensao_base)
    for unidade, (dimensao, fator) in FATORES_CONVERSAO.items():
        if dimensao == dimensao_base and fator == menor_fator:
            return unidade

    return unidades[0]


class UnidadeMedida(models.TextChoices):
    GRAMA = "g", "Gramas"
    QUILO = "kg", "Quilos"
    UNIDADE = "un", "Unidade"
    MILILITRO = "ml", "Mililitros"
    LITRO = "l", "Litros"
    PACOTE = "pct", "Pacote"
    CAIXA = "cx", "Caixa"


class FormaPagamento(models.TextChoices):
    DINHEIRO = "dinheiro", "Dinheiro"
    PIX = "pix", "Pix"
    CARTAO_DEBITO = "cartao_debito", "Cartão de débito"
    CARTAO_CREDITO = "cartao_credito", "Cartão de crédito"
    TRANSFERENCIA = "transferencia", "Transferência"
    OUTRA = "outra", "Outra"


class StatusVenda(models.TextChoices):
    RECEBIDO = "recebido", "Pedido recebido"
    PRONTA_ENTREGA = "pronta_entrega", "Pronta para entrega"
    ENTREGUE = "entregue", "Entregue"
    CANCELADA = "cancelada", "Cancelada"


class Fornecedor(TimeStampedModel):
    identificador = models.CharField(max_length=50, unique=True)
    nome = models.CharField(max_length=150)
    endereco = models.TextField(blank=True)
    telefone = models.CharField(max_length=30, blank=True)
    pessoa_contato = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "fornecedor"
        verbose_name_plural = "fornecedores"

    def __str__(self):
        return self.nome


class CategoriaIngrediente(TimeStampedModel):
    nome = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "categoria de ingrediente"
        verbose_name_plural = "categorias de ingredientes"

    def __str__(self):
        return self.nome


class CategoriaConsumivel(TimeStampedModel):
    nome = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "categoria de consumível"
        verbose_name_plural = "categorias de consumíveis"

    def __str__(self):
        return self.nome


class ItemPrecificavel(TimeStampedModel):
    nome = models.CharField(max_length=150)
    unidade = models.CharField(
        "unidade de estoque",
        max_length=10,
        choices=UnidadeMedida.choices,
        default=UnidadeMedida.GRAMA,
        editable=False,
        help_text="Unidade usada para estoque, receitas e cálculo de custo.",
    )
    quantidade_por_item = models.DecimalField(
        "quantidade por item comprado",
        max_digits=12,
        decimal_places=3,
        default=Decimal("1"),
        help_text="Conteúdo de cada unidade comercial comprada. Ex.: pacote com 1 kg, caixa com 100 unidades.",
    )
    unidade_por_item = models.CharField(
        "unidade por item comprado",
        max_length=10,
        choices=UnidadeMedida.choices,
        default=UnidadeMedida.UNIDADE,
    )
    preco_unitario_atual = models.DecimalField(
        max_digits=12,
        decimal_places=6,
        default=Decimal("0"),
        help_text="Atualizado automaticamente pelo item de compra mais recente.",
    )
    ultima_compra_em = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        abstract = True
        ordering = ["nome"]

    def custo_para_quantidade(self, quantidade):
        return (self.preco_unitario_atual or Decimal("0")) * (quantidade or Decimal("0"))

    def clean(self):
        super().clean()
        validar_positivo(
            self.quantidade_por_item,
            "quantidade_por_item",
            "A quantidade por item comprado deve ser maior que zero.",
        )

    def quantidade_estoque_para_compra(self, quantidade_comprada):
        quantidade_por_item_em_estoque = converter_quantidade(
            self.quantidade_por_item,
            self.unidade_por_item,
            self.unidade,
        )
        return quantizar_quantidade((quantidade_comprada or Decimal("0")) * quantidade_por_item_em_estoque)


class Ingrediente(ItemPrecificavel):
    categoria = models.ForeignKey(
        CategoriaIngrediente,
        on_delete=models.PROTECT,
        related_name="ingredientes",
    )

    class Meta(ItemPrecificavel.Meta):
        verbose_name = "ingrediente"
        verbose_name_plural = "ingredientes"

    def __str__(self):
        return self.nome


class ApresentacaoItem(TimeStampedModel):
    item_field_name = None

    nome = models.CharField(max_length=120)
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices)
    ativo = models.BooleanField(default=True)

    class Meta:
        abstract = True

    @property
    def item(self):
        return getattr(self, self.item_field_name)

    @property
    def item_id(self):
        return getattr(self, f"{self.item_field_name}_id")

    def usada_em_compra(self):
        return bool(self.pk and self.itens_compra.exists())

    def campos_protegidos_alterados(self):
        if not self.pk:
            return False
        original = type(self).objects.get(pk=self.pk)
        campos = [self.item_field_name, "nome", "quantidade", "unidade", "ativo"]
        return any(getattr(original, campo) != getattr(self, campo) for campo in campos)

    def clean(self):
        super().clean()
        if self.usada_em_compra() and self.campos_protegidos_alterados():
            raise ValidationError(
                "Esta apresentação já foi utilizada em compras e não pode ser alterada. "
                "Cadastre uma nova apresentação para este item."
            )
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.item_id:
            unidades = list(self.item.apresentacoes.exclude(pk=self.pk).values_list("unidade", flat=True)) + [self.unidade]
            try:
                unidade_base_para_unidades(unidades)
            except ValidationError as error:
                raise ValidationError({"unidade": error.messages[0]})

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            self.atualizar_unidade_base()

    def delete(self, *args, **kwargs):
        if self.usada_em_compra():
            raise ProtectedError(
                "Esta apresentação já foi utilizada em compras e não pode ser excluída.",
                [self],
            )
        item = self.item
        resultado = super().delete(*args, **kwargs)
        if item:
            self.atualizar_unidade_base_do_item(item)
        return resultado

    def atualizar_unidade_base(self):
        self.atualizar_unidade_base_do_item(self.item)

    @classmethod
    def atualizar_unidade_base_do_item(cls, item):
        unidades = list(item.apresentacoes.values_list("unidade", flat=True))
        unidade_base = unidade_base_para_unidades(unidades)
        if item.unidade != unidade_base:
            item.unidade = unidade_base
            item.save(update_fields=["unidade", "atualizado_em"])

    def quantidade_estoque_para_compra(self, quantidade_comprada):
        quantidade_em_estoque = converter_quantidade(self.quantidade, self.unidade, self.item.unidade)
        return quantizar_quantidade((quantidade_comprada or Decimal("0")) * quantidade_em_estoque)

    def __str__(self):
        return f"{self.item} ({self.nome})"


class ApresentacaoIngrediente(ApresentacaoItem):
    item_field_name = "ingrediente"
    ingrediente = models.ForeignKey(Ingrediente, on_delete=models.CASCADE, related_name="apresentacoes")

    class Meta:
        ordering = ["ingrediente__nome", "nome"]
        unique_together = ["ingrediente", "nome"]
        verbose_name = "apresentação de ingrediente"
        verbose_name_plural = "apresentações de ingredientes"


class Consumivel(ItemPrecificavel):
    categoria = models.ForeignKey(
        CategoriaConsumivel,
        on_delete=models.PROTECT,
        related_name="consumiveis",
    )

    class Meta(ItemPrecificavel.Meta):
        verbose_name = "consumível"
        verbose_name_plural = "consumíveis"

    def __str__(self):
        return self.nome


class ApresentacaoConsumivel(ApresentacaoItem):
    item_field_name = "consumivel"
    consumivel = models.ForeignKey(Consumivel, on_delete=models.CASCADE, related_name="apresentacoes")

    class Meta:
        ordering = ["consumivel__nome", "nome"]
        unique_together = ["consumivel", "nome"]
        verbose_name = "apresentação de consumível"
        verbose_name_plural = "apresentações de consumíveis"


class Compra(TimeStampedModel):
    fornecedor = models.ForeignKey(
        Fornecedor,
        on_delete=models.PROTECT,
        related_name="compras",
    )
    data_aquisicao = models.DateField("data de aquisição", default=timezone.localdate)
    observacoes = models.TextField("observações", blank=True)

    class Meta:
        ordering = ["-data_aquisicao", "-id"]
        verbose_name = "compra"
        verbose_name_plural = "compras"

    def __str__(self):
        return f"Compra {self.id or 'nova'} - {self.fornecedor}"

    @property
    def total(self):
        return sum((item.total for item in self.itens.all()), Decimal("0"))


class CompraItem(TimeStampedModel):
    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name="itens")
    ingrediente_apresentacao = models.ForeignKey(
        ApresentacaoIngrediente,
        verbose_name="apresentação do ingrediente",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="itens_compra",
    )
    consumivel_apresentacao = models.ForeignKey(
        ApresentacaoConsumivel,
        verbose_name="apresentação do consumível",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="itens_compra",
    )
    ingrediente = models.ForeignKey(
        Ingrediente,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="itens_compra",
    )
    consumivel = models.ForeignKey(
        Consumivel,
        verbose_name="consumível",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="itens_compra",
    )
    quantidade = models.DecimalField("quantidade comprada", max_digits=12, decimal_places=3)
    preco_unitario = models.DecimalField("preço unitário do item comprado", max_digits=12, decimal_places=6)
    identificador_lote = models.CharField("lote", max_length=80, blank=True)
    data_validade = models.DateField("data de validade", null=True, blank=True)

    class Meta:
        verbose_name = "item de compra"
        verbose_name_plural = "itens de compra"

    def clean(self):
        super().clean()
        if bool(self.ingrediente_apresentacao) == bool(self.consumivel_apresentacao):
            raise ValidationError("Informe exatamente uma apresentação de ingrediente ou de consumível.")
        if self.pk:
            compra_item_anterior = CompraItem.objects.get(pk=self.pk)
            apresentacao_anterior = compra_item_anterior.apresentacao
            if apresentacao_anterior != self.apresentacao:
                raise ValidationError("Não altere o item de uma compra já cadastrada. Exclua e crie outro item.")
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        validar_nao_negativo(self.preco_unitario, "preco_unitario", "O preço não pode ser negativo.")
        if self.ingrediente_apresentacao and not self.data_validade:
            raise ValidationError({"data_validade": "Informe a data de validade do ingrediente."})
        if self.compra_id:
            validar_data_nao_anterior(
                self.data_validade,
                self.compra.data_aquisicao,
                "data_validade",
                "A validade não pode ser anterior à data da compra.",
            )

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.sincronizar_item_da_apresentacao()
            self.full_clean()
            super().save(*args, **kwargs)
            self.atualizar_preco_atual_do_item(self.item)
            self.atualizar_lote_estoque()

    def delete(self, *args, **kwargs):
        item = self.item
        resultado = super().delete(*args, **kwargs)
        self.atualizar_preco_atual_do_item(item)
        return resultado

    @property
    def apresentacao(self):
        return self.ingrediente_apresentacao or self.consumivel_apresentacao

    @property
    def item(self):
        if self.ingrediente_apresentacao:
            return self.ingrediente_apresentacao.ingrediente
        if self.consumivel_apresentacao:
            return self.consumivel_apresentacao.consumivel
        return self.ingrediente or self.consumivel

    def sincronizar_item_da_apresentacao(self):
        if self.ingrediente_apresentacao:
            self.ingrediente = self.ingrediente_apresentacao.ingrediente
            self.consumivel = None
        elif self.consumivel_apresentacao:
            self.consumivel = self.consumivel_apresentacao.consumivel
            self.ingrediente = None

    @property
    def total(self):
        return quantizar_dinheiro((self.preco_unitario or Decimal("0")) * (self.quantidade or Decimal("0")))

    @property
    def quantidade_estoque(self):
        if not self.apresentacao:
            return Decimal("0")
        return self.apresentacao.quantidade_estoque_para_compra(self.quantidade)

    @property
    def custo_unitario_estoque(self):
        if not self.quantidade_estoque:
            return Decimal("0")
        return quantizar_dinheiro(self.total / self.quantidade_estoque)

    @classmethod
    def atualizar_preco_atual_do_item(cls, item):
        if not item:
            return

        filtro = {"ingrediente": item} if isinstance(item, Ingrediente) else {"consumivel": item}
        compra_mais_recente = (
            cls.objects.filter(**filtro)
            .select_related("compra")
            .order_by("-compra__data_aquisicao", "-compra_id", "-id")
            .first()
        )

        if compra_mais_recente:
            item.preco_unitario_atual = compra_mais_recente.custo_unitario_estoque
            item.ultima_compra_em = compra_mais_recente.compra.data_aquisicao
        else:
            item.preco_unitario_atual = Decimal("0")
            item.ultima_compra_em = None

        item.save(update_fields=["preco_unitario_atual", "ultima_compra_em", "atualizado_em"])

    def atualizar_lote_estoque(self):
        if self.ingrediente_apresentacao:
            LoteIngrediente.atualizar_por_item_compra(self)
        elif self.consumivel_apresentacao:
            LoteConsumivel.atualizar_por_item_compra(self)

    def __str__(self):
        item = self.apresentacao or self.item
        unidade = self.item.unidade if self.item else ""
        return f"{item} - {self.quantidade} {unidade}"


class Receita(ValidatedSaveMixin, TimeStampedModel):
    nome = models.CharField(max_length=150, unique=True)
    rendimento_quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    rendimento_unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices)
    modo_preparo = models.TextField(blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "receita"
        verbose_name_plural = "receitas"

    def clean(self):
        super().clean()
        validar_positivo(self.rendimento_quantidade, "rendimento_quantidade", "O rendimento deve ser maior que zero.")
        if self.pk and self.tem_uso_historico():
            original = Receita.objects.get(pk=self.pk)
            if (
                original.rendimento_quantidade != self.rendimento_quantidade
                or original.rendimento_unidade != self.rendimento_unidade
            ):
                raise ValidationError(
                    "Esta receita já possui vínculos históricos e rendimento/custos não podem ser alterados. Crie uma nova receita a partir dela."
                )

    def tem_uso_historico(self):
        if not self.pk:
            return False
        return self.producoes.exists() or self.lotes.exists()

    @property
    def custo_ingredientes(self):
        return sum((item.custo for item in self.ingredientes.all()), Decimal("0"))

    @property
    def custo_receitas(self):
        return sum((item.custo for item in self.receitas_base.all()), Decimal("0"))

    @property
    def custo_trabalho(self):
        return sum((item.custo for item in self.trabalhos.all()), Decimal("0"))

    @property
    def custo_total(self):
        return self.custo_ingredientes + self.custo_receitas + self.custo_trabalho

    @property
    def custo_por_unidade_rendimento(self):
        if not self.rendimento_quantidade:
            return Decimal("0")
        return self.custo_total / self.rendimento_quantidade

    def custo_para_quantidade(self, quantidade):
        return self.custo_por_unidade_rendimento * (quantidade or Decimal("0"))

    def consumo_para_execucoes(self, execucoes):
        execucoes = execucoes or Decimal("0")
        receitas = {}
        ingredientes = {}

        for receita_receita in self.receitas_base.select_related("receita_base").all():
            somar_quantidade_por_item(
                receitas,
                receita_receita.receita_base,
                receita_receita.quantidade_em_estoque * execucoes,
            )

        for receita_ingrediente in self.ingredientes.select_related("ingrediente").all():
            somar_quantidade_por_item(
                ingredientes,
                receita_ingrediente.ingrediente,
                receita_ingrediente.quantidade_em_estoque * execucoes,
            )

        return receitas, ingredientes

    def quantidade_estoque_para_execucoes(self, execucoes):
        return quantizar_quantidade(converter_quantidade(
            (execucoes or Decimal("0")) * self.rendimento_quantidade,
            self.rendimento_unidade,
            self.rendimento_unidade,
        ))

    def __str__(self):
        return self.nome


class ReceitaReceita(ValidatedSaveMixin, TimeStampedModel):
    receita = models.ForeignKey(Receita, on_delete=models.CASCADE, related_name="receitas_base")
    receita_base = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="receitas_derivadas")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "receita componente"
        verbose_name_plural = "receitas componentes"
        unique_together = ["receita", "receita_base"]

    @property
    def custo(self):
        return self.receita_base.custo_para_quantidade(self.quantidade_em_estoque)

    def clean(self):
        super().clean()
        if self.receita_id and self.receita.tem_uso_historico():
            raise ValidationError("Esta receita já possui vínculos históricos e seus componentes não podem ser alterados.")
        if self.receita_base_id:
            self.unidade = self.receita_base.rendimento_unidade
        if self.receita_id and self.receita_base_id and self.receita_id == self.receita_base_id:
            raise ValidationError({"receita_base": "A receita não pode usar ela mesma como componente."})
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.receita_base_id:
            converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.receita_base.rendimento_unidade)

    @property
    def quantidade_em_estoque(self):
        return converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.receita_base.rendimento_unidade)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.receita_base} em {self.receita}"


class ReceitaIngrediente(ValidatedSaveMixin, TimeStampedModel):
    receita = models.ForeignKey(Receita, on_delete=models.CASCADE, related_name="ingredientes")
    ingrediente = models.ForeignKey(Ingrediente, on_delete=models.PROTECT, related_name="receitas")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "ingrediente da receita"
        verbose_name_plural = "ingredientes da receita"
        unique_together = ["receita", "ingrediente"]

    def clean(self):
        super().clean()
        if self.receita_id and self.receita.tem_uso_historico():
            raise ValidationError("Esta receita já possui vínculos históricos e seus ingredientes não podem ser alterados.")
        if self.ingrediente_id:
            self.unidade = self.ingrediente.unidade
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.ingrediente_id:
            converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.ingrediente.unidade)

    @property
    def custo(self):
        return self.ingrediente.custo_para_quantidade(self.quantidade_em_estoque)

    @property
    def quantidade_em_estoque(self):
        return converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.ingrediente.unidade)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.ingrediente} em {self.receita}"


class Profissional(TimeStampedModel):
    nome = models.CharField(max_length=120, unique=True)
    custo_hora = models.DecimalField(max_digits=12, decimal_places=6)
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "profissional"
        verbose_name_plural = "profissionais"

    def __str__(self):
        return self.nome


class ReceitaTrabalho(ValidatedSaveMixin, TimeStampedModel):
    receita = models.ForeignKey(Receita, on_delete=models.CASCADE, related_name="trabalhos")
    profissional = models.ForeignKey(Profissional, on_delete=models.PROTECT, related_name="receitas")
    horas = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        verbose_name = "trabalho da receita"
        verbose_name_plural = "trabalhos da receita"

    @property
    def custo(self):
        return (self.profissional.custo_hora or Decimal("0")) * (self.horas or Decimal("0"))

    def clean(self):
        super().clean()
        if self.receita_id and self.receita.tem_uso_historico():
            raise ValidationError("Esta receita já possui vínculos históricos e seus trabalhos não podem ser alterados.")
        validar_positivo(self.horas, "horas", "As horas devem ser maiores que zero.")

    def __str__(self):
        return f"{self.profissional} em {self.receita}"


class TipoAdicionalProduto(TimeStampedModel):
    nome = models.CharField(max_length=120, unique=True)
    descricao = models.TextField(blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "tipo de adicional de produto"
        verbose_name_plural = "tipos de adicionais de produto"

    def __str__(self):
        return self.nome


class Produto(ValidatedSaveMixin, TimeStampedModel):
    nome = models.CharField(max_length=150, unique=True)
    descricao = models.TextField(blank=True)
    modo_preparo = models.TextField("modo de preparo", blank=True)
    margem_lucro_percentual = models.DecimalField(
        max_digits=6,
        decimal_places=2,
        default=Decimal("0"),
        help_text="Percentual aplicado após custos e adicionais.",
    )
    preco_venda_manual = models.DecimalField(
        max_digits=14,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Opcional. Use quando quiser vender por um preço diferente do sugerido.",
    )
    ativo = models.BooleanField(default=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "produto"
        verbose_name_plural = "produtos"

    @property
    def custo_componentes(self):
        custos = [
            self.receitas,
            self.ingredientes,
            self.consumiveis,
        ]
        return sum((item.custo for grupo in custos for item in grupo.all()), Decimal("0"))

    @property
    def custo_trabalho(self):
        return sum((item.custo for item in self.trabalhos.all()), Decimal("0"))

    @property
    def subtotal_pre_adicionais(self):
        return self.custo_componentes + self.custo_trabalho

    @property
    def total_adicionais(self):
        return sum((item.valor for item in self.adicionais.all()), Decimal("0"))

    @property
    def subtotal_pos_adicionais(self):
        return self.subtotal_pre_adicionais + self.total_adicionais

    @property
    def valor_lucro(self):
        return self.subtotal_pos_adicionais * (self.margem_lucro_percentual or Decimal("0")) / Decimal("100")

    @property
    def preco_sugerido(self):
        return self.subtotal_pos_adicionais + self.valor_lucro

    @property
    def preco_venda(self):
        return self.preco_venda_manual if self.preco_venda_manual is not None else self.preco_sugerido

    def clean(self):
        super().clean()
        if self.pk and self.tem_uso_historico():
            original = Produto.objects.get(pk=self.pk)
            if (
                original.margem_lucro_percentual != self.margem_lucro_percentual
                or original.preco_venda_manual != self.preco_venda_manual
                or original.ativo != self.ativo
            ):
                raise ValidationError(
                    "Este produto já possui vínculos históricos e custos/preços não podem ser alterados. Crie um novo produto a partir dele."
                )

    def tem_uso_historico(self):
        if not self.pk:
            return False
        return self.producoes.exists() or self.lotes.exists() or self.itens_venda.exists()

    def __str__(self):
        return self.nome

    def consumo_para_quantidade(self, quantidade):
        quantidade = quantidade or Decimal("0")
        receitas = {}
        ingredientes = {}
        consumiveis = {}

        for produto_receita in self.receitas.select_related("receita").all():
            somar_quantidade_por_item(
                receitas,
                produto_receita.receita,
                produto_receita.quantidade_em_estoque * quantidade,
            )

        for produto_ingrediente in self.ingredientes.select_related("ingrediente").all():
            somar_quantidade_por_item(
                ingredientes,
                produto_ingrediente.ingrediente,
                produto_ingrediente.quantidade_em_estoque * quantidade,
            )

        for produto_consumivel in self.consumiveis.select_related("consumivel").all():
            somar_quantidade_por_item(
                consumiveis,
                produto_consumivel.consumivel,
                produto_consumivel.quantidade_em_estoque * quantidade,
            )

        return receitas, ingredientes, consumiveis


class ProdutoReceita(ValidatedSaveMixin, TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="receitas")
    receita = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="produtos")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "receita do produto"
        verbose_name_plural = "receitas do produto"
        unique_together = ["produto", "receita"]

    @property
    def custo(self):
        return self.receita.custo_para_quantidade(self.quantidade_em_estoque)

    def clean(self):
        super().clean()
        if self.produto_id and self.produto.tem_uso_historico():
            raise ValidationError("Este produto já possui vínculos históricos e suas receitas não podem ser alteradas.")
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.receita_id:
            self.unidade = self.receita.rendimento_unidade
            converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.receita.rendimento_unidade)

    @property
    def quantidade_em_estoque(self):
        return converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.receita.rendimento_unidade)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.receita} em {self.produto}"


class ProdutoIngrediente(ValidatedSaveMixin, TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="ingredientes")
    ingrediente = models.ForeignKey(Ingrediente, on_delete=models.PROTECT, related_name="produtos")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "ingrediente adicional do produto"
        verbose_name_plural = "ingredientes adicionais do produto"
        unique_together = ["produto", "ingrediente"]

    @property
    def custo(self):
        return self.ingrediente.custo_para_quantidade(self.quantidade_em_estoque)

    def clean(self):
        super().clean()
        if self.produto_id and self.produto.tem_uso_historico():
            raise ValidationError("Este produto já possui vínculos históricos e seus ingredientes não podem ser alterados.")
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.ingrediente_id:
            self.unidade = self.ingrediente.unidade
            converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.ingrediente.unidade)

    @property
    def quantidade_em_estoque(self):
        return converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.ingrediente.unidade)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.ingrediente} em {self.produto}"


class ProdutoConsumivel(ValidatedSaveMixin, TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="consumiveis")
    consumivel = models.ForeignKey(Consumivel, on_delete=models.PROTECT, related_name="produtos")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.UNIDADE)

    class Meta:
        verbose_name = "consumível do produto"
        verbose_name_plural = "consumíveis do produto"
        unique_together = ["produto", "consumivel"]

    @property
    def custo(self):
        return self.consumivel.custo_para_quantidade(self.quantidade_em_estoque)

    def clean(self):
        super().clean()
        if self.produto_id and self.produto.tem_uso_historico():
            raise ValidationError("Este produto já possui vínculos históricos e seus consumíveis não podem ser alterados.")
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.consumivel_id:
            self.unidade = self.consumivel.unidade
            converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.consumivel.unidade)

    @property
    def quantidade_em_estoque(self):
        return converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self.consumivel.unidade)

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.consumivel} em {self.produto}"


class ProdutoTrabalho(ValidatedSaveMixin, TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="trabalhos")
    profissional = models.ForeignKey(Profissional, on_delete=models.PROTECT, related_name="produtos")
    horas = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        verbose_name = "trabalho do produto"
        verbose_name_plural = "trabalhos do produto"

    @property
    def custo(self):
        return (self.profissional.custo_hora or Decimal("0")) * (self.horas or Decimal("0"))

    def clean(self):
        super().clean()
        if self.produto_id and self.produto.tem_uso_historico():
            raise ValidationError("Este produto já possui vínculos históricos e seus trabalhos não podem ser alterados.")
        validar_positivo(self.horas, "horas", "As horas devem ser maiores que zero.")

    def __str__(self):
        return f"{self.profissional} em {self.produto}"


class ProdutoAdicionalPercentual(ValidatedSaveMixin, TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="adicionais")
    tipo = models.ForeignKey(TipoAdicionalProduto, on_delete=models.PROTECT, related_name="produtos")
    percentual = models.DecimalField(max_digits=6, decimal_places=2)

    class Meta:
        verbose_name = "adicional percentual do produto"
        verbose_name_plural = "adicionais percentuais do produto"
        unique_together = ["produto", "tipo"]

    @property
    def valor(self):
        return self.produto.subtotal_pre_adicionais * (self.percentual or Decimal("0")) / Decimal("100")

    def clean(self):
        super().clean()
        if self.produto_id and self.produto.tem_uso_historico():
            raise ValidationError("Este produto já possui vínculos históricos e seus adicionais não podem ser alterados.")
        validar_nao_negativo(self.percentual, "percentual", "O percentual não pode ser negativo.")

    def __str__(self):
        return f"{self.tipo} - {self.percentual}%"


class LoteEstoqueModel(TimeStampedModel):
    quantidade_inicial = models.DecimalField(max_digits=12, decimal_places=3)
    quantidade_disponivel = models.DecimalField(max_digits=12, decimal_places=3)
    data_validade = models.DateField("data de validade")
    custo_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"))

    class Meta:
        abstract = True
        ordering = ["data_validade", "id"]

    @property
    def esta_vencido(self):
        return self.data_validade < timezone.localdate()

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade_inicial, "quantidade_inicial", "A quantidade inicial deve ser maior que zero.")
        validar_nao_negativo(
            self.quantidade_disponivel,
            "quantidade_disponivel",
            "A quantidade disponível não pode ser negativa.",
        )
        if (
            self.quantidade_inicial is not None
            and self.quantidade_disponivel is not None
            and self.quantidade_disponivel > self.quantidade_inicial
        ):
            raise ValidationError({"quantidade_disponivel": "A quantidade disponível não pode exceder a inicial."})


def atualizar_lote_por_item_compra(modelo_lote, compra_item, item_field_name, data_validade):
    lote = modelo_lote.objects.filter(compra_item=compra_item).first()
    quantidade_estoque = compra_item.quantidade_estoque
    item = getattr(compra_item, item_field_name)

    if lote:
        delta = quantidade_estoque - lote.quantidade_inicial
        if lote.quantidade_disponivel + delta < 0:
            raise ValidationError("Não há saldo suficiente no lote para reduzir a compra.")
        setattr(lote, item_field_name, item)
        lote.quantidade_inicial = quantidade_estoque
        lote.quantidade_disponivel += delta
        lote.data_validade = data_validade
        lote.custo_unitario = compra_item.custo_unitario_estoque
        lote.identificador_lote = compra_item.identificador_lote
        lote.full_clean()
        lote.save()
        return lote

    return modelo_lote.objects.create(
        **{
            item_field_name: item,
            "compra_item": compra_item,
            "quantidade_inicial": quantidade_estoque,
            "quantidade_disponivel": quantidade_estoque,
            "data_validade": data_validade,
            "custo_unitario": compra_item.custo_unitario_estoque,
            "identificador_lote": compra_item.identificador_lote,
        }
    )


class LoteIngrediente(LoteEstoqueModel):
    ingrediente = models.ForeignKey(Ingrediente, on_delete=models.PROTECT, related_name="lotes")
    identificador_lote = models.CharField("lote", max_length=80, blank=True)
    compra_item = models.OneToOneField(
        CompraItem,
        on_delete=models.CASCADE,
        related_name="lote_ingrediente",
        null=True,
        blank=True,
    )

    class Meta(LoteEstoqueModel.Meta):
        verbose_name = "lote de ingrediente"
        verbose_name_plural = "lotes de ingredientes"

    @classmethod
    def atualizar_por_item_compra(cls, compra_item):
        return atualizar_lote_por_item_compra(cls, compra_item, "ingrediente", compra_item.data_validade)

    def __str__(self):
        return f"{formatar_lote(self)} - {self.ingrediente} (válido até {formatar_data_br(self.data_validade)})"


class LoteConsumivel(LoteEstoqueModel):
    consumivel = models.ForeignKey(Consumivel, on_delete=models.PROTECT, related_name="lotes")
    identificador_lote = models.CharField("lote", max_length=80, blank=True)
    compra_item = models.OneToOneField(
        CompraItem,
        on_delete=models.CASCADE,
        related_name="lote_consumivel",
        null=True,
        blank=True,
    )

    class Meta(LoteEstoqueModel.Meta):
        verbose_name = "lote de consumível"
        verbose_name_plural = "lotes de consumíveis"

    @classmethod
    def atualizar_por_item_compra(cls, compra_item):
        data_validade = compra_item.data_validade or date(9999, 12, 31)
        return atualizar_lote_por_item_compra(cls, compra_item, "consumivel", data_validade)

    def __str__(self):
        return f"{formatar_lote(self)} - {self.consumivel} (válido até {formatar_data_br(self.data_validade)})"


def debitar_lotes(queryset, quantidade, data_referencia, erro_insuficiente):
    restante = quantizar_quantidade(quantidade)
    lotes_usados = []
    lotes = queryset.filter(
        quantidade_disponivel__gt=0,
        data_validade__gte=data_referencia,
    ).order_by("data_validade", "id")

    for lote in lotes:
        if restante <= 0:
            break
        usado = quantizar_quantidade(min(lote.quantidade_disponivel, restante))
        lote.quantidade_disponivel = quantizar_quantidade(lote.quantidade_disponivel - usado)
        lote.full_clean()
        lote.save(update_fields=["quantidade_disponivel", "atualizado_em"])
        lotes_usados.append((lote, usado))
        restante = quantizar_quantidade(restante - usado)

    if restante > 0:
        raise ValidationError(erro_insuficiente)

    return lotes_usados


def validar_lotes_suficientes(queryset, quantidade, data_referencia, erro_insuficiente):
    quantidade = quantizar_quantidade(quantidade)
    disponivel = sum(
        (
            lote.quantidade_disponivel
            for lote in queryset.filter(
                quantidade_disponivel__gt=0,
                data_validade__gte=data_referencia,
            )
        ),
        Decimal("0"),
    )
    if quantizar_quantidade(disponivel) < quantidade:
        raise ValidationError(erro_insuficiente)


def criar_consumos_de_lotes(producao, itens, data_referencia, modelo_consumo, mensagem_estoque_insuficiente):
    for item, quantidade in itens.items():
        lotes = debitar_lotes(
            item.lotes,
            quantidade,
            data_referencia,
            mensagem_estoque_insuficiente.format(item=item),
        )
        for lote, quantidade_usada in lotes:
            modelo_consumo.objects.create(
                producao=producao,
                lote=lote,
                quantidade=quantidade_usada,
            )


class ProducaoReceita(TimeStampedModel):
    receita = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="producoes")
    quantidade = models.DecimalField("quantidade de receitas", max_digits=12, decimal_places=3)
    data_producao = models.DateField("data de produção", default=timezone.localdate)
    data_validade = models.DateField("data de validade")
    observacoes = models.TextField("observações", blank=True)
    estoque_processado = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-data_producao", "-id"]
        verbose_name = "produção de receita"
        verbose_name_plural = "produções de receitas"

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        validar_data_nao_anterior(
            self.data_validade,
            self.data_producao,
            "data_validade",
            "A validade não pode ser anterior à data de produção.",
        )
        if self.pk:
            original = ProducaoReceita.objects.get(pk=self.pk)
            if original.estoque_processado and (
                original.receita_id != self.receita_id
                or original.quantidade != self.quantidade
                or original.data_producao != self.data_producao
                or original.data_validade != self.data_validade
            ):
                raise ValidationError("Produção já processada no estoque não pode ter receita, quantidade ou datas alteradas.")
        if self.receita_id and self.quantidade and not self.estoque_processado:
            self.validar_estoque_disponivel()

    def validar_estoque_disponivel(self):
        receitas, ingredientes = self.receita.consumo_para_execucoes(self.quantidade)
        for receita, quantidade in receitas.items():
            validar_lotes_suficientes(
                receita.lotes,
                quantidade,
                self.data_producao,
                f"Estoque insuficiente de receita: {receita}.",
            )
        for ingrediente, quantidade in ingredientes.items():
            validar_lotes_suficientes(
                ingrediente.lotes,
                quantidade,
                self.data_producao,
                f"Estoque insuficiente de ingrediente: {ingrediente}.",
            )

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            if not self.estoque_processado:
                self.processar_estoque()

    def processar_estoque(self):
        receitas, ingredientes = self.receita.consumo_para_execucoes(self.quantidade)

        criar_consumos_de_lotes(
            self,
            receitas,
            self.data_producao,
            ProducaoReceitaConsumoReceita,
            "Estoque insuficiente de receita: {item}.",
        )
        criar_consumos_de_lotes(
            self,
            ingredientes,
            self.data_producao,
            ProducaoReceitaConsumoIngrediente,
            "Estoque insuficiente de ingrediente: {item}.",
        )

        LoteReceita.objects.create(
            receita=self.receita,
            producao=self,
            quantidade_inicial=self.quantidade_estoque,
            quantidade_disponivel=self.quantidade_estoque,
            data_validade=self.data_validade,
            custo_unitario=quantizar_dinheiro(self.receita.custo_por_unidade_rendimento),
        )
        self.estoque_processado = True
        ProducaoReceita.objects.filter(pk=self.pk).update(estoque_processado=True)

    @property
    def quantidade_estoque(self):
        return self.receita.quantidade_estoque_para_execucoes(self.quantidade)

    def __str__(self):
        return f"{self.receita} - {self.quantidade}"


class ProducaoReceitaConsumoIngrediente(TimeStampedModel):
    producao = models.ForeignKey(ProducaoReceita, on_delete=models.CASCADE, related_name="consumos_ingredientes")
    lote = models.ForeignKey(LoteIngrediente, on_delete=models.PROTECT, related_name="consumos_receita")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "consumo de ingrediente na produção de receita"
        verbose_name_plural = "consumos de ingredientes na produção de receita"

    def __str__(self):
        return f"{self.lote} - {self.quantidade}"


class ProducaoReceitaConsumoReceita(TimeStampedModel):
    producao = models.ForeignKey(ProducaoReceita, on_delete=models.CASCADE, related_name="consumos_receitas")
    lote = models.ForeignKey("LoteReceita", on_delete=models.PROTECT, related_name="consumos_receita")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "consumo de receita na produção de receita"
        verbose_name_plural = "consumos de receitas na produção de receita"

    def __str__(self):
        return f"{self.lote} - {self.quantidade}"


class LoteReceita(LoteEstoqueModel):
    receita = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="lotes")
    producao = models.OneToOneField(ProducaoReceita, on_delete=models.PROTECT, related_name="lote_receita", null=True, blank=True)

    class Meta(LoteEstoqueModel.Meta):
        verbose_name = "lote de receita"
        verbose_name_plural = "lotes de receitas"

    def clean(self):
        if self.quantidade_disponivel is None:
            self.quantidade_disponivel = self.quantidade_inicial
        super().clean()

    def save(self, *args, **kwargs):
        if self.quantidade_disponivel is None:
            self.quantidade_disponivel = self.quantidade_inicial
        if self.receita_id and not self.producao_id:
            self.custo_unitario = quantizar_dinheiro(self.receita.custo_por_unidade_rendimento)
        else:
            self.custo_unitario = quantizar_dinheiro(self.custo_unitario)
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{formatar_lote(self)} - {self.receita} (válido até {formatar_data_br(self.data_validade)})"


class ProducaoProduto(TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, related_name="producoes")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    data_producao = models.DateField("data de produção", default=timezone.localdate)
    data_validade = models.DateField("data de validade")
    observacoes = models.TextField("observações", blank=True)
    estoque_processado = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-data_producao", "-id"]
        verbose_name = "produção de produto"
        verbose_name_plural = "produções de produtos"

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        validar_data_nao_anterior(
            self.data_validade,
            self.data_producao,
            "data_validade",
            "A validade não pode ser anterior à data de produção.",
        )
        if self.pk:
            original = ProducaoProduto.objects.get(pk=self.pk)
            if original.estoque_processado and (
                original.produto_id != self.produto_id
                or original.quantidade != self.quantidade
                or original.data_producao != self.data_producao
                or original.data_validade != self.data_validade
            ):
                raise ValidationError("Produção já processada no estoque não pode ter produto, quantidade ou datas alteradas.")
        if self.produto_id and self.quantidade and not self.estoque_processado:
            self.validar_estoque_disponivel()

    def validar_estoque_disponivel(self):
        receitas, ingredientes, consumiveis = self.produto.consumo_para_quantidade(self.quantidade)
        for receita, quantidade in receitas.items():
            validar_lotes_suficientes(
                receita.lotes,
                quantidade,
                self.data_producao,
                f"Estoque insuficiente de receita: {receita}.",
            )
        for ingrediente, quantidade in ingredientes.items():
            validar_lotes_suficientes(
                ingrediente.lotes,
                quantidade,
                self.data_producao,
                f"Estoque insuficiente de ingrediente: {ingrediente}.",
            )
        for consumivel, quantidade in consumiveis.items():
            validar_lotes_suficientes(
                consumivel.lotes,
                quantidade,
                self.data_producao,
                f"Estoque insuficiente de consumível: {consumivel}.",
            )

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            if not self.estoque_processado:
                self.processar_estoque()

    def processar_estoque(self):
        receitas, ingredientes, consumiveis = self.produto.consumo_para_quantidade(self.quantidade)

        criar_consumos_de_lotes(
            self,
            receitas,
            self.data_producao,
            ProducaoConsumoReceita,
            "Estoque insuficiente de receita: {item}.",
        )
        criar_consumos_de_lotes(
            self,
            ingredientes,
            self.data_producao,
            ProducaoConsumoIngrediente,
            "Estoque insuficiente de ingrediente: {item}.",
        )
        criar_consumos_de_lotes(
            self,
            consumiveis,
            self.data_producao,
            ProducaoConsumoConsumivel,
            "Estoque insuficiente de consumível: {item}.",
        )

        LoteProduto.objects.create(
            produto=self.produto,
            producao=self,
            quantidade_inicial=self.quantidade,
            quantidade_disponivel=self.quantidade,
            data_validade=self.data_validade,
            custo_unitario=self.produto.subtotal_pos_adicionais,
        )
        self.estoque_processado = True
        ProducaoProduto.objects.filter(pk=self.pk).update(estoque_processado=True)

    def __str__(self):
        return f"{self.produto} - {self.quantidade}"


class ProducaoConsumoIngrediente(TimeStampedModel):
    producao = models.ForeignKey(ProducaoProduto, on_delete=models.CASCADE, related_name="consumos_ingredientes")
    lote = models.ForeignKey(LoteIngrediente, on_delete=models.PROTECT, related_name="consumos_producao")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "consumo de ingrediente na produção"
        verbose_name_plural = "consumos de ingredientes na produção"


class ProducaoConsumoReceita(TimeStampedModel):
    producao = models.ForeignKey(ProducaoProduto, on_delete=models.CASCADE, related_name="consumos_receitas")
    lote = models.ForeignKey(LoteReceita, on_delete=models.PROTECT, related_name="consumos_produto")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "consumo de receita na produção"
        verbose_name_plural = "consumos de receitas na produção"


class ProducaoConsumoConsumivel(TimeStampedModel):
    producao = models.ForeignKey(ProducaoProduto, on_delete=models.CASCADE, related_name="consumos_consumiveis")
    lote = models.ForeignKey(LoteConsumivel, on_delete=models.PROTECT, related_name="consumos_producao")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "consumo de consumível na produção"
        verbose_name_plural = "consumos de consumíveis na produção"


class LoteProduto(LoteEstoqueModel):
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, related_name="lotes")
    producao = models.OneToOneField(ProducaoProduto, on_delete=models.PROTECT, related_name="lote_produto")

    class Meta(LoteEstoqueModel.Meta):
        verbose_name = "lote de produto"
        verbose_name_plural = "lotes de produtos"

    def __str__(self):
        return f"{formatar_lote(self)} - {self.produto} (válido até {formatar_data_br(self.data_validade)})"


class PerdaEstoque(TimeStampedModel):
    lote_ingrediente = models.ForeignKey(
        LoteIngrediente,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="perdas",
    )
    lote_consumivel = models.ForeignKey(
        LoteConsumivel,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="perdas",
    )
    lote_receita = models.ForeignKey(
        LoteReceita,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="perdas",
    )
    lote_produto = models.ForeignKey(
        LoteProduto,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="perdas",
    )
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    data = models.DateField(default=timezone.localdate)
    motivo = models.TextField()
    processada = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "perda de estoque"
        verbose_name_plural = "perdas de estoque"

    @property
    def lote(self):
        return self.lote_ingrediente or self.lote_consumivel or self.lote_receita or self.lote_produto

    def clean(self):
        super().clean()
        lotes = [self.lote_ingrediente, self.lote_consumivel, self.lote_receita, self.lote_produto]
        if sum(bool(lote) for lote in lotes) != 1:
            raise ValidationError("Informe exatamente um lote para a perda.")
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.pk:
            original = PerdaEstoque.objects.get(pk=self.pk)
            if original.processada and (
                original.lote_ingrediente_id != self.lote_ingrediente_id
                or original.lote_consumivel_id != self.lote_consumivel_id
                or original.lote_receita_id != self.lote_receita_id
                or original.lote_produto_id != self.lote_produto_id
                or original.quantidade != self.quantidade
            ):
                raise ValidationError("Perda já processada não pode ter lote ou quantidade alterados.")

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            if not self.processada:
                lote = self.lote
                lote.refresh_from_db()
                if lote.quantidade_disponivel < self.quantidade:
                    raise ValidationError("Não há saldo suficiente no lote para registrar a perda.")
                lote.quantidade_disponivel -= self.quantidade
                lote.full_clean()
                lote.save(update_fields=["quantidade_disponivel", "atualizado_em"])
                self.processada = True
                PerdaEstoque.objects.filter(pk=self.pk).update(processada=True)

    def __str__(self):
        return f"Perda {self.quantidade} - {self.lote}"


class Cliente(TimeStampedModel):
    nome = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    telefone = models.CharField(max_length=30, blank=True)
    cpf = models.CharField(max_length=14, blank=True, unique=True, null=True)
    endereco = models.TextField(blank=True)
    observacoes = models.TextField(blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "cliente"
        verbose_name_plural = "clientes"

    def __str__(self):
        return self.nome


class Venda(TimeStampedModel):
    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="vendas")
    data = models.DateField("data da venda", default=timezone.localdate)
    data_entrega = models.DateField("data de entrega", null=True, blank=True)
    status = models.CharField(max_length=30, choices=StatusVenda.choices, default=StatusVenda.RECEBIDO)
    desconto_percentual = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0"))
    forma_pagamento = models.CharField(max_length=30, choices=FormaPagamento.choices)
    observacoes = models.TextField(blank=True)
    estoque_reservado = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-data", "-id"]
        verbose_name = "venda"
        verbose_name_plural = "vendas"

    @property
    def subtotal(self):
        return sum((item.total for item in self.itens.all()), Decimal("0"))

    @property
    def valor_desconto(self):
        return self.subtotal * (self.desconto_percentual or Decimal("0")) / Decimal("100")

    @property
    def total(self):
        return self.subtotal - self.valor_desconto

    def clean(self):
        super().clean()
        validar_data_nao_anterior(
            self.data_entrega,
            self.data,
            "data_entrega",
            "A data de entrega não pode ser anterior à data da venda.",
        )
        if self.desconto_percentual and (self.desconto_percentual < 0 or self.desconto_percentual > 100):
            raise ValidationError({"desconto_percentual": "O desconto deve estar entre 0% e 100%."})
        if self.pk:
            venda_anterior = Venda.objects.get(pk=self.pk)
            if venda_anterior.status == StatusVenda.CANCELADA and self.status != StatusVenda.CANCELADA:
                raise ValidationError({"status": "Venda cancelada não pode voltar para outro status."})
            if venda_anterior.status == StatusVenda.ENTREGUE and self.status not in [
                StatusVenda.ENTREGUE,
                StatusVenda.CANCELADA,
            ]:
                raise ValidationError({"status": "Venda entregue só pode ser mantida como entregue ou cancelada."})

    def save(self, *args, **kwargs):
        with transaction.atomic():
            self.full_clean()
            super().save(*args, **kwargs)
            if self.status == StatusVenda.CANCELADA:
                self.estornar_estoque_produtos()
                return
            if self.status in [StatusVenda.PRONTA_ENTREGA, StatusVenda.ENTREGUE] and self.itens.exists():
                self.reservar_estoque_produtos()

    def reservar_estoque_produtos(self):
        if self.estoque_reservado:
            return
        if not self.itens.exists():
            raise ValidationError("A venda precisa ter produtos antes de reservar estoque.")

        for item in self.itens.select_related("produto").all():
            lotes = debitar_lotes(
                item.produto.lotes,
                item.quantidade,
                self.data_entrega or self.data,
                f"Estoque insuficiente do produto: {item.produto}.",
            )
            for lote, quantidade_reservada in lotes:
                ReservaVendaProduto.objects.create(
                    venda_item=item,
                    lote=lote,
                    quantidade=quantidade_reservada,
                )

        self.estoque_reservado = True
        Venda.objects.filter(pk=self.pk).update(estoque_reservado=True)

    def estornar_estoque_produtos(self):
        reservas = ReservaVendaProduto.objects.filter(venda_item__venda=self).select_related("lote")
        for reserva in reservas:
            lote = reserva.lote
            lote.quantidade_disponivel = quantizar_quantidade(lote.quantidade_disponivel + reserva.quantidade)
            lote.full_clean()
            lote.save(update_fields=["quantidade_disponivel", "atualizado_em"])
        reservas.delete()
        if self.estoque_reservado:
            self.estoque_reservado = False
            Venda.objects.filter(pk=self.pk).update(estoque_reservado=False)

    def cancelar(self):
        with transaction.atomic():
            self.status = StatusVenda.CANCELADA
            self.save(update_fields=["status", "estoque_reservado", "atualizado_em"])

    def marcar_entregue(self):
        with transaction.atomic():
            self.status = StatusVenda.ENTREGUE
            self.save(update_fields=["status", "estoque_reservado", "atualizado_em"])

    def __str__(self):
        return f"Venda {self.id or 'nova'} - {self.cliente}"


class VendaItem(TimeStampedModel):
    venda = models.ForeignKey(Venda, on_delete=models.CASCADE, related_name="itens")
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, related_name="itens_venda")
    quantidade = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1"))
    preco_unitario = models.DecimalField(
        max_digits=14,
        decimal_places=6,
        blank=True,
        help_text="Preenchido automaticamente com o preço de venda atual do produto se ficar em branco.",
    )

    class Meta:
        verbose_name = "item de venda"
        verbose_name_plural = "itens de venda"

    def save(self, *args, **kwargs):
        if self.produto_id:
            self.preco_unitario = quantizar_dinheiro(self.produto.preco_venda)
        self.full_clean()
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        validar_nao_negativo(self.preco_unitario, "preco_unitario", "O preço não pode ser negativo.")

    @property
    def total(self):
        return (self.preco_unitario or Decimal("0")) * (self.quantidade or Decimal("0"))

    def __str__(self):
        return f"{self.produto} - {self.quantidade}"


class ReservaVendaProduto(TimeStampedModel):
    venda_item = models.ForeignKey(VendaItem, on_delete=models.PROTECT, related_name="reservas")
    lote = models.ForeignKey(LoteProduto, on_delete=models.PROTECT, related_name="reservas_venda")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "reserva de produto para venda"
        verbose_name_plural = "reservas de produtos para vendas"

    def __str__(self):
        return f"{self.venda_item.venda} - {self.lote} - {self.quantidade}"

# Create your models here.
