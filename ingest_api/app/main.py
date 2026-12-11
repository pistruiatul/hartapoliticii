from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI

from app.config import Settings
from app.repository import RepositoryBundle
from app.repository.cabinet import CabinetRepository
from app.repository.db import Database
from app.repository.declarations import DeclarationsRepository
from app.repository.news import NewsRepository
from app.repository.parliament import ParliamentRepository
from app.repository.people import PeopleRepository
from app.routes import cabinet, declarations, health, news, parliament, people

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("ingest_api")


def build_repository_bundle(settings: Settings) -> RepositoryBundle:
    db = Database(settings)
    people_repo = PeopleRepository(db)
    people_index = people_repo.load_index()
    news_repo = NewsRepository(db)
    news_repo.ensure_schema()
    logger.info("Loaded %d people into in-memory resolution index", len(people_index))
    return RepositoryBundle(
        db=db,
        people_index=people_index,
        people_repo=people_repo,
        news_repo=news_repo,
        declarations_repo=DeclarationsRepository(db),
        cabinet_repo=CabinetRepository(db),
        parliament_repo=ParliamentRepository(db),
    )


def create_app(
    settings: Settings | None = None,
    repos: RepositoryBundle | None = None,
) -> FastAPI:
    cfg = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.api_token = cfg.api_token
        if repos is not None:
            application.state.repos = repos
        else:
            application.state.repos = build_repository_bundle(cfg)
        yield

    application = FastAPI(
        title="Harta Politicii Ingest API",
        version="1.0.0",
        description="Internal HTTP+JSON API isolating MariaDB persistence from independent scrapers.",
        lifespan=lifespan,
    )
    application.state.api_token = cfg.api_token
    if repos is not None:
        application.state.repos = repos

    application.include_router(health.router)
    application.include_router(people.router)
    application.include_router(news.router)
    application.include_router(declarations.router)
    application.include_router(cabinet.router)
    application.include_router(parliament.router)
    return application


app = create_app()
