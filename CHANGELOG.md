# Changelog

## v0.24.1 - 2026-12-27

- `TweetDetail` and `UserTweets` go as the x.com web client of 2026-12-27 sends them: new queryIds and the new switch
  `responsive_web_jetfuel_supplementary_frame_enabled` (off). `UserTweets` sends `post_ctas_fetch_enabled` on, like
  `TweetDetail` and x.com's public page: one client sends one value for both.

## v0.24.0 - 2026-12-27

- `tweets_by_ids` and `users_by_ids` (API and CLI) read many tweets or users in one request, in request order, with
  `None` for one X does not have or show. Ported from upstream v0.22.0
  ([#399](https://github.com/vladkens/twscrape/pull/399), [#369](https://github.com/vladkens/twscrape/pull/369), by
  @Flaburgan). They send the feature switches today's web client names for `TweetResultsByRestIds` and
  `UsersByRestIds`. An answer with another number of entries than IDs, and an item X sent that can't be parsed, raise
  `ParseDriftError` instead of reading as "not found". One request with 100 IDs was answered in full for either; more
  were not tried. Both need a logged-in account.

## v0.23.18 - 2026-12-12

- The x-client-transaction-id signer starts again for accounts served the x-web build of 2026-12-12. Its page
  entry has 40 static imports; following them used up the whole asset budget (`MAX_IMPORTED_ASSETS`, 32), so the
  signing chunk that one of them loads with `import(x).then(m => m.default())` was never fetched and every request
  of the account failed with `XClIdParseError: Couldn't get XClientTxId indices`. Such default-called imports now
  have their own budget (`MAX_DEFAULT_IMPORTS`, 16).

## v0.23.17 - 2026-12-11

- `TweetDetail`, `UserTweets` and `UserByScreenName` go exactly as the x.com web client of 2026-12-11 sends them
  (`tests/browser_capture`: a browser capture of 2026-11-20 brought to that client): current queryIds, each
  operation's own feature switches in the web client's order instead of the shared `GQL_FEATURES` (UserByScreenName
  sent 43 switches where the web client sends 12), its field toggles (none were sent), and its variables:
  `with_rux_injections` false and `rankingMode` on TweetDetail, `withGrokTranslatedBio` on UserByScreenName, no
  `withV2Timeline` or `withSafetyModeUserFields`. A later page's cursor goes where the web client puts it (after
  `focalTweetId`, after `count`). `twscrape.api.gql_params` builds these params; `_gql_item` and the signed control
  read use it too, so a single page sends the same request as the paging path. Other operations are unchanged.
- API calls of a logged-in session (an `auth_token` cookie) send `x-twitter-auth-type: OAuth2Session`, as the web
  client does; cookie accounts sent it only after a login flow.
- The referer names the page a call belongs to (x.com's referrer policy `strict-origin-when-cross-origin` sends the
  full page URL to x.com itself): the profile for `UserByScreenName`, and inside `twscrape.referer_page(url)` the
  caller's page, e.g. a tweet's page for its TweetDetail. Without one it stays the home page.
- `scripts/check_web_client_parity.py` compares these operations with today's web client (public pages only, no
  account): queryIds, feature switch names and order, field toggle names. It writes a JSON report and exits 1 on a
  difference, for a scheduled check.

## v0.23.16 - 2026-11-25

- An HTTP 200 `SearchTimeline` answer with X's closed suspended-user gate (`(-1) InvalidArgument: ProductDisabled:
  Closed gate stopped execution of the pipeline (LatestTabSrpDenySuspendedUsers)`) is a search refusal: the account
  gets the refusal quarantine (`TWS_SEARCH_REFUSAL_*`) and the request moves to a free account, or raises
  `SearchRefusedError` without one. X names the account's state, so no signed control read confirms it. Before,
  it was an unknown API error: a 15-minute hold, then the same account took the next search and failed it again.
  Other closed gates keep the unknown-error path, since they may hold for every account.

## v0.23.15 - 2026-11-24

- `TWS_PREFER_SEARCH_LOCKED_QUEUES`: every account whose `SearchTimeline` lock lies more than 30 days ahead
  (`SEARCH_DISABLED_AFTER_SECONDS`, the horizon at which api.adanos.org counts an account as disabled for search)
  shares one top rank, in the pool's own order. By order of magnitude a 3,650-day lock outranked a 31-day one and
  took every lease of a random pool, and a 29-day lock (still enabled) tied with the 31-day one. Below 30 days the
  order of magnitude still ranks.
- A listed queue rests an account whose transient retries (X 5xx, `ServiceUnavailable`) are spent: it is locked on
  that queue only for `TRANSIENT_API_ERROR_COOLDOWN_SECONDS` (5 minutes), so the next request goes to another
  account instead of the same preferred one. Before, one failing preferred account failed every thread read while a
  healthy account was free. No search lock and no refusal record is written; unlisted queues are unchanged.

## v0.23.14 - 2026-11-24

- `TWS_PREFER_SEARCH_LOCKED_QUEUES="TweetDetail"`: a listed queue goes first to the free accounts held longest
  on `SearchTimeline`, grouped by the order of magnitude of the remaining lock (out of search for years, then
  hours, then paced minutes, then free to search; no search lock last). Within a group the pool's own order
  decides, so the accounts out of search share the queue. Accounts free to search keep their requests for
  search. A preference only: an account free to search still takes the queue when no other one is free. Unset
  keeps the pool's order; `SearchTimeline` itself cannot be listed, and a malformed value raises a `ValueError`
  at pool creation.

## v0.23.13 - 2026-11-24

- The logged-out web app is recognised only from the application entries a modern browser executes: every
  `<script src>` entry (`entry-client-*.js`, `main.*.js`) is `entry-client-logged-out`. Scripts inside `<template>`
  or `<noscript>` and classic `nomodule` fallbacks do not count, and only the file name of the URL path is matched
  (not a query or fragment). A preload or modulepreload of the logged-out bundle, a URL in page data, such an inert
  script, or a logged-in entry beside it no longer raises `XClIdAccountError`; the page signs as before. In 0.23.12
  one preload on a working signing page deactivated every account that loaded it.
- `AccountsPool.mark_inactive(..., session=(cookies, headers))` deactivates only while the account's stored cookies
  and headers are still exactly the text the failing request was sent with (one conditional UPDATE; it returns
  whether it deactivated). The queue client passes the session it loaded (`Account.loaded_session`, not stored), so
  a logged-out page, a 401 "(32) Could not authenticate you" or another deactivating answer to a request that was
  in flight while `twscrape add_cookie` (or a login) stored new cookies keeps the refreshed account active and
  releases it. Without `session` the call deactivates unconditionally, as before.

## v0.23.12 - 2026-11-23

- An account that X serves the logged-out web app (`XClIdAccountError`) is marked inactive with that message
  instead of being locked for 15 minutes and retried forever: its cookies no longer authenticate, and the API
  answers the same session with 401 "(32) Could not authenticate you", which already deactivates. Re-add or
  re-login the account to use it again. Port of upstream vladkens/twscrape#385.

## v0.23.11 - 2026-11-23

- `TWS_DB_EXISTING_ONLY=1`: the pool opens an existing accounts store of the latest migration only. A missing or
  empty file, an older migration or a store without the accounts table raises `sqlite3.OperationalError` instead
  of being created or migrated into a store without accounts. Unset or `0` keeps the old behaviour.

## v0.23.10 - 2026-11-22

- The pacing or cap lock that a refusal quarantine's close sets is written only while the quarantine still owns
  the lock (`AccountsPool.lock_until_if_quarantined`): a newer lock written meanwhile, such as a 6-hour 429
  window, is no longer cut back to the pacing floor.

## v0.23.9 - 2026-11-22

- A refusal quarantine is written once, by `quarantine_refused()`; the close after it writes no refusal. A close
  delayed past an unlock and a working search no longer revives the lifted quarantine byte-identically.
- Pacing or a cap that outlasts the quarantine holds the account with an ordinary lock, which ends the marker:
  the refusal expiry is never extended by a pacing deadline (fail closed).
- A `QueueClient` close registers its lease release with the pool before it waits, so `drain()` also waits for it
  when the close was cancelled. New `AccountsPool.track_release()` and `add_requests()`.
- `AccountsPool.pending()` lists what `drain()` waits for, so a caller with several pools counts their union once.

## v0.23.8 - 2026-11-22

- A refusal counts only while the account's current lock is byte-identical to the lock its own quarantine wrote:
  `quarantine_refused()` stores that value with the expiry (`__search_refused_lock__`), and the quarantine's own
  close writes through it again. Any other writer (an ordinary lock, a lease, a stale `save()` of an older
  Account after a relogin, raw SQL) breaks the match and the account is no longer refused. This replaces the
  `>=` comparison and `lock_until(..., keep_refusal=...)`, which is removed.
- `AccountsPool.drain(timeout=None)` also waits for account lookups that a cancelled caller left running (their
  lease is released when they return), no longer cancels what it waits for when drain() itself is cancelled, and
  returns after `timeout` seconds with the number still running.
- `db.pending_detached()` lists the database operations whose callers were cancelled; `drain_detached()` no
  longer cancels them when it is cancelled.

## v0.23.7 - 2026-11-22

- Any ordinary lock (`lock_until`), an unlock or a new lease ends the refusal marker, whatever its length; only
  the quarantine's own close keeps it (`lock_until(..., keep_refusal=True)`, `_close_ctx(..., refusal=True)`). A
  longer ordinary lock (a 1-hour 429 after a 30-minute quarantine) no longer counts as a refusal.

## v0.23.6 - 2026-11-22

- A cancelled database operation still commits and closes its connection: every operation, the in-process lock
  included, runs as a shielded task. Interrupted between its write and the close, a connection stayed open with
  the write uncommitted, and every other writer hung on "database is locked" for about a minute.
- `accounts_refused()` counts only the quarantine's own lock (one that reaches the refusal expiry); an ordinary
  lock shorter than the expiry, or an unlock, ends the marker.
- `AccountsPool.drain()` waits for the releases and database operations that cancelled callers left running;
  call it before the event loop closes.
- A cap that vanishes at UTC midnight between the pool's two reads is retried (at most three times) also when
  another account is held longer, e.g. quarantined.

## v0.23.5 - 2026-11-22

- `accounts_refused(queue)` counts an account only while its refusal expiry is ahead AND its lock still holds; a
  quarantine writes both in one statement (`quarantine_refused`). A marker whose lock an operator, a relogin or
  a save of an older Account removed is no refusal any more.
- A cancelled acquisition releases its committed lease before the cancellation completes (a loop closed right
  after, as at a worker shutdown, left it locked); a second cancellation falls back to a callback whose task is
  kept until it ran.
- A cap that disappears between the two reads at UTC midnight (the first finds the pool capped, the second sees
  the new day) makes the pool look again instead of raising NoAccountError.
- The daily count and its cap lock belong to the UTC day of the charge, also when the call returns after
  midnight (the lock ran a day too long).

## v0.23.4 - 2026-11-22

- A search refusal quarantine records its own expiry (`__search_refused_until__` in the stats JSON, per queue) and
  `AccountsPool.accounts_refused(queue)` lists the active accounts it holds right now. The refusal streak ends
  only with a search that returns data, so an old streak plus a later ordinary lock (a proxy cooldown, an in-use
  lease) no longer looks like a refusal. A search with data and `reset_locks` end the expiry too.
- `get_for_queue` is cancellation-safe: when the caller is cancelled while the lease is being taken, the lookup
  finishes and the account it locked is released, instead of keeping the 15-minute in-use lock nobody holds.

## v0.23.3 - 2026-11-22

- A pool waits for no account that only its daily cap holds: the wait counts only the other held accounts, so a
  pool held by its caps raises `BudgetExhaustedError` at once also shortly before UTC midnight, when the cap lock
  ends sooner than the wait limit (it waited for the next UTC day before).

## v0.23.2 - 2026-11-21

- `API.search`, `API.search_raw` and `_gql_items` take an optional `on_page` callback, called once for every page
  X answered, also an empty or cursor-only page that is followed without being yielded. Without it nothing
  changes.

## v0.23.1 - 2026-11-21

- A cancellation while an account's HTTP client closes (for example a caller's deadline around a paced search)
  no longer leaves the 15-minute in-use lock on the account: the lease (release, pace floor, cap or caller's
  lock) is written first and shielded, then the transport closes.

## v0.23.0 - 2026-11-21

X suspended a fresh account 48 s after a 3,000-tweet first run
([vladkens/twscrape#384](https://github.com/vladkens/twscrape/issues/384)) and
limits accounts that search at a steady high rate. New accounts must start slow
and never burst. Everything below is off when its variable is unset, so
behaviour stays as in v0.22.x.

### Added

- Per-account pacing: `TWS_ACCOUNT_PACING="SearchTimeline=60,UserTweets=15"`.
  The interval is a minimum between two sends of one account on that queue,
  stretched by a uniform jitter in 1.0..1.4. Every send, retries within one
  request included, waits for the account's last send plus its pace; the lock
  set when the account is released lasts at least as long, so the minimum also
  holds across requests and processes. A longer lock wins. A paced account is
  released after each request, so the next page goes to the next free account,
  and accounts given up after a transient error keep their pacing lock. A paced
  queue signs once: a 404 is not retried with fresh x-client-transaction-ids
  (three attempts would take three intervals), and a search 404 still goes to
  the control read and the refusal path.
- Daily caps: `TWS_ACCOUNT_DAILY_CAPS="SearchTimeline=400"`, requests per
  account, queue and UTC day. Each request is counted before it is sent, failed
  ones too, by one UPDATE that also checks the cap and a read of its own result
  in the same transaction (concurrent requests each get their count), in the
  account's stats as
  `{"__daily__": {"SearchTimeline": {"day": "2026-11-22", "count": 12}}}`. The
  request that reaches the cap is sent, then the queue is locked until the next
  UTC midnight. An account found at its cap sends nothing and the request moves
  on.
- Warm-up: `TWS_WARMUP_DAYS` (default 0 = off) and `TWS_WARMUP_START_FRACTION`
  (default 0.1). The first budgeted request stores `__first_used__` once; the
  fraction `start + (1 - start) x min(1, age / days)` divides the interval and
  multiplies the cap (floor, at least 1). Age is counted to the start of the
  current UTC day, so cap and pace stay the same all day and step at midnight;
  a cap reached in the morning still holds in the evening. Accounts added before
  v0.23.0 start their clock on their first request under v0.23.0.
- `BudgetExhaustedError(NoAccountError)`, exported from `twscrape`: raised
  instead of `NoAccountError` when no account is free and at least one active
  account is held by today's cap on the queue, even if the others are held by a
  refusal, cooldown or rate limit. It means out of capacity: X still lets the
  capped account search, so callers must not treat it as an outage. Without a
  capped account the error stays `NoAccountError`.
- `API.search(q, limit=-1, kv=None, max_pages=None)` and `API.search_raw` cap
  the HTTP requests of one call with `max_pages`, counting every page request,
  also the cursor-only pages followed on their own. `max_pages=1` sends exactly
  one SearchTimeline request. Default `None` pages as before.
- `twscrape accounts` shows, with a budget set, each account's count today,
  effective cap and effective interval.
- Malformed budget variables raise a `ValueError` naming the variable when the
  `API` or `AccountsPool` is created.

### Changed

- `AccountsPool.save` keeps every reserved `__...__` key of the stored stats
  (daily counts, `__first_used__`, the refusal streak), not only the refusal
  streak. `Account.from_rs` and the request counters skip reserved keys, also
  integer ones. `reset_locks` keeps the daily counts and `__first_used__`, so
  it does not lift a cap.

## v0.22.5 - 2026-11-21

### Fixed

- A proxy curl-cffi takes from the environment (`https_proxy`, `HTTPS_PROXY`,
  `http_proxy`, `all_proxy` and their upper-case forms) counts as configured:
  transport errors then keep only their type, as for a configured proxy.
  Before, a malformed environment proxy reached the queue's retry warning with
  its credentials.
- The log sink twscrape installs on import (`twscrape.logger.add_default_sink`)
  runs without loguru's `backtrace` and `diagnose`, which print the values of a
  traceback's local variables, proxy arguments included. An application that
  adds its own loguru sink should pass `diagnose=False` too.

### Known limit

- httpcore logs connection details, including a proxy host, at DEBUG. With a
  malformed proxy whose password is parsed as the host name, that record shows
  it. Keep the `httpcore` logger at INFO or above in production.

## v0.22.4 - 2026-11-21

### Changed

- With a proxy configured, transport errors keep only their type. Every error the
  HTTP transport (httpx or curl-cffi) or the proxy setup raises becomes a new
  error of the same type whose message is `proxy request failed; details
  withheld because a proxy is configured (<type>)` or `proxy setup failed; …`;
  the original message, cause and context are dropped. Substring redaction is
  gone: no rule recognised every malformed proxy value (percent-encoded or
  full-width separators, `host:port:user:password`, e-mail user names), and
  libcurl and httpx quote the proxy URL with its credentials. Without a proxy,
  errors are unchanged.

### Fixed

- Every HTTP 5xx is classified by its status before the debug dump, the body or
  the headers are touched. A 503 whose `errors` field had the wrong shape (for
  example `{"errors": 1}`) took the 15-minute unknown-error lock, and debug mode
  failed on an undecodable body before the 5xx rule.

## v0.22.3 - 2026-11-21

A third review of the search refusal handling found three gaps.

### Fixed

- A proxy password with a full-width delimiter (for example U+FF1A, which
  becomes ":" under NFKC) made `urlsplit()` raise a `ValueError` that quoted
  the credentials before the sanitiser ran. Such a proxy now gets the generic
  `proxy URL rejected by httpx/curl; credentials removed` message.
- Every HTTP 5xx is classified as a transient `ServiceUnavailableError` before
  the body is decoded or the rate-limit headers are parsed. Before, a 503 with
  a body that is not UTF-8, or with a rate-limit header that is not a number,
  escaped that rule and took the 15-minute unknown-error lock.
- The signed control read before a search quarantine counts only with a
  positive integer user id; `rest_id` 0, negative or not a number is an
  inconclusive read (30-minute cooldown), not a confirmed refusal.

## v0.22.2 - 2026-11-21

Two more reviews of v0.22.1 found credentials still reachable through
exception chains, DEBUG logs and unparseable proxy URLs, and gaps in the
search refusal handling.

### Fixed

- No proxy credentials in exception chains. The clean transport error was
  raised inside the `except` block, so its `__context__` still held the
  original libcurl or httpx error with the proxy URL, which Sentry, loguru's
  `diagnose` and `exc_info` formatters print. Clean errors are now raised
  outside the block, and an error whose cause, context or group members carry
  credentials is replaced too.
- No credentials in aiosqlite DEBUG logs. aiosqlite logs every database call
  with its SQL parameters (proxy URLs, passwords, cookies). twscrape adds a
  filter to the `aiosqlite` logger that drops records below WARNING, also when
  an application sets that logger to DEBUG.
- No fragments of a proxy password. When a proxy URL does not parse cleanly
  (for example a raw `/` in the password, or `:` and `@` in it), httpx and curl
  print pieces of the password, such as `Invalid port: 'pa%40ss'`. If the
  proxy URL does not parse cleanly, or a userinfo fragment of 3 or more
  characters survives redaction, the message becomes `proxy URL rejected by
  httpx/curl; credentials removed`. The exception type is kept.
- Every HTTP 5xx is transient, whatever its body. A 503 with a plain-text or
  empty body (or a 5xx with an unknown GraphQL error) took the 15-minute
  account lock and retried on another account. It now raises
  `ServiceUnavailableError` on the temporary-failure path, for every queue.
- A control read that answers `{"data": null}`, `{"data": {"user": null}}`, a
  non-object or invalid JSON no longer raises `AttributeError` with no
  cooldown. It is inconclusive: the account cools down for 30 minutes and the
  request fails.
- Saving a loaded `Account` (for example after a login) keeps its search
  refusal streak; v0.22.1 reset it, so the graded lock started again at 30
  minutes.
- Lock times are compared by time, not text. `save` writes
  `2026-11-21T09:00:00+00:00` and `lock_until` writes `2026-11-21 14:00:00`;
  as text the first sorts later. The wait estimate took the 09:00 lock over the
  14:00 one, and an expired ISO lock kept the account out of `get_for_queue`
  and counted in `stats`.

### Changed

- `twscrape reset_locks` (`AccountsPool.reset_locks`) also ends every search
  refusal streak, so an account an operator puts back starts at the 30-minute
  step again.

## v0.22.1 - 2026-11-21

A review of v0.22.0 found that one short X-wide error could keep a whole pool
out of search for 6 hours, and that a malformed proxy could log its
credentials.

### Fixed

- Proxy credentials no longer reach logs or raised errors. libcurl puts the
  proxy URL into some errors (for example a malformed port), and the queue
  client logged that text at WARNING. Every transport error, for curl-cffi and
  for plain httpx, now has the userinfo of any URL and the literal proxy
  username and password replaced with `***`.
- Only an HTTP 200 SearchTimeline answer with `(-1) Internal server error` and
  no timeline data is a refused search. A 5xx with the same text takes the
  temporary-failure path again (move to a free account, release the accounts
  at the end), as before v0.22.0.
- Both refusal shapes (that 200 answer and the 404 after three fresh
  x-client-transaction-ids) go through the signed control read
  (UserByScreenName `X`). It counts only with user data
  (`data.user.result.rest_id`), not with any HTTP 200. Without it the account
  cools down for 30 minutes and the request fails: `NotFoundAfterSigningError`
  for the 404, `ServiceUnavailableError` for the 200 answer.
- `get_for_queue_or_wait` gives up at once when an account's global lock has
  ended but its queue lock still runs for hours. Per account the later of its
  queue lock and its global lock now counts, then the earliest account. Before,
  the expired global lock read as "available now" and the request waited out
  its full timeout.

### Changed

- The search refusal lock escalates per account instead of a flat 6 hours. The
  first refusal locks SearchTimeline for `TWS_SEARCH_REFUSAL_FIRST_LOCK_SECONDS`
  (new, default 30 minutes); each consecutive refusal of the same account
  doubles it, capped at `TWS_SEARCH_REFUSAL_LOCK_SECONDS` (default 6 hours):
  30 min, 1 h, 2 h, 4 h, 6 h, 6 h. A 2-minute X-wide error thus costs each
  account 30 minutes, and a limited account reaches 6 hours after a few probes.
  The count is stored in `accounts.db`, in the account's `stats` JSON as
  `{"__search_refusals__": {"SearchTimeline": n}}`; the request counters and the
  `Account` model skip it. It goes back to 0 when the account completes a
  search with timeline data. Saving a loaded `Account` (for example after a
  login) also resets it.
- CI tests Python 3.14.

## v0.22.0 - 2026-11-21

X stopped serving search to every account of a production pool on 2026-11-21
(the first six on 2026-11-05). The accounts stayed limited, and the 5-minute
hold sent each of them about 400 more refused searches in two hours. These
changes make each account look like one browser on one connection and stop
asking X for search once it refused an account.

### Changed

- An account's own `proxy` now wins over the API `proxy` and `TWS_PROXY`, for
  API requests and for the x-client-transaction-id page fetch. Before, a
  shared `TWS_PROXY` overrode every account, so all accounts left through one
  gateway. Accounts without their own proxy still use the API proxy, then
  `TWS_PROXY`.
- SearchTimeline is sent as GET, like the x.com web client, instead of POST.
  Upstream declined the POST route as easier to detect
  ([#368](https://github.com/vladkens/twscrape/pull/368)).
- A refused search quarantines the account for search: HTTP 200 with
  `(-1) Internal server error` and no data, or HTTP 404 after three fresh
  x-client-transaction-ids. The account gets a SearchTimeline lock for
  `TWS_SEARCH_REFUSAL_LOCK_SECONDS` (default 6 hours) instead of 5 minutes and
  is not released when every account fails. The request moves to a free
  account; without one, or after three refused accounts, it raises
  `SearchRefusedError` (a `ServiceUnavailableError`). Each refused account is
  asked once per request. Other transient errors keep their behavior.
- `get_for_queue_or_wait` gives up at once when the earliest account comes back
  later than the wait could last and later than an in-use account's 15-minute
  placeholder, for example when every account is quarantined from search.
  Before, each request waited out its full timeout.

- The x-client-transaction-id animation key now matches Chromium: colour
  channels are clamped to 0..255, the easing is solved like Chromium's
  `gfx::CubicBezier`, matrix entries are rounded from their printed form, and
  the frame time is rounded to tens as X's script does. Before, 441 of 1000
  browser-recorded keys diverged (at least 4.9% of random keys printed a channel
  above 255), and X answers such ids with an empty 404. Ported from
  [Lqm1/x-client-transaction-id#26](https://github.com/Lqm1/x-client-transaction-id/pull/26);
  `tests/browser_capture/xtid` holds the Apache-2.0 vectors of
  [anatolykoptev/go-twitter](https://github.com/anatolykoptev/go-twitter).
- The signing indices are also found in X's hashed x-web build: static imports
  are followed from the page scripts (2 levels, 32 chunks) to the chunk loaded
  with `import(x).then(m => m.default())`. A chunk needs at least two
  `(a[N], 16)` indices to count, so an unrelated chunk with one match is not
  taken. Adapted from [vladkens/twscrape#380](https://github.com/vladkens/twscrape/pull/380).
- Before a search 404 starts the quarantine, one signed control read
  (UserByScreenName) checks that the account still reads. If it fails too, the
  account cools down for 30 minutes (past the 15-minute wait horizon) and the
  request fails as before. X does not check the transaction id on this read
  (measured 2026-11-21), so it does not detect a broken signature.
- SearchTimeline sends the web client's variables in its order
  (`withGrokTranslatedBio` true for Top and People only,
  `withQuickPromoteEligibilityTweetFields`), exactly the feature switches the
  web client sent on 2026-11-20 (fa0311/twitter-openapi#147) and no
  `fieldToggles`. Other operations keep `GQL_FEATURES`.

### Added

- Optional browser fingerprint: `API(impersonate="chrome")` or
  `TWS_IMPERSONATE=chrome` sends requests through curl-cffi with that browser's
  TLS and HTTP/2 fingerprint while twscrape keeps its httpx client. The browser
  profile sets the user agent and client hints; the stored account user agent
  is not sent. API calls (`/i/api/`, `/graphql/`, `/1.1/`) carry the web
  client's fetch headers (`accept: */*`, `sec-fetch-mode: cors`,
  `sec-fetch-dest: empty`, `sec-fetch-site`, `priority: u=1, i`, the search page
  as referer for SearchTimeline, `origin` on POST) instead of the profile's
  page-load headers. Selectively adapts the idea of upstream
  [#363](https://github.com/vladkens/twscrape/pull/363). New dependency:
  `curl-cffi>=0.16.3`.

## v0.21.3 - 2026-11-09

### Fixed

- Move a search to a free account after a temporary X failure and hold the
  failing account for search for five minutes. X answered SearchTimeline for
  some accounts with HTTP 200 and `(-1) Internal server error` while other
  accounts worked; the request retried the refused account until it failed.
  Without a free account, the request still retries the current one. If every
  account it tried fails, the failure is X-wide: the request releases those
  accounts and raises after the existing three requests. Other operations keep
  retrying the same account.
- Do not yield tweets that X only embeds as the quote of another result. A
  quoted tweet that has its own timeline entry is still yielded. Search,
  timelines and lists return fewer items: in the recorded search fixture 10
  instead of 11. Selectively adapts the parser part of upstream
  [#338](https://github.com/vladkens/twscrape/pull/338).

Changes: [PR #26](https://github.com/alexander-schneider/twscrape/pull/26) and
[PR #27](https://github.com/alexander-schneider/twscrape/pull/27).

## v0.21.2 - 2026-11-09

### Fixed

- Refresh SearchTimeline and TweetDetail operation IDs from upstream v0.21.0.
- Cool and rotate rate-limited accounts when response headers are missing or
  expired. Preserve usable data and keep accounts active after HTTP 429.
- Deactivate suspended accounts reported with code 64 and continue with the
  next account. Selectively adapts upstream
  [#364](https://github.com/vladkens/twscrape/pull/364).
- Honor explicit suspension and access-denied errors before quota headers.
  Preserve successful request counts atomically when deactivating an account.
- Retry transient GraphQL errors behind empty nested object wrappers instead
  of treating them as successful empty results. Persistent failures raise after
  the existing retry limit, preserving results already yielded.

Changes: [PR #24](https://github.com/alexander-schneider/twscrape/pull/24).

## v0.21.1 - 2026-10-28

### Fixed

- Propagate aborted requests and transaction-ID parsing failures through raw and
  parsed API methods instead of returning empty results. Export `AbortReqError`
  and `XClIdParseError`, and exit the CLI with code 1 on these failures while
  preserving earlier output. Selectively adapts request failure propagation from
  upstream [#347](https://github.com/vladkens/twscrape/pull/347).

## v0.21.0 - 2026-10-25

### Fixed

- Preserve complete user profiles when X repeats them as partial copies.
- Keep tweets with missing author profiles, including retweets and quotes,
  without discarding known handles or reply references. Use valid ID-based URLs
  when a handle is unavailable.
- Count unique parsed results for search limits and stop after three consecutive
  pages without new parsed results.
- Retry transient GraphQL errors whose direct data fields are empty.

### Maintenance

- Shorten the fork README and move local development, live checks and release
  instructions into a separate guide.
- Correct account, proxy and limit examples and ignore generated development
  files.

Changes: [PR #18](https://github.com/alexander-schneider/twscrape/pull/18).
Author-profile fixes adapt upstream [#344](https://github.com/vladkens/twscrape/pull/344)
and [#345](https://github.com/vladkens/twscrape/pull/345).

## v0.20.1 - 2026-09-01

### Added

- Add cookie-only account creation and session refresh through the API and CLI
  while preserving existing credentials, proxy settings, statistics, and locks.
- Add configurable, bounded account waiting with `wait_timeout` and
  `wait_interval`.

### Fixed

- Update existing X GraphQL operation IDs to upstream v0.20.1 and parse current
  user-profile fields, including responses without the legacy profile key.
- Stop repeated pagination cursors and pages without dropping a newly fetched
  page.
- Retry all `httpx` transport errors and LoadShed responses with bounded backoff
  before cooling or rotating accounts.
- Preserve usable GraphQL data alongside fully parsed warnings, while failing
  closed on malformed or unknown error payloads without trusted data.

## v0.19.9 - 2026-08-29

- Keep accounts active after ambiguous JSON HTTP 403 responses and cool only the
  affected queue before rotating. Explicit authentication and access-control
  errors still deactivate the account.

## v0.19.8 - 2026-07-29

### Fixed

- Update X GraphQL operation IDs to the current upstream v0.19.2 values.
- Support current `x-web`/Vite signing bundles and classify transaction-ID
  account and parser failures separately for safe account rotation.
- Require complete `auth_token` and `ct0` cookie sessions before activating an
  account.
- Avoid emitting nested retweet originals as duplicate top-level tweets while
  preserving originals that have explicit timeline entries.

### Maintenance

- Keep CI on the Ruff 0.15 rule defaults until the expanded Ruff 0.16 rules are
  adopted explicitly.

## v0.19.7 - 2026-07-19

### Fixed

- Treat X `DeadlineExceeded` responses as transient backend failures instead of
  cooling healthy accounts for 15 minutes.

## v0.19.6 - 2026-06-11

### Fixed

- Retry transient X API failures without cooling healthy accounts as unknown
  errors.
- Use account metadata and verified X assets when generating client transaction
  IDs.

## v0.19.5 - 2026-05-28

### Fixed

- Reconcile the fork with upstream v0.18.1 X compatibility fixes for current
  GraphQL payload shapes, including `legacy = null` tweets/users and moved user
  fields.
- Treat `Dependency: Unspecified` as a transient X backend failure.
- Continue SearchTimeline pagination past bounded empty pages while preserving
  repeated cursor/page stall protection.
- Harden current-shape user/tweet flattening against malformed nested fields.

## v0.19.4 - 2026-05-20

### Fixed

- Resolve X client transaction ID script URLs from numeric chunk name/hash maps
  when `ondemand.s` is no longer exposed as a direct mapping.

## v0.19.3 - 2026-04-18

### Fixed

- Parse X `poll_choice_images` card names as `PollCard` instead of logging them
  as unknown card types.
- Treat known transient X GraphQL errors (`ServiceUnavailable`, `Internal server
  error`, and `Timeout: Unspecified`) as typed `ServiceUnavailableError`
  failures without cooling healthy accounts as unknown API failures.
