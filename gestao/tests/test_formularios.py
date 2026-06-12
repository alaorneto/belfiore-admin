from gestao.tests.base import *  # noqa: F401,F403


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
        profissional = self.profissional("Cozinha", "30.00")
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
