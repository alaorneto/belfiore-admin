"""Testes de desempenho: garantem que as telas de lista/painel não fazem N+1 queries.

Não medem tempo — medem que o **número de queries não cresce com o número de itens**
(o sintoma clássico de N+1). Cobrem o prefetch das changelists (Fase 6, item 4.1) e a
agregação do painel de estoque (item 4.2). Se alguém remover o `prefetch_related` ou
voltar a somar lotes item a item, o contador passa a escalar e o teste quebra.
"""

from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext

from gestao.admin import ProdutoAdmin
from gestao.services.estoque import grupos_estoque
from gestao.tests.base import *  # noqa: F401,F403


def _num_queries(func):
    with CaptureQueriesContext(connection) as ctx:
        func()
    return len(ctx.captured_queries)


class DesempenhoPainelEstoqueTests(GestaoBaseTestCase):
    def test_painel_estoque_nao_escala_queries_com_numero_de_itens(self):
        base = _num_queries(grupos_estoque)
        for i in range(5):
            ingrediente = self.ingrediente_sem_compra(f"Ingrediente extra {i}")
            self.comprar_ingrediente(ingrediente, "1000", "10.00", validade="2026-12-31")
        depois = _num_queries(grupos_estoque)
        # O saldo de cada tipo vem de UMA query agregada: dobrar os itens não muda a conta.
        self.assertEqual(base, depois)


class DesempenhoListaProdutosTests(GestaoBaseTestCase):
    def setUp(self):
        super().setUp()
        self.admin = ProdutoAdmin(Produto, django_admin.site)
        self.request = RequestFactory().get("/admin/gestao/produto/")
        self.request.user = get_user_model().objects.create_superuser(
            "perf", "perf@example.com", "x"
        )

    def _produto_com_composicao(self, sufixo):
        receita = Receita.objects.create(
            nome=f"Massa {sufixo}",
            rendimento_quantidade=Decimal("500"),
            rendimento_unidade=UnidadeMedida.GRAMA,
        )
        ReceitaIngrediente.objects.create(receita=receita, ingrediente=self.farinha, quantidade=Decimal("500"))
        produto = Produto.objects.create(nome=f"Produto {sufixo}", margem_lucro_percentual=Decimal("50"))
        ProdutoReceita.objects.create(produto=produto, receita=receita, quantidade=Decimal("250"))
        ProdutoConsumivel.objects.create(produto=produto, consumivel=self.caixa, quantidade=Decimal("1"))
        return produto

    def _carregar_cartoes(self):
        # Reproduz o que a vitrine de cartões lê por produto (preço + pendência).
        def carregar():
            for produto in self.admin.get_queryset(self.request):
                produto.preco_venda
                produto.tem_custo_pendente
        return carregar

    def test_lista_produtos_nao_escala_queries_com_numero_de_produtos(self):
        self._produto_com_composicao("A")
        base = _num_queries(self._carregar_cartoes())
        for sufixo in ("B", "C", "D"):
            self._produto_com_composicao(sufixo)
        depois = _num_queries(self._carregar_cartoes())
        # Com o prefetch da composição, ler preço/pendência de mais produtos não
        # acrescenta queries por produto.
        self.assertEqual(base, depois)
