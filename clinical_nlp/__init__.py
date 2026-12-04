"""Clinical NLP: entity extraction, relation extraction and terminology mapping."""

from .engine import ENGINE_VERSION, Config, analyze_note
from .terminology import Concept, Terminology, default_terminology

__all__ = ["ENGINE_VERSION", "Config", "Concept", "Terminology", "analyze_note",
           "default_terminology"]
__version__ = ENGINE_VERSION
