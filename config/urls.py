"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path

from gestao.admin import (
    dashboard_view,
    detalhe_estoque_view,
    painel_estoque_view,
    perda_lote_info_view,
    relatorio_view,
    unidade_automatica_view,
)
from gestao.services.relatorios import RELATORIOS, nome_url_relatorio

# Uma rota por relatório registrado (ver services/relatorios.py); o slug é passado
# como kwarg para a view genérica.
relatorio_urls = [
    path(
        f'admin/gestao/relatorios/{relatorio["slug"]}/',
        admin.site.admin_view(relatorio_view),
        {"slug": relatorio["slug"]},
        name=nome_url_relatorio(relatorio["slug"]),
    )
    for relatorio in RELATORIOS
]

urlpatterns = [
    path('admin/', admin.site.admin_view(dashboard_view), name='gestao_dashboard'),
    *relatorio_urls,
    path('admin/gestao/estoque/', admin.site.admin_view(painel_estoque_view), name='gestao_estoque_painel'),
    path('admin/gestao/estoque/<str:tipo>/<int:pk>/', admin.site.admin_view(detalhe_estoque_view), name='gestao_estoque_detalhe'),
    path('admin/gestao/unidade/<str:tipo>/<int:pk>/', admin.site.admin_view(unidade_automatica_view), name='gestao_unidade_automatica'),
    path('admin/gestao/perda-lote/<str:tipo>/<int:pk>/', admin.site.admin_view(perda_lote_info_view), name='gestao_perda_lote_info'),
    path('admin/', admin.site.urls),
]

# Em desenvolvimento, o Django serve os uploads de mídia. Em produção é o nginx
# que serve /media/ direto de /srv/belfiore-admin/shared/media (ver MEMORY.md).
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
