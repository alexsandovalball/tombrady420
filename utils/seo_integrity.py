"""Pure public-metadata policy and bounded staff inspection summaries."""
import hashlib
import json
from urllib.parse import urlsplit


def _origin(url):
    try:
        value = urlsplit(str(url or ""))
        if value.scheme not in ("http", "https") or not value.hostname or value.username or value.password:
            return None
        return value.scheme.lower(), value.hostname.lower(), value.port
    except (TypeError, ValueError):
        return None


def _url_key(url):
    """Compare canonical targets without silently dropping path/query distinctions."""
    try:
        parts = urlsplit(str(url or ""))
        origin = _origin(url)
        return (*origin, parts.path or "/", parts.query) if origin and not parts.fragment else None
    except (TypeError, ValueError):
        return None


def prepare_public_metadata(context, storefront_origin, safe_jsonld):
    """Never promote a page already marked noindex; suppress contradictory markup."""
    ctx = dict(context)
    canonical = ctx.get("seo_url") or ""
    origin = _origin(storefront_origin)
    canonical_key = _url_key(canonical)
    valid = bool(origin and canonical_key and canonical_key[:3] == origin)
    directives = {
        token.strip().lower()
        for field in ("seo_robots", "seo_googlebot")
        for token in str(ctx.get(field) or "").split(",")
    }
    noindex = not valid or bool(directives & {"noindex", "none"})
    if not valid:
        ctx["seo_url"] = ""
    if noindex:
        robots = "noindex, nofollow" if directives & {"nofollow", "none"} else "noindex, follow"
        ctx.update(seo_robots=robots, seo_googlebot=robots, seo_alternates=[], seo_schema="")
    else:
        alternates = {}
        for row in ctx.get("seo_alternates") or []:
            if not isinstance(row, dict):
                continue
            lang, href = row.get("language"), row.get("href")
            key = _url_key(href)
            if isinstance(lang, str) and lang and key and key[:3] == origin:
                alternates.setdefault(lang, {"language": lang, "href": href})
        self_link = alternates.get(ctx.get("seo_lang"))
        ctx["seo_alternates"] = list(alternates.values()) if self_link and _url_key(self_link["href"]) == canonical_key else []
        if "seo_schema" in ctx:
            schema = safe_jsonld(ctx["seo_schema"])
            ctx["seo_schema"] = "" if schema in ("{}", "[]") else schema
    # Include the actual normalized head in every public page cache key.
    fields = {key: ctx.get(key) for key in (
        "seo_url", "seo_title", "seo_desc", "seo_image", "seo_lang", "seo_locale",
        "seo_robots", "seo_googlebot", "seo_alternates", "seo_schema", "description_lines",
    )}
    digest = hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    return ctx, digest


def inspection_summary(urls, results):
    """Classify usable inspection evidence separately from unavailable samples."""
    expected = dict.fromkeys(urls)
    found = {item.get("url"): item for item in results if isinstance(item, dict) and item.get("url") in expected}
    counts = dict(requested=len(expected), inspected=0, indexed=0, issues=0,
                  canonical_mismatches=0, soft_404s=0, server_errors=0, blocked=0, failed=0)
    issues = []
    for url in expected:
        item = found.get(url) or {}
        verdict = str(item.get("verdict") or "")
        error = str(item.get("error") or "")[:300]
        if error or not verdict:
            counts["failed"] += 1
            issues.append({"url": url, "error": error or "No usable inspection result"})
            continue
        counts["inspected"] += 1
        fetch = str(item.get("page_fetch_state") or "")
        robots, indexing = item.get("robots_txt_state"), str(item.get("indexing_state") or "")
        declared, chosen = str(item.get("user_canonical") or ""), str(item.get("google_canonical") or "")
        declared_key, chosen_key = _url_key(declared), _url_key(chosen)
        mismatch = bool(declared_key and chosen_key and declared_key != chosen_key)
        blocked = robots == "DISALLOWED" or indexing.startswith("BLOCKED_")
        counts["indexed"] += verdict == "PASS"
        counts["canonical_mismatches"] += mismatch
        counts["soft_404s"] += fetch == "SOFT_404"
        counts["server_errors"] += fetch == "SERVER_ERROR"
        counts["blocked"] += blocked
        if verdict != "PASS" or fetch not in ("", "SUCCESSFUL") or blocked or mismatch:
            issues.append(dict(url=url, verdict=verdict, coverage=item.get("coverage_state"), fetch=fetch,
                canonical_mismatch=mismatch, declared_canonical=declared[:512], google_canonical=chosen[:512],
                last_crawl_time=str(item.get("last_crawl_time") or ""), robots=robots, indexing_state=indexing))
            counts["issues"] += 1
    counts["status"] = "partial" if counts["inspected"] and counts["failed"] else (
        "unavailable" if counts["failed"] else "ok")
    return counts, issues


def add_inspection_history(raw, summary, attempted_at):
    try:
        history = json.loads(raw or "[]")
    except (TypeError, ValueError):
        history = []
    if not isinstance(history, list):
        history = []
    clean = [row for row in history if isinstance(row, dict) and row.get("at") != attempted_at]
    return ([{"at": attempted_at, **summary}] + clean)[:7]
