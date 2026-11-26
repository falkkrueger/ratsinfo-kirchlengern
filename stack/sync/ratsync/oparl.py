"""OParl-Hilfsfunktionen ohne Netz- oder Datenbankzugriff."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Iterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SCHEMA_PREFIX = "https://schema.oparl.org/"

# Listen eines Body-Objekts und der Typ, den sie liefern.
BODY_LISTS: dict[str, str] = {
    "organization": "Organization",
    "person": "Person",
    "membership": "Membership",
    "legislativeTermList": "LegislativeTerm",
    "locationList": "Location",
    "meeting": "Meeting",
    "agendaItem": "AgendaItem",
    "paper": "Paper",
    "consultation": "Consultation",
    "file": "File",
}


def short_type(type_url: str | None) -> str | None:
    if not type_url or not isinstance(type_url, str) or not type_url.startswith(SCHEMA_PREFIX):
        return None
    return type_url.rstrip("/").rsplit("/", 1)[-1]


def is_oparl_object(value: Any) -> bool:
    return isinstance(value, dict) and isinstance(value.get("id"), str) and short_type(value.get("type")) is not None


def embedded_objects(obj: dict) -> Iterator[dict]:
    """Alle in `obj` eingebetteten OParl-Objekte (nicht `obj` selbst), rekursiv."""
    stack: list[Any] = [v for k, v in obj.items()]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if is_oparl_object(value):
                yield value
            stack.extend(value.values())
        elif isinstance(value, list):
            stack.extend(value)


def object_hash(obj: dict) -> str:
    canon = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def with_query(url: str, **params: str) -> str:
    """Setzt bzw. ersetzt Query-Parameter einer URL."""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query.update({k: v for k, v in params.items() if v is not None})
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


def next_page_url(page: dict) -> str | None:
    links = page.get("links") or {}
    nxt = links.get("next")
    return nxt if isinstance(nxt, str) and nxt else None


def page_items(page: Any) -> tuple[list, str | None]:
    """Einträge und Folgeseite einer Listenantwort.

    Toleriert Abweichungen vom Standard: ein nacktes JSON-Array (z. B. `[]` bei leeren
    Listen in SD.NET RIM) und ein Einzelobjekt statt einer Liste.
    """
    if isinstance(page, list):
        return page, None
    if not isinstance(page, dict):
        return [], None
    items = page.get("data")
    if items is None and is_oparl_object(page):
        return [page], None
    if not isinstance(items, list):
        items = []
    return items, next_page_url(page)
