"""Cadastros básicos: fornecedores, categorias, ingredientes, consumíveis, apresentações e profissionais."""

from gestao.models.base import *  # noqa: F401,F403


class Fornecedor(ComFotoMixin, TimeStampedModel):
    identificador = models.CharField(max_length=50, unique=True)
    nome = models.CharField(max_length=150)
    endereco = models.TextField("endereço", blank=True)
    telefone = models.CharField(max_length=30, blank=True)
    pessoa_contato = models.CharField(max_length=120, blank=True)
    foto = models.ImageField(
        "foto",
        upload_to=caminho_foto,
        null=True,
        blank=True,
        help_text="Opcional. A imagem é redimensionada automaticamente ao salvar.",
    )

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

class ItemPrecificavel(ComFotoMixin, TimeStampedModel):
    """Base para itens comprados e estocados (ingredientes e consumíveis).

    Mantém a **unidade de estoque** (calculada automaticamente a partir das
    apresentações) e o ``preco_unitario_atual``, que é o custo por unidade de
    estoque vindo da compra mais recente — usado para precificar receitas e produtos.
    """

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
        help_text="Média do custo das últimas 3 compras (atualizado automaticamente).",
    )
    ultima_compra_em = models.DateField(null=True, blank=True, editable=False)
    estoque_minimo = models.DecimalField(
        "estoque mínimo",
        max_digits=12,
        decimal_places=3,
        default=Decimal("0"),
        help_text=(
            "Quantidade mínima desejada em estoque, na unidade de estoque do item "
            "(ex.: 1000 para 1 kg de farinha). Quando o saldo fica abaixo disso, o item "
            "aparece no alerta de faltas do painel. Deixe 0 para não acompanhar este item."
        ),
    )
    foto = models.ImageField(
        "foto",
        upload_to=caminho_foto,
        null=True,
        blank=True,
        help_text="Opcional. A imagem é redimensionada automaticamente ao salvar.",
    )

    class Meta:
        abstract = True
        ordering = ["nome"]

    def custo_para_quantidade(self, quantidade):
        """Custo de ``quantidade`` unidades de estoque deste item pelo preço atual."""
        return (self.preco_unitario_atual or Decimal("0")) * (quantidade or Decimal("0"))

    @property
    def tem_custo_pendente(self):
        """True quando nunca houve compra registrada (preco_unitario_atual ainda é zero)."""
        return not self.preco_unitario_atual

    def clean(self):
        super().clean()
        validar_positivo(
            self.quantidade_por_item,
            "quantidade_por_item",
            "A quantidade por item comprado deve ser maior que zero.",
        )
        validar_nao_negativo(
            self.estoque_minimo,
            "estoque_minimo",
            "O estoque mínimo não pode ser negativo.",
        )

    def quantidade_estoque_para_compra(self, quantidade_comprada):
        """Converte a quantidade de itens comerciais comprados em quantidade de estoque.

        Ex.: comprar 2 pacotes de 1 kg de um item cuja unidade de estoque é g
        resulta em 2 × 1000 = 2000 g de entrada no estoque.
        """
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
    """Forma comercial em que um item é comprado (ex.: "pacote 1 kg", "caixa 100 un").

    Uma vez usada numa compra, a apresentação fica **imutável** (e não pode ser
    excluída): alterá-la mudaria retroativamente as quantidades e custos de lotes
    já registrados. Nesse caso, cadastra-se uma nova apresentação.
    """

    item_field_name = None

    nome = models.CharField(
        max_length=120,
        help_text="Como vocês reconhecem essa embalagem na hora da compra. Ex.: \"pacote 1 kg\", \"caixa 100 un\".",
    )
    quantidade = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        help_text="Quanto vem dentro dessa embalagem, na unidade ao lado. Ex.: 1000 para um pacote de 1 kg em gramas.",
    )
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices)
    ativo = models.BooleanField(
        default=True,
        help_text="Desmarque para deixar de oferecer esta forma de compra nas próximas compras, sem apagar o histórico.",
    )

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
                "Esta forma de compra já foi usada numa compra e não pode mais mudar — isso "
                "bagunçaria as quantidades e custos já registrados no estoque. Cadastre uma nova "
                "forma de compra para este item (pode ter o mesmo nome)."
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
                "Esta forma de compra já foi usada numa compra e não pode ser excluída — isso "
                "preservaria o histórico de estoque e custos. Se não for mais comprar assim, "
                "desmarque \"Ativo\" para escondê-la das próximas compras.",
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
        """Recalcula e persiste a unidade de estoque do item conforme suas apresentações."""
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
        verbose_name = "forma de compra do ingrediente"
        verbose_name_plural = "formas de compra do ingrediente"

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
        verbose_name = "forma de compra do consumível"
        verbose_name_plural = "formas de compra do consumível"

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
