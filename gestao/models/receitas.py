"""Receitas e seus componentes (ingredientes, sub-receitas, mão de obra)."""

from gestao.models.base import *  # noqa: F401,F403
from gestao.models.catalogo import Ingrediente, Profissional


class Receita(ComFotoMixin, ValidatedSaveMixin, TimeStampedModel):
    """Fórmula que rende uma quantidade (``rendimento_quantidade`` na ``rendimento_unidade``).

    O custo total soma ingredientes, receitas componentes e mão de obra; dividido
    pelo rendimento, dá o custo por unidade de rendimento usado por quem consome a
    receita. Depois que a receita é produzida/consumida (``tem_uso_historico``), seu
    rendimento e composição ficam congelados — para mudar, cria-se uma nova versão.
    """

    nome = models.CharField(max_length=150, unique=True)
    rendimento_quantidade = models.DecimalField(
        "quanto rende",
        max_digits=12,
        decimal_places=3,
        help_text="Quanto esta receita produz de uma vez, na unidade ao lado. Ex.: 1000 g de massa, 12 un de pão.",
    )
    rendimento_unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices)
    modo_preparo = models.TextField("modo de preparo", blank=True)
    foto = models.ImageField(
        "foto",
        upload_to=caminho_foto,
        null=True,
        blank=True,
        help_text="Opcional. A imagem é redimensionada automaticamente ao salvar.",
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "receita"
        verbose_name_plural = "receitas"

    def clean(self):
        super().clean()
        validar_positivo(self.rendimento_quantidade, "rendimento_quantidade", "Quanto a receita rende deve ser maior que zero.")
        if self.pk and self.tem_uso_historico():
            original = Receita.objects.get(pk=self.pk)
            if (
                original.rendimento_quantidade != self.rendimento_quantidade
                or original.rendimento_unidade != self.rendimento_unidade
            ):
                raise ValidationError(
                    "Esta receita já foi usada em produções e o quanto ela rende não pode mais mudar — "
                    "isso preservaria os custos e lotes já registrados. Use o botão \"Criar nova receita "
                    "a partir desta\", no topo da página, para fazer uma nova versão com o valor certo."
                )

    def tem_uso_historico(self):
        """True se a receita já foi produzida ou possui lotes — torna-a imutável."""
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
    def tem_custo_pendente(self):
        """True se algum ingrediente direto ou sub-receita ainda não tem preço de compra."""
        if any(ri.ingrediente.tem_custo_pendente for ri in self.ingredientes.all()):
            return True
        if any(rr.receita_base.tem_custo_pendente for rr in self.receitas_base.all()):
            return True
        return False

    @property
    def custo_por_unidade_rendimento(self):
        """Custo total dividido pelo rendimento — preço de referência por unidade da receita."""
        if not self.rendimento_quantidade:
            return Decimal("0")
        return self.custo_total / self.rendimento_quantidade

    def custo_para_quantidade(self, quantidade):
        """Custo de ``quantidade`` unidades de rendimento desta receita."""
        return self.custo_por_unidade_rendimento * (quantidade or Decimal("0"))

    def consumo_para_execucoes(self, execucoes):
        """Insumos necessários para ``execucoes`` lotes da receita.

        Retorna ``(receitas, ingredientes)`` como dicionários
        ``{item: quantidade_em_estoque}``, agregando componentes repetidos. Base do
        débito de estoque na produção de receita.
        """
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

class ReceitaReceita(ComponenteComCustoMixin, ValidatedSaveMixin, TimeStampedModel):
    """Uma receita usada como ingrediente de outra (ex.: um molho dentro de uma massa).

    A ``unidade`` é sempre forçada para a unidade de rendimento da receita base.
    """

    item_relacionado = "receita_base"
    unidade_destino_attr = "rendimento_unidade"

    receita = models.ForeignKey(Receita, on_delete=models.CASCADE, related_name="receitas_base")
    receita_base = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="receitas_derivadas")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "receita usada como ingrediente"
        verbose_name_plural = "receitas usadas como ingrediente"
        unique_together = ["receita", "receita_base"]

    def clean(self):
        super().clean()
        # Receitas com histórico (já produzidas/consumidas) não podem ter composição alterada.
        if self.receita_id and self.receita.tem_uso_historico():
            raise ValidationError(
                "Esta receita já foi usada em produções e os itens que a compõem não podem mais "
                "mudar. Use \"Criar nova receita a partir desta\", no topo da página, para fazer "
                "uma nova versão com a composição certa."
            )
        if self.receita_base_id:
            self.unidade = self.receita_base.rendimento_unidade
        # Impede recursão direta (uma receita não pode ser usada como ingrediente de si mesma).
        if self.receita_id and self.receita_base_id and self.receita_id == self.receita_base_id:
            raise ValidationError({"receita_base": "A receita não pode usar ela mesma como ingrediente."})
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")

    def __str__(self):
        return f"{self.receita_base} em {self.receita}"

class ReceitaIngrediente(ComponenteComCustoMixin, ValidatedSaveMixin, TimeStampedModel):
    """Ingrediente que entra numa receita, na quantidade da unidade de estoque do ingrediente."""

    item_relacionado = "ingrediente"
    unidade_destino_attr = "unidade"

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
            raise ValidationError(
                "Esta receita já foi usada em produções e os ingredientes não podem mais mudar. "
                "Use \"Criar nova receita a partir desta\", no topo da página, para fazer uma "
                "nova versão com os ingredientes certos."
            )
        if self.ingrediente_id:
            self.unidade = self.ingrediente.unidade
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")

    def __str__(self):
        return f"{self.ingrediente} em {self.receita}"

class ReceitaTrabalho(ValidatedSaveMixin, TimeStampedModel):
    receita = models.ForeignKey(Receita, on_delete=models.CASCADE, related_name="trabalhos")
    profissional = models.ForeignKey(Profissional, on_delete=models.PROTECT, related_name="receitas")
    horas = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        verbose_name = "mão de obra da receita"
        verbose_name_plural = "mão de obra da receita"

    @property
    def custo(self):
        return (self.profissional.custo_hora or Decimal("0")) * (self.horas or Decimal("0"))

    def clean(self):
        super().clean()
        if self.receita_id and self.receita.tem_uso_historico():
            raise ValidationError(
                "Esta receita já foi usada em produções e a mão de obra não pode mais mudar. "
                "Use \"Criar nova receita a partir desta\", no topo da página, para fazer uma "
                "nova versão com os valores certos."
            )
        validar_positivo(self.horas, "horas", "As horas devem ser maiores que zero.")

    def __str__(self):
        return f"{self.profissional} em {self.receita}"
