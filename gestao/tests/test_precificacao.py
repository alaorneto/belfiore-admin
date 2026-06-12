from gestao.tests.base import *  # noqa: F401,F403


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
