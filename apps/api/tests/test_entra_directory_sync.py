"""
Entra directory match (2.13.0) - app/services/entra_directory.py and
app/integrations/graph/directory_client.py.

A fake GraphDirectoryClient (same spirit as test_bamboo_source.py's
_FakeBambooClient) stands in for the real Graph call throughout - these
tests never touch a real Graph endpoint or credential.
"""


from app.integrations.graph.directory_client import GraphDirectoryError, GraphPermissionError
from app.models.invitation import EntraDirectoryEntry, EntraDirectorySyncState
from app.models.user import User
from app.services.entra_directory import (
    build_directory_lookup,
    resolve_entra_match,
    sync_entra_directory,
)


class _FakeGraphDirectoryClient:
    def __init__(self, users: list[dict] | None = None, error: Exception | None = None):
        self._users = users if users is not None else []
        self._error = error
        self.list_users_calls = 0

    def list_users(self) -> list[dict]:
        self.list_users_calls += 1
        if self._error is not None:
            raise self._error
        return self._users


def _graph_user(oid: str, *, mail: str = "", upn: str = "", display_name: str = "",
                 other_mails: list[str] | None = None,
                 user_type: str = "Member", external_state: str = "") -> dict:
    return {
        "id": oid,
        "displayName": display_name,
        "userPrincipalName": upn or mail,
        "mail": mail,
        "otherMails": other_mails or [],
        "userType": user_type,
        "externalUserState": external_state,
    }


# --------------------------------------------------------------------------- #
# sync_entra_directory - populating / diffing the cache                      #
# --------------------------------------------------------------------------- #
def test_sync_populates_entra_directory_from_graph_response(db_session):
    client = _FakeGraphDirectoryClient(users=[
        _graph_user("oid-1", mail="alice@example.com", upn="alice@example.com"),
        _graph_user("oid-2", mail="bob@example.com", upn="bob@example.com"),
    ])
    result = sync_entra_directory(db_session, client=client)

    assert result.synced is True
    assert result.users_retrieved == 2
    assert result.created == 2
    assert result.updated == 0
    assert result.removed == 0
    rows = db_session.query(EntraDirectoryEntry).all()
    assert {r.entra_object_id for r in rows} == {"oid-1", "oid-2"}

    state = db_session.get(EntraDirectorySyncState, "singleton")
    assert state is not None
    assert state.last_success_at is not None
    assert state.users_retrieved == 2
    assert state.created_count == 2


def test_existing_entries_update_in_place_not_duplicated(db_session):
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice@example.com")])
    sync_entra_directory(db_session, client=client)

    # Second sync: same oid, changed mail - must UPDATE the existing row, not add a second.
    client2 = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice.new@example.com")])
    result = sync_entra_directory(db_session, client=client2)

    assert result.created == 0
    assert result.updated == 1
    rows = db_session.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.entra_object_id == "oid-1").all()
    assert len(rows) == 1
    assert rows[0].mail == "alice.new@example.com"


def test_unchanged_row_counted_as_unchanged_not_updated(db_session):
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice@example.com")])
    sync_entra_directory(db_session, client=client)

    result = sync_entra_directory(db_session, client=client)  # identical payload again
    assert result.updated == 0
    assert result.unchanged == 1


def test_duplicate_graph_users_in_one_response_do_not_create_duplicate_cache_rows(db_session):
    """Defensive: a repeated oid within a single Graph page (e.g. a pagination
    overlap) must never attempt two INSERTs against the unique constraint."""
    client = _FakeGraphDirectoryClient(users=[
        _graph_user("oid-1", mail="alice@example.com"),
        _graph_user("oid-1", mail="alice@example.com"),
    ])
    result = sync_entra_directory(db_session, client=client)

    assert result.synced is True
    rows = db_session.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.entra_object_id == "oid-1").all()
    assert len(rows) == 1


def test_users_removed_from_entra_are_removed_from_cache(db_session):
    client = _FakeGraphDirectoryClient(users=[
        _graph_user("oid-1", mail="alice@example.com"),
        _graph_user("oid-2", mail="bob@example.com"),
    ])
    sync_entra_directory(db_session, client=client)

    client2 = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice@example.com")])
    result = sync_entra_directory(db_session, client=client2)

    assert result.removed == 1
    remaining = {r.entra_object_id for r in db_session.query(EntraDirectoryEntry).all()}
    assert remaining == {"oid-1"}


def test_graph_failure_leaves_previous_valid_cache_intact(db_session):
    good_client = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice@example.com")])
    first = sync_entra_directory(db_session, client=good_client)
    assert first.synced is True

    failing_client = _FakeGraphDirectoryClient(error=GraphDirectoryError("transient failure, retries exhausted"))
    second = sync_entra_directory(db_session, client=failing_client)

    assert second.synced is False
    assert second.error
    # The cache from the first, successful sync must be completely untouched.
    rows = db_session.query(EntraDirectoryEntry).all()
    assert len(rows) == 1
    assert rows[0].entra_object_id == "oid-1"
    state = db_session.get(EntraDirectorySyncState, "singleton")
    assert state.last_success_at is not None  # preserved from the first run
    assert state.last_error  # records the failed attempt
    assert state.last_attempted_at is not None


def test_permission_denied_is_distinguishable_from_a_generic_failure(db_session):
    failing_client = _FakeGraphDirectoryClient(
        error=GraphPermissionError("GET ... returned 403 - User.Read.All is missing or not admin-consented.")
    )
    result = sync_entra_directory(db_session, client=failing_client)

    assert result.synced is False
    assert result.permission_denied is True


# --------------------------------------------------------------------------- #
# resolve_entra_match - the deterministic oid -> email -> not_synced -> none #
# --------------------------------------------------------------------------- #
def test_signed_in_user_with_stored_oid_resolves_before_any_sync(db_session):
    """A trusted login OID is a strong signal on its own - it must never
    require the (here: never-synced) directory cache to confirm it."""
    user = User(entra_object_id="login-oid-1", email="dharmin@wcswa.com.au",
                email_normalized="dharmin@wcswa.com.au")
    db_session.add(user)
    db_session.commit()

    result = resolve_entra_match(db_session, user=user, email_normalized=user.email_normalized)
    assert result.status == "oid"
    assert result.entra_object_id == "login-oid-1"


def test_signed_in_user_reconciles_correctly_after_successful_sync(db_session):
    """Same user as above - after a successful sync that DOES include their
    oid, the result enriches with the cache row's detail without changing
    the match status itself."""
    user = User(entra_object_id="login-oid-1", email="dharmin@wcswa.com.au",
                email_normalized="dharmin@wcswa.com.au")
    db_session.add(user)
    db_session.commit()

    client = _FakeGraphDirectoryClient(users=[
        _graph_user("login-oid-1", mail="dharmin@wcswa.com.au", external_state="Accepted")
    ])
    sync_entra_directory(db_session, client=client)

    result = resolve_entra_match(db_session, user=user, email_normalized=user.email_normalized)
    assert result.status == "oid"
    assert result.entra_object_id == "login-oid-1"
    assert result.external_state == "Accepted"


def test_email_match_is_case_insensitive_and_whitespace_normalized(db_session):
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-9", mail="Shane@WCSWA.com.au")])
    sync_entra_directory(db_session, client=client)

    result = resolve_entra_match(db_session, user=None, email_normalized="  shane@wcswa.com.au  ".strip().lower())
    assert result.status == "email"
    assert result.entra_object_id == "oid-9"


def test_email_match_is_exact_not_fuzzy(db_session):
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-9", mail="shane@wcswa.com.au")])
    sync_entra_directory(db_session, client=client)

    result = resolve_entra_match(db_session, user=None, email_normalized="shane@wcswa.com.au.evil.com")
    assert result.status in ("not_synced", "none")
    assert result.status != "email"


def test_never_synced_state_is_not_shown_as_none(db_session):
    """No sync has ever run in this fresh DB - a genuine stranger's email
    must read "not_synced", never a false "none"."""
    result = resolve_entra_match(db_session, user=None, email_normalized="nobody@example.com")
    assert result.status == "not_synced"


def test_genuine_no_match_only_after_a_successful_sync(db_session):
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice@example.com")])
    sync_entra_directory(db_session, client=client)

    result = resolve_entra_match(db_session, user=None, email_normalized="definitely.not.here@example.com")
    assert result.status == "none"


def test_bulk_lookup_prefetch_matches_the_single_lookup_path(db_session):
    client = _FakeGraphDirectoryClient(users=[
        _graph_user("oid-1", mail="alice@example.com", other_mails=["alice.alt@example.com"]),
    ])
    sync_entra_directory(db_session, client=client)

    dir_by_oid, dir_by_mail = build_directory_lookup(db_session)
    bulk_result = resolve_entra_match(
        db_session, user=None, email_normalized="alice.alt@example.com",
        directory_by_oid=dir_by_oid, directory_by_mail=dir_by_mail,
    )
    single_result = resolve_entra_match(db_session, user=None, email_normalized="alice.alt@example.com")

    assert bulk_result.status == single_result.status == "email"
    assert bulk_result.entra_object_id == single_result.entra_object_id == "oid-1"


def test_does_not_match_by_name(db_session):
    """Matching is identifier-only - a name never participates."""
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="alice@example.com", upn="Alice Smith")])
    sync_entra_directory(db_session, client=client)

    result = resolve_entra_match(db_session, user=None, email_normalized="alice.smith@example.com")
    assert result.status != "email"


def test_display_name_is_stored_from_graph(db_session):
    """v2.13.1 - Graph's displayName (e.g. "Aaron Hore"), not the raw
    userPrincipalName (a B2B guest's is a synthesized
    "user_domain.com#EXT#@tenant.onmicrosoft.com" string unfit for
    display), is what gets stored for later display-name fallback use."""
    client = _FakeGraphDirectoryClient(users=[
        _graph_user(
            "oid-1", mail="aaron.hore@harc.co",
            upn="aaron.hore_harc.co#EXT#@dijitalteam.onmicrosoft.com",
            display_name="Aaron Hore",
        )
    ])
    sync_entra_directory(db_session, client=client)

    row = db_session.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.entra_object_id == "oid-1").first()
    assert row.display_name == "Aaron Hore"
    assert row.upn == "aaron.hore_harc.co#EXT#@dijitalteam.onmicrosoft.com"


def test_display_name_updates_on_resync(db_session):
    client = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="a@example.com", display_name="A One")])
    sync_entra_directory(db_session, client=client)

    client2 = _FakeGraphDirectoryClient(users=[_graph_user("oid-1", mail="a@example.com", display_name="A Two")])
    result = sync_entra_directory(db_session, client=client2)

    assert result.updated == 1
    row = db_session.query(EntraDirectoryEntry).filter(EntraDirectoryEntry.entra_object_id == "oid-1").first()
    assert row.display_name == "A Two"
