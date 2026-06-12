from gestao.tests.base import *  # noqa: F401,F403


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
