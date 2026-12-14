"""O código curto da máquina: o que a tela de bloqueio mostra e o hotconfig acha.

Achar "a máquina do canto" pelo MAC é o que travava a equipe na hora de dizer
qual time está em qual máquina. O código são 4 símbolos do base32 de Crockford
(sem I, L, O, U) tirados do sha256 do MAC normalizado: o mesmo computador tem
sempre o mesmo código, sem estado guardado. Na final LATAM de 2026 (18 sedes,
869 máquinas) não houve colisão com 4; quando duas máquinas da MESMA sede caem
no mesmo prefixo, as duas ganham mais um símbolo. Por isso o hotconfig acha
pelo prefixo: a tela que já mostrava o código de 4 continua achando a máquina.

O código é um apelido, nunca uma credencial. Nenhuma rota sem autenticação
diz se um código existe; quem resolve código em máquina é o hotconfig, com a
chave da sede.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import logging
import re

from . import machines as m

log = logging.getLogger(__name__)

ALFABETO = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
TAMANHO = 4
# 8 símbolos são 40 bits: duas máquinas da mesma sede não chegam lá
TAMANHO_MAX = 8

MODOS = ("auto", "always", "never")

# o que se digita errado no celular: O no lugar de 0, I e L no lugar de 1
_TROCAS = str.maketrans({"O": "0", "I": "1", "L": "1"})


def bruto(mac: str, n: int = TAMANHO) -> str:
    h = int.from_bytes(hashlib.sha256(mac.encode()).digest(), "big")
    return "".join(ALFABETO[(h >> (256 - 5 * (i + 1))) & 31] for i in range(n))


def resolver(macs: list[str]) -> dict[str, str]:
    """O código de cada MAC dentro de um conjunto (a sede): o prefixo mais
    curto, a partir de 4, que não se repete no grupo que colidiu."""
    out: dict[str, str] = {}
    pendentes = list(dict.fromkeys(macs))
    n = TAMANHO
    while pendentes:
        grupos: dict[str, list[str]] = {}
        for mac in pendentes:
            grupos.setdefault(bruto(mac, n), []).append(mac)
        pendentes = []
        for cod, membros in grupos.items():
            if len(membros) == 1 or n >= TAMANHO_MAX:
                for mac in membros:
                    out[mac] = cod
            else:
                pendentes += membros
        n += 1
    return out


def da_sede(image_id: str) -> dict[str, str]:
    return resolver(m.list_macs(image_id))


def da_maquina(image_id: str, mac: str) -> str:
    """O código de uma máquina; a que ainda não reportou nada entra na conta
    como se já estivesse na sede."""
    macs = m.list_macs(image_id)
    if mac not in macs:
        macs.append(mac)
    return resolver(macs)[mac]


def normalizar(texto: str) -> str:
    """O texto digitado como comparável com o código: maiúsculo, sem espaço
    nem hífen, O vira 0, I e L viram 1."""
    return re.sub(r"[^0-9A-Z]", "", str(texto).upper().translate(_TROCAS))


def url(base_url: str, codigo: str) -> str:
    return f"{base_url.rstrip('/')}/m/{codigo}"


def _caminho(matriz) -> str:
    d = []
    for y, linha in enumerate(matriz):
        x = 0
        while x < len(linha):
            if linha[x]:
                ini = x
                while x < len(linha) and linha[x]:
                    x += 1
                d.append(f"M{ini} {y}h{x - ini}v1h-{x - ini}z")
            else:
                x += 1
    return "".join(d)


@functools.lru_cache(maxsize=4096)
def qr_svg(texto: str) -> str | None:
    """O QR num cartão branco quadrado, com a margem que o leitor exige.

    `segno` é importado aqui e não no topo: o deploy é `git pull` + reinício,
    e um `pip install` esquecido não pode impedir o servidor de subir. Sem ele,
    a tela mostra só o código."""
    try:
        import segno
    except ImportError:
        log.warning("segno ausente: a tela de bloqueio mostra o código sem o QR")
        return None
    q = segno.make_qr(texto, error="m", boost_error=False)
    lado, _ = q.symbol_size(border=0)
    borda = 4
    total = lado + 2 * borda
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total * 10}" height="{total * 10}" '
        f'viewBox="0 0 {total} {total}" shape-rendering="crispEdges">'
        f'<rect width="{total}" height="{total}" fill="#fff"/>'
        f'<path transform="translate({borda} {borda})" fill="#000" d="{_caminho(q.matrix)}"/>'
        "</svg>"
    )


@functools.lru_cache(maxsize=4096)
def qr_data_uri(texto: str) -> str:
    # base64 e nunca %-codificado: o lock.js em campo decodifica a query duas
    # vezes, e um "%" no cartão quebrava a tela
    svg = qr_svg(texto)
    if not svg:
        return ""
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
