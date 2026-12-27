from __future__ import annotations

import json
from typing import Any
from unittest import mock

import pytest
from ai_review.memory import empty_state, encode_state_note
from ai_review.platform.github import (
    GitHubReviewPlatform,
    GitHubReviewPlatformError,
)


class Response:
    def __init__(self, status_code: int, payload: Any) -> None:
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload) if payload is not None else ""

    def json(self) -> Any:
        return self._payload


class Session:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        self.calls.append((method, url, kwargs))
        if url.endswith("/user"):
            return Response(200, {"id": 42, "login": "bot"})
        if url.endswith("/users/github-actions%5Bbot%5D"):
            return Response(200, {"id": 41898282, "login": "github-actions[bot]"})
        if url.endswith("/issues/7/comments"):
            state = encode_state_note(
                empty_state(
                    project_id="octo/repo",
                    merge_request_iid="7",
                    head_sha="h" * 40,
                )
            )
            return Response(
                200,
                [
                    {
                        "id": 1,
                        "body": state,
                        "user": {"id": 42, "login": "bot"},
                    },
                    {
                        "id": 2,
                        "body": state,
                        "user": {"id": 99, "login": "alice"},
                    },
                    {"id": 3, "body": "summary", "user": {"id": 42, "login": "bot"}},
                ],
            )
        if url.endswith("/collaborators/alice/permission"):
            return Response(200, {"permission": "write"})
        if url.endswith("/repos/octo/repo/pulls/7"):
            return Response(
                200,
                {
                    "number": 7,
                    "head": {
                        "sha": "1" * 40,
                        "ref": "feature",
                        "repo": {"full_name": "octo/repo"},
                    },
                    "base": {"sha": "0" * 40, "ref": "main"},
                },
            )
        raise AssertionError(f"unexpected request: {method} {url}")


class DiffSession:
    def __init__(self, diff: str) -> None:
        self.diff = diff
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        self.calls.append((method, url, kwargs))
        response = Response(200, None)
        response.text = self.diff
        return response


class RejectedDiffSession:
    def __init__(self, payload: Any) -> None:
        self.payload = payload

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        return Response(406, self.payload)


class StateWriteSession:
    def __init__(self, author_login: str) -> None:
        self.author_login = author_login

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        if method in {"POST", "PATCH"}:
            return Response(
                200,
                {
                    "id": 17,
                    "body": kwargs["json"]["body"],
                    "user": {"id": 42, "login": self.author_login},
                },
            )
        raise AssertionError(f"unexpected request: {method} {url}")


class MissingBotSession:
    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        return Response(404, {"message": "Not Found"})


def test_state_note_transport_preserves_authorship_for_strict_loading() -> None:
    session = Session()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    notes = platform.list_state_notes("octo/repo", 7)

    assert len(notes) == 3
    assert notes[0]["id"] == 1
    assert notes[0]["author"]["id"] == 42
    assert notes[0]["author"]["username"] == "bot"


def test_member_access_level_maps_github_write_permissions() -> None:
    session = Session()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    assert platform.member_access_level("octo/repo", "alice") == 40
    assert platform.member_access_level("octo/repo", 99) is None


def test_member_access_level_uses_dedicated_resolution_token() -> None:
    session = Session()
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "workflow-token",
        resolution_token="resolution-token",
        session=session,
    )

    assert platform.member_access_level("octo/repo", "alice") == 40
    assert session.calls[-1][2]["headers"]["Authorization"] == "Bearer resolution-token"
    request_count = len(session.calls)
    assert platform.member_access_level("octo/repo", 99) is None
    assert len(session.calls) == request_count


def test_current_user_uses_configured_bot_login_for_installation_token() -> None:
    session = Session()
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        bot_login="github-actions[bot]",
        session=session,
    )

    assert platform.current_user_id() == 41898282
    assert session.calls[-1][1].endswith("/users/github-actions%5Bbot%5D")


def test_fetch_diff_returns_raw_patch_text() -> None:
    diff = "diff --git a/a.py b/a.py\n+print('ok')\n"
    session = DiffSession(diff)
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    assert platform.fetch_diff("octo/repo", 7) == diff
    _, _, kwargs = session.calls[0]
    assert kwargs["headers"]["Accept"] == "application/vnd.github.v3.diff"


def test_fetch_diff_returns_empty_string_for_empty_response() -> None:
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=DiffSession(""))

    assert platform.fetch_diff("octo/repo", 7) == ""


def test_fetch_comparison_diff_uses_immutable_base_and_head_shas() -> None:
    diff = "diff --git a/a.py b/a.py\n+print('ok')\n"
    session = DiffSession(diff)
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    assert platform.fetch_comparison_diff("octo/repo", "0" * 40, "1" * 40) == diff
    _, url, kwargs = session.calls[0]
    assert url.endswith(f"/repos/octo/repo/compare/{'0' * 40}...{'1' * 40}")
    assert kwargs["headers"]["Accept"] == "application/vnd.github.v3.diff"


def test_fetch_diff_explains_oversized_406_response() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        session=RejectedDiffSession(
            {
                "message": "Diff is too large to display",
                "errors": [{"resource": "PullRequest", "code": "too_large"}],
            }
        ),
    )

    try:
        platform.fetch_diff("octo/repo", 7)
    except GitHubReviewPlatformError as exc:
        message = str(exc)
        assert "oversized" in message
        assert "HTTP 406/too_large" in message
        assert "no review bundle was produced" in message
    else:
        raise AssertionError("oversized raw diff was accepted")


def test_fetch_diff_keeps_minimal_406_response_generic() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test", "token", session=RejectedDiffSession(None)
    )

    try:
        platform.fetch_diff("octo/repo", 7)
    except GitHubReviewPlatformError as exc:
        message = str(exc)
        assert "raw diff request (HTTP 406)" in message
        assert "oversized" not in message
    else:
        raise AssertionError("HTTP 406 raw diff was accepted")


def test_fetch_comparison_diff_406_fails_closed() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        session=RejectedDiffSession({"message": "Diff is too large to display"}),
    )

    try:
        platform.fetch_comparison_diff("octo/repo", "0" * 40, "1" * 40)
    except GitHubReviewPlatformError as exc:
        assert "oversized" in str(exc)
    else:
        raise AssertionError("oversized immutable comparison diff was accepted")


def test_fetch_version_validates_and_returns_revision_metadata() -> None:
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=Session())

    version = platform.fetch_version("octo/repo", 7)

    assert version.base_sha == "0" * 40
    assert version.head_sha == "1" * 40
    assert version.source_branch == "feature"
    assert version.target_branch == "main"


@pytest.mark.parametrize("number", ["", "0", "-1", "7/head", "1\n", "1" * 11])
def test_fetch_version_rejects_invalid_numbers_before_request(number: str) -> None:
    session = Session()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    with pytest.raises(GitHubReviewPlatformError, match="positive integer"):
        platform.fetch_version("octo/repo", number)
    assert not session.calls


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ([], "not an object"),
        ({"number": 32}, "does not match"),
        ({"number": 7, "head": []}, "valid base.sha and head.sha"),
        ({"number": 7, "head": {}, "base": {}}, "external fork"),
        (
            {"number": 7, "head": {"repo": {"full_name": "someone/fork"}}, "base": {}},
            "external fork",
        ),
        (
            {"number": 7, "head": {"repo": {"full_name": "octo/repo"}}, "base": {}},
            "valid base.sha and head.sha",
        ),
        (
            {
                "number": 7,
                "head": {"sha": "not-a-sha", "repo": {"full_name": "octo/repo"}},
                "base": {"sha": "0" * 40},
            },
            "valid base.sha and head.sha",
        ),
    ],
)
def test_fetch_version_refuses_unbound_or_fork_metadata(payload: Any, message: str) -> None:
    session = mock.Mock()
    session.request.return_value = Response(200, payload)
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    with pytest.raises(GitHubReviewPlatformError, match=message):
        platform.fetch_version("octo/repo", "7")


def test_state_write_requires_configured_bot_to_be_actual_author() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        bot_login="expected[bot]",
        session=StateWriteSession("different[bot]"),
    )

    try:
        platform.create_state_note("octo/repo", 7, "state")
    except GitHubReviewPlatformError as exc:
        assert "expected configured bot login" in str(exc)
    else:
        raise AssertionError("state write accepted a mismatched configured bot login")


def test_state_write_accepts_configured_bot_author() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        bot_login="expected[bot]",
        session=StateWriteSession("expected[bot]"),
    )

    note = platform.update_state_note("octo/repo", 7, 17, "state")

    assert note["author"]["username"] == "expected[bot]"


def test_missing_configured_bot_has_explicit_error() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        bot_login="missing[bot]",
        session=MissingBotSession(),
    )

    try:
        platform.current_user_id()
    except GitHubReviewPlatformError as exc:
        assert "could not be resolved" in str(exc)
    else:
        raise AssertionError("missing configured bot login did not fail")


def test_list_threads_groups_replies() -> None:
    class GroupingSession(GraphQLSession):
        def __init__(self) -> None:
            super().__init__(thread_node_ids={1: "node-1", 3: "node-3"})
            self.thread_resolutions[1] = True

        def request(self, method: str, url: str, **kwargs: Any) -> Response:
            if url.endswith("/pulls/7/comments"):
                return Response(
                    200,
                    [
                        {"id": 1, "body": "root1", "created_at": "2023-01-01T00:00:00Z"},
                        {
                            "id": 2,
                            "body": "later reply to 1",
                            "in_reply_to_id": 1,
                            "created_at": "2023-01-01T00:00:02Z",
                        },
                        {"id": 3, "body": "root3", "created_at": "2023-01-01T00:00:00Z"},
                        {
                            "id": 5,
                            "body": "earlier reply to 1",
                            "in_reply_to_id": 1,
                            "created_at": "2023-01-01T00:00:01Z",
                            "author_association": "OWNER",
                        },
                        {
                            "id": 6,
                            "body": "reply to 3",
                            "in_reply_to_id": 3,
                            "created_at": "2023-01-01T00:00:01Z",
                        },
                        {
                            "id": 4,
                            "body": "orphan reply",
                            "in_reply_to_id": 999,
                            "created_at": "2023-01-01T00:00:03Z",
                        },
                    ],
                )
            # Issue comment IDs are a separate namespace from review comment IDs.
            assert not url.endswith("/issues/7/comments"), "issue comments are not threads"
            return super().request(method, url, **kwargs)

    session = GroupingSession()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    threads = platform.list_threads("octo/repo", 7)

    assert len(threads) == 3

    t1 = next(t for t in threads if t["notes"][0]["id"] == 1)
    assert [note["id"] for note in t1["notes"]] == [1, 5, 2]
    assert t1["notes"][1]["author"]["association"] == "OWNER"
    assert t1["resolved"] is True
    assert all(note["resolved"] is True for note in t1["notes"])

    t2 = next(t for t in threads if t["notes"][0]["id"] == 3)
    assert [note["id"] for note in t2["notes"]] == [3, 6]
    assert t2["resolved"] is False
    assert all(note["resolved"] is False for note in t2["notes"])

    t3 = next(t for t in threads if t["notes"][0]["id"] == 4)
    assert len(t3["notes"]) == 1

    # Listing must refresh resolution even when mutation lookup IDs are cached.
    session.thread_resolutions[1] = False
    assert (
        next(t for t in platform.list_threads("octo/repo", 7) if t["id"] == "1")["resolved"]
        is False
    )
    assert "isResolved" in session.calls[0][2]["json"]["query"]


class GraphQLSession:
    def __init__(
        self,
        thread_found: bool = True,
        *,
        lookup_response: Any | None = None,
        mutation_response: Any | None = None,
        mutation_status_code: int = 200,
        thread_node_ids: dict[int, str] | None = None,
    ) -> None:
        self.thread_found = thread_found
        self.lookup_response = lookup_response
        self.mutation_response = mutation_response
        self.mutation_status_code = mutation_status_code
        self.thread_node_ids = (
            thread_node_ids
            if thread_node_ids is not None
            else ({123: "node-1"} if thread_found else {})
        )
        self.thread_resolutions: dict[int, bool] = {}
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        self.calls.append((method, url, kwargs))
        if url.endswith("/graphql"):
            query = kwargs.get("json", {}).get("query", "")
            if "query(" in query:
                if self.lookup_response is not None:
                    return Response(200, self.lookup_response)
                nodes = [
                    {
                        "id": node_id,
                        "isResolved": self.thread_resolutions.get(database_id, False),
                        "comments": {"nodes": [{"fullDatabaseId": str(database_id)}]},
                    }
                    for database_id, node_id in self.thread_node_ids.items()
                ]
                return Response(
                    200,
                    {
                        "data": {
                            "repository": {
                                "pullRequest": {
                                    "reviewThreads": {
                                        "pageInfo": {"hasNextPage": False},
                                        "nodes": nodes,
                                    }
                                }
                            }
                        }
                    },
                )
            elif "mutation(" in query:
                if self.mutation_response is not None:
                    return Response(self.mutation_status_code, self.mutation_response)
                mutation_key = (
                    "unresolveReviewThread"
                    if "unresolveReviewThread" in query
                    else "resolveReviewThread"
                )
                node_id = kwargs["json"]["variables"]["threadId"]
                return Response(
                    200,
                    {
                        "data": {
                            mutation_key: {
                                "thread": {
                                    "id": node_id,
                                    "isResolved": mutation_key == "resolveReviewThread",
                                }
                            }
                        }
                    },
                )
        return Response(404, None)


@pytest.mark.parametrize("resolution", [None, "false", 0])
def test_thread_lookup_rejects_unverified_resolution(resolution: Any) -> None:
    session = GraphQLSession(
        lookup_response={
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "pageInfo": {"hasNextPage": False},
                            "nodes": [
                                {
                                    "id": "node-1",
                                    "isResolved": resolution,
                                    "comments": {"nodes": [{"fullDatabaseId": "123"}]},
                                }
                            ],
                        }
                    }
                }
            }
        }
    )
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    with pytest.raises(GitHubReviewPlatformError, match="no resolution state"):
        platform.resolve_thread("octo/repo", 7, "123")


def test_list_threads_rejects_a_root_missing_from_graphql() -> None:
    platform = GitHubReviewPlatform(
        "https://api.github.test", "token", session=GraphQLSession(thread_found=False)
    )
    with (
        mock.patch.object(platform, "_get_all_pages", side_effect=[[{"id": 123}]]),
        pytest.raises(GitHubReviewPlatformError, match="not found via GraphQL"),
    ):
        platform.list_threads("octo/repo", 7)


@pytest.mark.parametrize("comment_id", [1 << 31, (1 << 63) - 1])
def test_large_comment_ids_can_be_listed_and_resolved(comment_id: int) -> None:
    session = GraphQLSession(thread_node_ids={comment_id: "node-large"})
    session.thread_resolutions[comment_id] = True
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    with mock.patch.object(
        platform, "_get_all_pages", side_effect=[[{"id": comment_id, "body": "Human review"}]]
    ):
        threads = platform.list_threads("octo/repo", 7)
    assert threads[0]["id"] == str(comment_id)
    assert threads[0]["resolved"] is True
    assert threads[0]["notes"][0]["id"] == comment_id
    assert "fullDatabaseId" in session.calls[0][2]["json"]["query"]

    platform.resolve_thread("octo/repo", 7, str(comment_id), False)
    assert len(session.calls) == 2
    assert session.calls[-1][2]["json"]["variables"]["threadId"] == "node-large"


def test_resolve_thread_uses_graphql_mutation() -> None:
    session = GraphQLSession(thread_found=True)
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    thread = platform.resolve_thread("octo/repo", 7, "123")

    assert thread["id"] == "123"
    assert session.calls[-1][2]["json"]["variables"]["threadId"] == "node-1"
    assert session.calls[-1][2]["headers"]["Authorization"] == "Bearer token"


def test_resolve_thread_uses_dedicated_token_only_for_mutation() -> None:
    session = GraphQLSession(thread_found=True)
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "primary-token",
        resolution_token="resolution-token",
        session=session,
    )

    platform.resolve_thread("octo/repo", 7, "123")

    lookup, mutation = session.calls
    assert lookup[2]["headers"]["Authorization"] == "Bearer primary-token"
    assert mutation[2]["headers"]["Authorization"] == "Bearer resolution-token"


def test_resolve_thread_caches_thread_map_across_mutations() -> None:
    session = GraphQLSession(thread_node_ids={123: "node-1", 456: "node-2"})
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    platform.resolve_thread("octo/repo", 7, "123")
    platform.resolve_thread("octo/repo", 7, "456")

    lookups = [call for call in session.calls if "query(" in call[2]["json"]["query"]]
    mutations = [call for call in session.calls if "mutation(" in call[2]["json"]["query"]]
    assert len(lookups) == 1
    assert len(mutations) == 2


def test_resolve_thread_refreshes_cached_map_once_on_miss() -> None:
    session = GraphQLSession(thread_node_ids={123: "node-1"})
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    platform.resolve_thread("octo/repo", 7, "123")
    session.thread_node_ids[456] = "node-2"

    platform.resolve_thread("octo/repo", 7, "456")

    lookups = [call for call in session.calls if "query(" in call[2]["json"]["query"]]
    assert len(lookups) == 2


def test_resolve_thread_uses_ghes_graphql_endpoint() -> None:
    session = GraphQLSession()
    platform = GitHubReviewPlatform("https://github.example/api/v3", "token", session=session)

    platform.resolve_thread("octo/repo", 7, "123")

    assert session.calls[0][1] == "https://github.example/api/graphql"


def test_resolve_thread_normalizes_invalid_repository_and_pr() -> None:
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=GraphQLSession())

    for repository, change_id in (("invalid", 7), ("octo/repo", "not-a-number")):
        try:
            platform.resolve_thread(repository, change_id, "123")
        except GitHubReviewPlatformError:
            pass
        else:
            raise AssertionError("invalid repository or PR escaped platform error handling")


def test_resolve_thread_raises_error_if_not_found() -> None:
    session = GraphQLSession(thread_found=False)
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "not found via GraphQL" in str(exc)
    else:
        raise AssertionError("missing thread did not raise")


def test_resolve_thread_normalizes_graphql_lookup_errors() -> None:
    session = GraphQLSession(lookup_response={"data": None, "errors": [{"message": "denied"}]})
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "review thread lookup failed" in str(exc)
        assert "denied" in str(exc)
    else:
        raise AssertionError("GraphQL lookup error was accepted")


def test_resolve_thread_rejects_null_graphql_lookup_data() -> None:
    session = GraphQLSession(lookup_response={"data": None})
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "did not contain data" in str(exc)
    else:
        raise AssertionError("null GraphQL lookup data was accepted")


def test_resolve_thread_rejects_null_mutation_payload() -> None:
    session = GraphQLSession(mutation_response={"data": {"resolveReviewThread": None}})
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "returned no thread" in str(exc)
    else:
        raise AssertionError("null GraphQL mutation payload was accepted")


def test_resolve_thread_normalizes_graphql_mutation_errors() -> None:
    session = GraphQLSession(
        mutation_response={"data": {"resolveReviewThread": None}, "errors": [{"message": "denied"}]}
    )
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "review thread resolve failed" in str(exc)
        assert "denied" in str(exc)
    else:
        raise AssertionError("GraphQL mutation error was accepted")


def test_resolve_thread_hints_when_builtin_token_lacks_permission() -> None:
    session = GraphQLSession(
        mutation_response={
            "data": {"resolveReviewThread": None},
            "errors": [{"message": "Resource not accessible by integration"}],
        }
    )
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "AI_REVIEW_GITHUB_RESOLVE_TOKEN" in str(exc)
        assert "Pull requests read/write" in str(exc)
    else:
        raise AssertionError("GraphQL permission error was accepted")


def test_resolve_thread_does_not_blame_missing_secret_when_dedicated_token_fails() -> None:
    session = GraphQLSession(
        mutation_response={
            "data": {"resolveReviewThread": None},
            "errors": [{"message": "Resource not accessible by integration"}],
        }
    )
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        resolution_token="resolve-token",
        session=session,
    )

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "AI_REVIEW_GITHUB_RESOLVE_TOKEN" not in str(exc)
    else:
        raise AssertionError("GraphQL permission error was accepted")


def test_resolve_thread_hints_when_builtin_token_gets_http_403() -> None:
    session = GraphQLSession(
        mutation_response={"message": "Forbidden"},
        mutation_status_code=403,
    )
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "failed: 403" in str(exc)
        assert "may lack review-thread mutation permission" in str(exc)
        assert "optional AI_REVIEW_GITHUB_RESOLVE_TOKEN" in str(exc)
    else:
        raise AssertionError("HTTP 403 mutation response was accepted")


def test_resolve_thread_keeps_http_403_generic_with_dedicated_token() -> None:
    session = GraphQLSession(
        mutation_response={"message": "Forbidden"},
        mutation_status_code=403,
    )
    platform = GitHubReviewPlatform(
        "https://api.github.test",
        "token",
        resolution_token="resolve-token",
        session=session,
    )

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "failed: 403" in str(exc)
        assert "AI_REVIEW_GITHUB_RESOLVE_TOKEN" not in str(exc)
    else:
        raise AssertionError("HTTP 403 mutation response was accepted")


def test_resolve_thread_rejects_unexpected_mutation_state() -> None:
    session = GraphQLSession(
        mutation_response={
            "data": {"resolveReviewThread": {"thread": {"id": "node-1", "isResolved": False}}}
        }
    )
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    try:
        platform.resolve_thread("octo/repo", 7, "123")
    except GitHubReviewPlatformError as exc:
        assert "unexpected thread state" in str(exc)
    else:
        raise AssertionError("unexpected GraphQL mutation state was accepted")


def test_unresolve_thread_validates_successful_mutation() -> None:
    session = GraphQLSession()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)

    thread = platform.resolve_thread("octo/repo", 7, "123", resolved=False)

    assert thread["resolved"] is False
    assert "unresolveReviewThread" in session.calls[-1][2]["json"]["query"]


def test_request_retries_idempotent_verbs_on_502() -> None:
    class FlakySession:
        def __init__(self) -> None:
            self.calls = 0

        def request(self, method: str, url: str, **kwargs: Any) -> Response:
            self.calls += 1
            if self.calls < 3:
                return Response(502, {"message": "bad gateway"})
            return Response(200, {"ok": True})

    session = FlakySession()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    with mock.patch("ai_review.http_retry.sleep"):
        payload = platform._request("GET", "/repos/octo/repo")
    assert payload == {"ok": True}
    assert session.calls == 3


def test_request_does_not_retry_post() -> None:
    class Always502Session:
        def __init__(self) -> None:
            self.calls = 0

        def request(self, method: str, url: str, **kwargs: Any) -> Response:
            self.calls += 1
            return Response(502, {"message": "bad gateway"})

    session = Always502Session()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    with mock.patch("ai_review.http_retry.sleep"):
        try:
            platform._request("POST", "/repos/octo/repo/issues/7/comments", json={"body": "x"})
        except GitHubReviewPlatformError as exc:
            assert "502" in str(exc)
        else:
            raise AssertionError("POST should fail without retrying")
    assert session.calls == 1


def test_request_normalizes_exhausted_connection_errors() -> None:
    class BoomSession:
        def __init__(self) -> None:
            self.calls = 0

        def request(self, method: str, url: str, **kwargs: Any) -> Response:
            self.calls += 1
            raise ConnectionError("network down")

    session = BoomSession()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    with mock.patch("ai_review.http_retry.sleep"):
        try:
            platform._request("PATCH", "/repos/octo/repo/pulls/comments/1", json={"body": "x"})
        except GitHubReviewPlatformError as exc:
            assert "connection error" in str(exc)
        else:
            raise AssertionError("exhausted connection retries should raise platform error")
    assert session.calls == 3


def test_request_retries_and_normalizes_exhausted_proxy_errors() -> None:
    requests_connection_error = type(
        "ConnectionError",
        (Exception,),
        {"__module__": "requests.exceptions"},
    )
    proxy_error = type(
        "ProxyError",
        (requests_connection_error,),
        {"__module__": "requests.exceptions"},
    )

    class ProxyBoomSession:
        def __init__(self) -> None:
            self.calls = 0

        def request(self, method: str, url: str, **kwargs: Any) -> Response:
            self.calls += 1
            raise proxy_error("proxy down")

    session = ProxyBoomSession()
    platform = GitHubReviewPlatform("https://api.github.test", "token", session=session)
    with mock.patch("ai_review.http_retry.sleep"):
        try:
            platform._request("GET", "/repos/octo/repo")
        except GitHubReviewPlatformError as exc:
            assert "connection error" in str(exc)
        else:
            raise AssertionError("exhausted proxy retries should raise platform error")
    assert session.calls == 3
