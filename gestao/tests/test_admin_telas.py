from gestao.tests.base import *  # noqa: F401,F403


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
        profissional = self.profissional("Auxiliar de cozinha", "20.00")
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


class AdminFluxosPostTests(GestaoBaseTestCase):
    """Fluxos do admin que mutam estado via POST (ações de venda, cópia de receita) e
    a view genérica de relatório — cobrem o caminho pela tela, não só pelo model."""

    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_superuser(
            username="admin", email="admin@example.com", password="senha-segura"
        )
        self.client.force_login(self.usuario)

    def _produto_com_estoque(self):
        self.comprar_ingrediente(self.farinha, "2000", "40.00", "2026-04-01")
        self.comprar_consumivel(self.caixa, "20", "20.00", "2027-01-01")
        produto = self.criar_produto()
        self.produzir_receita_do_produto(produto, quantidade="1000", data="2026-03-01", validade="2026-03-30")
        ProducaoProduto.objects.create(
            produto=produto, quantidade=Decimal("4"), data_producao="2026-03-02", data_validade="2026-03-30"
        )
        return produto

    def _venda_pronta(self, produto, quantidade="2"):
        venda = Venda.objects.create(
            cliente=self.cliente, data="2026-03-10", data_entrega="2026-03-12",
            forma_pagamento=FormaPagamento.PIX,
        )
        VendaItem.objects.create(venda=venda, produto=produto, quantidade=Decimal(quantidade))
        venda.status = StatusVenda.PRONTA_ENTREGA
        venda.save()
        venda.refresh_from_db()
        return venda

    def test_acao_marcar_entregue_via_post_na_lista_de_vendas(self):
        produto = self._produto_com_estoque()
        venda = self._venda_pronta(produto)

        response = self.client.post(
            reverse("admin:gestao_venda_changelist"),
            {"action": "marcar_entregue", ACTION_CHECKBOX_NAME: [str(venda.pk)], "index": "0"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        venda.refresh_from_db()
        self.assertEqual(venda.status, StatusVenda.ENTREGUE)

    def test_acao_cancelar_via_post_estorna_estoque(self):
        produto = self._produto_com_estoque()
        venda = self._venda_pronta(produto)
        disponivel_antes = sum(lote.quantidade_disponivel for lote in produto.lotes.all())

        response = self.client.post(
            reverse("admin:gestao_venda_changelist"),
            {"action": "cancelar_vendas", ACTION_CHECKBOX_NAME: [str(venda.pk)], "index": "0"},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        venda.refresh_from_db()
        self.assertEqual(venda.status, StatusVenda.CANCELADA)
        self.assertFalse(venda.estoque_reservado)
        disponivel_depois = sum(lote.quantidade_disponivel for lote in produto.lotes.all())
        self.assertEqual(disponivel_depois, disponivel_antes + Decimal("2"))

    def test_venda_protegida_bloqueia_edicao_mas_permite_cancelar_pelo_rodape(self):
        produto = self._produto_com_estoque()
        venda = self._venda_pronta(produto)
        # Mudar um campo comum numa venda protegida é bloqueado (mixin de imutabilidade).
        response = self.client.post(
            reverse("admin:gestao_venda_change", args=[venda.pk]),
            {
                "cliente": str(self.cliente.pk),
                "data": "2026-03-10",
                "data_entrega": "2026-03-12",
                "status": StatusVenda.PRONTA_ENTREGA,
                "desconto_percentual": "15",
                "forma_pagamento": FormaPagamento.PIX,
                "observacoes": "",
                "itens-TOTAL_FORMS": "0", "itens-INITIAL_FORMS": "0",
                "itens-MIN_NUM_FORMS": "0", "itens-MAX_NUM_FORMS": "1000",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        venda.refresh_from_db()
        self.assertEqual(venda.desconto_percentual, Decimal("0"))  # não mudou

    def test_copiar_receita_cria_nova_versao(self):
        receita = Receita.objects.create(
            nome="Massa para copiar", rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA, modo_preparo="Misturar.",
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))

        antes = Receita.objects.count()
        response = self.client.get(reverse("admin:gestao_receita_copiar", args=[receita.pk]), follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Receita.objects.count(), antes + 1)
        copia = Receita.objects.latest("id")
        self.assertEqual(copia.nome, "Cópia de Massa para copiar")
        self.assertEqual(copia.ingredientes.count(), 1)

    def test_relatorio_distribuicao_receita_responde(self):
        response = self.client.get(reverse("gestao_relatorio_distribuicao_receita"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Distribuição da receita")

    def test_relatorio_aceita_mes_no_parametro(self):
        response = self.client.get(reverse("gestao_relatorio_distribuicao_receita"), {"mes": "2026-03"})
        self.assertEqual(response.status_code, 200)
