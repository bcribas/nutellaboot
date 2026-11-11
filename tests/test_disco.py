"""Espaço em disco: alerta de home/raiz baixa e o portão do destrave da sala.

As sedes da final de 07/11/2026 relataram máquinas começando a prova com
poucos GB livres na home; os times usaram até ~3 GB em 5 h. O mínimo é o
campo MIN_HOME_FREE_GB (padrão 10 GB)."""

import json

import pytest

from server.app import fsdb
from server.app.services import disco, machines as m

MAC = "52-54-00-12-34-56"
OUTRO = "52-54-00-99-99-99"
GB = 1024


@pytest.fixture
def img(data_root, image_testes3):
    fsdb.write_json(data_root / "models" / "t" / "model.json", {"layers": []})
    return image_testes3


@pytest.fixture
def hm(img):
    return {"X-NB-Machine-Key": img["machine_key"]}


@pytest.fixture
def hi(img):
    return {"Authorization": f"Bearer {img['token']}"}


def _status(client, hm, mac, home_gb=None, raiz_gb=None):
    sd = {}
    if home_gb is not None:
        sd.update(home_free_mb=int(home_gb * GB), home_used_mb=1000, home_pct=10)
    if raiz_gb is not None:
        sd["root_free_mb"] = int(raiz_gb * GB)
    r = client.post(f"/api/v1/site-images/testes3/machines/{mac}/status", json={"sysdisk": sd}, headers=hm)
    assert r.status_code == 200, r.text


def _alertas(client, hi, mac):
    r = client.get("/api/v1/site-images/testes3/alerts", headers=hi)
    assert r.status_code == 200, r.text
    return [a for a in r.json()["alerts"] if a.get("mac") == mac]


def _tipos(client, hi, mac):
    return [a["kind"] for a in _alertas(client, hi, mac)]


def test_home_baixa_sobe_alerta_uma_vez(client, img, hm, hi):
    _status(client, hm, MAC, home_gb=3)
    _status(client, hm, MAC, home_gb=2.5)
    assert _tipos(client, hi, MAC) == ["disk.home_low"]
    a = _alertas(client, hi, MAC)[0]
    assert a["free_mb"] == 3 * GB and a["min_mb"] == 10 * GB
    assert "3.0 GB livres na home" in a["detail"]


def test_alerta_dispensado_nao_volta_enquanto_continua_cheia(client, img, hm, hi):
    """O alerta é de mudança de estado: dispensar uma máquina que continua
    cheia não pode trazê-lo de volta a cada status (45 s)."""
    _status(client, hm, MAC, home_gb=3)
    alerta = _alertas(client, hi, MAC)[0]
    r = client.post(f"/api/v1/site-images/testes3/machines/{MAC}/alerts/{alerta['id']}/dismiss", headers=hi)
    assert r.status_code == 200, r.text
    _status(client, hm, MAC, home_gb=3)
    assert _tipos(client, hi, MAC) == []
    # passou do limite com folga e voltou a cair: é estado novo
    _status(client, hm, MAC, home_gb=15)
    _status(client, hm, MAC, home_gb=4)
    assert _tipos(client, hi, MAC) == ["disk.home_low"]


def test_raiz_em_ram_baixa(client, img, hm, hi):
    """Na 26cbdodr a raiz (overlay em RAM) encheu e a telemetria parou."""
    _status(client, hm, MAC, home_gb=50, raiz_gb=0.3)
    assert _tipos(client, hi, MAC) == ["disk.root_low"]


def test_agente_sem_sysdisk_nao_alarma(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    assert _tipos(client, hi, MAC) == []


def test_destrave_da_sala_pula_home_baixa(client, img, hm, hi):
    _status(client, hm, MAC, home_gb=2)
    _status(client, hm, OUTRO, home_gb=40)
    client.post("/api/v1/site-images/testes3/lock", headers=hi)

    r = client.post("/api/v1/site-images/testes3/unlock", headers=hi)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["machines"] == 1
    assert corpo["skipped"] == [{"mac": MAC, "home_free_mb": 2 * GB}]
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "locked"
    assert client.get(f"/boot/v3/testes3/machines/{OUTRO}/lockstate").text.strip() == "unlocked"

    # o destrave da máquina sozinha é o "forçar" de quem já olhou
    assert client.post(f"/api/v1/site-images/testes3/machines/{MAC}/unlock", headers=hi).status_code == 200
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "unlocked"


def test_cantouch_da_sala_pula_e_lista_explicita_forca(client, img, hm, hi):
    _status(client, hm, MAC, home_gb=2)
    _status(client, hm, OUTRO, home_gb=40)
    client.post("/api/v1/site-images/testes3/commands", json={"command": "donottouch", "target": "all"}, headers=hi)

    r = client.post("/api/v1/site-images/testes3/commands", json={"command": "cantouch", "target": "all"}, headers=hi)
    assert r.json()["machines"] == 1 and r.json()["skipped"][0]["mac"] == MAC
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "locked"

    r = client.post("/api/v1/site-images/testes3/commands", json={"command": "cantouch", "target": [MAC]}, headers=hi)
    assert r.json()["machines"] == 1 and "skipped" not in r.json()
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "unlocked"


def test_status_anterior_a_limpeza_nao_barra(client, img, hm, hi, monkeypatch):
    """O precontest limpa a home e volta antes de a limpeza acabar. O status
    que chegou antes de a limpeza assentar não barra a máquina: ela destrava,
    e vai na lista `unverified` para quem destravou olhar."""
    _status(client, hm, MAC, home_gb=2)
    r = client.post("/api/v1/site-images/testes3/commands", json={"command": "precontest", "target": [MAC]}, headers=hi)
    cid = r.json()["command_id"]
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/commands/{cid}/ack", json={"status": "done"}, headers=hm)
    _status(client, hm, MAC, home_gb=2)  # colhido no meio da limpeza

    corpo = client.post("/api/v1/site-images/testes3/unlock", headers=hi).json()
    assert corpo["skipped"] == [] and corpo["unverified"] == [{"mac": MAC, "home_free_mb": 2 * GB}]
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "unlocked"

    # passado o tempo de assentar, o status seguinte vale
    monkeypatch.setattr(disco, "LIMPEZA_ASSENTA_S", -10**9)
    client.post("/api/v1/site-images/testes3/lock", headers=hi)
    corpo = client.post("/api/v1/site-images/testes3/unlock", headers=hi).json()
    assert [x["mac"] for x in corpo["skipped"]] == [MAC]


def test_sem_minimo_nao_ha_portao(client, img, hm, hi, monkeypatch):
    monkeypatch.setattr(disco, "minimo_home_mb", lambda image: 0)
    _status(client, hm, MAC, home_gb=1)
    client.post("/api/v1/site-images/testes3/lock", headers=hi)
    corpo = client.post("/api/v1/site-images/testes3/unlock", headers=hi).json()
    assert corpo["machines"] == 1 and corpo["skipped"] == []


def test_minimo_vem_do_formulario(img):
    assert disco.minimo_home_mb("testes3") == 10 * GB


def test_lockinfo_avisa_a_tela(client, img, hm):
    _status(client, hm, MAC, home_gb=2)
    assert client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()["warning"] == "low_disk"
    _status(client, hm, OUTRO, home_gb=40)
    assert client.get(f"/boot/v3/testes3/lockinfo/{OUTRO}").json()["warning"] == ""


def test_destrave_da_frota_tambem_pula(client, img, hm, admin_key):
    _status(client, hm, MAC, home_gb=2)
    _status(client, hm, OUTRO, home_gb=40)
    ha = {"Authorization": f"Bearer {admin_key}"}
    r = client.post("/api/v1/commands", json={"command": "cantouch", "targets": {"testes3": "all"}}, headers=ha)
    assert r.status_code == 200, r.text
    res = r.json()["results"]["testes3"]
    assert res["machines"] == 1 and res["skipped"][0]["mac"] == MAC


def test_modo_live_fica_isento(client, img, hm, hi):
    """Home na RAM só por escolha (modo live, persistenthome=n): sem alerta de
    home, sem portão, sem aviso na tela. O agente de campo não diz o tipo, mas
    home e raiz no mesmo sistema de arquivos têm o mesmo espaço livre."""
    _status(client, hm, MAC, home_gb=6, raiz_gb=6)
    assert _tipos(client, hi, MAC) == []
    client.post("/api/v1/site-images/testes3/lock", headers=hi)
    corpo = client.post("/api/v1/site-images/testes3/unlock", headers=hi).json()
    assert corpo["skipped"] == [] and corpo["machines"] == 1
    assert client.get(f"/boot/v3/testes3/lockinfo/{MAC}").json()["warning"] == ""
    maq = client.get("/api/v1/site-images/testes3/machines", headers=hi).json()["machines"][0]
    assert maq["home_in_ram"] is True and maq["disk_low"] is False


def test_agente_novo_diz_o_tipo_da_home(client, img, hm, hi):
    sd = {"home_free_mb": 2 * GB, "root_free_mb": 9 * GB, "home_kind": "ram"}
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={"sysdisk": sd}, headers=hm)
    assert _tipos(client, hi, MAC) == []
    sd["home_kind"] = "ntfs"
    client.post(f"/api/v1/site-images/testes3/machines/{OUTRO}/status", json={"sysdisk": sd}, headers=hm)
    assert _tipos(client, hi, OUTRO) == ["disk.home_low"]
