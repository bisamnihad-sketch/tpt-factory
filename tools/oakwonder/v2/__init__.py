"""iTPT v2 deterministic engine (Milestone 1: schema registry + validator).

Offline / opt-in only. Nothing in v1 imports this package, and importing it has no side effects.
"""
from .registry import MODES, TEMPLATES, MappingError, direction_for, map_blueprint_type, norm_grade  # noqa: F401
from .schemas import build_schema, packet_schema, store_allowed_lists  # noqa: F401
from .validator import errors_only, validate_activity, validate_packet  # noqa: F401

__all__ = ["MODES", "TEMPLATES", "MappingError", "direction_for", "map_blueprint_type", "norm_grade",
           "build_schema", "packet_schema", "store_allowed_lists", "errors_only", "validate_activity",
           "validate_packet"]
