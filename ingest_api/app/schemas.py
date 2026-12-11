from datetime import datetime
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    people_indexed: int


class PeopleResolveRequest(BaseModel):
    names: list[str] = Field(default_factory=list, max_length=2000)


class PersonMatch(BaseModel):
    person_id: int
    display_name: str
    canonical_name: str


class PeopleResolveResponse(BaseModel):
    matches: dict[str, PersonMatch]
    ambiguous: list[str]
    unmatched: list[str]


class QualifierIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    person_id: int = 0
    qualifier: str = Field(min_length=1, max_length=200)


class NewsArticleIn(BaseModel):
    source: str = Field(min_length=1, max_length=40)
    url: str = Field(min_length=1, max_length=300)
    title: str = Field(min_length=1)
    published_at: datetime
    photo_url: str = ""
    place: str = Field(default="", max_length=50)
    body_text: str = Field(default="", max_length=60000)
    person_ids: list[int] = Field(default_factory=list)
    qualifiers: list[QualifierIn] = Field(default_factory=list)


class NewsBatchRequest(BaseModel):
    articles: list[NewsArticleIn] = Field(default_factory=list, max_length=500)


class NewsBatchResponse(BaseModel):
    inserted: int
    existing: int
    people_linked: int
    qualifiers_added: int
    texts_saved: int = 0


class PendingSentimentPerson(BaseModel):
    person_id: int
    display_name: str


class PendingSentimentArticle(BaseModel):
    article_id: int
    source: str
    url: str
    title: str
    published_at: int
    body_text: str
    people: list[PendingSentimentPerson] = Field(default_factory=list)


class NewsSentimentPendingResponse(BaseModel):
    articles: list[PendingSentimentArticle] = Field(default_factory=list)


class NewsSentimentItemIn(BaseModel):
    article_id: int = Field(gt=0)
    person_id: int = Field(gt=0)
    sentiment: str = Field(pattern="^(favorable|neutral|unfavorable)$")
    confidence: float = Field(ge=0.0, le=1.0)
    prob_favorable: float = Field(ge=0.0, le=1.0)
    prob_neutral: float = Field(ge=0.0, le=1.0)
    prob_unfavorable: float = Field(ge=0.0, le=1.0)
    model: str = Field(min_length=1, max_length=64)
    rubric_version: str = Field(min_length=1, max_length=32)


class NewsSentimentBatchRequest(BaseModel):
    items: list[NewsSentimentItemIn] = Field(default_factory=list, max_length=1000)


class NewsSentimentBatchResponse(BaseModel):
    upserted: int


class DeclarationsCursorResponse(BaseModel):
    source_prefix: str
    max_session_id: int
    existing_urls: list[str] = Field(default_factory=list)


class DeclarationIn(BaseModel):
    person_id: int = Field(gt=0)
    sequence: int = Field(ge=1)
    html: str = Field(min_length=1)


class DeclarationsBatchRequest(BaseModel):
    session_url: str = Field(min_length=1, max_length=200)
    spoken_at: datetime
    declarations: list[DeclarationIn] = Field(default_factory=list, max_length=1000)


class DeclarationsBatchResponse(BaseModel):
    inserted: int
    skipped: int


class CabinetMemberIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=200)


class CabinetBatchRequest(BaseModel):
    observed_at: datetime
    members: list[CabinetMemberIn] = Field(default_factory=list, max_length=100)


class CabinetBatchResponse(BaseModel):
    inserted: int
    updated: int
    matched_people: int


class ParliamentMemberIn(BaseModel):
    chamber: str = Field(pattern="^(deputies|senators)$")
    legislature: int = Field(ge=1990, le=2100)
    full_name: str = Field(min_length=2, max_length=150)
    party: str = Field(default="", max_length=100)
    county: str = Field(default="", max_length=100)
    source_url: str = Field(default="", max_length=250)
    profile_url: str = Field(default="", max_length=250)
    photo_url: str = Field(default="", max_length=250)
    birth_date: str = Field(default="", max_length=30)
    wealth_url: str = Field(default="", max_length=250)
    committees: list[str] = Field(default_factory=list, max_length=30)
    attendance_present: int | None = Field(default=None, ge=0)
    attendance_total: int | None = Field(default=None, ge=0)
    attendance_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    attendance_unit: str = Field(default="", pattern="^(|sessions|votes)$")
    votes_recorded: int | None = Field(default=None, ge=0)
    votes_for: int | None = Field(default=None, ge=0)
    votes_against: int | None = Field(default=None, ge=0)
    votes_abstain: int | None = Field(default=None, ge=0)
    votes_not_voted: int | None = Field(default=None, ge=0)
    loyalty_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    maverick_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    maverick_votes: int | None = Field(default=None, ge=0)
    maverick_total: int | None = Field(default=None, ge=0)


class ParliamentBatchRequest(BaseModel):
    observed_at: datetime
    members: list[ParliamentMemberIn] = Field(default_factory=list, max_length=1000)


class ParliamentBatchResponse(BaseModel):
    processed: int
    people_created: int
    people_matched: int
    people_ambiguous: int
    facts_upserted: int
    parties_created: int
    history_upserted: int = 0
