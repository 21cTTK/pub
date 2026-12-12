"""Shared publication vocabulary and pure journal lookups. No filesystem access."""

MANIFEST = "publist.toml"
SLOT_PREFIX = ".pub-delivery-"
STATE_VERSION = 2
DEV = "refs/heads/dev"
REVIEW_PHASES = {"PREPARING", "HANDOFF", "REVIEWING"}
DELIVERY_PHASES = {"APPROVING", "DELIVERING", "WRITING", "INSTALLING", "CLEANUP"}


class PubError(Exception):
    """An invalid publication request or an unsafe on-disk state."""


def target_of(record):
    return record["edition"], record["destination"]


def last_delivery(mapping, state):
    if state:
        return next((row for row in reversed(state["history"]) if target_of(row) == mapping.target), None)
    return None


def phase(pending, last):
    if not pending:
        return "IDLE" if last else "UNPUBLISHED"
    return "REVIEWING" if pending["phase"] in REVIEW_PHASES else "PENDING_DELIVERY"
