"""Export helpers for clean subscription output."""
from __future__ import annotations

import base64
from typing import Iterable, List

from .models import Node

# Only nodes that actually completed a byte-counted download AND upload are
# exportable.  "unverified" means the payload test never ran (e.g. no xray-core)
# — those must never leak into a subscription that looks trustworthy.
EXPORTABLE = {"verified"}


def export_subscription(nodes: Iterable[Node], fmt: str = "base64") -> str:
    """Serialize operational nodes as a subscription (base64 by default)."""
    uris: List[str] = []
    for node in nodes:
        if node.status in EXPORTABLE:
            uri = node.export_uri()
            if uri and uri not in uris:
                uris.append(uri)
    text = "\n".join(uris)
    if fmt == "raw":
        return text
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def export_from_state(state_nodes: Iterable[dict], fmt: str = "base64") -> str:
    """Export from serialized node dicts (used by the CLI after a web scan)."""
    uris: List[str] = []
    for item in state_nodes:
        if item.get("status") not in EXPORTABLE:
            continue
        from .models import Node
        try:
            node = Node(
                protocol=item["protocol"], name=item.get("name", ""),
                address=item["address"], port=int(item["port"]),
                uuid=item.get("uuid", ""), password=item.get("password", ""),
                params=item.get("params", {}), raw=item.get("raw", ""),
            )
        except (KeyError, TypeError, ValueError):
            continue
        uri = node.export_uri()
        if uri and uri not in uris:
            uris.append(uri)
    text = "\n".join(uris)
    if fmt == "raw":
        return text
    return base64.b64encode(text.encode("utf-8")).decode("ascii")
