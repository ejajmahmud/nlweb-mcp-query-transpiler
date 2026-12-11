"""Core NLWeb conversational + Schema.org predicate parser and strict JSON-Schema MCP transpiler."""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple


_UNDER_PRICE_RE = re.compile(
    r"\b(?:under|below|max|less\s+than)\s*\$?\s*(\d+(?:\.\d+)?)(?!\s*(?:minutes?|mins?|hours?|hrs?)\b)\b",
    re.IGNORECASE,
)
_MIN_RATING_RE = re.compile(r"\b(?:rated|rating|stars?)\s*(?:>=?|at\s+least)?\s*(\d(?:\.\d+)?)\+?", re.IGNORECASE)
_DURATION_NL_RE = re.compile(r"\b(?:under|within|less\s+than)\s*(\d+)\s*(minutes?|mins?|hours?|hrs?)\b", re.IGNORECASE)
_ISO_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", re.IGNORECASE)
_LIMIT_RE = re.compile(r"\b(?:top|limit|first)\s+(\d+)\b", re.IGNORECASE)
_LOCATION_RE = re.compile(r"\bin\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b")


class TranspilationError(ValueError):
    """Base error for NLWeb-to-MCP query transpilation."""


class SchemaValidationError(TranspilationError):
    """Raised when arguments fail JSON-Schema type coercion or constraint checks."""


@dataclass(frozen=True)
class McpToolSchema:
    name: str
    properties: Dict[str, Dict[str, Any]]
    required: Tuple[str, ...] = ()
    additional_properties: bool = False


@dataclass(frozen=True)
class ParsedNlWebQuery:
    raw_query: str
    keywords: str
    schema_type: Optional[str] = None
    max_price: Optional[float] = None
    min_rating: Optional[float] = None
    max_duration_minutes: Optional[int] = None
    in_stock: Optional[bool] = None
    location: Optional[str] = None
    limit: Optional[int] = None
    extra_predicates: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TranspiledToolCall:
    tool_name: str
    arguments: Dict[str, Any]
    parsed_query: ParsedNlWebQuery

    def to_mcp_request(self, req_id: Any = 1) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {
                "name": self.tool_name,
                "arguments": dict(self.arguments),
            },
        }


def parse_iso_duration_minutes(val: str) -> int:
    m = _ISO_DURATION_RE.match(val.strip())
    if not m:
        raise SchemaValidationError(f"Invalid ISO-8601 duration '{val}'")
    hours = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    secs = int(m.group(3) or 0)
    return hours * 60 + mins + (1 if secs > 0 else 0)


def parse_nlweb_query(
    query: str,
    schema_predicates: Optional[Dict[str, Any]] = None,
) -> ParsedNlWebQuery:
    if not isinstance(query, str) or not query.strip():
        raise TranspilationError("NLWeb query must be a non-empty string")
    preds = dict(schema_predicates or {})
    cleaned = query.strip()

    schema_type = preds.pop("@type", preds.pop("schemaType", None))
    if schema_type is None:
        lowered = cleaned.lower()
        if "recipe" in lowered:
            schema_type = "Recipe"
        elif "event" in lowered or "concert" in lowered:
            schema_type = "Event"
        elif any(w in lowered for w in ("keyboard", "laptop", "product", "buy", "shoe")):
            schema_type = "Product"

    max_price: Optional[float] = None
    if "maxPrice" in preds:
        max_price = float(preds.pop("maxPrice"))
    elif "price" in preds and isinstance(preds["price"], (int, float, str)):
        max_price = float(preds.pop("price"))
    else:
        m_price = _UNDER_PRICE_RE.search(cleaned)
        if m_price:
            max_price = float(m_price.group(1))
        elif "free" in cleaned.lower():
            max_price = 0.0

    min_rating: Optional[float] = None
    if "minRating" in preds:
        min_rating = float(preds.pop("minRating"))
    else:
        m_rat = _MIN_RATING_RE.search(cleaned)
        if m_rat:
            min_rating = float(m_rat.group(1))

    max_duration: Optional[int] = None
    if "maxDurationMinutes" in preds:
        max_duration = int(preds.pop("maxDurationMinutes"))
    elif "totalTime" in preds:
        raw_tt = preds.pop("totalTime")
        max_duration = parse_iso_duration_minutes(str(raw_tt)) if isinstance(raw_tt, str) and raw_tt.upper().startswith("PT") else int(raw_tt)
    else:
        m_dur = _DURATION_NL_RE.search(cleaned)
        if m_dur:
            qty = int(m_dur.group(1))
            unit = m_dur.group(2).lower()
            max_duration = qty * 60 if unit.startswith("h") else qty

    in_stock: Optional[bool] = None
    if "inStock" in preds:
        in_stock = preds.pop("inStock")
    elif "in stock" in cleaned.lower() or "available now" in cleaned.lower():
        in_stock = True

    location: Optional[str] = None
    if "location" in preds:
        location = str(preds.pop("location"))
    else:
        m_loc = _LOCATION_RE.search(cleaned)
        if m_loc:
            location = m_loc.group(1)

    limit: Optional[int] = None
    if "limit" in preds:
        limit = int(preds.pop("limit"))
    else:
        m_lim = _LIMIT_RE.search(cleaned)
        if m_lim:
            limit = int(m_lim.group(1))

    # Strip extracted clauses to leave concise search keywords
    kw = _UNDER_PRICE_RE.sub("", cleaned)
    kw = _MIN_RATING_RE.sub("", kw)
    kw = _DURATION_NL_RE.sub("", kw)
    kw = _LIMIT_RE.sub("", kw)
    kw = re.sub(r"\b(in\s+stock|available\s+now)\b", "", kw, flags=re.IGNORECASE)
    kw = re.sub(r"\s+", " ", kw).strip(" ,.")

    return ParsedNlWebQuery(
        raw_query=query,
        keywords=kw or cleaned,
        schema_type=str(schema_type) if schema_type is not None else None,
        max_price=max_price,
        min_rating=min_rating,
        max_duration_minutes=max_duration,
        in_stock=in_stock,
        location=location,
        limit=limit,
        extra_predicates=preds,
    )


def coerce_json_schema_value(name: str, value: Any, prop_schema: Dict[str, Any]) -> Any:
    expected = prop_schema.get("type", "string")
    coerced: Any = value

    if expected == "string":
        if isinstance(value, (dict, list)):
            raise SchemaValidationError(f"Field '{name}' cannot coerce {type(value).__name__} to string")
        coerced = str(value)
        min_len = prop_schema.get("minLength")
        max_len = prop_schema.get("maxLength")
        if min_len is not None and len(coerced) < int(min_len):
            raise SchemaValidationError(f"Field '{name}' length below minLength {min_len}")
        if max_len is not None and len(coerced) > int(max_len):
            raise SchemaValidationError(f"Field '{name}' length exceeds maxLength {max_len}")
        pattern = prop_schema.get("pattern")
        if pattern and not re.search(pattern, coerced):
            raise SchemaValidationError(f"Field '{name}' does not match pattern '{pattern}'")

    elif expected == "integer":
        if isinstance(value, bool):
            raise SchemaValidationError(f"Field '{name}' cannot coerce bool to integer")
        if isinstance(value, str) and value.strip().upper().startswith("PT"):
            coerced = parse_iso_duration_minutes(value)
        elif isinstance(value, float):
            if not value.is_integer():
                raise SchemaValidationError(f"Field '{name}' float {value} is not an exact integer")
            coerced = int(value)
        else:
            try:
                coerced = int(str(value).strip()) if isinstance(value, str) else int(value)
            except (ValueError, TypeError) as exc:
                raise SchemaValidationError(f"Field '{name}' invalid integer '{value}'") from exc

    elif expected == "number":
        if isinstance(value, bool):
            raise SchemaValidationError(f"Field '{name}' cannot coerce bool to number")
        try:
            coerced = float(value)
        except (ValueError, TypeError) as exc:
            raise SchemaValidationError(f"Field '{name}' invalid number '{value}'") from exc

    elif expected == "boolean":
        if isinstance(value, bool):
            coerced = value
        elif isinstance(value, str):
            low = value.strip().lower()
            if low in ("true", "1", "yes"):
                coerced = True
            elif low in ("false", "0", "no"):
                coerced = False
            else:
                raise SchemaValidationError(f"Field '{name}' invalid boolean string '{value}'")
        else:
            raise SchemaValidationError(f"Field '{name}' cannot coerce '{value}' to boolean")

    elif expected == "array":
        if isinstance(value, str):
            items = [x.strip() for x in value.split(",") if x.strip()]
        elif isinstance(value, (list, tuple)):
            items = list(value)
        else:
            raise SchemaValidationError(f"Field '{name}' expected array")
        item_schema = prop_schema.get("items")
        if isinstance(item_schema, dict):
            coerced = [coerce_json_schema_value(f"{name}[{i}]", x, item_schema) for i, x in enumerate(items)]
        else:
            coerced = items

    if expected in ("integer", "number"):
        minimum = prop_schema.get("minimum")
        maximum = prop_schema.get("maximum")
        if minimum is not None and coerced < minimum:
            raise SchemaValidationError(f"Field '{name}' value {coerced} < minimum {minimum}")
        if maximum is not None and coerced > maximum:
            raise SchemaValidationError(f"Field '{name}' value {coerced} > maximum {maximum}")

    enum_vals = prop_schema.get("enum")
    if enum_vals is not None and coerced not in enum_vals:
        raise SchemaValidationError(f"Field '{name}' value '{coerced}' not in enum {enum_vals}")

    return coerced


class NlWebMcpTranspiler:
    """Translates NLWeb queries and Schema.org predicates into validated MCP tool calls."""

    def transpile(
        self,
        query: str,
        tool_schema: McpToolSchema,
        schema_predicates: Optional[Dict[str, Any]] = None,
        extra_args: Optional[Dict[str, Any]] = None,
    ) -> TranspiledToolCall:
        parsed = parse_nlweb_query(query, schema_predicates=schema_predicates)

        candidate_map: Dict[str, Any] = {
            "query": parsed.keywords,
            "schemaType": parsed.schema_type,
            "maxPrice": parsed.max_price,
            "minRating": parsed.min_rating,
            "maxDurationMinutes": parsed.max_duration_minutes,
            "inStock": parsed.in_stock,
            "location": parsed.location,
            "limit": parsed.limit,
        }
        for k, v in parsed.extra_predicates.items():
            candidate_map[k] = v
        if extra_args:
            for k, v in extra_args.items():
                candidate_map[k] = v

        validated_args: Dict[str, Any] = {}
        for key, val in candidate_map.items():
            if val is None:
                continue
            if key in tool_schema.properties:
                validated_args[key] = coerce_json_schema_value(key, val, tool_schema.properties[key])
            elif tool_schema.additional_properties:
                validated_args[key] = val
            elif key in parsed.extra_predicates or (extra_args and key in extra_args):
                raise SchemaValidationError(
                    f"Unknown argument '{key}' rejected by tool '{tool_schema.name}' (additionalProperties=false)"
                )

        missing = [req for req in tool_schema.required if req not in validated_args]
        if missing:
            raise SchemaValidationError(
                f"Missing required arguments for tool '{tool_schema.name}': {', '.join(missing)}"
            )

        return TranspiledToolCall(
            tool_name=tool_schema.name,
            arguments=validated_args,
            parsed_query=parsed,
        )
