from gestao.tests.base import *  # noqa: F401,F403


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
        profissional = self.profissional("Cozinha", "30.00")

        resposta = self.resposta_preview("profissional", profissional.pk, "1,5")

        self.assertEqual(resposta["unidade"], "h")  # mão de obra é medida em horas
        self.assertEqual(resposta["custo"], "R$ 45,00")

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
