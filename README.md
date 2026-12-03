# tianya-grab

An ArchiveTeam-style warrior pipeline for [tianya.net](https://www.tianya.net/),
the 2026 relaunch of 天涯社区 (Tianya Club) under new ownership. Companion
seeder: `tianya-items`. This is a new, independent project proposal -- it
has not gone through ArchiveTeam's review process.

## Why this, why now

Tianya was one of the most historically significant Chinese BBS forums
ever (est. 1999, ~127 million registered users at its peak, host to
famous serialized works like 《明朝那些事儿》/"Ming Dynasty Chronicles").
It shut down entirely on 2023-04-01 after a funding collapse, and
returned on 2026-06-01 under a new operator (via a legal arbitration
settlement over the historical data) at a new domain. The site's own new
owners describe this explicitly as a gradual, step-by-step restoration
("分步骤逐步恢复") still in an early stage -- the login-wall page an
anonymous visitor hits is literally titled "天涯虚拟社区（恢复元气中）"
("Tianya Virtual Community (Recovering Vitality)").

ArchiveTeam's own wiki mentions a prior "Qualified Success" attempt
(2022), but this is **not independently corroborated**, checked directly
as part of this project's own research:
* The wiki's "Archive Location" field for that entry is blank --
  comparable entries at minimum name a `archiveteam_<name>🔒`
  locked collection; this one names nothing at all.
* The linked `ArchiveTeam/tianya-grab` GitHub repository is **completely
  empty** (0 bytes, created 2022-11-30, never populated) -- no pipeline
  code was ever written for it.
* The Internet Archive's own catalog search for "tianya" returns no
  matching web-archive collection.
* A separate, earlier claim (a 2018 ArchiveBot job) predates the site's
  2023 collapse by five years and is cited only via a 🔒-locked internal
  job link, unverifiable from outside ArchiveTeam's own tooling.

This project assumes nothing was actually preserved and starts from
scratch.

## Scope

Every thread's full content (title, author, post time, click count, OP
text, every reply across every page) via the site's own real, public
JSON API -- no login required to read (confirmed live). Every path on
the site (including `/login.html`) serves the identical Vue.js SPA
shell; actual content loads client-side from the API, so this project
archives the raw JSON responses directly rather than any rendered HTML.

External links found in a thread's OP or reply content are also
collected (`outlinks` -- candidates for ArchiveTeam's **URLs** project,
tracker `urls`, IA collection `archiveteam_urls` -- not the older,
unrelated URLTeam project -- see `tianyacore.extract_outlinks()`).
ArchiveTeam's real, official `*-grab` projects feed these into the URLs
project automatically, at archive time, via a live backfeed API
(`POST https://v1.api.tracker.archiveteam.org/backfeed/legacy/<key>`, confirmed
directly from `deviantart-grab`/`reddit-grab`/`subscene-grab`/
`bufftoon-grab`/`youtube-grab`'s own source) -- this pipeline implements
the identical mechanism (`warcutil.submit_backfeed()`, wired in via
`TY_URLS_BACKFEED_KEY`), but ships it **off by default**, because `<key>`
is a project-and-queue-specific credential only ArchiveTeam issues once a
project is actually registered, and this one isn't. Without a key,
outlinks fall back to the sidecar/WARC `resource` record they've always
gotten.

## How it works

Traced live by reading the site's own JS bundles directly, then
confirmed against the live API:

```
GET /api/index_main                      homepage highlight lists:
                                          mostVisited, annualHot,
                                          recentReply, readingHot,
                                          newPublish (thread references)
                                          and boardRank (board metadata)
GET /api/bbs_list?boardId=<id>&tab=<t>&page=<n>
                                          a board's thread listing
GET /api/bbs_post?postId=<id>&page=<n>&perPage=50
                                          one thread: OP + paginated
                                          replies
```

A nonexistent thread id returns a real HTTP 404 with a legible JSON
error body -- no "always 200" anti-pattern to work around.

**A real, confirmed, current limitation**: `bbs_list` (board browsing)
returns a well-formed, zero-error **empty** result for every one of the
15 known real boards, checked live across every one -- board-level
browsing is simply not populated yet in this still-early restoration,
not a bug in this project. `archive_board()`/`board:<id>` items still
archive this (currently uninformative) result anyway: an empty-to-
populated transition between two runs is exactly what a WARC timeline
should capture, and re-running the seeder periodically is the intended
way to notice it happening.

No search endpoint exists (confirmed: no working endpoint-name guess, and
a direct read of the site's own JS found only the three endpoints
listed above). The thread-id space is sparse and not worth a sequential
sweep (confirmed: evenly-spaced id guesses from 1 to 10,000,000 all
returned clean 404s) -- see `tianya-items`' README for the real discovery
mechanism this implies.

### Before you run this: concurrency and IP visibility

**Recommended concurrency: 2**, conservative pending real-world reports,
and specifically because this is a fragile, early-stage restoration of a
site that already failed once. Running this exposes your IP to
tianya.net and to whatever tracker/rsync target you configure, same as
any crawler.

## Setup instructions

### Docker (recommended)

```
docker build -t tianya-grab .
docker run tianya-grab --concurrent 2 YOURNICKHERE
```

### Without Docker

```
pip install -r requirements.txt
python3 -c "import sysconfig,shutil; p=sysconfig.get_paths()['purelib']; \
  shutil.copy('_py310_compat.py', p); \
  open(p+'/_py310_compat.pth','w').write('import _py310_compat')"
run-pipeline --concurrent 2 pipeline.py YOURNICKHERE
```

### Optional: live outlinks submission to ArchiveTeam's URLs project

Unset by default -- outlinks stay sidecar/WARC-only. If this project is
ever registered with ArchiveTeam and issued its own backfeed key for the
URLs project's queue (see "Scope" above for what that key actually is and
why a real one can't be hardcoded here), set it to turn on live,
per-batch submission:

```
export TY_URLS_BACKFEED_KEY="urls-the-real-key-archiveteam-issued-this-project"
```

Never set this to another project's real key (e.g. deviantart-grab's own,
visible in its public source) -- that submits this project's discovered
outlinks into a live production queue under someone else's project
identity, without authorization.

## Tests

```
pip install warcio zstandard
python3 tests/test_core.py tests/test_pipeline.py
```

Both fully offline (mocked JSON responses / stubbed seesaw). Run
`tianyacore.py` directly against the live site to exercise the real
network path:

```
python3 -c "import tianyacore; print(tianyacore.archive_thread(12494447, log=print))"
```

## Corpus size: small and growing, stated honestly

As of 2026-12-02, exactly **41 distinct real threads** are discoverable
at all (via the homepage's own curated highlight lists -- see
`tianya-items`). This is the entire real, currently-known corpus, not a
sample of a much larger one: Tianya's historical scale (millions of
threads over 24 years) dwarfs this, but almost none of it has been
migrated back yet. Live-verified end to end against 24 of these 41 real threads during this
round of development (the remaining 17 were not reached before this
round's validation pass was stopped -- some real threads here run to
many reply pages, and this sandbox's network to tianya.net was not
reliably fast; not a code failure), including the OP of 《明朝那些事儿》
(the famous serialized novel, confirmed restored with its full 376-reply,
8-page history intact). Expect this number to
grow substantially as the site's own restoration progresses -- re-running
`tianya-items` periodically is the intended usage pattern, not a
one-time walk.

See `SUBMISSION.md` for the full reviewer brief.

## Other problems

This hasn't gone through ArchiveTeam's review process yet -- there is no
official channel for it. Open an issue here in the meantime.
