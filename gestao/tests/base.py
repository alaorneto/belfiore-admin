"""Base e fábricas compartilhadas pelos testes (ver pacote ``gestao.tests``)."""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from importlib import import_module
from io import BytesIO
import json
import shutil
import tempfile

from django.conf import settings
from django.contrib import admin as django_admin
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import formats, timezone
from PIL import Image

from gestao.admin import (
    CompraItemAdminForm,
    DecimalInput,
    PerdaEstoqueAdminForm,
    ProdutoAdmin,
    ProdutoReceitaInline,
    unidade_automatica_view,
)
from gestao.services.dashboard import dashboard_context, intervalo_mes
from gestao.services.estoque import detalhe_estoque, linhas_estoque, movimentos_estoque
from gestao.services.relatorios import distribuicao_receita_por_componente
from gestao.utils.formatacao import formatar_lote, formatar_numero, formatar_quantidade
from gestao.models import (
    ApresentacaoConsumivel,
    ApresentacaoIngrediente,
    CategoriaConsumivel,
    CategoriaIngrediente,
    Cliente,
    Compra,
    CompraItem,
    Consumivel,
    FormaPagamento,
    Fornecedor,
    Ingrediente,
    Kit,
    LoteIngrediente,
    LoteProduto,
    LoteReceita,
    PerdaEstoque,
    Produto,
    ProdutoAdicionalPercentual,
    ProdutoConsumivel,
    ProdutoFoto,
    ProdutoIngrediente,
    ProdutoKitItem,
    ProdutoReceita,
    ProdutoTrabalho,
    ProducaoProduto,
    ProducaoReceita,
    ProducaoReceitaConsumoReceita,
    Profissional,
    Receita,
    ReceitaIngrediente,
    ReceitaReceita,
    ReceitaTrabalho,
    ReservaVendaProduto,
    StatusVenda,
    TipoAdicionalProduto,
    UnidadeMedida,
    Venda,
    VendaItem,
    VendaItemAdicionalCusto,
    VendaItemCusto,
)

categorias_migration = import_module("gestao.migrations.0001_initial")
categorias_consumiveis_migration = categorias_migration


def preco_unitario(preco_total, quantidade):
    return (Decimal(preco_total) / quantidade).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)

def as_date(value):
    if value is None or isinstance(value, date):
        return value
    return date.fromisoformat(value)

class GestaoBaseTestCase(TestCase):
    def setUp(self):
        self.fornecedor = Fornecedor.objects.create(identificador="FOR-001", nome="Fornecedor teste")
        self.categoria_ingrediente, _ = CategoriaIngrediente.objects.get_or_create(nome="Farinhas")
        self.categoria_consumivel, _ = CategoriaConsumivel.objects.get_or_create(nome="Embalagens")
        self.farinha = Ingrediente.objects.create(
            nome="Farinha 00",
            categoria=self.categoria_ingrediente,
            unidade=UnidadeMedida.GRAMA,
            quantidade_por_item=Decimal("1"),
            unidade_por_item=UnidadeMedida.GRAMA,
        )
        self.farinha_apresentacao = ApresentacaoIngrediente.objects.create(
            ingrediente=self.farinha,
            nome="grama",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.GRAMA,
        )
        self.ovo = Ingrediente.objects.create(
            nome="Ovo",
            categoria=self.categoria_ingrediente,
            unidade=UnidadeMedida.UNIDADE,
            quantidade_por_item=Decimal("1"),
            unidade_por_item=UnidadeMedida.UNIDADE,
        )
        self.ovo_apresentacao = ApresentacaoIngrediente.objects.create(
            ingrediente=self.ovo,
            nome="unidade",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.UNIDADE,
        )
        self.caixa = Consumivel.objects.create(
            nome="Caixa pequena",
            categoria=self.categoria_consumivel,
            unidade=UnidadeMedida.UNIDADE,
            quantidade_por_item=Decimal("1"),
            unidade_por_item=UnidadeMedida.UNIDADE,
        )
        self.caixa_apresentacao = ApresentacaoConsumivel.objects.create(
            consumivel=self.caixa,
            nome="unidade",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.UNIDADE,
        )
        self.cliente = Cliente.objects.create(nome="Cliente teste", email="cliente@example.com")

    def compra(self, data="2026-03-01"):
        return Compra.objects.create(fornecedor=self.fornecedor, data_aquisicao=as_date(data))

    def comprar_ingrediente(self, ingrediente, quantidade, preco_total, validade, data="2026-03-01", lote=""):
        quantidade = Decimal(quantidade)
        apresentacao = ingrediente if isinstance(ingrediente, ApresentacaoIngrediente) else ingrediente.apresentacoes.first()
        return CompraItem.objects.create(
            compra=self.compra(data),
            ingrediente_apresentacao=apresentacao,
            quantidade=quantidade,
            preco_unitario=preco_unitario(preco_total, quantidade),
            identificador_lote=lote,
            data_validade=as_date(validade),
        )

    def comprar_consumivel(self, consumivel, quantidade, preco_total, validade=None, data="2026-03-01", lote=""):
        quantidade = Decimal(quantidade)
        apresentacao = consumivel if isinstance(consumivel, ApresentacaoConsumivel) else consumivel.apresentacoes.first()
        return CompraItem.objects.create(
            compra=self.compra(data),
            consumivel_apresentacao=apresentacao,
            quantidade=quantidade,
            preco_unitario=preco_unitario(preco_total, quantidade),
            identificador_lote=lote,
            data_validade=as_date(validade),
        )

    def criar_produto(self):
        receita = Receita.objects.create(
            nome="Massa base",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        produto = Produto.objects.create(nome="Ravioli", margem_lucro_percentual=Decimal("50"))
        ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("250"))
        ProdutoConsumivel.objects.create(produto=produto, consumivel=self.caixa, quantidade=Decimal("1"))
        return produto

    def produzir_receita_do_produto(self, produto, quantidade="500", data="2026-03-10", validade="2026-03-20"):
        produto_receita = produto.receitas.select_related("receita").get()
        execucoes = Decimal(quantidade) / produto_receita.receita.rendimento_quantidade
        return ProducaoReceita.objects.create(
            receita=produto_receita.receita,
            quantidade=execucoes,
            data_producao=as_date(data),
            data_validade=as_date(validade),
        )

    # --- Fábricas nomeadas (valores declarados no parâmetro) ---

    def ingrediente_sem_compra(self, nome="Item sem compra"):
        """Ingrediente com forma de compra mas **sem nenhuma compra** registrada →
        `preco_unitario_atual` == 0 → `tem_custo_pendente`."""
        ingrediente = Ingrediente.objects.create(nome=nome, categoria=self.categoria_ingrediente)
        ApresentacaoIngrediente.objects.create(
            ingrediente=ingrediente, nome="g", quantidade=Decimal("1"), unidade=UnidadeMedida.GRAMA
        )
        return ingrediente

    def profissional(self, nome="Cozinha", custo_hora="30.00"):
        return Profissional.objects.create(nome=nome, custo_hora=Decimal(custo_hora))

def imagem_em_memoria(nome="foto.jpg", tamanho=(1200, 900), cor=(200, 120, 60)):
    """Gera uma imagem JPEG em memória para usar como upload nos testes."""
    buffer = BytesIO()
    Image.new("RGB", tamanho, cor).save(buffer, format="JPEG")
    buffer.seek(0)
    return SimpleUploadedFile(nome, buffer.read(), content_type="image/jpeg")
