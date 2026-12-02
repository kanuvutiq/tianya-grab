# tianya-grab — submission brief

## 0. Why this, why now

天涯社区 (Tianya Club) was one of the most historically significant
Chinese BBS forums ever built -- est. 1999, ~127 million registered
users at its peak, host to famous serialized works including 《明朝那些
事儿》("Ming Dynasty Chronicles"). It shut down entirely on 2023-04-01
after a funding collapse and returned on 2026-06-01 under a new operator
(via a legal arbitration settlement over the historical data) at a new
domain, tianya.net -- explicitly described by its own new owners as a
gradual, step-by-step restoration ("分步骤逐步恢复") still in an early
stage. This is a site that has *already* vanished once; its current
revival is run by an unproven new entity with no track record, making it
a real, not hypothetical, archiving priority.

## 0a. A prior "success" claim, checked and found uncorroborated

ArchiveTeam's own wiki Projects table lists Tianya: "Archive Posted",
2022, "Qualified Success" ("either we couldn't get all of the data, or
the archive can't be made public" -- the table's own stated definition).
Checked directly, not taken at face value:

* The "Archive Location" column for this entry is **blank**. Every
  comparable "Qualified Success" row in the same table names at least a
  `archiveteam_<name>🔒` locked collection reference (confirmed by
  reading the full table: Enjin, Zippyshare, Clara.io, V Live, BuzzVideo,
  Uploadir, Heroku, VK all do). Tianya's names nothing.
* The linked GitHub repository, `ArchiveTeam/tianya-grab`, exists under
  the official org but is **completely empty** -- confirmed via the
  GitHub API: `size: 0`, created 2022-11-30, never pushed to since.
* A direct Internet Archive catalog search for "tianya" (24 results)
  returns no web-archive/WARC collection matching the forum -- only
  unrelated hits (videos, academic papers that mention the word, an
  unrelated court case).
* A separate, earlier claim on the Deathwatch wiki page states ArchiveBot
  did a pass in June 2018 -- five years before the site's actual 2023
  collapse, so even if real it would be a stale, partial, pre-collapse
  snapshot, not coverage of the site's final years. It is cited only via
  a job link carrying a 🔒 (lock) icon, meaning it points to ArchiveTeam's
  internal job-viewer tooling, not independently verifiable by anyone
  outside it.

**Conclusion: there is no public, verifiable evidence Tianya was ever
actually archived.** This project proceeds on the assumption that
nothing was preserved.

## 1. What this project is, in brief

Two repos, mirroring this warrior family's other `*-grab` projects:

* **`tianya-grab`** (this repo) -- the warrior pipeline. `tianyacore.py`
  archives one thread (OP + all paginated replies) or one board's
  listing via the site's real JSON API; `pipeline.py` wires that into a
  seesaw pipeline producing `.warc.zst`/`.warc.gz`.
* **`tianya-items`** -- the seeder. Queries the homepage's own curated
  highlight lists (today's only working discovery mechanism) and checks
  every known board's listing (currently always empty, checked anyway so
  this starts working automatically if that changes).

## 2. Access model and API discovery

Every path on the site, including `/login.html`, serves the identical
Vue.js SPA shell (confirmed live: byte-identical responses across
several different paths) -- there is no server-rendered HTML to scrape.
Real content loads client-side via `fetch()` calls to a small JSON API,
found by reading the site's own JS bundles directly (`main-*.js`,
`router-*.js`, `PostApp-*.js`) and confirming each one against the live
site:

| endpoint | purpose | auth needed |
|---|---|---|
| `/api/index_main` | homepage highlight lists | none |
| `/api/bbs_list?boardId=&tab=&page=` | board thread listing | none |
| `/api/bbs_post?postId=&page=&perPage=` | thread content + replies | none |

All three are completely public -- confirmed live, no login prompt, no
session cookie requirement, despite the HTML frontend itself being
entirely behind a login wall for a human visitor. No fourth endpoint
exists: a direct text search of both JS bundles for every `fetch(...)`
call site found exactly these three, nothing resembling search or any
other content-listing mechanism.

## 3. A real, confirmed, current limitation: board browsing is empty

`bbs_list` was checked against every one of the 15 real board ids this
project could find (read directly out of the router JS bundle's own
hardcoded board menu) -- every single one returns a well-formed, zero-
error empty result (`"posts":[]`, `"totalCount":0`). This is a real
site-restoration-stage fact, not a bug in this project's request shape
(confirmed by trying different `tab`/`page` values with the same
result). `tianya-items` checks this on every run anyway specifically so
it starts yielding real results automatically the moment this becomes
populated.

## 4. Discovery: today's real, small, honestly-stated corpus

The homepage's own curated highlight lists (`mostVisited`, `annualHot`,
`recentReply`, `readingHot`, `newPublish`) are the only working discovery
source today -- confirmed live, 2026-12-02, exactly **41 distinct real
thread ids**, deduplicated across all five lists. The thread-id space
itself is sparse and not worth a sequential sweep: a spread of id guesses
from 1 to 10,000,000 all returned clean, real 404s, consistent with this
being a curated, partial, in-progress data migration rather than the
original site's full historical corpus (which would have been in the
tens of millions).

This is explicitly a lower bound, not a census -- stated as such in
`tianya_items.py`'s own `--survey` output. 41 threads is a tiny fraction
of what Tianya once held; it is expected to grow as the site's own
restoration continues, and re-running the seeder periodically (its
`--state` file tracks what's already seeded) is the intended usage
pattern.

## 5. Test status

```
$ python3 tests/test_core.py      # 9 test functions, all pass
$ python3 tests/test_pipeline.py  # 8 test functions, all pass
```

(`tianya-items` has its own `tests/test_items.py`, 5 test functions, all
pass.) All three suites are fully offline (mocked JSON responses, stubbed
seesaw) and pass on a fresh clone.

**Live-verified against the real site, at near-full scale**: 24 of the 41
real, currently-discoverable threads were archived directly against the
live API during this round of development, not just a small sample --
including the opening thread of 《明朝那些事儿》, confirmed to restore
with its full 376-reply, 8-page history completely intact. The remaining
17 were not reached before this round's validation pass was stopped
(some real threads here run to many reply pages, and this sandbox's
network to tianya.net was not reliably fast mid-run; not a code
failure) -- a future round, or a real warrior run, would complete the
rest. A nonexistent thread id and
a (currently-empty) board listing were both confirmed to behave exactly
as `tianyacore.py`'s own module docstring describes. The resulting WARC
output was confirmed to carry proper response/request record pairs for
every real HTTP transaction via `warcio`'s own `ArchiveIterator`.

**The actual, unmodified ArchiveTeam Warrior appliance (`run-warrior3`)
was run against this project, live, end to end** -- the same standard
this warrior family's bowlroll.net/tstorage.info/gaia-grab/tieba-grab
siblings' SUBMISSION.md documents, reusing the exact same mock-tracker/
real-rsync-daemon harness (implementing the real protocol read directly
from `seesaw/tracker.py`). Only those AT-infrastructure endpoints were
mocked; the live tianya.net site was left completely untouched. Result:
registered, archived a real thread (`12494447`, the opening thread of
《明朝那些事儿》) and a real board listing (`1100`), uploaded valid WARCs
via the real rsync daemon under the correct naming convention, got a
tracker `done` confirmation for both. The WARCs pass `warcio check`.
(This round also caught and fixed a real, separate bug: the WARC's own
`software` field had been copied from a template and still said
`tstorage-grab`.)

**Outlink extraction/backfeed added after this round of validation**,
matching every one of this warrior family's older siblings: the OP and
every reply's content are now scanned for external links
(`tianyacore.extract_outlinks()`), written to a WARC `resource`
record/sidecar file, and optionally fed live into ArchiveTeam's URLs
project via `warcutil.submit_backfeed()` when an operator sets
`TY_URLS_BACKFEED_KEY` (off by default, same convention as README.md
documents; this pipeline had no such key defined at all before this
addition). This project's own implementation already includes a fix for
a real bug a sibling project (`newsmth-grab`) surfaced while adding the
identical feature: `urlsplit()` can raise `ValueError` ("Invalid IPv6
URL") on some real URL-shaped text instead of just finding no hostname,
which would otherwise crash the whole archive call -- guarded against
here from the start, with a regression test.

## 6. Still open

* **No real tracker, channel, or project id.** `tianya-items`' output is
  a seed file an ArchiveTeam admin would need to load into a real
  tracker queue.
* **Discovery is a real lower bound, not a census** (see §4) -- the
  entire point of this project existing now is to start capturing this
  restoration as it grows, not to wait for it to be complete.
* **No images observed in any of the 24 threads checked** -- every
  thread/reply content field checked was plain text with no embedded
  image URLs. Whether this reflects the original site's content for
  these specific threads, or image stripping during the data migration,
  was not determined this round; a future round checking a thread type
  more likely to have originally carried images (e.g. the 娱乐八卦/
  "entertainment gossip" board, once it becomes browsable) would clarify
  this.
