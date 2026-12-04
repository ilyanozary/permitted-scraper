"""Bounded, opt-in access to one explicitly authorized origin."""
import time
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError, sync_playwright
from protego import Protego

AGENT_TOKEN = "PermittedScraper"
USER_AGENT = AGENT_TOKEN + "/0.5"
STOP_CODES = {401, 403, 429}


class LiveError(RuntimeError):
    """Live collection could not proceed without relaxing its policy."""


def origin(value):
    try:
        split = urlsplit(value)
        port = split.port
    except ValueError as exc:
        raise LiveError("Invalid origin or URL") from exc
    if (split.scheme not in {"https", "http"} or not split.hostname
            or split.username is not None or split.password is not None
            or any(c.isspace() for c in value) or "\\" in value):
        raise LiveError("Use an explicit HTTP(S) URL without credentials")
    host = split.hostname.lower()
    printable_host = f"[{host}]" if ":" in host else host
    suffix = f":{port}" if port is not None and port != {"http": 80, "https": 443}[split.scheme] else ""
    return f"{split.scheme}://{printable_host}{suffix}"


def validate(url, allowed, loopback):
    if not allowed:
        raise LiveError("URL mode requires --allow-origin for a site you are authorized to collect")
    target, permitted = origin(url), origin(allowed)
    rule = urlsplit(allowed)
    if rule.path not in ("", "/") or rule.query or rule.fragment or target != permitted:
        raise LiveError("Target origin must match the exact --allow-origin")
    address = urlsplit(permitted)
    if address.scheme == "http" and not (loopback and address.hostname in {"127.0.0.1", "::1"}):
        raise LiveError("Live URLs must use HTTPS; HTTP is only allowed in explicit local test mode")
    return permitted


def load_robots(context, permitted, timeout):
    r = context.request.get(permitted + "/robots.txt", max_redirects=0, timeout=timeout)
    if r.status == 404:
        return Protego.parse("")
    if r.status != 200:
        raise LiveError(f"robots.txt HTTP {r.status}; stopped before loading the page")
    data = r.body()
    if len(data) > 512_000 or "text/html" in r.headers.get("content-type", "").lower():
        raise LiveError("robots.txt did not contain usable text rules")
    return Protego.parse(data.decode("utf-8-sig", errors="replace"))


def extract_live(url, allowed, spec, read_rows, *, timeout, limit, chromium=None,
                 max_requests=32, delay_ms=500, loopback=False):
    permitted = validate(url, allowed, loopback)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium)
        try:
            ctx = browser.new_context(user_agent=USER_AGENT, service_workers="block", accept_downloads=False)
            deadline = time.monotonic() + timeout / 1000

            def remaining():
                left = int((deadline - time.monotonic()) * 1000)
                if left <= 0:
                    raise LiveError("Live request time budget exceeded")
                return left

            robots = load_robots(ctx, permitted, remaining())
            if not robots.can_fetch(url, AGENT_TOKEN):
                raise LiveError("Target disallowed by robots.txt")
            interval = max(delay_ms / 1000, robots.crawl_delay(AGENT_TOKEN) or 0)
            last_request = time.monotonic()
            count = 0
            stopped = None
            completed_main = False

            def intercept(route):
                nonlocal last_request, count, stopped, completed_main
                req = route.request
                main = req.is_navigation_request() and req.resource_type == "document"
                if stopped:
                    return route.abort()
                try:
                    if req.method not in {"GET", "HEAD"} or origin(req.url) != permitted:
                        if main:
                            stopped = "Navigation outside the allowed origin or method"
                        return route.abort()
                    if main and completed_main:
                        stopped = "Only one document navigation is allowed"
                        return route.abort()
                    if not robots.can_fetch(req.url, AGENT_TOKEN):
                        if main:
                            stopped = "Navigation disallowed by robots.txt"
                        return route.abort()
                    if count >= max_requests:
                        stopped = "Live request count limit reached"
                        return route.abort()
                    pause = max(0.0, last_request + interval - time.monotonic())
                    if pause * 1000 >= remaining():
                        raise LiveError("Request delay exceeds the remaining time budget")
                    time.sleep(pause)
                    last_request = time.monotonic()
                    count += 1
                    res = route.fetch(max_redirects=0, max_retries=0, timeout=remaining())
                    if res.status in STOP_CODES or (res.status == 503 and "retry-after" in res.headers):
                        stopped = f"Site returned HTTP {res.status}; stopped without retrying"
                        return route.abort()
                    if 300 <= res.status < 400:
                        if main:
                            stopped = "Document redirect not followed"
                        return route.abort()
                    if main and res.status >= 400:
                        stopped = f"Document returned HTTP {res.status}"
                        return route.abort()
                    if main and "text/html" not in res.headers.get("content-type", "").lower():
                        stopped = "Document is not an HTML page"
                        return route.abort()
                    completed_main = completed_main or main
                    route.fulfill(response=res)
                except (LiveError, BrowserError) as exc:
                    stopped = str(exc).splitlines()[0]
                    route.abort()

            ctx.route("**/*", intercept)
            ctx.route_web_socket("**/*", lambda ws: ws.close())
            page = ctx.new_page()
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=remaining())
                if stopped:
                    raise LiveError(stopped)
                page.set_default_timeout(remaining())
                result = read_rows(page, spec, limit)
            except BrowserError as exc:
                if stopped:
                    raise LiveError(stopped) from exc
                raise
            if stopped:
                raise LiveError(stopped)
            return result
        finally:
            browser.close()
