"""Compras de insumos (Compra e CompraItem)."""

from gestao.models.base import *  # noqa: F401,F403
from gestao.models.catalogo import (
    ApresentacaoConsumivel,
    ApresentacaoIngrediente,
    Consumivel,
    Fornecedor,
    Ingrediente,
)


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

    def tem_uso_historico(self):
        """True se algum lote gerado por esta compra já foi consumido/ajustado.

        Compras nesse estado ficam imutáveis: alterá-las bagunçaria o saldo e o
        custo de estoque já registrados (corrige-se com uma nova compra ou perda).
        """
        if not self.pk:
            return False
        for item in self.itens.all():
            lote = getattr(item, "lote_ingrediente", None) or getattr(item, "lote_consumivel", None)
            if lote and (lote.quantidade_disponivel != lote.quantidade_inicial or lote.perdas.exists()):
                return True
        return False

class CompraItem(TimeStampedModel):
    """Linha de uma compra: uma apresentação de ingrediente OU de consumível.

    Ao salvar, dispara três efeitos de negócio (em transação):

    1. Sincroniza o item base (ingrediente/consumível) a partir da apresentação.
    2. Atualiza o ``preco_unitario_atual`` do item com base na compra mais recente.
    3. Cria/atualiza o lote de estoque correspondente (com validade e custo).

    Itens de ingrediente exigem data de validade; a validade nunca pode ser
    anterior à data da compra.
    """

    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name="itens")
    ingrediente_apresentacao = models.ForeignKey(
        ApresentacaoIngrediente,
        verbose_name="forma de compra do ingrediente",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="itens_compra",
    )
    consumivel_apresentacao = models.ForeignKey(
        ApresentacaoConsumivel,
        verbose_name="forma de compra do consumível",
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
            raise ValidationError(
                "Escolha o item desta linha: marque se é ingrediente ou consumível e selecione a "
                "forma de compra correspondente (ex.: \"farinha — pacote 1 kg\")."
            )
        if self.pk:
            compra_item_anterior = CompraItem.objects.get(pk=self.pk)
            apresentacao_anterior = compra_item_anterior.apresentacao
            if apresentacao_anterior != self.apresentacao:
                raise ValidationError(
                    "O item de uma linha de compra já salva não pode trocar — isso preservaria o "
                    "controle de estoque e custo. Exclua esta linha e crie outra com o item certo."
                )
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
        """Quantidade que esta compra adiciona ao estoque, na unidade de estoque do item."""
        if not self.apresentacao:
            return Decimal("0")
        return self.apresentacao.quantidade_estoque_para_compra(self.quantidade)

    @property
    def custo_unitario_estoque(self):
        """Custo por unidade de estoque (preço total da linha ÷ quantidade de estoque)."""
        if not self.quantidade_estoque:
            return Decimal("0")
        return quantizar_dinheiro(self.total / self.quantidade_estoque)

    @classmethod
    def atualizar_preco_atual_do_item(cls, item):
        """Recalcula ``preco_unitario_atual`` como a média das últimas compras do item.

        Considera o ``custo_unitario_estoque`` das até ``COMPRAS_PARA_PRECO_MEDIO`` (3)
        compras mais recentes do item e usa a **média simples** desses custos. Cada compra
        pesa igual, independentemente da quantidade, refletindo o "preço médio das últimas
        compras". ``ultima_compra_em`` recebe a data da compra mais recente.

        Usado tanto ao salvar quanto ao excluir um item de compra, garantindo que o custo
        de referência sempre reflita as aquisições existentes (ou zero se não houver nenhuma).
        """
        if not item:
            return

        filtro = {"ingrediente": item} if isinstance(item, Ingrediente) else {"consumivel": item}
        compras_recentes = list(
            cls.objects.filter(**filtro)
            .select_related("compra")
            .order_by("-compra__data_aquisicao", "-compra_id", "-id")[:COMPRAS_PARA_PRECO_MEDIO]
        )

        if compras_recentes:
            custos = [compra_item.custo_unitario_estoque for compra_item in compras_recentes]
            item.preco_unitario_atual = quantizar_dinheiro(sum(custos, Decimal("0")) / len(custos))
            item.ultima_compra_em = compras_recentes[0].compra.data_aquisicao
        else:
            item.preco_unitario_atual = Decimal("0")
            item.ultima_compra_em = None

        item.save(update_fields=["preco_unitario_atual", "ultima_compra_em", "atualizado_em"])

    def atualizar_lote_estoque(self):
        # Import local: os lotes vivem no módulo de estoque, que importa este (compras)
        # para o FK do lote → CompraItem. Importar no topo criaria ciclo.
        from gestao.models.estoque import LoteConsumivel, LoteIngrediente

        if self.ingrediente_apresentacao:
            LoteIngrediente.atualizar_por_item_compra(self)
        elif self.consumivel_apresentacao:
            LoteConsumivel.atualizar_por_item_compra(self)

    def __str__(self):
        item = self.apresentacao or self.item
        unidade = self.item.unidade if self.item else ""
        return f"{item} - {self.quantidade} {unidade}"
