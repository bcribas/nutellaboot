"""O código curto da máquina e o QR na tela de bloqueio.

A equipe acha a máquina pelo código (4 símbolos tirados do MAC) e vincula o
time pelo hotconfig no celular. O QR leva só `/m/<código>`, sem chave; a tela
de campo recebe o código e o QR nos campos que ela já sabe mostrar, e a tela
nova recebe o bloco `machine`. Nada disso pode tirar a tela de hoje do ar.
"""

import base64

import pytest

from server.app import fsdb
from server.app.services import codigo_maquina as cm

MAC = "52-54-00-00-00-09"
OUTRO = "52-54-00-00-00-01"

ROSTER = [
    {"user_id": "team-001", "name": "Os Batatinhas", "organization": {"id": "unb", "name": "UnB"}},
    {"user_id": "team-002", "name": "Segundos"},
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


def _modo(data_root, valor, lang="pt"):
    fsdb.write_json(
        data_root / "site-images" / "testes3" / "config.json",
        {"values": {"LOCK_MACHINE_CODE": valor, "LANGUAGE": lang}},
    )


def _sobe(client, hm, *macs):
    for mac in macs:
        assert client.post(f"/api/v1/site-images/testes3/machines/{mac}/status", json={}, headers=hm).status_code == 200


def _svg(data_uri):
    assert data_uri.startswith("data:image/svg+xml;base64,")
    return base64.b64decode(data_uri.split(",", 1)[1]).decode()


# --- o código -----------------------------------------------------------------


def test_codigo_e_estavel_e_sem_letras_confusas():
    assert cm.bruto(MAC) == cm.bruto(MAC) == "V26A"  # o dos protótipos
    for i in range(500):
        cod = cm.bruto(f"52-54-00-00-{i // 256:02x}-{i % 256:02x}")
        assert len(cod) == 4 and not set(cod) & set("ILOU")


def test_colisao_na_sede_estende_as_duas():
    """Duas máquinas com o mesmo prefixo ganham mais um símbolo; as outras
    ficam com 4. O hotconfig acha pelo prefixo, então a tela que já mostrava
    o código de 4 continua achando."""
    macs = [f"aa-bb-cc-00-{i // 256:02x}-{i % 256:02x}" for i in range(4000)]
    vistos = {}
    par = None
    for mac in macs:
        cod = cm.bruto(mac)
        if cod in vistos:
            par = (vistos[cod], mac)
            break
        vistos[cod] = mac
    assert par, "4000 MACs sem colisão de 4 símbolos: aumente a amostra"
    codigos = cm.resolver([*par, MAC])
    assert codigos[MAC] == "V26A"
    a, b = codigos[par[0]], codigos[par[1]]
    assert a != b and len(a) >= 5 and len(b) >= 5
    assert a[:4] == b[:4] == cm.bruto(par[0])


@pytest.mark.parametrize("digitado", ["v26a", " V2 6A ", "V26A", "v-26-a"])
def test_normalizar_o_que_se_digita(digitado):
    assert cm.normalizar(digitado) == "V26A"


def test_normalizar_troca_letras_confusas():
    assert cm.normalizar("o1il") == "0111"


def test_qr_e_cartao_branco_em_base64():
    uri = cm.qr_data_uri("https://exemplo/m/V26A")
    svg = _svg(uri)
    assert "%" not in uri  # o lock.js de campo decodifica a query duas vezes
    assert 'fill="#fff"' in svg and "<path" in svg


def test_sem_segno_o_servidor_sobe_e_a_tela_sai_sem_qr(monkeypatch):
    """O deploy é `git pull` + reinício: um `pip install` esquecido não pode
    derrubar o servidor."""
    import builtins

    real = builtins.__import__

    def sem_segno(nome, *a, **k):
        if nome == "segno":
            raise ImportError("sem segno")
        return real(nome, *a, **k)

    cm.qr_svg.cache_clear()
    cm.qr_data_uri.cache_clear()
    monkeypatch.setattr(builtins, "__import__", sem_segno)
    try:
        assert cm.qr_data_uri("https://exemplo/m/SEMQ") == ""
    finally:
        cm.qr_svg.cache_clear()
        cm.qr_data_uri.cache_clear()


# --- a lista de máquinas -------------------------------------------------------


def test_lista_e_detalhe_trazem_o_codigo(client, img, hi, hm):
    _sobe(client, hm, MAC, OUTRO)
    lista = client.get("/api/v1/site-images/testes3/machines", headers=hi).json()["machines"]
    assert {x["mac"]: x["code"] for x in lista} == {MAC: "V26A", OUTRO: "CJMV"}
    um = client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()
    assert um["code"] == "V26A"


# --- a tela de campo (sem `tela=2`) -------------------------------------------


def test_sem_time_com_roster_mostra_codigo_e_qr(client, img, hi, hm, data_root):
    _sobe(client, hm, MAC)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == "V26A"
    assert "hotconfig" in info["organization"]["name"]
    svg = _svg(info["organization"]["logo_url"])
    assert "<path" in svg
    assert "machine" not in info  # a tela de campo não conhece o bloco


def test_qr_leva_so_o_endereco_sem_chave(client, img, hi, hm, monkeypatch):
    """O QR vai fotografado por qualquer um na sala: nada de token."""
    from server.app.settings import settings

    monkeypatch.setattr(settings, "base_url", "https://servidor.exemplo")
    _sobe(client, hm, MAC)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}?tela=2").json()
    assert info["machine"]["url"] == "https://servidor.exemplo/m/V26A"
    texto = repr(info)
    assert img["token"] not in texto and img["machine_key"] not in texto


def test_com_time_o_codigo_vai_no_rodape(client, img, hi, hm):
    _sobe(client, hm, MAC)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    client.put(f"/api/v1/site-images/testes3/machines/{MAC}/binding", json={"user_id": "team-001"}, headers=hi)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == "Os Batatinhas"
    assert info["organization"]["name"] == "UnB"
    assert info["site"].endswith("· máquina V26A")


def test_nome_livre_tambem_conta_como_time(client, img, hi, hm, data_root):
    _modo(data_root, "always", "en")
    _sobe(client, hm, MAC)
    client.put(f"/api/v1/site-images/testes3/machines/{MAC}/binding", json={"name": "Equipe Livre"}, headers=hi)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == "Equipe Livre"
    assert info["site"].endswith("· machine V26A")


def test_auto_sem_roster_e_a_tela_de_hoje(client, img, hm):
    _sobe(client, hm, MAC)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == "" and info["organization"]["logo_url"] == ""
    assert "V26A" not in info["site"]


def test_auto_nao_conta_entrada_criada_pelo_login(client, img, hi, hm):
    """O login do juiz cria a entrada do roster (`source: binding`): isso não
    quer dizer que a sede vincula máquina pelo celular."""
    _sobe(client, hm, MAC, OUTRO)
    r = client.put(
        f"/api/v1/site-images/testes3/machines/{OUTRO}/binding",
        json={"user_id": "moj-1", "name": "Do Juiz", "create_roster_entry": True},
        headers=hi,
    )
    assert r.status_code == 200
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == ""


def test_never_e_a_tela_generica_mesmo_com_roster(client, img, hi, hm, data_root):
    _modo(data_root, "never")
    _sobe(client, hm, MAC)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    for q in ("", "?tela=2"):
        info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}{q}").json()
        assert info["team"]["name"] == "" and "machine" not in info
        assert "V26A" not in repr(info)


def test_always_sem_roster_mostra(client, img, hm, data_root):
    _modo(data_root, "always", "es")
    _sobe(client, hm, MAC)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == "V26A"
    assert info["organization"]["name"].startswith("Máquina sin equipo")


def test_falha_no_codigo_devolve_a_tela_de_hoje(client, img, hi, hm, monkeypatch):
    _sobe(client, hm, MAC)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)

    def quebra(*a, **k):
        raise RuntimeError("defeito")

    monkeypatch.setattr(cm, "da_maquina", quebra)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()
    assert info["team"]["name"] == "" and info["image"] == "testes3"


# --- a tela nova (`tela=2`) e a versão do vínculo ------------------------------


def test_tela_nova_recebe_o_bloco_e_os_dados_limpos(client, img, hi, hm):
    _sobe(client, hm, MAC)
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    info = client.get(f"/boot/v3/testes3/lockinfo/{MAC}?tela=2").json()
    assert info["team"]["name"] == "" and info["organization"]["logo_url"] == ""
    maq = info["machine"]
    assert maq["code"] == "V26A" and maq["bound"] is False and maq["lang"] == "pt"
    assert "<path" in _svg(maq["qr"])
    assert info["version"] == 0


def test_lockstate_com_versao_muda_quando_vincula(client, img, hi, hm):
    _sobe(client, hm, MAC)
    rota = f"/boot/v3/testes3/machines/{MAC}/lockstate"
    assert client.get(rota + "?versao=1").text == "unlocked\n"
    fsdb.write_json(img_dir(client, MAC) / "lockstate.json", {"locked": True})
    # sem o parâmetro, o texto de sempre (a tela de campo compara inteiro)
    assert client.get(rota).text == "locked\n"
    assert client.get(rota + "?versao=1").text == "locked 0\n"
    client.put("/api/v1/site-images/testes3/roster", json={"roster": ROSTER}, headers=hi)
    client.put(f"/api/v1/site-images/testes3/machines/{MAC}/binding", json={"user_id": "team-001"}, headers=hi)
    v = int(client.get(rota + "?versao=1").text.split()[1])
    assert v > 0
    assert client.get(f"/boot/v3/testes3/lockinfo/{MAC}?tela=2").json()["version"] == v
    assert client.get(rota).text == "locked\n"


def img_dir(client, mac):
    from server.app.services import machines as m

    return m.machine_dir("testes3", mac)


# --- a página /m/ ------------------------------------------------------------


@pytest.mark.parametrize("codigo", ["V26A", "NAOEXISTE", "x" * 40])
def test_pagina_m_e_a_mesma_para_qualquer_codigo(client, codigo):
    """Não pode virar oráculo de quais máquinas existem."""
    r = client.get(f"/m/{codigo}")
    assert r.status_code == 200
    assert r.content == client.get("/m/V26A").content
    assert b"m_what" in r.content


def test_nginx_serve_a_pagina_m():
    from pathlib import Path

    conf = (Path(__file__).resolve().parents[1] / "deploy" / "nginx-nutellaboot3.conf").read_text()
    bloco = conf[conf.index("location /m/") :]
    assert "try_files $uri /m/index.html;" in bloco[: bloco.index("}")]
