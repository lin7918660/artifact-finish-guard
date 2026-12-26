"""Small local guard for completion evidence."""
from .core import Decision, Guard, TERMINAL_STATES
from .artifacts import ArtifactError, snapshot

__version__ = "0.1.0"
__all__ = ["Decision", "Guard", "TERMINAL_STATES", "ArtifactError", "snapshot"]
