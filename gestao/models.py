"""Modelos de domínio da gestão da Belfiore (massas artesanais).

Visão geral do fluxo de negócio modelado aqui:

1. **Compras**: ingredientes e consumíveis são comprados em *apresentações*
   comerciais (ex.: pacote de 1 kg, caixa com 100 unidades). Cada
   :class:`CompraItem` gera um :class:`LoteIngrediente`/:class:`LoteConsumivel`
   com quantidade convertida para a unidade de estoque, custo unitário e
   validade. A compra mais recente define o ``preco_unitario_atual`` do item.
2. **Receitas**: combinam ingredientes e outras receitas (e mão de obra) para
   render uma quantidade (ex.: 500 g de massa). O custo é calculado a partir do
   ``preco_unitario_atual`` dos ingredientes e do custo das receitas componentes.
3. **Produtos**: somam receitas, ingredientes, consumíveis e trabalho, aplicam
   adicionais percentuais e margem de lucro para chegar ao preço de venda.
4. **Produção**: consome lotes (FEFO — primeiro a vencer, primeiro a sair) e
   gera lotes de receita/produto.
5. **Vendas**: reservam (debitam) lotes de produto quando ficam prontas/entregues
   e estornam quando canceladas.

Regras transversais importantes:

* Todas as quantidades são convertidas para uma **unidade de estoque base** por
  dimensão (massa→g, volume→ml, contagem→un) via :func:`converter_quantidade`.
* Registros que já alimentaram o histórico (lotes consumidos, produções
  processadas, vendas reservadas) ficam **imutáveis** para preservar a
  consistência de saldo e custo — daí os diversos ``tem_uso_historico``.
* Dinheiro e quantidades são sempre :class:`~decimal.Decimal` quantizados para
  evitar erros de ponto flutuante.
"""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from .utils.formatacao import formatar_data_br, formatar_lote
from .utils.imagens import LADO_MAX_MINIATURA, LADO_MAX_PRINCIPAL, redimensionar


def caminho_foto(instance, filename):
    """Organiza os uploads por modelo: ``fotos/<modelo>/<arquivo>``."""
    return f"fotos/{instance._meta.model_name}/{filename}"


def caminho_foto_miniatura(instance, filename):
    """Miniaturas num subdiretório próprio: ``fotos/<modelo>/miniaturas/<arquivo>``."""
    return f"fotos/{instance._meta.model_name}/miniaturas/{filename}"


class TimeStampedModel(models.Model):
    """Base abstrata com data de criação e de última atualização automáticas."""

    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class ValidatedSaveMixin:
    """Garante que ``full_clean()`` (e portanto ``clean()``) rode em todo ``save``.

    O admin do Django valida via formulários, mas criações feitas em código
    (testes, importações, ações) passariam por cima das regras de negócio sem
    este mixin. Use-o em qualquer modelo cujas invariantes estejam no ``clean()``.
    """

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ComFotoMixin:
    """Redimensiona automaticamente os campos de imagem ao salvar.

    Declare ``campos_foto`` como ``{nome_do_campo: lado_maximo_em_px}``. No ``save``,
    cada campo que recebeu um **novo upload** (ainda não gravado no storage) é
    reduzido para caber no lado máximo, mantendo as páginas leves. Campos já
    persistidos não são reprocessados (guarda por ``_committed``), evitando recompressão
    a cada save e laços de gravação.
    """

    campos_foto = {"foto": LADO_MAX_PRINCIPAL}

    def save(self, *args, **kwargs):
        for nome_campo, max_lado in self.campos_foto.items():
            self._processar_campo_foto(nome_campo, max_lado)
        super().save(*args, **kwargs)

    def _processar_campo_foto(self, nome_campo, max_lado):
        field = getattr(self, nome_campo, None)
        # _committed é False só quando um arquivo novo foi atribuído e ainda não salvo.
        if not field or getattr(field, "_committed", True):
            return
        resultado = redimensionar(field, max_lado)
        if resultado is None:
            return
        conteudo, nome = resultado
        field.save(nome, conteudo, save=False)


class ComponenteComCustoMixin:
    """Lógica comum aos itens que compõem receitas e produtos.

    Um "componente" é um vínculo entre um pai (receita ou produto) e um item base
    (ingrediente, consumível ou outra receita) com uma ``quantidade`` numa
    ``unidade`` escolhida pelo usuário. Toda subclasse precisa declarar:

    * ``item_relacionado``: nome do campo FK para o item base (ex.: ``"ingrediente"``).
    * ``unidade_destino_attr``: atributo do item base que indica a unidade de
      estoque desse item (``"unidade"`` para ingredientes/consumíveis,
      ``"rendimento_unidade"`` para receitas).

    A partir disso, centraliza a conversão para a unidade de estoque e o cálculo
    de custo proporcional, evitando repetir essa regra em cada modelo de vínculo.
    """

    item_relacionado = None
    unidade_destino_attr = None

    @property
    def _item_base(self):
        return getattr(self, self.item_relacionado)

    @property
    def _unidade_destino(self):
        return getattr(self._item_base, self.unidade_destino_attr)

    @property
    def quantidade_em_estoque(self):
        """Quantidade do componente convertida para a unidade de estoque do item base."""
        return converter_quantidade(self.quantidade or Decimal("0"), self.unidade, self._unidade_destino)

    @property
    def custo(self):
        """Custo do componente: preço/custo unitário do item base × quantidade em estoque."""
        return self._item_base.custo_para_quantidade(self.quantidade_em_estoque)

    @property
    def tem_custo_pendente(self):
        """True se o item base desta linha ainda não tem preço de compra registrado."""
        return getattr(self._item_base, "tem_custo_pendente", False)


QUANTIDADE_ESTOQUE = Decimal("0.001")
CASAS_DECIMAIS_DINHEIRO = Decimal("0.000001")

# O custo de referência de ingredientes/consumíveis (preco_unitario_atual) é a média do
# custo por unidade de estoque das últimas N compras do item. Usar uma média (em vez do
# preço da última compra) evita que uma única compra atípica distorça o custo, e limitar
# às mais recentes evita que preços antigos/defasados contribuam para receitas e produtos.
COMPRAS_PARA_PRECO_MEDIO = 3


def quantizar_quantidade(valor):
    """Arredonda quantidades de estoque para 3 casas decimais (precisão de grama/ml)."""
    return Decimal(valor or "0").quantize(QUANTIDADE_ESTOQUE, rounding=ROUND_HALF_UP)


def quantizar_dinheiro(valor):
    """Arredonda valores monetários para 6 casas (mantém centavos de custo unitário sem perda)."""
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
    """Converte uma quantidade entre unidades da mesma dimensão (massa, volume ou contagem).

    Ex.: ``converter_quantidade(1, "kg", "g") == 1000``. Unidades de dimensões
    diferentes (ex.: kg e ml) não são conversíveis e levantam ``ValidationError``.
    """
    quantidade = Decimal(quantidade or "0")
    if unidade_origem == unidade_destino:
        return quantidade

    origem = FATORES_CONVERSAO.get(unidade_origem)
    destino = FATORES_CONVERSAO.get(unidade_destino)
    if not origem or not destino or origem[0] != destino[0]:
        raise ValidationError(f"Unidades incompatíveis: {unidade_origem} e {unidade_destino}.")

    return quantidade * origem[1] / destino[1]


def unidade_base_para_unidades(unidades):
    """Escolhe a unidade de estoque base para um item a partir das unidades de suas apresentações.

    Todas as apresentações de um item precisam pertencer à mesma dimensão. A unidade
    base é a menor da dimensão (g para massa, ml para volume, un para contagem), de
    forma que o estoque seja sempre guardado na granularidade mais fina possível.
    """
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
        if self.ingrediente_apresentacao:
            LoteIngrediente.atualizar_por_item_compra(self)
        elif self.consumivel_apresentacao:
            LoteConsumivel.atualizar_por_item_compra(self)

    def __str__(self):
        item = self.apresentacao or self.item
        unidade = self.item.unidade if self.item else ""
        return f"{item} - {self.quantidade} {unidade}"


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


def atualizar_lote_por_item_compra(modelo_lote, compra_item, item_field_name, data_validade):
    """Cria ou sincroniza o lote vinculado a um item de compra.

    Em edição, ajusta o saldo pelo delta entre a nova e a antiga quantidade inicial,
    recusando a alteração se isso deixaria o saldo negativo (parte do lote já foi
    consumida). Mantém custo, validade e identificador alinhados ao item de compra.
    """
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
    """Debita ``quantidade`` dos lotes seguindo FEFO (primeiro a vencer, primeiro a sair).

    Considera apenas lotes com saldo positivo e ainda válidos em ``data_referencia``.
    Retorna a lista de ``(lote, quantidade_usada)`` efetivamente debitada. Se o saldo
    total não cobrir a quantidade, levanta ``ValidationError`` (sem persistir débito
    parcial — a operação roda dentro de transação no chamador).
    """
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
    """Verifica (sem debitar) se há saldo válido suficiente; senão levanta ``ValidationError``."""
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
    """Debita lotes (FEFO) para cada item e registra os consumos vinculados à produção."""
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
