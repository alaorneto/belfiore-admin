"""Processamento de imagens enviadas no admin (fotos de produtos e demais cadastros).

Fotos de celular costumam ter vários MB e dimensões enormes. Para manter as páginas
leves e o banco/disco enxutos, toda imagem enviada é **redimensionada no upload** (lado
maior limitado) e, no caso dos produtos, gera-se também uma **miniatura** para as listas.

A função central é :func:`redimensionar`, que devolve um ``ContentFile`` pronto para
ser regravado no próprio ``ImageField`` (ou num campo de miniatura). Os modelos chamam
isto no ``save()`` — ver ``ComFotoMixin`` e ``ProdutoFoto`` em ``models.py``.
"""

from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

# Limites padrão (em pixels do lado maior).
LADO_MAX_PRINCIPAL = 1600
LADO_MAX_MINIATURA = 500

# Qualidade do JPEG reexportado (equilíbrio entre nitidez e tamanho).
QUALIDADE_JPEG = 82


def redimensionar(arquivo, max_lado=LADO_MAX_PRINCIPAL, qualidade=QUALIDADE_JPEG):
    """Lê ``arquivo`` (um File/ImageFieldFile), reduz para caber em ``max_lado`` e
    devolve ``(content_file, nome)`` pronto para ``field.save(nome, content_file)``.

    - Respeita a orientação EXIF (fotos de celular deitadas).
    - Converte para RGB e exporta JPEG quando a imagem não tem transparência;
      mantém PNG (RGBA/P) para preservar transparência.
    - Nunca **aumenta** a imagem: se já for menor que ``max_lado``, só reexporta
      (corrigindo orientação e removendo metadados pesados).

    Devolve ``None`` se o arquivo não puder ser aberto como imagem.
    """
    try:
        arquivo.seek(0)
        imagem = Image.open(arquivo)
        imagem.load()
    except Exception:
        return None

    # Corrige rotação baseada no EXIF e descarta o restante dos metadados.
    imagem = ImageOps.exif_transpose(imagem)

    tem_transparencia = imagem.mode in ("RGBA", "LA", "P")
    if tem_transparencia:
        imagem = imagem.convert("RGBA")
        formato, extensao, salvar_kwargs = "PNG", "png", {"optimize": True}
    else:
        imagem = imagem.convert("RGB")
        formato, extensao, salvar_kwargs = "JPEG", "jpg", {
            "quality": qualidade,
            "optimize": True,
            "progressive": True,
        }

    # thumbnail() mantém a proporção e nunca amplia.
    imagem.thumbnail((max_lado, max_lado), Image.LANCZOS)

    buffer = BytesIO()
    imagem.save(buffer, format=formato, **salvar_kwargs)
    buffer.seek(0)

    nome_base = _nome_base(getattr(arquivo, "name", "foto"))
    return ContentFile(buffer.read()), f"{nome_base}.{extensao}"


def _nome_base(nome):
    """Extrai o nome do arquivo sem diretório nem extensão (para renomear na saída)."""
    base = str(nome).replace("\\", "/").rsplit("/", 1)[-1]
    if "." in base:
        base = base.rsplit(".", 1)[0]
    return base or "foto"
