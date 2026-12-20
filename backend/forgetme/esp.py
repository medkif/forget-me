"""
Find the real sender behind an email-service provider (ESP).

When a company sends through SendGrid or Amazon SES, the From domain names the
ESP. The company's own domain usually appears in other headers. Headers only.
"""

import re
from email.utils import parseaddr

from .domains import base_domain

_ANGLE_RE = re.compile(r"<([^>]+)>")


def _domain_of(address):
    _, addr = parseaddr(address or "")
    if "@" not in addr:
        return None
    return base_domain(addr.split("@", 1)[1])


def _list_unsubscribe_domains(value):
    """Domains from a List-Unsubscribe header: <https://host/...>, <mailto:x@host>."""
    found = []
    for target in _ANGLE_RE.findall(value or ""):
        target = target.strip()
        if target.lower().startswith("mailto:"):
            found.append(_domain_of(target[len("mailto:"):]))
        elif "://" in target:
            host = target.split("://", 1)[1].split("/", 1)[0].split("?", 1)[0]
            host = host.rsplit("@", 1)[-1].split(":", 1)[0]
            if host:
                found.append(base_domain(host))
    return [d for d in found if d]


def candidate_domains(headers, decode):
    """
    Base domains that might be the real sender, in priority order:
    Reply-To, then List-Unsubscribe, then Sender. `decode` is the RFC 2047
    decoder from analysis.py (passed in to avoid an import cycle).
    """
    candidates = []
    candidates.append(_domain_of(decode(headers.get("Reply-To", ""))))
    candidates.extend(_list_unsubscribe_domains(decode(headers.get("List-Unsubscribe", ""))))
    candidates.append(_domain_of(decode(headers.get("Sender", ""))))
    return [d for d in candidates if d]
