import email.utils
import json
import os
import random
import re
import string
import sys
import tempfile
import traceback
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Generator, Optional, Union

import httpx

from .logger import logger
from .utils import QT_ID_PATH, RT_ID_PATH, find_item, get_or, int_or, to_old_obj, to_old_rep, utc

PARSE_ERROR_DUMP_DIR = os.path.join(tempfile.gettempdir(), "twscrape")
PARSE_ERROR_DUMP_LIMIT = 5
PARSE_ERROR_LIMIT_PER_RESPONSE = 10


class ParseDriftError(Exception):
    pass


class ParseErrorDumpWriter:
    def __init__(self):
        self.count = 0

    def reset(self) -> None:
        self.count = 0

    def write(self, kind: str, e: Exception, x: dict, obj: dict):
        if self.count >= PARSE_ERROR_DUMP_LIMIT:
            logger.error(
                "Failed to parse response of "
                f"{kind}, dump limit reached ({PARSE_ERROR_DUMP_LIMIT}); suppressing extra dumps"
            )
            return None

        self.count += 1
        uniq = "".join(random.choice(string.ascii_lowercase) for _ in range(5))
        time = utc.now().strftime("%Y-%m-%d_%H-%M-%S")
        dumpfile = os.path.join(PARSE_ERROR_DUMP_DIR, f"twscrape_parse_error_{time}_{uniq}.txt")
        os.makedirs(os.path.dirname(dumpfile), exist_ok=True)

        with open(dumpfile, "w") as fp:
            msg = [
                f"Error parsing {kind}. Error: {type(e)}",
                traceback.format_exc(),
                json.dumps(x, default=str),
                json.dumps(obj, default=str),
            ]
            fp.write("\n\n".join(msg))

        logger.error(f"Failed to parse response of {kind}, writing dump to {dumpfile}")
        return dumpfile


PARSE_ERROR_DUMP_WRITER = ParseErrorDumpWriter()


@dataclass
class JSONTrait:
    def dict(self):
        return asdict(self)

    def json(self):
        return json.dumps(self.dict(), default=str)


@dataclass
class Coordinates(JSONTrait):
    longitude: float
    latitude: float

    @staticmethod
    def parse(tw_obj: dict):
        if tw_obj.get("coordinates"):
            coords = tw_obj["coordinates"]["coordinates"]
            return Coordinates(coords[0], coords[1])
        if tw_obj.get("geo"):
            coords = tw_obj["geo"]["coordinates"]
            return Coordinates(coords[1], coords[0])
        return None


@dataclass
class Place(JSONTrait):
    id: str
    fullName: str
    name: str
    type: str
    country: str
    countryCode: str

    @staticmethod
    def parse(obj: dict):
        return Place(
            id=obj["id"],
            fullName=obj["full_name"],
            name=obj["name"],
            type=obj["place_type"],
            country=obj["country"],
            countryCode=obj["country_code"],
        )


@dataclass
class TextLink(JSONTrait):
    url: str
    text: str | None
    tcourl: str | None

    @staticmethod
    def parse(obj: dict):
        url1 = obj.get("expanded_url", None)
        url2 = obj.get("url", None)
        text = obj.get("display_url", None)

        if not isinstance(url1, str) or not isinstance(url2, str):
            return None

        return TextLink(url=url1, text=text, tcourl=url2)


@dataclass
class UserRef(JSONTrait):
    id: int
    id_str: str
    username: str
    displayname: str
    _type: str = "snscrape.modules.twitter.UserRef"

    @staticmethod
    def parse(obj: dict):
        id_str = str(obj.get("rest_id") or obj.get("id_str") or obj["id"])
        username = obj.get("screen_name") or get_or(obj, "core.screen_name") or ""
        displayname = obj.get("name") or get_or(obj, "core.name") or ""
        return UserRef(
            id=int(id_str),
            id_str=id_str,
            username=username,
            displayname=displayname,
        )


@dataclass
class User(JSONTrait):
    id: int
    id_str: str
    url: str
    username: str
    displayname: str
    rawDescription: str
    created: datetime
    followersCount: int
    friendsCount: int
    statusesCount: int
    favouritesCount: int
    listedCount: int
    mediaCount: int
    location: str
    profileImageUrl: str
    profileBannerUrl: str | None = None
    protected: bool | None = None
    verified: bool | None = None
    blue: bool | None = None
    blueType: str | None = None
    descriptionLinks: list[TextLink] = field(default_factory=list)
    pinnedIds: list[int] = field(default_factory=list)
    _type: str = "snscrape.modules.twitter.User"

    # todo:
    # link: typing.Optional[TextLink] = None
    # label: typing.Optional["UserLabel"] = None

    @staticmethod
    def parse(obj: dict, res=None):
        legacy = obj.get("legacy") or {}
        core = obj.get("core") or {}
        profile_bio = obj.get("profile_bio") or {}
        location = obj.get("location") or {}
        privacy = obj.get("privacy") or {}
        avatar = obj.get("avatar") or {}
        verification = obj.get("verification") or {}

        id_str = str(obj.get("rest_id") or obj.get("id_str") or obj["id"])
        username = obj.get("screen_name") or core.get("screen_name") or ""
        displayname = obj.get("name") or core.get("name") or ""
        created_at = obj.get("created_at") or core.get("created_at")
        description = (
            obj.get("description")
            or legacy.get("description")
            or profile_bio.get("description", "")
        )
        entities = obj.get("entities") or legacy.get("entities") or {}
        profile_image_url = obj.get("profile_image_url_https") or avatar.get("image_url") or ""
        profile_banner_url = obj.get("profile_banner_url") or legacy.get("profile_banner_url")
        protected = obj.get("protected")
        if protected is None:
            protected = privacy.get("protected")
        verified = obj.get("verified")
        if verified is None:
            verified = verification.get("verified")
        location_name = obj.get("location")
        if isinstance(location_name, dict):
            location_name = location_name.get("location", "")
        if location_name in (None, ""):
            location_name = location.get("location", "")

        return User(
            id=int(id_str),
            id_str=id_str,
            url=f"https://x.com/{username or 'i/user/' + id_str}",
            username=username,
            displayname=displayname,
            rawDescription=description,
            created=email.utils.parsedate_to_datetime(created_at) if created_at else datetime.min,
            followersCount=obj.get("followers_count", legacy.get("followers_count", 0)),
            friendsCount=obj.get("friends_count", legacy.get("friends_count", 0)),
            statusesCount=obj.get("statuses_count", legacy.get("statuses_count", 0)),
            favouritesCount=obj.get("favourites_count", legacy.get("favourites_count", 0)),
            listedCount=obj.get("listed_count", legacy.get("listed_count", 0)),
            mediaCount=obj.get("media_count", legacy.get("media_count", 0)),
            location=location_name,
            profileImageUrl=profile_image_url,
            profileBannerUrl=profile_banner_url,
            verified=verified,
            blue=obj.get("is_blue_verified"),
            blueType=obj.get("verified_type"),
            protected=protected,
            descriptionLinks=_parse_links(
                {"entities": entities}, ["entities.description.urls", "entities.url.urls"]
            ),
            pinnedIds=[
                int(x)
                for x in obj.get("pinned_tweet_ids_str", legacy.get("pinned_tweet_ids_str", []))
            ],
        )


@dataclass
class Tweet(JSONTrait):
    id: int
    id_str: str
    url: str
    date: datetime
    user: User
    lang: str
    rawContent: str
    replyCount: int
    retweetCount: int
    likeCount: int
    quoteCount: int
    bookmarkedCount: int
    conversationId: int
    conversationIdStr: str
    hashtags: list[str]
    cashtags: list[str]
    mentionedUsers: list[UserRef]
    links: list[TextLink]
    media: "Media"
    viewCount: int | None = None
    retweetedTweet: Optional["Tweet"] = None
    quotedTweet: Optional["Tweet"] = None
    place: Optional[Place] = None
    coordinates: Optional[Coordinates] = None
    inReplyToTweetId: int | None = None
    inReplyToTweetIdStr: str | None = None
    inReplyToUser: UserRef | None = None
    source: str | None = None
    sourceUrl: str | None = None
    sourceLabel: str | None = None
    card: Union[None, "SummaryCard", "PollCard", "BroadcastCard", "AudiospaceCard"] = None
    possibly_sensitive: bool | None = None
    _type: str = "snscrape.modules.twitter.Tweet"

    # todo:
    # renderedContent: str
    # vibe: Optional["Vibe"] = None

    @staticmethod
    def parse(obj: dict, res: dict, author: dict | None = None):
        tw_usr = User.parse(_get_tweet_user_obj(obj, res, author))

        rt_obj = get_or(res, f"tweets.{_first(obj, RT_ID_PATH)}")
        qt_obj = get_or(res, f"tweets.{_first(obj, QT_ID_PATH)}")

        url = f"https://x.com/{tw_usr.username or 'i'}/status/{obj['id_str']}"
        doc = Tweet(
            id=int(obj["id_str"]),
            id_str=obj["id_str"],
            url=url,
            date=email.utils.parsedate_to_datetime(obj["created_at"]),
            user=tw_usr,
            lang=obj["lang"],
            rawContent=get_or(obj, "note_tweet.note_tweet_results.result.text", obj["full_text"]),
            replyCount=obj["reply_count"],
            retweetCount=obj["retweet_count"],
            likeCount=obj["favorite_count"],
            quoteCount=obj["quote_count"],
            bookmarkedCount=get_or(obj, "bookmark_count", 0),
            conversationId=int(obj["conversation_id_str"]),
            conversationIdStr=obj["conversation_id_str"],
            hashtags=[x["text"] for x in get_or(obj, "entities.hashtags", [])],
            cashtags=[x["text"] for x in get_or(obj, "entities.symbols", [])],
            mentionedUsers=[UserRef.parse(x) for x in get_or(obj, "entities.user_mentions", [])],
            links=_parse_links(
                obj, ["entities.urls", "note_tweet.note_tweet_results.result.entity_set.urls"]
            ),
            viewCount=_get_views(obj, rt_obj or {}),
            retweetedTweet=Tweet.parse(rt_obj, res, _referenced_author(obj, rt_obj))
            if rt_obj
            else None,
            quotedTweet=Tweet.parse(qt_obj, res, _referenced_author(obj, qt_obj))
            if qt_obj
            else None,
            place=Place.parse(obj["place"]) if obj.get("place") else None,
            coordinates=Coordinates.parse(obj),
            inReplyToTweetId=int_or(obj, "in_reply_to_status_id_str"),
            inReplyToTweetIdStr=get_or(obj, "in_reply_to_status_id_str"),
            inReplyToUser=_get_reply_user(obj, res),
            source=obj.get("source", None),
            sourceUrl=_get_source_url(obj),
            sourceLabel=_get_source_label(obj),
            media=Media.parse(obj),
            card=_parse_card(obj, url),
            possibly_sensitive=obj.get("possibly_sensitive", None),
        )

        # issue #42 – restore full rt text
        rt = doc.retweetedTweet
        if rt is not None and rt.user is not None and doc.rawContent.endswith("…"):
            rt_msg = f"RT @{rt.user.username}: {rt.rawContent}"
            if doc.rawContent != rt_msg:
                doc.rawContent = rt_msg

        return doc


@dataclass
class MediaPhoto(JSONTrait):
    url: str

    @staticmethod
    def parse(obj: dict):
        return MediaPhoto(url=obj["media_url_https"])


@dataclass
class MediaVideo(JSONTrait):
    thumbnailUrl: str
    variants: list["MediaVideoVariant"]
    duration: int
    views: int | None = None

    @staticmethod
    def parse(obj: dict):
        return MediaVideo(
            thumbnailUrl=obj["media_url_https"],
            variants=[
                MediaVideoVariant.parse(x) for x in obj["video_info"]["variants"] if "bitrate" in x
            ],
            duration=obj["video_info"]["duration_millis"],
            views=int_or(obj, "mediaStats.viewCount"),
        )


@dataclass
class MediaAnimated(JSONTrait):
    thumbnailUrl: str
    videoUrl: str

    @staticmethod
    def parse(obj: dict):
        try:
            return MediaAnimated(
                thumbnailUrl=obj["media_url_https"],
                videoUrl=obj["video_info"]["variants"][0]["url"],
            )
        except KeyError:
            return None


@dataclass
class MediaVideoVariant(JSONTrait):
    contentType: str
    bitrate: int
    url: str

    @staticmethod
    def parse(obj: dict):
        return MediaVideoVariant(
            contentType=obj["content_type"],
            bitrate=obj["bitrate"],
            url=obj["url"],
        )


@dataclass
class Media(JSONTrait):
    photos: list[MediaPhoto] = field(default_factory=list)
    videos: list[MediaVideo] = field(default_factory=list)
    animated: list[MediaAnimated] = field(default_factory=list)

    @staticmethod
    def parse(obj: dict):
        photos: list[MediaPhoto] = []
        videos: list[MediaVideo] = []
        animated: list[MediaAnimated] = []

        for x in get_or(obj, "extended_entities.media", []):
            if x["type"] == "video":
                if video := MediaVideo.parse(x):
                    videos.append(video)
                continue

            if x["type"] == "photo":
                if photo := MediaPhoto.parse(x):
                    photos.append(photo)
                continue

            if x["type"] == "animated_gif":
                if animated_gif := MediaAnimated.parse(x):
                    animated.append(animated_gif)
                continue

            logger.warning(f"Unknown media type: {x['type']}: {json.dumps(x)}")

        return Media(photos=photos, videos=videos, animated=animated)


@dataclass
class Card(JSONTrait):
    pass


@dataclass
class SummaryCard(Card):
    title: str
    description: str
    vanityUrl: str
    url: str
    photo: MediaPhoto | None = None
    video: MediaVideo | None = None
    _type: str = "summary"


@dataclass
class PollOption(JSONTrait):
    label: str
    votesCount: int


@dataclass
class PollCard(Card):
    options: list[PollOption]
    finished: bool
    _type: str = "poll"


@dataclass
class BroadcastCard(Card):
    title: str
    url: str
    photo: MediaPhoto | None = None
    _type: str = "broadcast"


@dataclass
class AudiospaceCard(Card):
    url: str
    _type: str = "audiospace"


@dataclass
class RequestParam(JSONTrait):
    key: str
    value: str


@dataclass
class TrendUrl(JSONTrait):
    url: str
    urlType: str
    urlEndpointOptions: list[RequestParam]

    @staticmethod
    def parse(obj: dict):
        request_params = obj.get("urtEndpointOptions", {}).get("requestParams", [])
        return TrendUrl(
            url=obj["url"],
            urlType=obj["urlType"],
            urlEndpointOptions=[
                RequestParam(key=x["key"], value=x["value"]) for x in request_params
            ],
        )


@dataclass
class TrendMetadata(JSONTrait):
    domain_context: str
    meta_description: str
    url: TrendUrl

    @staticmethod
    def parse(obj: dict):
        return TrendMetadata(
            domain_context=obj.get("domain_context", ""),
            meta_description=obj.get("meta_description", ""),
            url=TrendUrl.parse(obj["url"]),
        )


@dataclass
class GroupedTrend(JSONTrait):
    name: str
    url: TrendUrl

    @staticmethod
    def parse(obj: dict):
        return GroupedTrend(name=obj["name"], url=TrendUrl.parse(obj["url"]))


@dataclass
class Trend(JSONTrait):
    id: Optional[str]
    rank: Optional[str | int]
    name: str
    trend_url: TrendUrl
    trend_metadata: TrendMetadata
    grouped_trends: list[GroupedTrend] = field(default_factory=list)
    _type: str = "timelinetrend"

    @staticmethod
    def parse(obj: dict, res=None):
        grouped_trends = [GroupedTrend.parse(x) for x in obj.get("grouped_trends", [])]
        return Trend(
            id=f"trend-{obj['name']}",
            name=obj["name"],
            rank=int(obj["rank"]) if "rank" in obj else None,
            trend_url=TrendUrl.parse(obj["trend_url"]),
            trend_metadata=TrendMetadata.parse(obj["trend_metadata"]),
            grouped_trends=grouped_trends,
        )


def _parse_card_get_bool(values: list[dict], key: str):
    for x in values:
        if x["key"] == key:
            return x["value"]["boolean_value"]
    return False


def _parse_card_get_str(values: list[dict], key: str, defaultVal=None) -> str | None:
    for x in values:
        if x["key"] == key:
            return x["value"]["string_value"]
    return defaultVal


def _parse_card_extract_str(values: list[dict], key: str):
    pretenders = [x["value"]["string_value"] for x in values if x["key"] == key]
    new_values = [x for x in values if x["key"] != key]
    return pretenders[0] if pretenders else "", new_values


def _parse_card_extract_title(values: list[dict]):
    new_values, pretenders = [], []
    # title is trimmed to 70 chars, so try to find the longest text in alt_text
    for x in values:
        k = x["key"]
        if k == "title" or k.endswith("_alt_text"):
            pretenders.append(x["value"]["string_value"])
        else:
            new_values.append(x)

    pretenders = sorted(pretenders, key=lambda x: len(x), reverse=True)
    return pretenders[0] if pretenders else "", new_values


def _parse_card_extract_largest_photo(values: list[dict]):
    photos = [x for x in values if x["value"]["type"] == "IMAGE"]
    photos = sorted(photos, key=lambda x: x["value"]["image_value"]["height"], reverse=True)
    values = [x for x in values if x["value"]["type"] != "IMAGE"]
    if photos:
        return MediaPhoto(url=photos[0]["value"]["image_value"]["url"]), values
    else:
        return None, values


def _parse_card_prepare_values(obj: dict):
    values = get_or(obj, "card.legacy.binding_values", [])
    # values = sorted(values, key=lambda x: x["key"])
    # values = [x for x in values if x["key"] not in {"domain", "creator", "site"}]
    values = [x for x in values if x["value"]["type"] != "IMAGE_COLOR"]
    return values


def _is_poll_card_name(name: str) -> bool:
    return re.fullmatch(r"(?:\d+:)?poll(?:\d+choice_text_only|_choice_images)", name) is not None


def _parse_card(obj: dict, url: str):
    name = get_or(obj, "card.legacy.name", None)
    if not name:
        return None

    if name in {"summary", "summary_large_image", "player"}:
        val = _parse_card_prepare_values(obj)
        title, val = _parse_card_extract_title(val)
        description, val = _parse_card_extract_str(val, "description")
        vanity_url, val = _parse_card_extract_str(val, "vanity_url")
        url, val = _parse_card_extract_str(val, "card_url")
        photo, val = _parse_card_extract_largest_photo(val)

        return SummaryCard(
            title=title,
            description=description,
            vanityUrl=vanity_url,
            url=url,
            photo=photo,
        )

    if name == "unified_card":
        val = _parse_card_prepare_values(obj)
        val = [x for x in val if x["key"] == "unified_card"][0]["value"]["string_value"]
        val = json.loads(val)

        co = get_or(val, "component_objects", {})
        do = get_or(val, "destination_objects", {})
        me = list(get_or(val, "media_entities", {}).values())
        if len(me) > 1:
            logger.debug(f"[Card] Multiple media entities: {json.dumps(me, indent=2)}")

        me = me[0] if me else {}

        title = get_or(co, "details_1.data.title.content", "")
        description = get_or(co, "details_1.data.subtitle.content", "")
        vanity_url = get_or(do, "browser_with_docked_media_1.data.url_data.vanity", "")
        url = get_or(do, "browser_with_docked_media_1.data.url_data.url", "")
        video = MediaVideo.parse(me) if me and me["type"] == "video" else None
        photo = MediaPhoto.parse(me) if me and me["type"] == "photo" else None

        return SummaryCard(
            title=title,
            description=description,
            vanityUrl=vanity_url,
            url=url,
            photo=photo,
            video=video,
        )

    if _is_poll_card_name(name):
        val = _parse_card_prepare_values(obj)

        options = []
        for x in range(20):
            label = _parse_card_get_str(val, f"choice{x + 1}_label")
            votes = _parse_card_get_str(val, f"choice{x + 1}_count")
            if label is None or votes is None:
                break

            options.append(PollOption(label=label, votesCount=int(votes)))

        finished = _parse_card_get_bool(val, "counts_are_final")
        # duration_minutes = int(_parse_card_get_str(val, "duration_minutes") or "0")
        # end_datetime_utc = _parse_card_get_str(val, "end_datetime_utc")
        # print(json.dumps(val, indent=2))
        return PollCard(options=options, finished=finished)

    if name == "745291183405076480:broadcast":
        val = _parse_card_prepare_values(obj)
        card_url = _parse_card_get_str(val, "broadcast_url")
        card_title = _parse_card_get_str(val, "broadcast_title")
        photo, _ = _parse_card_extract_largest_photo(val)
        if card_url is None or card_title is None:
            return None

        return BroadcastCard(title=card_title, url=card_url, photo=photo)

    if name == "3691233323:audiospace":
        # no more data in this object, possible extra api call needed to get card info
        val = _parse_card_prepare_values(obj)
        card_url = _parse_card_get_str(val, "card_url")
        if card_url is None:
            return None

        # print(json.dumps(val, indent=2))
        return AudiospaceCard(url=card_url)

    logger.warning(f"Unknown card type '{name}' on {url}")
    if "PYTEST_CURRENT_TEST" in os.environ:  # help debugging tests
        print(f"Unknown card type '{name}' on {url}", file=sys.stderr)
        # print(json.dumps(obj["card"]["legacy"], indent=2))
    return None


# internal helpers


def _get_reply_user(tw_obj: dict, res: dict):
    user_id = tw_obj.get("in_reply_to_user_id_str", None)
    if user_id is None:
        return None

    user = dict(res["users"].get(user_id, {}))
    mentions = get_or(tw_obj, "entities.user_mentions", [])
    mention = find_item(mentions, lambda x: x.get("id_str") == user_id)
    if mention:
        user = {**mention, **user}
        for key in ("screen_name", "name"):
            user[key] = user.get(key) or mention.get(key, "")

    if not user.get("screen_name") and tw_obj.get("in_reply_to_screen_name"):
        user = {**user, "id_str": user_id, "screen_name": tw_obj["in_reply_to_screen_name"]}

    if user:
        return UserRef.parse(user)

    return None


def _get_tweet_user_obj(tw_obj: dict, res: dict, fallback: dict | None = None) -> dict:
    user_id = tw_obj.get("user_id_str", None)
    user = res.get("users", {}).get(user_id)
    if user is None:
        for path in ("core.user_results.result", "author_results.result"):
            candidate = get_or(tw_obj, path)
            if not isinstance(candidate, dict) or candidate.get("__typename") == "UserUnavailable":
                continue
            candidate_id = (
                candidate.get("rest_id")
                or candidate.get("id_str")
                or candidate.get("id")
                or user_id
            )
            if candidate_id is None or (user_id is not None and str(candidate_id) != str(user_id)):
                continue
            user = to_old_obj({**candidate, "__typename": "User", "rest_id": candidate_id})
            break

    if user is None and user_id is not None:
        user = {"id_str": user_id}
    if user is None:
        raise KeyError(f"user {user_id} not found in response payload")

    if fallback is not None and str(fallback.get("id_str")) == str(user.get("id_str")):
        user = dict(user)
        for key in ("screen_name", "name"):
            if not user.get(key) and fallback.get(key):
                user[key] = fallback[key]
    return user


def _referenced_author(parent: dict, nested: dict) -> dict | None:
    user_id = nested.get("user_id_str")
    if user_id is None:
        return None

    mention = find_item(
        get_or(parent, "entities.user_mentions", []), lambda x: x.get("id_str") == user_id
    )
    author = {**(mention or {}), "id_str": user_id}

    if not author.get("screen_name") and _first(parent, RT_ID_PATH) == nested.get("id_str"):
        match = re.match(r"RT @(\w+): ", parent.get("full_text", ""))
        if match:
            author["screen_name"] = match.group(1)

    if not author.get("screen_name"):
        permalink = parent.get("quoted_status_permalink")
        link = permalink.get("expanded") if isinstance(permalink, dict) else None
        match = (
            re.fullmatch(r"https?://(?:twitter|x)\.com/(\w+)/status/(\d+)(?:[?#].*)?", link)
            if isinstance(link, str)
            else None
        )
        if match and match.group(2) == nested.get("id_str"):
            author["screen_name"] = match.group(1)
    return author


def _get_source_url(tw_obj: dict):
    source = tw_obj.get("source", None)
    if source and (match := re.search(r'href=[\'"]?([^\'" >]+)', source)):
        return str(match.group(1))
    return None


def _get_source_label(tw_obj: dict):
    source = tw_obj.get("source", None)
    if source and (match := re.search(r">([^<]*)<", source)):
        return str(match.group(1))
    return None


def _parse_links(obj: dict, paths: list[str]):
    links = []
    for x in paths:
        links.extend(get_or(obj, x, []))

    links = [TextLink.parse(x) for x in links]
    links = [x for x in links if x is not None]

    return links


def _first(obj: dict, paths: list[str]):
    for x in paths:
        cid = get_or(obj, x, None)
        if cid is not None:
            return cid
    return None


def _get_views(obj: dict, rt_obj: dict):
    for x in [obj, rt_obj]:
        for y in ["ext_views.count", "views.count"]:
            k = int_or(x, y)
            if k is not None:
                return k
    return None


def _write_dump(kind: str, e: Exception, x: dict, obj: dict):
    return PARSE_ERROR_DUMP_WRITER.write(kind, e, x, obj)


def _parse_items(rep: httpx.Response | dict, kind: str, limit: int = -1):
    if kind == "user":
        Cls, key = User, "users"
    elif kind == "tweet":
        Cls, key = Tweet, "tweets"
    elif kind == "trends":
        Cls, key = Trend, "trends"
    else:
        raise ValueError(f"Invalid kind: {kind}")

    # check for dict, because httpx.Response can be mocked in tests with different type
    res = rep if isinstance(rep, dict) else rep.json()
    obj = to_old_rep(res)
    embedded_ids: set[str] = obj.get("embedded_ids", set())
    timeline_tweet_ids: set[str] = obj.get("timeline_tweet_ids", set())

    ids = set()
    parse_failures = 0
    for x in obj[key].values():
        if (
            kind == "tweet"
            and x.get("id_str") in embedded_ids
            and x.get("id_str") not in timeline_tweet_ids
        ):
            continue
        if limit != -1 and len(ids) >= limit:
            # todo: move somewhere in configuration like force_limit
            # https://github.com/vladkens/twscrape/issues/26#issuecomment-1656875132
            # break
            pass

        try:
            tmp = Cls.parse(x, obj)
            if tmp.id not in ids:
                ids.add(tmp.id)
                yield tmp
        except Exception as e:
            parse_failures += 1
            _write_dump(kind, e, x, obj)
            if parse_failures >= PARSE_ERROR_LIMIT_PER_RESPONSE:
                raise ParseDriftError(
                    f"Aborting {kind} parsing after {parse_failures} item failures "
                    "to avoid returning partial data"
                ) from e
            continue


# public helpers


def parse_tweet(rep: httpx.Response, twid: int) -> Tweet | None:
    try:
        docs = list(parse_tweets(rep))
        for x in docs:
            if x.id == twid:
                return x
        return None
    except Exception as e:
        logger.error(f"Failed to parse tweet {twid} - {type(e)}:\n{traceback.format_exc()}")
        return None


def parse_user(rep: httpx.Response) -> User | None:
    try:
        docs = list(parse_users(rep))
        if len(docs) == 1:
            return docs[0]
        return None
    except Exception as e:
        logger.error(f"Failed to parse user - {type(e)}:\n{traceback.format_exc()}")
        return None


def _parse_by_ids(rep: httpx.Response | dict, path: str, ids: list[int], parse, sent: set[str]):
    # Both lookups answer one entry per requested ID, in request order: {} when X has nothing, an "...Unavailable"
    # result when it does not show it. A sent item that can't be parsed, or another item in its place, must not read
    # as "X has nothing".
    res = rep if isinstance(rep, dict) else rep.json()
    entries = get_or(res, path, None) or []
    if len(entries) != len(ids):
        raise ParseDriftError(f"X answered {len(entries)} entries for {len(ids)} IDs")

    docs = []
    for id_, entry in zip(ids, entries):
        doc = next((x for x in parse(id_, entry) if x.id == int(id_)), None)
        if doc is None and get_or(entry or {}, "result.__typename", None) in sent:
            raise ParseDriftError(f"Failed to parse the entry of ID {id_}")
        docs.append(doc)
    return docs


def parse_tweets_by_ids(rep: httpx.Response | dict, twids: list[int]) -> list[Tweet | None]:
    def parse(twid: int, entry: dict):
        # shaped as a timeline entry, so that a quoted or retweeted tweet stays part of its tweet
        return parse_tweets({"entryId": f"tweet-{twid}", "tweet_results": entry})

    kinds = {"Tweet", "TweetWithVisibilityResults"}
    return _parse_by_ids(rep, "data.tweetResult", twids, parse, kinds)


def parse_users_by_ids(rep: httpx.Response | dict, uids: list[int]) -> list[User | None]:
    def parse(_: int, entry: dict):
        return parse_users({"data": {"user": entry}})

    return _parse_by_ids(rep, "data.users", uids, parse, {"User"})


def parse_trend(rep: httpx.Response) -> Trend | None:
    try:
        docs = list(parse_trends(rep))
        if len(docs) == 1:
            return docs[0]
        return None
    except Exception as e:
        logger.error(f"Failed to parse trend - {type(e)}:\n{traceback.format_exc()}")
        return None


def parse_tweets(rep: httpx.Response | dict, limit: int = -1) -> Generator[Tweet, None, None]:
    return _parse_items(rep, "tweet", limit)  # type: ignore


def parse_users(rep: httpx.Response | dict, limit: int = -1) -> Generator[User, None, None]:
    return _parse_items(rep, "user", limit)  # type: ignore


def parse_trends(rep: httpx.Response | dict, limit: int = -1) -> Generator[Trend, None, None]:
    return _parse_items(rep, kind="trends", limit=limit)  # type: ignore
