"""Quem pode ver e mexer em quê.

Uma regra atravessa tudo aqui: para um sub-admin, o que é de outro dono
**não existe** — as rotas respondem 404, não 403. Um 403 confirmaria que o
nome está tomado e por quem, e nomes são livres por ordem de chegada; virar
oráculo de existência é dar um mapa de graça.

A exceção deliberada são os modelos públicos: o sub-admin precisa enxergá-los
para derivar site-images deles, mas só de leitura.
"""

from __future__ import annotations

import hashlib

from .. import auth
from . import invites, keys, layerbuilds, owners, store


def is_admin(p: auth.Principal) -> bool:
    return p.kind == "admin"


def quota(p: auth.Principal, recurso: str) -> int | None:
    """Teto do principal para `models` | `site_images` | `builds`. None = sem
    limite (é o caso do admin)."""
    if is_admin(p):
        return None
    return owners.quotas(p.owner).get(recurso)


# --- o dono, do jeito que pode ser mostrado ---
#
# O id do dono de um sub-admin é `invite:<CÓDIGO>`, e o código É a credencial
# de console dele (invariante 18). Então o `owner` cru só sai para a
# administração e para o próprio dono; para qualquer outro olhar (token da
# sede, chave de serviço, outro sub-admin vendo um modelo público) vai o
# rótulo e uma referência curta que não se reverte.


def owner_ref(owner: str) -> str:
    return hashlib.sha256(owner.encode()).hexdigest()[:8]


def owner_publico(owner: str) -> dict:
    if not owners.is_owner_id(owner):
        return {"owner_kind": "admin", "owner_label": "", "owner_ref": "admin"}
    rec = owners.get(owner) or {}
    inv = invites.get(owners.code_of(owner)) or {}
    rotulo = rec.get("label") or inv.get("label") or inv.get("note") or ""
    return {"owner_kind": "subadmin", "owner_label": rotulo, "owner_ref": owner_ref(owner)}


def pode_ver_dono(p: auth.Principal, owner: str) -> bool:
    return is_admin(p) or (p.kind == "subadmin" and owner == p.owner)


def site_image_para(p: auth.Principal, info: dict) -> dict:
    """O `image.json` como `p` pode vê-lo. Toda rota que devolve a imagem a
    alguém que não entrou pelo console passa por aqui."""
    dono = info.get("owner") or "admin"
    out = {k: v for k, v in info.items() if k != "owner"}
    out.update(owner_publico(dono))
    if pode_ver_dono(p, dono):
        out["owner"] = dono
    return out


# --- modelos ---


def can_use_model(p: auth.Principal, name: str) -> bool:
    """Ver o modelo e derivar site-images dele."""
    if not store.model_exists(name):
        return False
    if is_admin(p):
        return True
    return store.model_owner(name) == p.owner or store.model_is_public(name)


def can_manage_model(p: auth.Principal, name: str) -> bool:
    """Alterar camadas, formulário e cadeados — só o dono. Modelo público de
    outro dono é leitura: se o sub-admin pudesse editá-lo, uma trava de imagem
    Oficial cairia por tabela em todas as sedes que usam o mesmo modelo."""
    if not store.model_exists(name):
        return False
    if is_admin(p):
        return True
    return store.model_owner(name) == p.owner


def visible_models(p: auth.Principal) -> list[dict]:
    nomes = store.list_models() if is_admin(p) else _nomes_visiveis(p)
    out = []
    for n in nomes:
        tpl = store.get_model(n) or {}
        dono = store.model_owner(n)
        out.append(
            {
                "name": n,
                "description": tpl.get("description", ""),
                "public": bool(tpl.get("public")),
                # o dono cru é credencial: num modelo público de OUTRO
                # sub-admin, quem olha recebe só o rótulo
                **({"owner": dono} if pode_ver_dono(p, dono) else {}),
                **owner_publico(dono),
                "mine": dono == p.owner,
                "layers": len(tpl.get("layers", [])),
                "used_by": len(store.models_using(n)),
                "can_manage": can_manage_model(p, n),
            }
        )
    return out


def _nomes_visiveis(p: auth.Principal) -> list[str]:
    meus = set(store.list_models(owner=p.owner))
    publicos = {n for n in store.list_models() if store.model_is_public(n)}
    return sorted(meus | publicos)


# --- site-images ---


def can_see_site_image(p: auth.Principal, image_id: str) -> bool:
    if not store.site_image_exists(image_id):
        return False
    return is_admin(p) or store.site_image_owner(image_id) == p.owner


can_manage_site_image = can_see_site_image


def visible_site_images(p: auth.Principal, prefix: str = "") -> list[dict]:
    if is_admin(p):
        return store.list_site_images(prefix)
    if getattr(p, "kind", "") == "service":
        # serviço filtra pelos GLOBS da chave (o owner de serviço é "", e o
        # filtro por dono daria tudo-ou-nada errado: a chave compartilhada do
        # dashboard com images=["26br*"] veria zero sedes). A de sub-admin
        # filtra também pelo dono dela, dentro de can_see_image
        return [
            i for i in store.list_site_images(prefix) if p.can_see_image(i["id"], str(i.get("owner") or "admin"))
        ]
    return store.list_site_images(prefix, owner=p.owner)


def imagem_para_servico(info: dict, *, completa: bool = False) -> dict:
    """O que uma chave de serviço vê de uma sede: o bastante para se localizar
    (id, nome, país, quantas máquinas), nunca o dono nem os cadeados."""
    from . import machines

    out = {"id": info.get("id", ""), "fullname": info.get("fullname", "")}
    pais = store.country_of(info)
    if pais:
        out["country"] = pais
    out["machines_total"] = len(machines.list_macs(out["id"])) if out["id"] else 0
    if completa:
        for k in ("model", "namespace", "unlocked", "created_at"):
            if k in info:
                out[k] = info[k]
    return out


def imagens_para_servico(p: auth.Principal, prefix: str = "") -> list[dict]:
    return [imagem_para_servico(i) for i in visible_site_images(p, prefix)]


def whoami_servico(p: auth.Principal) -> dict:
    """A chave de serviço se enxergando: sem isto o MOJ provava a chave batendo
    em `GET machines` e pedia os ids das imagens à mão."""
    return {
        "kind": "service",
        "name": p.name,
        "label": p.name,
        "scopes": sorted(p.scopes),
        # cru, para mostrar a quem administra o que a chave cobre; [] = todas
        "image_globs": list(p.images),
        # resolvido AGORA: uma sede criada depois entra sozinha se o glob casar
        "images": [i["id"] for i in visible_site_images(p)],
    }


# --- criação ---


def check_can_create(p: auth.Principal, recurso: str, nome: str) -> str | None:
    """Devolve a mensagem do erro, ou None se pode criar. Vale para modelo e
    site-image — as duas têm as mesmas duas barreiras: nome reservado e cota."""
    if is_admin(p):
        return None
    if store.name_is_reserved(nome):
        return "esse nome é reservado à administração; escolha outro"
    limite = quota(p, recurso)
    if limite is None:
        return None
    usados = owners.usage(p.owner).get(recurso, 0)
    if usados >= limite:
        return f"cota esgotada ({usados}/{limite}); peça mais à administração"
    return None


def whoami(p: auth.Principal) -> dict:
    """O que a tela precisa para se adaptar sozinha, sem adivinhar pelo 403."""
    if is_admin(p):
        return {
            "kind": "admin",
            "label": p.name or "administração",
            "owner": "admin",
            "can_create_reserved": True,
            "can_publish_models": True,
            "can_manage_invites": True,
            "quotas": {"models": None, "site_images": None, "builds": None, "service_keys": None},
            "usage": {
                "models": len(store.list_models()),
                "site_images": len(store.list_site_images()),
                "builds": sum(1 for _ in layerbuilds.todos()),
                "service_keys": keys.contar(),
            },
        }
    rec = owners.get(p.owner) or {}
    inv = invites.get(owners.code_of(p.owner)) or {}
    return {
        "kind": "subadmin",
        "label": rec.get("label") or "sub-administração",
        "owner": p.owner,
        "can_create_reserved": False,
        "can_publish_models": False,
        "can_manage_invites": False,
        "quotas": owners.quotas(p.owner),
        "usage": owners.usage(p.owner),
        # o que o convite deixa escolher ao criar imagem (a criação recusa o
        # resto): a tela só oferece Livre quando o convite permite
        "invite_profile": {
            "unlocked": invites.permite_livre(owners.code_of(p.owner)),
            "wallpaper_locked": bool(inv.get("wallpaper_locked", False)),
        },
    }
