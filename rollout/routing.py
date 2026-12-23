"""Which version answers which user."""
from __future__ import annotations

import hashlib


def position(rollout: str, user: int) -> float:
    """A fixed place between 0 and 1 for this user in this rollout. Below the share means the new version."""
    digest = hashlib.sha256(f"{rollout}:{user}".encode()).digest()
    return int.from_bytes(digest[:8]) / 2**64
