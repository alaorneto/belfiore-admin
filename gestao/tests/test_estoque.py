from gestao.tests.base import *  # noqa: F401,F403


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
