"""iTPT v2 deterministic engine (Milestone 1: schemas/validator + Milestone 2: renderer/checks).

Offline / opt-in only. Nothing in v1 imports this package, and importing it has no side effects.
"""
from .registry import MODES, TEMPLATES, MappingError, direction_for, map_blueprint_type, norm_grade  # noqa: F401
from .schemas import build_schema, packet_schema, store_allowed_lists  # noqa: F401
from .validator import errors_only, validate_activity, validate_packet  # noqa: F401
from .renderer import (  # noqa: F401
    CLASSIC_TEMPLATES,
    MULTISECTION_TEMPLATE,
    RenderedActivity,
    RenderedPacket,
    canonical_direction,
    needs_key,
    render_activity,
    render_packet,
    wrap_document,
)
from .checks import (  # noqa: F401
    CheckIssue,
    check_rendered_activity,
    check_rendered_packet,
    check_toc_html,
    chromium_check_fragments,
    chromium_layout_check,
)
from .filler import BlueprintMappingError, FillError, FillValidationError, fill_and_validate, plan_slots  # noqa: F401
from .pipeline import run_pipeline  # noqa: F401

__all__ = [
    "MODES", "TEMPLATES", "MappingError", "direction_for", "map_blueprint_type", "norm_grade",
    "build_schema", "packet_schema", "store_allowed_lists", "errors_only", "validate_activity",
    "validate_packet", "CLASSIC_TEMPLATES", "MULTISECTION_TEMPLATE", "RenderedActivity",
    "RenderedPacket", "canonical_direction", "needs_key", "render_activity", "render_packet",
    "wrap_document", "CheckIssue", "check_rendered_activity", "check_rendered_packet",
    "check_toc_html", "chromium_check_fragments", "chromium_layout_check",
]
