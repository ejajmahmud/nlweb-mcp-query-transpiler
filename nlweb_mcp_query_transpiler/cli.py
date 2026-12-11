"""CLI for NLWeb MCP Query Transpiler."""
import argparse
import json
from typing import List, Optional
from .core import McpToolSchema, NlWebMcpTranspiler


_DEMO_SCHEMA = McpToolSchema(
    name="catalog_search",
    required=("query",),
    properties={
        "query": {"type": "string", "minLength": 2},
        "schemaType": {"type": "string", "enum": ["Product", "Recipe", "Event"]},
        "maxPrice": {"type": "number", "minimum": 0},
        "minRating": {"type": "number", "minimum": 1, "maximum": 5},
        "maxDurationMinutes": {"type": "integer", "minimum": 1},
        "inStock": {"type": "boolean"},
        "location": {"type": "string"},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50},
    },
)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Transpile NLWeb queries & Schema.org predicates into MCP tool calls")
    parser.add_argument("--query", default="in stock ergonomic keyboard under $150 rated 4.5+ top 5", help="Natural language query")
    parser.add_argument("--predicates", help="Path to JSON Schema.org predicates file")
    args = parser.parse_args(argv)

    preds = {"@type": "Product"}
    if args.predicates:
        with open(args.predicates, "r", encoding="utf-8") as fh:
            preds = json.load(fh)

    transpiler = NlWebMcpTranspiler()
    call = transpiler.transpile(query=args.query, tool_schema=_DEMO_SCHEMA, schema_predicates=preds)
    print(json.dumps(call.to_mcp_request(req_id="nlweb-1"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
