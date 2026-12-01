"""
Help Centre and Portal Assistant endpoints.

Every route filters by the EFFECTIVE (View-As-aware) identity, exactly like
/me - never by require_permission, which checks the real signed-in actor. A
missing article and one the viewer may not see are indistinguishable (404).

The POST routes only READ. They use POST so a typed question never reaches a
URL or an access log, and they stay available during View-As. Questions are
never stored, audited or logged.
"""
from collections import OrderedDict
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_active_view_as_session,
    get_client_service_permissions,
    get_permissions,
    get_scope,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.help_centre import catalogue, figures
from app.help_centre.assistant import WELCOME, reply, suggestions
from app.help_centre.catalogue import CATEGORIES, CATEGORY_LABELS
from app.help_centre.search import SearchIndex
from app.help_centre.service import HelpView, Viewer, access_fingerprint, build_view
from app.help_centre.throttle import limit_help_questions
from app.help_centre.tours import visible_tours
from app.help_centre.types import Article, Block
from app.models.view_as import ViewAsSession
from app.schemas.help import (
    AssistantChoiceOut,
    AssistantIn,
    AssistantOut,
    AssistantSuggestIn,
    AssistantSuggestOut,
    HelpArticleOut,
    HelpBlockOut,
    HelpCategoryOut,
    HelpDestinationOut,
    HelpFeatureOut,
    HelpFigureOut,
    HelpHomeOut,
    HelpLinkOut,
    HelpNavArticleOut,
    HelpSearchIn,
    HelpSearchOut,
    HelpSearchResultOut,
    HelpTourOut,
    HelpToursOut,
    HelpTourStepOut,
)
from app.services.client_services import client_services_for_me
from app.services.permissions import PermissionSet
from app.services.scope import Scope

router = APIRouter(prefix="/help", tags=["help"])

_ItemId = Annotated[str, Path(max_length=80, pattern=r"^[a-z0-9.-]+$")]
_NOT_FOUND = HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


class _ViewCache:
    """
    Small per-process LRU of built views. Keys are access fingerprints, so a
    permission change is simply a different key. It holds only documentation
    and is recomputed from current access on every request's fingerprint.
    """

    def __init__(self, size: int) -> None:
        self._size = size
        self._items: OrderedDict[str, tuple[tuple[Article, ...], HelpView, SearchIndex]] = OrderedDict()
        self._lock = Lock()

    def get(self, key: str, viewer: Viewer) -> tuple[HelpView, SearchIndex]:
        articles = catalogue.ARTICLES
        with self._lock:
            cached = self._items.get(key)
            # Identity check: a replaced catalogue is never served stale.
            if cached is not None and cached[0] is articles:
                self._items.move_to_end(key)
                return cached[1], cached[2]
        view = build_view(viewer, articles)
        index = SearchIndex(view)
        with self._lock:
            self._items[key] = (articles, view, index)
            self._items.move_to_end(key)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return view, index


_CACHE = _ViewCache(size=64)


class HelpContext:
    """The caller's authorized view for this request."""

    def __init__(
        self,
        scope: Scope = Depends(get_scope),
        permissions: PermissionSet = Depends(get_permissions),
        service_permissions: PermissionSet = Depends(get_client_service_permissions),
        view_as: ViewAsSession | None = Depends(get_active_view_as_session),
        db: Session = Depends(get_db),
        settings: Settings = Depends(get_settings),
    ) -> None:
        viewer = Viewer(
            scope=scope,
            permissions=permissions,
            client_services=client_services_for_me(
                db, scope, service_permissions, settings, view_as_active=view_as is not None
            ),
            settings=settings,
        )
        self.viewer = viewer
        self.access = access_fingerprint(viewer)
        self.view, self.index = _CACHE.get(self.access, viewer)

    def tour_ids(self, wanted: tuple[str, ...]) -> list[str]:
        """Only tours this viewer may run, so a restricted tour id is never returned."""
        if not wanted:
            return []
        today = datetime.now(UTC).date()
        visible = {v.tour.id for v in visible_tours(self.viewer, self.view.articles, today=today)}
        return [t for t in wanted if t in visible]

    def destinations(self, article: Article) -> list[HelpFeatureOut]:
        return [HelpFeatureOut.model_validate(self.view.features[f]) for f in article.feature_ids]


def _ordered(view: HelpView) -> list[Article]:
    rank = {key: i for i, (key, _label) in enumerate(CATEGORIES)}
    return sorted(view.articles.values(), key=lambda a: (rank[a.category], a.order, a.id))


def _link(article: Article) -> HelpLinkOut:
    return HelpLinkOut.model_validate(article)


def _figure(figure_id: str) -> HelpFigureOut | None:
    """Callers pass an id taken from an already-filtered block."""
    figure = figures.FIGURES.get(figure_id)
    return HelpFigureOut.model_validate(figure) if figure else None


def _block(block: Block) -> HelpBlockOut:
    return HelpBlockOut.model_validate(block).model_copy(update={"figure": _figure(block.figure_id)})


@router.get("", response_model=HelpHomeOut)
def read_help_home(ctx: HelpContext = Depends()) -> HelpHomeOut:
    """Filtered navigation only - no article bodies."""
    ordered = _ordered(ctx.view)
    categories = [
        HelpCategoryOut(
            id=key,
            label=label,
            articles=[HelpNavArticleOut.model_validate(a) for a in ordered if a.category == key],
        )
        for key, label in CATEGORIES
    ]
    return HelpHomeOut(
        access=ctx.access,
        categories=[c for c in categories if c.articles],
        features=[HelpFeatureOut.model_validate(f) for f in ctx.view.features.values()],
    )


@router.get("/articles/{article_id}", response_model=HelpArticleOut)
def read_help_article(article_id: _ItemId, ctx: HelpContext = Depends()) -> HelpArticleOut:
    article = ctx.view.articles.get(article_id)
    if article is None:
        raise _NOT_FOUND
    ordered = _ordered(ctx.view)
    position = next(i for i, a in enumerate(ordered) if a.id == article_id)
    return HelpArticleOut(
        access=ctx.access,
        id=article.id,
        title=article.title,
        summary=article.summary,
        category=article.category,
        category_label=CATEGORY_LABELS[article.category],
        blocks=[_block(b) for b in article.blocks],
        destinations=ctx.destinations(article),
        related=[_link(ctx.view.articles[r]) for r in article.related],
        previous=_link(ordered[position - 1]) if position > 0 else None,
        next=_link(ordered[position + 1]) if position + 1 < len(ordered) else None,
        introduced_in=article.introduced_in,
        tour_ids=ctx.tour_ids(article.tour_ids),
    )


@router.post("/search", response_model=HelpSearchOut, dependencies=[Depends(limit_help_questions)])
def search_help(body: HelpSearchIn, ctx: HelpContext = Depends()) -> HelpSearchOut:
    results = []
    for hit in ctx.index.search(body.query):
        article = ctx.view.articles[hit.article_id]
        results.append(
            HelpSearchResultOut(
                article_id=article.id,
                title=article.title,
                category_label=CATEGORY_LABELS[article.category],
                block_id=hit.block_id,
                snippet=hit.snippet,
                destinations=ctx.destinations(article),
            )
        )
    return HelpSearchOut(access=ctx.access, results=results)


@router.post("/assistant", response_model=AssistantOut, dependencies=[Depends(limit_help_questions)])
def ask_assistant(body: AssistantIn, ctx: HelpContext = Depends()) -> AssistantOut:
    r = reply(
        ctx.view,
        ctx.index,
        body.query,
        context_feature_ids=frozenset(body.context_feature_ids),
        previous_article_id=body.previous_article_id,
    )
    return AssistantOut(
        access=ctx.access,
        kind=r.kind,
        text=r.text,
        article_id=r.article_id,
        article_title=r.article_title,
        block_id=r.block_id,
        steps=list(r.steps),
        notes=list(r.notes),
        figure=_figure(r.figure_id),
        destinations=[HelpFeatureOut.model_validate(f) for f in r.destinations],
        choices=[AssistantChoiceOut.model_validate(c) for c in r.choices],
        features=[HelpFeatureOut.model_validate(f) for f in r.features],
        follow_ups=list(r.follow_ups),
        tour_ids=ctx.tour_ids(r.tour_ids),
        navigate_to=r.navigate_to,
    )


@router.post("/assistant/suggestions", response_model=AssistantSuggestOut)
def suggest_questions(body: AssistantSuggestIn, ctx: HelpContext = Depends()) -> AssistantSuggestOut:
    context = frozenset(f for f in body.context_feature_ids if f in ctx.view.features)
    return AssistantSuggestOut(
        access=ctx.access, welcome=WELCOME, suggestions=list(suggestions(ctx.view, context))
    )


@router.get("/destinations/{feature_id}", response_model=HelpDestinationOut)
def resolve_destination(feature_id: _ItemId, ctx: HelpContext = Depends()) -> HelpDestinationOut:
    """Rechecked immediately before the browser navigates. Always a fixed registry path."""
    feature = ctx.view.features.get(feature_id)
    if feature is None:
        raise _NOT_FOUND
    return HelpDestinationOut(access=ctx.access, id=feature.id, href=feature.href)


@router.get("/tours", response_model=HelpToursOut)
def read_help_tours(ctx: HelpContext = Depends()) -> HelpToursOut:
    """Only the tours and steps this viewer may see. Restricted tour text never reaches the browser."""
    today = datetime.now(UTC).date()
    return HelpToursOut(
        access=ctx.access,
        tours=[
            HelpTourOut(
                tour_id=v.tour.id,
                title=v.tour.title,
                type=v.tour.type,
                category=v.tour.category,
                listed=v.listed,
                steps=[HelpTourStepOut.model_validate(s) for s in v.tour.steps],
            )
            for v in visible_tours(ctx.viewer, ctx.view.articles, today=today)
        ],
    )


@router.get("/assets/{figure_id}")
def read_help_asset(figure_id: _ItemId, ctx: HelpContext = Depends()) -> Response:
    """
    A screenshot, only when a block this viewer can see uses it. Unknown,
    unused and restricted ids are all the same 404. The path comes from the
    manifest entry, never from the request.
    """
    figure = figures.FIGURES.get(figure_id) if figure_id in ctx.view.figure_ids else None
    if figure is None or not figure.path.is_file():
        raise _NOT_FOUND
    return Response(
        content=figure.path.read_bytes(),
        media_type="image/png",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
