"""tianyacore.py - archives one tianya.net thread (post + all paginated
replies) via the site's real, public JSON API.

天涯社区 (Tianya Club), one of the most historically significant Chinese
BBS forums (est. 1999, ~127 million registered users at its peak, host to
famous serialized works like 《明朝那些事儿》), shut down entirely on
2023-04-01 due to funding collapse. It returned on 2026-06-01 under a new
operator (via a legal arbitration settlement over the historical data)
at a new domain, tianya.net, explicitly described by its own new owners
as "分步骤逐步恢复" (gradual, step-by-step restoration) -- still in an
early, actively-rebuilding state as of this writing (the site's own
login-wall-bypass page is titled "天涯虚拟社区（恢复元气中）", literally
"Tianya Virtual Community (Recovering Vitality)"). ArchiveTeam's own wiki
mentions a prior "Qualified Success" archiving attempt (2022), but that
claim is NOT independently corroborated: the "Archive Location" field for
it is blank (unlike comparable entries, which at least name a locked
collection), the linked `ArchiveTeam/tianya-grab` GitHub repo is
completely empty (0 bytes, never populated, as of this writing), and the
Internet Archive's own catalog search for "tianya" returns no matching
web-archive collection. A separate, earlier claim (a 2018 ArchiveBot job)
predates the site's 2023 collapse by five years and is cited only via a
🔒-locked internal job link, not independently verifiable. This project
assumes nothing was actually preserved and starts from scratch.

Traced live, not guessed. The public-facing www.tianya.net/ root path
AND every other path (`/bbs`, `/search`, `/post`, etc.) serve the exact
same Vue.js single-page-app shell (confirmed live: identical response
bytes for several different paths) -- real content is loaded client-side
via a JSON API, not server-rendered HTML. Everything below was found by
reading the site's own (unminified-variable-but-otherwise-plain)
JavaScript bundles directly, then confirmed against the live API:

  GET /api/index_main                     the homepage's own curated
                                           highlight lists: mostVisited,
                                           annualHot, recentReply,
                                           readingHot, newPublish (each a
                                           handful of {id, title, author,
                                           boardId, boardName, boardAlias}
                                           entries) and boardRank (board
                                           metadata, not threads).
  GET /api/bbs_list?boardId=<id>&tab=<t>&page=<n>
                                           a board's thread listing --
                                           confirmed live to return a
                                           well-formed, zero-error empty
                                           result (`"posts":[]`,
                                           `"totalCount":0`) for every one
                                           of the 14 real board ids this
                                           project could find (see
                                           BOARD_IDS below), across every
                                           board checked -- board-level
                                           browsing is simply not
                                           populated yet in this
                                           restoration, not a bug in this
                                           project's own request shape.
  GET /api/bbs_post?postId=<id>&page=<n>&perPage=50
                                           one thread's title, author,
                                           post time, click count, full
                                           OP content, and paginated
                                           replies (author, content, post
                                           time per reply). A nonexistent
                                           id returns a real HTTP 404 with
                                           a legible `{"status":
                                           "not_found", "message": "..."}`
                                           body -- no "always 200"
                                           anti-pattern to work around.

No search endpoint exists (confirmed: zero working guesses against
plausible names, and a direct read of both JS bundles' own `fetch(...)`
call sites found exactly three distinct endpoints total, listed above --
nothing resembling search). The thread-id space is sparse, not a
sequential range worth sweeping (confirmed: evenly-spaced random/adjacent
id guesses across 1 to 10,000,000 all returned real, clean 404s) --
consistent with this being a curated, partial, in-progress data migration
rather than the complete original corpus. `tianya-items`' own README
states the resulting small, early-stage corpus size honestly rather than
implying completeness.

All responses are plain JSON (`Content-Type: application/json`), so this
project archives the raw API responses directly as WARC records -- there
is no HTML to parse, and no client-side rendering to reproduce (the same
convention this warrior family's tieba-grab sibling follows for its own
protobuf API, just JSON here instead).
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import warcutil

BASE = "https://www.tianya.net"
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0"
_INTERNAL_DOMAINS = ("tianya.net",)
_OUTLINK_RE = re.compile(r'https?://[^\s<>"\')\]]+')

# The real board ids/aliases this project could find, read directly out of
# the site's own router JS bundle (a hardcoded menu, not an API response) --
# confirmed live, 2026-12-02: every one of these returns a real, empty
# `bbs_list` result (see module docstring). Kept here so `archive_board`
# has something real to iterate if/when this becomes populated.
BOARD_IDS = [1100, 1101, 1102, 1103, 1104, 1105, 1106, 1107, 1108, 1109,
            1110, 1301, 1401, 1501, 1601]


def http_get(url, headers=None, retries=4, timeout=60, backoff=3.0):
    """GET returning (status, body_bytes, headers_dict). Never raises on a
    plain HTTP error status -- only on a genuine network failure after
    retries."""
    hdrs = {"User-Agent": UA, "Accept": "application/json",
           "Referer": BASE + "/"}
    if headers:
        hdrs.update(headers)
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    request_line = "GET %s HTTP/1.1" % path
    request_headers = ([("Host", parsed.netloc)] + list(hdrs.items())
                       + [("Accept-Encoding", "identity"), ("Connection", "close")])

    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            try:
                resp = urllib.request.urlopen(req, timeout=timeout)
            except urllib.error.HTTPError as exc:
                resp = exc
            with resp:
                body = resp.read()
                status = resp.code if hasattr(resp, "code") else resp.status
                hd = dict(resp.headers)
                reason = getattr(resp, "reason", "") or ""
                lines = ["HTTP/1.1 %s %s" % (status, reason)]
                for k, v in resp.headers.items():
                    lines.append("%s: %s" % (k, v))
                hd["__raw_head__"] = ("\r\n".join(lines) + "\r\n\r\n").encode(
                    "utf-8", "replace")
                hd["__request_line__"] = request_line
                hd["__request_headers__"] = request_headers
                try:
                    hd["__ip__"] = resp.fp.raw._sock.getpeername()[0]
                except Exception:
                    hd["__ip__"] = None
                return status, body, hd
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(backoff * (attempt + 1))
    raise last_exc


def _record(warc, rtype, url, body, hdrs, ctype="application/json; charset=utf-8"):
    if warc is None:
        return None
    return warc.write_record(rtype, url, body, ctype,
                             http_head=hdrs.get("__raw_head__"),
                             ip=hdrs.get("__ip__"),
                             request_line=hdrs.get("__request_line__"),
                             request_headers=hdrs.get("__request_headers__"))


def extract_outlinks(texts):
    """Same convention as this warrior family's tstorage.info/bowlroll.net/
    deviantart.com siblings: external links found in whatever free text a
    page exposes -- candidates for ArchiveTeam's URLs project (tracker
    `urls`; NOT the unrelated URLTeam project). Collected only; getting
    them INTO that project automatically needs a project-specific backfeed
    key this project doesn't have -- see warcutil.submit_backfeed's
    docstring and pipeline.py's TIANYA_URLS_BACKFEED_KEY."""
    seen, out = set(), []
    for text in texts:
        if not text:
            continue
        for url in _OUTLINK_RE.findall(text):
            url = url.rstrip(").,;:!?’'\"")
            # A real, confirmed live crash found on this warrior family's
            # newsmth-grab sibling: some real free text produces a
            # URL-shaped substring urlsplit() raises ValueError on
            # ("Invalid IPv6 URL") rather than just finding no hostname.
            # Never let failing to extract one outlink abort the whole
            # archive.
            try:
                host = (urllib.parse.urlsplit(url).hostname or "").lower()
            except ValueError:
                continue
            if not host or any(host == d or host.endswith("." + d)
                              for d in _INTERNAL_DOMAINS):
                continue
            if url not in seen:
                seen.add(url)
                out.append(url)
    return out


def write_outlinks_sidecar(page_url, outlinks, out_dir, name_prefix, warc):
    if not outlinks:
        return
    path = os.path.join(out_dir, name_prefix + ".outlinks.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(outlinks) + "\n")
    if warc:
        body = ("\n".join(outlinks) + "\n").encode("utf-8")
        warc.write_record("resource", page_url + "#outlinks.txt", body,
                          "text/plain")


def archive_thread(post_id, out_dir=None, warc=None, delay=0.0, log=print,
                   per_page=50, max_pages=200):
    """Archive one thread: its OP (title, author, post time, click count,
    full content) and every page of replies. Each page fetched is its own
    real HTTP transaction, written to the WARC as-is (raw JSON, no
    reformatting)."""
    rec = {"id": post_id, "status": None, "title": None, "author": None,
          "post_time": None, "click_count": None, "content": None,
          "replies": [], "pages_fetched": 0, "total_pages": None,
          "outlinks": []}
    page_url = "%s/api/bbs_post?postId=%s&page=1&perPage=%d" % (BASE, post_id, per_page)
    url = page_url
    status, body, hdrs = http_get(url)
    _record(warc, "response", url, body, hdrs)
    if status == 404:
        rec["status"] = "not_found"
        return rec
    if status != 200:
        rec["status"] = "http_%d" % status
        return rec

    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        rec["status"] = "unparseable"
        return rec
    if data.get("status") != "success":
        rec["status"] = "not_found"
        return rec

    post = data.get("post") or {}
    rec["title"] = post.get("title")
    rec["author"] = post.get("author")
    rec["post_time"] = post.get("postTime")
    rec["click_count"] = post.get("clickCount")
    rec["content"] = post.get("content")
    log("thread %s: %s (by %s)" % (post_id, rec["title"], rec["author"]))

    replies_block = data.get("replies") or {}
    rec["replies"].extend(replies_block.get("data") or [])
    pagination = replies_block.get("pagination") or {}
    total_pages = pagination.get("totalPages") or 1
    rec["total_pages"] = total_pages
    rec["pages_fetched"] = 1

    page = 2
    while page <= min(total_pages, max_pages):
        if delay:
            time.sleep(delay)
        url = "%s/api/bbs_post?postId=%s&page=%d&perPage=%d" % (
            BASE, post_id, page, per_page)
        status, body, hdrs = http_get(url)
        _record(warc, "response", url, body, hdrs)
        if status != 200:
            log("  page %d: http %d, stopping" % (page, status))
            break
        try:
            page_data = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            log("  page %d: unparseable, stopping" % page)
            break
        page_replies = ((page_data.get("replies") or {}).get("data")) or []
        rec["replies"].extend(page_replies)
        rec["pages_fetched"] += 1
        page += 1

    texts = [rec["content"]] + [r.get("content") for r in rec["replies"]]
    rec["outlinks"] = extract_outlinks(texts)
    if out_dir:
        write_outlinks_sidecar(page_url, rec["outlinks"], out_dir,
                              "thread_%s" % post_id, warc)

    rec["status"] = ("archived_partial" if rec["pages_fetched"] < total_pages
                     else "archived")
    return rec


def archive_board(board_id, warc=None, delay=0.0, log=print, max_pages=50):
    """Archive one board's thread listing, across every tab/page it
    reports. Confirmed live (2026-12-02) to return a real, empty result
    for every board this project knows about -- not yet populated in this
    restoration, which is why this still writes the (currently-empty)
    response to the WARC rather than skipping it: a board that goes from
    empty to populated between two runs is exactly the kind of change a
    real WARC timeline should show."""
    rec = {"id": board_id, "status": None, "board_name": None,
          "thread_ids": [], "pages_fetched": 0}
    url = "%s/api/bbs_list?boardId=%s&tab=&page=1" % (BASE, board_id)
    status, body, hdrs = http_get(url)
    _record(warc, "response", url, body, hdrs)
    if status == 404:
        rec["status"] = "not_found"
        return rec
    if status != 200:
        rec["status"] = "http_%d" % status
        return rec

    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        rec["status"] = "unparseable"
        return rec
    if data.get("status") != "success":
        rec["status"] = "not_found"
        return rec

    rec["board_name"] = data.get("boardName")
    posts = data.get("posts") or []
    rec["thread_ids"].extend(p.get("id") for p in posts if p.get("id"))
    pagination = data.get("pagination") or {}
    total_pages = pagination.get("totalPages") or 1
    rec["pages_fetched"] = 1

    page = 2
    while page <= min(total_pages, max_pages):
        if delay:
            time.sleep(delay)
        url = "%s/api/bbs_list?boardId=%s&tab=&page=%d" % (BASE, board_id, page)
        status, body, hdrs = http_get(url)
        _record(warc, "response", url, body, hdrs)
        if status != 200:
            break
        try:
            page_data = json.loads(body.decode("utf-8", "replace"))
        except ValueError:
            break
        page_posts = page_data.get("posts") or []
        if not page_posts:
            break
        rec["thread_ids"].extend(p.get("id") for p in page_posts if p.get("id"))
        rec["pages_fetched"] += 1
        page += 1

    rec["status"] = "archived"
    return rec


def fetch_index_main(warc=None, log=print):
    """The homepage's own curated highlight lists -- today's only real
    thread-discovery mechanism (see module docstring)."""
    url = "%s/api/index_main" % BASE
    status, body, hdrs = http_get(url)
    _record(warc, "response", url, body, hdrs)
    if status != 200:
        return None
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return None
    if data.get("status") != "success":
        return None
    return data.get("data") or {}
