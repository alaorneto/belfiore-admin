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

from .admin import (
    CompraItemAdminForm,
    DecimalInput,
    PerdaEstoqueAdminForm,
    ProdutoAdmin,
    ProdutoReceitaInline,
    unidade_automatica_view,
)
from .services.dashboard import dashboard_context, intervalo_mes
from .services.estoque import detalhe_estoque, linhas_estoque, movimentos_estoque
from .services.relatorios import distribuicao_receita_por_componente
from .utils.formatacao import formatar_lote, formatar_numero, formatar_quantidade
from .models import (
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


class DadosIniciaisTests(TestCase):
    def test_lista_de_categorias_iniciais_de_ingredientes(self):
        self.assertEqual(categorias_migration.CATEGORIAS_INGREDIENTES, [
            "Secos e Mercearia",
            "Ovos e Laticínios",
            "Óleos e Temperos",
            "Frios e Embutidos",
            "Carnes e Charcutaria",
            "Hortifruti / Frutas",
            "Hortifruti / Legumes",
            "Hortifruti / Verduras",
            "Hortifruti / Temperos Frescos",
            "Bebidas e Adega",
        ])

    def test_lista_de_categorias_iniciais_de_consumiveis(self):
        self.assertEqual(categorias_consumiveis_migration.CATEGORIAS_CONSUMIVEIS, [
            "Descartáveis",
            "Embalagens",
            "Sacos e sacolas",
            "Panfletos",
        ])


class PrecificacaoTests(GestaoBaseTestCase):
    def test_preco_atual_usa_media_das_ultimas_compras_e_cria_lotes(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-04-10", data="2026-01-10")
        self.comprar_ingrediente(self.farinha, "1000", "14.00", "2026-04-20", data="2026-02-10")
        self.comprar_consumivel(self.caixa, "10", "8.00")

        self.farinha.refresh_from_db()
        self.caixa.refresh_from_db()

        # Média das duas compras existentes: (0,010 + 0,014) / 2 = 0,012 por grama.
        self.assertEqual(self.farinha.preco_unitario_atual, Decimal("0.012000"))
        self.assertEqual(str(self.farinha.ultima_compra_em), "2026-02-10")
        self.assertEqual(self.farinha.lotes.count(), 2)
        self.assertEqual(self.caixa.preco_unitario_atual, Decimal("0.8000"))
        self.assertEqual(self.caixa.lotes.get().quantidade_disponivel, Decimal("10.000"))

    def test_preco_medio_considera_apenas_as_tres_compras_mais_recentes(self):
        # Compra antiga e cara que deve ser descartada (fora das 3 mais recentes).
        self.comprar_ingrediente(self.farinha, "1000", "100.00", "2026-12-01", data="2026-01-01")
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01", data="2026-02-01")
        self.comprar_ingrediente(self.farinha, "1000", "12.00", "2026-12-01", data="2026-03-01")
        self.comprar_ingrediente(self.farinha, "1000", "14.00", "2026-12-01", data="2026-04-01")

        self.farinha.refresh_from_db()

        # Média das 3 últimas: (0,010 + 0,012 + 0,014) / 3 = 0,012 (a compra de 0,100 é ignorada).
        self.assertEqual(self.farinha.preco_unitario_atual, Decimal("0.012000"))
        self.assertEqual(str(self.farinha.ultima_compra_em), "2026-04-01")

    def test_item_de_compra_calcula_total_a_partir_do_preco_unitario_e_copia_identificador_de_lote(self):
        item = self.comprar_ingrediente(
            self.farinha,
            "12.500",
            "31.25",
            "2026-04-10",
            lote="FAR-0426-A",
        )

        self.assertEqual(item.preco_unitario, Decimal("2.5"))
        self.assertEqual(item.total, Decimal("31.25"))
        self.assertEqual(item.lote_ingrediente.identificador_lote, "FAR-0426-A")

    def test_compra_converte_quantidade_comprada_para_quantidade_de_estoque(self):
        farinha_trigo = Ingrediente.objects.create(
            nome="Farinha de trigo",
            categoria=self.categoria_ingrediente,
        )
        farinha_1kg = ApresentacaoIngrediente.objects.create(
            ingrediente=farinha_trigo,
            nome="pacote de 1kg",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.QUILO,
        )

        item = CompraItem.objects.create(
            compra=self.compra(),
            ingrediente_apresentacao=farinha_1kg,
            quantidade=Decimal("3"),
            preco_unitario=Decimal("8.5000"),
            data_validade=as_date("2026-04-01"),
        )

        self.assertEqual(item.total, Decimal("25.50"))
        self.assertEqual(item.quantidade_estoque, Decimal("3000.000"))
        self.assertEqual(item.lote_ingrediente.quantidade_disponivel, Decimal("3000.000"))
        farinha_trigo.refresh_from_db()
        self.assertEqual(farinha_trigo.unidade, UnidadeMedida.GRAMA)
        self.assertEqual(farinha_trigo.preco_unitario_atual, Decimal("0.008500"))

    def test_preco_unitario_de_estoque_preserva_seis_casas_decimais_para_valores_pequenos(self):
        farinha_trigo = Ingrediente.objects.create(
            nome="Farinha de trigo comum",
            categoria=self.categoria_ingrediente,
        )
        pacote_5kg = ApresentacaoIngrediente.objects.create(
            ingrediente=farinha_trigo,
            nome="pacote de 5kg",
            quantidade=Decimal("5"),
            unidade=UnidadeMedida.QUILO,
        )

        item = CompraItem.objects.create(
            compra=self.compra(),
            ingrediente_apresentacao=pacote_5kg,
            quantidade=Decimal("2"),
            preco_unitario=Decimal("18.990000"),
            data_validade=as_date("2026-04-01"),
        )

        farinha_trigo.refresh_from_db()
        self.assertEqual(item.total, Decimal("37.980000"))
        self.assertEqual(item.quantidade_estoque, Decimal("10000.000"))
        self.assertEqual(farinha_trigo.preco_unitario_atual, Decimal("0.003798"))

    def test_alterar_preco_de_compra_com_custo_fracionado_atualiza_lote_sem_erro(self):
        pacote_com_30 = ApresentacaoIngrediente.objects.create(
            ingrediente=self.ovo,
            nome="pacote com 30",
            quantidade=Decimal("30"),
            unidade=UnidadeMedida.PACOTE,
        )
        item = CompraItem.objects.create(
            compra=self.compra(),
            ingrediente_apresentacao=pacote_com_30,
            quantidade=Decimal("1"),
            preco_unitario=Decimal("4.000000"),
            data_validade=as_date("2026-04-01"),
        )

        item.preco_unitario = Decimal("3.990000")
        item.save()

        item.lote_ingrediente.refresh_from_db()
        self.ovo.refresh_from_db()
        self.assertEqual(item.quantidade_estoque, Decimal("30.000"))
        self.assertEqual(item.custo_unitario_estoque, Decimal("0.133000"))
        self.assertEqual(item.lote_ingrediente.custo_unitario, Decimal("0.133000"))
        self.assertEqual(self.ovo.preco_unitario_atual, Decimal("0.133000"))

    def test_apresentacoes_identificam_o_mesmo_ingrediente_em_formatos_de_compra_diferentes(self):
        farinha_trigo = Ingrediente.objects.create(
            nome="Farinha de trigo",
            categoria=self.categoria_ingrediente,
        )
        pacote_1kg = ApresentacaoIngrediente.objects.create(
            ingrediente=farinha_trigo,
            nome="pacote de 1kg",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.QUILO,
        )
        pacote_5kg = ApresentacaoIngrediente.objects.create(
            ingrediente=farinha_trigo,
            nome="pacote de 5kg",
            quantidade=Decimal("5"),
            unidade=UnidadeMedida.QUILO,
        )

        self.assertEqual(str(pacote_1kg), "Farinha de trigo (pacote de 1kg)")
        self.assertEqual(str(pacote_5kg), "Farinha de trigo (pacote de 5kg)")
        self.assertEqual(pacote_5kg.quantidade_estoque_para_compra(Decimal("2")), Decimal("10000.000"))

    def test_apresentacao_em_pacote_de_item_unitario_converte_para_unidades(self):
        ovos = Ingrediente.objects.create(
            nome="Ovos",
            categoria=self.categoria_ingrediente,
        )
        pacote_com_30 = ApresentacaoIngrediente.objects.create(
            ingrediente=ovos,
            nome="pacote com 30",
            quantidade=Decimal("30"),
            unidade=UnidadeMedida.PACOTE,
        )

        ovos.refresh_from_db()
        self.assertEqual(ovos.unidade, UnidadeMedida.UNIDADE)
        self.assertEqual(pacote_com_30.quantidade_estoque_para_compra(Decimal("1")), Decimal("30.000"))
        self.assertEqual(pacote_com_30.quantidade_estoque_para_compra(Decimal("2")), Decimal("60.000"))

    def test_excluir_apresentacoes_libera_nova_dimensao_de_unidade(self):
        ingrediente = Ingrediente.objects.create(
            nome="Ingrediente unidade flexivel",
            categoria=self.categoria_ingrediente,
        )
        pacote = ApresentacaoIngrediente.objects.create(
            ingrediente=ingrediente,
            nome="pacote com 10",
            quantidade=Decimal("10"),
            unidade=UnidadeMedida.PACOTE,
        )
        ingrediente.refresh_from_db()
        self.assertEqual(ingrediente.unidade, UnidadeMedida.UNIDADE)

        pacote.delete()
        litro = ApresentacaoIngrediente.objects.create(
            ingrediente=ingrediente,
            nome="garrafa de 1l",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.LITRO,
        )

        ingrediente.refresh_from_db()
        self.assertEqual(ingrediente.unidade, UnidadeMedida.MILILITRO)
        self.assertEqual(litro.quantidade_estoque_para_compra(Decimal("2")), Decimal("2000.000"))

    def test_apresentacao_usada_em_compra_nao_pode_ser_excluida(self):
        item = self.comprar_ingrediente(self.ovo_apresentacao, "10", "20.00", "2026-04-01")

        with self.assertRaises(ProtectedError):
            item.ingrediente_apresentacao.delete()

        self.assertTrue(ApresentacaoIngrediente.objects.filter(pk=self.ovo_apresentacao.pk).exists())

    def test_pode_adicionar_nova_apresentacao_em_ingrediente_com_apresentacao_ja_usada(self):
        self.comprar_ingrediente(self.farinha_apresentacao, "1000", "20.00", "2026-04-01")

        pacote = ApresentacaoIngrediente.objects.create(
            ingrediente=self.farinha,
            nome="pacote de 1kg",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.QUILO,
        )

        self.assertEqual(pacote.ingrediente, self.farinha)
        self.assertEqual(self.farinha.apresentacoes.count(), 2)

    def test_pode_adicionar_nova_apresentacao_em_consumivel_com_apresentacao_ja_usada(self):
        self.comprar_consumivel(self.caixa_apresentacao, "10", "10.00", "2026-04-01")

        caixa_com_50 = ApresentacaoConsumivel.objects.create(
            consumivel=self.caixa,
            nome="caixa com 50",
            quantidade=Decimal("50"),
            unidade=UnidadeMedida.UNIDADE,
        )

        self.assertEqual(caixa_com_50.consumivel, self.caixa)
        self.assertEqual(self.caixa.apresentacoes.count(), 2)

    def test_apresentacao_usada_em_compra_nao_pode_ser_alterada(self):
        self.comprar_ingrediente(self.farinha_apresentacao, "1000", "20.00", "2026-04-01")

        self.farinha_apresentacao.nome = "grama revisada"

        with self.assertRaises(ValidationError):
            self.farinha_apresentacao.save()

    def test_apresentacao_de_consumivel_usada_em_compra_nao_pode_ser_alterada_ou_excluida(self):
        item = self.comprar_consumivel(self.caixa_apresentacao, "10", "10.00", "2026-04-01")

        item.consumivel_apresentacao.quantidade = Decimal("2")
        with self.assertRaises(ValidationError):
            item.consumivel_apresentacao.save()

        with self.assertRaises(ProtectedError):
            item.consumivel_apresentacao.delete()

    def test_apresentacao_de_ingrediente_bloqueia_unidade_incompativel(self):
        farinha_trigo = Ingrediente.objects.create(
            nome="Farinha de trigo para compatibilidade",
            categoria=self.categoria_ingrediente,
        )
        ApresentacaoIngrediente.objects.create(
            ingrediente=farinha_trigo,
            nome="pacote de 1kg",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.QUILO,
        )

        with self.assertRaises(ValidationError):
            ApresentacaoIngrediente.objects.create(
                ingrediente=farinha_trigo,
                nome="garrafa de 1l",
                quantidade=Decimal("1"),
                unidade=UnidadeMedida.LITRO,
            )

    def test_apresentacao_de_consumivel_bloqueia_unidade_incompativel(self):
        embalagem = Consumivel.objects.create(
            nome="Embalagem para compatibilidade",
            categoria=self.categoria_consumivel,
        )
        ApresentacaoConsumivel.objects.create(
            consumivel=embalagem,
            nome="caixa com 100 unidades",
            quantidade=Decimal("100"),
            unidade=UnidadeMedida.UNIDADE,
        )

        with self.assertRaises(ValidationError):
            ApresentacaoConsumivel.objects.create(
                consumivel=embalagem,
                nome="pacote de 1kg",
                quantidade=Decimal("1"),
                unidade=UnidadeMedida.QUILO,
            )


class CompraItemAdminFormTests(GestaoBaseTestCase):
    def test_form_de_compra_mantem_apenas_ingrediente_quando_tipo_for_ingrediente(self):
        form = CompraItemAdminForm(data={
            "compra": self.compra().id,
            "tipo_item": CompraItemAdminForm.TIPO_INGREDIENTE,
            "ingrediente_apresentacao": self.farinha_apresentacao.id,
            "consumivel_apresentacao": self.caixa_apresentacao.id,
            "identificador_lote": "FAR-001",
            "quantidade": "10.000",
            "preco_unitario": "0.5000",
            "data_validade": "2026-04-01",
        })

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["ingrediente_apresentacao"], self.farinha_apresentacao)
        self.assertIsNone(form.cleaned_data["consumivel_apresentacao"])

    def test_form_de_compra_exige_consumivel_quando_tipo_for_consumivel(self):
        form = CompraItemAdminForm(data={
            "compra": self.compra().id,
            "tipo_item": CompraItemAdminForm.TIPO_CONSUMIVEL,
            "quantidade": "10.000",
            "preco_unitario": "0.5000",
            "data_validade": "2026-04-01",
        })

        self.assertFalse(form.is_valid())
        self.assertIn("consumivel_apresentacao", form.errors)

    def test_compra_de_ingrediente_exige_validade_e_nao_aceita_validade_antes_da_compra(self):
        with self.assertRaises(ValidationError):
            self.comprar_ingrediente(self.farinha, "1000", "10.00", None)

        with self.assertRaises(ValidationError):
            self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-02-28", data="2026-03-01")

        item = self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-03-01", data="2026-03-01")
        self.assertEqual(str(item.lote_ingrediente.data_validade), "2026-03-01")

    def test_custo_de_produto_combina_receita_consumivel_trabalho_adicionais_e_margem(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "10", "10.00")

        produto = self.criar_produto()
        profissional = Profissional.objects.create(nome="Cozinha", custo_hora=Decimal("30.00"))
        ReceitaTrabalho.objects.create(
            receita=produto.receitas.get().receita,
            profissional=profissional,
            horas=Decimal("0.25"),
        )
        ProdutoTrabalho.objects.create(produto=produto, profissional=profissional, horas=Decimal("0.50"))
        tipo_adicional = TipoAdicionalProduto.objects.create(nome="Perdas")
        ProdutoAdicionalPercentual.objects.create(produto=produto, tipo=tipo_adicional, percentual=Decimal("10"))

        self.assertEqual(produto.receitas.get().receita.custo_trabalho, Decimal("7.5000"))
        self.assertEqual(produto.custo_componentes, Decimal("9.75000"))
        self.assertEqual(produto.custo_trabalho, Decimal("15.0000"))
        self.assertEqual(produto.subtotal_pre_adicionais, Decimal("24.75000"))
        self.assertEqual(produto.total_adicionais, Decimal("2.47500"))
        self.assertEqual(produto.preco_sugerido, Decimal("40.837500"))


class ReceitaUnidadeTests(GestaoBaseTestCase):
    def test_ingrediente_da_receita_usa_unidade_base_do_ingrediente(self):
        receita = Receita.objects.create(
            nome="Omelete",
            rendimento_quantidade=Decimal("1"),
            rendimento_unidade=UnidadeMedida.UNIDADE,
        )

        item = ReceitaIngrediente.objects.create(
            receita=receita,
            ingrediente=self.ovo,
            quantidade=Decimal("2"),
            unidade=UnidadeMedida.GRAMA,
        )

        self.assertEqual(item.unidade, UnidadeMedida.UNIDADE)
        self.assertEqual(item.quantidade_em_estoque, Decimal("2.000"))

    def test_receita_componente_usa_unidade_de_rendimento_da_receita_base(self):
        massa = Receita.objects.create(
            nome="Massa componente",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ravioli = Receita.objects.create(
            nome="Ravioli com componente",
            rendimento_quantidade=Decimal("10"),
            rendimento_unidade=UnidadeMedida.UNIDADE,
        )

        item = ReceitaReceita.objects.create(
            receita=ravioli,
            receita_base=massa,
            quantidade=Decimal("250"),
            unidade=UnidadeMedida.LITRO,
        )

        self.assertEqual(item.unidade, UnidadeMedida.GRAMA)
        self.assertEqual(item.quantidade_em_estoque, Decimal("250.000"))

    def test_componentes_do_produto_usam_unidades_automaticas_dos_itens(self):
        massa = Receita.objects.create(
            nome="Massa para produto",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        produto = Produto.objects.create(nome="Produto com unidades automaticas")

        receita_item = ProdutoReceita.objects.create(
            produto=produto,
            receita=massa,
            quantidade=Decimal("250"),
            unidade=UnidadeMedida.LITRO,
        )
        ingrediente_item = ProdutoIngrediente.objects.create(
            produto=produto,
            ingrediente=self.ovo,
            quantidade=Decimal("2"),
            unidade=UnidadeMedida.GRAMA,
        )
        consumivel_item = ProdutoConsumivel.objects.create(
            produto=produto,
            consumivel=self.caixa,
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.LITRO,
        )

        self.assertEqual(receita_item.unidade, UnidadeMedida.GRAMA)
        self.assertEqual(ingrediente_item.unidade, UnidadeMedida.UNIDADE)
        self.assertEqual(consumivel_item.unidade, UnidadeMedida.UNIDADE)
        self.assertEqual(receita_item.quantidade_em_estoque, Decimal("250.000"))
        self.assertEqual(ingrediente_item.quantidade_em_estoque, Decimal("2.000"))
        self.assertEqual(consumivel_item.quantidade_em_estoque, Decimal("1.000"))

    def test_produto_tem_modo_de_preparo(self):
        produto = Produto.objects.create(nome="Produto com preparo", modo_preparo="Assar e finalizar.")

        produto.refresh_from_db()
        self.assertEqual(produto.modo_preparo, "Assar e finalizar.")


class ReceitaAdminPreviewTests(GestaoBaseTestCase):
    def resposta_preview(self, tipo, pk, quantidade):
        request = RequestFactory().get("/", {"quantidade": quantidade})
        response = unidade_automatica_view(request, tipo, pk)
        return json.loads(response.content)

    def test_preview_de_ingrediente_retorna_unidade_e_custo_formatado(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")

        resposta = self.resposta_preview("ingrediente", self.farinha.pk, "40")

        self.assertEqual(resposta["unidade"], "g")
        self.assertEqual(resposta["custo"], "R$ 0,80")

    def test_preview_de_consumivel_retorna_unidade_e_custo_formatado(self):
        self.comprar_consumivel(self.caixa, "10", "10.00", "2027-01-01")

        resposta = self.resposta_preview("consumivel", self.caixa.pk, "2")

        self.assertEqual(resposta["unidade"], "un")
        self.assertEqual(resposta["custo"], "R$ 2,00")

    def test_preview_de_receita_componente_retorna_unidade_e_custo_formatado(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        massa = Receita.objects.create(
            nome="Massa preview",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=massa, ingrediente=self.farinha, quantidade=Decimal("500"))

        resposta = self.resposta_preview("receita", massa.pk, "250")

        self.assertEqual(resposta["unidade"], "g")
        self.assertEqual(resposta["custo"], "R$ 5,00")

    def test_preview_de_trabalho_aceita_decimal_brasileiro(self):
        profissional = Profissional.objects.create(nome="Cozinha", custo_hora=Decimal("30.00"))

        resposta = self.resposta_preview("profissional", profissional.pk, "1,5")

        self.assertEqual(resposta["unidade"], "h")  # mão de obra é medida em horas
        self.assertEqual(resposta["custo"], "R$ 45,00")


class FormatacaoVisualTests(TestCase):
    def test_formatacao_numerica_usa_duas_casas_e_agrupa_milhoes(self):
        self.assertEqual(formatar_numero(Decimal("2000000")), "2.000.000,00")
        self.assertEqual(formatar_numero(Decimal("2000.005")), "2.000,01")

    def test_quantidade_converte_gramas_e_mililitros_para_unidade_superior(self):
        self.assertEqual(formatar_quantidade(Decimal("2000000"), UnidadeMedida.GRAMA), "2.000,00 kg")
        self.assertEqual(formatar_quantidade(Decimal("1500"), UnidadeMedida.MILILITRO), "1,50 L")
        self.assertEqual(formatar_quantidade(Decimal("30"), UnidadeMedida.UNIDADE), "30,00 un")

    def test_widget_decimal_do_admin_limita_exibicao_a_duas_casas(self):
        self.assertEqual(DecimalInput().format_value(Decimal("3.000")), "3,00")
        self.assertEqual(DecimalInput().format_value(Decimal("1234.567")), "1.234,57")

    def test_lote_com_hashtag_usa_seis_digitos(self):
        class LoteFake:
            def __init__(self, pk, identificador_lote=""):
                self.pk = pk
                self.identificador_lote = identificador_lote

        self.assertEqual(formatar_lote(LoteFake(7)), "#000007")
        self.assertEqual(formatar_lote(LoteFake(7, "#12")), "#000012")
        self.assertEqual(formatar_lote(LoteFake(7, "FAR-01")), "#000001")
        self.assertEqual(formatar_lote(LoteFake(42, "LOTE-ABC")), "#000042")


class AdminEndpointTests(GestaoBaseTestCase):
    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="senha-segura",
        )
        self.client.force_login(self.usuario)

    def test_dashboard_do_admin_responde_e_mostra_metricas_principais(self):
        response = self.client.get(reverse("gestao_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Painel")
        self.assertNotContains(response, "Dashboard")
        self.assertContains(response, "Compras no mês")
        self.assertContains(response, "Receita de vendas")
        self.assertContains(response, "Margem de lucro")

    def test_changelists_registradas_no_admin_responderem_sem_erro(self):
        for model in django_admin.site._registry:
            url = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_add_views_registradas_no_admin_responderem_sem_erro(self):
        request = RequestFactory().get("/")
        request.user = self.usuario
        for model, model_admin in django_admin.site._registry.items():
            if not model_admin.has_add_permission(request):
                continue
            url = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_add")
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertIn(response.status_code, [200, 302])

    def test_endpoints_customizados_de_estoque_e_unidade_responderem(self):
        self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")

        painel = self.client.get(reverse("gestao_estoque_painel"))
        detalhe = self.client.get(reverse("gestao_estoque_detalhe", args=["ingrediente", self.farinha.pk]))
        unidade = self.client.get(reverse("gestao_unidade_automatica", args=["ingrediente", self.farinha.pk]), {"quantidade": "10"})
        invalido = self.client.get(reverse("gestao_estoque_detalhe", args=["invalido", self.farinha.pk]))

        self.assertEqual(painel.status_code, 200)
        self.assertEqual(detalhe.status_code, 200)
        self.assertEqual(unidade.status_code, 200)
        self.assertEqual(invalido.status_code, 404)
        self.assertEqual(json.loads(unidade.content)["unidade"], "g")
        self.assertContains(painel, 'role="tab"')
        self.assertContains(painel, "Produtos")
        self.assertContains(painel, "Receitas")

    def test_lista_de_receitas_une_rendimento_e_oculta_custo_por_unidade(self):
        Receita.objects.create(
            nome="Receita para lista",
            rendimento_quantidade=Decimal("1500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )

        response = self.client.get(reverse("admin:gestao_receita_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rendimento")
        self.assertContains(response, "1,50")
        self.assertContains(response, "kg")
        self.assertNotContains(response, "Rendimento unidade")
        self.assertNotContains(response, "Custo por unidade de rendimento")

    def test_lista_de_produtos_mostra_preco_de_venda_calculado(self):
        # Regressão: a vitrine de produtos (grade de cartões) deve exibir o preço de venda
        # calculado a partir dos custos dos componentes (e não R$ 0,00). O preço é
        # renderizado pelo servidor no cartão (ver ProdutoAdmin.changelist_view).
        self.comprar_ingrediente(self.farinha, "1000", "1000.00", "2026-12-01")
        self.comprar_consumivel(self.caixa, "10", "50.00", "2026-12-01")
        self.criar_produto()  # Ravioli: 250 g de massa + 1 caixa, margem 50%

        response = self.client.get(reverse("admin:gestao_produto_changelist"))

        self.assertEqual(response.status_code, 200)
        # custo componentes = 250 (massa) + 5 (caixa) = 255; com 50% de margem => 382,50
        self.assertContains(response, "belf-produto-grid")
        self.assertContains(response, "belf-produto-card__preco")
        self.assertContains(response, "382,50")

    def test_formulario_de_ingrediente_renderiza_id_das_apresentacoes_existentes(self):
        response = self.client.get(reverse("admin:gestao_ingrediente_change", args=[self.farinha.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="apresentacoes-0-id"')
        self.assertContains(response, f'value="{self.farinha_apresentacao.pk}"')

    def test_formulario_de_consumivel_renderiza_id_das_apresentacoes_existentes(self):
        response = self.client.get(reverse("admin:gestao_consumivel_change", args=[self.caixa.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="apresentacoes-0-id"')
        self.assertContains(response, f'value="{self.caixa_apresentacao.pk}"')

    def test_formulario_de_ingrediente_nao_renderiza_linha_extra_visivel(self):
        ApresentacaoIngrediente.objects.create(
            ingrediente=self.farinha,
            nome="pacote de 1kg",
            quantidade=Decimal("1"),
            unidade=UnidadeMedida.QUILO,
        )

        response = self.client.get(reverse("admin:gestao_ingrediente_change", args=[self.farinha.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="apresentacoes-TOTAL_FORMS" value="2"')
        self.assertNotContains(response, 'name="apresentacoes-2-nome"')
        self.assertContains(response, 'name="apresentacoes-__prefix__-nome"')

    def test_formulario_de_consumivel_nao_renderiza_linha_extra_visivel(self):
        ApresentacaoConsumivel.objects.create(
            consumivel=self.caixa,
            nome="caixa com 50",
            quantidade=Decimal("50"),
            unidade=UnidadeMedida.UNIDADE,
        )

        response = self.client.get(reverse("admin:gestao_consumivel_change", args=[self.caixa.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="apresentacoes-TOTAL_FORMS" value="2"')
        self.assertNotContains(response, 'name="apresentacoes-2-nome"')
        self.assertContains(response, 'name="apresentacoes-__prefix__-nome"')

    def test_inlines_do_admin_nao_criam_linhas_vazias_visiveis_por_padrao(self):
        for model_admin in django_admin.site._registry.values():
            for inline_class in getattr(model_admin, "inlines", []):
                with self.subTest(inline=inline_class.__name__):
                    self.assertEqual(inline_class.extra, 0)

    def test_venda_pronta_para_entrega_exibe_acao_de_marcar_entregue_no_formulario(self):
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
            status=StatusVenda.PRONTA_ENTREGA,
        )
        venda_admin = django_admin.site._registry[Venda]
        request = RequestFactory().get("/")
        request.user = self.usuario

        actions = venda_admin.get_actions_submit_line(request, venda.pk)

        self.assertIn("gestao_venda_marcar_entregue_submit", [action.action_name for action in actions])
        self.assertIn("gestao_venda_cancelar_venda_submit", [action.action_name for action in actions])

    def test_venda_recebida_nao_exibe_acao_de_marcar_entregue_no_formulario(self):
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        venda_admin = django_admin.site._registry[Venda]
        request = RequestFactory().get("/")
        request.user = self.usuario

        actions = venda_admin.get_actions_submit_line(request, venda.pk)

        self.assertNotIn("gestao_venda_marcar_entregue_submit", [action.action_name for action in actions])
        self.assertIn("gestao_venda_cancelar_venda_submit", [action.action_name for action in actions])

    def test_buscas_do_admin_usa_textos_em_portugues(self):
        response = self.client.get(reverse("admin:gestao_fornecedor_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Digite para pesquisar")
        self.assertContains(response, "Pesquisar módulos e cadastros")
        self.assertNotContains(response, "Type to search")
        self.assertNotContains(response, "Search apps and models")

    def test_lista_de_fornecedores_formata_telefone(self):
        Fornecedor.objects.create(
            identificador="FOR-TEL",
            nome="Fornecedor telefone",
            telefone="21987654321",
        )

        response = self.client.get(reverse("admin:gestao_fornecedor_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "(21) 98765-4321")
        self.assertNotContains(response, "21987654321")

    def test_lista_de_perdas_exibe_tipo_do_item_antes_do_lote(self):
        item = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        PerdaEstoque.objects.create(
            lote_ingrediente=item.lote_ingrediente,
            quantidade=Decimal("5"),
            data="2026-03-10",
            motivo="Teste de listagem",
        )

        response = self.client.get(reverse("admin:gestao_perdaestoque_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tipo do item")
        self.assertContains(response, "Data de validade")
        self.assertContains(response, "Ingrediente")
        self.assertContains(response, formatar_lote(item.lote_ingrediente))
        self.assertContains(response, "01/04/2026")
        self.assertNotContains(response, "válido até")

    def test_lista_de_produtos_exibe_ativo_como_ultima_coluna(self):
        admin_produto = ProdutoAdmin(Produto, django_admin.site)

        self.assertEqual(admin_produto.list_display[-1], "ativo")

    def test_listas_de_producao_exibem_lote_antes_do_item(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "10", "10.00", "2026-04-01")
        produto = self.criar_produto()
        producao_receita = self.produzir_receita_do_produto(produto)
        producao_produto = ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("1"),
            data_producao="2026-03-12",
            data_validade="2026-04-12",
        )

        response_receita = self.client.get(reverse("admin:gestao_producaoreceita_changelist"))
        response_produto = self.client.get(reverse("admin:gestao_producaoproduto_changelist"))

        self.assertEqual(response_receita.status_code, 200)
        self.assertContains(response_receita, "Lote")
        self.assertContains(response_receita, formatar_lote(producao_receita.lote_receita))
        self.assertEqual(response_produto.status_code, 200)
        self.assertContains(response_produto, "Lote")
        self.assertContains(response_produto, formatar_lote(producao_produto.lote_produto))

    def test_filtros_unfold_usam_portugues_e_substituem_filtro_superior(self):
        response = self.client.get(reverse("admin:gestao_compra_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Filtros")
        self.assertContains(response, 'placeholder="De"')
        self.assertContains(response, 'placeholder="Até"')
        self.assertContains(response, "Por data de aquisição")
        self.assertContains(response, "Aplicar filtros")
        self.assertNotContains(response, 'placeholder="From"')
        self.assertNotContains(response, 'placeholder="To"')
        self.assertNotContains(response, "Date from")
        self.assertNotContains(response, "Date to")
        self.assertNotContains(response, "date_hierarchy")

    def test_admins_sem_filtro_proprio_exibem_filtro_padrao_na_tabela(self):
        urls = [
            reverse("admin:gestao_cliente_changelist"),
            reverse("admin:gestao_receita_changelist"),
            reverse("admin:gestao_fornecedor_changelist"),
            reverse("admin:gestao_tipoadicionalproduto_changelist"),
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Filtros")
                self.assertContains(response, "Por criado em")
                self.assertContains(response, "Data inicial")
                self.assertContains(response, "Data final")
                self.assertContains(response, "Aplicar filtros")

    def test_login_do_admin_esta_em_portugues(self):
        self.client.logout()

        response = self.client.get(reverse("admin:login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Bem-vindo de volta ao")
        self.assertContains(response, "Voltar ao site")
        self.assertContains(response, "Entrar")
        self.assertNotContains(response, "Welcome back")
        self.assertNotContains(response, "Return to site")
        self.assertNotContains(response, "Log in")

    def test_logout_do_admin_esta_em_portugues(self):
        response = self.client.post(reverse("admin:logout"), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Você saiu da administração com sucesso")
        self.assertContains(response, "Acessar novamente")
        self.assertNotContains(response, "You have been successfully logged out")
        self.assertNotContains(response, "Log in again")

    def test_selects_do_admin_usam_textos_em_portugues(self):
        response = self.client.get(reverse("admin:gestao_compra_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Selecione")
        self.assertNotContains(response, "Select value")

    def test_select2_customizado_usa_mensagens_em_portugues(self):
        caminho = finders.find("unfold/js/select2.init.js")

        self.assertIsNotNone(caminho)
        self.assertIn("gestao", caminho)
        with open(caminho, encoding="utf-8") as arquivo:
            conteudo = arquivo.read()
        self.assertIn("Buscando...", conteudo)
        self.assertIn("Nenhum resultado encontrado", conteudo)
        self.assertIn("Os resultados não puderam ser carregados.", conteudo)

    def test_telas_principais_nao_exibem_textos_ingles_comuns(self):
        urls = [
            reverse("gestao_dashboard"),
            reverse("gestao_estoque_painel"),
            reverse("admin:gestao_compra_add"),
            reverse("admin:gestao_venda_add"),
            reverse("admin:gestao_receita_add"),
            reverse("admin:gestao_produto_add"),
            reverse("admin:gestao_perdaestoque_changelist"),
            reverse("admin:gestao_fornecedor_changelist"),
            reverse("admin:gestao_cliente_changelist"),
        ]
        textos_ingles = [
            "Type to search",
            "No results found",
            "Reset filters",
            "Select value",
            "Searching...",
            "Welcome back",
            "Return to site",
            "Log in again",
            "You have been successfully logged out",
        ]

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                for texto in textos_ingles:
                    self.assertNotContains(response, texto)

    def test_delete_view_protegida_retorna_ao_formulario_com_mensagem(self):
        self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        url_alteracao = reverse("admin:gestao_ingrediente_change", args=[self.farinha.pk])
        url_exclusao = reverse("admin:gestao_ingrediente_delete", args=[self.farinha.pk])

        response = self.client.get(url_exclusao, HTTP_REFERER=url_alteracao, follow=True)

        self.assertRedirects(response, url_alteracao)
        self.assertContains(response, "Não foi possível excluir")
        self.assertContains(response, "já foi utilizado")
        self.assertContains(response, "gestao/js/admin-messages.js")
        self.assertTrue(Ingrediente.objects.filter(pk=self.farinha.pk).exists())

    def test_delete_selected_protegida_retorna_a_lista_com_mensagem(self):
        self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        url = reverse("admin:gestao_ingrediente_changelist")

        response = self.client.post(
            url,
            {
                "action": "delete_selected",
                ACTION_CHECKBOX_NAME: [str(self.farinha.pk)],
            },
            follow=True,
        )

        self.assertRedirects(response, url)
        self.assertContains(response, "Não foi possível excluir")
        self.assertContains(response, "gestao/js/admin-messages.js")
        self.assertTrue(Ingrediente.objects.filter(pk=self.farinha.pk).exists())

    def test_contexto_do_dashboard_calcula_cards_sem_erro(self):
        contexto = dashboard_context()

        self.assertEqual(len(contexto["cards"]), 4)
        self.assertIn("serie_mensal", contexto)
        self.assertIn("alertas_estoque", contexto)

    def test_dashboard_ignora_vendas_canceladas_em_receita_e_produtos_mais_vendidos(self):
        produto = Produto.objects.create(nome="Produto dashboard", preco_venda_manual=Decimal("10.00"))
        venda_ativa = Venda.objects.create(
            cliente=self.cliente,
            data=timezone.localdate(),
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda_ativa, produto=produto, quantidade=Decimal("2"))
        venda_cancelada = Venda.objects.create(
            cliente=self.cliente,
            data=timezone.localdate(),
            forma_pagamento=FormaPagamento.PIX,
            status=StatusVenda.CANCELADA,
        )
        VendaItem.objects.create(venda=venda_cancelada, produto=produto, quantidade=Decimal("5"))

        contexto = dashboard_context()

        receita_card = next(card for card in contexto["cards"] if card["titulo"] == "Receita de vendas")
        dados_grafico = json.loads(contexto["serie_mensal_chart"])
        self.assertEqual(receita_card["valor"], Decimal("20.00000000"))
        self.assertEqual(contexto["operacao"]["vendas"], 1)
        self.assertEqual(contexto["serie_mensal_table"]["headers"], ["Mês", "Compras", "Receita de vendas", "Lucro bruto"])
        self.assertIn("R$</span><span class=\"money-cell__value\">20,00", str(contexto["serie_mensal_table"]["rows"][0][2]))
        self.assertTrue(all(dataset["grouped"] for dataset in dados_grafico["datasets"]))
        self.assertTrue(all(dataset["borderRadius"] == 2 for dataset in dados_grafico["datasets"]))
        self.assertEqual(len(dados_grafico["labels"]), 6)
        self.assertEqual(dados_grafico["labels"][-1], formats.date_format(timezone.localdate().replace(day=1), "M/Y"))
        self.assertEqual(dados_grafico["datasets"][1]["data"][-1], 20.0)
        self.assertIn("2,00", contexto["produtos_mais_vendidos"][0]["quantidade"])
        self.assertIn("un", contexto["produtos_mais_vendidos"][0]["quantidade"])
        self.assertEqual(contexto["produtos_mais_vendidos"][0]["receita"], "R$ 20,00")

    def test_dashboard_nao_desenha_barras_para_meses_sem_valor(self):
        contexto = dashboard_context()
        dados_grafico = json.loads(contexto["serie_mensal_chart"])

        self.assertTrue(all(valor is None for dataset in dados_grafico["datasets"] for valor in dataset["data"]))

    def test_dashboard_exibe_resumo_mensal_com_receita_e_lucro_mesmo_com_compras_maiores(self):
        hoje = timezone.localdate()
        self.comprar_ingrediente(
            self.farinha,
            "1000",
            "1000.00",
            str(hoje + timedelta(days=30)),
            data=str(hoje),
        )
        produto = Produto.objects.create(nome="Produto com venda pequena", preco_venda_manual=Decimal("10.00"))
        venda = Venda.objects.create(
            cliente=self.cliente,
            data=timezone.localdate(),
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("2"))

        response = self.client.get(reverse("gestao_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Receita de vendas")
        self.assertContains(response, "Lucro bruto")
        self.assertContains(response, "R$</span><span class=\"money-cell__value\">20,00", html=False)

    def test_tabela_de_proximos_vencimentos_coloca_validade_na_primeira_coluna(self):
        contexto = dashboard_context()

        self.assertEqual(contexto["proximos_vencimentos_table"]["headers"][0], "Validade")


class ReceitaDeleteTests(GestaoBaseTestCase):
    def test_excluir_receita_com_lote_historico_eh_bloqueado(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        receita = Receita.objects.create(
            nome="Receita historica",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))
        producao = ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        with self.assertRaises(ProtectedError):
            receita.delete()

        self.assertTrue(Receita.objects.filter(pk=receita.pk).exists())
        self.assertTrue(ProducaoReceita.objects.filter(pk=producao.pk).exists())
        self.assertTrue(LoteReceita.objects.filter(pk=producao.lote_receita.pk).exists())

    def test_excluir_producao_processada_de_receita_eh_bloqueado_pelo_lote(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        producao = ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        with self.assertRaises(ProtectedError):
            producao.delete()

        self.assertTrue(ProducaoReceita.objects.filter(pk=producao.pk).exists())
        self.assertTrue(LoteReceita.objects.filter(pk=producao.lote_receita.pk).exists())

    def test_receita_historica_permite_alterar_campos_descritivos(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        receita = produto.receitas.get().receita
        ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        receita.nome = "Massa com nome revisado"
        receita.modo_preparo = "Misturar e sovar novamente."
        receita.full_clean()
        receita.save()

        receita.refresh_from_db()
        self.assertEqual(receita.nome, "Massa com nome revisado")

    def test_receita_historica_nao_permite_alterar_rendimento(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        receita = produto.receitas.get().receita
        ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        receita.rendimento_quantidade = Decimal("600")
        with self.assertRaises(ValidationError):
            receita.full_clean()

    def test_produto_historico_permite_alterar_campos_descritivos(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "10", "10.00", "2027-01-01")
        produto = self.criar_produto()
        ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )
        ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("1"),
            data_producao="2026-03-11",
            data_validade="2026-03-21",
        )

        produto.nome = "Produto com nome revisado"
        produto.descricao = "Descrição revisada."
        produto.modo_preparo = "Finalizar e embalar."
        produto.full_clean()
        produto.save()

        produto.refresh_from_db()
        self.assertEqual(produto.nome, "Produto com nome revisado")

    def test_produto_historico_permite_alterar_preco(self):
        """Produto pode ser editado livremente mesmo após ser vendido/produzido.

        Diferente de receita/compra/venda, o produto não fica bloqueado por
        histórico: cada ``VendaItem`` já guarda sua própria fotografia de custo
        (``VendaItemCusto``), então alterar preço/margem do produto depois de
        vendido não distorce o histórico nem os relatórios.
        """
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "10", "10.00", "2027-01-01")
        produto = self.criar_produto()
        ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )
        ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("1"),
            data_producao="2026-03-11",
            data_validade="2026-03-21",
        )

        produto.preco_venda_manual = Decimal("99.00")
        produto.margem_lucro_percentual = Decimal("60.00")
        produto.full_clean()
        produto.save()

        produto.refresh_from_db()
        self.assertEqual(produto.preco_venda_manual, Decimal("99.00"))
        self.assertEqual(produto.margem_lucro_percentual, Decimal("60.00"))


class EstoqueProducaoTests(GestaoBaseTestCase):
    def test_producao_de_receita_debita_ingredientes_e_cria_lote_intermediario(self):
        antigo = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        recente = self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-05-01")
        produto = self.criar_produto()

        producao = ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        antigo.lote_ingrediente.refresh_from_db()
        recente.lote_ingrediente.refresh_from_db()

        self.assertTrue(producao.estoque_processado)
        self.assertEqual(antigo.lote_ingrediente.quantidade_disponivel, Decimal("0.000"))
        self.assertEqual(recente.lote_ingrediente.quantidade_disponivel, Decimal("600.000"))
        self.assertEqual(producao.lote_receita.quantidade_disponivel, Decimal("500.000"))

    def test_receita_pode_consumir_outra_receita_na_producao(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-05-01")
        massa = Receita.objects.create(
            nome="Massa base intermediaria",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(
            receita=massa,
            ingrediente=self.farinha,
            quantidade=Decimal("500"),
            unidade=UnidadeMedida.GRAMA,
        )
        ravioli = Receita.objects.create(
            nome="Ravioli com massa base",
            rendimento_quantidade=Decimal("10"),
            rendimento_unidade=UnidadeMedida.UNIDADE,
        )
        ReceitaReceita.objects.create(
            receita=ravioli,
            receita_base=massa,
            quantidade=Decimal("250"),
            unidade=UnidadeMedida.GRAMA,
        )

        self.assertEqual(ravioli.custo_receitas, Decimal("5.0000000000"))

        lote_massa = ProducaoReceita.objects.create(
            receita=massa,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        ).lote_receita
        producao_ravioli = ProducaoReceita.objects.create(
            receita=ravioli,
            quantidade=Decimal("1"),
            data_producao="2026-03-11",
            data_validade="2026-03-21",
        )

        lote_massa.refresh_from_db()
        self.assertEqual(lote_massa.quantidade_disponivel, Decimal("250.000"))
        self.assertEqual(producao_ravioli.lote_receita.quantidade_inicial, Decimal("10.000"))
        self.assertEqual(
            ProducaoReceitaConsumoReceita.objects.get(producao=producao_ravioli).quantidade,
            Decimal("250.000"),
        )

    def test_producao_de_receita_bloqueia_consumo_de_receita_sem_estoque(self):
        massa = Receita.objects.create(
            nome="Massa sem estoque",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ravioli = Receita.objects.create(
            nome="Ravioli sem massa",
            rendimento_quantidade=Decimal("10"),
            rendimento_unidade=UnidadeMedida.UNIDADE,
        )
        ReceitaReceita.objects.create(
            receita=ravioli,
            receita_base=massa,
            quantidade=Decimal("250"),
        )

        with self.assertRaises(ValidationError):
            ProducaoReceita.objects.create(
                receita=ravioli,
                quantidade=Decimal("1"),
                data_producao="2026-03-11",
                data_validade="2026-03-21",
            )

        self.assertEqual(LoteReceita.objects.count(), 0)

    def test_producao_nao_aceita_quantidade_negativa(self):
        produto = self.criar_produto()

        with self.assertRaises(ValidationError):
            ProducaoReceita.objects.create(
                receita=produto.receitas.get().receita,
                quantidade=Decimal("-1"),
                data_producao="2026-03-10",
                data_validade="2026-03-20",
            )

        with self.assertRaises(ValidationError):
            ProducaoProduto.objects.create(
                produto=produto,
                quantidade=Decimal("-1"),
                data_producao="2026-03-10",
                data_validade="2026-03-20",
            )

    def test_producao_de_produto_debita_receitas_intermediarias_e_consumiveis_por_validade_mais_proxima(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-05-01")
        caixa = self.comprar_consumivel(self.caixa, "10", "10.00", "2027-01-01")
        produto = self.criar_produto()
        receita = produto.receitas.get().receita
        lote_antigo = ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("0.2"),
            data_producao="2026-03-01",
            data_validade="2026-03-15",
        ).lote_receita
        lote_recente = ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-02",
            data_validade="2026-03-30",
        ).lote_receita

        producao = ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("2"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        lote_antigo.refresh_from_db()
        lote_recente.refresh_from_db()
        caixa.lote_consumivel.refresh_from_db()

        self.assertTrue(producao.estoque_processado)
        self.assertEqual(lote_antigo.quantidade_disponivel, Decimal("0.000"))
        self.assertEqual(lote_recente.quantidade_disponivel, Decimal("100.000"))
        self.assertEqual(caixa.lote_consumivel.quantidade_disponivel, Decimal("8.000"))
        self.assertEqual(producao.lote_produto.quantidade_disponivel, Decimal("2.000"))
        self.assertEqual(str(producao.lote_produto.data_validade), "2026-03-20")

    def test_producao_de_receita_nao_usa_lote_vencido_e_faz_rollback_quando_estoque_e_insuficiente(self):
        vencido = self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-03-09")
        valido = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-03-11")
        produto = self.criar_produto()

        with self.assertRaises(ValidationError):
            ProducaoReceita.objects.create(
                receita=produto.receitas.get().receita,
                quantidade=Decimal("1"),
                data_producao="2026-03-10",
                data_validade="2026-03-20",
            )

        vencido.lote_ingrediente.refresh_from_db()
        valido.lote_ingrediente.refresh_from_db()
        self.assertEqual(vencido.lote_ingrediente.quantidade_disponivel, Decimal("1000.000"))
        self.assertEqual(valido.lote_ingrediente.quantidade_disponivel, Decimal("100.000"))
        self.assertEqual(LoteReceita.objects.count(), 0)

    def test_producao_com_quantidades_decimais_proximas_usa_saldo_exato(self):
        self.comprar_ingrediente(self.farinha, "333.333", "9.99", "2026-04-01")
        self.comprar_consumivel(self.caixa, "1.000", "1.00", "2027-01-01")

        receita = Receita.objects.create(
            nome="Massa pequena",
            rendimento_quantidade=Decimal("3.000"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("1.000"))
        produto = Produto.objects.create(nome="Teste decimal")
        ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("1.000"))

        ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("333.333"),
            data_producao="2026-03-10",
            data_validade="2026-03-11",
        )

        lote = self.farinha.lotes.get()
        self.assertEqual(lote.quantidade_disponivel, Decimal("0.000"))

    def test_reduzir_compra_consumida_abaixo_do_saldo_disponivel_e_bloqueado(self):
        item = self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        item.quantidade = Decimal("200")
        with self.assertRaises(ValidationError):
            item.save()

        item.lote_ingrediente.refresh_from_db()
        self.assertEqual(item.lote_ingrediente.quantidade_disponivel, Decimal("500.000"))

    def test_painel_de_estoque_consolida_itens_e_detalha_lotes(self):
        ingrediente_item = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01", lote="FAR-01")
        consumivel_item = self.comprar_consumivel(self.caixa, "10", "10.00", "2027-01-01", lote="CX-01")
        receita = Receita.objects.create(
            nome="Receita em estoque",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        lote_receita = LoteReceita.objects.create(
            receita=receita,
            quantidade_inicial=Decimal("500"),
            quantidade_disponivel=Decimal("125"),
            data_validade="2026-04-15",
        )
        produto = Produto.objects.create(nome="Produto em estoque")
        producao_produto = ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("3"),
            data_producao="2026-03-10",
            data_validade="2026-04-10",
        )

        por_item = {(linha["tipo"], linha["item"].pk): linha for linha in linhas_estoque()}

        self.assertEqual(por_item[("ingrediente", self.farinha.pk)]["quantidade"], Decimal("100.000"))
        self.assertEqual(por_item[("consumivel", self.caixa.pk)]["quantidade"], Decimal("10.000"))
        self.assertEqual(por_item[("receita", receita.pk)]["quantidade"], Decimal("125.000"))
        self.assertEqual(por_item[("produto", produto.pk)]["quantidade"], Decimal("3.000"))
        self.assertEqual(por_item[("ingrediente", self.farinha.pk)]["quantidade_com_unidade"], "100,00 g")
        self.assertEqual(por_item[("consumivel", self.caixa.pk)]["quantidade_com_unidade"], "10,00 un")
        self.assertEqual(por_item[("receita", receita.pk)]["quantidade_com_unidade"], "125,00 g")
        self.assertEqual(por_item[("produto", produto.pk)]["quantidade_com_unidade"], "3,00 un")

        detalhe_farinha = detalhe_estoque("ingrediente", self.farinha.pk)
        detalhe_caixa = detalhe_estoque("consumivel", self.caixa.pk)
        detalhe_receita = detalhe_estoque("receita", receita.pk)
        detalhe_produto = detalhe_estoque("produto", produto.pk)

        self.assertEqual(detalhe_farinha["lotes"][0]["obj"], ingrediente_item.lote_ingrediente)
        self.assertEqual(detalhe_caixa["lotes"][0]["obj"], consumivel_item.lote_consumivel)
        self.assertEqual(detalhe_receita["lotes"][0]["obj"], lote_receita)
        self.assertEqual(detalhe_produto["lotes"][0]["obj"], producao_produto.lote_produto)

    def test_extrato_de_estoque_mostra_entradas_e_saidas_com_data(self):
        item = self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01", data="2026-03-01", lote="FAR-01")
        produto = self.criar_produto()
        ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )
        PerdaEstoque.objects.create(
            lote_ingrediente=item.lote_ingrediente,
            quantidade=Decimal("25"),
            data="2026-03-11",
            motivo="Ajuste de teste",
        )

        movimentos = movimentos_estoque("ingrediente", self.farinha)

        self.assertEqual([movimento["data"] for movimento in movimentos], [
            as_date("2026-03-11"),
            as_date("2026-03-10"),
            as_date("2026-03-01"),
        ])
        self.assertEqual(movimentos[0]["saida"], Decimal("25"))
        self.assertEqual(movimentos[1]["saida"], Decimal("500.000"))
        self.assertEqual(movimentos[2]["entrada"], Decimal("1000.000"))
        self.assertEqual(movimentos[0]["saldo_formatado"], "475,00 g")
        self.assertEqual(movimentos[1]["saldo_formatado"], "500,00 g")
        self.assertEqual(movimentos[2]["saldo_formatado"], "1,00 kg")


class PerdaEstoqueTests(GestaoBaseTestCase):
    def test_perda_de_ingrediente_debita_lote_e_bloqueia_quantidade_maior_que_saldo(self):
        item = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")

        PerdaEstoque.objects.create(
            lote_ingrediente=item.lote_ingrediente,
            quantidade=Decimal("25"),
            data="2026-03-10",
            motivo="Validade comprometida",
        )
        item.lote_ingrediente.refresh_from_db()
        self.assertEqual(item.lote_ingrediente.quantidade_disponivel, Decimal("75.000"))

        with self.assertRaises(ValidationError):
            PerdaEstoque.objects.create(
                lote_ingrediente=item.lote_ingrediente,
                quantidade=Decimal("80"),
                data="2026-03-10",
                motivo="Perda acima do saldo",
            )

    def test_perda_processada_nao_permite_alterar_lote_ou_quantidade(self):
        item = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        perda = PerdaEstoque.objects.create(
            lote_ingrediente=item.lote_ingrediente,
            quantidade=Decimal("10"),
            data="2026-03-10",
            motivo="Teste",
        )

        perda.quantidade = Decimal("11")
        with self.assertRaises(ValidationError):
            perda.save()

    def test_perda_de_receita_intermediaria_debita_lote_de_receita(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        producao_receita = self.produzir_receita_do_produto(produto, quantidade="500")

        PerdaEstoque.objects.create(
            lote_receita=producao_receita.lote_receita,
            quantidade=Decimal("125"),
            data="2026-03-11",
            motivo="Sobra descartada",
        )

        producao_receita.lote_receita.refresh_from_db()
        self.assertEqual(producao_receita.lote_receita.quantidade_disponivel, Decimal("375.000"))

    def test_formulario_de_perda_usa_tipo_para_manter_apenas_um_lote(self):
        ingrediente_item = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        consumivel_item = self.comprar_consumivel(self.caixa, "10", "10.00", "2027-01-01")
        form = PerdaEstoqueAdminForm(
            data={
                "tipo_item": "ingrediente",
                "lote_ingrediente": ingrediente_item.lote_ingrediente.pk,
                "lote_consumivel": consumivel_item.lote_consumivel.pk,
                "quantidade": "10",
                "data": "10/03/2026",
                "motivo": "Ajuste de teste",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["lote_ingrediente"], ingrediente_item.lote_ingrediente)
        self.assertIsNone(form.cleaned_data["lote_consumivel"])

    def test_lote_aparece_com_codigo_nome_e_validade_brasileira(self):
        item = self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")

        self.assertEqual(
            str(item.lote_ingrediente),
            f"{formatar_lote(item.lote_ingrediente)} - {item.lote_ingrediente.ingrediente} (válido até 01/04/2026)",
        )


class VendaEstoqueTests(GestaoBaseTestCase):
    def criar_lotes_de_produto(self):
        self.comprar_ingrediente(self.farinha, "2000", "40.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "20", "20.00", "2027-01-01")
        produto = self.criar_produto()
        self.produzir_receita_do_produto(produto, quantidade="1000", data="2026-03-01", validade="2026-03-30")
        ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("1"),
            data_producao="2026-03-01",
            data_validade="2026-03-15",
        )
        ProducaoProduto.objects.create(
            produto=produto,
            quantidade=Decimal("3"),
            data_producao="2026-03-02",
            data_validade="2026-03-30",
        )
        return produto

    def test_venda_nao_aceita_entrega_anterior_a_data_da_venda(self):
        venda = Venda(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-09",
            forma_pagamento=FormaPagamento.PIX,
        )

        with self.assertRaises(ValidationError):
            venda.save()

    def test_venda_pronta_para_entrega_reserva_produtos_por_validade_mais_proxima(self):
        produto = self.criar_lotes_de_produto()
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("2"))

        venda.status = StatusVenda.PRONTA_ENTREGA
        venda.save()

        venda.refresh_from_db()
        lotes = list(produto.lotes.order_by("data_validade"))
        self.assertTrue(venda.estoque_reservado)
        self.assertEqual(lotes[0].quantidade_disponivel, Decimal("0.000"))
        self.assertEqual(lotes[1].quantidade_disponivel, Decimal("2.000"))
        self.assertEqual(ReservaVendaProduto.objects.filter(venda_item__venda=venda).count(), 2)

        venda.status = StatusVenda.ENTREGUE
        venda.save()
        self.assertEqual(ReservaVendaProduto.objects.filter(venda_item__venda=venda).count(), 2)

    def test_venda_pronta_para_entrega_pode_ser_marcada_como_entregue(self):
        produto = self.criar_lotes_de_produto()
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("1"))
        venda.status = StatusVenda.PRONTA_ENTREGA
        venda.save()

        venda.marcar_entregue()

        venda.refresh_from_db()
        self.assertEqual(venda.status, StatusVenda.ENTREGUE)
        self.assertTrue(venda.estoque_reservado)
        self.assertEqual(ReservaVendaProduto.objects.filter(venda_item__venda=venda).count(), 1)

    def test_item_de_venda_usa_preco_do_produto_e_ignora_preco_digitado(self):
        produto = Produto.objects.create(nome="Produto venda preço", preco_venda_manual=Decimal("12.34"))
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )

        item = VendaItem.objects.create(
            venda=venda,
            produto=produto,
            quantidade=Decimal("2"),
            preco_unitario=Decimal("1.00"),
        )

        self.assertEqual(item.preco_unitario, Decimal("12.340000"))
        self.assertEqual(item.total, Decimal("24.680000"))

    def test_cancelar_venda_estorna_produtos_reservados_ao_estoque(self):
        produto = self.criar_lotes_de_produto()
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("2"))
        venda.status = StatusVenda.PRONTA_ENTREGA
        venda.save()

        venda.cancelar()

        venda.refresh_from_db()
        lotes = list(produto.lotes.order_by("data_validade"))
        self.assertEqual(venda.status, StatusVenda.CANCELADA)
        self.assertFalse(venda.estoque_reservado)
        self.assertEqual(lotes[0].quantidade_disponivel, Decimal("1.000"))
        self.assertEqual(lotes[1].quantidade_disponivel, Decimal("3.000"))
        self.assertFalse(ReservaVendaProduto.objects.filter(venda_item__venda=venda).exists())

    def test_venda_cancelada_nao_volta_para_outro_status(self):
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
            status=StatusVenda.CANCELADA,
        )

        venda.status = StatusVenda.RECEBIDO
        with self.assertRaises(ValidationError):
            venda.full_clean()

    def test_venda_com_reserva_nao_pode_ser_excluida(self):
        produto = self.criar_lotes_de_produto()
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("1"))
        venda.status = StatusVenda.PRONTA_ENTREGA
        venda.save()

        with self.assertRaises(ProtectedError):
            venda.delete()

        self.assertTrue(Venda.objects.filter(pk=venda.pk).exists())
        self.assertTrue(ReservaVendaProduto.objects.filter(venda_item__venda=venda).exists())

    def test_venda_com_estoque_insuficiente_nao_debita_parcialmente(self):
        produto = self.criar_lotes_de_produto()
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("5"))

        with self.assertRaises(ValidationError):
            venda.status = StatusVenda.PRONTA_ENTREGA
            venda.save()

        self.assertEqual(list(produto.lotes.order_by("data_validade").values_list("quantidade_disponivel", flat=True)), [
            Decimal("1.000"),
            Decimal("3.000"),
        ])
        venda.refresh_from_db()
        self.assertFalse(venda.estoque_reservado)

    def test_venda_entregue_a_partir_de_recebida_reserva_estoque(self):
        produto = self.criar_lotes_de_produto()
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal("1"))

        venda.status = StatusVenda.ENTREGUE
        venda.save()

        venda.refresh_from_db()
        self.assertTrue(venda.estoque_reservado)
        self.assertEqual(ReservaVendaProduto.objects.filter(venda_item__venda=venda).count(), 1)


class VendaItemCustoTests(GestaoBaseTestCase):
    def criar_produto_com_composicao_completa(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "10", "10.00")

        produto = self.criar_produto()
        profissional = Profissional.objects.create(nome="Cozinha", custo_hora=Decimal("30.00"))
        ReceitaTrabalho.objects.create(
            receita=produto.receitas.get().receita,
            profissional=profissional,
            horas=Decimal("0.25"),
        )
        ProdutoTrabalho.objects.create(produto=produto, profissional=profissional, horas=Decimal("0.50"))
        tipo_adicional = TipoAdicionalProduto.objects.create(nome="Perdas")
        ProdutoAdicionalPercentual.objects.create(produto=produto, tipo=tipo_adicional, percentual=Decimal("10"))
        return produto

    def criar_venda_item(self, produto, quantidade="1"):
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-10",
            data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        return VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal(quantidade))

    def test_venda_de_produto_congela_fotografia_de_custo_por_componente(self):
        produto = self.criar_produto_com_composicao_completa()
        item = self.criar_venda_item(produto)

        custo = item.custo
        self.assertIsInstance(custo, VendaItemCusto)
        self.assertEqual(custo.custo_receitas_unitario, Decimal("8.750000"))
        self.assertEqual(custo.custo_ingredientes_unitario, Decimal("0"))
        self.assertEqual(custo.custo_consumiveis_unitario, Decimal("1.000000"))
        self.assertEqual(custo.custo_trabalho_unitario, Decimal("15.000000"))
        self.assertEqual(custo.margem_lucro_percentual, Decimal("50.00"))

        adicional = custo.adicionais.get()
        self.assertIsInstance(adicional, VendaItemAdicionalCusto)
        self.assertEqual(adicional.tipo.nome, "Perdas")
        self.assertEqual(adicional.percentual, Decimal("10.00"))
        self.assertEqual(adicional.valor_unitario, Decimal("2.475000"))

        self.assertEqual(custo.custo_componentes_unitario, Decimal("9.750000"))
        self.assertEqual(custo.subtotal_pre_adicionais_unitario, Decimal("24.750000"))
        self.assertEqual(custo.total_adicionais_unitario, Decimal("2.475000"))
        self.assertEqual(custo.subtotal_pos_adicionais_unitario, Decimal("27.225000"))
        self.assertEqual(custo.valor_lucro_unitario, Decimal("13.612500"))
        self.assertEqual(custo.preco_sugerido_unitario, Decimal("40.837500"))

    def test_alterar_produto_apos_venda_nao_altera_fotografia_de_custo_congelada(self):
        produto = self.criar_produto_com_composicao_completa()
        item = self.criar_venda_item(produto)
        custo_componentes_original = item.custo.custo_componentes_unitario
        preco_unitario_original = item.preco_unitario

        produto.margem_lucro_percentual = Decimal("80.00")
        produto.preco_venda_manual = Decimal("99.00")
        produto.full_clean()
        produto.save()

        item.refresh_from_db()
        self.assertEqual(item.custo.custo_componentes_unitario, custo_componentes_original)
        self.assertEqual(item.custo.margem_lucro_percentual, Decimal("50.00"))
        self.assertEqual(item.preco_unitario, preco_unitario_original)


class RelatorioDistribuicaoReceitaTests(GestaoBaseTestCase):
    """Cobre as regras de negócio do relatório "Distribuição da receita".

    Usa sempre a fotografia congelada (``VendaItem.custo``) — por isso os valores
    aqui esperados são calculados "à mão" a partir da composição do produto **no
    momento de cada venda**, não do estado atual do produto (ver ``relatorios.py``).
    """

    MES = (date(2026, 3, 1), date(2026, 4, 1))

    def criar_produto_com_dois_adicionais(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "10", "10.00")

        produto = self.criar_produto()
        profissional = Profissional.objects.create(nome="Cozinha", custo_hora=Decimal("30.00"))
        ReceitaTrabalho.objects.create(
            receita=produto.receitas.get().receita,
            profissional=profissional,
            horas=Decimal("0.25"),
        )
        ProdutoTrabalho.objects.create(produto=produto, profissional=profissional, horas=Decimal("0.50"))
        self.tipo_perdas = TipoAdicionalProduto.objects.create(nome="Perdas")
        self.tipo_entrega = TipoAdicionalProduto.objects.create(nome="Taxa de entrega")
        ProdutoAdicionalPercentual.objects.create(produto=produto, tipo=self.tipo_perdas, percentual=Decimal("10"))
        ProdutoAdicionalPercentual.objects.create(produto=produto, tipo=self.tipo_entrega, percentual=Decimal("5"))
        return produto

    def criar_venda(self, produto, quantidade="1", data="2026-03-10", desconto_percentual="0"):
        venda = Venda.objects.create(
            cliente=self.cliente,
            data=as_date(data),
            data_entrega=as_date(data),
            forma_pagamento=FormaPagamento.PIX,
            desconto_percentual=Decimal(desconto_percentual),
        )
        item = VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal(quantidade))
        return venda, item

    def relatorio_do_mes(self):
        inicio, fim = self.MES
        return distribuicao_receita_por_componente(inicio, fim)

    def valores_por_nome(self, relatorio):
        return {componente["nome"]: componente["valor"] for componente in relatorio["componentes"]}

    # 1. Conta de cada categoria e fechamento da soma com o total recebido.
    def test_relatorio_detalha_cada_categoria_e_a_soma_fecha_com_o_total_recebido(self):
        produto = self.criar_produto_com_dois_adicionais()
        self.criar_venda(produto)
        self.criar_venda(produto)

        relatorio = self.relatorio_do_mes()
        valores = self.valores_por_nome(relatorio)

        # Cada item: receitas 8,75 redistribuídas → ingredientes 5,00 (8,75 × 4/7) +
        # trabalho 3,75 (8,75 × 3/7); consumíveis 1,00; trabalho direto 15,00;
        # adicional "Perdas" (10% de 24,75) 2,475; "Taxa de entrega" (5%) 1,2375.
        # Duas vendas dobram cada valor.
        self.assertNotIn("Receitas (massas e preparos)", valores)
        self.assertEqual(valores["Ingredientes"], Decimal("10.000000"))
        self.assertEqual(valores["Consumíveis"], Decimal("2.000000"))
        self.assertEqual(valores["Trabalho (mão de obra)"], Decimal("37.500000"))
        self.assertEqual(valores["Adicional — Perdas"], Decimal("4.950000"))
        self.assertEqual(valores["Adicional — Taxa de entrega"], Decimal("2.475000"))
        # Lucro residual = total recebido (2 × preço sugerido 42,69375) menos os
        # componentes categorizados — coincide com a soma das margens unitárias.
        self.assertEqual(valores["Lucro"], Decimal("28.462500"))

        self.assertEqual(relatorio["total_receita"], Decimal("85.387500"))
        self.assertEqual(relatorio["quantidade_itens"], 2)

        soma_categorias = sum(relatorio["componentes"][i]["valor"] for i in range(len(relatorio["componentes"])))
        self.assertEqual(soma_categorias, relatorio["total_receita"])

        soma_percentuais = sum((c["percentual"] for c in relatorio["componentes"]), Decimal("0"))
        self.assertAlmostEqual(float(soma_percentuais), 100.0, places=6)

    # 2. e 3. Editar o produto após a venda não altera o histórico; vendas novas
    # refletem os novos valores; coexistência de composições diferentes no relatório.
    def test_editar_produto_preserva_historico_e_novas_vendas_refletem_a_nova_composicao(self):
        produto = self.criar_produto_com_dois_adicionais()
        venda_antiga, item_antigo = self.criar_venda(produto, data="2026-03-05")

        relatorio_antes = self.relatorio_do_mes()
        valores_antes = self.valores_por_nome(relatorio_antes)

        # Altera trabalho, margem e o percentual de um dos adicionais do produto.
        trabalho = produto.trabalhos.get()
        trabalho.horas = Decimal("1.00")
        trabalho.full_clean()
        trabalho.save()

        produto.margem_lucro_percentual = Decimal("80.00")
        produto.full_clean()
        produto.save()

        adicional_perdas = produto.adicionais.get(tipo=self.tipo_perdas)
        adicional_perdas.percentual = Decimal("20.00")
        adicional_perdas.full_clean()
        adicional_perdas.save()

        # O item/relatório da venda antiga não se mexem: a fotografia ficou congelada.
        item_antigo.refresh_from_db()
        self.assertEqual(item_antigo.custo.custo_trabalho_unitario, Decimal("15.000000"))
        self.assertEqual(item_antigo.custo.margem_lucro_percentual, Decimal("50.00"))
        self.assertEqual(
            item_antigo.custo.adicionais.get(tipo=self.tipo_perdas).percentual, Decimal("10.00")
        )
        self.assertEqual(item_antigo.preco_unitario, Decimal("42.693750"))

        relatorio_depois_sem_venda_nova = self.relatorio_do_mes()
        self.assertEqual(self.valores_por_nome(relatorio_depois_sem_venda_nova), valores_antes)
        self.assertEqual(relatorio_depois_sem_venda_nova["total_receita"], relatorio_antes["total_receita"])
        self.assertEqual(relatorio_depois_sem_venda_nova["lucro"], relatorio_antes["lucro"])

        # Uma venda nova, no mesmo mês, com o produto já editado.
        venda_nova, item_novo = self.criar_venda(produto, data="2026-03-20")

        # A fotografia da venda nova reflete a composição já editada.
        self.assertEqual(item_novo.custo.custo_trabalho_unitario, Decimal("30.000000"))
        self.assertEqual(item_novo.custo.margem_lucro_percentual, Decimal("80.00"))
        self.assertEqual(
            item_novo.custo.adicionais.get(tipo=self.tipo_perdas).percentual, Decimal("20.00")
        )
        self.assertEqual(item_novo.preco_unitario, Decimal("89.437500"))

        # No relatório do mês, as duas composições coexistem: o total de cada
        # categoria é a soma da fotografia antiga (congelada) com a nova.
        relatorio_final = self.relatorio_do_mes()
        valores_final = self.valores_por_nome(relatorio_final)
        self.assertEqual(relatorio_final["quantidade_itens"], 2)
        # Trabalho: venda antiga 15,00 + 3,75 (receita) = 18,75; venda nova 30,00 + 3,75 (receita) = 33,75
        self.assertEqual(valores_final["Trabalho (mão de obra)"], Decimal("52.500000"))
        self.assertEqual(valores_final["Adicional — Perdas"], Decimal("10.425000"))  # 2,475 + 7,95
        self.assertEqual(valores_final["Adicional — Taxa de entrega"], Decimal("3.225000"))  # 1,2375 + 1,9875
        self.assertEqual(relatorio_final["total_receita"], Decimal("132.131250"))  # 42,69375 + 89,4375
        self.assertEqual(relatorio_final["lucro"], Decimal("53.981250"))  # 14,23125 + 39,75

        soma_categorias = sum(c["valor"] for c in relatorio_final["componentes"])
        self.assertEqual(soma_categorias, relatorio_final["total_receita"])

    # 4a. Desconto e preço manual: o desvio recai inteiramente sobre o lucro residual.
    def test_desconto_e_preco_manual_caem_no_lucro_residual_e_a_soma_continua_fechando(self):
        produto = self.criar_produto_com_dois_adicionais()
        produto.preco_venda_manual = Decimal("100.00")
        produto.full_clean()
        produto.save()

        venda, item = self.criar_venda(produto, desconto_percentual="10")

        # Preço cobrado é o manual (não o sugerido); o item ainda congela a
        # composição de custo normalmente — base para o cálculo dos componentes.
        self.assertEqual(item.preco_unitario, Decimal("100.000000"))
        self.assertEqual(venda.subtotal, Decimal("100.000000"))
        self.assertEqual(venda.valor_desconto, Decimal("10.000000"))
        self.assertEqual(venda.total, Decimal("90.000000"))

        relatorio = self.relatorio_do_mes()
        valores = self.valores_por_nome(relatorio)

        # Os componentes de custo continuam vindo da fotografia (independem do
        # preço cobrado/desconto): 5,00 + 1,00 + 18,75 + 2,475 + 1,2375 = 28,4625.
        # (custo_receitas 8,75 foi redistribuído: 5,00 → ingredientes, 3,75 → trabalho)
        total_categorizado = (
            valores["Ingredientes"]
            + valores["Consumíveis"]
            + valores["Trabalho (mão de obra)"]
            + valores["Adicional — Perdas"]
            + valores["Adicional — Taxa de entrega"]
        )
        self.assertEqual(total_categorizado, Decimal("28.462500"))

        self.assertEqual(relatorio["total_receita"], Decimal("90.000000"))
        # Todo o desvio entre o preço efetivo (manual, com desconto) e a cadeia
        # de custo+margem teórica recai sobre o lucro residual.
        self.assertEqual(relatorio["lucro"], Decimal("61.537500"))
        self.assertEqual(valores["Lucro"], relatorio["lucro"])

        soma_categorias = sum(c["valor"] for c in relatorio["componentes"])
        self.assertEqual(soma_categorias, relatorio["total_receita"])

    # 4b. Quantidade > 1: cada componente escala proporcionalmente à quantidade.
    def test_venda_com_quantidade_maior_que_um_multiplica_cada_componente(self):
        produto = self.criar_produto_com_dois_adicionais()
        self.criar_venda(produto, quantidade="3")

        relatorio = self.relatorio_do_mes()
        valores = self.valores_por_nome(relatorio)

        # receitas redistribuídas: 8,75×3=26,25 → ingredientes 15,00 + trabalho 11,25
        self.assertNotIn("Receitas (massas e preparos)", valores)
        self.assertEqual(valores["Ingredientes"], Decimal("15.000000"))  # 5,00 × 3
        self.assertEqual(valores["Consumíveis"], Decimal("3.000000"))  # 1,00 × 3
        self.assertEqual(valores["Trabalho (mão de obra)"], Decimal("56.250000"))  # (15,00 + 3,75) × 3
        self.assertEqual(valores["Adicional — Perdas"], Decimal("7.425000"))  # 2,475 × 3
        self.assertEqual(valores["Adicional — Taxa de entrega"], Decimal("3.712500"))  # 1,2375 × 3

        self.assertEqual(relatorio["total_receita"], Decimal("128.081250"))  # 42,69375 × 3
        self.assertEqual(relatorio["lucro"], Decimal("42.693750"))  # 14,23125 × 3

        soma_categorias = sum(c["valor"] for c in relatorio["componentes"])
        self.assertEqual(soma_categorias, relatorio["total_receita"])

    # 4c. Filtro por mês: vendas fora do período consultado não entram no relatório.
    def test_filtro_por_mes_ignora_vendas_de_outros_meses(self):
        produto = self.criar_produto_com_dois_adicionais()
        self.criar_venda(produto, data="2026-03-15")
        self.criar_venda(produto, quantidade="5", data="2026-04-02")
        self.criar_venda(produto, quantidade="7", data="2026-02-20")

        relatorio = self.relatorio_do_mes()

        self.assertEqual(relatorio["quantidade_itens"], 1)
        self.assertEqual(relatorio["total_receita"], Decimal("42.693750"))

        inicio_abril, fim_abril = intervalo_mes(date(2026, 4, 1))
        relatorio_abril = distribuicao_receita_por_componente(inicio_abril, fim_abril)
        self.assertEqual(relatorio_abril["quantidade_itens"], 1)
        self.assertEqual(relatorio_abril["total_receita"], Decimal("213.468750"))  # 42,69375 × 5


class TerminologiaELinguagemTests(GestaoBaseTestCase):
    """Cobre a revisão de terminologia para linguagem leiga e as mensagens com "o que fazer agora".

    Termos técnicos como "apresentação", "rendimento", "componente", "trabalho" e
    "uso histórico/vínculos históricos" foram revisados nos rótulos, ajudas e mensagens
    visíveis (sem renomear identificadores Python/migrações estruturais).
    """

    def test_quanto_a_receita_rende_usa_linguagem_leiga_com_ajuda(self):
        campo = Receita._meta.get_field("rendimento_quantidade")

        self.assertEqual(campo.verbose_name, "quanto rende")
        self.assertIn("Quanto esta receita produz de uma vez", campo.help_text)
        self.assertIn("1000 g de massa", campo.help_text)

    def test_modelos_de_vinculo_da_receita_e_do_produto_usam_linguagem_leiga(self):
        self.assertEqual(ReceitaReceita._meta.verbose_name, "receita usada como ingrediente")
        self.assertEqual(ReceitaReceita._meta.verbose_name_plural, "receitas usadas como ingrediente")
        self.assertEqual(ReceitaTrabalho._meta.verbose_name, "mão de obra da receita")
        self.assertEqual(ProdutoTrabalho._meta.verbose_name, "mão de obra do produto")

    def test_apresentacoes_sao_chamadas_de_forma_de_compra(self):
        self.assertEqual(ApresentacaoIngrediente._meta.verbose_name, "forma de compra do ingrediente")
        self.assertEqual(ApresentacaoIngrediente._meta.verbose_name_plural, "formas de compra do ingrediente")
        self.assertEqual(ApresentacaoConsumivel._meta.verbose_name, "forma de compra do consumível")
        self.assertEqual(ApresentacaoConsumivel._meta.verbose_name_plural, "formas de compra do consumível")

    def test_campos_da_forma_de_compra_tem_ajuda_contextual_com_exemplos(self):
        nome = ApresentacaoIngrediente._meta.get_field("nome")
        quantidade = ApresentacaoIngrediente._meta.get_field("quantidade")
        ativo = ApresentacaoIngrediente._meta.get_field("ativo")

        self.assertIn("pacote 1 kg", nome.help_text)
        self.assertIn("pacote de 1 kg", quantidade.help_text)
        self.assertIn("sem apagar o histórico", ativo.help_text)

    def _produzir_receita_historica(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        receita = produto.receitas.get().receita
        ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )
        return receita

    def test_mensagem_de_quanto_rende_bloqueado_orienta_criar_nova_versao(self):
        receita = self._produzir_receita_historica()
        receita.rendimento_quantidade = Decimal("600")

        with self.assertRaises(ValidationError) as contexto:
            receita.full_clean()

        mensagem = contexto.exception.messages[0]
        self.assertIn("já foi usada em produções e o quanto ela rende não pode mais mudar", mensagem)
        self.assertIn('Criar nova receita a partir desta', mensagem)

    def test_mensagem_de_ingrediente_de_receita_historica_orienta_criar_nova_versao(self):
        receita = self._produzir_receita_historica()
        item = receita.ingredientes.get()
        item.quantidade = Decimal("999")

        with self.assertRaises(ValidationError) as contexto:
            item.full_clean()

        mensagem = contexto.exception.messages[0]
        self.assertIn("os ingredientes não podem mais mudar", mensagem)
        self.assertIn('Criar nova receita a partir desta', mensagem)

    def test_mensagem_de_receita_usada_como_ingrediente_historica_orienta_criar_nova_versao(self):
        receita = self._produzir_receita_historica()
        outra = Receita.objects.create(
            nome="Outra base",
            rendimento_quantidade=Decimal("100"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        item = ReceitaReceita(receita=receita, receita_base=outra, quantidade=Decimal("10"))

        with self.assertRaises(ValidationError) as contexto:
            item.full_clean()

        mensagem = contexto.exception.messages[0]
        self.assertIn("os itens que a compõem não podem mais mudar", mensagem)
        self.assertIn('Criar nova receita a partir desta', mensagem)

    def test_mensagem_de_mao_de_obra_de_receita_historica_orienta_criar_nova_versao(self):
        receita = self._produzir_receita_historica()
        profissional = Profissional.objects.create(nome="Auxiliar de cozinha", custo_hora=Decimal("20.00"))
        item = ReceitaTrabalho(receita=receita, profissional=profissional, horas=Decimal("1"))

        with self.assertRaises(ValidationError) as contexto:
            item.full_clean()

        mensagem = contexto.exception.messages[0]
        self.assertIn("a mão de obra não pode mais mudar", mensagem)
        self.assertIn('Criar nova receita a partir desta', mensagem)

    def test_mensagem_de_forma_de_compra_usada_orienta_cadastrar_nova(self):
        self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")
        apresentacao = self.farinha_apresentacao
        apresentacao.quantidade = Decimal("2")

        with self.assertRaises(ValidationError) as contexto:
            apresentacao.full_clean()

        mensagem = contexto.exception.messages[0]
        self.assertIn("já foi usada numa compra e não pode mais mudar", mensagem)
        self.assertIn("Cadastre uma nova forma de compra", mensagem)

    def test_excluir_forma_de_compra_usada_sugere_marcar_como_inativa(self):
        self.comprar_ingrediente(self.farinha, "100", "2.00", "2026-04-01")

        with self.assertRaises(ProtectedError) as contexto:
            self.farinha_apresentacao.delete()

        mensagem = contexto.exception.args[0]
        self.assertIn("já foi usada numa compra e não pode ser excluída", mensagem)
        self.assertIn('desmarque "Ativo"', mensagem)

    def test_mensagem_de_item_de_compra_sem_tipo_definido_orienta_o_que_escolher(self):
        compra = self.compra()
        item = CompraItem(compra=compra, quantidade=Decimal("1"), preco_unitario=Decimal("1"))

        with self.assertRaises(ValidationError) as contexto:
            item.full_clean()

        mensagem = contexto.exception.messages[0]
        self.assertIn("Escolha o item desta linha", mensagem)
        self.assertIn("ingrediente ou consumível", mensagem)


class AvisosContextuaisAdminTests(GestaoBaseTestCase):
    """Cobre os avisos `.belf-notice` adicionados aos formulários compostos.

    Explicam, em linguagem leiga, a ordem/pré-requisitos de cada fluxo (receita, compra,
    produto) e sinalizam pré-requisitos faltando no ponto exato em que fazem falta
    (ex.: item sem forma de compra cadastrada).
    """

    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_superuser(
            username="admin-avisos",
            email="admin-avisos@example.com",
            password="senha-segura",
        )
        self.client.force_login(self.usuario)

    def test_formulario_de_nova_receita_explica_a_ordem_de_montagem(self):
        response = self.client.get(reverse("admin:gestao_receita_add"))

        self.assertContains(response, "Como montar uma receita")
        self.assertContains(response, "outras receitas usadas como ingrediente")
        self.assertContains(response, "mão de obra")

    def test_formulario_de_nova_compra_explica_pre_requisitos(self):
        response = self.client.get(reverse("admin:gestao_compra_add"))

        self.assertContains(response, "Antes de lançar uma compra")
        self.assertContains(response, "forma de compra")

    def test_formulario_de_novo_produto_explica_a_ordem_de_montagem(self):
        response = self.client.get(reverse("admin:gestao_produto_add"))

        self.assertContains(response, "Como montar um produto")
        self.assertContains(response, "margem de lucro")

    def test_ingrediente_sem_forma_de_compra_sugere_cadastrar_uma(self):
        sem_forma_de_compra = Ingrediente.objects.create(
            nome="Fermento biológico",
            categoria=self.categoria_ingrediente,
        )

        response = self.client.get(reverse("admin:gestao_ingrediente_change", args=[sem_forma_de_compra.pk]))

        self.assertContains(
            response,
            "Cadastre uma forma de compra para poder lançar compras deste item.",
        )

    def test_ingrediente_com_forma_de_compra_ativa_nao_mostra_aviso(self):
        response = self.client.get(reverse("admin:gestao_ingrediente_change", args=[self.farinha.pk]))

        self.assertNotContains(
            response,
            "Cadastre uma forma de compra para poder lançar compras deste item.",
        )

    def test_alerta_de_receita_historica_usa_linguagem_leiga_e_indica_a_acao(self):
        self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        receita = produto.receitas.get().receita
        ProducaoReceita.objects.create(
            receita=receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        response = self.client.get(reverse("admin:gestao_receita_change", args=[receita.pk]))

        self.assertContains(response, "já foi usada em produções e está protegida")
        self.assertContains(response, "Criar nova receita a partir desta")

    def test_alerta_de_compra_historica_usa_linguagem_leiga_e_indica_a_acao(self):
        compra_item = self.comprar_ingrediente(self.farinha, "1000", "20.00", "2026-04-01")
        produto = self.criar_produto()
        ProducaoReceita.objects.create(
            receita=produto.receitas.get().receita,
            quantidade=Decimal("1"),
            data_producao="2026-03-10",
            data_validade="2026-03-20",
        )

        response = self.client.get(reverse("admin:gestao_compra_change", args=[compra_item.compra.pk]))

        self.assertContains(response, "já alimentou estoque que foi consumido ou ajustado")
        self.assertContains(response, "registre uma nova compra com os dados certos")


class CustoPendenteTests(GestaoBaseTestCase):
    """Testa a detecção e propagação de pendência de custo (itens nunca comprados)."""

    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="senha-segura",
        )
        self.client.force_login(self.usuario)

    # --- Propriedades tem_custo_pendente nos modelos ---

    def test_ingrediente_sem_compra_tem_custo_pendente(self):
        self.assertTrue(self.farinha.tem_custo_pendente)

    def test_ingrediente_com_compra_nao_tem_custo_pendente(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.farinha.refresh_from_db()
        self.assertFalse(self.farinha.tem_custo_pendente)

    def test_consumivel_sem_compra_tem_custo_pendente(self):
        self.assertTrue(self.caixa.tem_custo_pendente)

    def test_receita_com_ingrediente_pendente_tem_custo_pendente(self):
        receita = Receita.objects.create(
            nome="Massa pendente",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        self.assertTrue(receita.tem_custo_pendente)

    def test_receita_sem_ingredientes_pendentes_nao_tem_pendencia(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.farinha.refresh_from_db()
        receita = Receita.objects.create(
            nome="Massa ok",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        self.assertFalse(receita.tem_custo_pendente)

    def test_custo_pendente_propaga_por_sub_receita(self):
        sub = Receita.objects.create(
            nome="Sub pendente",
            rendimento_quantidade=Decimal("200"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=sub, ingrediente=self.farinha, quantidade=Decimal("200"))

        pai = Receita.objects.create(
            nome="Receita pai",
            rendimento_quantidade=Decimal("400"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaReceita.objects.create(receita=pai, receita_base=sub, quantidade=Decimal("200"))

        self.assertTrue(pai.tem_custo_pendente)

    def test_produto_com_receita_pendente_tem_custo_pendente(self):
        # criar_produto usa farinha sem compra
        produto = self.criar_produto()
        self.assertTrue(produto.tem_custo_pendente)

    def test_produto_com_ingrediente_direto_pendente_tem_custo_pendente(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.comprar_consumivel(self.caixa, "10", "5.00")
        self.farinha.refresh_from_db()
        self.caixa.refresh_from_db()
        produto = self.criar_produto()  # farinha e caixa comprados → sem pendência nas receitas
        # ovo nunca comprado → pendente via ProdutoIngrediente
        ProdutoIngrediente.objects.create(produto=produto, ingrediente=self.ovo, quantidade=Decimal("2"))

        self.assertTrue(produto.tem_custo_pendente)

    def test_produto_sem_componentes_pendentes_nao_tem_pendencia(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.comprar_consumivel(self.caixa, "10", "5.00")
        self.farinha.refresh_from_db()
        self.caixa.refresh_from_db()
        produto = self.criar_produto()

        self.assertFalse(produto.tem_custo_pendente)

    # --- API unidade_automatica_view ---

    def test_unidade_automatica_ingrediente_sem_compra_retorna_pendente_true(self):
        response = self.client.get(
            reverse("gestao_unidade_automatica", args=["ingrediente", self.farinha.pk]),
            {"quantidade": "100"},
        )
        data = json.loads(response.content)
        self.assertTrue(data["pendente"])

    def test_unidade_automatica_ingrediente_com_compra_retorna_pendente_false(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.farinha.refresh_from_db()
        response = self.client.get(
            reverse("gestao_unidade_automatica", args=["ingrediente", self.farinha.pk]),
            {"quantidade": "100"},
        )
        data = json.loads(response.content)
        self.assertFalse(data["pendente"])

    def test_unidade_automatica_receita_com_ingrediente_pendente_retorna_pendente_true(self):
        receita = Receita.objects.create(
            nome="Massa pendente",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        response = self.client.get(
            reverse("gestao_unidade_automatica", args=["receita", receita.pk]),
            {"quantidade": "1"},
        )
        data = json.loads(response.content)
        self.assertTrue(data["pendente"])

    def test_unidade_automatica_profissional_nao_tem_pendente(self):
        profissional = Profissional.objects.create(nome="Chef", custo_hora=Decimal("50.00"))
        response = self.client.get(
            reverse("gestao_unidade_automatica", args=["profissional", profissional.pk]),
            {"quantidade": "2"},
        )
        data = json.loads(response.content)
        self.assertFalse(data["pendente"])

    # --- Exibição no admin ---

    def test_custo_total_receita_com_ingrediente_pendente_mostra_badge_na_changelist(self):
        receita = Receita.objects.create(
            nome="Receita pendente",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        response = self.client.get(reverse("admin:gestao_receita_changelist"))

        self.assertContains(response, "Sem preço de compra")
        self.assertContains(response, "belf-badge--amber")

    def test_custo_total_receita_com_todos_ingredientes_comprados_mostra_valor(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.farinha.refresh_from_db()
        receita = Receita.objects.create(
            nome="Receita ok",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        response = self.client.get(reverse("admin:gestao_receita_changelist"))

        self.assertNotContains(response, "Sem preço de compra")
        self.assertContains(response, "money-cell")

    def test_resumo_custos_produto_com_componente_pendente_mostra_badge(self):
        produto = self.criar_produto()  # farinha sem compra → pendente

        response = self.client.get(reverse("admin:gestao_produto_change", args=[produto.pk]))

        self.assertContains(response, "Preços incompletos")
        self.assertContains(response, "belf-badge--amber")

    def test_resumo_custos_badge_so_nas_linhas_que_dependem_dos_componentes(self):
        # Bug corrigido: o badge aparecia em TODAS as linhas do resumo. Mão de obra tem
        # custo/hora próprio (não depende de compra) e deve seguir mostrando o valor.
        produto = self.criar_produto()  # farinha sem compra → componentes pendentes
        profissional = Profissional.objects.create(nome="Chef resumo", custo_hora=Decimal("50.00"))
        ProdutoTrabalho.objects.create(produto=produto, profissional=profissional, horas=Decimal("2"))

        response = self.client.get(reverse("admin:gestao_produto_change", args=[produto.pk]))
        html = response.content.decode()

        # Linhas dependentes dos componentes: badge.
        self.assertIn('data-produto-summary="custo_componentes"><span class="belf-badge', html)
        self.assertIn('data-produto-summary="preco_sugerido"><span class="belf-badge', html)
        # Mão de obra: valor normal (R$ 100,00), nunca badge.
        self.assertIn('data-produto-summary="custo_trabalho"><span class="money-cell', html)
        self.assertNotIn('data-produto-summary="custo_trabalho"><span class="belf-badge', html)

    def test_resumo_custos_preco_manual_aparece_mesmo_com_pendencia(self):
        # Preço de venda manual vale por si: com pendência nos componentes, a linha
        # "Preço de venda" mostra o manual (não o badge); "Preço sugerido" fica pendente.
        produto = self.criar_produto()
        produto.preco_venda_manual = Decimal("99.90")
        produto.save()

        response = self.client.get(reverse("admin:gestao_produto_change", args=[produto.pk]))
        html = response.content.decode()

        self.assertIn('data-produto-summary="preco_venda"><span class="money-cell', html)
        self.assertContains(response, "99,90")
        self.assertIn('data-produto-summary="preco_sugerido"><span class="belf-badge', html)

    # --- Recursão receita → produto (a receita usada num produto está incompleta) ---

    def _receita_parcialmente_pendente(self, nome="Recheio parcial"):
        """Receita com 1 ingrediente comprado e 1 sem compra → custo parcial e PENDENTE."""
        self.comprar_ingrediente(self.ovo, "100", "10.00", "2026-12-01")
        self.ovo.refresh_from_db()
        receita = Receita.objects.create(
            nome=nome,
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.ovo, quantidade=Decimal("100"))
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("250"))
        return receita

    def test_vinculo_produto_receita_propaga_pendencia_da_receita(self):
        receita = self._receita_parcialmente_pendente()
        self.assertTrue(receita.tem_custo_pendente)  # parcial, mas pendente

        produto = Produto.objects.create(nome="Produto recheio parcial", margem_lucro_percentual=Decimal("50"))
        pr = ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("100"))

        self.assertTrue(pr.tem_custo_pendente)
        self.assertGreater(pr.custo, Decimal("0"))  # tem custo parcial > 0...
        self.assertTrue(produto.tem_custo_pendente)  # ...e mesmo assim o produto fica pendente

    def test_inline_da_receita_no_produto_mostra_badge_e_nao_o_preco_parcial(self):
        receita = self._receita_parcialmente_pendente()
        produto = Produto.objects.create(nome="Produto recheio parcial", margem_lucro_percentual=Decimal("50"))
        pr = ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("100"))

        inline = ProdutoReceitaInline(ProdutoReceita, django_admin.site)
        html = str(inline.custo_formatado(pr))

        # Mesmo com custo parcial > 0, a linha mostra o selo — NÃO o preço incompleto.
        self.assertIn("Sem preço de compra", html)
        self.assertNotIn("money-cell", html)

    def test_form_do_produto_renderiza_badge_na_linha_da_receita_pendente(self):
        receita = self._receita_parcialmente_pendente()
        produto = Produto.objects.create(nome="Produto recheio parcial", margem_lucro_percentual=Decimal("50"))
        ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("100"))

        response = self.client.get(reverse("admin:gestao_produto_change", args=[produto.pk]))

        self.assertContains(response, "Sem preço de compra")  # selo na linha da receita
        self.assertContains(response, "Preços incompletos")   # e no resumo de custos

    def test_api_da_receita_pendente_usada_em_produto_retorna_pendente(self):
        # É o endpoint que o produto-admin.js consome para preencher a linha ao vivo;
        # precisa devolver pendente=True para o JS mostrar o selo (e não o preço parcial).
        receita = self._receita_parcialmente_pendente()

        response = self.client.get(
            reverse("gestao_unidade_automatica", args=["receita", receita.pk]),
            {"quantidade": "100"},
        )

        self.assertTrue(json.loads(response.content)["pendente"])

    def test_pendencia_propaga_sub_receita_para_receita_para_produto(self):
        # Recursão dupla: ingrediente sem compra → sub-receita → receita → produto.
        sub = Receita.objects.create(
            nome="Sub pendente",
            rendimento_quantidade=Decimal("200"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=sub, ingrediente=self.farinha, quantidade=Decimal("200"))
        receita = Receita.objects.create(
            nome="Receita com sub pendente",
            rendimento_quantidade=Decimal("400"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaReceita.objects.create(receita=receita, receita_base=sub, quantidade=Decimal("200"))
        produto = Produto.objects.create(nome="Produto com sub pendente", margem_lucro_percentual=Decimal("50"))
        pr = ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("100"))

        self.assertTrue(pr.tem_custo_pendente)
        self.assertTrue(produto.tem_custo_pendente)
        inline = ProdutoReceitaInline(ProdutoReceita, django_admin.site)
        self.assertIn("Sem preço de compra", str(inline.custo_formatado(pr)))


def imagem_em_memoria(nome="foto.jpg", tamanho=(1200, 900), cor=(200, 120, 60)):
    """Gera uma imagem JPEG em memória para usar como upload nos testes."""
    buffer = BytesIO()
    Image.new("RGB", tamanho, cor).save(buffer, format="JPEG")
    buffer.seek(0)
    return SimpleUploadedFile(nome, buffer.read(), content_type="image/jpeg")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="belfiore-test-media-"))
class FotosTests(GestaoBaseTestCase):
    """Fotos de produto (várias, com miniatura) e foto única dos demais cadastros."""

    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="senha-segura",
        )
        self.client.force_login(self.usuario)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    # --- Modelo ---

    def test_foto_de_produto_redimensiona_imagem_e_gera_miniatura(self):
        produto = self.criar_produto()
        foto = ProdutoFoto.objects.create(
            produto=produto,
            imagem=imagem_em_memoria(tamanho=(2400, 1800)),
            principal=True,
        )
        foto.refresh_from_db()

        self.assertTrue(foto.miniatura)
        with Image.open(foto.imagem) as imagem:
            self.assertLessEqual(max(imagem.size), 1600)
        with Image.open(foto.miniatura) as miniatura:
            self.assertLessEqual(max(miniatura.size), 500)

    def test_foto_principal_retorna_a_marcada_como_principal(self):
        produto = self.criar_produto()
        ProdutoFoto.objects.create(produto=produto, imagem=imagem_em_memoria(), ordem=1)
        principal = ProdutoFoto.objects.create(
            produto=produto, imagem=imagem_em_memoria(), ordem=2, principal=True
        )

        self.assertEqual(produto.foto_principal, principal)

    def test_foto_principal_e_none_quando_nao_ha_fotos(self):
        produto = self.criar_produto()
        self.assertIsNone(produto.foto_principal)

    def test_foto_unica_de_ingrediente_e_redimensionada_ao_salvar(self):
        self.farinha.foto = imagem_em_memoria(tamanho=(2400, 1800))
        self.farinha.save()
        self.farinha.refresh_from_db()

        self.assertTrue(self.farinha.foto)
        with Image.open(self.farinha.foto) as imagem:
            self.assertLessEqual(max(imagem.size), 1600)

    # --- Admin ---

    def test_lista_de_produtos_renderiza_grade_de_cartoes_com_nome_e_preco(self):
        self.comprar_ingrediente(self.farinha, "1000", "10.00", "2026-12-01")
        self.comprar_consumivel(self.caixa, "10", "5.00")
        self.farinha.refresh_from_db()
        self.caixa.refresh_from_db()
        produto = self.criar_produto()
        ProdutoFoto.objects.create(produto=produto, imagem=imagem_em_memoria(), principal=True)

        response = self.client.get(reverse("admin:gestao_produto_changelist"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "belf-produto-grid")
        self.assertContains(response, produto.nome)
        self.assertContains(response, "R$")

    def test_formulario_de_fornecedor_tem_campo_de_foto(self):
        response = self.client.get(reverse("admin:gestao_fornecedor_add"))
        self.assertContains(response, 'name="foto"')


class KitTests(GestaoBaseTestCase):
    """Kits: conjunto de produtos com preço próprio (Produto com ``eh_kit=True``)."""

    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_superuser(
            username="admin",
            email="admin@example.com",
            password="senha-segura",
        )
        self.client.force_login(self.usuario)

    def _produtos_para_kit(self):
        """Produto A (Ravioli, custo 3,30 c/ adicional 10%) e produto B (custo 2,00)."""
        self.comprar_ingrediente(self.farinha, "2000", "20.00", "2026-04-10")  # 0,01/g
        self.comprar_consumivel(self.caixa, "10", "5.00")  # 0,50/un
        self.comprar_ingrediente(self.ovo, "10", "10.00", "2026-04-10")  # 1,00/un

        produto_a = self.criar_produto()  # 250 g massa (2,50) + 1 caixa (0,50) = 3,00; margem 50%
        tipo = TipoAdicionalProduto.objects.create(nome="Embalagem especial")
        ProdutoAdicionalPercentual.objects.create(produto=produto_a, tipo=tipo, percentual=Decimal("10"))
        # subtotal_pos de A = 3,00 + 10% = 3,30

        produto_b = Produto.objects.create(nome="Molho pronto", margem_lucro_percentual=Decimal("0"))
        ProdutoIngrediente.objects.create(produto=produto_b, ingrediente=self.ovo, quantidade=Decimal("2"))
        # subtotal_pos de B = 2,00
        return produto_a, produto_b

    def _criar_kit(self, produto_a, produto_b, preco_manual="20.00"):
        kit = Produto.objects.create(
            nome="Kit jantar",
            eh_kit=True,
            preco_venda_manual=Decimal(preco_manual) if preco_manual else None,
        )
        ProdutoKitItem.objects.create(produto=kit, produto_componente=produto_a, quantidade=Decimal("2"))
        ProdutoKitItem.objects.create(produto=kit, produto_componente=produto_b, quantidade=Decimal("1"))
        return kit

    def _estocar_componentes(self, produto_a, produto_b):
        """Gera lotes: 5 un de A e 3 un de B."""
        self.produzir_receita_do_produto(produto_a, "1500")  # massa p/ 5 un (250 g cada) + sobra
        ProducaoProduto.objects.create(
            produto=produto_a, quantidade=Decimal("5"), data_producao="2026-03-10", data_validade="2026-04-10"
        )
        ProducaoProduto.objects.create(
            produto=produto_b, quantidade=Decimal("3"), data_producao="2026-03-10", data_validade="2026-04-10"
        )

    # --- Custo e preço ---

    def test_kit_soma_o_custo_completo_dos_componentes(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)

        # 2 × A (3,30 = itens + adicional de 10%) + 1 × B (2,00) = 8,60
        self.assertEqual(kit.custo_componentes, Decimal("8.60"))
        self.assertEqual(kit.subtotal_pos_adicionais, Decimal("8.60"))

    def test_kit_tem_preco_proprio_independente_da_soma(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b, preco_manual="20.00")

        self.assertEqual(kit.preco_venda, Decimal("20.00"))  # manual, não a soma

    def test_editar_quantidade_do_componente_reflete_no_custo(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)

        item = kit.itens_kit.get(produto_componente=produto_a)
        item.quantidade = Decimal("3")
        item.save()

        self.assertEqual(kit.custo_componentes, Decimal("11.90"))  # 3×3,30 + 2,00

    def test_remover_kit_preserva_os_produtos_componentes(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)

        kit.delete()

        self.assertFalse(ProdutoKitItem.objects.exists())  # itens somem com o kit
        self.assertTrue(Produto.objects.filter(pk=produto_a.pk).exists())
        self.assertTrue(Produto.objects.filter(pk=produto_b.pk).exists())

    def test_produto_usado_em_kit_nao_pode_ser_excluido(self):
        produto_a, produto_b = self._produtos_para_kit()
        self._criar_kit(produto_a, produto_b)

        with self.assertRaises(ProtectedError):
            produto_a.delete()

    def test_kit_propaga_custo_pendente_do_componente(self):
        produto_a, produto_b = self._produtos_para_kit()
        sem_preco = Ingrediente.objects.create(nome="Trufa sem compra", categoria=self.categoria_ingrediente)
        ApresentacaoIngrediente.objects.create(
            ingrediente=sem_preco, nome="g", quantidade=Decimal("1"), unidade=UnidadeMedida.GRAMA
        )
        ProdutoIngrediente.objects.create(produto=produto_b, ingrediente=sem_preco, quantidade=Decimal("5"))
        kit = self._criar_kit(produto_a, produto_b)

        self.assertTrue(produto_b.tem_custo_pendente)
        self.assertTrue(kit.tem_custo_pendente)
        item = kit.itens_kit.get(produto_componente=produto_b)
        self.assertTrue(item.tem_custo_pendente)

    # --- Regras de composição ---

    def test_kit_nao_pode_conter_outro_kit_nem_a_si_mesmo(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)
        outro_kit = Produto.objects.create(nome="Outro kit", eh_kit=True)

        with self.assertRaises(ValidationError):
            ProdutoKitItem.objects.create(produto=outro_kit, produto_componente=kit, quantidade=Decimal("1"))
        with self.assertRaises(ValidationError):
            ProdutoKitItem.objects.create(produto=kit, produto_componente=kit, quantidade=Decimal("1"))

    def test_kit_nao_entra_em_producao(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)

        with self.assertRaises(ValidationError):
            ProducaoProduto.objects.create(
                produto=kit, quantidade=Decimal("1"), data_producao="2026-03-10", data_validade="2026-04-10"
            )

    def test_kit_fica_fora_do_painel_de_estoque(self):
        produto_a, produto_b = self._produtos_para_kit()
        self._criar_kit(produto_a, produto_b)

        nomes = [linha["nome"] for linha in linhas_estoque() if linha["tipo"] == "produto"]

        self.assertIn(produto_a.nome, nomes)
        self.assertNotIn("Kit jantar", nomes)

    # --- Venda: estoque e fotografia de custo ---

    def _vender_kit(self, kit, quantidade="2"):
        venda = Venda.objects.create(
            cliente=self.cliente,
            data="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        item = VendaItem.objects.create(venda=venda, produto=kit, quantidade=Decimal(quantidade))
        venda.status = StatusVenda.PRONTA_ENTREGA
        venda.save()
        return venda, item

    def test_venda_de_kit_debita_o_estoque_de_cada_componente(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)
        self._estocar_componentes(produto_a, produto_b)

        venda, item = self._vender_kit(kit, "2")  # 2 kits = 4×A + 2×B

        lote_a = produto_a.lotes.get()
        lote_b = produto_b.lotes.get()
        self.assertEqual(lote_a.quantidade_disponivel, Decimal("1.000"))  # 5 - 4
        self.assertEqual(lote_b.quantidade_disponivel, Decimal("1.000"))  # 3 - 2
        # As reservas apontam para os lotes dos COMPONENTES (o kit não tem lotes).
        lotes_reservados = {reserva.lote.produto_id for reserva in item.reservas.all()}
        self.assertEqual(lotes_reservados, {produto_a.pk, produto_b.pk})

    def test_cancelar_venda_de_kit_devolve_o_estoque_dos_componentes(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)
        self._estocar_componentes(produto_a, produto_b)
        venda, _ = self._vender_kit(kit, "2")

        venda.cancelar()

        self.assertEqual(produto_a.lotes.get().quantidade_disponivel, Decimal("5.000"))
        self.assertEqual(produto_b.lotes.get().quantidade_disponivel, Decimal("3.000"))

    def test_venda_de_kit_sem_estoque_do_componente_menciona_o_produto(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)
        self._estocar_componentes(produto_a, produto_b)  # 5 un de A, 3 un de B
        # Reforça o estoque de A (mais 5 un) para a falta acontecer no componente B.
        self.comprar_ingrediente(self.farinha, "2000", "20.00", "2026-04-10")
        self.comprar_consumivel(self.caixa, "10", "5.00")
        self.produzir_receita_do_produto(produto_a, "1500")
        ProducaoProduto.objects.create(
            produto=produto_a, quantidade=Decimal("5"), data_producao="2026-03-10", data_validade="2026-04-10"
        )

        with self.assertRaises(ValidationError) as contexto:
            self._vender_kit(kit, "4")  # A: 8 ≤ 10 ok; B: precisaria de 4 > 3

        self.assertIn("Molho pronto", str(contexto.exception))

    def test_venda_de_kit_congela_o_custo_agregado_dos_componentes(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b, preco_manual="20.00")
        self._estocar_componentes(produto_a, produto_b)

        venda, item = self._vender_kit(kit, "1")
        custo = item.custo

        # Categorias agregadas dos componentes (2×A + 1×B):
        self.assertEqual(custo.custo_receitas_unitario, Decimal("5.00"))      # 2 × 2,50 (massa de A)
        self.assertEqual(custo.custo_ingredientes_unitario, Decimal("2.00"))  # 1 × 2,00 (ovos de B)
        self.assertEqual(custo.custo_consumiveis_unitario, Decimal("1.00"))   # 2 × 0,50 (caixa de A)
        self.assertEqual(custo.custo_trabalho_unitario, Decimal("0"))
        # Adicional de A agregado por tipo: 2 × 0,30.
        adicional = custo.adicionais.get()
        self.assertEqual(adicional.valor_unitario, Decimal("0.60"))
        self.assertEqual(custo.subtotal_pos_adicionais_unitario, Decimal("8.60"))
        # Preço cobrado é o preço próprio do kit; a diferença vira lucro residual.
        self.assertEqual(item.preco_unitario, Decimal("20.00"))

    def test_fotografia_do_kit_preserva_o_historico_apos_editar_o_kit(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b, preco_manual="20.00")
        self._estocar_componentes(produto_a, produto_b)
        venda, item = self._vender_kit(kit, "1")

        # Depois da venda, o kit muda (componente sai) — a fotografia não pode mudar.
        kit.itens_kit.get(produto_componente=produto_b).delete()
        item.refresh_from_db()

        self.assertEqual(item.custo.custo_ingredientes_unitario, Decimal("2.00"))
        self.assertEqual(item.custo.subtotal_pos_adicionais_unitario, Decimal("8.60"))

    # --- Telas ---

    def test_telas_de_kit_respondem_com_vitrine_e_composicao(self):
        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b)

        lista = self.client.get(reverse("admin:gestao_kit_changelist"))
        novo = self.client.get(reverse("admin:gestao_kit_add"))
        detalhe = self.client.get(reverse("admin:gestao_kit_change", args=[kit.pk]))

        self.assertContains(lista, "belf-produto-grid")
        self.assertContains(lista, "Kit jantar")
        self.assertContains(novo, "Como montar um kit")
        self.assertContains(detalhe, "Produtos do kit")
        self.assertContains(detalhe, "Resumo de custos")

    def test_vitrine_de_produtos_mostra_o_selo_kit(self):
        produto_a, produto_b = self._produtos_para_kit()
        self._criar_kit(produto_a, produto_b)

        response = self.client.get(reverse("admin:gestao_produto_changelist"))

        self.assertContains(response, ">Kit</span>")

    def test_admin_exige_pelo_menos_dois_produtos_no_kit(self):
        produto_a, _ = self._produtos_para_kit()

        def inline_vazio(prefixo):
            return {
                f"{prefixo}-TOTAL_FORMS": "0",
                f"{prefixo}-INITIAL_FORMS": "0",
                f"{prefixo}-MIN_NUM_FORMS": "0",
                f"{prefixo}-MAX_NUM_FORMS": "1000",
            }

        dados = {
            "nome": "Kit incompleto",
            "descricao": "",
            "ativo": "on",
            "margem_lucro_percentual": "0",
            "preco_venda_manual": "",
            "itens_kit-TOTAL_FORMS": "1",
            "itens_kit-INITIAL_FORMS": "0",
            "itens_kit-MIN_NUM_FORMS": "0",
            "itens_kit-MAX_NUM_FORMS": "1000",
            "itens_kit-0-produto_componente": str(produto_a.pk),
            "itens_kit-0-quantidade": "1",
            **inline_vazio("fotos"),
            **inline_vazio("trabalhos"),
            **inline_vazio("adicionais"),
        }
        response = self.client.post(reverse("admin:gestao_kit_add"), dados)

        self.assertContains(response, "pelo menos 2 produtos")
        self.assertFalse(Produto.objects.filter(nome="Kit incompleto").exists())

    def test_endpoint_de_unidade_calcula_custo_do_produto_componente(self):
        produto_a, _ = self._produtos_para_kit()

        response = self.client.get(
            reverse("gestao_unidade_automatica", args=["produto", produto_a.pk]),
            {"quantidade": "2"},
        )
        dados = json.loads(response.content)

        self.assertEqual(dados["unidade"], "un")
        self.assertEqual(dados["custo"], "R$ 6,60")  # 2 × 3,30
        self.assertFalse(dados["pendente"])


class MigracoesTests(TestCase):
    """Garante que o conjunto de migrações está íntegro e replayável.

    A suíte já recria o banco a partir das migrações (logo, uma migração que não
    aplica num banco vazio derruba tudo); este teste torna a verificação **explícita
    e nomeada**, com mensagem clara — e pega o caso comum de "mudei um modelo e
    esqueci de gerar a migração".
    """

    def test_nao_ha_migracao_pendente(self):
        from io import StringIO

        from django.core.management import call_command

        saida = StringIO()
        try:
            call_command("makemigrations", "gestao", check=True, dry_run=True, stdout=saida, stderr=saida)
        except SystemExit:
            self.fail(
                "Há mudança de modelo sem migração. Rode "
                "`uv run python manage.py makemigrations gestao`.\n" + saida.getvalue()
            )
