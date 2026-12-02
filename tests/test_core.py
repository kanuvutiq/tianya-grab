#!/usr/bin/env python3
"""Unit tests for tianyacore.py (no network needed)."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import tianyacore
import warcutil
from warcutil import WarcWriter

# Trimmed but structurally real JSON, matching what tianya.net's own API
# actually returns -- see tianyacore.py's module docstring for where this
# was confirmed live.
FAKE_POST_PAGE_1 = json.dumps({
    "status": "success",
    "post": {"title": "Test Thread", "author": "testauthor",
             "postTime": "2026-01-01 00:00:00", "clickCount": 12345,
             "content": "This is the original post content."},
    "replies": {"data": [
        {"pid": 1, "replyId": 1001, "author": "replyguy",
         "content": "First reply.", "postTime": "2026-01-01 00:01:00",
         "quotePid": None, "deleted": False},
    ], "pagination": {"totalCount": 2, "totalPages": 2, "currentPage": 1,
                      "pageSize": 1}},
})

FAKE_POST_PAGE_2 = json.dumps({
    "status": "success",
    "post": {"title": "Test Thread", "author": "testauthor",
             "postTime": "2026-01-01 00:00:00", "clickCount": 12345,
             "content": "This is the original post content."},
    "replies": {"data": [
        {"pid": 2, "replyId": 1002, "author": "anotherguy",
         "content": "Second reply.", "postTime": "2026-01-01 00:02:00",
         "quotePid": None, "deleted": False},
    ], "pagination": {"totalCount": 2, "totalPages": 2, "currentPage": 2,
                      "pageSize": 1}},
})

FAKE_NOT_FOUND = json.dumps({"status": "not_found", "message": "帖子不存在或已被删除"})

FAKE_BOARD_LISTING = json.dumps({
    "status": "success", "boardId": "1100", "boardName": "天涯荟萃",
    "boardAlias": "legend",
    "posts": [{"id": 111, "title": "A", "author": "x", "boardId": 1100,
              "boardName": "天涯荟萃", "boardAlias": "legend"}],
    "pagination": {"totalCount": 1, "pageSize": 25, "currentPage": 1,
                  "totalPages": 1},
})

FAKE_EMPTY_BOARD_LISTING = json.dumps({
    "status": "success", "boardId": "1101", "boardName": "天涯杂谈",
    "boardAlias": "free", "posts": [],
    "pagination": {"totalCount": 0, "pageSize": 25, "currentPage": 1,
                  "totalPages": 1},
})

FAKE_INDEX_MAIN = json.dumps({
    "status": "success",
    "data": {
        "mostVisited": [{"id": 111, "title": "A", "author": "x",
                        "boardId": 1100, "boardName": "天涯荟萃",
                        "boardAlias": "legend"}],
        "annualHot": [], "recentReply": [], "readingHot": [], "newPublish": [],
        "boardRank": [{"boardId": 1101, "name": "娱乐八卦", "trend": "—",
                      "type": "stable"}],
    },
})


def _fake_response(status, body, extra_headers=None):
    if isinstance(body, str):
        body = body.encode("utf-8")
    hdrs = {"__raw_head__": b"HTTP/1.1 %d X\r\n\r\n" % status,
           "__request_line__": "GET / HTTP/1.1",
           "__request_headers__": [("Host", "www.tianya.net")],
           "__ip__": "127.0.0.1"}
    if extra_headers:
        hdrs.update(extra_headers)
    return status, body, hdrs


def test_archive_thread_success_paginates_replies():
    calls = []

    def fake_http_get(url, **kw):
        calls.append(url)
        if "page=1" in url:
            return _fake_response(200, FAKE_POST_PAGE_1)
        if "page=2" in url:
            return _fake_response(200, FAKE_POST_PAGE_2)
        raise AssertionError("unexpected request: %s" % url)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    try:
        rec = tianyacore.archive_thread(999, warc=None, delay=0,
                                        log=lambda *_: None, per_page=1)
    finally:
        tianyacore.http_get = real
    assert rec["status"] == "archived"
    assert rec["title"] == "Test Thread"
    assert rec["author"] == "testauthor"
    assert rec["click_count"] == 12345
    assert rec["pages_fetched"] == 2
    assert len(rec["replies"]) == 2
    assert rec["replies"][0]["content"] == "First reply."
    assert rec["replies"][1]["content"] == "Second reply."
    print("test_core: archive_thread fetches the OP and paginates through "
          "every reply page, assembling the full reply list")


def test_archive_thread_not_found():
    def fake_http_get(url, **kw):
        return _fake_response(404, FAKE_NOT_FOUND)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    try:
        rec = tianyacore.archive_thread(1, warc=None, log=lambda *_: None)
    finally:
        tianyacore.http_get = real
    assert rec["status"] == "not_found"
    print("test_core: archive_thread recognizes a real HTTP 404 as "
          "not_found")


def test_extract_outlinks():
    outlinks = tianyacore.extract_outlinks([
        "check this out https://example.com/cool-thing",
        "nothing here", None,
        "my own site https://www.tianya.net/bbs/content-1.html shouldn't count",
        "duplicate https://example.com/cool-thing again",
    ])
    assert outlinks == ["https://example.com/cool-thing"]
    print("test_core: extract_outlinks keeps real external links, drops "
          "tianya.net links, and dedupes")


def test_extract_outlinks_survives_an_unparseable_url_shaped_string():
    """A real, confirmed live crash found on this warrior family's
    newsmth-grab sibling: urlsplit() can raise ValueError ('Invalid IPv6
    URL') on some URL-shaped substring instead of just finding no
    hostname. One bad match must not swallow the good match right after
    it either."""
    outlinks = tianyacore.extract_outlinks([
        "bad http://example.com·[FROM: 1.2.3.4] but good "
        "https://real.example/x",
    ])
    assert outlinks == ["https://real.example/x"]
    print("test_core: extract_outlinks skips an unparseable URL-shaped "
          "string instead of crashing, and still finds the good link "
          "after it")


def test_archive_thread_collects_and_writes_outlinks():
    def fake_http_get(url, **kw):
        if "page=1" in url:
            return _fake_response(200, json.dumps({
                "status": "success",
                "post": {"title": "Test Thread", "author": "testauthor",
                        "postTime": "2026-01-01 00:00:00", "clickCount": 1,
                        "content": "OP mentions https://example.com/real-outlink"},
                "replies": {"data": [], "pagination": {
                    "totalCount": 0, "totalPages": 1, "currentPage": 1,
                    "pageSize": 1}},
            }))
        raise AssertionError("unexpected request: %s" % url)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    tmp = tempfile.mkdtemp()
    try:
        rec = tianyacore.archive_thread(999, out_dir=tmp, warc=None, delay=0,
                                        log=lambda *_: None, per_page=1)
    finally:
        tianyacore.http_get = real
    assert rec["outlinks"] == ["https://example.com/real-outlink"]
    sidecar = os.path.join(tmp, "thread_999.outlinks.txt")
    assert open(sidecar).read() == "https://example.com/real-outlink\n"
    print("test_core: archive_thread collects outlinks from the OP and "
          "reply content, writing a sidecar file when any are found")


def test_archive_board_success():
    def fake_http_get(url, **kw):
        return _fake_response(200, FAKE_BOARD_LISTING)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    try:
        rec = tianyacore.archive_board(1100, warc=None, log=lambda *_: None)
    finally:
        tianyacore.http_get = real
    assert rec["status"] == "archived"
    assert rec["board_name"] == "天涯荟萃"
    assert rec["thread_ids"] == [111]
    print("test_core: archive_board reads a populated board listing "
          "correctly")


def test_archive_board_currently_empty_is_not_an_error():
    """Confirmed live: every real board this project knows about returns
    this exact empty shape today -- a real site-restoration-stage fact,
    not a bug in this project's own request."""
    def fake_http_get(url, **kw):
        return _fake_response(200, FAKE_EMPTY_BOARD_LISTING)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    try:
        rec = tianyacore.archive_board(1101, warc=None, log=lambda *_: None)
    finally:
        tianyacore.http_get = real
    assert rec["status"] == "archived"
    assert rec["thread_ids"] == []
    print("test_core: archive_board treats a well-formed empty listing as "
          "a successful (if currently uninformative) archive, not a "
          "failure")


def test_fetch_index_main():
    def fake_http_get(url, **kw):
        return _fake_response(200, FAKE_INDEX_MAIN)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    try:
        data = tianyacore.fetch_index_main(warc=None, log=lambda *_: None)
    finally:
        tianyacore.http_get = real
    assert len(data["mostVisited"]) == 1
    assert data["mostVisited"][0]["id"] == 111
    print("test_core: fetch_index_main reads the homepage's curated "
          "highlight lists")


def test_warc_output_shape():
    tmp = tempfile.mkdtemp()
    warc_path = os.path.join(tmp, "test.warc.gz")
    warc = WarcWriter(warc_path, compress="gzip")

    def fake_http_get(url, **kw):
        if "page=1" in url:
            return _fake_response(200, FAKE_POST_PAGE_1)
        if "page=2" in url:
            return _fake_response(200, FAKE_POST_PAGE_2)
        raise AssertionError("unexpected request: %s" % url)

    real = tianyacore.http_get
    tianyacore.http_get = fake_http_get
    try:
        tianyacore.archive_thread(999, warc=warc, delay=0,
                                  log=lambda *_: None, per_page=1)
    finally:
        tianyacore.http_get = real
        warc.close()

    import re as _re
    records = list(warcutil.read_records(warc_path))
    types = [_re.search(r"WARC-Type:\s*(\S+)", r[0]).group(1)
            for r in records]
    assert types == (["warcinfo"] + ["response", "request"] * 2), types
    print("test_core: archive_thread's real HTTP transactions (each reply "
          "page) are written as proper WARC response/request pairs")


def main():
    test_archive_thread_success_paginates_replies()
    test_archive_thread_not_found()
    test_extract_outlinks()
    test_extract_outlinks_survives_an_unparseable_url_shaped_string()
    test_archive_thread_collects_and_writes_outlinks()
    test_archive_board_success()
    test_archive_board_currently_empty_is_not_an_error()
    test_fetch_index_main()
    test_warc_output_shape()
    print("test_core: all assertions passed")


if __name__ == "__main__":
    main()
