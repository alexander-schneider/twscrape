"""TweetDetail, UserTweets and UserByScreenName as the x.com web client sends them (tests/browser_capture).

X compares a request with what its own web client sends; any difference is a client fingerprint, and a feature set
that does not match the operation's queryId can get a 404 or a "features cannot be null" error.

Ways this can fail, covered below:
- a stale queryId that no current web client sends;
- variables the web client does not send (`withV2Timeline`, `withSafetyModeUserFields`), other values
  (`with_rux_injections` true), a missing `rankingMode`, another key order, or a page's cursor in another place;
- the shared GQL_FEATURES merged into an operation that sends its own exact set, or a switch missing, extra, with
  another value or in another order;
- fieldToggles missing or different;
- the single-page path (`_gql_item`) or the signed control read sending another shape than the paging path;
- the other operations losing their shared feature set.
"""

import json
from pathlib import Path
from typing import Any, cast

import pytest

import twscrape.api as api_module
from twscrape.api import API
from twscrape.utils import gather

CAPTURE = Path(__file__).parent / "browser_capture"


def _capture(name: str) -> dict:
    return json.loads((CAPTURE / f"{name}.json").read_text())


def _with(variables: dict, after: str | None = None, **extra) -> dict:
    """The capture's variables with `extra` values; a new key goes right after `after` (else at the end)."""
    result = {}
    for key, value in variables.items():
        result[key] = extra.pop(key, value)
        if key == after:
            result.update(extra)
            extra = {}
    return {**result, **extra}


def _page(cursor_type: str | None = None, cursor: str | None = None) -> dict:
    entries = [{"entryId": "tweet-1", "content": {"entryType": "TimelineTimelineItem"}}]
    if cursor is not None:
        entries.append(
            {
                "entryId": f"cursor-{cursor}",
                "content": {
                    "entryType": "TimelineTimelineCursor",
                    "cursorType": cursor_type,
                    "value": cursor,
                },
            }
        )
    return {
        "data": {
            "timeline": {"instructions": [{"type": "TimelineAddEntries", "entries": entries}]}
        }
    }


class _Response:
    def __init__(self, payload: dict):
        self._payload = payload

    def json(self):
        return self._payload


@pytest.fixture
def sent(monkeypatch):
    """Every (url, params) the API sends; each answer is the next queued page, then a page without a cursor."""
    calls: list[tuple[str, dict]] = []
    pages: list[dict] = []

    class FakeQueueClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url: str, params: dict | None = None, headers=None):
            calls.append((url, params or {}))
            return _Response(pages.pop(0) if pages else _page())

        async def post(self, url, json=None):
            raise AssertionError("these operations go as GET, like the web client")

    monkeypatch.setattr(api_module, "QueueClient", FakeQueueClient)
    calls_and_pages = calls, pages
    return calls_and_pages


def _assert_web_client_request(call: tuple[str, dict], capture: dict, variables: dict) -> None:
    url, params = call
    assert url.endswith(capture["@path"].split("/graphql/", 1)[1])
    assert list(params) == ["variables", "features", "fieldToggles"]
    sent_variables = json.loads(params["variables"])
    assert list(sent_variables.items()) == list(variables.items())
    assert list(json.loads(params["features"]).items()) == list(capture["features"].items())
    assert list(json.loads(params["fieldToggles"]).items()) == list(
        capture["fieldToggles"].items()
    )


async def test_tweet_replies_send_the_web_clients_tweet_detail(api_mock: API, sent):
    calls, pages = sent
    capture = _capture("tweet_detail")
    pages.append(_page("ShowMoreThreads", "more-1"))

    await gather(api_mock.tweet_replies_raw(1999, limit=-1))

    assert len(calls) == 2
    first = _with(capture["variables"], focalTweetId="1999", referrer="tweet")
    _assert_web_client_request(calls[0], capture, first)
    # The web client puts the cursor right after focalTweetId.
    _assert_web_client_request(
        calls[1], capture, _with(first, after="focalTweetId", cursor="more-1")
    )


async def test_tweet_details_send_the_web_clients_tweet_detail(api_mock: API, sent):
    calls, _ = sent
    capture = _capture("tweet_detail")

    await api_mock.tweet_details_raw(1999)

    # A tweet opened directly: the web client has no referrer to send.
    variables = {k: v for k, v in capture["variables"].items() if k != "referrer"}
    _assert_web_client_request(calls[0], capture, _with(variables, focalTweetId="1999"))


async def test_user_tweets_send_the_web_clients_user_tweets(api_mock: API, sent):
    calls, pages = sent
    capture = _capture("user_tweets")
    pages.append(_page("Bottom", "next-1"))

    await gather(api_mock.user_tweets_raw(42, limit=-1))

    assert len(calls) == 2
    first = _with(capture["variables"], userId="42")
    _assert_web_client_request(calls[0], capture, first)
    # The web client puts the cursor right after count.
    _assert_web_client_request(calls[1], capture, _with(first, after="count", cursor="next-1"))


async def test_one_user_tweets_page_through_gql_item_sends_the_same_request(api_mock: API, sent):
    """Callers that bound the requests per author read one page with _gql_item; it must not fall back to the
    shared feature set."""
    calls, _ = sent
    capture = _capture("user_tweets")
    variables = _with(capture["variables"], userId="42")

    await api_mock._gql_item(api_module.OP_UserTweets, dict(variables))

    _assert_web_client_request(calls[0], capture, variables)


async def test_user_by_login_sends_the_web_clients_user_by_screen_name(api_mock: API, sent):
    calls, _ = sent
    capture = _capture("user_by_screen_name")

    await api_mock.user_by_login_raw("someone")

    _assert_web_client_request(
        calls[0], capture, _with(capture["variables"], screen_name="someone")
    )


async def test_the_signed_control_read_sends_the_web_clients_user_by_screen_name(monkeypatch):
    from types import SimpleNamespace

    from twscrape.queue_client import CONTROL_SCREEN_NAME, QueueClient

    capture = _capture("user_by_screen_name")
    calls: list[tuple[str, dict]] = []

    class FakeClient:
        async def get(self, url: str, params: dict | None = None, headers=None):
            calls.append((url, params or {}))
            return SimpleNamespace(status_code=500, json=lambda: {})

    client = QueueClient.__new__(QueueClient)
    client.ctx = cast(Any, SimpleNamespace(acc=SimpleNamespace(username="u1"), clt=FakeClient()))
    client.proxy = client.impersonate = None

    await client._signed_control_succeeds()

    _assert_web_client_request(
        calls[0], capture, _with(capture["variables"], screen_name=CONTROL_SCREEN_NAME)
    )


async def test_other_operations_keep_the_shared_feature_set(api_mock: API, sent):
    calls, _ = sent

    await gather(api_mock._gql_items(api_module.OP_Following, {"userId": "1", "count": 20}))

    _, params = calls[0]
    assert list(params) == ["variables", "features"]
    assert json.loads(params["features"]) == api_module.GQL_FEATURES


# The switches and toggles today's web client (2026-12-27) names for the two lookups by IDs: 40 of TweetDetail's 43,
# and five for users.
@pytest.mark.parametrize(
    "method,path,variables,switches,toggles",
    [
        (
            "tweets_by_ids_raw",
            "yW_CmYWEKwaOpAEHpNSReg/TweetResultsByRestIds",
            {
                "tweetIds": ["20", "1999"],
                "includePromotedContent": True,
                "withBirdwatchNotes": True,
                "withVoice": True,
                "withCommunity": True,
            },
            40,
            6,
        ),
        (
            "users_by_ids_raw",
            "ubfbnAM4qTlMTOYleYhXSg/UsersByRestIds",
            {"userIds": ["20", "1999"]},
            5,
            None,
        ),
    ],
)
async def test_lookups_by_ids_send_their_own_switches(
    api_mock: API, sent, method, path, variables, switches, toggles
):
    calls, _ = sent

    await getattr(api_mock, method)([20, 1999])

    ((url, params),) = calls
    assert url.endswith(f"/i/api/graphql/{path}")
    assert json.loads(params["variables"]) == variables
    assert len(json.loads(params["features"])) == switches
    assert (
        len(json.loads(params["fieldToggles"])) if toggles else params.get("fieldToggles")
    ) == (toggles)
