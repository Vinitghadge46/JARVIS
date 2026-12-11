"""Operation evidence independent of any hardware protocol."""
from enum import Enum


class CommandOutcome(str, Enum):
    VERIFIED = "verified"
    ACKNOWLEDGED = "acknowledged"
    REJECTED = "rejected"
    FAILED = "failed"
    UNKNOWN = "unknown"
