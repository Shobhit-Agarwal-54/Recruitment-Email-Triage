"""Read .eml files into a simple Email object."""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email import message_from_bytes, policy
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser


@dataclass
class Email:
    key: str                      # Message-ID, or a hash of the file
    subject: str
    sender: str
    body: str
    sent_at: datetime | None      # keeps the sender's own UTC offset
    refs: list[str] = field(default_factory=list)  # ids of earlier emails in the thread
    file_name: str = ""


class _HtmlToText(HTMLParser):
    BLOCKS = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "ul", "ol", "blockquote"}
    HIDDEN = {"style", "script", "head", "title"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.hidden, self.quoted = [""], 0, 0

    def _new_line(self):
        self.lines.append("> " if self.quoted else "")

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in self.HIDDEN
        self.quoted += tag == "blockquote"
        if tag in self.BLOCKS:
            self._new_line()

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        if tag == "blockquote":
            self.quoted = max(0, self.quoted - 1)
        if tag in self.BLOCKS:
            self._new_line()

    def handle_data(self, data):
        if not self.hidden:
            self.lines[-1] += re.sub(r"\s+", " ", data)


def html_to_text(html: str) -> str:
    parser = _HtmlToText()
    parser.feed(html)
    parser.close()
    return re.sub(r"\n\s*\n+", "\n\n", "\n".join(line.strip() for line in parser.lines)).strip()


def _part_text(part) -> str:
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, UnicodeError):  # unknown or wrong character set
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    return html_to_text(text) if part.get_content_type() == "text/html" else text


def _sent_at(msg) -> datetime | None:
    try:
        sent = parsedate_to_datetime(str(msg["Date"]))
    except (TypeError, ValueError):
        return None
    return sent if sent.tzinfo else sent.replace(tzinfo=timezone.utc)


def _sender(msg) -> str:
    """Reads the raw header, because the parsed one drops "(Company)" after a name."""
    raw = next((str(value) for name, value in msg.raw_items() if name.lower() == "from"), "")
    try:
        return re.sub(r"\s+", " ", str(make_header(decode_header(raw)))).strip()
    except (LookupError, UnicodeError, HeaderParseError):
        return raw


def parse_eml(raw: bytes, file_name: str = "") -> Email:
    msg = message_from_bytes(raw, policy=policy.default)
    body = _part_text(msg.get_body(preferencelist=("plain",)))
    if not body.strip():
        body = _part_text(msg.get_body(preferencelist=("html",)))
    ids = re.findall(r"<[^<>\s]+>", f"{msg['References'] or ''} {msg['In-Reply-To'] or ''}")
    return Email(
        key=str(msg["Message-ID"] or "").strip() or "sha256:" + hashlib.sha256(raw).hexdigest(),
        subject=str(msg["Subject"] or ""),
        sender=_sender(msg),
        body=body.replace("\r\n", "\n").strip(),
        sent_at=_sent_at(msg),
        refs=list(dict.fromkeys(ids)),
        file_name=file_name,
    )


def latest_text(body: str) -> str:
    """The newest message only: drops the older emails quoted in a long thread."""
    lines, kept, skip = body.split("\n"), [], False
    for i, line in enumerate(lines):
        nearby = " ".join(lines[i:i + 3])
        if re.match(r"\s*-{2,}\s*Original Message", line, re.I):
            break
        if re.match(r"\s*From:\s", line) and re.search(r"\bSent:\s", " ".join(lines[i:i + 4])):
            break
        if skip:                                   # second half of a wrapped "On ... wrote:"
            skip = not line.rstrip().endswith("wrote:")
            continue
        if line.lstrip().startswith(">"):
            continue
        if re.match(r"\s*On\s.{5,200}?wrote:\s*(>|$)", nearby):
            skip = not line.rstrip().endswith("wrote:")
            continue
        kept.append(line)
    text = "\n".join(kept).strip()
    return text or body                            # a pure forward: keep everything
