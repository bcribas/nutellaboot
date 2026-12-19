import json

import pytest
from pathlib import Path

from server.app import fsdb
from server.app.services import config as cfg
from server.app.services.default_schema import build_default_schema


@pytest.fixture
def img(data_root, image_testes3):
    fsdb.write_json(data_root / "models" / "t" / "model.json", {"layers": []})
    fsdb.write_json(data_root / "models" / "t" / "schema.json", build_default_schema())
    fsdb.write_json(data_root / "server.json", {"reserved_prefix_regex": "^[0-9]"})
    return image_testes3


@pytest.fixture
def h_img(img):
    return {"Authorization": f"Bearer {img['token']}"}


def test_get_config_returns_schema_and_defaults(client, img, h_img):
    r = client.get("/api/v1/site-images/testes3/config", headers=h_img)
    assert r.status_code == 200
    body = r.json()
    assert body["values"]["TIMEZONE"] == "America/Sao_Paulo"
    assert body["values"]["ICPC_AUTOLOGIN"] is True
    assert any(f["key"] == "LOCK_THEME" for f in body["schema"]["fields"])
    # senha nunca volta pela API
    assert "LOCK_FALLBACK_PASSWORD" not in body["values"]


def test_put_config_saves_and_validates(client, img, h_img):
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"TIMEZONE": "America/Santiago", "SEEDIMAGE": True}},
        headers=h_img,
    )
    assert r.status_code == 200, r.text
    assert r.json()["values"]["TIMEZONE"] == "America/Santiago"

    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"TIMEZONE": "Marte/Olympus"}},
        headers=h_img,
    )
    assert r.status_code == 400
    assert "TIMEZONE" in r.json()["detail"]


def test_unknown_field_is_rejected(client, img, h_img):
    r = client.put(
        "/api/v1/site-images/testes3/config", json={"values": {"RM_RF": "/"}}, headers=h_img
    )
    assert r.status_code == 400


def test_locked_field_blocked_for_image_token(client, data_root, img, h_img):
    """O 'perfil bloqueado' da maratona: o dono da imagem não muda o firewall."""
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    info["unlocked"] = False
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", info)

    r = client.put(
        "/api/v1/site-images/testes3/config", json={"values": {"DISABLE_FIREWALL": True}}, headers=h_img
    )
    assert r.status_code == 400
    assert "bloqueado" in r.json()["detail"]


def test_locked_field_allowed_for_admin(client, data_root, img, admin_key):
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    info["unlocked"] = False
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", info)

    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"DISABLE_FIREWALL": True}},
        headers={"Authorization": f"Bearer {admin_key}"},
    )
    assert r.status_code == 200


def test_locked_field_value_ignored_when_relocked(data_root, img):
    """Valor salvo enquanto a imagem estava desbloqueada não pode vazar para a
    máquina depois que o campo volta a ser bloqueado."""
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    info["unlocked"] = True  # a imagem do fixture nasce Oficial: o teste é da fase Livre
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", info)
    cfg.write_values("testes3", {"DISABLE_FIREWALL": True}, is_admin=True)
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    info["unlocked"] = False
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", info)
    assert cfg.effective_values("testes3")["DISABLE_FIREWALL"] is False


def _oficial(data_root, imagem="testes3"):
    info = fsdb.read_json(data_root / "site-images" / imagem / "image.json")
    info["unlocked"] = False
    fsdb.write_json(data_root / "site-images" / imagem / "image.json", info)


def test_a_administracao_muda_campo_travado_da_imagem_oficial(client, data_root, img, admin_key):
    """O defeito de 12/2026: o configureitor deixava a administração editar o
    campo travado de uma sede Oficial, o PUT respondia 200 e a leitura voltava
    o padrão do modelo. A mudança sumia sem aviso, na tela e na máquina."""
    from server.app.services import stuffgen

    _oficial(data_root)
    ha = {"Authorization": f"Bearer {admin_key}"}
    r = client.put("/api/v1/site-images/testes3/config", json={"values": {"DISABLE_FIREWALL": True}}, headers=ha)
    assert r.status_code == 200 and r.json()["values"]["DISABLE_FIREWALL"] is True
    assert client.get("/api/v1/site-images/testes3/config", headers=ha).json()["values"]["DISABLE_FIREWALL"] is True
    assert "DISABLE_FIREWALL='t'" in stuffgen.render("testes3")
    # gravar o padrão do modelo desfaz: a imagem volta a seguir o modelo
    cfg.write_values("testes3", {"DISABLE_FIREWALL": False}, is_admin=True)
    assert "DISABLE_FIREWALL" not in cfg.valores_da_administracao("testes3")


def test_salvar_o_formulario_inteiro_nao_congela_os_padroes(data_root, img):
    """O "Salvar" do configureitor manda todos os campos: os travados iguais ao
    padrão não podem virar valor desta imagem, senão a mudança do padrão do
    modelo deixaria de chegar a ela."""
    _oficial(data_root)
    cfg.write_values("testes3", dict(cfg.effective_values("testes3")), is_admin=True)
    assert cfg.valores_da_administracao("testes3") == {}


def test_o_que_o_dono_salvou_livre_nao_vale_depois_de_oficial(client, data_root, img, h_img):
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    info["unlocked"] = True
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", info)
    r = client.put("/api/v1/site-images/testes3/config", json={"values": {"DISABLE_FIREWALL": True}}, headers=h_img)
    assert r.status_code == 200
    _oficial(data_root)
    assert cfg.effective_values("testes3")["DISABLE_FIREWALL"] is False
    assert cfg.valores_da_administracao("testes3") == {}


def test_senha_de_root_que_a_administracao_da_a_sede_oficial(data_root):
    from server.app.services import store, stuffgen

    _modelo_padrao(data_root)
    store.set_schema_field("t", "ROOT_PASSWORD", {"default": "da-organizacao", "locked": True})
    store.create_site_image("sala9", "S", "t")
    padrao = [l for l in stuffgen.render("sala9").splitlines() if l.startswith("NB_ROOT_PW_HASH=")][0]
    cfg.write_values("sala9", {"ROOT_PASSWORD": "so-desta-sede"}, is_admin=True)
    propria = [l for l in stuffgen.render("sala9").splitlines() if l.startswith("NB_ROOT_PW_HASH=")][0]
    assert propria != padrao
    assert cfg.valores_da_administracao("sala9")["ROOT_PASSWORD_HASH"] in propria


def test_password_is_hashed_never_stored_plain(data_root, img, client, h_img):
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"LOCK_FALLBACK_PASSWORD": "abrete-sesamo"}},
        headers=h_img,
    )
    assert r.status_code == 200
    raw = (data_root / "site-images" / "testes3" / "config.json").read_text()
    assert "abrete-sesamo" not in raw
    stored = fsdb.read_json(data_root / "site-images" / "testes3" / "config.json")["values"][
        "LOCK_FALLBACK_PASSWORD_HASH"
    ]
    assert cfg.check_password(stored, "abrete-sesamo")
    assert not cfg.check_password(stored, "outra")


def test_empty_password_keeps_current(data_root, img):
    cfg.write_values("testes3", {"LOCK_FALLBACK_PASSWORD": "senha1"}, is_admin=False)
    antes = fsdb.read_json(data_root / "site-images" / "testes3" / "config.json")["values"]
    cfg.write_values("testes3", {"LOCK_FALLBACK_PASSWORD": ""}, is_admin=False)
    depois = fsdb.read_json(data_root / "site-images" / "testes3" / "config.json")["values"]
    assert antes["LOCK_FALLBACK_PASSWORD_HASH"] == depois["LOCK_FALLBACK_PASSWORD_HASH"]


def test_text_field_rejects_newline(img):
    with pytest.raises(cfg.ConfigError):
        cfg.write_values("testes3", {"DEFAULTBROWSERURL": "http://x\nrm -rf /"}, is_admin=True)


def test_wallpaper_upload_and_serve(client, img, h_img):
    png = b"\x89PNG\r\n\x1a\n" + b"conteudo-de-teste"
    r = client.put(
        "/api/v1/site-images/testes3/wallpaper",
        files={"file": ("fundo.png", png, "image/png")},
        headers=h_img,
    )
    assert r.status_code == 200, r.text
    meta = r.json()
    assert meta["size"] == len(png)

    r = client.get("/boot/v3/testes3/wallpaper")
    assert r.status_code == 200
    assert r.content == png
    assert r.headers["etag"] == f'"{meta["md5"]}"'

    # o md5 precisa chegar ao stuff para a máquina validar o download
    assert f"NB_WALLPAPER_MD5='{meta['md5']}'" in client.get("/boot/v3/testes3/stuff").text

    assert client.delete("/api/v1/site-images/testes3/wallpaper", headers=h_img).status_code == 204
    assert client.get("/boot/v3/testes3/wallpaper").status_code == 404


def test_wallpaper_rejects_non_image(client, img, h_img):
    r = client.put(
        "/api/v1/site-images/testes3/wallpaper",
        files={"file": ("x.png", b"#!/bin/sh\nrm -rf /", "image/png")},
        headers=h_img,
    )
    assert r.status_code == 400


def test_stuff_uses_effective_values(client, img, h_img):
    client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"TIMEZONE": "America/Santiago", "SEEDIMAGE": True}},
        headers=h_img,
    )
    text = client.get("/boot/v3/testes3/stuff").text
    assert "TIMEZONE='America/Santiago'" in text
    assert "SEEDIMAGE='t'" in text  # booleano vira t/f para o shell
    assert "ALLOWVM='f'" in text


# --- senha de root: dois hashes com destinos diferentes ----------------------
#
# O cliente aplica `NB_ROOT_PW_HASH` no /etc/shadow desde sempre
# (`60-polkit.sh`), e o servidor nunca produziu essa variável. Ao produzi-la, o
# risco é usar o hash ERRADO: o da tela de bloqueio é sha256(sal+senha), que o
# agente confere sozinho; o /etc/shadow só entende crypt(3). Trocar um pelo
# outro dá uma conta cuja senha nunca casa — e o erro aparece na sala.


def _modelo_padrao(data_root, nome="t"):
    from server.app.services.default_schema import build_default_schema

    fsdb.write_json(data_root / "models" / nome / "model.json", {"layers": []})
    fsdb.write_json(data_root / "models" / nome / "schema.json", build_default_schema())


def test_o_hash_do_root_e_de_shadow_e_o_da_tela_nao(data_root):
    from server.app.services import config as cfg

    campo_root = {"type": "password", "hash": "crypt"}
    campo_tela = {"type": "password"}
    h_root = cfg.hash_do_campo(campo_root, "senha-boa")
    h_tela = cfg.hash_do_campo(campo_tela, "senha-boa")

    assert h_root.startswith("$6$"), h_root
    assert not h_tela.startswith("$"), h_tela
    # e o da tela continua conferindo pelo caminho dele
    assert cfg.check_password(h_tela, "senha-boa")
    assert not cfg.check_password(h_tela, "outra")


def test_a_senha_de_root_da_sede_vira_hash_de_shadow(data_root):
    from server.app.services import config as cfg, store

    _modelo_padrao(data_root)
    store.create_site_image("sala1", "S", "t", unlocked=True)
    cfg.write_values("sala1", {"ROOT_PASSWORD": "abc123"}, is_admin=True)

    guardado = store.config_values("sala1")["ROOT_PASSWORD_HASH"]
    assert guardado.startswith("$6$")
    # a senha em claro não fica em lugar nenhum
    assert "abc123" not in json.dumps(store.config_values("sala1"))


def test_o_padrao_do_modelo_nao_guarda_senha_em_claro(data_root):
    from server.app.services import store

    _modelo_padrao(data_root)
    store.set_schema_field("t", "ROOT_PASSWORD", {"default": "senha-da-organizacao"})
    bruto = (data_root / "models" / "t" / "schema.json").read_text(encoding="utf-8")
    assert "senha-da-organizacao" not in bruto, "senha em claro no schema.json"
    assert "$6$" in bruto


def test_o_stuff_leva_o_padrao_do_modelo_quando_trancado(data_root):
    from server.app.services import store, stuffgen

    _modelo_padrao(data_root)
    store.set_schema_field("t", "ROOT_PASSWORD", {"default": "da-organizacao", "locked": True})
    store.create_site_image("sala2", "S", "t")

    linhas = [l for l in stuffgen.render("sala2").splitlines() if l.startswith("NB_ROOT_PW_HASH=")]
    assert linhas, "o stuff não leva a senha de root"
    assert "$6$" in linhas[0]


def _linha_da_tela(imagem):
    from server.app.services import stuffgen

    # a ATRIBUIÇÃO: o stuff carrega o 20-secrets.sh, que tem uma linha
    # NB_LOCK_FALLBACK_HASH='${NB_LOCK_FALLBACK_HASH:-}' (o hash nunca começa por $)
    linhas = [
        l
        for l in stuffgen.render(imagem).splitlines()
        if l.startswith("NB_LOCK_FALLBACK_HASH='") and not l.startswith("NB_LOCK_FALLBACK_HASH='$")
    ]
    return linhas[0].split("=", 1)[1].strip("'") if linhas else ""


def test_a_senha_da_tela_do_modelo_chega_a_maquina(data_root):
    """O defeito de 12/2026: a organização punha a senha de emergência da tela
    no padrão do modelo, com cadeado, e o stuff só lia o hash da própria
    imagem. 44 das 46 imagens da produção ficaram sem senha nenhuma."""
    from server.app.services import store

    _modelo_padrao(data_root)
    store.set_schema_field("t", "LOCK_FALLBACK_PASSWORD", {"default": "da-organizacao", "locked": True})
    store.create_site_image("sala5", "S", "t")  # Oficial
    store.create_site_image("sala6", "S", "t", unlocked=True)

    # Oficial: o padrão do modelo, no formato que o agente confere
    h = _linha_da_tela("sala5")
    assert cfg.check_password(h, "da-organizacao") and not cfg.check_password(h, "outra")
    # a administração dá outra a esta imagem
    cfg.write_values("sala5", {"LOCK_FALLBACK_PASSWORD": "so-desta-sede"}, is_admin=True)
    assert cfg.check_password(_linha_da_tela("sala5"), "so-desta-sede")

    # Livre: sem senha própria, a do modelo; com, a própria
    assert cfg.check_password(_linha_da_tela("sala6"), "da-organizacao")
    cfg.write_values("sala6", {"LOCK_FALLBACK_PASSWORD": "do-dono"}, is_admin=False)
    assert cfg.check_password(_linha_da_tela("sala6"), "do-dono")


def test_sem_senha_da_tela_a_variavel_nao_sai(data_root):
    from server.app.services import store

    _modelo_padrao(data_root)
    store.create_site_image("sala7", "S", "t", unlocked=True)
    assert _linha_da_tela("sala7") == ""


def test_a_tela_sabe_o_que_vale_em_cada_senha(client, img, h_img):
    """O campo de senha vem sempre vazio (só o hash existe): `passwords` diz se
    há senha na imagem, se vale a do modelo ou se não há nenhuma. E null apaga,
    porque em branco mantém a atual."""
    from server.app.services import store

    url = "/api/v1/site-images/testes3/config"
    assert client.get(url, headers=h_img).json()["passwords"] == {
        "LOCK_FALLBACK_PASSWORD": "none",
        "ROOT_PASSWORD": "none",
    }
    store.set_schema_field("t", "LOCK_FALLBACK_PASSWORD", {"default": "da-organizacao"})
    assert client.get(url, headers=h_img).json()["passwords"]["LOCK_FALLBACK_PASSWORD"] == "model"

    r = client.put(url, json={"values": {"LOCK_FALLBACK_PASSWORD": "da-sede"}}, headers=h_img)
    assert r.json()["passwords"]["LOCK_FALLBACK_PASSWORD"] == "image"
    r = client.put(url, json={"values": {"LOCK_FALLBACK_PASSWORD": None}}, headers=h_img)
    assert r.status_code == 200, r.text
    assert r.json()["passwords"]["LOCK_FALLBACK_PASSWORD"] == "model"
    assert "LOCK_FALLBACK_PASSWORD_HASH" not in store.config_values("testes3")
    assert "HASH" not in r.text and "HASH" not in client.get(url, headers=h_img).text


def test_a_administracao_apaga_a_senha_que_deu_a_imagem_oficial(data_root, img):
    from server.app.services import store

    store.set_schema_field("t", "ROOT_PASSWORD", {"default": "da-organizacao", "locked": True})
    cfg.write_values("testes3", {"ROOT_PASSWORD": "so-desta-sede"}, is_admin=True)
    assert cfg.estado_das_senhas("testes3")["ROOT_PASSWORD"] == "image"
    # o dono da Oficial não apaga o que é da organização
    with pytest.raises(cfg.ConfigError):
        cfg.write_values("testes3", {"ROOT_PASSWORD": None}, is_admin=False)
    cfg.write_values("testes3", {"ROOT_PASSWORD": None}, is_admin=True)
    assert cfg.estado_das_senhas("testes3")["ROOT_PASSWORD"] == "model"
    assert cfg.valores_da_administracao("testes3") == {}


def test_o_dono_da_imagem_livre_nao_apaga_a_senha_da_administracao(data_root, img):
    """O espelho de gravar: o que a administração deu à imagem Oficial só sai
    com o campo trancado. Com a imagem Livre, o dono apaga só a dele, e a da
    administração volta a valer quando a imagem voltar a Oficial."""
    from server.app.services import store

    store.set_schema_field("t", "ROOT_PASSWORD", {"default": "da-organizacao", "locked": True})
    cfg.write_values("testes3", {"ROOT_PASSWORD": "so-desta-sede"}, is_admin=True)
    dada = cfg.valores_da_administracao("testes3")["ROOT_PASSWORD_HASH"]
    info = fsdb.read_json(data_root / "site-images" / "testes3" / "image.json")
    info["unlocked"] = True
    fsdb.write_json(data_root / "site-images" / "testes3" / "image.json", info)
    cfg.write_values("testes3", {"ROOT_PASSWORD": None}, is_admin=False)
    assert cfg.valores_da_administracao("testes3")["ROOT_PASSWORD_HASH"] == dada
    _oficial(data_root)
    assert cfg.senha_efetiva("testes3", "ROOT_PASSWORD") == (dada, "image")


def test_apagar_a_senha_padrao_do_modelo(client, img, admin_key):
    """O console manda null para apagar: "" é o "não mexi" do Salvar dele."""
    from server.app.services import store

    store.set_schema_field("t", "ROOT_PASSWORD", {"default": "da-organizacao"})
    url = "/api/v1/models/t/schema/fields/ROOT_PASSWORD"
    r = client.patch(url, json={"default": None}, headers={"Authorization": f"Bearer {admin_key}"})
    assert r.status_code == 200, r.text
    assert next(f for f in r.json()["fields"] if f["key"] == "ROOT_PASSWORD")["has_default"] is False
    assert cfg.estado_das_senhas("testes3")["ROOT_PASSWORD"] == "none"


def test_a_ajuda_errada_do_padrao_e_trocada_e_a_escrita_a_mao_fica(data_root):
    """A ajuda do ROOT_PASSWORD dizia "em branco não altera a base", e em branco
    mantém a senha atual. O texto é do modelo: troca-se só a cópia idêntica à
    antiga, ao subir o servidor."""
    from server.app.services import store
    from server.app.services.default_schema import AJUDAS_ANTIGAS

    ajudas = {"t": AJUDAS_ANTIGAS["ROOT_PASSWORD"][0], "u": {"pt": "nossa", "en": "ours", "es": "nuestra"}}
    for nome, ajuda in ajudas.items():
        _modelo_padrao(data_root, nome)
        arq = data_root / "models" / nome / "schema.json"
        esquema = fsdb.read_json(arq)
        next(f for f in esquema["fields"] if f["key"] == "ROOT_PASSWORD")["help"] = ajuda
        fsdb.write_json(arq, esquema)

    assert store.completar_esquemas() == {"t": ["ROOT_PASSWORD.help"]}
    ajuda = lambda n: next(f for f in store.get_schema(n)["fields"] if f["key"] == "ROOT_PASSWORD")["help"]
    atual = next(f for f in build_default_schema()["fields"] if f["key"] == "ROOT_PASSWORD")["help"]
    assert ajuda("t") == atual and "Ctrl+Alt+F3" in atual["pt"]
    assert ajuda("u")["pt"] == "nossa"


def test_sem_senha_configurada_o_shadow_nao_e_tocado(data_root):
    from server.app.services import store, stuffgen

    _modelo_padrao(data_root)
    store.create_site_image("sala3", "S", "t")
    # a ATRIBUIÇÃO, não a menção: o stuff carrega o 60-polkit.sh, que cita
    # `$NB_ROOT_PW_HASH` no próprio código
    linhas = [l for l in stuffgen.render("sala3").splitlines() if l.startswith("NB_ROOT_PW_HASH=")]
    assert not linhas, linhas


def test_a_sede_so_troca_a_senha_de_root_quando_destrancada(data_root):
    from server.app.services import config as cfg, store

    _modelo_padrao(data_root)
    store.create_site_image("sala4", "S", "t")  # trancada (o campo nasce locked)
    with pytest.raises(cfg.ConfigError):
        cfg.write_values("sala4", {"ROOT_PASSWORD": "da-sede"}, is_admin=False)

    store.set_schema_field("t", "ROOT_PASSWORD", {"locked": False})
    cfg.write_values("sala4", {"ROOT_PASSWORD": "da-sede"}, is_admin=False)
    assert store.config_values("sala4")["ROOT_PASSWORD_HASH"].startswith("$6$")


def test_campo_novo_do_esquema_padrao_chega_a_modelo_antigo(data_root):
    """O `schema.json` é gravado na criação e nunca mais revisto. Sem isto,
    acrescentar um campo só valeria para modelo criado depois dele — e o modelo
    da temporada, que está em produção, ficaria sem ele para sempre.

    Foi exatamente o que aconteceu com a senha de root: o campo existia no
    esquema padrão e não aparecia no modelo real."""
    from server.app.services import config as cfg, store

    # um modelo "antigo": esquema com um campo só, como se tivesse sido gravado
    # antes de metade dos campos existirem
    fsdb.write_json(data_root / "models" / "velho" / "model.json", {"layers": []})
    fsdb.write_json(
        data_root / "models" / "velho" / "schema.json",
        {"fields": [{"key": "TIMEZONE", "type": "select", "default": "America/Bahia"}]},
    )
    store.create_site_image("sala9", "S", "velho")

    campos = {f["key"]: f for f in cfg.schema_for("sala9").get("fields", [])}
    assert "ROOT_PASSWORD" in campos, "campo novo não chegou ao modelo antigo"
    # e o limite de monitores (alerta display.multiple), trancado, padrão 1
    assert campos["MAXMONITORS"]["default"] == "1" and campos["MAXMONITORS"]["locked"] is True
    assert {o["value"] for o in campos["MAXMONITORS"]["options"]} == {"0", "1", "2", "3", "4"}
    assert campos["ROOT_PASSWORD"]["hash"] == "crypt"
    # e o que o modelo já tinha continua sendo dele
    assert campos["TIMEZONE"]["default"] == "America/Bahia"
    assert campos["TIMEZONE"]["options"], "os metadados do padrão também entram"


def test_o_menu_de_boot_e_um_grupo_de_dois_campos(data_root):
    """O que o menu do computador instalado começa sozinho e depois de quanto
    tempo (27-install.sh lê os valores pelo stuff). Os dois vão no mesmo
    grupo, uma linha só do configureitor, e o padrão é o menu de sempre."""
    from server.app.services import config as cfg, store

    fsdb.write_json(data_root / "models" / "velho" / "model.json", {"layers": []})
    # gravado com os campos, mas antes de o grupo existir: o grupo vem do padrão
    fsdb.write_json(
        data_root / "models" / "velho" / "schema.json",
        {"fields": [{"key": "BOOT_MENU_TIMEOUT", "type": "select", "default": "30"}]},
    )
    store.create_site_image("sala9", "S", "velho")
    campos = {f["key"]: f for f in cfg.schema_for("sala9").get("fields", [])}
    padrao = campos["BOOT_MENU_DEFAULT"]
    assert padrao["default"] == "maratona" and not padrao.get("locked")
    assert [o["value"] for o in padrao["options"]] == ["maratona", "ultimo", "outro"]
    tempo = campos["BOOT_MENU_TIMEOUT"]
    assert tempo["default"] == "30", "o padrão gravado no modelo é dele"
    assert [o["value"] for o in tempo["options"]] == ["10", "30", "60", "espera"]
    assert padrao["group"] == tempo["group"] == "boot_menu"
    # os valores que o 27-install.sh conhece (nb_menu_comeca, nb_menu_tempo)
    sh = (Path(__file__).resolve().parents[1] / "client" / "stuff" / "27-install.sh").read_text()
    assert "ultimo | outro) printf" in sh and "30 | 60) printf" in sh and "espera) printf" in sh
    with pytest.raises(cfg.ConfigError):
        cfg.write_values("sala9", {"BOOT_MENU_TIMEOUT": "0"}, is_admin=True)


def test_nome_reservado_no_allowlist_e_recusado(client, img, admin_key):
    """"maratona" é o hostname das máquinas: o boot grava hosts/maratona com
    127.0.1.1 DEPOIS do whitelist, sobrescrevendo a entrada em silêncio — o
    host "liberado" simplesmente não resolvia. Melhor recusar na tela."""
    h = {"Authorization": f"Bearer {admin_key}"}
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"FIREWALL_ALLOWLIST": ["maratona 1.2.3.4"]}},
        headers=h,
    )
    assert r.status_code == 400
    assert "reservado" in r.json()["detail"]

    # a variação de caixa cai na mesma regra; um nome que só CONTÉM a
    # substring é legítimo (o defeito de substring é do filtro do firewall)
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"FIREWALL_ALLOWLIST": ["MARATONA 1.2.3.4"]}},
        headers=h,
    )
    assert r.status_code == 400
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"FIREWALL_ALLOWLIST": ["boca.maratona.br 1.2.3.4"]}},
        headers=h,
    )
    assert r.status_code == 200, r.text


NOME_DO_MOJ = "saad_2026_2_tg_prova_1_parte_1.moj.naquadah.com.br 177.70.23.195"
# a regra que o `completar_esquemas` gravou em todo modelo da produção
REGRA_SEM_SUBLINHADO = r"[A-Za-z0-9][A-Za-z0-9.-]*\s+[0-9a-fA-F.:]+"


def test_nome_com_sublinhado_e_aceito(client, img, admin_key):
    """O MOJ gera o nome da prova com `_` e o DNS o aceita: recusá-lo
    impedia a sede de salvar ("formato inválido"). O nome continua sem
    barra nem ponto no começo: na máquina ele vira nome de arquivo."""
    h = {"Authorization": f"Bearer {admin_key}"}
    r = client.put(
        "/api/v1/site-images/testes3/config",
        json={"values": {"FIREWALL_ALLOWLIST": ["global.naquadah.com.br 177.70.23.143", NOME_DO_MOJ]}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    for ruim in ("../x 1.2.3.4", "a/b 1.2.3.4", ".oculto 1.2.3.4", "_x 1.2.3.4"):
        r = client.put(
            "/api/v1/site-images/testes3/config",
            json={"values": {"FIREWALL_ALLOWLIST": [ruim]}},
            headers=h,
        )
        assert r.status_code == 400, ruim
        assert "formato inválido" in r.json()["detail"]


def test_a_regra_do_padrao_vence_a_copia_do_modelo(data_root):
    """O `completar_esquemas` gravou a regra de ENTÃO no schema.json de todo
    modelo. Com "o arquivo vence", afrouxar a regra no padrão não chegava a
    nenhum modelo existente. Nenhuma rota deixa o modelo escolher a regra, então
    a do padrão vale por cima, e o restart regrava o arquivo dizendo o quê."""
    from server.app.services import store

    esquema = build_default_schema()
    for f in esquema["fields"]:
        if f["key"] == "FIREWALL_ALLOWLIST":
            f["item_pattern"] = REGRA_SEM_SUBLINHADO
    fsdb.write_json(data_root / "models" / "velho3" / "model.json", {"layers": []})
    fsdb.write_json(data_root / "models" / "velho3" / "schema.json", esquema)
    store.create_site_image("sala11", "S", "velho3", unlocked=True)

    cfg.write_values("sala11", {"FIREWALL_ALLOWLIST": [NOME_DO_MOJ]}, is_admin=True)
    assert cfg.effective_values("sala11")["FIREWALL_ALLOWLIST"] == [NOME_DO_MOJ]

    assert store.completar_esquemas() == {"velho3": ["FIREWALL_ALLOWLIST.item_pattern"]}
    gravado = {f["key"]: f for f in fsdb.read_json(data_root / "models" / "velho3" / "schema.json")["fields"]}
    assert gravado["FIREWALL_ALLOWLIST"]["item_pattern"] != REGRA_SEM_SUBLINHADO
    assert store.completar_esquemas() == {}


def test_nome_reservado_vale_para_schema_antigo(data_root):
    """Modelo gravado antes do `item_reserved` existir também recusa: o
    metadado é herdado do esquema padrão, como o `item_pattern`."""
    from server.app.services import store

    fsdb.write_json(data_root / "models" / "velho2" / "model.json", {"layers": []})
    fsdb.write_json(
        data_root / "models" / "velho2" / "schema.json",
        {
            "fields": [
                {
                    "key": "FIREWALL_ALLOWLIST",
                    "type": "list",
                    "default": [],
                    "locked": True,
                    "options": [],
                }
            ]
        },
    )
    store.create_site_image("sala10", "S", "velho2")
    with pytest.raises(cfg.ConfigError, match="reservado"):
        cfg.write_values("sala10", {"FIREWALL_ALLOWLIST": ["maratona 1.2.3.4"]}, is_admin=True)
