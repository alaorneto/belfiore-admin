"""Produtos, kits, fotos e composição (receitas/ingredientes/consumíveis/trabalho/adicionais)."""

from gestao.models.base import *  # noqa: F401,F403
from gestao.models.catalogo import Consumivel, Ingrediente, Profissional
from gestao.models.receitas import Receita


class TipoAdicionalProduto(TimeStampedModel):
    nome = models.CharField(max_length=120, unique=True)
    descricao = models.TextField("descrição", blank=True)

    class Meta:
        ordering = ["nome"]
        verbose_name = "tipo de adicional de produto"
        verbose_name_plural = "tipos de adicionais de produto"

    def __str__(self):
        return self.nome

class Produto(ValidatedSaveMixin, TimeStampedModel):
    """Item final vendável, montado a partir de receitas, ingredientes, consumíveis e trabalho.

    Cadeia de formação do preço (ver as ``@property`` abaixo):

    ``custo_componentes`` (receitas + ingredientes + consumíveis) ``+ custo_trabalho``
    ``= subtotal_pre_adicionais``; somando os adicionais percentuais chega-se ao
    ``subtotal_pos_adicionais``; aplicando a ``margem_lucro_percentual`` obtém-se o
    ``preco_sugerido``. O ``preco_venda`` é o sugerido, a menos que haja um
    ``preco_venda_manual``.

    Ao contrário de receita/compra/venda, o produto **pode ser editado livremente
    mesmo depois de vendido** — cada ``VendaItem`` guarda sua própria fotografia
    congelada da composição de custo (``VendaItemCusto``), então alterar o produto
    não distorce o histórico nem os relatórios financeiros.
    """

    nome = models.CharField(max_length=150, unique=True)
    descricao = models.TextField("descrição", blank=True)
    modo_preparo = models.TextField("modo de preparo", blank=True)
    margem_lucro_percentual = models.DecimalField(
        "margem de lucro (%)",
        max_digits=6,
        decimal_places=2,
        default=Decimal("0"),
        help_text="Percentual aplicado após custos e adicionais.",
    )
    preco_venda_manual = models.DecimalField(
        "preço de venda manual",
        max_digits=14,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Opcional. Use quando quiser vender por um preço diferente do sugerido.",
    )
    ativo = models.BooleanField(default=True)
    eh_kit = models.BooleanField(
        "é um kit",
        default=False,
        editable=False,
        help_text="Kit é um conjunto de produtos vendido junto, com preço próprio. "
        "Não tem estoque nem produção próprios: na venda, o estoque sai de cada produto que o compõe.",
    )

    class Meta:
        ordering = ["nome"]
        verbose_name = "produto"
        verbose_name_plural = "produtos"

    @property
    def custo_componentes(self):
        """Custo dos itens que compõem o produto.

        Para um produto comum: receitas + ingredientes + consumíveis. Para um **kit**,
        soma também os produtos componentes (``itens_kit``) — cada um pelo seu custo
        de produção completo (``subtotal_pos_adicionais``) × quantidade, reaproveitando
        toda a cadeia de custo já calculada no produto componente.
        """
        custos = [
            self.receitas,
            self.ingredientes,
            self.consumiveis,
            self.itens_kit,
        ]
        return sum((item.custo for grupo in custos for item in grupo.all()), Decimal("0"))

    @property
    def tem_custo_pendente(self):
        """True se algum componente (receita, ingrediente, consumível ou produto do kit) ainda não tem preço de compra."""
        if any(pr.receita.tem_custo_pendente for pr in self.receitas.all()):
            return True
        if any(pi.ingrediente.tem_custo_pendente for pi in self.ingredientes.all()):
            return True
        if any(pc.consumivel.tem_custo_pendente for pc in self.consumiveis.all()):
            return True
        if any(kp.tem_custo_pendente for kp in self.itens_kit.all()):
            return True
        return False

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
        """Preço efetivo de venda: o manual, se informado; senão o sugerido."""
        return self.preco_venda_manual if self.preco_venda_manual is not None else self.preco_sugerido

    @property
    def foto_principal(self):
        """A foto destacada do produto (a marcada como principal, senão a primeira).

        A ordenação de ``ProdutoFoto`` (``-principal``, ``ordem``, ``id``) garante que
        ``.first()`` devolva a principal quando existir. Usada na grade de cartões da
        lista de produtos e no resumo do formulário.
        """
        return self.fotos.first()

    def __str__(self):
        return self.nome

    def consumo_para_quantidade(self, quantidade):
        """Insumos para produzir ``quantidade`` unidades do produto.

        Retorna ``(receitas, ingredientes, consumiveis)`` como dicionários
        ``{item: quantidade_em_estoque}``. Base do débito de estoque na produção.
        """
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

class ProdutoFoto(TimeStampedModel):
    """Foto de um produto para a vitrine (lista de produtos em cartões).

    Um produto pode ter várias fotos; a marcada como ``principal`` (ou, na falta,
    a de menor ``ordem``) é a que aparece na lista. No ``save``, a imagem enviada é
    redimensionada (lado maior ~1600 px) e gera-se uma ``miniatura`` (~500 px) para
    as listas/cartões, mantendo as páginas leves.
    """

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="fotos")
    imagem = models.ImageField("imagem", upload_to=caminho_foto)
    miniatura = models.ImageField(
        upload_to=caminho_foto_miniatura,
        editable=False,
        null=True,
        blank=True,
    )
    legenda = models.CharField("legenda", max_length=120, blank=True)
    principal = models.BooleanField(
        "foto principal",
        default=False,
        help_text="Marque a foto que deve aparecer na lista de produtos.",
    )
    ordem = models.PositiveIntegerField("ordem", default=0)

    class Meta:
        ordering = ["-principal", "ordem", "id"]
        verbose_name = "foto do produto"
        verbose_name_plural = "fotos do produto"

    def __str__(self):
        return self.legenda or (f"Foto #{self.pk}" if self.pk else "Foto do produto")

    def save(self, *args, **kwargs):
        # Só (re)processa quando há um upload novo (ainda não gravado no storage).
        if self.imagem and not getattr(self.imagem, "_committed", True):
            mini = redimensionar(self.imagem, LADO_MAX_MINIATURA)
            principal = redimensionar(self.imagem, LADO_MAX_PRINCIPAL)
            if principal:
                self.imagem.save(principal[1], principal[0], save=False)
            if mini:
                conteudo, nome = mini
                self.miniatura.save(f"thumb_{nome}", conteudo, save=False)
        super().save(*args, **kwargs)

class ProdutoReceita(ComponenteComCustoMixin, ValidatedSaveMixin, TimeStampedModel):
    """Receita que compõe um produto (ex.: 250 g de massa por unidade do produto)."""

    item_relacionado = "receita"
    unidade_destino_attr = "rendimento_unidade"

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="receitas")
    receita = models.ForeignKey(Receita, on_delete=models.PROTECT, related_name="produtos")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "receita do produto"
        verbose_name_plural = "receitas do produto"
        unique_together = ["produto", "receita"]

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.receita_id:
            self.unidade = self.receita.rendimento_unidade

    def __str__(self):
        return f"{self.receita} em {self.produto}"

class ProdutoIngrediente(ComponenteComCustoMixin, ValidatedSaveMixin, TimeStampedModel):
    """Ingrediente avulso adicionado diretamente ao produto (fora das receitas)."""

    item_relacionado = "ingrediente"
    unidade_destino_attr = "unidade"

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="ingredientes")
    ingrediente = models.ForeignKey(Ingrediente, on_delete=models.PROTECT, related_name="produtos")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.GRAMA)

    class Meta:
        verbose_name = "ingrediente adicional do produto"
        verbose_name_plural = "ingredientes adicionais do produto"
        unique_together = ["produto", "ingrediente"]

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.ingrediente_id:
            self.unidade = self.ingrediente.unidade

    def __str__(self):
        return f"{self.ingrediente} em {self.produto}"

class ProdutoConsumivel(ComponenteComCustoMixin, ValidatedSaveMixin, TimeStampedModel):
    """Consumível (embalagem, etiqueta, etc.) usado por unidade do produto."""

    item_relacionado = "consumivel"
    unidade_destino_attr = "unidade"

    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="consumiveis")
    consumivel = models.ForeignKey(Consumivel, on_delete=models.PROTECT, related_name="produtos")
    quantidade = models.DecimalField(max_digits=12, decimal_places=3)
    unidade = models.CharField(max_length=10, choices=UnidadeMedida.choices, default=UnidadeMedida.UNIDADE)

    class Meta:
        verbose_name = "consumível do produto"
        verbose_name_plural = "consumíveis do produto"
        unique_together = ["produto", "consumivel"]

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.consumivel_id:
            self.unidade = self.consumivel.unidade

    def __str__(self):
        return f"{self.consumivel} em {self.produto}"

class ProdutoTrabalho(ValidatedSaveMixin, TimeStampedModel):
    produto = models.ForeignKey(Produto, on_delete=models.CASCADE, related_name="trabalhos")
    profissional = models.ForeignKey(Profissional, on_delete=models.PROTECT, related_name="produtos")
    horas = models.DecimalField(max_digits=8, decimal_places=2)

    class Meta:
        verbose_name = "mão de obra do produto"
        verbose_name_plural = "mão de obra do produto"

    @property
    def custo(self):
        return (self.profissional.custo_hora or Decimal("0")) * (self.horas or Decimal("0"))

    def clean(self):
        super().clean()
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
        validar_nao_negativo(self.percentual, "percentual", "O percentual não pode ser negativo.")

    def __str__(self):
        return f"{self.tipo} - {self.percentual}%"

class ProdutoKitItem(ValidatedSaveMixin, TimeStampedModel):
    """Produto que compõe um kit, com a quantidade que entra no kit.

    Um kit é um :class:`Produto` com ``eh_kit=True``: vendável como qualquer produto
    (com preço próprio via ``preco_venda_manual`` ou margem), mas **sem estoque nem
    produção próprios** — na venda, o estoque sai dos lotes de cada produto
    componente (ver ``Venda.reservar_estoque_produtos``). O custo do componente
    reaproveita a cadeia de custo do produto (``subtotal_pos_adicionais`` = itens +
    mão de obra + adicionais) multiplicada pela quantidade.
    """

    produto = models.ForeignKey(
        Produto,
        on_delete=models.CASCADE,
        related_name="itens_kit",
        verbose_name="kit",
    )
    produto_componente = models.ForeignKey(
        Produto,
        on_delete=models.PROTECT,
        related_name="usos_em_kits",
        verbose_name="produto",
        help_text="Produto que entra no kit.",
    )
    quantidade = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=Decimal("1"),
        help_text="Quantas unidades deste produto entram no kit.",
    )

    class Meta:
        verbose_name = "produto do kit"
        verbose_name_plural = "produtos do kit"

    def clean(self):
        super().clean()
        validar_positivo(self.quantidade, "quantidade", "A quantidade deve ser maior que zero.")
        if self.produto_componente_id:
            if self.produto_id and self.produto_componente_id == self.produto_id:
                raise ValidationError({"produto_componente": "O kit não pode conter a si mesmo."})
            if self.produto_componente.eh_kit:
                raise ValidationError(
                    {
                        "produto_componente": "Um kit não pode conter outro kit — escolha os "
                        "produtos diretamente para montar este kit."
                    }
                )

    @property
    def custo(self):
        """Custo do componente no kit: custo de produção completo × quantidade."""
        return self.produto_componente.subtotal_pos_adicionais * self.quantidade

    @property
    def tem_custo_pendente(self):
        return self.produto_componente.tem_custo_pendente

    def __str__(self):
        return f"{self.produto_componente} em {self.produto}"

class Kit(Produto):
    """Atalho de administração: um kit é um ``Produto`` com ``eh_kit=True``.

    O proxy dá ao kit uma tela própria no admin (menu "Kits"), com o formulário
    focado na composição por produtos — sem duplicar nada do modelo.
    """

    class Meta:
        proxy = True
        verbose_name = "kit"
        verbose_name_plural = "kits"
