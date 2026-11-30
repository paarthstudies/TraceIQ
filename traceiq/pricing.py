"""
TraceIQ Pricing Module.

Configurable model pricing engine calculating input, output, embedding,
and compute costs per request with runtime and file overrides.
"""

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

from traceiq.schemas import CostBreakdown

logger = logging.getLogger("traceiq.pricing")

DEFAULT_FALLBACK_RATES: Dict[str, Any] = {
    "gemini-3-flash-preview": {
        "input_cost_per_million": 0.15,
        "output_cost_per_million": 0.60,
        "embedding_cost_per_million": 0.00,
    },
    "gemini-2.5-flash": {
        "input_cost_per_million": 0.15,
        "output_cost_per_million": 0.60,
        "embedding_cost_per_million": 0.00,
    },
    "gemini-2.5-pro": {
        "input_cost_per_million": 1.25,
        "output_cost_per_million": 5.00,
        "embedding_cost_per_million": 0.00,
    },
    "gemini-1.5-flash": {
        "input_cost_per_million": 0.075,
        "output_cost_per_million": 0.30,
        "embedding_cost_per_million": 0.00,
    },
    "gemini-1.5-pro": {
        "input_cost_per_million": 1.25,
        "output_cost_per_million": 5.00,
        "embedding_cost_per_million": 0.00,
    },
    "gemini-embedding-2": {
        "input_cost_per_million": 0.00,
        "output_cost_per_million": 0.00,
        "embedding_cost_per_million": 0.02,
    },
    "gpt-4o": {
        "input_cost_per_million": 2.50,
        "output_cost_per_million": 10.00,
        "embedding_cost_per_million": 0.00,
    },
    "gpt-4o-mini": {
        "input_cost_per_million": 0.15,
        "output_cost_per_million": 0.60,
        "embedding_cost_per_million": 0.00,
    },
    "text-embedding-3-small": {
        "input_cost_per_million": 0.00,
        "output_cost_per_million": 0.00,
        "embedding_cost_per_million": 0.02,
    },
    "ollama": {
        "input_cost_per_million": 0.0,
        "output_cost_per_million": 0.0,
        "embedding_cost_per_million": 0.0,
        "compute_cost_per_second": 0.0002,
    },
    "default": {
        "input_cost_per_million": 0.15,
        "output_cost_per_million": 0.60,
        "embedding_cost_per_million": 0.00,
    },
}

_PRICING_TABLE: Optional[Dict[str, Any]] = None


def load_model_pricing(custom_path: Optional[str] = None) -> Dict[str, Any]:
    """Load model pricing definitions from json file or environment override."""
    global _PRICING_TABLE

    pricing_path: Path
    if custom_path:
        pricing_path = Path(custom_path)
    elif os.getenv("TRACEIQ_PRICING_FILE"):
        pricing_path = Path(os.environ["TRACEIQ_PRICING_FILE"])
    else:
        pricing_path = Path(__file__).resolve().parent / "model_pricing.json"

    if pricing_path.is_file():
        try:
            with open(pricing_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                _PRICING_TABLE = data.get("models", DEFAULT_FALLBACK_RATES)
                return _PRICING_TABLE
        except Exception as e:
            logger.warning("Error reading pricing file %s: %s. Using default rates.", pricing_path, e)

    _PRICING_TABLE = DEFAULT_FALLBACK_RATES.copy()
    return _PRICING_TABLE


def register_model_pricing(
    model_name: str,
    input_cost_per_million: float,
    output_cost_per_million: float,
    embedding_cost_per_million: float = 0.0,
    compute_cost_per_second: float = 0.0,
) -> None:
    """Register or override pricing for a specific model at runtime."""
    global _PRICING_TABLE
    if _PRICING_TABLE is None:
        load_model_pricing()

    _PRICING_TABLE[model_name.lower().strip()] = {
        "input_cost_per_million": float(input_cost_per_million),
        "output_cost_per_million": float(output_cost_per_million),
        "embedding_cost_per_million": float(embedding_cost_per_million),
        "compute_cost_per_second": float(compute_cost_per_second),
    }


def get_model_rates(model_name: Optional[str]) -> Dict[str, float]:
    """Resolve pricing rates for a given model with fuzzy and prefix matching."""
    global _PRICING_TABLE
    if _PRICING_TABLE is None:
        load_model_pricing()

    raw_name = (model_name or "default").lower().strip()

    # Strip prefixes like "models/" from Gemini API
    if raw_name.startswith("models/"):
        raw_name = raw_name[len("models/"):]

    # 1. Exact match
    if raw_name in _PRICING_TABLE:
        return _PRICING_TABLE[raw_name]

    # 2. Ollama / local check
    if "ollama" in raw_name or "local" in raw_name or raw_name.startswith("llama") or raw_name.startswith("mistral"):
        if "ollama" in _PRICING_TABLE:
            return _PRICING_TABLE["ollama"]

    # 3. Substring match
    for key, rates in _PRICING_TABLE.items():
        if key in raw_name or raw_name in key:
            return rates

    # 4. Fallback to default
    return _PRICING_TABLE.get("default", DEFAULT_FALLBACK_RATES["default"])


def calculate_request_cost(
    model: Optional[str],
    input_tokens: Optional[int] = None,
    output_tokens: Optional[int] = None,
    embedding_tokens: Optional[int] = None,
    latency_ms: Optional[float] = None,
) -> CostBreakdown:
    """
    Calculate the total cost in USD for a request based on model rates.
    Handles None token counts gracefully without crashing.
    """
    model_name = (model or "default").strip()
    rates = get_model_rates(model_name)

    input_rate = rates.get("input_cost_per_million", 0.0)
    output_rate = rates.get("output_cost_per_million", 0.0)
    embedding_rate = rates.get("embedding_cost_per_million", 0.0)
    compute_rate = rates.get("compute_cost_per_second", 0.0)

    # 1. Input tokens cost
    input_cost = 0.0
    if input_tokens is not None and input_tokens > 0:
        input_cost = (float(input_tokens) / 1_000_000.0) * input_rate

    # 2. Output tokens cost
    output_cost = 0.0
    if output_tokens is not None and output_tokens > 0:
        output_cost = (float(output_tokens) / 1_000_000.0) * output_rate

    # 3. Embedding tokens cost
    embedding_cost = 0.0
    if embedding_tokens is not None and embedding_tokens > 0:
        embedding_cost = (float(embedding_tokens) / 1_000_000.0) * embedding_rate

    # 4. Compute cost (e.g. for self-hosted/Ollama compute TCO)
    compute_cost = 0.0
    if latency_ms is not None and latency_ms > 0 and compute_rate > 0:
        compute_cost = (float(latency_ms) / 1000.0) * compute_rate

    total_cost = input_cost + output_cost + embedding_cost + compute_cost

    return CostBreakdown(
        model=model_name,
        input_cost_usd=round(input_cost, 8),
        output_cost_usd=round(output_cost, 8),
        embedding_cost_usd=round(embedding_cost, 8),
        compute_cost_usd=round(compute_cost, 8),
        total_cost_usd=round(total_cost, 8),
        rates_applied={
            "input_per_million": input_rate,
            "output_per_million": output_rate,
            "embedding_per_million": embedding_rate,
            "compute_per_second": compute_rate,
        },
    )
