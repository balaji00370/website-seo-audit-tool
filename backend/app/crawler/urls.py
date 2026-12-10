"""URL normalisation, so the same page is not crawled twice under different spellings."""

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {"gclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "ref"}


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    port = parts.port
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = parts.path or "/"
    query = urlencode(
        [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
            if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
        ]
    )
    return urlunsplit((scheme, netloc, path, query, ""))


def site_key(host: str) -> str:
    """Host without a leading 'www.', so example.com and www.example.com count as one site."""
    host = host.lower()
    return host[4:] if host.startswith("www.") else host


def is_internal(url: str, root_host: str) -> bool:
    host = urlsplit(url).hostname or ""
    return site_key(host) == site_key(root_host)
