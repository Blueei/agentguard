"""Local-first workflow safeguards for agent builders."""

from .jobs import Guard, GuardError
from .policy import check_policies, PolicyError

__version__ = "0.1.0"
__all__ = ["Guard", "GuardError", "check_policies", "PolicyError"]
