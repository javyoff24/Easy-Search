"""URL normalization and conservative crawl-boundary checks."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import tldextract

_EXTRACT = tldextract.TLDExtract(suffix_list_urls=None)
_TRACKING = {"fbclid", "gclid", "dclid", "mc_cid", "mc_eid"}
_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".test")


def normalize_url(url: str, base_url: str | None = None) -> str | None:
    """Resolve and normalize HTTP(S) URLs; drop fragments and common trackers."""
    if not url:
        return None
    try:
        absolute = urljoin(base_url, url) if base_url else url
        parts = urlsplit(absolute.strip())
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"} or not parts.hostname:
            return None
        if parts.username is not None or parts.password is not None:
            return None
        host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
        if not host or host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
            return None
        try:
            ip = ipaddress.ip_address(host)
            if not ip.is_global:
                return None
            netloc_host = f"[{host}]" if ip.version == 6 else host
        except ValueError:
            netloc_host = host
        port = parts.port
        if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
            netloc = f"{netloc_host}:{port}"
        else:
            netloc = netloc_host
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                 if not k.lower().startswith("utm_") and k.lower() not in _TRACKING]
        path = parts.path or "/"
        return urlunsplit((scheme, netloc, path, urlencode(query, doseq=True), ""))
    except (ValueError, UnicodeError):
        return None


def registrable_domain(host: str) -> str:
    """Return eTLD+1 when available, otherwise the normalized host."""
    extracted = _EXTRACT(host)
    return extracted.top_domain_under_public_suffix or host.lower()


def is_allowed_domain(host: str, allowed_domains: tuple[str, ...]) -> bool:
    if not allowed_domains:
        return True
    host = host.lower().rstrip(".")
    return any(host == item.lower().lstrip(".") or host.endswith("." + item.lower().lstrip("."))
               for item in allowed_domains)


def host_resolves_publicly(host: str) -> bool:
    """Reject hosts resolving to private, loopback, link-local, or reserved IPs."""
    try:
        addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not addresses:
        return False
    for item in addresses:
        try:
            address = ipaddress.ip_address(item[4][0].split("%")[0])
        except ValueError:
            return False
        if not address.is_global:
            return False
    return True
