"""Configuração da imagem (configureitor) e wallpaper."""

from __future__ import annotations


from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse

from .. import auth
from ..services import config as cfg
from ..services import eventos, invites, owners, store
from ..services import wallpaper as wp

router = APIRouter(prefix="/api/v1")


def _check_wallpaper_editable(image: str, p) -> None:
    """Wallpaper travado é decisão da organização (como os campos `locked`):
    só a administração troca.

    A trava pode vir do MODELO (vale para todas as sedes dele, e é o caminho
    normal) ou da própria sede (que os convites emitem por imagem)."""
    if wp.travado(image) and p.kind != "admin":
        raise HTTPException(400, "o papel de parede desta imagem foi definido pela organização")


@router.get("/site-images/{image}/config")
async def get_config(image: str, p=Depends(auth.require_image_access())) -> dict:
    info = store.get_site_image(image) or {}
    achado = wp.efetivo(image)
    # com `origin`: um papel de parede que a pessoa não reconhece e não
    # consegue trocar, sem dizer de onde veio, vira chamado de suporte
    wallpaper = achado[1] if achado else None
    can_edit_locked = p.kind == "admin" or bool(info.get("unlocked"))
    # Quem trava os campos com cadeado, para a tela dizer a quem pedir. Na sede
    # da maratona é a organização; na imagem de um sub-admin é o perfil
    # Oficial, que o dono troca se o convite dele deixa. "Definido pela
    # organização" no laboratório do próprio dono mandava procurar quem não era.
    dono = str(info.get("owner") or "")
    if not owners.is_owner_id(dono):
        locked_by = "organization"
    elif invites.permite_livre(owners.code_of(dono)):
        locked_by = "profile"
    else:
        locked_by = "invite"
    return {
        "image": {
            "id": image,
            "fullname": info.get("fullname", ""),
            "model": info.get("model", ""),
            "unlocked": bool(info.get("unlocked")),
        },
        "schema": cfg.esquema_publico(cfg.schema_for(image)),
        "values": cfg.effective_values(image),
        # o campo de senha vem sempre vazio: isto diz o que vale hoje
        "passwords": cfg.estado_das_senhas(image),
        "wallpaper": wallpaper,
        "can_edit_locked": can_edit_locked,
        "locked_by": locked_by,
        # wallpaper travado: definido pela organização (no modelo ou na
        # própria sede), o dono não troca
        "can_edit_wallpaper": p.kind == "admin" or not wp.travado(image),
    }


@router.put("/site-images/{image}/config")
async def put_config(
    image: str, body: dict, p=Depends(auth.require_image_access(service_scope="config:write"))
) -> dict:
    values = body.get("values", body)
    if not isinstance(values, dict):
        raise HTTPException(400, "esperava um objeto com os valores")
    antes = cfg.allowlist_firewall(image)
    try:
        applied = cfg.write_values(image, values, is_admin=(p.kind == "admin"))
    except cfg.ConfigError as e:
        raise HTTPException(400, str(e))
    # o allowlist vai à máquina no boot; sem isto, o que entrasse com a sala
    # já ligada só valia depois de um reboot (o domínio da prova bloqueado)
    if cfg.allowlist_firewall(image) != antes:
        from .machines import sincronizar_firewall

        sincronizar_firewall(image, p.name or p.kind)
    # o evento existia no catálogo desde o começo e nunca era emitido: quem
    # inscrevesse um webhook em config.updated não recebia nada
    eventos.publicar(image, "config.updated", {"keys": sorted(applied)})
    return {"ok": True, "values": applied, "passwords": cfg.estado_das_senhas(image)}


@router.get("/site-images/{image}/wallpaper")
async def get_wallpaper(image: str, request: Request, tk: str = Query("")):
    """O arquivo em si, para a prévia do configureitor.

    `<img src>` não manda cabeçalho: aceita o token da imagem em `?tk=` ou o
    cookie de sessão SEM exigir `X-NB-Console` — mesmo desenho, e mesma razão,
    do SSE em `machines.py`. É GET, não muda estado, e sem CORS uma página de
    outro site não lê a resposta.

    A tela apontava para `/boot/v3/{id}/wallpaper`, que pede a chave de boot —
    credencial que a sede não tem e que um `<img>` não conseguiria mandar. A
    prévia nunca carregou em imagem nenhuma.
    """
    p = auth.principal_de_link(request, tk, image)
    if p is None or not p.can_see_image(image):
        raise HTTPException(401, "credencial ausente ou inválida")

    achado = wp.efetivo(image)
    if not achado:
        raise HTTPException(404, "sem wallpaper")
    caminho, meta = achado
    return FileResponse(
        caminho,
        media_type=meta.get("content_type", "image/png"),
        headers={"ETag": f'"{meta["md5"]}"'},
    )


@router.put("/site-images/{image}/wallpaper")
async def put_wallpaper(
    image: str,
    file: UploadFile = File(...),
    p=Depends(auth.require_image_access(service_scope="config:write")),
) -> dict:
    """Recebe o arquivo (o nb2 pedia uma URL, baixava no servidor na hora de
    salvar e derrubava o salvamento inteiro quando a URL falhava)."""
    _check_wallpaper_editable(image, p)
    data = await file.read(wp.MAX_BYTES + 1)
    try:
        return wp.gravar(store.site_image_dir(image), data, file.filename or "")
    except wp.WallpaperError as e:
        raise HTTPException(413 if "maior que" in str(e) else 400, str(e))


@router.delete("/site-images/{image}/wallpaper", status_code=204)
async def delete_wallpaper(
    image: str, p=Depends(auth.require_image_access(service_scope="config:write"))
) -> None:
    _check_wallpaper_editable(image, p)
    # apaga só o DA SEDE; se o modelo tiver um, a sede volta a usar aquele
    wp.apagar(store.site_image_dir(image))
