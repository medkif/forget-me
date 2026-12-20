"""
Synthetic mbox builder for tests.

Every name, address and domain here is fake (example.test / example.com).
Never put real mail in tests, fixtures or examples.
"""

FROM_SEPARATOR = "From MAILER-DAEMON Mon Jan  1 00:00:00 2024"


def message(headers, body="Hello.\n", crlf=False):
    """
    One mbox message as bytes. `headers` is a list of (name, value) pairs;
    repeat a name to repeat the header. Values must already be ASCII
    (use RFC 2047 encoded-words for non-ASCII text).
    """
    text = FROM_SEPARATOR + "\n"
    for name, value in headers:
        text += f"{name}: {value}\n"
    # Real mbox messages are followed by a blank line before the next "From " line.
    text += "\n" + body
    if not text.endswith("\n\n"):
        text += "\n"
    if crlf:
        text = text.replace("\n", "\r\n")
    return text.encode("ascii")


def standard(sender="Shop <orders@shop.test>", subject="Hello",
             date="Mon, 01 Jan 2024 10:00:00 +0000", to="me@example.test",
             labels=None, extra=()):
    """A message with the usual headers. `extra` is a list of (name, value) pairs."""
    headers = [("From", sender), ("Subject", subject), ("Date", date), ("To", to)]
    if labels is not None:
        headers.append(("X-Gmail-Labels", labels))
    headers.extend(extra)
    return headers


def mbox(*messages):
    """Concatenate messages (bytes) into one mbox (bytes)."""
    return b"".join(messages)
