from gestao.tests.base import *  # noqa: F401,F403


class DadosIniciaisTests(TestCase):
    def test_lista_de_categorias_iniciais_de_ingredientes(self):
        self.assertEqual(categorias_migration.CATEGORIAS_INGREDIENTES, [
            "Secos e Mercearia",
            "Ovos e Laticínios",
            "Óleos e Temperos",
            "Frios e Embutidos",
            "Carnes e Charcutaria",
            "Hortifruti / Frutas",
            "Hortifruti / Legumes",
            "Hortifruti / Verduras",
            "Hortifruti / Temperos Frescos",
            "Bebidas e Adega",
        ])

    def test_lista_de_categorias_iniciais_de_consumiveis(self):
        self.assertEqual(categorias_consumiveis_migration.CATEGORIAS_CONSUMIVEIS, [
            "Descartáveis",
            "Embalagens",
            "Sacos e sacolas",
            "Panfletos",
        ])
