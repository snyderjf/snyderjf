"""Monday CRM connector.

A small, dependency-light client and sync engine for pushing the output of a
scheduled Claude task into a monday.com CRM board.
"""

from .config import Config, load_config
from .client import MondayClient, MondayAPIError
from .connector import CRMConnector, SyncResult

__all__ = [
    "Config",
    "load_config",
    "MondayClient",
    "MondayAPIError",
    "CRMConnector",
    "SyncResult",
]

__version__ = "0.1.0"
