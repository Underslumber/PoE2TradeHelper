import asyncio
from datetime import datetime, timedelta, timezone

import httpx

import app.official_market_news as news


def forum_page(forum_kind, entries):
    category = "Patch Notes" if forum_kind == "patch_notes" else "Announcements"
    rows = []
    for thread_id, title, posted in entries:
        rows.append(
            f"""<tr><td class="thread">
              <div class="thread_title"><div class="title"><a href="/forum/view-thread/{thread_id}">{title}</a></div></div>
              <div class="postBy"><span class="post_date">, {posted}</span></div>
            </td></tr>"""
        )
    return (
        f"<html><head><title>Early Access {category} - Forum - Path of Exile</title></head>"
        f"<body><table>{''.join(rows)}</table></body></html>"
    ).encode()


PATCH_PAGE = forum_page(
    "patch_notes",
    [
        (4016665, "0.5.5h Patch Notes", "Nov 18, 2026, 2:23:33 AM"),
        (4013657, "0.5.5f Restart", "Nov 11, 2026, 2:30:00 AM"),
        (4013539, "0.5.5f Hotfix", "Nov 10, 2026, 4:13:10 AM"),
    ],
)
ANNOUNCEMENTS_PAGE = forum_page(
    "announcements",
    [
        (4011278, "Path of Exile 2 Full Release Registration - Sign Up and Unlock Exclusive Rewards", "Oct 20, 2026, 12:30:40 AM"),
        (4012000, "Path of Exile 2 Full Release - Death Recap", "Oct 19, 2026, 12:30:40 AM"),
        (4001000, "Path of Exile 2: Forbidden Rites Patch Notes and Item Filter Information", "Sep 3, 2026, 1:36:22 AM"),
        (4001001, "Path of Exile 2: 0.5.5 Event League & Duelist Deep Dive", "Aug 27, 2026, 11:04:20 PM"),
        (4001002, "Improvements to Core Item Drops", "Aug 20, 2026, 11:04:20 PM"),
    ],
)


def test_forum_parser_returns_poe2_patch_and_announcement_metadata():
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    patch_items = news._forum_items(
        PATCH_PAGE,
        forum_kind="patch_notes",
        page_url=news._FORUMS["patch_notes"],
        now=now,
    )
    announcement_items = news._forum_items(
        ANNOUNCEMENTS_PAGE,
        forum_kind="announcements",
        page_url=news._FORUMS["announcements"],
        now=now,
    )

    assert [item["title"] for _date, item in patch_items] == [
        "0.5.5h Patch Notes",
        "0.5.5f Hotfix",
    ]
    assert patch_items[0][1]["date"] == "2026-11-18"
    assert patch_items[0][1]["published_at"] == "Nov 18, 2026, 2:23:33 AM"
    assert patch_items[0][1]["source_url"] == "https://www.pathofexile.com/forum/view-thread/4016665"
    assert [item["title"] for _date, item in announcement_items] == [
        "Path of Exile 2: Forbidden Rites Patch Notes and Item Filter Information",
        "Path of Exile 2: 0.5.5 Event League & Duelist Deep Dive",
    ]
    assert all(item["poe2_only"] is True for _date, item in patch_items + announcement_items)
    assert all(item["numeric_effect"] is None for _date, item in patch_items + announcement_items)


def test_recent_official_news_uses_both_forums_and_caches_success(monkeypatch):
    calls = []

    class FakeResponse:
        def __init__(self, url, *, content=b"", json_data=None, content_type="text/html; charset=UTF-8"):
            self.url = httpx.URL(url)
            self.content = content
            self._json_data = json_data
            self.headers = {"content-type": content_type}

        def raise_for_status(self):
            return None

        def json(self):
            return self._json_data

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            calls.append(url)
            if url == news._STEAM_NEWS_URL:
                posted = int(datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp())
                return FakeResponse(
                    url,
                    content_type="application/json",
                    json_data={
                        "appnews": {
                            "appid": news._STEAM_APP_ID,
                            "newsitems": [
                                {
                                    "appid": news._STEAM_APP_ID,
                                    "feedname": "steam_community_announcements",
                                    "title": "0.5.5h Patch Notes",
                                    "url": "https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/11",
                                    "date": posted,
                                },
                                {
                                    "appid": news._STEAM_APP_ID,
                                    "feedname": "GamingOnLinux",
                                    "title": "0.5.5h Patch Notes",
                                    "url": "https://steamstore-a.akamaihd.net/news/externalpost/GamingOnLinux/12",
                                    "date": posted,
                                },
                            ],
                        }
                    },
                )
            kind = "patch_notes" if "2212" in url else "announcements"
            content = PATCH_PAGE if kind == "patch_notes" else ANNOUNCEMENTS_PAGE
            return FakeResponse(url, content=content)

    monkeypatch.setattr(news, "outbound_httpx_client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(news, "_cached_payload", None)
    monkeypatch.setattr(news, "_cached_at", None)
    monkeypatch.setattr(news, "_failure_until", None)

    first, second = asyncio.run(_call_twice())

    assert first["available"] is True
    assert set(first["sources"]) == {"patch_notes", "announcements", "steam"}
    assert first["items"][0]["title"] == "0.5.5h Patch Notes"
    assert first["items"][0]["type"] == "patch_notes"
    assert first["items"][0]["source_metadata"]["provider"] == "steam"
    assert second == first
    assert sorted(calls) == sorted([*news._FORUMS.values(), news._STEAM_NEWS_URL])


async def _call_twice():
    return await news.recent_official_news(), await news.recent_official_news()


def test_recent_official_news_returns_safe_unavailable_after_fetch_failure(monkeypatch):
    calls = []

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            calls.append(url)
            raise httpx.ConnectError("sensitive transport detail")

    monkeypatch.setattr(news, "outbound_httpx_client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(news, "_cached_payload", None)
    monkeypatch.setattr(news, "_cached_at", None)
    monkeypatch.setattr(news, "_failure_until", None)

    result, repeated = asyncio.run(_call_twice())

    assert result["available"] is False
    assert result["items"] == []
    assert result["error"] == "official_news_unavailable"
    assert "sensitive" not in repr(result)
    assert repeated["available"] is False
    assert len(calls) == len(news._FORUMS) + 1


def test_steam_feed_is_used_when_poe2_patch_forum_is_unavailable(monkeypatch):
    class FakeResponse:
        def __init__(self, url, *, content=b"", json_data=None, content_type="text/html"):
            self.url = httpx.URL(url)
            self.content = content
            self._json_data = json_data
            self.headers = {"content-type": content_type}

        def raise_for_status(self):
            return None

        def json(self):
            return self._json_data

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            if "view-forum/2212" in url:
                raise httpx.ConnectError("forum host unavailable")
            if url == news._STEAM_NEWS_URL:
                posted = int(datetime(2026, 11, 18, tzinfo=timezone.utc).timestamp())
                return FakeResponse(
                    url,
                    content_type="application/json",
                    json_data={
                        "appnews": {
                            "appid": news._STEAM_APP_ID,
                            "newsitems": [
                                {
                                    "appid": news._STEAM_APP_ID,
                                    "feedname": "steam_community_announcements",
                                    "title": "0.5.5g Patch Notes",
                                    "url": "https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/21",
                                    "date": posted,
                                }
                            ],
                        }
                    },
                )
            return FakeResponse(url, content=ANNOUNCEMENTS_PAGE)

    monkeypatch.setattr(news, "outbound_httpx_client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(news, "_cached_payload", None)
    monkeypatch.setattr(news, "_cached_at", None)
    monkeypatch.setattr(news, "_failure_until", None)

    result = asyncio.run(news.recent_official_news())

    assert result["available"] is True
    assert result["sources"]["patch_notes"]["available"] is False
    assert result["sources"]["steam"]["available"] is True
    assert any(item["title"] == "0.5.5g Patch Notes" for item in result["items"])


def test_recent_official_news_uses_recent_cache_after_refresh_failure(monkeypatch):
    cached = {
        "available": True,
        "checked_at": "2026-12-01T12:00:00+00:00",
        "sources": {},
        "items": [],
    }

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url):
            raise httpx.ConnectError("network unavailable")

    monkeypatch.setattr(news, "outbound_httpx_client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(news, "_cached_payload", cached)
    monkeypatch.setattr(news, "_cached_at", datetime.now(timezone.utc) - timedelta(minutes=20))
    monkeypatch.setattr(news, "_failure_until", None)

    result = asyncio.run(news.recent_official_news())

    assert result["available"] is True
    assert result["stale"] is True
    assert result["refresh_error"] == "official_news_refresh_failed"
