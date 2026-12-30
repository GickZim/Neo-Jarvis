"""Spot probable duplicates. They are flagged for a person to review, never merged."""

import re
from urllib.parse import urlsplit

# Many unrelated businesses share these hosts, so the page path matters.
SHARED_HOSTS = {"facebook.com", "instagram.com", "linkedin.com", "x.com", "twitter.com", "wa.me"}
LEGAL_WORDS = {"pvt", "private", "ltd", "limited", "pty", "inc", "llc", "co", "company", "the"}


def name_key(name: str) -> str:
    words = re.sub(r"[^\w\s]", " ", name.casefold()).split()
    return " ".join(w for w in words if w not in LEGAL_WORDS) or " ".join(words)


def website_key(url: str | None) -> str | None:
    if not url:
        return None
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    if not host:
        return None
    if host in SHARED_HOSTS:
        path = parts.path.strip("/").casefold()
        query = f"?{parts.query}" if "profile.php" in path else ""
        return f"{host}/{path}{query}" if path else None
    return host


def phone_key(phone: str | None) -> str | None:
    digits = re.sub(r"\D", "", phone or "")
    # The last nine digits match "+263 77..." with "077...".
    return digits[-9:] if len(digits) >= 7 else None
