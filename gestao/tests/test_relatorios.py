from gestao.tests.base import *  # noqa: F401,F403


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
        profissional = self.profissional("Cozinha", "30.00")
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

    # 4a-bis. Preço manual ABAIXO do sugerido: o lucro encolhe junto (vira o resíduo
    # entre o preço efetivo e os custos), e não fica preso na margem teórica do produto.
    def test_preco_manual_abaixo_do_sugerido_reduz_o_lucro_residual(self):
        from gestao.services.dashboard import vendas_no_periodo

        produto = self.criar_produto_com_dois_adicionais()
        # Sugerido seria 42,69375 = custo 28,4625 + 50% de margem (14,23125).
        produto.preco_venda_manual = Decimal("35.00")  # abaixo do sugerido
        produto.full_clean()
        produto.save()

        venda, item = self.criar_venda(produto)

        # Cobra o manual; a fotografia ainda guarda a margem teórica (50%) — que NÃO
        # é usada como lucro nas análises.
        self.assertEqual(item.preco_unitario, Decimal("35.000000"))
        self.assertEqual(item.custo.subtotal_pos_adicionais_unitario, Decimal("28.462500"))
        margem_teorica = item.custo.valor_lucro_unitario  # 14,23125

        relatorio = self.relatorio_do_mes()
        valores = self.valores_por_nome(relatorio)

        # Custos categorizados independem do preço (28,4625); o lucro é o que sobra:
        # 35,00 − 28,4625 = 6,5375 — bem menor que a margem teórica de 14,23125.
        self.assertEqual(relatorio["total_receita"], Decimal("35.000000"))
        self.assertEqual(relatorio["lucro"], Decimal("6.537500"))
        self.assertLess(relatorio["lucro"], margem_teorica)
        self.assertEqual(valores["Lucro"], relatorio["lucro"])
        soma_categorias = sum(c["valor"] for c in relatorio["componentes"])
        self.assertEqual(soma_categorias, relatorio["total_receita"])

        # O painel (cards de Lucro/Margem) usa a mesma conta residual.
        inicio, fim = self.MES
        painel = vendas_no_periodo(inicio, fim)
        self.assertEqual(painel["receita"], Decimal("35.000000"))
        self.assertEqual(painel["custo"], Decimal("28.462500"))
        self.assertEqual(painel["lucro"], Decimal("6.537500"))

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
