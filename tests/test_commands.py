"""Fila de comandos, long-poll e bloqueio de tela."""

import threading
import time

import pytest

from server.app import fsdb
from server.app.services import machines as m

MAC = "52-54-00-12-34-56"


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


def test_status_ingest_creates_machine(client, img, hm, hi):
    r = client.post(
        f"/api/v1/site-images/testes3/machines/{MAC}/status",
        json={"hardware": {"memtotal": "16G"}, "operations": {"screen-lock": "NO"}},
        headers=hm,
    )
    assert r.status_code == 200
    assert r.json()["pending_commands"] == 0

    r = client.get("/api/v1/site-images/testes3/machines", headers=hi)
    machines = r.json()["machines"]
    assert len(machines) == 1
    assert machines[0]["mac"] == MAC
    assert machines[0]["online"] is True
    assert machines[0]["status"]["hardware"]["memtotal"] == "16G"


def test_status_requires_machine_key(client, img):
    r = client.post(
        f"/api/v1/site-images/testes3/machines/{MAC}/status",
        json={},
        headers={"X-NB-Machine-Key": "nb3m_errada"},
    )
    assert r.status_code == 401


def test_mac_is_validated(client, img, hm):
    r = client.post("/api/v1/site-images/testes3/machines/nao-e-mac/status", json={}, headers=hm)
    assert r.status_code == 400


def test_identificacao_invalida_fica_registrada(client, img, hm, hi):
    """Um agente com a detecção de MAC quebrada leva 400 em tudo — inclusive no
    status, então a máquina nunca chega a existir. O painel ficava vazio, sem
    dizer que alguém estava tentando: foram 4320 requisições rejeitadas em ~30
    horas antes de alguém olhar o log do servidor."""
    for _ in range(3):
        client.post("/api/v1/site-images/testes3/machines/enp0s3%5C/status", json={}, headers=hm)

    r = client.get("/api/v1/site-images/testes3/machines", headers=hi)
    assert r.status_code == 200, r.text
    assert r.json()["machines"] == []
    rejeitadas = r.json()["rejected"]
    assert len(rejeitadas) == 1
    assert rejeitadas[0]["id"] == "enp0s3\\"
    assert rejeitadas[0]["count"] == 3


def test_com_maquina_de_verdade_o_aviso_some(client, img, hm, hi):
    """O aviso é para o painel vazio: com máquina reportando, ele só atrapalha."""
    client.post("/api/v1/site-images/testes3/machines/naoemac/status", json={}, headers=hm)
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    r = client.get("/api/v1/site-images/testes3/machines", headers=hi)
    assert len(r.json()["machines"]) == 1
    assert "rejected" not in r.json()


def test_sem_chave_de_maquina_nao_registra_nada(client, img, hi):
    """Só agente nosso entra no registro: senão qualquer um enche o arquivo
    de fora, sem credencial nenhuma."""
    client.post("/api/v1/site-images/testes3/machines/lixo/status", json={})
    r = client.get("/api/v1/site-images/testes3/machines", headers=hi)
    assert "rejected" not in r.json()


def test_command_allowlist(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    r = client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "rm -rf /", "target": "all"},
        headers=hi,
    )
    assert r.status_code == 400
    # o comando de RCE do nb2 não existe mais
    r = client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "mlupdatecommands", "target": "all"},
        headers=hi,
    )
    assert r.status_code == 400


def test_command_lifecycle_enqueue_poll_ack(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    r = client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "cleanhomenow", "target": "all"},
        headers=hi,
    )
    cid = r.json()["command_id"]
    assert r.json()["machines"] == 1

    r = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm)
    cmds = r.json()["commands"]
    assert [c["command"] for c in cmds] == ["cleanhomenow"]

    r = client.post(
        f"/api/v1/site-images/testes3/machines/{MAC}/commands/{cid}/ack",
        json={"status": "done"},
        headers=hm,
    )
    assert r.json()["found"] is True
    # depois do ack a fila fica vazia (o nb2 nunca truncava a fila)
    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"] == []


def test_command_only_reaches_target_machine(client, img, hm, hi):
    outra = "52-54-00-aa-bb-cc"
    for mac in (MAC, outra):
        client.post(f"/api/v1/site-images/testes3/machines/{mac}/status", json={}, headers=hm)
    client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "mlreboot", "target": [outra]},
        headers=hi,
    )
    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"] == []
    assert len(client.get(f"/api/v1/site-images/testes3/machines/{outra}/commands", headers=hm).json()["commands"]) == 1


def test_corpo_que_escolhe_maquinas_no_campo_errado_e_recusado(client, img, hm, hi):
    """Sem `target` o padrão é a sala inteira. Um corpo com `macs` QUIS escolher
    máquinas e errou o campo (foi o que o nb3-api fez): obedecer o padrão ali é
    desligar a sala toda por engano."""
    for mac in (MAC, "52-54-00-ab-cd-02"):
        client.post(f"/api/v1/site-images/testes3/machines/{mac}/status", json={}, headers=hm)
    for corpo in (
        {"command": "mlreboot", "macs": [MAC]},
        {"command": "mlreboot", "mac": MAC},
        {"command": "mlreboot", "targets": {"testes3": [MAC]}},
        {"command": "mlreboot", "target": MAC},  # string: seria lida letra a letra
    ):
        r = client.post(f"/api/v1/site-images/testes3/commands", json=corpo, headers=hi)
        assert r.status_code == 400, corpo
        assert "target" in r.json()["detail"]
    maquinas = client.get(f"/api/v1/site-images/testes3/machines", headers=hi).json()["machines"]
    assert [x["pending"] for x in maquinas] == [0, 0]
    # e o contrato: sem nenhum desses campos, a sala inteira
    r = client.post(f"/api/v1/site-images/testes3/commands", json={"command": "mlreboot"}, headers=hi)
    assert r.status_code == 200 and r.json()["machines"] == 2


def test_delay_holds_command(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "mlpoweroff", "target": "all", "delay": 60},
        headers=hi,
    )
    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"] == []
    assert len(m.pending_commands("testes3", MAC)) == 1


def test_longpoll_returns_within_seconds(client, img, hm, hi):
    """O requisito operacional: travar a tela precisa chegar em bem menos de
    10 s. O long-poll é acordado no instante do enqueue."""
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)

    resultado = {}

    def poll():
        t0 = time.monotonic()
        r = client.get(
            f"/api/v1/site-images/testes3/machines/{MAC}/commands?wait=25", headers=hm
        )
        resultado["elapsed"] = time.monotonic() - t0
        resultado["body"] = r.json()

    th = threading.Thread(target=poll)
    th.start()
    time.sleep(0.4)  # garante que o poll já está pendurado
    client.post("/api/v1/site-images/testes3/lock", headers=hi)
    th.join(timeout=20)

    assert not th.is_alive(), "long-poll não retornou"
    assert resultado["elapsed"] < 10, f"demorou {resultado['elapsed']:.1f}s"
    assert [c["command"] for c in resultado["body"]["commands"]] == ["donottouch"]
    assert resultado["body"]["lock"]["locked"] is True


def test_longpoll_times_out_without_commands(client, img, hm):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    t0 = time.monotonic()
    r = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands?wait=1", headers=hm)
    elapsed = time.monotonic() - t0
    assert r.json()["commands"] == []
    assert 0.8 < elapsed < 8


def test_lock_sets_state_and_command(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/lock", headers=hi)

    # 1) estado consultável pela própria tela (funciona mesmo se o agente cair)
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "locked"
    # 2) comando na fila para o agente executar
    cmds = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()
    assert cmds["commands"][0]["command"] == "donottouch"

    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/unlock", headers=hi)
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "unlocked"


def test_a_trava_da_sede_inteira_recusa_lista_de_maquinas(client, img, hm, hi):
    """O painel da frota, com só algumas máquinas marcadas, chamava a rota da
    SEDE para cada sede tocada: a sala toda travava, e a confirmação mostrava o
    número menor. A rota da sede não lê corpo; um corpo que escolhe máquinas é
    recusado, e nada muda (nem a trava, nem a fila)."""
    outra = "52-54-00-ab-cd-03"
    for mac in (MAC, outra):
        client.post(f"/api/v1/site-images/testes3/machines/{mac}/status", json={}, headers=hm)
    for rota in ("lock", "unlock"):
        for corpo in ({"target": [MAC]}, {"macs": [MAC]}, {"mac": MAC}, {"machines": [MAC]}, {"targets": {"testes3": [MAC]}}):
            r = client.post(f"/api/v1/site-images/testes3/{rota}", json=corpo, headers=hi)
            assert r.status_code == 400, (rota, corpo)
            assert r.json()["code"] == "no_target"
    for mac in (MAC, outra):
        assert client.get(f"/boot/v3/testes3/machines/{mac}/lockstate").text.strip() == "unlocked"
        assert client.get(f"/api/v1/site-images/testes3/machines/{mac}/commands", headers=hm).json()["commands"] == []

    # sem corpo, `{}` e `{"target": "all"}` continuam sendo a sala inteira
    for corpo in (None, {}, {"target": "all"}):
        kw = {} if corpo is None else {"json": corpo}
        r = client.post("/api/v1/site-images/testes3/lock", headers=hi, **kw)
        assert r.status_code == 200 and r.json()["machines"] == 2, corpo
        for mac in (MAC, outra):
            assert client.get(f"/boot/v3/testes3/machines/{mac}/lockstate").text.strip() == "locked"
        r = client.post("/api/v1/site-images/testes3/unlock", headers=hi, **kw)
        assert r.status_code == 200 and r.json()["machines"] == 2, corpo


def test_precontest_grava_a_trava_no_servidor(client, img, hm, hi):
    """A macro do fim do warmup inclui travar a tela, e a trava só dura se o
    SERVIDOR souber dela: o agente obedece o lockstate do long-poll, então o
    ensure_locked que o comando faz na máquina seria desfeito no ciclo seguinte
    — travava por segundos e caía, sem ninguém entender."""
    outro = "52-54-00-99-99-99"
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.post(f"/api/v1/site-images/testes3/machines/{outro}/status", json={}, headers=hm)

    r = client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "precontest", "target": [MAC]},
        headers=hi,
    )
    assert r.status_code == 200, r.text
    # o alvo trava DE VERDADE (estado no servidor), e só ele
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "locked"
    assert client.get(f"/boot/v3/testes3/machines/{outro}/lockstate").text.strip() == "unlocked"
    # e o comando segue na fila para o agente executar o resto da macro
    cmds = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()
    assert [c["command"] for c in cmds["commands"]] == ["precontest"]


def test_comando_comum_nao_mexe_na_trava(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "cleanhomenow", "target": [MAC]},
        headers=hi,
    )
    assert client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip() == "unlocked"


def test_comandos_de_tela_gravam_a_trava(client, img, hm, hi):
    """Em 05/11/2026 o MOJ mandou precontest e depois cantouch por /commands:
    as telas destravavam e voltavam a travar no mesmo segundo, porque o
    cantouch não limpava a trava que o precontest gravou no servidor, e o
    agente aplica esse estado na mesma volta em que executa o comando."""
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)

    def manda(comando):
        r = client.post("/api/v1/site-images/testes3/commands", json={"command": comando, "target": [MAC]}, headers=hi)
        assert r.status_code == 200, r.text
        return client.get(f"/boot/v3/testes3/machines/{MAC}/lockstate").text.strip()

    assert manda("precontest") == "locked"
    assert manda("cantouch") == "unlocked"
    assert manda("donottouch") == "locked"
    # e o long-poll leva o mesmo estado que o agente obedece
    poll = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()
    assert poll["lock"]["locked"] is True


def test_acks_log_is_capped(data_root, img):
    from server.app.services.logcap import append_capped

    path = m.machine_dir("testes3", MAC) / "acks.log"
    for i in range(4000):
        append_capped(path, f'{{"i":{i},"lixo":"{"x" * 200}"}}', cap=64 * 1024)
    assert path.stat().st_size <= 64 * 1024
    # a cauda continua sendo JSON válido linha a linha
    import json

    linhas = path.read_text().splitlines()
    assert json.loads(linhas[-1])["i"] == 3999
    assert all(json.loads(line) for line in linhas)


# --- o cadeado do modelo vale também aqui ------------------------------------
#
# `DISABLE_FIREWALL` nasce travado no esquema padrão ("o firewall é obrigatório
# durante a maratona"), e a trava valia no configureitor e NÃO valia no
# hotconfig: a mesma pessoa que a tela de configuração impedia de desligar o
# firewall desligava pela tela do laboratório, na sala inteira, durante a prova.


@pytest.fixture
def com_esquema(data_root, img):
    from server.app.services.default_schema import build_default_schema

    fsdb.write_json(data_root / "models" / "t" / "schema.json", build_default_schema())
    return img


def _manda(client, headers, comando):
    return client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": comando, "target": "all"},
        headers=headers,
    )


@pytest.fixture
def uma_maquina(client, com_esquema, hm):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    return MAC


def test_a_sede_nao_desliga_o_firewall_travado(client, uma_maquina, hi):
    r = _manda(client, hi, "disablefirewall")
    assert r.status_code == 403, r.text
    assert "DISABLE_FIREWALL" in r.text


def test_ligar_o_firewall_continua_liberado(client, uma_maquina, hi):
    """Move a máquina PARA o valor travado: recusar seria impedir a sede de
    consertar o que a organização quer."""
    assert _manda(client, hi, "enablefirewall").status_code == 200


def test_a_administracao_desliga(client, uma_maquina, admin_key):
    ha = {"Authorization": f"Bearer {admin_key}"}
    assert _manda(client, ha, "disablefirewall").status_code == 200


def test_imagem_destravada_desliga(client, uma_maquina, hi, data_root):
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", {**info, "unlocked": True})
    assert _manda(client, hi, "disablefirewall").status_code == 200


def test_destravar_o_campo_no_modelo_libera(client, uma_maquina, hi, data_root):
    from server.app.services import store

    store.set_schema_field("t", "DISABLE_FIREWALL", {"locked": False})
    assert _manda(client, hi, "disablefirewall").status_code == 200


def test_a_regra_e_a_MESMA_das_duas_telas(client, uma_maquina, hi):
    """O que o configureitor recusa, o hotconfig recusa. Duas cópias da regra é
    exatamente como as portas ficaram diferentes."""
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"DISABLE_FIREWALL": True}},
        headers=hi,
    )
    assert r.status_code == 400, "o configureitor deixou passar; revise este teste"
    assert _manda(client, hi, "disablefirewall").status_code == 403


def test_a_rota_diz_o_que_pode_ser_mandado(client, uma_maquina, hi, admin_key):
    r = client.get("/api/v1/site-images/testes3/commands", headers=hi)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["blocked"] == {"disablefirewall": "DISABLE_FIREWALL"}
    assert "disablefirewall" not in d["allowed"]
    assert "enablefirewall" in d["allowed"]

    ha = {"Authorization": f"Bearer {admin_key}"}
    assert client.get("/api/v1/site-images/testes3/commands", headers=ha).json()["blocked"] == {}


# --- validade das ordens -----------------------------------------------------
#
# O alvo "all" é resolvido no envio para toda máquina com machine.json —
# inclusive as desligadas. Sem validade, um poweroff mandado hoje esperava a
# máquina ligar amanhã (e desligava a sala do dia seguinte). O nb2 filtrava os
# últimos 600 s; a fila com ack tinha perdido a janela.


def _envelhece(data_root, segundos, mac=MAC):
    q = data_root / "site-images" / "testes3" / "machines" / mac / "queue"
    for f in q.glob("*.json"):
        e = fsdb.read_json(f)
        e["created_at"] -= segundos
        e["not_before"] -= segundos
        fsdb.write_json(f, e)


def _manda_poweroff(client, hi, **extra):
    r = client.post(
        "/api/v1/site-images/testes3/commands",
        json={"command": "mlpoweroff", "target": "all", **extra},
        headers=hi,
    )
    return r.json()["command_id"]


def test_ordem_velha_caduca_e_vira_expired_no_acks(client, img, hm, hi, data_root):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    cid = _manda_poweroff(client, hi)
    _envelhece(data_root, 700)

    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"] == []
    assert m.pending_commands("testes3", MAC) == []
    q = data_root / "site-images" / "testes3" / "machines" / MAC / "queue"
    assert list(q.glob("*.json")) == [], "caducada é apagada, não só escondida"

    acks = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/logs", headers=hi).json()["acks"]
    assert [(a["id"], a["status"], a["command"]) for a in acks] == [(cid, "expired", "mlpoweroff")]


def test_o_ttl_conta_do_not_before_nao_do_created_at(client, img, hm, hi, data_root):
    """Ordem com delay de 15 min não pode caducar antes de nascer."""
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    _manda_poweroff(client, hi, delay=900)
    _envelhece(data_root, 700)  # not_before ainda 200 s no futuro

    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"] == []
    assert len(m.pending_commands("testes3", MAC)) == 1
    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/logs", headers=hi).json()["acks"] == []


def test_ordem_de_500_s_ainda_entrega(client, img, hm, hi, data_root):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    _manda_poweroff(client, hi)
    _envelhece(data_root, 500)
    cmds = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"]
    assert [c["command"] for c in cmds] == ["mlpoweroff"]


def test_ttl_configuravel_no_server_json(client, img, hm, hi, data_root):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)

    fsdb.write_json(data_root / "server.json", {"command_ttl_sec": 60})
    _manda_poweroff(client, hi)
    _envelhece(data_root, 120)
    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"] == []

    fsdb.write_json(data_root / "server.json", {"command_ttl_sec": 3600})
    _manda_poweroff(client, hi)
    _envelhece(data_root, 700)
    assert len(client.get(f"/api/v1/site-images/testes3/machines/{MAC}/commands", headers=hm).json()["commands"]) == 1


def test_o_pending_do_painel_nao_conta_a_caducada(client, img, hm, hi, data_root):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    _manda_poweroff(client, hi)
    _envelhece(data_root, 700)
    maquinas = client.get("/api/v1/site-images/testes3/machines", headers=hi).json()["machines"]
    assert maquinas[0]["pending"] == 0


# --- o ack diz QUAL comando foi confirmado; reset de editores e boots --------


def test_ack_registra_o_nome_do_comando(client, img, hm, hi, data_root):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    cid = client.post(
        "/api/v1/site-images/testes3/commands", json={"command": "mlreboot", "target": "all"}, headers=hi
    ).json()["command_id"]
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/commands/{cid}/ack", json={"status": "done"}, headers=hm)
    acks = client.get(f"/api/v1/site-images/testes3/machines/{MAC}/logs", headers=hi).json()["acks"]
    assert acks[-1]["id"] == cid and acks[-1]["command"] == "mlreboot"


@pytest.mark.parametrize("comando", ["resetcontaeditores", "precontest"])
def test_reset_de_editores_marca_desde_quando_a_contagem_vale(client, img, hm, hi, comando):
    """`editors_time` é acumulado desde a instalação; quem lê precisa saber
    quando foi o último reset — o MOJ tinha 7.972 minutos e nenhuma data."""
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    assert "editors_reset_at" not in client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()
    cid = client.post(
        "/api/v1/site-images/testes3/commands", json={"command": comando, "target": "all"}, headers=hi
    ).json()["command_id"]
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/commands/{cid}/ack", json={"status": "done"}, headers=hm)
    maq = client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()
    assert time.time() - maq["editors_reset_at"] < 5


def test_reset_com_erro_nao_marca_e_outro_comando_tambem_nao(client, img, hm, hi):
    client.post(f"/api/v1/site-images/testes3/machines/{MAC}/status", json={}, headers=hm)
    for comando, status in (("resetcontaeditores", "error"), ("mlreboot", "done")):
        cid = client.post(
            "/api/v1/site-images/testes3/commands", json={"command": comando, "target": "all"}, headers=hi
        ).json()["command_id"]
        client.post(f"/api/v1/site-images/testes3/machines/{MAC}/commands/{cid}/ack", json={"status": status}, headers=hm)
    assert "editors_reset_at" not in client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()


def test_boot_id_novo_conta_um_boot(client, img, hm, hi):
    rota = f"/api/v1/site-images/testes3/machines/{MAC}/status"
    client.post(rota, json={"hwinfo": {"boot_id": "a"}}, headers=hm)
    client.post(rota, json={"hwinfo": {"boot_id": "a"}}, headers=hm)
    maq = client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()
    assert maq["boots"] == 1 and maq["boot_id"] == "a"
    assert time.time() - maq["last_boot"] < 5, "sem last_boot do agente vale o primeiro contato"

    client.post(rota, json={"hwinfo": {"boot_id": "b", "last_boot": 1700000000}}, headers=hm)
    maq = client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()
    assert maq["boots"] == 2 and maq["boot_id"] == "b" and maq["last_boot"] == 1700000000

    client.post(rota, json={}, headers=hm)  # agente sem hwinfo: nada muda
    assert client.get(f"/api/v1/site-images/testes3/machines/{MAC}", headers=hi).json()["boots"] == 2


def test_lista_filtra_por_active_since(client, img, hm, hi, data_root):
    outra = "52-54-00-aa-bb-cc"
    for mac in (MAC, outra):
        client.post(f"/api/v1/site-images/testes3/machines/{mac}/status", json={}, headers=hm)
    p = data_root / "site-images" / "testes3" / "machines" / outra / "machine.json"
    info = fsdb.read_json(p)
    info["last_seen"] = time.time() - 86400 * 3
    fsdb.write_json(p, info)

    todos = client.get("/api/v1/site-images/testes3/machines", headers=hi).json()["machines"]
    assert {q["mac"] for q in todos} == {MAC, outra}
    corte = int(time.time() - 3600)
    r = client.get(f"/api/v1/site-images/testes3/machines?active_since={corte}", headers=hi).json()
    assert [q["mac"] for q in r["machines"]] == [MAC]
    r = client.get(f"/api/v1/site-images/testes3/machines?active_since={int(time.time()) + 10}", headers=hi).json()
    assert r["machines"] == [] and "rejected" not in r, "lista vazia por filtro não é 'ninguém consegue reportar'"
