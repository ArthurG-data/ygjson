"""Yugipedia's set pages as wikitext, cached under .cache/yugipedia (never committed), and the set infobox parsed.

Pages are fetched through the MediaWiki API (`action=query&prop=revisions&rvprop=content&rvslots=main`, formatversion 2)
and stored one JSON object per page: `page_<pageid>.json` for a page asked for by id (up to 50 ids per request),
`title_<slug of the title>-<first 10 hex digits of the sha1 of the exact title>.json` for one asked for by title
(one at a time, or up to 50 per request through pages_by_title; the hash keeps titles that differ only in case or
punctuation apart; an older `title_<slug>.json` is still read when it holds this exact title, or the page a redirect in
LEGACY_REDIRECTS leads to). A page that does not exist is cached as a marker (`{"missing": true, ...}`), so it is asked
for once. A cached file is never fetched again unless it is refreshed (refresh=True, or the title in pages_by_title's
`refresh`), or holds neither a marker nor a page with its wikitext (not valid JSON, or a page without its revisions).
Requests go through fetch.get_json, one second apart, with the project's User-Agent and maxlag=MAXLAG_S, as Yugipedia
asks; a maxlag reply is asked again after its Retry-After, and any other API error raises fetch.FetchError.

`infobox(wikitext)` parses the first `{{Infobox set ...}}` template into {key: value} with the markup stripped, and
`parse_date` turns a release date into an ISO date. A date given to the month only is put on the 1st of the month.
`english_editions(wikitext)` reads the editions of the English card galleries a set page links.
`limitation_lists(title)` follows a Forbidden & Limited list page's `next` links and parses each `{{Limitation list}}`.
"""
from __future__ import annotations

import datetime
import hashlib
import html
import json
import re
import urllib.parse
from collections.abc import Container, Iterable, Mapping
from pathlib import Path
from typing import Any

import fetch
import ygjson

API = "https://yugipedia.com/api.php"
FETCH_DELAY_S = 1.0
MAXLAG_S = 5
BATCH = 50
DEFAULT_CACHE = Path(__file__).resolve().parents[1] / ".cache" / "yugipedia"

# The redirects that an older slug-only cache file holds the target of, for titles today's data asks for. Such a file
# names only the slug of the title asked for, so a redirect's target is read for its title only when listed here
# exactly; any other is fetched again. A cache made since titles were hashed never needs this.
LEGACY_REDIRECTS = {
    "Magic Ruler": "Spell Ruler",
    "Yu-Gi-Oh! 5D's Stardust Accelerator promotional cards":
        "Yu-Gi-Oh! 5D's World Championship 2009: Stardust Accelerator promotional cards",
}


def _check(data: Any, headers: Mapping[str, str], key: str = "pages") -> None:
    """Ask again on maxlag; refuse any other API error, or a reply without its query."""
    error = data.get("error") if isinstance(data, dict) else None
    if error:
        code, info = error.get("code"), error.get("info")
        if code == "maxlag":
            raise fetch.Retry(f"maxlag: {info}", fetch.retry_after(headers.get("Retry-After")) or float(MAXLAG_S))
        raise fetch.Refuse(f"MediaWiki error {code}: {info}")
    if not isinstance(data, dict) or key not in data.get("query", {}):
        raise fetch.Refuse(f"the reply holds no query.{key}")


def _query(params: dict[str, str]) -> dict:
    """One API request, at least FETCH_DELAY_S after the previous one."""
    base = {"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "format": "json",
            "formatversion": "2", "redirects": "1", "maxlag": str(MAXLAG_S)}
    url = API + "?" + urllib.parse.urlencode({**base, **params})
    return fetch.get_json(url, delay=FETCH_DELAY_S, check=_check)[1]


def _allpages_query(params: dict[str, str]) -> dict:
    """One list=allpages API request, at least FETCH_DELAY_S after the previous one."""
    base = {"action": "query", "list": "allpages", "aplimit": "500", "apfilterredir": "nonredirects",
            "format": "json", "formatversion": "2", "maxlag": str(MAXLAG_S)}
    url = API + "?" + urllib.parse.urlencode({**base, **params})
    return fetch.get_json(url, delay=FETCH_DELAY_S, check=lambda d, h: _check(d, h, "allpages"))[1]


def _cached(path: Path) -> bool:
    """Whether `path` holds a missing marker or a page with its wikitext. Anything else is fetched again: a file that
    is not valid JSON, or a page a reply gave without its revisions, which wikitext() could never read (the cache
    outlives a failed run, so such a page would fail every later one)."""
    page = fetch.read_json(path)
    if not isinstance(page, dict):
        return False
    if page.get("missing"):
        return True
    try:
        wikitext(page)
    except (KeyError, IndexError, TypeError):
        return False
    return True


def _read(path: Path) -> dict | None:
    """The cached object, or None when it is absent or is a missing-page marker."""
    page = fetch.read_json(path)
    return None if not isinstance(page, dict) or page.get("missing") else page


def _write(path: Path, page: dict) -> None:
    fetch.write_atomic(path, json.dumps(page, ensure_ascii=False, sort_keys=True) + "\n")


def pages_by_id(pageids: Iterable[int], cache: Path = DEFAULT_CACHE, refresh: bool = False) -> dict[int, dict | None]:
    """{pageid: page object or None (the page does not exist)}, fetching the ids not yet cached 50 per request."""
    ids = list(dict.fromkeys(int(i) for i in pageids))
    todo = [i for i in ids if refresh or not _cached(cache / f"page_{i}.json")]
    for start in range(0, len(todo), BATCH):
        chunk = todo[start:start + BATCH]
        found = {p["pageid"]: p for p in _query({"pageids": "|".join(map(str, chunk))})["query"]["pages"]
                 if not p.get("missing") and "pageid" in p}
        for i in chunk:
            _write(cache / f"page_{i}.json", found.get(i) or {"missing": True, "pageid": i})
    return {i: _read(cache / f"page_{i}.json") for i in ids}


def page_by_id(pageid: int, cache: Path = DEFAULT_CACHE, refresh: bool = False) -> dict | None:
    """The page object ({pageid, title, revisions: [...]}) or None when the page does not exist."""
    return pages_by_id([pageid], cache, refresh)[int(pageid)]


def title_path(title: str, cache: Path) -> Path:
    """The cache file of a title: the hashed name, unless only an older slug-only file exists and it was cached for
    this title: its page, or its missing marker, carries this exact title, or the one LEGACY_REDIRECTS says this title
    redirects to. Any other such file is left alone, and the title is fetched again."""
    slug = ygjson.slugify(title)
    digest = hashlib.sha1(title.encode("utf-8")).hexdigest()[:10]
    if len(slug) > 105:
        return cache / f"title_{slug[:105].rstrip('-')}-{digest}.json"
    path = cache / f"title_{slug}-{digest}.json"
    legacy = cache / f"title_{slug}.json"
    if not path.exists() and legacy.exists():
        cached = (fetch.read_json(legacy) or {}).get("title")
        if cached is not None and cached in (title, LEGACY_REDIRECTS.get(title)):
            return legacy
    return path


def page_by_title(title: str, cache: Path = DEFAULT_CACHE, refresh: bool = False) -> dict | None:
    """The page with this exact title (a redirect is followed), or None; a missing title is cached and not asked twice
    unless refresh=True."""
    path = title_path(title, cache)
    if refresh or not _cached(path):
        pages = _query({"titles": title})["query"]["pages"]
        page = next((p for p in pages if not p.get("missing") and "pageid" in p), None)
        _write(path, page or {"missing": True, "title": title})
    return _read(path)


def pages_by_title(titles: Iterable[str], cache: Path = DEFAULT_CACHE,
                   refresh: Container[str] = ()) -> dict[str, dict | None]:
    """{title: page object or None (the page does not exist)}, the titles not yet cached, or in `refresh`, fetched 50
    per request into the files page_by_title reads (title_path). The reply names a page by its final title, so each
    title asked for is followed through the reply's `normalized` and `redirects` to its page; a missing page is cached
    as a marker, as page_by_title caches one."""
    asked = list(dict.fromkeys(titles))
    todo = [t for t in asked if t in refresh or not _cached(title_path(t, cache))]
    for start in range(0, len(todo), BATCH):
        chunk = todo[start:start + BATCH]
        query = _query({"titles": "|".join(chunk)})["query"]
        moved = {m["from"]: m["to"] for key in ("normalized", "redirects") for m in query.get(key) or []}
        found = {p["title"]: p for p in query["pages"] if not p.get("missing") and "pageid" in p}
        for t in chunk:
            final = moved.get(t, t)
            final = moved.get(final, final)  # a normalised title can still be a redirect
            _write(title_path(t, cache), found.get(final) or {"missing": True, "title": t})
    return {t: _read(title_path(t, cache)) for t in asked}


def allpages(namespace: int, cache: Path = DEFAULT_CACHE, refresh: bool = False) -> list[str]:
    """Every non-redirect page title in MediaWiki `namespace`, cached under `allpages_<namespace>.json`."""
    path = cache / f"allpages_{int(namespace)}.json"
    if not refresh and isinstance(cached := fetch.read_json(path), dict) and isinstance(cached.get("titles"), list):
        return cached["titles"]
    titles: list[str] = []
    cont: str | None = None
    while True:
        params = {"apnamespace": str(int(namespace))}
        if cont is not None:
            params["apcontinue"] = cont
        reply = _allpages_query(params)
        titles.extend(p["title"] for p in reply["query"]["allpages"] if "title" in p)
        cont = (reply.get("continue") or {}).get("apcontinue")
        if cont is None:
            break
    titles = list(dict.fromkeys(titles))
    _write(path, {"namespace": int(namespace), "titles": titles})
    return titles


def _category_query(params: dict[str, str]) -> dict:
    """One list=categorymembers API request, at least FETCH_DELAY_S after the previous one."""
    base = {"action": "query", "list": "categorymembers", "cmtype": "page", "cmprop": "ids|title", "cmlimit": "500",
            "format": "json", "formatversion": "2", "maxlag": str(MAXLAG_S)}
    url = API + "?" + urllib.parse.urlencode({**base, **params})
    return fetch.get_json(url, delay=FETCH_DELAY_S, check=lambda d, h: _check(d, h, "categorymembers"))[1]


def category_members(category: str, cache: Path = DEFAULT_CACHE, refresh: bool = False) -> list[dict]:
    """Every main-space page (`{pageid, title}`) in `Category:<category>`, cached under `category_<slug>.json`."""
    name = category.removeprefix("Category:")
    path = cache / f"category_{ygjson.slugify(name)}.json"
    if not refresh and isinstance(cached := fetch.read_json(path), dict) and isinstance(cached.get("members"), list):
        return cached["members"]
    members: list[dict] = []
    seen: set[int] = set()
    cont: str | None = None
    while True:
        params = {"cmtitle": f"Category:{name}"}
        if cont is not None:
            params["cmcontinue"] = cont
        reply = _category_query(params)
        for m in reply["query"]["categorymembers"]:
            pid = m.get("pageid")
            title = m.get("title")
            if isinstance(pid, int) and isinstance(title, str) and pid not in seen:
                seen.add(pid)
                members.append({"pageid": pid, "title": title})
        cont = (reply.get("continue") or {}).get("cmcontinue")
        if cont is None:
            break
    members.sort(key=lambda m: m["title"])
    _write(path, {"category": name, "members": members})
    return members


def _ask_query(query: str) -> dict:
    """One Semantic MediaWiki action=ask request, at least FETCH_DELAY_S after the previous one."""
    url = API + "?" + urllib.parse.urlencode({"action": "ask", "query": query, "format": "json",
                                              "maxlag": str(MAXLAG_S)})
    return fetch.get_json(url, delay=FETCH_DELAY_S, check=lambda d, h: _check(d, h, "results"))[1]


def ask_all(query: str, cache_name: str, cache: Path = DEFAULT_CACHE, refresh: bool = False,
            limit: int = 500, *, keyset_prop: str | None = None) -> dict[str, dict]:
    """Run a paginated Semantic MediaWiki `action=ask` query, cached under `ask_<cache_name>.json`.
    Pass `keyset_prop` (an integer SMW property such as `"Database ID"`) for result sets over 5,000 rows so
    pagination steps by `[[<prop>::><cursor>]]|sort=<prop>|order=asc` and avoids SMW's offset cap."""
    path = cache / f"ask_{cache_name}.json"
    if not refresh and isinstance(cached := fetch.read_json(path), dict) and isinstance(cached.get("results"), dict):
        return cached["results"]
    results: dict[str, dict] = {}
    if keyset_prop is not None:
        base, sep, printouts = query.partition("|")
        tail = f"|{printouts}" if sep else ""
        cursor = 0
        while True:
            q = f"{base}[[{keyset_prop}::>{cursor}]]{tail}|sort={keyset_prop}|order=asc|limit={limit}"
            reply = _ask_query(q)
            page_results = reply["query"]["results"]
            if not isinstance(page_results, dict) or not page_results:
                break
            before = len(results)
            results.update(page_results)
            vals = [
                int(v)
                for entry in page_results.values()
                for v in ((entry.get("printouts") or {}).get(keyset_prop) or [])
                if isinstance(v, int) or (isinstance(v, str) and v.isdigit())
            ]
            if len(page_results) < limit or not vals:
                break
            max_val = max(vals)
            if max_val > cursor:
                cursor = max_val
            elif len(results) > before:
                cursor += 1
            else:
                break
    else:
        offset = 0
        while True:
            reply = _ask_query(f"{query}|limit={limit}|offset={offset}")
            page_results = reply["query"]["results"]
            if isinstance(page_results, dict):
                results.update(page_results)
            next_offset = reply.get("query-continue-offset")
            if not isinstance(next_offset, int) or next_offset <= offset:
                break
            offset = next_offset
    _write(path, {"query": query, "results": results})
    return results


def _images_query(params: dict[str, str]) -> dict:
    """One prop=images API request, at least FETCH_DELAY_S after the previous one."""
    base = {"action": "query", "prop": "images", "imlimit": "500", "format": "json",
            "formatversion": "2", "redirects": "1", "maxlag": str(MAXLAG_S)}
    url = API + "?" + urllib.parse.urlencode({**base, **params})
    return fetch.get_json(url, delay=FETCH_DELAY_S, check=_check)[1]


def _check_optional_pages(data: Any, headers: Mapping[str, str]) -> None:
    """Like _check, but allows a valid empty generator reply (`batchcomplete` with no `query`)."""
    error = data.get("error") if isinstance(data, dict) else None
    if error:
        code, info = error.get("code"), error.get("info")
        if code == "maxlag":
            raise fetch.Retry(f"maxlag: {info}", fetch.retry_after(headers.get("Retry-After")) or float(MAXLAG_S))
        raise fetch.Refuse(f"MediaWiki error {code}: {info}")
    if not isinstance(data, dict) or ("query" not in data and not data.get("batchcomplete")):
        raise fetch.Refuse("the reply holds neither query nor batchcomplete")


GALLERY_VERIFY_VERSION = 2


def _existing_images_query(params: dict[str, str]) -> dict:
    """One generator=images&prop=imageinfo API request to distinguish uploaded files from redlinks/stubs."""
    base = {"action": "query", "generator": "images", "gimlimit": "500", "prop": "imageinfo", "iiprop": "",
            "format": "json", "formatversion": "2", "redirects": "1", "maxlag": str(MAXLAG_S)}
    url = API + "?" + urllib.parse.urlencode({**base, **params})
    return fetch.get_json(url, delay=FETCH_DELAY_S, check=_check_optional_pages)[1]


def _existing_gallery_files(chunk: list[str]) -> set[str]:
    """Return the set of locally uploaded, non-redirect filenames (without `File:` prefix) across `chunk`."""
    if not chunk:
        return set()
    existing: set[str] = set()
    cont: str | None = None
    while True:
        params = {"titles": "|".join(chunk)}
        if cont is not None:
            params["gimcontinue"] = cont
        reply = _existing_images_query(params)
        for p in (reply.get("query") or {}).get("pages") or []:
            if p.get("missing") or p.get("redirect"):
                continue
            if p.get("imagerepository") != "local" or not p.get("imageinfo"):
                continue
            fname = p.get("title", "")
            if fname:
                existing.add(re.sub(r"^(?:file|image):", "", fname, flags=re.IGNORECASE))
        cont = (reply.get("continue") or {}).get("gimcontinue")
        if cont is None:
            break
    return existing


def gallery_path(title: str, cache: Path) -> Path:
    """The cache file for a page's MediaWiki image list: `gallery_<slug>-<sha1[:10]>.json`."""
    slug = ygjson.slugify(title)
    digest = hashlib.sha1(title.encode("utf-8")).hexdigest()[:10]
    if len(slug) > 105:
        slug = slug[:105].rstrip("-")
    return cache / f"gallery_{slug}-{digest}.json"


def _gallery_cached(path: Path) -> bool:
    doc = fetch.read_json(path)
    if not isinstance(doc, dict):
        return False
    if doc.get("missing"):
        return True
    return isinstance(doc.get("images"), list) and doc.get("verified") == GALLERY_VERIFY_VERSION


def _read_gallery(path: Path) -> list[str] | None:
    doc = fetch.read_json(path)
    if not isinstance(doc, dict) or doc.get("missing"):
        return None
    imgs = doc.get("images")
    return imgs if isinstance(imgs, list) else None


def gallery_images(titles: Iterable[str], cache: Path = DEFAULT_CACHE,
                   refresh: Container[str] = ()) -> dict[str, list[str] | None]:
    """{title: list of uploaded filenames (without `File:` prefix) or None when missing}, fetched via prop=images
    and verified against generator=images&prop=imageinfo (excluding redlinks and file description stubs without an
    uploaded binary) in batches of BATCH titles, cached under `gallery_*.json`."""
    asked = list(dict.fromkeys(titles))
    todo = [t for t in asked if t in refresh or not _gallery_cached(gallery_path(t, cache))]
    for start in range(0, len(todo), BATCH):
        chunk = todo[start:start + BATCH]
        # Reuse unverified cached image lists when not refreshing, so only existence verification is queried.
        unfetched: list[str] = []
        cached_raw: dict[str, tuple[str, list[str]]] = {}
        for t in chunk:
            doc = fetch.read_json(gallery_path(t, cache)) if t not in refresh else None
            if isinstance(doc, dict) and not doc.get("missing") and isinstance(doc.get("images"), list):
                cached_raw[t] = (str(doc.get("title") or t), doc["images"])
            else:
                unfetched.append(t)

        moved: dict[str, str] = {}
        present: dict[str, list[str]] = {}
        if unfetched:
            cont: str | None = None
            while True:
                params = {"titles": "|".join(unfetched)}
                if cont is not None:
                    params["imcontinue"] = cont
                reply = _images_query(params)
                query = reply["query"]
                for key in ("normalized", "redirects"):
                    for m in query.get(key) or []:
                        moved[m["from"]] = m["to"]
                for p in query["pages"]:
                    if p.get("missing") or "pageid" not in p:
                        continue
                    bucket = present.setdefault(p["title"], [])
                    for im in p.get("images") or []:
                        fname = im.get("title", "")
                        if fname:
                            bucket.append(re.sub(r"^(?:file|image):", "", fname, flags=re.IGNORECASE))
                cont = (reply.get("continue") or {}).get("imcontinue")
                if cont is None:
                    break

        to_verify = [t for t in chunk if t not in cached_raw or cached_raw[t][1]]
        existing = _existing_gallery_files(to_verify)
        for t in chunk:
            if t in cached_raw:
                final, raw_imgs = cached_raw[t]
                verified = sorted({f for f in raw_imgs if f in existing}) if raw_imgs else []
                _write(gallery_path(t, cache),
                       {"title": final, "images": verified, "verified": GALLERY_VERIFY_VERSION})
                continue
            final = moved.get(t, t)
            final = moved.get(final, final)
            if final in present:
                verified = sorted({f for f in present[final] if f in existing})
                _write(gallery_path(t, cache),
                       {"title": final, "images": verified, "verified": GALLERY_VERIFY_VERSION})
            else:
                _write(gallery_path(t, cache), {"missing": True, "title": t})
    return {t: _read_gallery(gallery_path(t, cache)) for t in asked}


def img_url(name: str) -> str:
    """Direct Yugipedia CDN URL (`https://img.yugipedia.com/<h0>/<h01>/<rawurlencode(name)>`) matching MediaWiki's
    LocalRepo hash path for `name` (a `File:`/`Image:` prefix is stripped and spaces become underscores)."""
    clean_name = re.sub(r"^(?:file|image):", "", name.strip(), flags=re.IGNORECASE).replace(" ", "_")
    digest = hashlib.md5(clean_name.encode("utf-8")).hexdigest()
    return f"https://img.yugipedia.com/{digest[0]}/{digest[:2]}/{urllib.parse.quote(clean_name, safe='-._~')}"


def wikitext(page: dict) -> str:
    return page["revisions"][0]["slots"]["main"]["content"]


# --- infobox ---------------------------------------------------------------------------------------------------

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_OPEN = re.compile(r"\{\{\s*Infobox set\b", re.IGNORECASE)
_RUBY = re.compile(r"\{\{\s*Ruby\s*\|([^|{}]*)(?:\|[^{}]*)?\}\}", re.IGNORECASE)
_LINK = re.compile(r"\[\[([^\[\]]*)\]\]")
_REF = re.compile(r"<ref\b[^>]*?/>|<ref\b[^>]*>.*?</ref>", re.DOTALL | re.IGNORECASE)
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAG = re.compile(r"</?[A-Za-z][^>]*>")


def _link_text(m: re.Match) -> str:
    target = m.group(1)
    return target.rsplit("|", 1)[-1] if "|" in target else target


def strip_comments_and_refs(value: str) -> str:
    """Remove HTML comments and <ref>...</ref> tags (which may span multiple lines)."""
    return _REF.sub("", _COMMENT.sub("", value))


def clean(value: str) -> str:
    """Strip the markup from one infobox value: [[A|B]] -> B, [[A]] -> A, '' italics, {{Ruby|a|b}} -> a, <ref>, <br>
    (-> "; "), HTML tags. A bullet list ("* a\\n* b") becomes "a; b"."""
    value = strip_comments_and_refs(value)
    value = _BR.sub("; ", value)
    value = _RUBY.sub(r"\1", value)
    for _ in range(3):  # a link inside a link's label is rare; three passes cover it
        value = _LINK.sub(_link_text, value)
    value = value.replace("'''", "").replace("''", "")
    value = _TAG.sub("", value)
    lines = [ln.strip() for ln in value.strip().splitlines() if ln.strip()]
    if lines and all(ln.startswith("*") for ln in lines):
        lines = [ln.lstrip("*").strip() for ln in lines]
        return "; ".join(ln for ln in lines if ln)
    return " ".join(lines)


_RUBY_ANNO = re.compile(r"<(?:rp|rt)\b[^>]*>.*?</(?:rp|rt)>", re.DOTALL | re.IGNORECASE)


def clean_html(value: str) -> str:
    """Strip HTML ruby annotations (`<rp>`, `<rt>`) and remaining HTML tags from an SMW string, unescaping entities."""
    stripped = _TAG.sub("", _RUBY_ANNO.sub("", value))
    return " ".join(html.unescape(stripped).split())


def _template_body(text: str, opener: re.Pattern = _OPEN) -> str | None:
    """The text between the template `opener` matches and its matching `}}`, nested templates and links balanced."""
    m = opener.search(text)
    if not m:
        return None
    depth, i = 1, m.end()
    while i < len(text):
        if text.startswith("{{", i):
            depth, i = depth + 1, i + 2
        elif text.startswith("}}", i):
            depth, i = depth - 1, i + 2
            if depth == 0:
                return text[m.end():i - 2]
        else:
            i += 1
    return text[m.end():]  # unterminated: take the rest rather than lose the page


def _split_fields(body: str) -> list[str]:
    """Split on the `|` that sit outside any {{ }} and [[ ]]."""
    fields, depth, link, start, i = [], 0, 0, 0, 0
    while i < len(body):
        two = body[i:i + 2]
        if two == "{{":
            depth, i = depth + 1, i + 2
        elif two == "}}":
            depth, i = max(depth - 1, 0), i + 2
        elif two == "[[":
            link, i = link + 1, i + 2
        elif two == "]]":
            link, i = max(link - 1, 0), i + 2
        elif body[i] == "|" and depth == 0 and link == 0:
            fields.append(body[start:i])
            start, i = i + 1, i + 1
        else:
            i += 1
    fields.append(body[start:])
    return fields


def templates(text: str, opener: re.Pattern) -> list[list[str]]:
    """The fields of each template `opener` matches in `text`, in order, HTML comments dropped: its body split on the
    `|` outside nested templates and links (`_split_fields`), the first field being what follows the name."""
    text = _COMMENT.sub("", text)
    out, pos = [], 0
    while m := opener.search(text, pos):
        body = _template_body(text[m.start():], opener) or ""
        out.append(_split_fields(body))
        pos = m.end() + len(body) + 2
    return out


def infobox_raw(text: str) -> dict[str, str] | None:
    """The first {{Infobox set}} as {key: value} with the values as written, or None when the page has none. Keys are
    lower-cased and keep their slashes (`fr/de/it/sp_release_date`)."""
    body = _template_body(_COMMENT.sub("", text))
    if body is None:
        return None
    out: dict[str, str] = {}
    for field in _split_fields(body):
        key, eq, value = field.partition("=")
        key = key.strip().lower()
        if eq and key:
            out[key] = value.strip()
    return out


def infobox(text: str) -> dict[str, str] | None:
    """infobox_raw with every value cleaned (`clean`); an empty value is kept as ""."""
    raw = infobox_raw(text)
    return None if raw is None else {k: clean(v) for k, v in raw.items()}


def page_url(title: str) -> str:
    """The page's address, spaces as underscores and MediaWiki's safe characters left alone."""
    return "https://yugipedia.com/wiki/" + urllib.parse.quote(title.replace(" ", "_"), safe=";@$!*(),/~:")


def file_url(name: str) -> str:
    """Special:FilePath redirects to the image file called `name` (a File: prefix is dropped)."""
    name = re.sub(r"^(?:file|image):", "", name.strip(), flags=re.IGNORECASE)
    return "https://yugipedia.com/wiki/Special:FilePath/" + urllib.parse.quote(name.replace(" ", "_"), safe="")


# --- dates -----------------------------------------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(
    ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
     "december"), 1)}
_DATE_FULL = re.compile(r"^([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")
_DATE_MONTH = re.compile(r"^([A-Za-z]+)\.?,?\s+(\d{4})$")
_DATE_DMY = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\.?,?\s+(\d{4})$")


def parse_date(value: str | None) -> str | None:
    """"December 9, 2004" -> "2004-12-09"; "December 2002" -> "2002-12-01" (a month-only date goes to the 1st, the
    earliest day the text allows). None for an empty value, a bare year, or anything that is not a real date."""
    text = clean(value or "")
    if not text:
        return None
    if m := _DATE_FULL.match(text):
        month, day, year = m.group(1), m.group(2), m.group(3)
    elif m := _DATE_DMY.match(text):
        day, month, year = m.group(1), m.group(2), m.group(3)
    elif m := _DATE_MONTH.match(text):
        month, day, year = m.group(1), "1", m.group(2)
    else:
        return None
    number = _MONTHS.get(month.lower())
    if number is None:
        return None
    iso = f"{int(year):04d}-{number:02d}-{int(day):02d}"
    try:
        datetime.date.fromisoformat(iso)
    except ValueError:
        return None
    return iso


_ITALIC = re.compile(r"(?<!')''(?!')(.+?)(?<!')''(?!')")


def named_in(raw: str) -> list[str]:
    """The names an infobox value points at: its ''italic'' spans and the targets and labels of its [[links]], in
    order, without duplicates. `''Dark Crisis'' promotional cards` -> ["Dark Crisis"]."""
    names = [m.group(1) for m in _ITALIC.finditer(_COMMENT.sub("", raw))]
    for m in re.finditer(r"\[\[([^\[\]]*)\]\]", raw):
        names += [part.strip() for part in m.group(1).split("|")]
    return list(dict.fromkeys(clean(n) for n in names if n.strip()))


_GALLERY = re.compile(r"<gallery\b[^>]*>(.*?)</gallery>", re.DOTALL | re.IGNORECASE)
# A gallery caption names the region before its links: "English", "North American English", "Europe", or nothing when
# the link's label names it ("[[...|English]]"). Another language's caption ("French") never counts, even when a typo
# on the page links it to an English gallery.
_ENGLISH_CAPTION = re.compile(r"(?:(?:north america(?:n)?|europe(?:an)?|worldwide|oceanic)(?: english)?|english)?",
                              re.IGNORECASE)
# An English TCG region's card gallery, by its edition: TCG-EN, -NA, -EU or -AU, then 1E, UE or LE. Asian-English is
# OCG-AE, and a Duel Terminal list (TCG-EN-DT) names no edition.
_ENGLISH_GALLERY = re.compile(r"\(TCG-(?:EN|NA|EU|AU)-(1E|UE|LE)\)\s*(?:\||\]\])")
_GALLERY_EDITIONS = {"1E": "first", "UE": "unlimited", "LE": "limited"}


def english_editions(text: str) -> list[str]:
    """The editions a set page's galleries link an English card gallery for, in edition order (first, unlimited,
    limited): `English<br />[[Set Card Galleries:X (TCG-EN-1E)|1st Edition]]` -> ["first"]. Empty when no gallery
    line with an English or regional caption links one."""
    found = set()
    for gallery in _GALLERY.findall(_COMMENT.sub("", text)):
        for line in gallery.splitlines():
            _, bar, caption = line.partition("|")
            if not bar:
                continue
            region = re.split(r"<br|\[\[", caption, maxsplit=1, flags=re.IGNORECASE)[0].strip()
            if _ENGLISH_CAPTION.fullmatch(region):
                found |= {_GALLERY_EDITIONS[code] for code in _ENGLISH_GALLERY.findall(caption)}
    return [e for e in ("first", "unlimited", "limited") if e in found]


_LANGUAGE_GALLERIES: dict[str, tuple[re.Pattern[str], re.Pattern[str]]] = {
    lang: (
        re.compile(rf"(?:{caption})?", re.IGNORECASE),
        re.compile(rf"\(TCG-{region}-(1E|UE|LE)\)\s*(?:\||\]\])"),
    )
    for lang, (region, caption) in {
        "fr": ("FR", "french"),
        "de": ("DE", "german"),
        "it": ("IT", "italian"),
        "es": ("SP", "spanish"),
        "pt": ("PT", "portuguese"),
    }.items()
}


def language_editions(text: str, lang: str) -> list[str]:
    """The editions a set page's galleries link a card gallery for in `lang` (fr, de, it, es, pt), in edition order
    (first, unlimited, limited): `French<br />[[Set Card Galleries:X (TCG-FR-1E)|1st Edition]]` -> ["first"]. Empty
    when `lang` is not a Western TCG language or no gallery line with a matching caption links one."""
    spec = _LANGUAGE_GALLERIES.get(lang)
    if spec is None:
        return []
    caption_re, gallery_re = spec
    found = set()
    for gallery in _GALLERY.findall(_COMMENT.sub("", text)):
        for line in gallery.splitlines():
            _, bar, caption = line.partition("|")
            if not bar:
                continue
            region = re.split(r"<br|\[\[", caption, maxsplit=1, flags=re.IGNORECASE)[0].strip()
            if caption_re.fullmatch(region):
                found |= {_GALLERY_EDITIONS[code] for code in gallery_re.findall(caption)}
    return [e for e in ("first", "unlimited", "limited") if e in found]


# --- limitation lists ------------------------------------------------------------------------------------------

_OPEN_LIST = re.compile(r"\{\{\s*Limitation list\b", re.IGNORECASE)
_OPEN_INFOBOX_LIMITED = re.compile(r"\{\{\s*Infobox Limited list\b", re.IGNORECASE)
_OPEN_MD_LIST = re.compile(r"\{\{\s*Master Duel Limitation status list\b", re.IGNORECASE)
_LIST_SECTIONS = {
    "forbidden": "banned",
    "limited": "limited",
    "semi_limited": "semi_limited",
    "limited_1": "limited",
    "limited_2": "semi_limited",
    "limited_3": "legal",
    "no_longer_on_list": "legal",
}
_MD_STATUS = {
    "forbidden": "banned",
    "limited": "limited",
    "semi-limited": "semi_limited",
    "unlimited": "legal",
}
_LIST_FORMAT = "Advanced Format"
_SPEED_DUEL_FORMAT = "Speed Duel"
_MD_MEDIUM = "Yu-Gi-Oh! Master Duel"
MAX_DROPPED_SHARE = 0.25


def _template_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for field in _split_fields(body):
        key, eq, value = field.partition("=")
        if eq:
            fields[key.strip().lower()] = value.strip()
    return fields


def _full_date(raw: str) -> str | None:
    text = clean(raw)
    return parse_date(text) if _DATE_FULL.match(text) or _DATE_DMY.match(text) else None


def limitation_list(text: str) -> dict | None:
    """The page's {{Limitation list}} as {date, next, medium, format, statuses}: `date` is `start_date` in ISO form,
    `next` the title of the following list or None, `statuses` {card name: banned, limited, semi_limited or legal}.
    Handles both Advanced Format (`forbidden`, `limited`, `semi_limited`) and Speed Duel (`forbidden`, `limited_1`,
    `limited_2`, `limited_3`, `no_longer_on_list`). A line's `// note` is dropped.

    None when the page has no such template, when `start_date` is not a full date, or when required restriction
    sections are empty: a card a list leaves out is legal, so a partial list would move cards that did not change."""
    body = _template_body(_COMMENT.sub("", text), _OPEN_LIST)
    if body is None:
        return None
    fields = _template_fields(body)
    date = _full_date(fields.get("start_date", ""))
    fmt = clean(fields.get("format", ""))
    if date is None:
        return None
    if fmt == _SPEED_DUEL_FORMAT:
        if not fields.get("limited_1") or not fields.get("limited_2"):
            return None
    elif not fields.get("forbidden") or not fields.get("limited"):
        return None
    statuses: dict[str, str] = {}
    for section, status in _LIST_SECTIONS.items():
        for line in fields.get(section, "").splitlines():
            name = html.unescape(line.split("//")[0]).strip()
            if name:
                statuses[name] = status
    return {"date": date, "next": clean(fields.get("next", "")) or None, "medium": clean(fields.get("medium", "")),
            "format": fmt, "statuses": statuses}


def _restricted(statuses: Mapping[str, str]) -> set[str]:
    return {name for name, status in statuses.items() if status != "legal"}


def _follows(item: dict, medium: str, previous: dict | None, format_name: str = _LIST_FORMAT) -> bool:
    """Whether a page can be the list after `previous`: the same medium, the expected format (or none named for
    Advanced Format, since OCG pages leave `format` blank), a later date, and no more than MAX_DROPPED_SHARE of the
    previous list's restricted cards gone. A list leaves out every legal card, so a page cut short would move the rest
    to legal."""
    allowed_formats = ("", format_name) if format_name == _LIST_FORMAT else (format_name,)
    if item["medium"] != medium or item["format"] not in allowed_formats:
        return False
    if previous is None:
        return True
    prev_res = _restricted(previous["statuses"])
    dropped = prev_res - _restricted(item["statuses"])
    return item["date"] > previous["date"] and len(dropped) <= len(prev_res) * MAX_DROPPED_SHARE


def limitation_lists(first: str, medium: str, cache: Path = DEFAULT_CACHE, *,
                     format_name: str = _LIST_FORMAT) -> list[dict]:
    """Each `medium` list from the page titled `first` onward, oldest first, following `next`. A page with no `next` is
    asked for again, since it gains one when a new list comes out. The walk ends at a next page that is missing, that
    holds no readable list or that cannot follow the last one (see _follows), so a bad page holds back its list and
    those after it. ValueError when `first` itself holds no list of this medium."""
    lists: list[dict] = []
    title: str | None = first
    while title:
        parsed = _cached_list(title, cache, refresh=False)
        if parsed is None or parsed["next"] is None:
            parsed = _cached_list(title, cache, refresh=True)
        if parsed is None or not _follows(parsed, medium, lists[-1] if lists else None, format_name):
            break
        lists.append(parsed)
        title = parsed["next"]
    if not lists:
        raise ValueError(f"{first}: no limitation list")
    return lists


def _cached_list(title: str, cache: Path, refresh: bool) -> dict | None:
    page = page_by_title(title, cache, refresh=refresh)
    return limitation_list(wikitext(page)) if page else None


def master_duel_list(text: str) -> dict | None:
    """Parse a Master Duel list page (`{{Infobox Limited list}}` + `{{Master Duel Limitation status list}}`) into
    {date, next, medium, format, statuses}. None when required metadata or forbidden/limited entries are absent."""
    cleaned = _COMMENT.sub("", text)
    ib_body = _template_body(cleaned, _OPEN_INFOBOX_LIMITED)
    md_body = _template_body(cleaned, _OPEN_MD_LIST)
    if ib_body is None or md_body is None:
        return None
    ib = _template_fields(ib_body)
    md = _template_fields(md_body)
    medium = clean(ib.get("medium", ""))
    date = _full_date(ib.get("effective_date", "")) or _full_date(md.get("date", ""))
    if medium != _MD_MEDIUM or date is None:
        return None
    statuses: dict[str, str] = {}
    for line in md.get("cards", "").splitlines():
        head = html.unescape(line.split("//")[0]).strip()
        parts = [part.strip() for part in head.split(";")]
        if len(parts) < 2:
            continue
        name, raw_status = parts[0], parts[1]
        status = _MD_STATUS.get(raw_status.lower())
        if name and status is not None:
            statuses[name] = status
    vals = set(statuses.values())
    if "banned" not in vals or "limited" not in vals:
        return None
    return {"date": date, "next": clean(ib.get("next", "")) or None, "medium": medium,
            "format": "Master Duel", "statuses": statuses}


def master_duel_lists(first: str, cache: Path = DEFAULT_CACHE) -> list[dict]:
    """Every Master Duel list from `first` onward, oldest first, following `next` (refreshing only the last page)."""
    lists: list[dict] = []
    title: str | None = first
    while title:
        parsed = _cached_md_list(title, cache, refresh=False)
        if parsed is None or parsed["next"] is None:
            parsed = _cached_md_list(title, cache, refresh=True)
        if parsed is None or not _follows(parsed, _MD_MEDIUM, lists[-1] if lists else None, "Master Duel"):
            break
        lists.append(parsed)
        title = parsed["next"]
    if not lists:
        raise ValueError(f"{first}: no Master Duel limitation list")
    return lists


def _cached_md_list(title: str, cache: Path, refresh: bool) -> dict | None:
    page = page_by_title(title, cache, refresh=refresh)
    return master_duel_list(wikitext(page)) if page else None
