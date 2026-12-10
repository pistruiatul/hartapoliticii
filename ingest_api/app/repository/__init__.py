from dataclasses import dataclass

from app.repository.cabinet import CabinetRepository
from app.repository.db import Database
from app.repository.declarations import DeclarationsRepository
from app.repository.news import NewsRepository
from app.repository.parliament import ParliamentRepository
from app.repository.people import PeopleIndex, PeopleRepository


@dataclass
class RepositoryBundle:
    db: Database
    people_index: PeopleIndex
    people_repo: PeopleRepository
    news_repo: NewsRepository
    declarations_repo: DeclarationsRepository
    cabinet_repo: CabinetRepository
    parliament_repo: ParliamentRepository
