from gestao.tests.base import *  # noqa: F401,F403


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
        profissional = self.profissional("Cozinha", "30.00")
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
