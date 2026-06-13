from gestao.tests.base import *  # noqa: F401,F403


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
        sem_preco = self.ingrediente_sem_compra("Trufa sem compra")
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

    def test_lucro_do_kit_e_residual_no_relatorio_e_no_painel(self):
        """Para kit, o lucro também é o resíduo: preço do kit − custo agregado dos
        componentes (não a margem teórica). Vender mais barato encolhe o lucro."""
        from gestao.services.dashboard import vendas_no_periodo
        from gestao.services.relatorios import distribuicao_receita_por_componente

        produto_a, produto_b = self._produtos_para_kit()
        kit = self._criar_kit(produto_a, produto_b, preco_manual="20.00")
        self._estocar_componentes(produto_a, produto_b)
        self._vender_kit(kit, "1")  # vendido em 2026-03-12 pelo preço próprio (20,00)

        inicio, fim = intervalo_mes(date(2026, 3, 1))
        relatorio = distribuicao_receita_por_componente(inicio, fim)
        valores = {componente["nome"]: componente["valor"] for componente in relatorio["componentes"]}

        # Custo agregado dos componentes = 8,60: receitas 5,00 (redistribuídas 100% em
        # Ingredientes, pois a massa só tem farinha) + ingredientes 2,00 + consumíveis
        # 1,00 + adicional 0,60. (independe do preço cobrado)
        self.assertEqual(valores["Ingredientes"], Decimal("7.000000"))  # 2,00 + 5,00
        self.assertEqual(valores["Consumíveis"], Decimal("1.000000"))
        self.assertEqual(valores["Adicional — Embalagem especial"], Decimal("0.600000"))
        self.assertEqual(relatorio["total_receita"], Decimal("20.000000"))
        # Lucro residual = 20,00 − 8,60 = 11,40 (e a soma fecha com a receita).
        self.assertEqual(relatorio["lucro"], Decimal("11.400000"))
        self.assertEqual(
            sum(componente["valor"] for componente in relatorio["componentes"]),
            relatorio["total_receita"],
        )

        # O painel (cards de Lucro/Margem) chega ao mesmo resíduo.
        painel = vendas_no_periodo(inicio, fim)
        self.assertEqual(painel["receita"], Decimal("20.000000"))
        self.assertEqual(painel["custo"], Decimal("8.600000"))
        self.assertEqual(painel["lucro"], Decimal("11.400000"))

    def test_kit_vendido_mais_barato_encolhe_o_lucro_residual(self):
        from gestao.services.relatorios import distribuicao_receita_por_componente

        produto_a, produto_b = self._produtos_para_kit()
        # Custo agregado é 8,60; vende o kit por 9,50 (bem abaixo de um preço "cheio").
        kit = self._criar_kit(produto_a, produto_b, preco_manual="9.50")
        self._estocar_componentes(produto_a, produto_b)
        self._vender_kit(kit, "1")

        inicio, fim = intervalo_mes(date(2026, 3, 1))
        relatorio = distribuicao_receita_por_componente(inicio, fim)

        self.assertEqual(relatorio["total_receita"], Decimal("9.500000"))
        self.assertEqual(relatorio["lucro"], Decimal("0.900000"))  # 9,50 − 8,60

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
