from gestao.tests.base import *  # noqa: F401,F403


class MigracoesTests(TestCase):
    """Garante que o conjunto de migrações está íntegro e replayável.

    A suíte já recria o banco a partir das migrações (logo, uma migração que não
    aplica num banco vazio derruba tudo); este teste torna a verificação **explícita
    e nomeada**, com mensagem clara — e pega o caso comum de "mudei um modelo e
    esqueci de gerar a migração".
    """

    def test_nao_ha_migracao_pendente(self):
        from io import StringIO

        from django.core.management import call_command

        saida = StringIO()
        try:
            call_command("makemigrations", "gestao", check=True, dry_run=True, stdout=saida, stderr=saida)
        except SystemExit:
            self.fail(
                "Há mudança de modelo sem migração. Rode "
                "`uv run python manage.py makemigrations gestao`.\n" + saida.getvalue()
            )
