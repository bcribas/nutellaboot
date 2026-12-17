"""Configuração por imagem: leitura, validação contra o esquema e escrita.

Regras que valem a pena ter em mente:
 - campos `locked` são o "perfil bloqueado" da maratona: só a administração
   muda (o nb2 fazia isso mantendo DOIS diretórios de modelo, um normal e um
   "-desbloqueado", que precisavam ser mantidos em sincronia à mão);
 - senha nunca volta pela API nem fica em claro no disco: guardamos
   `<chave>_HASH` = sha256(salt + senha) e só o hash chega à máquina;
 - salvar configuração NUNCA faz download (o nb2 buscava o wallpaper pela URL
   na hora de salvar, e uma URL ruim derrubava o salvamento inteiro).
"""

from __future__ import annotations

import hashlib
import re
import secrets

from .. import fsdb
from .store import config_values, get_schema, get_site_image, site_image_dir


class ConfigError(ValueError):
    pass


# Metadados que descrevem o CONTRATO com o cliente, não uma escolha do modelo:
# como a lista é juntada no stuff e que forma um item precisa ter. O
# schema.json de um modelo é gravado na criação e nunca mais revisto, então
# sem isto uma regra nova só valeria para modelos criados depois dela — e os
# que estão em produção seguiriam aceitando o valor que quebra a máquina.
# `hash` está aqui porque escolher o algoritmo errado é falha silenciosa NA
# MÁQUINA: o hash da tela de bloqueio no /etc/shadow dá uma conta que nunca
# aceita a senha. Um modelo gravado antes deste campo existir precisa herdar
# a escolha, não o padrão.
#
# `options` porque sem elas o editor do console monta uma lista VAZIA e não dá
# para escolher o padrão de um `select` — que foi o defeito relatado.
HERDADOS_DO_PADRAO = ("sep", "hash", "options")

# A regra do que o cliente aguenta consumir vem SEMPRE do esquema padrão, por
# cima do arquivo do modelo: nenhuma rota deixa um modelo escolhê-la, então o
# que o arquivo guarda é só uma cópia antiga dela. E o `completar_esquemas`
# grava essa cópia em todo modelo quando o servidor sobe: com "o arquivo
# vence", o `_` que o padrão passou a aceitar no nome do allowlist não chegava
# a nenhum modelo que já existia, e a sede com o nome gerado pelo MOJ
# continuava sem salvar.
DITADOS_PELO_PADRAO = ("item_pattern", "item_reserved")


def schema_for(image_id: str) -> dict:
    info = get_site_image(image_id) or {}
    return get_schema(info.get("model", ""))


def _com_padroes(schema: dict) -> dict:
    from .default_schema import AJUDAS_ANTIGAS, build_default_schema

    campos = schema.setdefault("fields", [])
    padrao = {f["key"]: f for f in build_default_schema().get("fields", [])}
    for f in campos:
        base = padrao.get(f.get("key"))
        if not base:
            continue
        for chave in HERDADOS_DO_PADRAO:
            if chave not in f and chave in base:
                f[chave] = base[chave]
        for chave in DITADOS_PELO_PADRAO:
            if chave in base:
                f[chave] = base[chave]
        if f.get("help") in AJUDAS_ANTIGAS.get(f.get("key"), ()):
            f["help"] = base["help"]

    # CAMPO NOVO do esquema padrão entra nos modelos que já existem.
    #
    # Sem isto, acrescentar um campo só valeria para modelo criado depois dele:
    # o `schema.json` é gravado na criação e nunca mais revisto, e o modelo da
    # temporada em produção ficaria sem o campo para sempre, sem nada dizendo
    # por quê. Foi o que aconteceu com a senha de root — o campo existia no
    # esquema padrão e não aparecia no modelo `maratona2026`.
    #
    # Vai no fim e nunca por cima: o que o modelo tem é dele, inclusive o
    # cadeado e o padrão.
    tem = {f.get("key") for f in campos}
    campos.extend(dict(f) for k, f in padrao.items() if k not in tem)
    return schema


def _field_map(schema: dict) -> dict:
    return {f["key"]: f for f in schema.get("fields", [])}


def effective_values(image_id: str) -> dict:
    """Valores atuais: padrão do esquema, sobrescrito pelo que a imagem salvou.

    Campo com cadeado numa imagem Oficial vale o padrão do modelo, ou o valor
    que a ADMINISTRAÇÃO gravou nele com a imagem já Oficial
    (`valores_da_administracao`). O que o dono salvou enquanto a imagem era
    Livre, ou antes de o cadeado existir, fica em `values` e não vale aqui."""
    schema = schema_for(image_id)
    info = get_site_image(image_id) or {}
    unlocked = bool(info.get("unlocked"))
    saved = config_values(image_id)
    fixos = valores_da_administracao(image_id)

    if not schema.get("fields"):
        # Template sem schema.json: em vez de mandar a máquina bootar sem
        # nenhuma configuração (falha silenciosa), repassa o que foi salvo.
        return {k: v for k, v in saved.items() if not k.endswith("_HASH")}

    out = {}
    for f in schema.get("fields", []):
        key = f["key"]
        if f.get("type") == "password":
            continue  # senha não é devolvida
        if f.get("locked") and not unlocked:
            out[key] = fixos.get(key, f.get("default"))
        else:
            out[key] = saved.get(key, f.get("default"))
    return out


def _coerce(field: dict, value):
    ftype = field.get("type", "text")
    key = field["key"]
    if ftype == "bool":
        if isinstance(value, bool):
            return value
        if str(value).lower() in ("t", "true", "1", "yes", "sim"):
            return True
        if str(value).lower() in ("f", "false", "0", "no", "não", "nao"):
            return False
        raise ConfigError(f"{key}: valor booleano inválido ({value!r})")
    if ftype == "select":
        allowed = [o["value"] for o in field.get("options", [])]
        if str(value) not in allowed:
            raise ConfigError(f"{key}: opção inválida ({value!r})")
        return str(value)
    if ftype == "list":
        if not isinstance(value, list):
            raise ConfigError(f"{key}: esperava uma lista")
        allowed = [o["value"] for o in field.get("options", [])]
        if allowed:
            for v in value:
                if v not in allowed:
                    raise ConfigError(f"{key}: item inválido ({v!r})")
            return [str(v) for v in value]
        # Lista livre: o item vira texto dentro do stuff e o consumidor o
        # separa por `sep`. Um item vazio, com quebra de linha ou com o próprio
        # separador dentro vira entrada fantasma lá na frente — e o `text` já
        # recusava quebra de linha, então a assimetria era só descuido.
        sep = field.get("sep", ",")
        padrao = field.get("item_pattern")
        itens = []
        for v in value:
            v = str(v).strip()
            if not v:
                raise ConfigError(f"{key}: item vazio")
            if "\n" in v or "\r" in v:
                raise ConfigError(f"{key}: item não pode conter quebra de linha")
            if sep in v:
                raise ConfigError(f"{key}: item não pode conter {sep!r} ({v!r})")
            if padrao and not re.fullmatch(padrao, v):
                raise ConfigError(f"{key}: formato inválido ({v!r})")
            nome = v.split()[0].lower() if v.split() else v
            if nome in (field.get("item_reserved") or []):
                raise ConfigError(
                    f"{key}: o nome {nome!r} é reservado — é o hostname das máquinas da prova"
                )
            itens.append(v)
        return itens
    if ftype in ("text", "password"):
        if not isinstance(value, str):
            raise ConfigError(f"{key}: esperava texto")
        if "\n" in value or "\r" in value:
            raise ConfigError(f"{key}: não pode conter quebra de linha")
        return value
    raise ConfigError(f"{key}: tipo desconhecido ({ftype})")


def hash_password(password: str) -> str:
    """sha256(salt + senha), no formato salt$hash — a máquina confere offline."""
    salt = secrets.token_hex(8)
    digest = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${digest}"


def crypt_password(password: str) -> str:
    """Hash no formato do `/etc/shadow` (SHA-512 crypt, `$6$…`).

    Por `openssl passwd` e não pelo módulo `crypt` do Python: ele saiu na 3.13,
    e este projeto roda em 3.12 (produção) e 3.14 (desenvolvimento). A senha vai
    por STDIN, nunca como argumento — argumento aparece no `ps` de qualquer
    usuário da máquina.
    """
    import subprocess

    try:
        r = subprocess.run(
            ["openssl", "passwd", "-6", "-stdin"],
            input=password,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ConfigError(f"não consegui gerar o hash da senha: {e}") from None
    saida = (r.stdout or "").strip()
    if r.returncode != 0 or not saida.startswith("$6$"):
        raise ConfigError("não consegui gerar o hash da senha (openssl)")
    return saida


def hash_do_campo(field: dict, password: str) -> str:
    """O hash QUE AQUELE CAMPO pede. São dois formatos com destinos diferentes:
    o da tela de bloqueio, conferido pelo agente, e o do /etc/shadow."""
    if field.get("hash") == "crypt":
        return crypt_password(password)
    return hash_password(password)


def esquema_publico(schema: dict) -> dict:
    """O esquema como sai pela API: sem `default_hash`, com `has_default`.

    O `default_hash` do ROOT_PASSWORD é o `$6$` da senha de root que a
    organização escolheu, e quebra-se offline. O configureitor recebia o
    esquema cru com o token da sede — justamente quem o cadeado do campo
    impede de mexer no root. Quem lê precisa só saber que há um padrão.
    """
    campos = []
    for f in schema.get("fields", []):
        if isinstance(f, dict) and f.get("type") == "password":
            f = {k: v for k, v in f.items() if k != "default_hash"} | {
                "has_default": bool(f.get("default_hash"))
            }
        campos.append(f)
    return {**schema, "fields": campos}


def check_password(stored: str, password: str) -> bool:
    if not stored or "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    return secrets.compare_digest(
        digest, hashlib.sha256((salt + password).encode()).hexdigest()
    )


def pode_editar(image_id: str, key: str, *, is_admin: bool) -> bool:
    """Se esta credencial pode mudar este campo nesta imagem.

    A regra vive aqui e não em cada porta: o cadeado do modelo já valia no
    configureitor e NÃO valia nos comandos do hotconfig, então quem a tela de
    configuração impedia de desligar o firewall desligava pela tela do
    laboratório, na sala inteira. Duas cópias da mesma regra é como as portas
    ficam diferentes.
    """
    field = _field_map(schema_for(image_id)).get(key)
    if field is None:
        return False
    if not field.get("locked"):
        return True
    return bool(is_admin or (get_site_image(image_id) or {}).get("unlocked"))


def valores_da_administracao(image_id: str) -> dict:
    """Os valores que a administração deu a campos com cadeado DESTA imagem
    enquanto ela era Oficial. Até 12/2026 a gravação respondia 200 e o valor
    era descartado na leitura: o configureitor mostrava o campo editável para
    a administração, e a mudança sumia sem aviso."""
    conf = fsdb.read_json(site_image_dir(image_id) / "config.json", {}) or {}
    return dict(conf.get("admin_locked") or {})


def senha_efetiva(image_id: str, chave: str) -> tuple[str, str]:
    """(hash, origem) da senha que a máquina recebe: a da imagem ("image"), o
    padrão do modelo ("model") ou nenhuma (""). Trancado numa imagem Oficial,
    vale a que a administração deu a esta imagem, senão o padrão: é a regra dos
    outros campos, e é o que "a sede não troca" quer dizer.

    A senha da tela lia só o hash da própria imagem, de agosto a dezembro de
    2026: a organização punha a senha no padrão do modelo, com cadeado, e 44
    das 46 imagens da produção ficaram sem senha de emergência, caladas."""
    campo = _field_map(schema_for(image_id)).get(chave)
    propria = config_values(image_id).get(f"{chave}_HASH", "")
    if campo is None:
        return (propria, "image") if propria else ("", "")
    padrao = campo.get("default_hash", "")
    # a MESMA condição de effective_values: a imagem marcada `unlocked`
    # manda na própria configuração, cadeado do modelo ou não
    unlocked = bool((get_site_image(image_id) or {}).get("unlocked"))
    if campo.get("locked") and not unlocked:
        propria = valores_da_administracao(image_id).get(f"{chave}_HASH", "")
    if propria:
        return propria, "image"
    return (padrao, "model") if padrao else ("", "")


def estado_das_senhas(image_id: str) -> dict:
    """{campo: "image" | "model" | "none"} para a tela: o campo de senha vem
    sempre vazio (só o hash existe), e sem isto ninguém sabia se a sala tinha
    senha de emergência."""
    return {
        f["key"]: senha_efetiva(image_id, f["key"])[1] or "none"
        for f in schema_for(image_id).get("fields", [])
        if f.get("type") == "password"
    }


def write_values(image_id: str, incoming: dict, *, is_admin: bool) -> dict:
    schema = schema_for(image_id)
    fields = _field_map(schema)
    info = get_site_image(image_id) or {}
    unlocked = bool(info.get("unlocked"))

    d = site_image_dir(image_id)
    with fsdb.locked(d):
        current = fsdb.read_json(d / "config.json", {"values": {}}) or {"values": {}}
        values = dict(current.get("values", {}))
        fixos = dict(current.get("admin_locked") or {})

        for key, value in incoming.items():
            field = fields.get(key)
            if field is None:
                raise ConfigError(f"{key}: campo não existe neste modelo")
            travado = bool(field.get("locked")) and not unlocked
            if travado and not is_admin:
                # mesma condição de `pode_editar`, aplicada aqui em lote para
                # não reler o esquema uma vez por campo
                raise ConfigError(f"{key}: campo bloqueado pela organização da maratona")

            if field.get("type") == "password":
                # em branco = manter a senha atual
                if value == "":
                    continue
                if value is None:
                    # apagar a senha DESTA imagem: ela volta à do modelo, se
                    # houver. É o único jeito de desfazer, já que em branco
                    # mantém. O que a administração deu só sai com o campo
                    # trancado (o espelho de gravar): o dono de uma imagem
                    # Livre não apaga o que vale quando ela voltar a Oficial
                    values.pop(f"{key}_HASH", None)
                    if travado:
                        fixos.pop(f"{key}_HASH", None)
                    continue
                values[f"{key}_HASH"] = hash_do_campo(field, _coerce(field, value))
                if travado:
                    fixos[f"{key}_HASH"] = values[f"{key}_HASH"]
                continue
            values[key] = _coerce(field, value)
            if travado:
                # A administração mudando o campo travado desta imagem. Gravar
                # o padrão do modelo desfaz (a imagem volta a seguir o modelo):
                # o "Salvar" do configureitor manda todos os campos, e sem isso
                # cada salvamento congelaria os padrões do dia nesta imagem.
                if values[key] == field.get("default"):
                    fixos.pop(key, None)
                else:
                    fixos[key] = values[key]

        conf = {"values": values}
        if fixos:
            conf["admin_locked"] = fixos
        fsdb.write_json(d / "config.json", conf)
    return effective_values(image_id)


# O nome do allowlist vira NOME DE ARQUIVO na máquina
# (/usr/share/maratona-firewall/hosts/<nome>) e linha do /etc/hosts. O esquema
# já valida ao salvar; isto é a segunda barreira, para o valor vindo de antes
# da validação existir (a mesma do 30-firewall.sh no boot).
_FW_NOME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_FW_IP = re.compile(r"^[0-9a-fA-F.:]+$")


def allowlist_firewall(image_id: str) -> list[tuple[str, str]]:
    """Os pares (nome, ip) do FIREWALL_ALLOWLIST efetivo desta imagem — o que
    o boot gravaria hoje. Itens inválidos ficam de fora."""
    bruto = effective_values(image_id).get("FIREWALL_ALLOWLIST") or []
    if isinstance(bruto, str):
        bruto = bruto.split(",")
    pares = []
    for item in bruto:
        partes = str(item).split()
        if len(partes) < 2:
            continue
        nome, ip = partes[0], partes[1]
        if nome == "maratona" or not _FW_NOME.match(nome) or not _FW_IP.match(ip):
            continue
        pares.append((nome, ip))
    return pares

