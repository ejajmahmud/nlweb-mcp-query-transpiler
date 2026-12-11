"""NLWeb MCP Query Transpiler: Schema.org & NLWeb query to strict JSON-Schema MCP tool calls."""
from .core import (
    McpToolSchema,
    NlWebMcpTranspiler,
    ParsedNlWebQuery,
    SchemaValidationError,
    TranspilationError,
    TranspiledToolCall,
    coerce_json_schema_value,
    parse_nlweb_query,
)

__version__ = "0.1.0"
__all__ = [
    "McpToolSchema",
    "NlWebMcpTranspiler",
    "ParsedNlWebQuery",
    "SchemaValidationError",
    "TranspilationError",
    "TranspiledToolCall",
    "coerce_json_schema_value",
    "parse_nlweb_query",
]
