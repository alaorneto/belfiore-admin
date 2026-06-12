"""Modelos do app gestao, divididos por domínio.

Importados na ordem de dependência; o ``import *`` reexporta tudo no namespace
``gestao.models`` (``from gestao.models import Produto`` segue valendo, e as
migrações que referenciam ``gestao.models.caminho_foto`` continuam resolvendo).
"""

from gestao.models.base import *  # noqa: F401,F403
from gestao.models.catalogo import *  # noqa: F401,F403
from gestao.models.compras import *  # noqa: F401,F403
from gestao.models.receitas import *  # noqa: F401,F403
from gestao.models.produtos import *  # noqa: F401,F403
from gestao.models.estoque import *  # noqa: F401,F403
from gestao.models.vendas import *  # noqa: F401,F403
