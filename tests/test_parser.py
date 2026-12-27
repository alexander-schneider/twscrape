import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Callable

import pytest
from httpx import Response

import twscrape.models as models_module
from twscrape import API, gather
from twscrape.models import (
    AudiospaceCard,
    BroadcastCard,
    ParseDriftError,
    PollCard,
    SummaryCard,
    Trend,
    Tweet,
    User,
    UserRef,
    parse_tweet,
    parse_tweets,
    parse_user,
    parse_users,
)
from twscrape.utils import find_obj, get_or

BASE_DIR = os.path.dirname(__file__)
DATA_DIR = os.path.join(BASE_DIR, "mocked-data")
os.makedirs(DATA_DIR, exist_ok=True)


def get_api():
    api = API()
    # To be sure all tests are mocked
    api.pool = None  # type: ignore
    return api


class FakeRep:
    text: str

    def __init__(self, text: str):
        self.text = text

    def json(self):
        return json.loads(self.text)


def fake_rep(filename: str):
    filename = filename if filename.endswith(".json") else f"{filename}.json"
    filename = filename if filename.startswith("/") else os.path.join(DATA_DIR, filename)

    with open(filename) as fp:
        return FakeRep(fp.read())


def mock_rep(fn: Callable, filename: str, as_generator=False):
    rep = fake_rep(filename)

    async def cb_rep(*args, **kwargs):
        return rep

    async def cb_gen(*args, **kwargs):
        yield rep

    assert "__self__" in dir(fn)
    cb = cb_gen if as_generator else cb_rep
    cb.__name__ = fn.__name__
    cb.__self__ = fn.__self__  # pyright: ignore
    setattr(fn.__self__, fn.__name__, cb)  # pyright: ignore


def check_tweet(doc: Tweet | None):
    assert doc is not None
    assert isinstance(doc.id, int)
    assert isinstance(doc.id_str, str)
    assert str(doc.id) == doc.id_str

    assert doc.url is not None
    assert doc.id_str in doc.url
    assert doc.user is not None

    assert isinstance(doc.conversationId, int)
    assert isinstance(doc.conversationIdStr, str)
    assert str(doc.conversationId) == doc.conversationIdStr

    if doc.inReplyToTweetId is not None:
        assert isinstance(doc.inReplyToTweetId, int)
        assert isinstance(doc.inReplyToTweetIdStr, str)
        assert str(doc.inReplyToTweetId) == doc.inReplyToTweetIdStr

    if doc.inReplyToUser:
        check_user_ref(doc.inReplyToUser)

    if doc.mentionedUsers:
        for x in doc.mentionedUsers:
            check_user_ref(x)

    obj = doc.dict()
    assert doc.id == obj["id"]
    assert doc.id_str == obj["id_str"]
    assert doc.user.id == obj["user"]["id"]

    assert "url" in obj
    assert "_type" in obj
    assert obj["_type"] == "snscrape.modules.twitter.Tweet"

    assert "url" in obj["user"]
    assert "_type" in obj["user"]
    assert obj["user"]["_type"] == "snscrape.modules.twitter.User"

    txt = doc.json()
    assert isinstance(txt, str)
    assert str(doc.id) in txt

    if doc.media is not None:
        if len(doc.media.photos) > 0:
            assert doc.media.photos[0].url is not None

        if len(doc.media.videos) > 0:
            for x in doc.media.videos:
                assert x.thumbnailUrl is not None
                assert x.duration is not None
                for v in x.variants:
                    assert v.url is not None
                    assert v.bitrate is not None
                    assert v.contentType is not None

    if doc.retweetedTweet is not None:
        try:
            assert doc.rawContent.endswith(doc.retweetedTweet.rawContent), "content should be full"
        except AssertionError as e:
            print("\n" + "-" * 60)
            print(doc.url)
            print("1:", doc.rawContent)
            print("2:", doc.retweetedTweet.rawContent)
            print("-" * 60)
            raise e

    check_user(doc.user)
    assert doc.bookmarkedCount is not None


def check_user(doc: User):
    assert doc.id is not None
    assert isinstance(doc.id, int)
    assert isinstance(doc.id_str, str)
    assert str(doc.id) == doc.id_str

    assert doc.username is not None
    assert doc.descriptionLinks is not None
    assert doc.pinnedIds is not None
    if doc.pinnedIds:
        for x in doc.pinnedIds:
            assert isinstance(x, int)

    if len(doc.descriptionLinks) > 0:
        for x in doc.descriptionLinks:
            assert x.url is not None
            assert x.text is not None
            assert x.tcourl is not None

    obj = doc.dict()
    assert doc.id == obj["id"]
    assert doc.username == obj["username"]

    txt = doc.json()
    assert isinstance(txt, str)
    assert str(doc.id) in txt


def check_user_ref(doc: UserRef):
    assert isinstance(doc.id, int)
    assert isinstance(doc.id_str, str)
    assert str(doc.id) == doc.id_str

    assert doc.username is not None
    assert doc.displayname is not None

    obj = doc.dict()
    assert doc.id == obj["id"]
    assert doc.id_str == obj["id_str"]


def check_trend(doc: Trend):
    assert doc.name is not None
    assert doc.trend_url is not None
    assert doc.trend_metadata is not None
    assert isinstance(doc.grouped_trends, list) or doc.grouped_trends is None

    assert doc.trend_url.url is not None
    assert doc.trend_url.urlType is not None
    assert isinstance(doc.trend_url.urlEndpointOptions, list)


async def test_search():
    api = get_api()
    mock_rep(api.search_raw, "raw_search", as_generator=True)

    items = await gather(api.search("elon musk lang:en", limit=20))
    assert len(items) > 0

    bookmarks_count = 0
    for doc in items:
        check_tweet(doc)
        bookmarks_count += doc.bookmarkedCount
        if doc.quotedTweet is not None:
            bookmarks_count += doc.quotedTweet.bookmarkedCount

    assert bookmarks_count > 0, "`bookmark_fields` key is changed or unluck search data"


async def test_user_by_id():
    api = get_api()
    mock_rep(api.user_by_id_raw, "raw_user_by_id")

    doc = await api.user_by_id(2244994945)
    assert doc is not None
    assert doc.id == 2244994945
    assert doc.username == "XDevelopers"

    obj = doc.dict()
    assert doc.id == obj["id"]
    assert doc.username == obj["username"]

    txt = doc.json()
    assert isinstance(txt, str)
    assert str(doc.id) in txt


async def test_user_by_login():
    api = get_api()
    mock_rep(api.user_by_login_raw, "raw_user_by_login")

    doc = await api.user_by_login("xdevelopers")
    assert doc is not None
    assert doc.id == 2244994945
    assert doc.username == "XDevelopers"

    obj = doc.dict()
    assert doc.id == obj["id"]
    assert doc.username == obj["username"]

    txt = doc.json()
    assert isinstance(txt, str)
    assert str(doc.id) in txt


async def test_user_parse_current_shape():
    doc = User.parse(
        {
            "__typename": "User",
            "id": 2030572972407435264,
            "rest_id": "2030572972407435264",
            "is_blue_verified": False,
            "core": {
                "created_at": "Sun Mar 08 09:14:58 +0000 2026",
                "name": "Shauna Fatora",
                "screen_name": "SFatora73036",
            },
            "avatar": {
                "image_url": "https://pbs.twimg.com/profile_images/2030572993135435777/N5cWNSt4_normal.jpg"
            },
            "legacy": {
                "description": "",
                "entities": {"description": {"urls": []}},
                "followers_count": 0,
                "friends_count": 2,
                "statuses_count": 5,
                "favourites_count": 0,
                "listed_count": 0,
                "media_count": 5,
                "pinned_tweet_ids_str": [],
            },
            "location": {"location": ""},
            "privacy": {"protected": False},
            "profile_bio": {"description": ""},
            "verification": {"verified": False},
        }
    )

    assert doc.username == "SFatora73036"
    assert doc.displayname == "Shauna Fatora"
    assert doc.id == 2030572972407435264
    assert doc.id_str == "2030572972407435264"
    assert doc.url == "https://x.com/SFatora73036"
    check_user(doc)


async def test_user_ref_parse_current_shape():
    doc = UserRef.parse(
        {
            "__typename": "User",
            "id": 2397143521,
            "rest_id": "2397143521",
            "core": {
                "name": "Dalton Brewer",
                "screen_name": "daltonbrewer",
            },
        }
    )

    assert doc.id == 2397143521
    assert doc.id_str == "2397143521"
    assert doc.username == "daltonbrewer"
    assert doc.displayname == "Dalton Brewer"
    check_user_ref(doc)


def test_parse_users_current_shape_without_graphql_id():
    payload = {
        "data": {
            "user": {
                "result": {
                    "__typename": "User",
                    "rest_id": "2030572972407435264",
                    "core": {
                        "created_at": "Sun Mar 08 09:14:58 +0000 2026",
                        "name": "Shauna Fatora",
                        "screen_name": "SFatora73036",
                    },
                    "avatar": {
                        "image_url": "https://pbs.twimg.com/profile_images/2030572993135435777/N5cWNSt4_normal.jpg"
                    },
                    "location": {"location": ""},
                    "privacy": {"protected": False},
                    "profile_bio": {"description": ""},
                    "verification": {"verified": False},
                    "is_blue_verified": False,
                }
            }
        }
    }

    users = list(parse_users(payload))

    assert len(users) == 1
    assert users[0].id == 2030572972407435264
    assert users[0].username == "SFatora73036"
    check_user(users[0])


def test_parse_users_current_shape_with_malformed_nested_fields():
    payload = {
        "data": {
            "user": {
                "result": {
                    "__typename": "User",
                    "rest_id": "2030572972407435264",
                    "legacy": None,
                    "core": {
                        "created_at": "Sun Mar 08 09:14:58 +0000 2026",
                        "name": "Shauna Fatora",
                        "screen_name": "SFatora73036",
                    },
                    "avatar": "bad-avatar",
                    "location": ["bad-location"],
                    "privacy": "public",
                    "profile_bio": "bio",
                    "verification": "verified",
                    "is_blue_verified": False,
                }
            }
        }
    }

    users = list(parse_users(payload))

    assert len(users) == 1
    assert users[0].username == "SFatora73036"
    assert users[0].profileImageUrl == ""
    assert users[0].location == ""
    assert users[0].rawDescription == ""
    check_user(users[0])


def test_parse_tweet_with_legacy_null_current_shape():
    payload = {
        "data": {
            "search_by_raw_query": {
                "search_timeline": {
                    "timeline": {
                        "instructions": [
                            {
                                "entries": [
                                    {
                                        "content": {
                                            "itemContent": {
                                                "tweet_results": {
                                                    "result": {
                                                        "__typename": "Tweet",
                                                        "rest_id": "2031000000000000001",
                                                        "legacy": None,
                                                        "created_at": "Wed May 27 12:00:00 +0000 2026",
                                                        "full_text": "$NVDA earnings setup",
                                                        "lang": "en",
                                                        "reply_count": 1,
                                                        "retweet_count": 2,
                                                        "favorite_count": 3,
                                                        "quote_count": 4,
                                                        "bookmark_count": 5,
                                                        "conversation_id_str": "2031000000000000001",
                                                        "entities": {
                                                            "hashtags": [],
                                                            "symbols": [{"text": "NVDA"}],
                                                            "user_mentions": [],
                                                            "urls": [],
                                                        },
                                                        "core": {
                                                            "user_results": {
                                                                "result": {
                                                                    "__typename": "User",
                                                                    "rest_id": "2030572972407435264",
                                                                    "legacy": None,
                                                                    "core": {
                                                                        "created_at": "Sun Mar 08 09:14:58 +0000 2026",
                                                                        "name": "Shauna Fatora",
                                                                        "screen_name": "SFatora73036",
                                                                    },
                                                                    "avatar": {
                                                                        "image_url": "https://pbs.twimg.com/profile_images/2030572993135435777/N5cWNSt4_normal.jpg"
                                                                    },
                                                                    "location": {"location": ""},
                                                                    "privacy": {
                                                                        "protected": False
                                                                    },
                                                                    "profile_bio": {
                                                                        "description": ""
                                                                    },
                                                                    "verification": {
                                                                        "verified": False
                                                                    },
                                                                    "is_blue_verified": False,
                                                                }
                                                            }
                                                        },
                                                    }
                                                }
                                            }
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                }
            }
        }
    }

    tweets = list(parse_tweets(payload))

    assert len(tweets) == 1
    tweet = tweets[0]
    assert tweet.id == 2031000000000000001
    assert tweet.user.username == "SFatora73036"
    assert tweet.rawContent == "$NVDA earnings setup"
    assert tweet.bookmarkedCount == 5
    assert tweet.user.profileImageUrl.endswith("_normal.jpg")
    check_tweet(tweet)


def test_parse_tweets_current_shape_without_tweet_rest_id():
    payload = {
        "data": {
            "search_by_raw_query": {
                "search_timeline": {
                    "timeline": {
                        "instructions": [
                            {
                                "entries": [
                                    {
                                        "content": {
                                            "itemContent": {
                                                "tweet_results": {
                                                    "result": {
                                                        "__typename": "Tweet",
                                                        "id_str": "2031000000000000002",
                                                        "legacy": None,
                                                        "created_at": "Wed May 27 12:00:00 +0000 2026",
                                                        "full_text": "$NVDA without rest_id",
                                                        "lang": "en",
                                                        "reply_count": 1,
                                                        "retweet_count": 2,
                                                        "favorite_count": 3,
                                                        "quote_count": 4,
                                                        "bookmark_count": 5,
                                                        "conversation_id_str": "2031000000000000002",
                                                        "entities": {
                                                            "hashtags": [],
                                                            "symbols": [{"text": "NVDA"}],
                                                            "user_mentions": [],
                                                            "urls": [],
                                                        },
                                                        "core": {
                                                            "user_results": {
                                                                "result": {
                                                                    "__typename": "User",
                                                                    "rest_id": "2030572972407435264",
                                                                    "legacy": None,
                                                                    "core": {
                                                                        "created_at": "Sun Mar 08 09:14:58 +0000 2026",
                                                                        "name": "Shauna Fatora",
                                                                        "screen_name": "SFatora73036",
                                                                    },
                                                                    "avatar": {
                                                                        "image_url": "https://pbs.twimg.com/profile_images/2030572993135435777/N5cWNSt4_normal.jpg"
                                                                    },
                                                                    "location": {"location": ""},
                                                                    "privacy": {
                                                                        "protected": False
                                                                    },
                                                                    "profile_bio": {
                                                                        "description": ""
                                                                    },
                                                                    "verification": {
                                                                        "verified": False
                                                                    },
                                                                    "is_blue_verified": False,
                                                                }
                                                            }
                                                        },
                                                    }
                                                }
                                            }
                                        }
                                    }
                                ]
                            }
                        ]
                    }
                }
            }
        }
    }

    tweets = list(parse_tweets(payload))

    assert len(tweets) == 1
    assert tweets[0].id == 2031000000000000002
    assert tweets[0].id_str == "2031000000000000002"
    assert tweets[0].rawContent == "$NVDA without rest_id"
    check_tweet(tweets[0])


def test_retweet_original_is_not_duplicated_as_top_level_tweet():
    tweets = list(parse_tweets(fake_rep("_issue_42").json()))
    wrapper = next(tweet for tweet in tweets if tweet.id == 1665951747842641921)

    assert wrapper.retweetedTweet is not None
    assert all(tweet.id != wrapper.retweetedTweet.id for tweet in tweets)


def test_retweet_original_is_kept_when_it_has_its_own_timeline_entry():
    wrapper_entry = fake_rep("_issue_42").json()
    wrapper = wrapper_entry["content"]["itemContent"]["tweet_results"]["result"]
    original = deepcopy(wrapper["legacy"]["retweeted_status_result"]["result"])
    original_id = original["rest_id"]
    original_entry = {
        "entryId": f"tweet-{original_id}",
        "content": {
            "entryType": "TimelineTimelineItem",
            "itemContent": {"tweet_results": {"result": original}},
        },
    }

    tweets = list(parse_tweets({"entries": [wrapper_entry, original_entry]}))

    assert {tweet.id for tweet in tweets} == {1665951747842641921, int(original_id)}


async def test_tweet_details():
    api = get_api()
    mock_rep(api.tweet_details_raw, "raw_tweet_details")

    doc = await api.tweet_details(1649191520250245121)
    assert doc is not None, "tweet should not be None"
    check_tweet(doc)

    assert doc.id == 1649191520250245121
    assert doc.user is not None, "tweet.user should not be None"


async def test_tweet_replies():
    api = get_api()
    mock_rep(api.tweet_replies_raw, "raw_tweet_replies", as_generator=True)

    twid = 1649191520250245121
    tweets = await gather(api.tweet_replies(twid, limit=20))
    assert len(tweets) > 0

    for doc in tweets:
        check_tweet(doc)
        assert doc.inReplyToTweetId == twid


async def test_followers():
    api = get_api()
    mock_rep(api.followers_raw, "raw_followers", as_generator=True)

    users = await gather(api.followers(2244994945))
    assert len(users) > 0

    for doc in users:
        check_user(doc)


async def test_verified_followers():
    api = get_api()
    mock_rep(api.verified_followers_raw, "raw_verified_followers", as_generator=True)

    users = await gather(api.verified_followers(2244994945))
    assert len(users) > 0

    for doc in users:
        check_user(doc)
        assert doc.blue is True, "snould be only Blue users"


async def test_subscriptions():
    api = get_api()
    mock_rep(api.subscriptions_raw, "raw_subscriptions", as_generator=True)

    users = await gather(api.subscriptions(44196397))
    assert len(users) > 0

    for doc in users:
        check_user(doc)


async def test_following():
    api = get_api()
    mock_rep(api.following_raw, "raw_following", as_generator=True)

    users = await gather(api.following(2244994945))
    assert len(users) > 0

    for doc in users:
        check_user(doc)


async def test_retweters():
    api = get_api()
    mock_rep(api.retweeters_raw, "raw_retweeters", as_generator=True)

    users = await gather(api.retweeters(1649191520250245121))
    assert len(users) > 0

    for doc in users:
        check_user(doc)


async def test_user_tweets():
    api = get_api()
    mock_rep(api.user_tweets_raw, "raw_user_tweets", as_generator=True)

    tweets = await gather(api.user_tweets(2244994945))
    assert len(tweets) > 0

    is_any_pinned = False
    for doc in tweets:
        check_tweet(doc)
        is_any_pinned = is_any_pinned or doc.id in doc.user.pinnedIds

    assert is_any_pinned, "at least one tweet should be pinned (or bad luck with data)"


async def test_user_tweets_and_replies():
    api = get_api()
    mock_rep(api.user_tweets_and_replies_raw, "raw_user_tweets_and_replies", as_generator=True)

    tweets = await gather(api.user_tweets_and_replies(2244994945))
    assert len(tweets) > 0

    for doc in tweets:
        check_tweet(doc)

    ids = {doc.id_str for doc in tweets}
    # quoted, but also listed as rows of profile-conversation modules
    assert {"1887669545998929945", "1894426290406773113"} <= ids
    # only embedded as a quote
    assert "1877581125608153389" not in ids


async def test_raw_user_media():
    api = get_api()
    mock_rep(api.user_media_raw, "raw_user_media", as_generator=True)

    tweets = await gather(api.user_media(2244994945))
    assert len(tweets) > 0

    for doc in tweets:
        check_tweet(doc)
        assert doc.media is not None
        media_count = len(doc.media.photos) + len(doc.media.videos) + len(doc.media.animated)
        assert media_count > 0, f"{doc.url} should have media"


async def test_list_timeline():
    api = get_api()
    mock_rep(api.list_timeline_raw, "raw_list_timeline", as_generator=True)

    tweets = await gather(api.list_timeline(1494877848087187461))
    assert len(tweets) > 0

    for doc in tweets:
        check_tweet(doc)


async def test_trends():
    api = get_api()
    mock_rep(api.trends_raw, "raw_trends", as_generator=True)

    items = await gather(api.trends("sport"))
    assert len(items) > 0

    for doc in items:
        check_trend(doc)


async def test_trend_parse_without_url_endpoint_options():
    doc = Trend.parse(
        {
            "name": "Developers",
            "rank": "1",
            "trend_url": {
                "url": "twitter://trending/?trend_name=Developers",
                "urlType": "DeepLink",
            },
            "trend_metadata": {
                "url": {
                    "url": "twitter://trending/?trend_name=Developers",
                    "urlType": "DeepLink",
                },
            },
            "grouped_trends": [
                {
                    "name": "Open Source",
                    "url": {
                        "url": "twitter://trending/?trend_name=Open%20Source",
                        "urlType": "DeepLink",
                    },
                }
            ],
        }
    )

    assert doc.rank == 1
    assert doc.trend_url.urlEndpointOptions == []
    assert doc.trend_metadata.domain_context == ""
    assert doc.trend_metadata.meta_description == ""
    assert doc.trend_metadata.url.urlEndpointOptions == []
    assert doc.grouped_trends[0].url.urlEndpointOptions == []


async def test_tweet_with_video():
    api = get_api()

    files = [
        ("manual_tweet_with_video_1.json", 1671508600538161153),
        ("manual_tweet_with_video_2.json", 1671753569412820992),
    ]

    for file, twid in files:
        mock_rep(api.tweet_details_raw, file)
        doc = await api.tweet_details(twid)
        assert doc is not None
        check_tweet(doc)


async def test_issue_28():
    api = get_api()

    mock_rep(api.tweet_details_raw, "_issue_28_1")
    doc = await api.tweet_details(1658409412799737856)
    assert doc is not None
    check_tweet(doc)

    assert doc.id == 1658409412799737856
    assert doc.user is not None

    assert doc.retweetedTweet is not None
    assert doc.retweetedTweet.viewCount is not None
    assert doc.viewCount is not None  # views should come from retweetedTweet
    assert doc.viewCount == doc.retweetedTweet.viewCount
    check_tweet(doc.retweetedTweet)

    mock_rep(api.tweet_details_raw, "_issue_28_2")
    doc = await api.tweet_details(1658421690001502208)
    assert doc is not None
    check_tweet(doc)
    assert doc.id == 1658421690001502208
    assert doc.viewCount is not None

    assert doc.quotedTweet is not None
    assert doc.quotedTweet.id != doc.id
    check_tweet(doc.quotedTweet)
    assert doc.quotedTweet.viewCount is not None


async def test_issue_42():
    raw = fake_rep("_issue_42").json()
    doc = parse_tweet(raw, 1665951747842641921)
    assert doc is not None
    assert doc.retweetedTweet is not None
    assert doc.rawContent is not None
    assert doc.retweetedTweet.rawContent is not None
    assert doc.rawContent.endswith(doc.retweetedTweet.rawContent)


async def test_issue_56():
    raw = fake_rep("_issue_56").json()
    doc = parse_tweet(raw, 1682072224013099008)
    assert doc is not None
    assert len(set([x.tcourl for x in doc.links])) == len(doc.links)
    assert len(doc.links) == 5


async def test_cards():
    # Issues:
    # - https://github.com/vladkens/twscrape/issues/72
    # - https://github.com/vladkens/twscrape/issues/191

    # Check SummaryCard
    raw = fake_rep("card_summary").json()
    doc = parse_tweet(raw, 1696922210588410217)
    assert doc is not None
    assert doc.card is not None
    assert isinstance(doc.card, SummaryCard)
    assert doc.card._type == "summary"
    assert doc.card.title is not None
    assert doc.card.description is not None
    assert doc.card.url is not None

    # Check PollCard
    raw = fake_rep("card_poll").json()
    doc = parse_tweet(raw, 1780666831310877100)
    assert doc is not None
    assert doc.card is not None
    assert isinstance(doc.card, PollCard)
    assert doc.card._type == "poll"
    assert doc.card.finished is not None
    assert doc.card.options is not None
    assert len(doc.card.options) > 0
    for x in doc.card.options:
        assert x.label is not None
        assert x.votesCount is not None

    # Check BrodcastCard
    raw = fake_rep("card_broadcast").json()
    doc = parse_tweet(raw, 1790441814857826439)
    assert doc is not None and doc.card is not None
    assert doc.card._type == "broadcast"
    assert isinstance(doc.card, BroadcastCard)
    assert doc.card.title is not None
    assert doc.card.url is not None
    assert doc.card.photo is not None

    # Check AudiospaceCard
    raw = fake_rep("card_audiospace").json()
    doc = parse_tweet(raw, 1789054061729173804)
    assert doc is not None and doc.card is not None
    assert doc.card._type == "audiospace"
    assert isinstance(doc.card, AudiospaceCard)
    assert doc.card.url is not None


def test_poll_choice_images_card_is_parsed_as_poll_card():
    card = models_module._parse_card(
        {
            "card": {
                "legacy": {
                    "name": "1906814671912599552:poll_choice_images",
                    "binding_values": [
                        {
                            "key": "choice1_label",
                            "value": {"type": "STRING", "string_value": "Bullish"},
                        },
                        {
                            "key": "choice1_count",
                            "value": {"type": "STRING", "string_value": "12"},
                        },
                        {
                            "key": "choice2_label",
                            "value": {"type": "STRING", "string_value": "Bearish"},
                        },
                        {
                            "key": "choice2_count",
                            "value": {"type": "STRING", "string_value": "8"},
                        },
                        {
                            "key": "counts_are_final",
                            "value": {"type": "BOOLEAN", "boolean_value": False},
                        },
                        {
                            "key": "choice1_image",
                            "value": {
                                "type": "IMAGE",
                                "image_value": {
                                    "height": 120,
                                    "width": 120,
                                    "url": "https://example.com/bullish.jpg",
                                },
                            },
                        },
                    ],
                }
            }
        },
        "https://x.com/StockSandbox/status/2045183670500401612",
    )

    assert isinstance(card, PollCard)
    assert card.finished is False
    assert [(option.label, option.votesCount) for option in card.options] == [
        ("Bullish", 12),
        ("Bearish", 8),
    ]


def test_parse_tweets_aborts_after_too_many_item_failures(tmp_path, monkeypatch):
    tweets = {str(idx): {"id": idx} for idx in range(4)}

    monkeypatch.setattr("twscrape.models.PARSE_ERROR_DUMP_DIR", str(tmp_path))
    monkeypatch.setattr("twscrape.models.PARSE_ERROR_DUMP_LIMIT", 2)
    monkeypatch.setattr("twscrape.models.PARSE_ERROR_LIMIT_PER_RESPONSE", 3)
    models_module.PARSE_ERROR_DUMP_WRITER.reset()
    monkeypatch.setattr("twscrape.models.to_old_rep", lambda rep: {"tweets": tweets, "users": {}})
    monkeypatch.setattr(
        "twscrape.models.Tweet.parse",
        lambda obj, res: (_ for _ in ()).throw(ValueError(f"boom-{obj['id']}")),
    )

    with pytest.raises(ParseDriftError, match="3 item failures"):
        list(parse_tweets({}))

    dumps = sorted(tmp_path.iterdir())
    assert len(dumps) == 2


def test_parse_tweets_falls_back_to_embedded_author_when_users_map_is_missing(monkeypatch):
    raw = fake_rep("raw_search").json()
    old = models_module.to_old_rep(raw)

    tweet_id, tweet_obj = next(iter(old["tweets"].items()))
    user_id = tweet_obj["user_id_str"]
    old["tweets"] = {tweet_id: tweet_obj}
    old["users"] = {}

    monkeypatch.setattr("twscrape.models.to_old_rep", lambda rep: old)

    docs = list(parse_tweets(raw))

    assert len(docs) == 1
    doc = docs[0]
    assert doc.user.id_str == user_id
    assert doc.user.username == "PengellySt72806"


def author_tweet(tweet_id: str, user_id: str | None = "42", author=None):
    obj = {
        "__typename": "Tweet",
        "rest_id": tweet_id,
        "legacy": {
            "id_str": tweet_id,
            "user_id_str": user_id,
            "created_at": "Wed Jan 01 12:00:00 +0000 2025",
            "full_text": f"Tweet {tweet_id}",
            "entities": {},
        },
    }
    if author is not None:
        obj["core"] = {"user_results": {"result": author}}
    return obj


@pytest.mark.parametrize("partial_first", [False, True])
def test_complete_profile_survives_partial_copy(partial_first):
    full = {
        "__typename": "User",
        "rest_id": "42",
        "core": {"screen_name": "known", "name": "Known User"},
        "relationship_counts": {"followers": 17},
    }
    partial = {"__typename": "User", "rest_id": "42", "core": {"screen_name": "known"}}
    copies = [partial, full] if partial_first else [full, partial]

    users = list(parse_users({"data": {"users": copies}}))

    assert len(users) == 1
    assert (users[0].id, users[0].username, users[0].displayname, users[0].followersCount) == (
        42,
        "known",
        "Known User",
        17,
    )


@pytest.mark.parametrize(
    "author,handle",
    [
        (None, ""),
        ({"__typename": "UserUnavailable"}, ""),
        ({"__typename": "User", "rest_id": "42"}, ""),
        ({"__typename": "User", "rest_id": "42", "core": {}}, ""),
        ({"__typename": "User", "rest_id": "42", "core": {"screen_name": "known"}}, "known"),
    ],
)
def test_tweet_without_author_profile_keeps_real_identity(author, handle):
    docs = list(parse_tweets({"data": {"tweet": author_tweet("100", author=author)}}))

    assert len(docs) == 1
    assert (docs[0].id, docs[0].rawContent, docs[0].user.id, docs[0].user.username) == (
        100,
        "Tweet 100",
        42,
        handle,
    )
    assert docs[0].url == f"https://x.com/{handle or 'i'}/status/100"
    assert docs[0].user.url == f"https://x.com/{handle or 'i/user/42'}"


@pytest.mark.parametrize(
    "tweet_user_id,expected_id,expected_handle,expected_name",
    [
        (None, 42, "known", "Known User"),
        ("42", 42, "known", "Known User"),
        ("43", 43, "", ""),
    ],
)
def test_flat_author_numeric_id_preserves_identity(
    tweet_user_id, expected_id, expected_handle, expected_name
):
    author = {"id": 42, "screen_name": "known", "name": "Known User"}
    raw = {"data": {"tweet": author_tweet("100", user_id=tweet_user_id, author=author)}}

    docs = list(parse_tweets(raw))

    assert [(doc.id, doc.user.id, doc.user.username, doc.user.displayname) for doc in docs] == [
        (100, expected_id, expected_handle, expected_name)
    ]


def test_missing_author_id_does_not_invent_a_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(models_module, "PARSE_ERROR_DUMP_DIR", str(tmp_path))
    raw = {"data": {"tweet": author_tweet("100", user_id=None)}}

    assert list(parse_tweets(raw)) == []
    assert list(parse_users(raw)) == []
    assert (
        parse_user(
            Response(200, json={"data": {"user": {"result": {"__typename": "UserUnavailable"}}}})
        )
        is None
    )


@pytest.mark.parametrize("quote_link_matches", [False, True])
@pytest.mark.parametrize("partial_mention", [False, True])
def test_nested_author_hints_stay_linked_to_the_right_tweet(quote_link_matches, partial_mention):
    quote = author_tweet("300", user_id="43")
    retweet = author_tweet("200")
    retweet["legacy"]["quoted_status_id_str"] = "300"
    retweet["legacy"]["quoted_status_permalink"] = {
        "expanded": f"https://x.com/quote_author/status/{'300' if quote_link_matches else '301'}"
    }
    retweet["quoted_status_result"] = {"result": quote}
    outer = author_tweet(
        "100",
        user_id="1",
        author={
            "__typename": "User",
            "rest_id": "1",
            "core": {"screen_name": "outer", "name": "Outer"},
        },
    )
    outer["legacy"].update(
        {
            "retweeted_status_id_str": "200",
            "full_text": "RT @retweet_author: Tweet 200",
            "entities": {"user_mentions": [{"id_str": "999", "screen_name": "unrelated"}]},
        }
    )
    outer["retweeted_status_result"] = {"result": retweet}
    if partial_mention:
        outer["legacy"]["entities"]["user_mentions"] = [{"id_str": "42", "name": "Retweet Name"}]

    docs = {doc.id: doc for doc in parse_tweets({"data": {"tweet": outer}})}

    assert 100 in docs
    nested = docs[100].retweetedTweet
    assert nested is not None
    assert (nested.id, nested.rawContent, nested.user.id, nested.user.username) == (
        200,
        "Tweet 200",
        42,
        "retweet_author",
    )
    assert nested.user.displayname == ("Retweet Name" if partial_mention else "")
    quoted = nested.quotedTweet
    assert quoted is not None
    assert (quoted.id, quoted.rawContent, quoted.user.id, quoted.user.username) == (
        300,
        "Tweet 300",
        43,
        "quote_author" if quote_link_matches else "",
    )
    assert [(user.id, user.username) for user in parse_users({"data": {"tweet": outer}})] == [
        (1, "outer")
    ]


def test_nested_partial_author_keeps_handle_and_enriches_missing_name():
    partial = {
        "__typename": "User",
        "rest_id": "42",
        "core": {"screen_name": "known_child"},
    }
    child = author_tweet("200", author=partial)
    outer = author_tweet(
        "100",
        user_id="1",
        author={
            "__typename": "User",
            "rest_id": "1",
            "core": {"screen_name": "outer", "name": "Outer"},
        },
    )
    outer["legacy"]["retweeted_status_id_str"] = "200"
    outer["legacy"]["entities"] = {
        "user_mentions": [{"id_str": "42", "screen_name": "old_child", "name": "Child Name"}]
    }
    outer["retweeted_status_result"] = {"result": child}

    docs = {doc.id: doc for doc in parse_tweets({"data": {"tweet": outer}})}

    child_doc = docs[100].retweetedTweet
    assert child_doc is not None
    assert (child_doc.user.id, child_doc.user.username, child_doc.user.displayname) == (
        42,
        "known_child",
        "Child Name",
    )


@pytest.mark.parametrize("permalink", [None, {"expanded": None}])
def test_optional_quote_permalink_does_not_drop_complete_authors(permalink):
    child = author_tweet(
        "200",
        author={
            "__typename": "User",
            "rest_id": "42",
            "core": {"screen_name": "known", "name": "Known"},
        },
    )
    outer = author_tweet(
        "100",
        user_id="1",
        author={
            "__typename": "User",
            "rest_id": "1",
            "core": {"screen_name": "outer", "name": "Outer"},
        },
    )
    outer["legacy"].update({"quoted_status_id_str": "200", "quoted_status_permalink": permalink})
    outer["quoted_status_result"] = {"result": child}

    docs = {doc.id: doc for doc in parse_tweets({"data": {"tweet": outer}})}

    assert 100 in docs
    quote = docs[100].quotedTweet
    assert quote is not None
    assert (quote.id, quote.user.username) == (200, "known")


@pytest.mark.parametrize("with_mention", [False, True])
def test_reply_reference_keeps_known_identity_and_uses_linked_metadata(with_mention):
    reply = author_tweet(
        "100",
        user_id="1",
        author={
            "__typename": "User",
            "rest_id": "1",
            "core": {"screen_name": "outer", "name": "Outer"},
        },
    )
    reply["legacy"].update(
        {"in_reply_to_user_id_str": "42", "in_reply_to_screen_name": "known_reply"}
    )
    if with_mention:
        reply["legacy"]["entities"] = {
            "user_mentions": [{"id_str": "42", "screen_name": "old_reply", "name": "Reply Name"}]
        }
    raw = {
        "data": {
            "tweet": reply,
            "user": {
                "__typename": "User",
                "rest_id": "42",
                "core": {"screen_name": "known_reply"},
            },
        }
    }
    if not with_mention:
        del raw["data"]["user"]

    docs = list(parse_tweets(raw))

    assert len(docs) == 1
    reference = docs[0].inReplyToUser
    assert reference is not None
    assert (reference.id, reference.username, reference.displayname) == (
        42,
        "known_reply",
        "Reply Name" if with_mention else "",
    )


def test_real_tweet_dates_still_trigger_parse_drift(tmp_path, monkeypatch):
    monkeypatch.setattr(models_module, "PARSE_ERROR_DUMP_DIR", str(tmp_path))
    author = {
        "__typename": "User",
        "rest_id": "42",
        "core": {"screen_name": "known", "name": "Known"},
    }
    tweets = [author_tweet(str(index), author=author) for index in range(1, 12)]
    for obj in tweets[:10]:
        obj["legacy"]["created_at"] = "invalid date"

    with pytest.raises(ParseDriftError, match="10 item failures") as exc_info:
        list(parse_tweets({"data": {"tweets": tweets}}))
    assert isinstance(exc_info.value.__cause__, ValueError)


# TweetResultsByRestIds and UsersByRestIds, recorded by upstream (vladkens/twscrape#399, #369). Tweets: normal, not
# found ({}), a protected account's (TweetUnavailable) and one with limited replies (TweetWithVisibilityResults).
# Users: normal, not found, suspended and deactivated (UserUnavailable).
TWEETS_BY_IDS = [1864142818312171743, 1, 2128478898719441321, 2127787201865949275]
USERS_BY_IDS = [44196397, 49074665, 429952163, 68001309]
LOOKUPS_BY_IDS = [
    ("tweets_by_ids", "_tweets_by_ids_states", "tweetResult", TWEETS_BY_IDS, [0, 3]),
    ("users_by_ids", "_users_by_ids_states", "users", USERS_BY_IDS, [0]),
]


@pytest.mark.parametrize("method,file,key,ids,found", LOOKUPS_BY_IDS)
async def test_lookup_by_ids_keeps_request_order(method, file, key, ids, found):
    api = API()
    mock_rep(getattr(api, f"{method}_raw"), file)

    docs = await getattr(api, method)(ids)

    assert [doc.id if doc else None for doc in docs] == [
        id_ if i in found else None for i, id_ in enumerate(ids)
    ]


@pytest.mark.parametrize("method,file,key,ids,found", LOOKUPS_BY_IDS)
@pytest.mark.parametrize("broken", ["unparsable", "other_item", "missing_entry", "no_data"])
async def test_lookup_by_ids_never_reads_a_broken_answer_as_missing(
    monkeypatch, method, file, key, ids, found, broken
):
    monkeypatch.setattr(models_module, "_write_dump", lambda *args: None)
    raw = fake_rep(file).json()
    entries = raw["data"][key]
    if broken == "unparsable":
        entries[0]["result"].pop("legacy" if key == "tweetResult" else "core")
    elif broken == "other_item":
        entries[1] = deepcopy(entries[0])
    elif broken == "missing_entry":
        entries.pop()
    else:
        raw["data"] = {}
    api = API()

    async def answer(*args, **kwargs):
        return raw

    monkeypatch.setattr(api, f"{method}_raw", answer)
    with pytest.raises(models_module.ParseDriftError):
        await getattr(api, method)(ids)


def test_tweets_by_ids_keeps_a_quoted_tweet_inside_its_tweet():
    page = json.loads((Path(__file__).parent / "mocked-data" / "raw_user_tweets.json").read_text())
    entry = find_obj(page, lambda x: bool(get_or(x, "tweet_results.result.quoted_status_result")))
    assert entry is not None
    twid = int(entry["tweet_results"]["result"]["rest_id"])

    docs = models_module.parse_tweets_by_ids(
        {"data": {"tweetResult": [entry["tweet_results"]]}}, [twid]
    )

    assert docs[0] is not None and docs[0].id == twid
    assert docs[0].quotedTweet is not None and docs[0].quotedTweet.id != twid
