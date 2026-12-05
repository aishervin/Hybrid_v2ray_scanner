"""Node de-duplication by unique signature."""
from __future__ import annotations

from typing import Dict, List, Tuple

from .models import Node


def dedupe(nodes: List[Node]) -> Tuple[List[Node], int]:
    """Return (unique_nodes, number_of_duplicates_removed).

    A node is considered a duplicate when protocol + address + port + identity
    (UUID / password / cipher) match a previously seen node.  The first
    occurrence wins so user ordering and friendly names are preserved.
    """
    seen: Dict[str, Node] = {}
    unique: List[Node] = []
    duplicates = 0
    for node in nodes:
        sig = node.signature
        if sig in seen:
            duplicates += 1
            # Merge extra attributes that the first copy might not have.
            first = seen[sig]
            if not first.name or first.name.startswith("node-"):
                first.name = node.name
            if not first.raw and node.raw:
                first.raw = node.raw
            continue
        seen[sig] = node
        unique.append(node)
    return unique, duplicates
