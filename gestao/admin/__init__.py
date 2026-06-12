"""Admin do app gestao, dividido por responsabilidade/domínio.

Ordem: widgets → common → forms → views → módulos de domínio (que registram).
Reexporta tudo (urls.py importa as views; testes importam forms/widgets/admins).
"""

from gestao.admin.widgets import *  # noqa: F401,F403
from gestao.admin.common import *  # noqa: F401,F403
from gestao.admin.forms import *  # noqa: F401,F403
from gestao.admin.views import *  # noqa: F401,F403
from gestao.admin.catalogo import *  # noqa: F401,F403
from gestao.admin.compras import *  # noqa: F401,F403
from gestao.admin.receitas import *  # noqa: F401,F403
from gestao.admin.produtos import *  # noqa: F401,F403
from gestao.admin.estoque import *  # noqa: F401,F403
from gestao.admin.vendas import *  # noqa: F401,F403
