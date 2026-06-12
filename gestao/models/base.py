"""Infraestrutura compartilhada dos modelos: mixins, validadores, conversões de
unidade, enums e funções de estoque agnósticas de modelo. Ver pacote ``gestao.models``."""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from gestao.utils.formatacao import formatar_data_br, formatar_lote
from gestao.utils.imagens import LADO_MAX_MINIATURA, LADO_MAX_PRINCIPAL, redimensionar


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
