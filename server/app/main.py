import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import errors, schemas

from .routers import (
    boot,
    config,
    health,
    images,
    invites,
    keys,
    labs,
    layers,
    machines,
    models,
    public,
    publish,
    report,
    roster,
    session,
    usb,
    whoami,
    webhooks,
)
from .settings import REPO_ROOT, VERSION, settings


def _operation_id(route: APIRoute) -> str:
    """Identificador único por rota+método.

    Várias rotas de boot aceitam GET e POST (a chave de boot pode vir no
    corpo ou no cabeçalho); sem incluir o método, o OpenAPI publicado sai com
    identificadores repetidos.
    """
    metodos = "_".join(sorted(m.lower() for m in route.methods if m != "HEAD"))
    return f"{route.name}_{metodos}"


class LegacyImagePathMiddleware:
    """Mantém `/api/v1/images/...` respondendo como `/api/v1/site-images/...`.

    NÃO REMOVER. O agente de telemetria (`client/telemetry/usr/share/mlog/
    agent.sh`) monta `"$NB_SERVER/api/v1/images/$IMAGEROOT"` e esse arquivo vai
    DENTRO da camada squashfs publicada — máquinas já em campo continuam
    chamando o caminho antigo, e não há como atualizá-las remotamente sem
    telemetria (que é justamente o que quebraria). O mesmo vale para a
    integração do MOJ, que recebeu esses caminhos documentados.

    Reescrever antes do roteamento mantém uma rota só no código e no OpenAPI.
    """

    LEGADO = "/api/v1/images/"
    ATUAL = "/api/v1/site-images/"

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path", "").startswith(self.LEGADO):
            novo = self.ATUAL + scope["path"][len(self.LEGADO) :]
            scope = {**scope, "path": novo, "raw_path": novo.encode()}
        await self.app(scope, receive, send)


class SessionCookieMiddleware:
    """Reemite o cookie de sessão quando ela foi renovada nesta requisição.

    `auth.principal` marca `request.state.reemitir_cookie` (que vive em
    scope["state"]); aqui o Set-Cookie entra na resposta. ASGI puro, como o
    de cima: um BaseHTTPMiddleware envolveria o long-poll e o SSE.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def enviar(msg):
            if msg["type"] == "http.response.start":
                sid = (scope.get("state") or {}).get("reemitir_cookie")
                if sid:
                    from starlette.responses import Response

                    from .services import sessions

                    r = Response()
                    sessions.set_cookie(r, sid)
                    msg = {**msg, "headers": list(msg.get("headers", [])) + r.raw_headers}
            await send(msg)

        await self.app(scope, receive, enviar)


@asynccontextmanager
async def _vida(app: FastAPI):
    # campo novo do esquema padrão vai para o schema.json de todo modelo aqui,
    # no restart do deploy: fora do gate abaixo porque não é tarefa de fundo, e
    # é idempotente (modelo completo não é regravado). Aviso e não info: a
    # unidade roda com --log-level warning, e a doc manda procurar esta linha.
    from .services import store

    for modelo, campos in store.completar_esquemas().items():
        logging.getLogger("uvicorn.error").warning(
            "formulario do modelo %s atualizado pelo esquema padrao: %s", modelo, ", ".join(campos)
        )

    # o gravador da série da frota vive no worker único (invariante 2): um
    # ponto por minuto para o histórico do dashboard. No lifespan e não no
    # import: os testes criam apps aos montes e não querem tarefa de fundo.
    if os.environ.get("NB3_SEM_SERIE") != "1":
        from .services import labs_series

        labs_series.iniciar()
        # o vigia de quem sumiu (machine.offline) e dos comandos que venceram
        from .services import presence

        presence.iniciar()
        # o "último uso" das chaves vive na memória e vai ao disco 1x por minuto
        from .services import keyusage

        keyusage.iniciar()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        lifespan=_vida,
        title="NutellaBoot 3",
        version=VERSION,
        description="Sistema de boot em rede da Maratona SBC de Programação",
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
        generate_unique_id_function=_operation_id,
    )
    errors.instalar(app)

    gerar_openapi = app.openapi

    def openapi_com_formatos() -> dict:
        # os formatos das respostas entram no DOCUMENTO, não nas rotas: ver
        # schemas.py para o porquê de não serem response_model
        if app.openapi_schema is None:
            schemas.aplicar(gerar_openapi())
        return app.openapi_schema

    app.openapi = openapi_com_formatos
    app.include_router(health.router)
    app.include_router(boot.router)
    app.include_router(models.router)
    app.include_router(images.router)
    app.include_router(config.router)
    app.include_router(machines.router)
    app.include_router(roster.router)
    app.include_router(webhooks.router)
    app.include_router(keys.router)
    app.include_router(labs.router)
    app.include_router(layers.router)
    app.include_router(invites.router)
    app.include_router(public.router)
    app.include_router(publish.router)
    app.include_router(report.router)
    app.include_router(usb.router)
    app.include_router(session.router)
    app.include_router(whoami.router)

    # squashfs construídos localmente (camadas extras) ficam disponíveis para
    # o boot baixar, com o md5 conferido pelo manifest.
    blobs = settings.data_root / "blobs"
    blobs.mkdir(parents=True, exist_ok=True)
    app.mount("/blobs", StaticFiles(directory=blobs), name="blobs")

    # Os temas da tela de bloqueio moram junto com o agente (vão embarcados na
    # imagem); aqui são servidos só para pré-visualização em /lock/.
    temas = REPO_ROOT / "client" / "telemetry" / "usr" / "share" / "maratona-lock" / "themes"
    if temas.is_dir():
        app.mount("/lock/themes", StaticFiles(directory=temas, html=True), name="lock-themes")

    # documentação legível a partir do próprio servidor (a home aponta para cá)
    docs = REPO_ROOT / "docs"
    if docs.is_dir():
        app.mount("/docs", StaticFiles(directory=docs), name="docs")

    web = REPO_ROOT / "web"

    # O QR da tela de bloqueio leva a /m/<código>. A página é a mesma para
    # qualquer texto e não consulta nada: o código não diz a quem não tem a
    # chave da sede se a máquina existe. Na produção quem responde é o nginx
    # (deploy/nginx-nutellaboot3.conf); aqui é para o servidor de teste.
    @app.get("/m/{codigo}", include_in_schema=False)
    async def pagina_do_codigo(codigo: str) -> FileResponse:
        return FileResponse(web / "m" / "index.html", headers={"Cache-Control": "no-cache"})

    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")

    app.add_middleware(LegacyImagePathMiddleware)
    app.add_middleware(SessionCookieMiddleware)
    return app


app = create_app()
