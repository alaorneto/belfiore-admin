"""Estoque mínimo por item e o painel de "itens faltando" (urgência proporcional)."""

from gestao.services.dashboard import cor_nivel_estoque, itens_em_falta, itens_em_falta_table
from gestao.tests.base import *  # noqa: F401,F403


class EstoqueMinimoTests(GestaoBaseTestCase):
    def _definir_minimo(self, item, valor):
        item.estoque_minimo = Decimal(valor)
        item.save()

    def test_item_abaixo_do_minimo_aparece_e_acima_do_minimo_nao(self):
        self._definir_minimo(self.farinha, "1000")
        self.comprar_ingrediente(self.farinha, "50", "1.00", "2026-12-31")  # saldo 50 g < 1000
        self._definir_minimo(self.caixa, "5")
        self.comprar_consumivel(self.caixa, "20", "10.00", validade="2027-01-01")  # saldo 20 un >= 5

        nomes = [linha["nome"] for linha in itens_em_falta()]
        self.assertIn("Farinha 00", nomes)
        self.assertNotIn("Caixa pequena", nomes)

    def test_item_sem_minimo_definido_nao_aparece(self):
        # Saldo baixo, mas estoque_minimo == 0 (não acompanhado) → fora do alerta.
        self.comprar_ingrediente(self.farinha, "50", "1.00", "2026-12-31")
        self.assertEqual(itens_em_falta(), [])

    def test_item_sem_nenhum_lote_conta_como_saldo_zero(self):
        self._definir_minimo(self.farinha, "500")  # nunca comprado → saldo 0
        linhas = itens_em_falta()
        self.assertEqual([linha["nome"] for linha in linhas], ["Farinha 00"])
        self.assertEqual(linhas[0]["saldo"], Decimal("0"))
        self.assertEqual(linhas[0]["fracao"], Decimal("0"))

    def test_ordena_por_proporcao_e_nao_por_quantidade_absoluta(self):
        # Farinha: mínimo 1000 g, saldo 50 g → 5% (mais crítico).
        self._definir_minimo(self.farinha, "1000")
        self.comprar_ingrediente(self.farinha, "50", "1.00", "2026-12-31")
        # Ovo: mínimo 10 un, saldo 5 un → 50% (mais folga, apesar de menos unidades).
        self._definir_minimo(self.ovo, "10")
        self.comprar_ingrediente(self.ovo, "5", "5.00", "2026-12-31")

        linhas = itens_em_falta()
        self.assertEqual([linha["nome"] for linha in linhas], ["Farinha 00", "Ovo"])
        self.assertLess(linhas[0]["fracao"], linhas[1]["fracao"])

    def test_cor_fica_mais_vermelha_quanto_menor_a_fracao(self):
        def matiz(cor):
            return int(cor.split("(")[1].split(",")[0])

        self.assertEqual(matiz(cor_nivel_estoque(0)), 0)  # vazio → vermelho puro
        self.assertLess(matiz(cor_nivel_estoque(0.05)), matiz(cor_nivel_estoque(0.9)))

    def test_tabela_vazia_mostra_mensagem(self):
        tabela = itens_em_falta_table([])
        self.assertEqual(len(tabela["rows"]), 1)
        self.assertIn("Nenhum item abaixo do estoque mínimo", str(tabela["rows"][0][0]))

    def test_estoque_minimo_negativo_e_rejeitado(self):
        # A validação roda no full_clean (mesmo caminho do formulário do admin).
        self.farinha.estoque_minimo = Decimal("-1")
        with self.assertRaises(ValidationError):
            self.farinha.full_clean()
