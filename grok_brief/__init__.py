"""grok-brief — turn a link, a file or piped text into a Grok-powered brief."""

from .models import Brief, BriefResult, Document

__version__ = "0.1.0"

__all__ = ["Brief", "BriefResult", "Document", "__version__"]
