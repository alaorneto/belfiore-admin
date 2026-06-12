"""Lotes, produções (FEFO) e perdas de estoque."""

from gestao.models.base import *  # noqa: F401,F403
from gestao.models.catalogo import Consumivel, Ingrediente
from gestao.models.compras import CompraItem
from gestao.models.receitas import Receita
from gestao.models.produtos import Produto


class LoteEstoqueModel(TimeStampedModel):
    """Base para lotes de estoque (ingrediente, consumível, receita, produto).

    Cada lote tem quantidade inicial, saldo disponível, validade e custo unitário.
    A disponibilidade nunca pode exceder a inicial nem ficar negativa.
    """

    quantidade_inicial = models.DecimalField(max_digits=12, decimal_places=3)
    quantidade_disponivel = models.DecimalField(max_digits=12, decimal_places=3)
    data_validade = models.DateField("data de validade")
    custo_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"))

    class Meta:
        abstract = True
        ordering = ["data_validade", "id"]

    @property
    def esta_vencido(self):
        """True se a validade já passou (comparada com a data local de hoje)."""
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

class ProducaoReceita(TimeStampedModel):
    """Registro de produção de uma receita: consome insumos e gera um lote de receita.

    Ao salvar pela primeira vez (``estoque_processado=False``), valida e debita os
    lotes de ingredientes/receitas consumidos e cria o :class:`LoteReceita` resultante,
    marcando ``estoque_processado``. Depois de processada, receita/quantidade/datas
    não podem mais ser alteradas.
    """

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
    """Registro de produção de um produto: consome insumos e gera um lote de produto.

    Mesma mecânica de :class:`ProducaoReceita`, porém consome receitas, ingredientes
    e consumíveis, e gera um :class:`LoteProduto` (custo unitário = custo de produção
    do produto). Imutável após processada.
    """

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
        if self.produto_id and self.produto.eh_kit:
            raise ValidationError(
                {
                    "produto": "Kit não entra em produção — ele é montado na hora da venda, "
                    "e o estoque sai de cada produto que o compõe. Produza os produtos do kit."
                }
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
    """Baixa manual de saldo de um único lote (quebra, vencimento, etc.).

    Exatamente um dos quatro tipos de lote deve ser informado. Ao processar (uma vez),
    debita o saldo do lote; depois de processada não pode ter lote nem quantidade
    alterados.
    """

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
