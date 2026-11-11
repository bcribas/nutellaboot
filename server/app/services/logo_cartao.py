"""O logotipo reduzido que vai embutido no lockinfo da tela de bloqueio.

Na final de 07/11/2026 a frota inteira travou de uma vez e o lockinfo, com o
logo cru embutido (PNG de até 1,1 MB, SVG de até 1,6 MB, base64 duas vezes),
não chegou inteiro em 8 s a 28 máquinas: a tela recebeu JSON cortado e não
abriu. Aqui cada logo vira, UMA vez por arquivo, um PNG do tamanho da moldura
do cartão (alguns KB), guardado ao lado do original e em memória; o lockinfo
só copia o texto pronto.

O derivado mora em `roster/logos-cartao/`, FORA de `roster/logos/`: a lista de
organizações com logo (`services.roster.logos`) lê os nomes daquela pasta.
"""

from __future__ import annotations

import base64
import io
import logging
import re
import threading
from pathlib import Path

from .. import fsdb
from . import store

log = logging.getLogger(__name__)

# a moldura do logo dentro do cartão (CARTAO em routers/roster.py)
LARGURA, ALTURA = 408, 256
# acima disso, mesmo reduzido, o logo não vai: o cartão é baixado pela sala
# inteira no mesmo instante do bloqueio
PNG_MAX = 96 * 1024
# um PNG pequeno de dimensão absurda ainda explode na memória ao abrir
PIXELS_MAX = 40_000_000

ORG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")

CARTAO = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="320" viewBox="0 0 480 320">'
    '<rect width="480" height="320" rx="28" fill="#fff"/>'
    '<image x="36" y="32" width="408" height="256" preserveAspectRatio="xMidYMid meet" href="{}"/>'
    "</svg>"
)

_cache: dict[tuple[str, str], tuple[tuple, str]] = {}
_trava = threading.Lock()


def org_valida(org_id: str) -> bool:
    """O id vira nome de arquivo e padrão de busca: só letras, dígitos, `.`,
    `_` e `-`. Um `*` no id apagava os logos de todas as organizações."""
    return bool(org_id) and ORG_RE.fullmatch(org_id) is not None and ".." not in org_id


def _original(image: str, org_id: str) -> Path | None:
    d = store.site_image_dir(image) / "roster" / "logos"
    for ext in ("svg", "png"):
        f = d / f"{org_id}.{ext}"
        if f.is_file():
            return f
    return None


def _derivado(image: str, org_id: str) -> Path:
    return store.site_image_dir(image) / "roster" / "logos-cartao" / f"{org_id}.png"


# só referências internas ou embutidas: o resvg resolve `href` de arquivo, e
# um SVG enviado pelo integrador poderia pedir uma imagem do disco do servidor
_HREF_EXTERNO = re.compile(r"""((?:xlink:)?href)\s*=\s*(["'])(?!#|data:)[^"']*\2""", re.I)


def _png_de_svg(svg: bytes) -> bytes:
    import resvg_py

    texto = _HREF_EXTERNO.sub(r'\1=\2#\2', svg.decode("utf-8", errors="replace"))
    # dpi explícito: com o 0 padrão, largura em "in" ou "mm" vira tamanho zero
    return bytes(resvg_py.svg_to_bytes(svg_string=texto, width=LARGURA * 2, dpi=96))


def reduzir(conteudo: bytes, svg: bool) -> bytes:
    """O logo como PNG que cabe em LARGURA x ALTURA. Levanta exceção se não
    der (arquivo corrompido, dimensão absurda, maior que PNG_MAX)."""
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = PIXELS_MAX
    if svg:
        conteudo = _png_de_svg(conteudo)
    with Image.open(io.BytesIO(conteudo)) as img:
        img.load()
        img = img.convert("RGBA")
    img.thumbnail((LARGURA, ALTURA), Image.Resampling.LANCZOS)
    saida = io.BytesIO()
    img.save(saida, "PNG", optimize=True)
    if saida.tell() > PNG_MAX // 2:
        # paleta de 256 cores com alfa: logo é desenho de poucas cores, e a
        # diferença não aparece na moldura
        saida = io.BytesIO()
        img.quantize(256, method=Image.Quantize.FASTOCTREE).save(saida, "PNG", optimize=True)
    dados = saida.getvalue()
    if len(dados) > PNG_MAX:
        raise ValueError(f"logo reduzido ainda tem {len(dados)} bytes")
    return dados


def gerar(image: str, org_id: str) -> bytes | None:
    """Gera (ou regera) o derivado de disco a partir do original. Devolve o
    PNG, ou None quando não há original ou ele não serve."""
    orig = _original(image, org_id)
    if orig is None:
        return None
    try:
        png = reduzir(orig.read_bytes(), orig.suffix == ".svg")
    except Exception as e:  # logo ruim não pode derrubar a tela de bloqueio
        log.warning("logo %s/%s não reduzido: %s", image, org_id, e)
        return None
    fsdb.write_bytes(_derivado(image, org_id), png)
    return png


def esquecer(image: str, org_id: str) -> None:
    """Chamado quando o logo muda: tira o derivado e a memória."""
    with _trava:
        _cache.pop((image, org_id), None)
    _derivado(image, org_id).unlink(missing_ok=True)


def data_uri(image: str, org_id: str) -> str:
    """O cartão pronto (data: URI em base64), ou "" sem logo utilizável.

    Em base64 por fora porque o lock.js em campo decodifica a query duas vezes
    (URLSearchParams e decodeURIComponent): um %22 viraria aspas no <img>."""
    if not org_valida(org_id):
        return ""
    orig = _original(image, org_id)
    if orig is None:
        return ""
    st = orig.stat()
    chave = (str(orig), st.st_mtime_ns, st.st_size)
    with _trava:
        pronto = _cache.get((image, org_id))
    if pronto and pronto[0] == chave:
        return pronto[1]
    der = _derivado(image, org_id)
    png = None
    if der.is_file() and der.stat().st_mtime_ns >= st.st_mtime_ns:
        png = der.read_bytes()
    if png is None:
        png = gerar(image, org_id)
    texto = ""
    if png:
        logo = "data:image/png;base64," + base64.b64encode(png).decode()
        texto = "data:image/svg+xml;base64," + base64.b64encode(CARTAO.format(logo).encode()).decode()
    with _trava:
        _cache[(image, org_id)] = (chave, texto)
    return texto
