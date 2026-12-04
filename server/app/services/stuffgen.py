"""Monta o stuff v3 servido em /boot/v3/{image}/stuff.

Saída = header + variáveis de config renderizadas + módulos shell de
client/stuff/ concatenados em ordem lexical (60-postmount.d/* entra na
posição natural da ordenação). O initrd baixa e faz `.` (source) disso a
cada boot — é o mecanismo de auto-atualização do NutellaBoot.
"""

from __future__ import annotations

import re
import secrets
import time
from pathlib import Path

from .. import fsdb
from ..settings import REPO_ROOT, settings
from . import config, store
from . import wallpaper as wp_svc

STUFF_DIR = REPO_ROOT / "client" / "stuff"
VAR_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _sh_quote(value: str) -> str:
    return "'" + str(value).replace("'", "'\\''") + "'"


# Separador entre os itens de um campo `list`, quando o esquema não diz outro.
#
# Vírgula porque é o que os dois consumidores esperam, e um deles precisa: cada
# item de FIREWALL_ALLOWLIST é o par "NOME IP", com um espaço DENTRO. Juntar
# com espaço não separava errado — apagava a fronteira entre os itens, e o laço
# do firewall (`IFS=,`) via tudo como uma entrada só. Com duas linhas na lista,
# a segunda simplesmente não era liberada, sem erro e sem log; na prova isso é
# o servidor do BOCA fora do firewall.
#
# O outro é `sources=[$INPUT_SOURCES]` do dconf, uma lista GVariant, onde
# espaço entre as tuplas é erro de sintaxe — e o `dconf update` que recusa o
# arquivo derruba junto os outros ajustes da sala.
SEP_PADRAO = ","


def _render_value(value, sep: str = SEP_PADRAO) -> str:
    if value is None:
        # sem este ramo, `_sh_quote(None)` emitia a string 'None' — e
        # `MINRAM='None'` faz a comparação aritmética do boot dar erro
        return "''"
    if isinstance(value, bool):
        return "'t'" if value else "'f'"
    if isinstance(value, list):
        return _sh_quote(sep.join(str(v) for v in value))
    return _sh_quote(value)


def modules() -> list[Path]:
    if not STUFF_DIR.is_dir():
        return []
    files = [p for p in STUFF_DIR.rglob("*.sh") if p.is_file()]
    return sorted(files, key=lambda p: str(p.relative_to(STUFF_DIR)))


# O corpo dos módulos, lido uma vez e reusado. Numa primeira fase 1600 máquinas
# ligam quase juntas, e cada boot relia ~35 arquivos (~100 kB) dentro do ÚNICO
# event loop que atende todo o resto.
#
# A chave é (caminho, mtime, tamanho) de todos eles: a varredura continua a cada
# requisição — são ~35 `stat`, baratos — e é ela que garante que editar um
# módulo chegue ao próximo boot. Cache que não invalida é sede bootando com o
# script velho, que é pior que servidor lento.
_cache_modulos: tuple[tuple, str] | None = None


def _corpo_dos_modulos() -> str:
    global _cache_modulos
    mods = modules()
    try:
        chave = tuple((str(m), m.stat().st_mtime_ns, m.stat().st_size) for m in mods)
    except OSError:
        chave = ()
    if _cache_modulos and _cache_modulos[0] == chave and chave:
        return _cache_modulos[1]
    partes = []
    for mod in mods:
        partes.append(f"# ===== módulo: {mod.relative_to(STUFF_DIR)} =====")
        partes.append(mod.read_text())
    corpo = "\n".join(partes)
    _cache_modulos = (chave, corpo)
    return corpo


def render(image_id: str) -> str:
    # effective_values aplica o esquema: campos bloqueados voltam ao padrão do
    # modelo mesmo que a imagem tenha salvo outro valor antes do bloqueio.
    values = dict(config.effective_values(image_id))
    raw = store.config_values(image_id)
    # o da sede, ou o do modelo: é o md5 daqui que faz a máquina baixar, então
    # esquecer a herança neste ponto seria a sede ficar sem papel de parede
    # mesmo com o modelo tendo um
    achado = wp_svc.efetivo(image_id)
    wp_meta = achado[1] if achado else None

    lines = [
        "#!/bin/sh",
        f"# nutellaboot3 stuff — imagem {image_id} — gerado em "
        + time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "# Este arquivo é baixado e sourced pelo initrd a cada boot.",
        "",
        f"NBUID={secrets.randbelow(2**32)}",
        f"IMAGEROOT={_sh_quote(image_id)}",
        # o nome de exibição da sede. Vem por aqui, e não do pendrive, porque o
        # stuff é gerado por imagem a cada boot: numa imagem genérica com o
        # IMAGEROOT digitado à mão — que é o fluxo previsto — o pendrive não
        # teria nome nenhum para dar.
        f"NB_SITE_NAME={_sh_quote((store.get_site_image(image_id) or {}).get('fullname', ''))}",
        f"NB_SERVER={_sh_quote(settings.base_url)}",
        f"NB_MACHINE_KEY={_sh_quote(store.machine_key(image_id))}",
        f"NB_BOOT_KEY={_sh_quote(store.boot_key(image_id))}",
    ]
    if wp_meta and wp_meta.get("md5"):
        lines.append(f"NB_WALLPAPER_MD5={_sh_quote(wp_meta['md5'])}")

    # A licença do CLion: as variáveis só saem quando a chave está instalada
    # no servidor (data/secret/clion.key). Antes NB_CLION_KEY não era emitido
    # por NINGUÉM e o hook do cliente retornava na primeira linha — o CLion
    # ficou sem licença em produção sem nenhum erro em lugar algum.
    if (settings.data_root / "secret" / "clion.key").is_file():
        server_conf = fsdb.read_json(settings.data_root / "server.json", {}) or {}
        versao = (server_conf.get("clion") or {}).get("version", "CLion2026.1")
        lines.append("NB_CLION_KEY='t'")
        lines.append(f"NB_CLION_VERSION={_sh_quote(versao)}")

    # o separador é do CAMPO, não global: `60-polkit.sh` percorre
    # NB_HIDE_DOCS_APPS com o IFS padrão, então uma lista de aplicativos
    # precisaria de espaço. Ainda não é campo de formulário, mas no dia em que
    # for, um separador único seria esta mesma armadilha ao contrário.
    seps = {
        f["key"]: f.get("sep", SEP_PADRAO)
        for f in config.schema_for(image_id).get("fields", [])
        if isinstance(f, dict) and f.get("key")
    }

    for name in sorted(values):
        if not VAR_NAME_RE.match(name):
            continue  # nomes fora do padrão nunca viram código shell
        if name.startswith(("LOCK_FALLBACK", "ROOT_PASSWORD")):
            continue  # os hashes de senha saem com nome próprio, abaixo
        lines.append(f"{name}={_render_value(values[name], seps.get(name, SEP_PADRAO))}")

    # A senha da tela (o agente confere) e a de root (o `60-polkit.sh` reescreve
    # a linha do root no /etc/shadow): sem nenhuma, a variável não sai, e a
    # máquina não tem senha de emergência / o shadow da base não é tocado.
    lockhash = _hash_da_senha(image_id, raw, "LOCK_FALLBACK_PASSWORD")
    if lockhash:
        lines.append(f"NB_LOCK_FALLBACK_HASH={_sh_quote(lockhash)}")
    roothash = _hash_da_senha(image_id, raw, "ROOT_PASSWORD")
    if roothash:
        lines.append(f"NB_ROOT_PW_HASH={_sh_quote(roothash)}")

    return "\n".join(["\n".join(lines), "", _corpo_dos_modulos()]) + "\n"


def _hash_da_senha(image_id: str, raw: dict, chave: str) -> str:
    """O hash que a máquina recebe para um campo de senha: o da imagem, ou o
    padrão do modelo. Trancado, vale o que a administração deu a esta imagem,
    senão o do modelo: é a regra dos outros campos, e é o que "a sede não
    troca" quer dizer.

    A senha da tela lia só o hash da própria imagem, de agosto a dezembro de
    2026: a organização punha a senha no padrão do modelo, com cadeado, e 44
    das 46 imagens da produção ficaram sem senha de emergência, caladas."""
    campo = next(
        (f for f in config.schema_for(image_id).get("fields", []) if f.get("key") == chave),
        None,
    )
    propria = raw.get(f"{chave}_HASH", "")
    if campo is None:
        return propria
    padrao = campo.get("default_hash", "")
    # a MESMA condição de effective_values: a imagem marcada `unlocked`
    # manda na própria configuração, cadeado do modelo ou não
    unlocked = bool((store.get_site_image(image_id) or {}).get("unlocked"))
    if campo.get("locked") and not unlocked:
        return config.valores_da_administracao(image_id).get(f"{chave}_HASH", "") or padrao
    return propria or padrao
