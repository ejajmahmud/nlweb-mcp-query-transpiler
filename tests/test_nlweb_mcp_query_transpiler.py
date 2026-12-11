import contextlib
import io
import json
import os
import tempfile
import unittest
from nlweb_mcp_query_transpiler import (
    McpToolSchema,
    NlWebMcpTranspiler,
    SchemaValidationError,
    coerce_json_schema_value,
)
from nlweb_mcp_query_transpiler.cli import main


class TestNlWebMcpQueryTranspiler(unittest.TestCase):
    def _schema(self) -> McpToolSchema:
        return McpToolSchema(
            name="search_catalog",
            required=("query",),
            properties={
                "query": {"type": "string", "minLength": 2},
                "schemaType": {"type": "string", "enum": ["Product", "Recipe", "Event"]},
                "maxPrice": {"type": "number", "minimum": 0},
                "minRating": {"type": "number", "minimum": 1, "maximum": 5},
                "maxDurationMinutes": {"type": "integer", "minimum": 1},
                "inStock": {"type": "boolean"},
                "location": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25},
            },
        )

    def test_extracts_nl_price_rating_stock_and_limit(self):
        tr = NlWebMcpTranspiler()
        call = tr.transpile(
            "in stock mechanical keyboard under $120 rated 4.5+ top 8",
            self._schema(),
            schema_predicates={"@type": "Product"},
        )
        req = call.to_mcp_request(req_id=9)
        args = req["params"]["arguments"]
        self.assertEqual(args["schemaType"], "Product")
        self.assertEqual(args["maxPrice"], 120.0)
        self.assertEqual(args["minRating"], 4.5)
        self.assertTrue(args["inStock"])
        self.assertEqual(args["limit"], 8)
        self.assertIn("mechanical keyboard", args["query"])

    def test_coerces_iso_duration_booleans_and_arrays(self):
        tr = NlWebMcpTranspiler()
        call = tr.transpile(
            "pasta recipe",
            self._schema(),
            schema_predicates={"@type": "Recipe", "totalTime": "PT1H15M", "inStock": "yes", "tags": "vegan, quick"},
        )
        self.assertEqual(call.arguments["maxDurationMinutes"], 75)
        self.assertTrue(call.arguments["inStock"])
        self.assertEqual(call.arguments["tags"], ["vegan", "quick"])

    def test_rejects_out_of_range_enum_and_type_errors(self):
        tr = NlWebMcpTranspiler()
        with self.assertRaises(SchemaValidationError):
            tr.transpile("shoes", self._schema(), schema_predicates={"@type": "Vehicle"})
        with self.assertRaises(SchemaValidationError):
            tr.transpile("shoes", self._schema(), schema_predicates={"limit": 100})
        with self.assertRaises(SchemaValidationError):
            coerce_json_schema_value("limit", True, {"type": "integer"})

    def test_rejects_unknown_extra_predicate_when_additional_properties_false(self):
        tr = NlWebMcpTranspiler()
        with self.assertRaises(SchemaValidationError):
            tr.transpile("shoes", self._schema(), extra_args={"sqlInject": "1=1"})

    def test_extracts_nl_duration_and_location(self):
        tr = NlWebMcpTranspiler()
        call = tr.transpile("free jazz event in Austin under 45 minutes", self._schema())
        self.assertEqual(call.arguments["schemaType"], "Event")
        self.assertEqual(call.arguments["maxPrice"], 0.0)
        self.assertEqual(call.arguments["location"], "Austin")
        self.assertEqual(call.arguments["maxDurationMinutes"], 45)

    def test_cli_demo_and_predicates_file(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(out["method"], "tools/call")
        self.assertEqual(out["params"]["arguments"]["limit"], 5)

        with tempfile.TemporaryDirectory() as tmp:
            pp = os.path.join(tmp, "preds.json")
            with open(pp, "w", encoding="utf-8") as fh:
                json.dump({"@type": "Recipe", "totalTime": "PT25M"}, fh)
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["--query", "soup recipe", "--predicates", pp])
            self.assertEqual(rc2, 0)
            self.assertEqual(json.loads(buf2.getvalue())["params"]["arguments"]["maxDurationMinutes"], 25)
