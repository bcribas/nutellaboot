"""Espaço em disco das máquinas: alerta e portão do destrave.

A home do time divide o disco com outras coisas (camadas em cache, outra
partição do Windows, ou a própria RAM quando o arquivo da home não pôde ser
criado), e as sedes relataram máquinas que começaram a prova com poucos GB
ou MB livres. Na final de 07/11/2026 os times usaram até ~3 GB em 5 horas;
quem começa com pouco fica sem disco no meio da prova.

Tudo aqui sai do `sysdisk` que o agente já manda (`home_free_mb`,
`root_free_mb`), então vale com o agente que está em campo:
  * alerta `disk.home_low` quando a home cai abaixo de `MIN_HOME_FREE_GB`;
  * alerta `disk.root_low` quando a raiz (overlay em RAM) cai abaixo de 1 GB —
    na 26cbdodr ela encheu e o agente parou de mandar telemetria;
  * o destrave da SALA pula a máquina com a home abaixo do mínimo; o destrave
    por máquina é o "forçar" de quem já olhou.

O alerta é de MUDANÇA de estado (invariante 17): sobe na passagem para baixo
do limite e só volta a subir depois que o espaço passou do limite com folga.
Sem isso, dispensar o alerta de uma máquina que continua cheia o faria voltar
no status seguinte, a cada 45 s.
"""

from __future__ import annotations

import time

from .. import fsdb
from . import config
from .machines import machine_dir

PADRAO_GB = 10
RAIZ_MIN_MB = 1024
FOLGA_MB = 1024
# o cleanhomenow volta antes de a limpeza acabar (escreve num FIFO e sai): o
# status colhido logo depois ainda vê a home de antes
LIMPEZA_ASSENTA_S = 120

HOME = "disk.home_low"
RAIZ = "disk.root_low"


def minimo_home_mb(image_id: str) -> int:
    """O mínimo da sede, em MB (0 = sem mínimo)."""
    try:
        gb = float(config.effective_values(image_id).get("MIN_HOME_FREE_GB", PADRAO_GB))
    except (TypeError, ValueError):
        gb = PADRAO_GB
    return max(0, int(gb * 1024))


def home_na_ram(status: dict) -> bool:
    """A home é a RAM (modo live, escolhido no menu com persistenthome=n)?

    O agente novo diz (`home_kind`); o de campo não, mas com a home na RAM
    os dois sistemas de arquivos são o mesmo e o espaço livre é igual. Desde
    11/2026 o boot não cai mais na RAM sozinho (para em NO HOME), então home
    na RAM é sempre escolha, e escolha não passa pelo mínimo."""
    sd = status.get("sysdisk") or {}
    tipo = sd.get("home_kind")
    if tipo:
        return tipo == "ram"
    home, raiz = _livre(status, "home_free_mb"), _livre(status, "root_free_mb")
    return home is not None and home == raiz


def _livre(status: dict, campo: str) -> float | None:
    v = (status.get("sysdisk") or {}).get(campo)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def confere(image_id: str, mac: str, status: dict) -> list[dict]:
    """Chamado a cada status. Devolve os alertas NOVOS (já gravados)."""
    from . import alerts

    minimo = 0 if home_na_ram(status) else minimo_home_mb(image_id)
    regras = (
        ("disk_home_low", HOME, _livre(status, "home_free_mb"), minimo),
        ("disk_root_low", RAIZ, _livre(status, "root_free_mb"), RAIZ_MIN_MB),
    )
    if all(livre is None for _, _, livre, _ in regras):
        return []
    d = machine_dir(image_id, mac)
    subir = []
    with fsdb.locked(d):
        info = fsdb.read_json(d / "machine.json", {}) or {}
        mudou = False
        for chave, kind, livre, limite in regras:
            if livre is None or limite <= 0:
                continue
            baixo = bool(info.get(chave))
            if not baixo and livre < limite:
                info[chave] = True
                mudou = True
                subir.append((kind, livre, limite))
            elif baixo and livre >= limite + FOLGA_MB:
                info.pop(chave, None)
                mudou = True
        if mudou:
            fsdb.write_json(d / "machine.json", info)
    # o alerta trava o mesmo diretório: só depois de soltar
    novos = []
    for kind, livre, limite in subir:
        a = alerts.raise_alert(
            image_id,
            mac,
            kind,
            # só números: as telas mostram o `detail` como veio, nos três
            # idiomas, e o rótulo do tipo já diz o que é (livre < mínimo)
            f"{livre / 1024:.1f} GB < {limite / 1024:.0f} GB",
            {"free_mb": int(livre), "min_mb": limite},
        )
        if not a.get("repeated"):
            novos.append(a)
    return novos


def home_baixa(image_id: str, mac: str, minimo: int | None = None) -> dict | None:
    """O último status diz home abaixo do mínimo? Devolve
    `{mac, home_free_mb, verified}`, ou None.

    `verified` é falso quando o status é anterior à última limpeza confirmada
    (precontest/cleanhomenow) mais o tempo de a limpeza assentar: o destrave
    logo depois do precontest não pode barrar a máquina que a limpeza
    consertou."""
    minimo = minimo_home_mb(image_id) if minimo is None else minimo
    if minimo <= 0:
        return None
    d = machine_dir(image_id, mac)
    status = fsdb.read_json(d / "status.json", {}) or {}
    livre = _livre(status, "home_free_mb")
    if livre is None or livre >= minimo or home_na_ram(status):
        return None
    info = fsdb.read_json(d / "machine.json", {}) or {}
    visto = float(info.get("last_seen") or 0)
    limpo = float(info.get("home_cleaned_at") or 0)
    verificado = not limpo or visto >= limpo + LIMPEZA_ASSENTA_S
    return {"mac": mac, "home_free_mb": int(livre), "verified": verificado}


def separa(image_id: str, macs: list[str]) -> tuple[list[str], list[dict], list[dict]]:
    """Para o destrave da sala: (destravar, puladas, sem_conferência).

    Pulada é a máquina com home abaixo do mínimo num status posterior à
    limpeza. A de status anterior à limpeza destrava, mas volta na lista
    `unverified` para quem destravou olhar."""
    minimo = minimo_home_mb(image_id)
    destravar, puladas, duvida = [], [], []
    for mac in macs:
        baixa = home_baixa(image_id, mac, minimo) if minimo else None
        if baixa and baixa["verified"]:
            puladas.append({"mac": mac, "home_free_mb": baixa["home_free_mb"]})
            continue
        if baixa:
            duvida.append({"mac": mac, "home_free_mb": baixa["home_free_mb"]})
        destravar.append(mac)
    return destravar, puladas, duvida


def marca_limpeza(image_id: str, mac: str) -> None:
    """O ack de uma limpeza de home: daqui a LIMPEZA_ASSENTA_S o status
    seguinte já fala da home limpa."""
    d = machine_dir(image_id, mac)
    with fsdb.locked(d):
        info = fsdb.read_json(d / "machine.json", {}) or {}
        info["home_cleaned_at"] = time.time()
        fsdb.write_json(d / "machine.json", info)
