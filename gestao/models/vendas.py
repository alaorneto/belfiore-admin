"""Clientes, vendas, itens, fotografia de custo e reservas de estoque."""

from gestao.models.base import *  # noqa: F401,F403
from gestao.models.produtos import Produto, TipoAdicionalProduto
from gestao.models.estoque import LoteProduto


class Cliente(ComFotoMixin, TimeStampedModel):
    nome = models.CharField(max_length=150)
    email = models.EmailField(blank=True)
    telefone = models.CharField(max_length=30, blank=True)
    cpf = models.CharField(max_length=14, blank=True, unique=True, null=True)
    endereco = models.TextField("endereço", blank=True)
    observacoes = models.TextField("observações", blank=True)
    foto = models.ImageField(
        "foto",
        upload_to=caminho_foto,
        null=True,
        blank=True,
        help_text="Opcional. A imagem é redimensionada automaticamente ao salvar.",
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "cliente"
        verbose_name_plural = "clientes"

    def __str__(self):
        return self.nome

class Venda(TimeStampedModel):
    """Pedido de venda a um cliente, com itens de produto, desconto e status.

    Regras de estoque por status:

    * Ao ficar **pronta para entrega** ou **entregue** (com itens), reserva (debita)
      lotes de produto via FEFO — uma única vez (``estoque_reservado``).
    * Ao ser **cancelada**, estorna (devolve) o estoque reservado.

    Transições proibidas: sair de *cancelada*; e de *entregue* só para *entregue* ou
    *cancelada*. Vendas que já movimentaram estoque ficam imutáveis (use as ações de
    entregar/cancelar).
    """

    cliente = models.ForeignKey(Cliente, on_delete=models.PROTECT, related_name="vendas")
    data = models.DateField("data da venda", default=timezone.localdate)
    data_entrega = models.DateField("data de entrega", null=True, blank=True)
    status = models.CharField(max_length=30, choices=StatusVenda.choices, default=StatusVenda.RECEBIDO)
    desconto_percentual = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0"))
    forma_pagamento = models.CharField(max_length=30, choices=FormaPagamento.choices)
    observacoes = models.TextField("observações", blank=True)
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

    def tem_uso_historico(self):
        """True se a venda já movimentou estoque (reservado) ou foi cancelada.

        Vendas nesse estado ficam imutáveis (só as ações de entregar/cancelar
        podem alterá-las), para preservar o histórico de estoque e comercial.
        """
        return bool(self.pk and (self.estoque_reservado or self.status == StatusVenda.CANCELADA))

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
        """Debita os lotes de produto para cada item da venda (idempotente via flag)."""
        if self.estoque_reservado:
            return
        if not self.itens.exists():
            raise ValidationError("A venda precisa ter produtos antes de reservar estoque.")

        for item in self.itens.select_related("produto").all():
            # Para um produto comum debita os lotes do próprio produto; para um KIT,
            # debita os lotes de cada produto componente (quantidade do componente ×
            # quantidade vendida). As reservas guardam lote+quantidade, então o
            # estorno funciona igual para os dois casos.
            for produto, quantidade in item.itens_para_estoque():
                lotes = debitar_lotes(
                    produto.lotes,
                    quantidade,
                    self.data_entrega or self.data,
                    f"Estoque insuficiente do produto: {produto}.",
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
        """Devolve aos lotes a quantidade reservada pela venda e remove as reservas."""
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
        # O preço unitário é sempre fixado a partir do preço de venda atual do produto
        # no momento em que o item é salvo (o campo não é editável no admin). Como vendas
        # ficam imutáveis após reservar estoque, isso "congela" o preço na confirmação.
        if self.produto_id:
            self.preco_unitario = quantizar_dinheiro(self.produto.preco_venda)
        self.full_clean()
        with transaction.atomic():
            super().save(*args, **kwargs)
            if self.produto_id:
                self._congelar_custo()

    def itens_para_estoque(self):
        """``[(produto, quantidade_total)]`` a debitar do estoque por unidade vendida.

        Produto comum: o próprio produto. Kit: cada produto componente, na quantidade
        do componente × quantidade vendida (kit não tem lotes próprios).
        """
        if self.produto.eh_kit:
            return [
                (kp.produto_componente, quantizar_quantidade(kp.quantidade * self.quantidade))
                for kp in self.produto.itens_kit.select_related("produto_componente").all()
            ]
        return [(self.produto, self.quantidade)]

    def _congelar_custo(self):
        """Registra (ou atualiza) a fotografia da composição de custo do produto.

        Roda no mesmo momento em que ``preco_unitario`` é fixado, e pelo mesmo motivo:
        o produto pode ser editado livremente depois (inclusive após ser vendido), então
        sem essa fotografia o "custo histórico" de uma venda antiga mudaria junto com o
        produto atual — o que tornaria relatórios financeiros incorretos. Ver
        ``VendaItemCusto``/``VendaItemAdicionalCusto``.

        Para um **kit**, a fotografia agrega as mesmas categorias dos produtos
        componentes (receitas, ingredientes, consumíveis, trabalho × quantidade) mais
        a composição própria do kit (mão de obra e adicionais); os adicionais dos
        componentes são somados por tipo. A diferença entre o preço próprio do kit e
        o custo agregado vira lucro residual — como já acontece com preço manual.
        """
        produto = self.produto

        def categorias(p):
            return (
                sum((item.custo for item in p.receitas.all()), Decimal("0")),
                sum((item.custo for item in p.ingredientes.all()), Decimal("0")),
                sum((item.custo for item in p.consumiveis.all()), Decimal("0")),
                p.custo_trabalho,
            )

        receitas, ingredientes, consumiveis, trabalho = categorias(produto)
        adicionais = {}
        for adicional in produto.adicionais.select_related("tipo").all():
            adicionais[adicional.tipo_id] = {
                "tipo": adicional.tipo,
                "percentual": adicional.percentual,
                "valor": adicional.valor,
            }

        if produto.eh_kit:
            for kp in produto.itens_kit.select_related("produto_componente").all():
                componente, fator = kp.produto_componente, kp.quantidade
                c_rec, c_ing, c_cons, c_trab = categorias(componente)
                receitas += fator * c_rec
                ingredientes += fator * c_ing
                consumiveis += fator * c_cons
                trabalho += fator * c_trab
                for adicional in componente.adicionais.select_related("tipo").all():
                    dados = adicionais.setdefault(
                        adicional.tipo_id,
                        {"tipo": adicional.tipo, "percentual": adicional.percentual, "valor": Decimal("0")},
                    )
                    dados["valor"] += fator * adicional.valor

        custo, _ = VendaItemCusto.objects.update_or_create(
            venda_item=self,
            defaults={
                "custo_receitas_unitario": quantizar_dinheiro(receitas),
                "custo_ingredientes_unitario": quantizar_dinheiro(ingredientes),
                "custo_consumiveis_unitario": quantizar_dinheiro(consumiveis),
                "custo_trabalho_unitario": quantizar_dinheiro(trabalho),
                "margem_lucro_percentual": produto.margem_lucro_percentual or Decimal("0"),
            },
        )
        custo.adicionais.exclude(tipo__in=list(adicionais)).delete()
        for dados in adicionais.values():
            VendaItemAdicionalCusto.objects.update_or_create(
                custo=custo,
                tipo=dados["tipo"],
                defaults={
                    "percentual": dados["percentual"],
                    "valor_unitario": quantizar_dinheiro(dados["valor"]),
                },
            )

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        validar_nao_negativo(self.preco_unitario, "preco_unitario", "O preço não pode ser negativo.")

    @property
    def total(self):
        return (self.preco_unitario or Decimal("0")) * (self.quantidade or Decimal("0"))

    def __str__(self):
        return f"{self.produto} - {self.quantidade}"

class VendaItemCusto(TimeStampedModel):
    """Fotografia congelada da composição de custo do produto no momento da venda.

    Espelha a cadeia de precificação de ``Produto`` (ver suas ``@property``), mas com
    valores **fixados** em vez de recalculados — preserva o "custo histórico real" de
    cada venda mesmo que o produto seja editado depois (composição, trabalho, margem
    etc. deixaram de ser bloqueados após o uso histórico; ver ``Produto``). Os valores
    são por unidade do produto, no mesmo espírito de ``VendaItem.preco_unitario``: a
    base para os relatórios financeiros (ver ``services/relatorios.py``).
    """

    venda_item = models.OneToOneField(VendaItem, on_delete=models.CASCADE, related_name="custo")
    custo_receitas_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"), editable=False)
    custo_ingredientes_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"), editable=False)
    custo_consumiveis_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"), editable=False)
    custo_trabalho_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"), editable=False)
    margem_lucro_percentual = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("0"), editable=False)

    class Meta:
        verbose_name = "custo do item de venda"
        verbose_name_plural = "custos dos itens de venda"

    @property
    def custo_componentes_unitario(self):
        return self.custo_receitas_unitario + self.custo_ingredientes_unitario + self.custo_consumiveis_unitario

    @property
    def subtotal_pre_adicionais_unitario(self):
        return self.custo_componentes_unitario + self.custo_trabalho_unitario

    @property
    def total_adicionais_unitario(self):
        return sum((item.valor_unitario for item in self.adicionais.all()), Decimal("0"))

    @property
    def subtotal_pos_adicionais_unitario(self):
        return self.subtotal_pre_adicionais_unitario + self.total_adicionais_unitario

    @property
    def valor_lucro_unitario(self):
        return self.subtotal_pos_adicionais_unitario * (self.margem_lucro_percentual or Decimal("0")) / Decimal("100")

    @property
    def preco_sugerido_unitario(self):
        return self.subtotal_pos_adicionais_unitario + self.valor_lucro_unitario

    def __str__(self):
        return f"Custo de {self.venda_item}"

class VendaItemAdicionalCusto(TimeStampedModel):
    """Fotografia congelada de um adicional percentual do produto no momento da venda."""

    custo = models.ForeignKey(VendaItemCusto, on_delete=models.CASCADE, related_name="adicionais")
    tipo = models.ForeignKey(TipoAdicionalProduto, on_delete=models.PROTECT, related_name="custos_venda_item")
    percentual = models.DecimalField(max_digits=6, decimal_places=2, editable=False)
    valor_unitario = models.DecimalField(max_digits=14, decimal_places=6, default=Decimal("0"), editable=False)

    class Meta:
        verbose_name = "adicional do custo do item de venda"
        verbose_name_plural = "adicionais do custo do item de venda"
        unique_together = ["custo", "tipo"]

    def __str__(self):
        return f"{self.tipo} - {self.percentual}%"

class ReservaVendaProduto(TimeStampedModel):
    venda_item = models.ForeignKey(VendaItem, on_delete=models.PROTECT, related_name="reservas")
    lote = models.ForeignKey(LoteProduto, on_delete=models.PROTECT, related_name="reservas_venda")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "reserva de produto para venda"
        verbose_name_plural = "reservas de produtos para vendas"

    def __str__(self):
        return f"{self.venda_item.venda} - {self.lote} - {self.quantidade}"
