from gestao.tests.base import *  # noqa: F401,F403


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
        profissional = self.profissional("Chef", "50.00")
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
        profissional = self.profissional("Chef resumo", "50.00")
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
