"""CapabilityValidator — Tier 1 JSON Schema validation of MCP tool request parameters."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import jsonschema
from jsonschema import ValidationError


@dataclass
class ValidationResult:
    """Result of validating tool parameters against a JSON Schema manifest."""

    valid: bool
    errors: list[str] = field(default_factory=list)


class CapabilityValidator:
    """Validates MCP tool request parameters against a JSON Schema manifest.

    This is a Tier 1 (deterministic, <1ms) evaluation step that checks
    whether inbound tool call parameters conform to the declared schema.

    Usage::

        validator = CapabilityValidator(manifest=tool_schema)
        result = validator.validate(params)
        if not result.valid:
            logger.warning("Schema violations: %s", result.errors)
    """

    def __init__(self, manifest: dict[str, Any]) -> None:
        self._manifest = manifest
        # Pre-compile the validator for reuse (avoids repeated schema parsing)
        self._validator = jsonschema.Draft7Validator(manifest)

    def validate(self, params: dict[str, Any]) -> ValidationResult:
        """Validate *params* against the manifest schema.

        Returns a :class:`ValidationResult` with ``valid=True`` and an empty
        error list when all constraints pass, or ``valid=False`` with a list
        of human-readable error messages for each violation.
        """
        errors = [_format_error(e) for e in sorted(self._validator.iter_errors(params), key=str)]
        return ValidationResult(valid=len(errors) == 0, errors=errors)


def _format_error(error: ValidationError) -> str:
    """Convert a jsonschema ValidationError to a concise human-readable string."""
    path = ".".join(str(p) for p in error.absolute_path)
    location = f"[{path}] " if path else ""
    return f"{location}{error.message}"
