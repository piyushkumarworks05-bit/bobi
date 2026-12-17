"""Fetch a data file from a web link, safely.

Only HTTPS links to public addresses are allowed. The host name is resolved once, every address is
checked, and the connection goes to that checked address (so a name that later points somewhere
private cannot be used). Redirects are followed a few times and re-checked. No cookies or sign-in
headers are ever sent, so only files shared as "anyone with the link" can be fetched. Size and time
are capped.
"""

from __future__ import annotations

import http.client
import ipaddress
import os
import re
import socket
import ssl
import time
from urllib.parse import unquote, urljoin, urlsplit

from .errors import EngineError

MAX_URL = 2000
MAX_REDIRECTS = 3
SHEETS = re.compile(r"^/spreadsheets/d/([A-Za-z0-9_-]{20,})")
TYPES = {
    "text/csv": ".csv",
    "text/tab-separated-values": ".tsv",
    "application/json": ".json",
    "application/x-ndjson": ".jsonl",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel": ".xls",
}


def _allow_local():
    # Only for tests and local development; never set in production.
    return os.environ.get("ANALYST_ALLOW_LOCAL_URLS") == "1"


def _public(ip):
    addr = ipaddress.ip_address(ip)
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    if _allow_local() and addr.is_loopback:
        return True
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        or not addr.is_global
    )


def normalise(url):
    """Turn a Google Sheets browser link into its CSV export link; leave other links alone."""
    parts = urlsplit(url)
    if parts.netloc.lower() == "docs.google.com":
        found = SHEETS.match(parts.path)
        if found:
            gid = re.search(r"gid=(\d+)", parts.fragment + "&" + parts.query)
            tail = f"&gid={gid.group(1)}" if gid else ""
            return (
                f"https://docs.google.com/spreadsheets/d/{found.group(1)}/export?format=csv{tail}"
            )
    return url


def check_url(url):
    if not isinstance(url, str) or not url.strip() or len(url) > MAX_URL:
        raise EngineError("Enter a web link of up to 2,000 characters.")
    parts = urlsplit(url.strip())
    local = _allow_local()
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise EngineError("Only https:// links are supported.")
    if not parts.hostname:
        raise EngineError("That link has no website name.")
    if parts.username or parts.password:
        raise EngineError(
            "Links with a user name or password inside are refused. Share the file as "
            "'anyone with the link' or upload it instead."
        )
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if not local and port != 443:
        raise EngineError("Only the standard https port is supported.")
    try:
        found = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise EngineError("That website name could not be found.") from exc
    addresses = [item[4][0] for item in found]
    if not addresses or not all(_public(a) for a in addresses):
        raise EngineError("That link points to a private or internal address and is refused.")
    return parts, port, addresses[0]


class _Pinned(http.client.HTTPSConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port=port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class _PinnedPlain(http.client.HTTPConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port=port, timeout=timeout)
        self._ip = ip

    def connect(self):
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


def _name(headers, parts):
    disposition = headers.get("Content-Disposition", "")
    found = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", disposition, re.I)
    name = unquote(found.group(1)) if found else unquote(parts.path.rsplit("/", 1)[-1])
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).strip(" .") or "download"
    if "." not in name:
        kind = headers.get("Content-Type", "").split(";")[0].strip().lower()
        name += TYPES.get(
            kind, ".csv" if kind.startswith("text/") or "export" in parts.path else ""
        )
    return name[:120]


def fetch(url, max_bytes, timeout=None):
    """Return (bytes, filename). Raises EngineError with a plain reason for every refusal."""
    timeout = float(timeout or os.environ.get("ANALYST_URL_TIMEOUT", 30))
    deadline = time.monotonic() + timeout
    url = normalise(url.strip())
    for _ in range(MAX_REDIRECTS + 1):
        parts, port, ip = check_url(url)
        factory = _Pinned if parts.scheme == "https" else _PinnedPlain
        conn = factory(parts.hostname, ip, port, min(timeout, 15))
        try:
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            conn.request(
                "GET",
                target,
                headers={
                    "Host": parts.netloc,
                    "User-Agent": "analyst-engine",
                    "Accept": "text/csv, application/json, */*",
                    "Accept-Encoding": "identity",
                },
            )
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise EngineError("The link redirected without saying where.")
                url = urljoin(url, location)
                continue
            if response.status in (401, 403, 404):
                raise EngineError(
                    "The link did not give the file (it may be private or wrong). Share it as "
                    "'anyone with the link can view', or download it and upload it instead."
                )
            if response.status != 200:
                raise EngineError(f"The link answered with status {response.status}, not a file.")
            kind = (response.getheader("Content-Type") or "").split(";")[0].strip().lower()
            if kind in ("text/html", "application/xhtml+xml"):
                raise EngineError(
                    "The link returned a web page, not a data file. For Google Sheets, share the "
                    "sheet as 'anyone with the link can view'."
                )
            declared = response.getheader("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise EngineError(f"The file is larger than the {max_bytes // 1_000_000} MB limit.")
            chunks, size = [], 0
            while True:
                if time.monotonic() > deadline:
                    raise EngineError("Downloading took too long and was stopped.")
                chunk = response.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise EngineError(
                        f"The file is larger than the {max_bytes // 1_000_000} MB limit."
                    )
                chunks.append(chunk)
            return b"".join(chunks), _name(dict(response.getheaders()), parts)
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise EngineError(f"The link could not be downloaded ({type(exc).__name__}).") from exc
        finally:
            conn.close()
    raise EngineError("The link redirected too many times.")


def shown(url):
    """The link without its query or fragment, for screens and logs (they can hold secrets)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"
