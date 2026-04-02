"""Tests for CapabilityValidator — JSON Schema validation of MCP tool requests."""

from __future__ import annotations

from pulsetrace_mcp_server.capability import CapabilityValidator, ValidationResult


class TestCapabilityValidator:
    def _schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
            "required": ["query"],
        }

    def test_valid_params_returns_ok(self) -> None:
        validator = CapabilityValidator(manifest=self._schema())
        result = validator.validate({"query": "hello", "limit": 10})
        assert isinstance(result, ValidationResult)
        assert result.valid is True
        assert result.errors == []

    def test_missing_required_field_returns_invalid(self) -> None:
        validator = CapabilityValidator(manifest=self._schema())
        result = validator.validate({"limit": 5})
        assert result.valid is False
        assert len(result.errors) > 0

    def test_wrong_type_returns_invalid(self) -> None:
        validator = CapabilityValidator(manifest=self._schema())
        result = validator.validate({"query": 42})  # should be string
        assert result.valid is False

    def test_integer_out_of_range_returns_invalid(self) -> None:
        validator = CapabilityValidator(manifest=self._schema())
        result = validator.validate({"query": "hi", "limit": 200})
        assert result.valid is False

    def test_empty_manifest_accepts_anything(self) -> None:
        """An empty schema {} accepts any object."""
        validator = CapabilityValidator(manifest={})
        result = validator.validate({"any": "data", "nested": {"x": 1}})
        assert result.valid is True

    def test_additional_properties_allowed_by_default(self) -> None:
        validator = CapabilityValidator(manifest=self._schema())
        # Schema doesn't set additionalProperties: false, so extra fields are OK
        result = validator.validate({"query": "hello", "extra_field": "ignored"})
        assert result.valid is True

    def test_nested_object_schema(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "options": {
                    "type": "object",
                    "properties": {"verbose": {"type": "boolean"}},
                    "required": ["verbose"],
                }
            },
            "required": ["options"],
        }
        validator = CapabilityValidator(manifest=schema)
        assert validator.validate({"options": {"verbose": True}}).valid is True
        assert validator.validate({"options": {}}).valid is False

    def test_validation_result_has_error_messages(self) -> None:
        validator = CapabilityValidator(manifest=self._schema())
        result = validator.validate({})  # missing required field
        assert result.valid is False
        # Errors should be human-readable strings
        assert all(isinstance(e, str) for e in result.errors)

    def test_mcpservertracer_manifest_triggers_validation(self) -> None:
        """Integration: MCPServerTracer records validation result in span attributes."""
        from unittest.mock import MagicMock

        from pulsetrace_mcp_server.server_tracer import MCPServerTracer

        exporter = MagicMock()
        tracer = MCPServerTracer(exporter=exporter, server_name="srv")
        schema = self._schema()

        with tracer.handle_request(
            headers={},
            tool_name="search",
            params={"query": "hello"},
            manifest=schema,
        ):
            pass

        exported = exporter.export.call_args[0][0]
        assert exported.otel_attributes.get("pt.mcp.schema_valid") is True
        assert exported.otel_attributes.get("pt.mcp.schema_errors") == []

    def test_mcpservertracer_invalid_params_records_errors(self) -> None:
        """Integration: invalid params → schema_valid=False + errors list in attributes."""
        from unittest.mock import MagicMock

        from pulsetrace_mcp_server.server_tracer import MCPServerTracer

        exporter = MagicMock()
        tracer = MCPServerTracer(exporter=exporter, server_name="srv")
        schema = self._schema()

        with tracer.handle_request(
            headers={},
            tool_name="search",
            params={"limit": 5},  # missing required 'query'
            manifest=schema,
        ):
            pass

        exported = exporter.export.call_args[0][0]
        assert exported.otel_attributes.get("pt.mcp.schema_valid") is False
        errors = exported.otel_attributes.get("pt.mcp.schema_errors", [])
        assert len(errors) > 0
