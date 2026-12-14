"""Roster, vínculo usuário↔máquina, dados da tela de bloqueio e SSE."""


import base64

import pytest

from server.app import fsdb

MAC = "52-54-00-12-34-56"

ROSTER = [
    {
        "user_id": "team-001",
        "name": "Os Batatinhas",
        "display_name": "UnB — Os Batatinhas",
        "organization": {"id": "unb", "name": "Universidade de Brasília"},
        "country": "BRA",
        "seat": "012",
    },
    {"user_id": "team-002", "name": "Segundos", "organization": {"id": "usp"}, "country": "BRA"},
]


@pytest.fixture
def img(data_root, image_testes3):
    fsdb.write_json(data_root / "models" / "t" / "model.json", {"layers": []})
    return image_testes3


@pytest.fixture
def hi(img):
    return {"Authorization": f"Bearer {img['token']}"}


@pytest.fixture
def hm(img):
    return {"X-NB-Machine-Key": img["machine_key"]}


def test_roster_upload_and_read(client, img, hi):
    r = client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    assert r.status_code == 200
    assert r.json()["entries"] == 2
    assert len(client.get("/api/v1/site-images/testes3/roster", headers=hi).json()["roster"]) == 2


def test_roster_requires_user_id(client, img, hi):
    r = client.put("/api/v1/site-images/testes3/roster", json={"roster": [{"name": "x"}]}, headers=hi)
    assert r.status_code == 400


def test_logo_upload_and_serve(client, img, hi):
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>'
    r = client.put(
        "/api/v1/site-images/testes3/roster/logos/unb",
        files={"file": ("unb.svg", svg, "image/svg+xml")},
        headers=hi,
    )
    assert r.status_code == 200 and r.json()["format"] == "svg"

    r = client.get("/boot/v3/testes3/roster/logos/unb")
    assert r.status_code == 200
    assert r.content == svg


def test_logo_rejects_arbitrary_file(client, img, hi):
    r = client.put(
        "/api/v1/site-images/testes3/roster/logos/unb",
        files={"file": ("x.svg", b"#!/bin/sh\nrm -rf /", "image/svg+xml")},
        headers=hi,
    )
    assert r.status_code == 400


def test_logo_path_traversal_blocked(client, img, hi):
    """O CGI de registro do nb2 interpolava parâmetros do usuário direto em
    `rm` e `ln -s`. Aqui identificadores com caminho são recusados."""
    from fastapi import HTTPException

    from server.app.routers.roster import logo_response

    r = client.put(
        "/api/v1/site-images/testes3/roster/logos/..%2F..%2Fetc",
        files={"file": ("x.png", b"\x89PNG1234", "image/png")},
        headers=hi,
    )
    assert r.status_code >= 400

    for maldoso in ("../../etc/passwd", "a/b", ".."):
        with pytest.raises(HTTPException):
            logo_response("testes3", maldoso)


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="50"><rect width="100" height="50" fill="#123"/></svg>'


def _png(largura: int, altura: int) -> bytes:
    import io

    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (largura, altura), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((0, 0, largura - 1, altura - 1), fill=(200, 30, 30, 255))
    saida = io.BytesIO()
    img.save(saida, "PNG")
    return saida.getvalue()


def _logo_do_cartao(logo_url: str):
    """O logo que vai dentro do cartão, aberto como imagem: a única <image>."""
    import io

    from PIL import Image

    prefixo = "data:image/svg+xml;base64,"
    assert logo_url.startswith(prefixo), logo_url[:40]
    # o lock.js decodifica a query duas vezes: nada de % no que vai no src
    assert "%" not in logo_url
    cartao = base64.b64decode(logo_url[len(prefixo):]).decode()
    assert cartao.count("<image ") == 1 and 'fill="#fff"' in cartao
    href = cartao.split(' href="', 1)[1].split('"', 1)[0]
    assert href.startswith("data:image/png;base64,")
    return Image.open(io.BytesIO(base64.b64decode(href.split(",", 1)[1])))


def _sobe_logo(client, hi, org, nome, conteudo, tipo):
    return client.put(
        f"/api/v1/site-images/testes3/roster/logos/{org}",
        files={"file": (nome, conteudo, tipo)},
        headers=hi,
    )


def _vincula(client, hi, hm):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    client.put(
        f"/api/v1/site-images/testes3/machines/{MAC}/binding",
        json={"user_id": "team-001"},
        headers=hi,
    )


def test_binding_and_lockinfo(client, img, hi, hm):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    _sobe_logo(client, hi, "unb", "unb.svg", SVG, "image/svg+xml")

    r = client.put(
        f"/api/v1/site-images/testes3/machines/{MAC}/binding",
        json={"user_id": "team-001"},
        headers=hi,
    )
    assert r.status_code == 200

    # é isto que a tela de bloqueio consome (equivalente ao gradiente8 do nb2)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["display_name"] == "UnB — Os Batatinhas"
    assert info["organization"]["name"] == "Universidade de Brasília"
    # embutido: o tema é file://, um caminho relativo nunca chegaria ao servidor;
    # e o SVG vai desenhado, no tamanho da moldura
    logo = _logo_do_cartao(info["organization"]["logo_url"])
    assert logo.size[0] <= 408 and logo.size[1] <= 256
    assert info["country"] == "BRA"
    assert info["seat"] == "012"

    assert client.get("/api/v1/site-images/testes3/bindings", headers=hi).json()["bindings"][0]["mac"] == MAC

    assert client.delete(f"/api/v1/site-images/testes3/machines/{MAC}/binding", headers=hi).status_code == 204
    # sem time, numa sede com roster, a tela mostra o código da máquina no
    # lugar do nome (tests/test_codigo_maquina.py); o time não fica
    sem_time = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert sem_time["team"]["name"] == "FWH8"
    assert sem_time["country"] == "" and sem_time["seat"] == ""


def test_logo_grande_vai_reduzido(client, img, hi, hm):
    """Na final de 07/11/2026 o lockinfo levava o PNG cru (até 1,1 MB) e a sala
    inteira não o recebeu em 8 s: 28 telas não abriram. Reduzido, o lockinfo
    cabe em poucos KB, e o derivado não aparece como organização."""
    _vincula(client, hi, hm)
    assert _sobe_logo(client, hi, "unb", "unb.png", _png(3000, 1500), "image/png").status_code == 200
    resposta = client.get(f"/boot/v3/testes3/lockinfo/{MAC}")
    assert len(resposta.content) < 100 * 1024
    logo = _logo_do_cartao(resposta.json()["organization"]["logo_url"])
    assert logo.size == (408, 204)
    assert client.get("/api/v1/site-images/testes3/roster", headers=hi).json()["logos"] == ["unb"]


def test_logo_trocado_troca_o_cartao(client, img, hi, hm):
    _vincula(client, hi, hm)
    _sobe_logo(client, hi, "unb", "unb.png", _png(200, 200), "image/png")
    antes = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()["organization"]["logo_url"]
    _sobe_logo(client, hi, "unb", "unb.svg", SVG, "image/svg+xml")
    depois = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()["organization"]["logo_url"]
    assert antes != depois
    assert _logo_do_cartao(depois).size == (408, 204)


def test_logo_que_nao_abre_fica_de_fora(client, img, hi, hm):
    """Logo corrompido não derruba o lockinfo: a tela sai sem logo."""
    _vincula(client, hi, hm)
    _sobe_logo(client, hi, "unb", "unb.png", b"\x89PNG" + b"lixo" * 100, "image/png")
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["organization"]["logo_url"] == ""
    assert info["team"]["display_name"] == "UnB — Os Batatinhas"


def test_svg_nao_le_arquivo_do_servidor(tmp_path):
    """O SVG vem do integrador: `href` de arquivo não pode puxar imagem do
    disco do servidor para dentro do cartão."""
    from server.app.services import logo_cartao

    alvo = tmp_path / "segredo.png"
    alvo.write_bytes(_png(50, 50))
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="50" height="50"><image width="50" height="50" xlink:href="{alvo}"/></svg>'
    ).encode()
    from PIL import Image
    import io

    png = Image.open(io.BytesIO(logo_cartao.reduzir(svg, True))).convert("RGBA")
    assert png.getextrema()[3] == (0, 0)  # nada desenhado: a imagem foi ignorada


def test_put_logo_recusa_curinga(client, img, hi):
    """`*` como organização apagava os logos de todas (glob)."""
    _sobe_logo(client, hi, "unb", "unb.svg", SVG, "image/svg+xml")
    for maldoso in ("*", "a*", "[a-z]", ".oculto"):
        assert _sobe_logo(client, hi, maldoso, "x.svg", SVG, "image/svg+xml").status_code == 400
    assert client.get("/api/v1/site-images/testes3/roster", headers=hi).json()["logos"] == ["unb"]


def test_logo_embutido_recusa_org_com_caminho(img):
    """O id da organização vem do roster: com barra ou `..`, o lockinfo leria
    um .svg ou .png fora da pasta dos logos."""
    from server.app.routers.roster import _logo_url

    for maldoso in ("../../etc/passwd", "a/b", "..", ""):
        assert _logo_url("testes3", maldoso) == ""


def test_binding_rejects_unknown_user(client, img, hi, hm):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    r = client.put(
        f"/api/v1/site-images/testes3/machines/{MAC}/binding",
        json={"user_id": "nao-existe"},
        headers=hi,
    )
    assert r.status_code == 404


def test_binding_requires_auth(client, img, hm):
    """No nb2 o registro time↔máquina era um CGI sem autenticação nenhuma."""
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    r = client.put(f"/api/v1/site-images/testes3/machines/{MAC}/binding", json={"name": "x"})
    assert r.status_code == 401


def test_lockinfo_has_no_secrets(client, img, hi, hm):
    """A tela de bloqueio é servida sem autenticação: só pode conter o que
    já seria visível na sala."""
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    texto = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").text
    assert "nb3i_" not in texto and "nb3m_" not in texto and "HASH" not in texto


def test_sse_requires_valid_token(client, img):
    with client.stream("GET", "/api/v1/site-images/testes3/events?tk=errado") as r:
        assert r.status_code == 401


@pytest.mark.parametrize("escopos", [["labs:read"], ["commands:write", "webhooks:write"]])
def test_sse_recusa_chave_de_servico_sem_escopo_de_leitura(client, img, escopos):
    """O fluxo leva MAC, status e comando de cada máquina. A chave do telão
    (`labs:read`, só agregados) entrava nele com escopo nenhum. O lado que abre
    (`machines:read` ou `roster:read`) está em `test_live_server.py`: o
    TestClient não termina um fluxo que não termina."""
    from server.app.services import keys

    chave = keys.servico_criar("telao", escopos, [], "admin" if escopos == ["labs:read"] else "")["key"]
    with client.stream("GET", f"/api/v1/site-images/testes3/events?tk={chave}") as r:
        assert r.status_code == 403
        r.read()
        assert r.json()["code"] == "insufficient_scope"
