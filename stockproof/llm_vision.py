"""Multi-provider Vision + Text LLM extraction router with live model discovery and evidence guards.

Supports NVIDIA NIM, OpenRouter, Groq, Google Gemini, Together, Fireworks, Mistral, OpenAI,
HuggingFace Router, and local OpenAI-compatible servers (Ollama/vLLM/LM Studio), with automatic
live `/models` discovery, ranked vision/text model selection, generous token/timeout budgets for
slow/large models, multi-model fallback, and deterministic offline RapidOCR fallback.

Engine rule 8.1: never imports store, sqlite3, or http.
"""

import base64
import json
import math
import os
import re
import time
import unicodedata
from pathlib import Path

from .documents import DocumentError, normalize_indic_digits, parse_date


ALLOWED_KINDS = frozenset({"opening", "invoice", "sale", "return"})
MAX_ITEMS = 200
IMAGE_MIMES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}
DEFAULT_TIMEOUT_S = 120.0
DEFAULT_MAX_TOKENS = 4096
PROBE_TIMEOUT_S = 20.0

ZERO_RETENTION_HEADERS = {
    "X-Data-Retention": "none",
    "X-No-Store": "true",
    "Cache-Control": "no-store",
}
LLM_DATA_MINIMIZATION = {
    "sent_for_extraction": ["document_image_bytes", "local_ocr_reference_lines"],
    "never_sent": [
        "sqlite_vault_db",
        "sealed_versions",
        "reconciliation_balances",
        "product_catalog",
        "policy_sum_insured",
        "surveyor_shares",
    ],
    "zero_retention_headers": True,
    "provider_retention": "Stateless extraction request only; structured JSON returns to local device.",
}

# Provider registry ordered by priority (NVIDIA NIM first when configured)
PROVIDERS = [
    {
        "id": "nvidia",
        "name": "NVIDIA NIM",
        "env_keys": ("NVIDIA_API_KEY", "NVAPI_KEY", "NIM_API_KEY"),
        "base_url": "https://integrate.api.nvidia.com/v1",
        "protocol": "openai",
        "preferred_vision": (
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "google/gemma-3-12b-it",
            "google/gemma-3-4b-it",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
            "qwen/qwen2.5-vl-72b-instruct",
            "meta/llama-3.2-90b-vision-instruct",
            "meta/llama-4-maverick-17b-128e-instruct",
            "meta/llama-4-scout-17b-16e-instruct",
            "nvidia/llama-3.1-nemotron-nano-vl-8b-v1",
            "mistralai/mistral-small-3.1-24b-instruct-2503",
            "google/gemma-3-27b-it",
            "meta/llama-3.2-11b-vision-instruct",
            "qwen/qwen2.5-vl-7b-instruct",
            "nvidia/nemotron-parse",
        ),
        "preferred_text": (
            "nvidia/nemotron-3.5-bolt-e4b",
            "minimaxai/minimax-m3.1-flash",
            "z-ai/glm-5.3-flash",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "qwen/qwen4-35b-a3b",
            "moonshotai/kimi-k3.1-pro",
            "meta/llama-3.3-70b-instruct",
            "qwen/qwen2.5-72b-instruct",
        ),
    },
    {
        "id": "local",
        "name": "Local OpenAI-compatible (Ollama/vLLM)",
        "env_keys": ("STOCKPROOF_LLM_URL",),
        "base_url": None,
        "protocol": "openai_local",
        "preferred_vision": ("qwen2.5-vl", "qwen2.5vl", "llama3.2-vision", "minicpm-v", "gemma3", "llava"),
        "preferred_text": ("qwen2.5", "llama3.3", "llama3.1", "mistral"),
    },
    {
        "id": "groq",
        "name": "Groq",
        "env_keys": ("GROQ_API_KEY",),
        "base_url": "https://api.groq.com/openai/v1",
        "protocol": "openai",
        "preferred_vision": (
            "meta-llama/llama-4-scout-17b-16e-instruct",
            "meta-llama/llama-4-maverick-17b-128e-instruct",
            "llama-3.2-11b-vision-preview",
            "llama-3.2-90b-vision-preview",
        ),
        "preferred_text": ("llama-3.3-70b-versatile", "qwen-qwq-32b", "llama-3.1-8b-instant"),
    },
    {
        "id": "gemini",
        "name": "Google Gemini",
        "env_keys": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "base_url": "google-genai",
        "protocol": "gemini",
        "preferred_vision": ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
        "preferred_text": ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "env_keys": ("OPENROUTER_API_KEY",),
        "base_url": "https://openrouter.ai/api/v1",
        "protocol": "openai",
        "preferred_vision": (
            "qwen/qwen2.5-vl-72b-instruct:free",
            "google/gemini-2.5-flash",
            "meta-llama/llama-4-scout:free",
            "google/gemma-3-27b-it:free",
            "meta-llama/llama-3.2-11b-vision-instruct:free",
        ),
        "preferred_text": ("meta-llama/llama-3.3-70b-instruct:free", "google/gemini-2.5-flash"),
    },
    {
        "id": "together",
        "name": "Together AI",
        "env_keys": ("TOGETHER_API_KEY",),
        "base_url": "https://api.together.xyz/v1",
        "protocol": "openai",
        "preferred_vision": ("meta-llama/Llama-4-Maverick-17B-128E-Instruct-FP8", "Qwen/Qwen2.5-VL-72B-Instruct"),
        "preferred_text": ("meta-llama/Llama-3.3-70B-Instruct-Turbo",),
    },
    {
        "id": "fireworks",
        "name": "Fireworks AI",
        "env_keys": ("FIREWORKS_API_KEY",),
        "base_url": "https://api.fireworks.ai/inference/v1",
        "protocol": "openai",
        "preferred_vision": ("accounts/fireworks/models/llama4-maverick-instruct-basic", "accounts/fireworks/models/qwen2p5-vl-32b-instruct"),
        "preferred_text": ("accounts/fireworks/models/llama-v3p3-70b-instruct",),
    },
    {
        "id": "mistral",
        "name": "Mistral AI",
        "env_keys": ("MISTRAL_API_KEY",),
        "base_url": "https://api.mistral.ai/v1",
        "protocol": "openai",
        "preferred_vision": ("pixtral-large-latest", "mistral-small-latest", "pixtral-12b-2409"),
        "preferred_text": ("mistral-large-latest", "mistral-small-latest"),
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "env_keys": ("OPENAI_API_KEY",),
        "base_url": "https://api.openai.com/v1",
        "protocol": "openai",
        "preferred_vision": ("gpt-4.1-mini", "gpt-4o-mini", "gpt-4o"),
        "preferred_text": ("gpt-4.1-mini", "gpt-4o-mini"),
    },
    {
        "id": "huggingface",
        "name": "HuggingFace Router",
        "env_keys": ("HF_TOKEN", "HUGGINGFACE_API_KEY"),
        "base_url": "https://router.huggingface.co/v1",
        "protocol": "openai",
        "preferred_vision": ("Qwen/Qwen2.5-VL-72B-Instruct", "meta-llama/Llama-3.2-11B-Vision-Instruct"),
        "preferred_text": ("meta-llama/Llama-3.3-70B-Instruct",),
    },
    {
        "id": "anthropic",
        "name": "Anthropic Claude",
        "env_keys": ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY"),
        "base_url": "https://api.anthropic.com/v1",
        "protocol": "openai",
        "preferred_vision": ("claude-sonnet-4-20250514", "claude-3-7-sonnet-latest", "claude-3-5-sonnet-latest", "claude-3-5-haiku-latest"),
        "preferred_text": ("claude-sonnet-4-20250514", "claude-3-5-haiku-latest"),
    },
    {
        "id": "xai",
        "name": "xAI Grok",
        "env_keys": ("XAI_API_KEY",),
        "base_url": "https://api.x.ai/v1",
        "protocol": "openai",
        "preferred_vision": ("grok-2-vision-latest", "grok-2-vision-1212"),
        "preferred_text": ("grok-3-mini-beta", "grok-2-latest"),
    },
    {
        "id": "sambanova",
        "name": "SambaNova",
        "env_keys": ("SAMBANOVA_API_KEY",),
        "base_url": "https://api.sambanova.ai/v1",
        "protocol": "openai",
        "preferred_vision": ("Llama-3.2-90B-Vision-Instruct", "Llama-3.2-11B-Vision-Instruct"),
        "preferred_text": ("Meta-Llama-3.3-70B-Instruct", "Qwen2.5-72B-Instruct"),
    },
    {
        "id": "cerebras",
        "name": "Cerebras",
        "env_keys": ("CEREBRAS_API_KEY",),
        "base_url": "https://api.cerebras.ai/v1",
        "protocol": "openai",
        "preferred_vision": (),
        "preferred_text": ("llama-3.3-70b", "llama3.1-8b"),
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "env_keys": ("DEEPSEEK_API_KEY",),
        "base_url": "https://api.deepseek.com/v1",
        "protocol": "openai",
        "preferred_vision": (),
        "preferred_text": ("deepseek-chat",),
    },
    {
        "id": "github",
        "name": "GitHub Models",
        "env_keys": ("GITHUB_MODELS_TOKEN",),
        "base_url": "https://models.inference.ai.azure.com",
        "protocol": "openai",
        "preferred_vision": ("gpt-4o-mini", "gpt-4o", "Llama-3.2-11B-Vision-Instruct"),
        "preferred_text": ("gpt-4o-mini", "Meta-Llama-3.3-70B-Instruct"),
    },
]

VISION_KEYWORDS = ("vision", "-vl", "vl-", "omni", "pixtral", "nemotron-parse", "gemma-3", "llama-4", "multimodal", "phi-3.5-vision", "phi-4-multimodal", "gpt-4o", "gpt-4.1", "gemini-2", "gemini-1.5", "claude-3", "claude-sonnet-4", "claude-opus-4", "grok-2-vision", "llava", "minicpm-v")
EXCLUDE_KEYWORDS = ("embed", "rerank", "whisper", "tts", "audio", "speech", "diffusion", "flux", "sdxl", "guard", "moderation", "reward", "retriever", "bge-", "e5-", "starcoder", "gliner", "video-detector", "nvclip", "translate", "decider", "calibration", "nemoguard", "nemoretriever")

_DISCOVERY_CACHE = {}

EXTRACTION_PROMPT = (
    "You are an Indian retail stock-invoice extraction engine for StockProof. "
    "Read the attached invoice image/document and the optional local OCR text. "
    "Extract EVERY visible detail faithfully without guessing or inventing missing numbers. "
    "If a carton/box pack factor is blank on the page, leave units_per_pack as empty string. "
    "Return ONLY valid JSON matching this exact object shape:\n"
    "{\n"
    '  "document_kind": "opening" | "invoice" | "sale" | "return",\n'
    '  "document_id": "string",\n'
    '  "document_date": "YYYY-MM-DD or empty string",\n'
    '  "issuer": "vendor/supplier name",\n'
    '  "issuer_gstin": "15-char GSTIN or empty string",\n'
    '  "buyer_name": "buyer/shop name or empty string",\n'
    '  "buyer_gstin": "15-char GSTIN or empty string",\n'
    '  "invoice_total": number or null,\n'
    '  "taxable_value": number or null,\n'
    '  "tax_amount": number or null,\n'
    '  "payment_terms": "string",\n'
    '  "notes": "string",\n'
    '  "items": [\n'
    "    {\n"
    '      "item": "exact product description",\n'
    '      "sku": "explicit SKU if printed else empty string",\n'
    '      "hsn": "HSN/SAC code if printed else empty string",\n'
    '      "quantity": "printed quantity string",\n'
    '      "unit": "printed unit (pack/carton/box/bottle/bag/piece/etc)",\n'
    '      "units_per_pack": "printed integer pack factor or empty string",\n'
    '      "unit_cost": "printed rate per retail unit or empty string",\n'
    '      "line_total": number or null,\n'
    '      "source_excerpt": "verbatim line text from the invoice",\n'
    '      "confidence": number between 0 and 1\n'
    "    }\n"
    "  ]\n"
    "}"
)


_DOTENV_STATE = {"mtime": None, "keys": set()}


def load_local_dotenv(root_dir=None):
    """Load or hot-reload key=value entries from a local .env file without overriding external OS env vars."""
    base = Path(root_dir) if root_dir else Path(__file__).resolve().parents[1]
    env_file = base / ".env"
    if not env_file.is_file():
        return 0
    try:
        mtime = env_file.stat().st_mtime
        mtime_changed = (root_dir is None) and (_DOTENV_STATE["mtime"] is not None) and (mtime != _DOTENV_STATE["mtime"])
        parsed = {}
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, _, val = stripped.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                parsed[key] = val
        if mtime_changed:
            for prev_key in list(_DOTENV_STATE["keys"]):
                if prev_key not in parsed or not parsed[prev_key]:
                    os.environ.pop(prev_key, None)
                    _DOTENV_STATE["keys"].discard(prev_key)
            _DISCOVERY_CACHE.clear()
        loaded = 0
        for key, val in parsed.items():
            if not val:
                continue
            if not os.environ.get(key) or (mtime_changed and key in _DOTENV_STATE["keys"]):
                os.environ[key] = val
                if root_dir is None:
                    _DOTENV_STATE["keys"].add(key)
                loaded += 1
        if root_dir is None:
            _DOTENV_STATE["mtime"] = mtime
        return loaded
    except OSError:
        return 0


def _provider_secret(spec):
    for key in spec["env_keys"]:
        val = (os.environ.get(key) or "").strip()
        if val:
            return val
    return ""


def _configured_providers():
    load_local_dotenv()
    active = []
    for spec in PROVIDERS:
        secret = _provider_secret(spec)
        if not secret:
            continue
        item = dict(spec)
        if spec["protocol"] == "openai_local":
            item["base_url"] = secret
            item["api_key"] = (os.environ.get("STOCKPROOF_LLM_KEY") or "local-no-key").strip()
        else:
            item["api_key"] = secret
        active.append(item)
    priority_raw = (os.environ.get("STOCKPROOF_LLM_PRIORITY") or "").strip()
    if priority_raw and len(active) > 1:
        order = [p.strip().lower() for p in priority_raw.split(",") if p.strip()]
        rank_map = {pid: i for i, pid in enumerate(order)}
        active.sort(key=lambda item: (rank_map.get(item["id"], len(order)), PROVIDERS.index(next(s for s in PROVIDERS if s["id"] == item["id"]))))
    return active


def rank_models(available_ids, preferred, *, vision_only=False):
    """Rank live discovered model IDs, preferring explicit top models then keyword matches."""
    clean = [m for m in available_ids if isinstance(m, str) and m.strip()]
    clean = [m for m in clean if not any(bad in m.lower() for bad in EXCLUDE_KEYWORDS)]
    available_lower = {m.lower(): m for m in clean}

    ranked = []
    seen = set()
    for pref in preferred:
        pl = pref.lower()
        if pl in available_lower and available_lower[pl] not in seen:
            ranked.append(available_lower[pl])
            seen.add(available_lower[pl])
        else:
            for m in clean:
                if m not in seen and pl in m.lower():
                    ranked.append(m)
                    seen.add(m)
                    break

    for m in clean:
        if m in seen:
            continue
        ml = m.lower()
        if vision_only:
            if any(k in ml for k in VISION_KEYWORDS):
                ranked.append(m)
                seen.add(m)
        else:
            ranked.append(m)
            seen.add(m)
    return ranked


SECRET_TOKEN_RE = re.compile(r"(?:Bearer\s+[A-Za-z0-9._\-]+|nvapi-[A-Za-z0-9_\-]+|sk-[A-Za-z0-9_\-]{10,}|gsk_[A-Za-z0-9_\-]{10,}|AIza[A-Za-z0-9_\-]{15,}|hf_[A-Za-z0-9_\-]{10,})", re.I)


def _scrub_secret(message, secret=""):
    text = str(message or "")
    if secret and len(secret) >= 6:
        text = text.replace(secret, "[REDACTED_KEY]")
    return SECRET_TOKEN_RE.sub("[REDACTED_KEY]", text)[:200]


def probe_provider(spec, *, fetcher=None):
    """Ping a provider API key, fetch its live available models list, and rank best vision & text models."""
    t0 = time.perf_counter()
    try:
        if fetcher is not None:
            model_ids = list(fetcher(spec))
        elif spec["protocol"] == "gemini":
            from google import genai
            client = genai.Client(api_key=spec["api_key"])
            model_ids = [
                (m.name.split("/", 1)[1] if m.name.startswith("models/") else m.name)
                for m in client.models.list()
                if getattr(m, "name", None)
            ]
        else:
            import httpx
            url = spec["base_url"].rstrip("/") + "/models"
            headers = {"Authorization": f"Bearer {spec['api_key']}", **ZERO_RETENTION_HEADERS}
            with httpx.Client(timeout=PROBE_TIMEOUT_S) as client:
                resp = client.get(url, headers=headers)
                if resp.status_code >= 400:
                    raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")
                payload = resp.json()
            raw_list = payload.get("data", payload) if isinstance(payload, dict) else payload
            model_ids = [
                m["id"] for m in (raw_list or [])
                if isinstance(m, dict) and isinstance(m.get("id"), str)
            ]
        vision = rank_models(model_ids, spec["preferred_vision"], vision_only=True)
        text = rank_models(model_ids, spec["preferred_text"], vision_only=False)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        result = {
            "provider": spec["id"],
            "name": spec["name"],
            "ok": True,
            "latency_ms": elapsed_ms,
            "total_models": len(model_ids),
            "vision_models": vision[:12],
            "text_models": text[:12],
            "selected_vision": vision[0] if vision else None,
            "selected_text": text[0] if text else None,
            "error": None,
        }
        _DISCOVERY_CACHE[spec["id"]] = {"at": time.time(), "result": result}
        return result
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "provider": spec["id"],
            "name": spec["name"],
            "ok": False,
            "latency_ms": elapsed_ms,
            "total_models": 0,
            "vision_models": [],
            "text_models": [],
            "selected_vision": None,
            "selected_text": None,
            "error": _scrub_secret(exc, spec.get("api_key", "")),
        }


def probe_all_providers(provider_filter=None, *, fetcher=None):
    """Ping all configured providers (or a single provider ID) and return their live model catalogs."""
    configured = _configured_providers()
    if provider_filter:
        configured = [p for p in configured if p["id"] == provider_filter]
    results = [probe_provider(spec, fetcher=fetcher) for spec in configured]
    return {
        "configured_count": len(configured),
        "healthy_count": sum(1 for r in results if r["ok"]),
        "providers": results,
        "supported_env_keys": [k for spec in PROVIDERS for k in spec["env_keys"]],
    }


def _clean_str(value, limit=200):
    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value))
    text = "".join(" " if (ord(ch) < 32 or unicodedata.category(ch) in {"Cc", "Cf"}) else ch for ch in text)
    return " ".join(text.split())[:limit]


def _clean_money(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if not math.isfinite(value) or value < 0 or value > 1_000_000_000_000:
            return None
        return round(float(value), 2)
    text = normalize_indic_digits(_clean_str(value, 40))
    text = re.sub(r"^(?:rs\.?|inr|₹)\s*", "", text, flags=re.IGNORECASE).replace(",", "").strip()
    if not text or not re.fullmatch(r"\d+(?:\.\d{1,4})?", text, re.ASCII):
        return None
    num = float(text)
    if not math.isfinite(num) or num < 0 or num > 1_000_000_000_000:
        return None
    return round(num, 2)


def llm_status():
    """Return configured Vision/Text LLM backend metadata without exposing secrets."""
    configured = _configured_providers()
    custom_model = (os.environ.get("STOCKPROOF_LLM_MODEL") or "").strip()
    if configured:
        primary = configured[0]
        cached = (_DISCOVERY_CACHE.get(primary["id"]) or {}).get("result")
        chosen_model = (
            custom_model
            or (cached["selected_vision"] if cached and cached.get("selected_vision") else None)
            or (primary["preferred_vision"][0] if primary["preferred_vision"] else "auto")
        )
        fallback_names = [p["name"] for p in configured[1:]]
        fallback_note = (
            f" Mutual fallback ring: {' -> '.join(p['id'] for p in configured)} -> local_ocr."
            if fallback_names
            else " Fallback: secondary Vision/Text models -> local two-pass OCR."
        )
        return {
            "configured": True,
            "provider": primary["id"],
            "provider_name": primary["name"],
            "model": chosen_model,
            "configured_providers": [p["id"] for p in configured],
            "fallback_providers": [p["id"] for p in configured[1:]],
            "mutual_fallback": len(configured) > 1,
            "discovered": cached is not None,
            "data_minimization": dict(LLM_DATA_MINIMIZATION),
            "note": f"Vision + Text LLM active via {primary['name']} ({len(configured)} provider(s) configured).{fallback_note}",
        }
    return {
        "configured": False,
        "provider": "local_ocr_only",
        "provider_name": "Local RapidOCR + ZBar QR",
        "model": "RapidOCR-two-pass + ZBar-QR",
        "configured_providers": [],
        "discovered": False,
        "data_minimization": dict(LLM_DATA_MINIMIZATION),
        "note": (
            "Running local two-pass RapidOCR + e-invoice QR. Set NVIDIA_API_KEY, GROQ_API_KEY, "
            "GEMINI_API_KEY, OPENROUTER_API_KEY, OPENAI_API_KEY or STOCKPROOF_LLM_URL to enable Vision + Text LLM."
        ),
    }


def _strip_json_fences(raw_text):
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start:end + 1]
    return text


GSTIN_STRICT_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
GSTIN_FIND_RE = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z][Z2][0-9A-Z])\b")


def normalize_gstin(raw_value, ocr_text=""):
    """Normalize common camera-moire GSTIN slips (pos-14 2->Z, 1-char insertion) when corroborated."""
    cleaned = re.sub(r"[\s\-]", "", _clean_str(raw_value, 32).upper())
    if not cleaned:
        return ""
    if GSTIN_STRICT_RE.match(cleaned):
        return cleaned
    if len(cleaned) == 15 and cleaned[13] == "2":
        fixed = cleaned[:13] + "Z" + cleaned[14:]
        if GSTIN_STRICT_RE.match(fixed):
            return fixed
    if ocr_text:
        ocr_candidates = []
        for match in GSTIN_FIND_RE.findall(ocr_text.upper()):
            norm_cand = match[:13] + "Z" + match[14:] if match[13] == "2" else match
            if GSTIN_STRICT_RE.match(norm_cand) and norm_cand not in ocr_candidates:
                ocr_candidates.append(norm_cand)
        if len(cleaned) == 16:
            deletions = {cleaned[:i] + cleaned[i + 1:] for i in range(16)}
            hits = [c for c in ocr_candidates if c in deletions]
            if len(hits) == 1:
                return hits[0]
        elif len(cleaned) == 14:
            hits = [
                c for c in ocr_candidates
                if any(c[:i] + c[i + 1:] == cleaned for i in range(15))
            ]
            if len(hits) == 1:
                return hits[0]
    return cleaned


def sanitize_llm_payload(raw_obj, ocr_text=""):
    """Validate and sanitize a raw Vision/Text LLM JSON response and cross-check quantities against OCR."""
    if not isinstance(raw_obj, dict):
        raise DocumentError("LLM response was not a JSON object.")

    kind = _clean_str(raw_obj.get("document_kind"), 20).lower()
    if kind not in ALLOWED_KINDS:
        kind = "invoice"

    raw_date = _clean_str(raw_obj.get("document_date"), 40)
    iso_date = None
    if raw_date:
        try:
            iso_date = parse_date(raw_date).isoformat()
        except DocumentError:
            iso_date = None

    ocr_digits = set(re.findall(r"\d+", normalize_indic_digits(ocr_text or "")))
    raw_items = raw_obj.get("items")
    cleaned_items = []
    if isinstance(raw_items, list):
        for entry in raw_items[:MAX_ITEMS]:
            if not isinstance(entry, dict):
                continue
            item_name = _clean_str(entry.get("item"), 160)
            if not item_name:
                continue
            qty_str = normalize_indic_digits(_clean_str(entry.get("quantity"), 24))
            unit_str = _clean_str(entry.get("unit"), 32)
            pack_str = normalize_indic_digits(_clean_str(entry.get("units_per_pack"), 16))
            cost_str = normalize_indic_digits(_clean_str(entry.get("unit_cost"), 32))
            conf_raw = entry.get("confidence")
            conf = None
            if isinstance(conf_raw, (int, float)) and not isinstance(conf_raw, bool) and math.isfinite(conf_raw):
                conf = round(max(0.0, min(1.0, float(conf_raw))), 3)
            qty_digits = re.findall(r"\d+", qty_str)
            corroborated = (not ocr_digits) or (bool(qty_digits) and all(d in ocr_digits for d in qty_digits))
            cleaned_items.append({
                "item": item_name,
                "sku": _clean_str(entry.get("sku"), 48),
                "hsn": _clean_str(entry.get("hsn"), 16),
                "quantity": qty_str,
                "unit": unit_str,
                "units_per_pack": pack_str,
                "unit_cost": cost_str,
                "line_total": _clean_money(entry.get("line_total")),
                "source_excerpt": _clean_str(entry.get("source_excerpt"), 300),
                "confidence": conf,
                "ocr_corroborated": corroborated,
            })

    return {
        "document_kind": kind,
        "document_id": _clean_str(raw_obj.get("document_id"), 64),
        "document_date": iso_date,
        "issuer": _clean_str(raw_obj.get("issuer"), 120),
        "issuer_gstin": normalize_gstin(raw_obj.get("issuer_gstin"), ocr_text),
        "buyer_name": _clean_str(raw_obj.get("buyer_name"), 120),
        "buyer_gstin": normalize_gstin(raw_obj.get("buyer_gstin"), ocr_text),
        "invoice_total": _clean_money(raw_obj.get("invoice_total")),
        "taxable_value": _clean_money(raw_obj.get("taxable_value")),
        "tax_amount": _clean_money(raw_obj.get("tax_amount")),
        "payment_terms": _clean_str(raw_obj.get("payment_terms"), 120),
        "notes": _clean_str(raw_obj.get("notes"), 300),
        "items": cleaned_items,
    }


def _timeout_s():
    try:
        return max(10.0, min(300.0, float(os.environ.get("STOCKPROOF_LLM_TIMEOUT") or DEFAULT_TIMEOUT_S)))
    except ValueError:
        return DEFAULT_TIMEOUT_S


def _max_tokens():
    try:
        return max(512, min(16384, int(os.environ.get("STOCKPROOF_LLM_MAX_TOKENS") or DEFAULT_MAX_TOKENS)))
    except ValueError:
        return DEFAULT_MAX_TOKENS


def _call_gemini(api_key, data, mime_type, ocr_text, model):
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = EXTRACTION_PROMPT
    if ocr_text:
        prompt += f"\n\nLocal two-pass OCR reference text:\n{ocr_text[:8000]}"
    parts = [prompt]
    if mime_type in {"image/png", "image/jpeg", "application/pdf"}:
        parts.append(types.Part.from_bytes(data=data, mime_type=mime_type))
    response = client.models.generate_content(
        model=model,
        contents=parts,
        config=types.GenerateContentConfig(
            temperature=0.0,
            max_output_tokens=_max_tokens(),
            response_mime_type="application/json",
        ),
    )
    return response.text or ""


def _call_openai_protocol(spec, data, mime_type, ocr_text, model, *, include_image=True):
    from openai import OpenAI

    client = OpenAI(
        api_key=spec["api_key"],
        base_url=spec["base_url"],
        timeout=_timeout_s(),
        default_headers=dict(ZERO_RETENTION_HEADERS),
    )
    prompt = EXTRACTION_PROMPT
    if ocr_text:
        prompt += f"\n\nLocal two-pass OCR reference text:\n{ocr_text[:8000]}"
    if include_image and mime_type in {"image/png", "image/jpeg"}:
        b64 = base64.b64encode(data).decode("ascii")
        content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
        ]
    else:
        content = prompt
    resp = client.chat.completions.create(
        model=model,
        temperature=0.0,
        max_tokens=_max_tokens(),
        messages=[{"role": "user", "content": content}],
    )
    return (resp.choices[0].message.content if resp.choices else "") or ""


def _candidate_models_for(spec, *, is_primary=False):
    """Return ordered (model_id, include_image) attempts using live discovered models when available."""
    custom_model = (os.environ.get("STOCKPROOF_LLM_MODEL") or "").strip()
    if custom_model:
        if ":" in custom_model:
            target_prov, _, target_model = custom_model.partition(":")
            if target_prov.strip().lower() == spec["id"] and target_model.strip():
                return [(target_model.strip(), True)]
        elif is_primary:
            return [(custom_model, True)]

    cached = _DISCOVERY_CACHE.get(spec["id"])
    if not cached or (time.time() - cached["at"]) > 1800:
        discovered = probe_provider(spec)
    else:
        discovered = cached["result"]

    attempts = []
    if discovered.get("ok"):
        for m in discovered.get("vision_models", [])[:3]:
            attempts.append((m, True))
        for m in discovered.get("text_models", [])[:1]:
            attempts.append((m, False))
    if not attempts:
        for m in spec["preferred_vision"][:2]:
            attempts.append((m, True))
        for m in spec["preferred_text"][:1]:
            attempts.append((m, False))
    return attempts


def build_mutual_fallback_plan(configured):
    """Interleave all configured providers round-robin so every provider acts as immediate fallback for every other.

    Order:
      1. Top-1 Vision model of each configured provider (P1:V1 -> P2:V1 -> P3:V1 ...)
      2. Secondary Vision models round-robin across providers (P1:V2 -> P2:V2 ..., P1:V3 -> P2:V3 ...)
      3. Text + local-OCR models round-robin across providers (P1:T1 -> P2:T1 ...)
    """
    per_provider_vision = []
    per_provider_text = []
    for idx, spec in enumerate(configured):
        candidates = _candidate_models_for(spec, is_primary=(idx == 0))
        vis = [(spec, m, True, None) for m, inc in candidates if inc]
        txt = [(spec, m, False, None) for m, inc in candidates if not inc]
        if vis:
            per_provider_vision.append(vis)
        if txt:
            per_provider_text.append(txt)

    vision_queue = []
    max_vis_depth = max((len(v) for v in per_provider_vision), default=0)
    for depth in range(max_vis_depth):
        for vis_list in per_provider_vision:
            if depth < len(vis_list):
                vision_queue.append(vis_list[depth])

    text_queue = []
    max_txt_depth = max((len(t) for t in per_provider_text), default=0)
    for depth in range(max_txt_depth):
        for txt_list in per_provider_text:
            if depth < len(txt_list):
                text_queue.append(txt_list[depth])

    return [*vision_queue, *text_queue]


def _is_fatal_auth_error(err_msg):
    low = (err_msg or "").lower()
    return any(tok in low for tok in ("401", "402", "403", "invalid_api_key", "incorrect api key", "unauthorized", "payment required", "insufficient_quota"))


def extract_scan_with_llm(name, data, ocr_text="", *, caller=None, provider_filter=None, attempts_override=None):
    """Run Vision + Text LLM extraction across all configured providers with mutual round-robin fallback."""
    suffix = Path(str(name)).suffix.lower()
    mime_type = IMAGE_MIMES.get(suffix, "application/octet-stream")
    chain = []

    if caller is not None:
        t0 = time.perf_counter()
        raw_text = caller(name, data, mime_type, ocr_text)
        cleaned_json = _strip_json_fences(raw_text)
        try:
            parsed = json.loads(cleaned_json)
        except (ValueError, RecursionError) as exc:
            raise DocumentError("Vision LLM returned malformed JSON.") from exc
        latency = round((time.perf_counter() - t0) * 1000.0, 1)
        chain.append({"tier": "custom", "provider": "custom", "model": "custom-vlm", "mode": "vision+ocr", "ok": True, "latency_ms": latency, "error": None})
        return {
            "provider": "custom",
            "model": "custom-vlm",
            "mode": "vision+ocr",
            "latency_ms": latency,
            "fallback_used": False,
            "fallback_chain": chain,
            "extracted": sanitize_llm_payload(parsed, ocr_text=ocr_text),
        }

    configured = _configured_providers()
    if provider_filter:
        configured = [p for p in configured if p["id"] == provider_filter]
    if not configured and not attempts_override:
        return None

    if attempts_override is not None:
        vision_queue = [(s, m, inc, fn) for s, m, inc, fn in attempts_override if inc]
        text_queue = [(s, m, inc, fn) for s, m, inc, fn in attempts_override if not inc]
        plan = [*vision_queue, *text_queue]
    else:
        plan = build_mutual_fallback_plan(configured)

    errors = []
    dead_auth_providers = set()
    for idx, (spec, model, include_image, custom_fn) in enumerate(plan, start=1):
        if spec["id"] in dead_auth_providers:
            continue
        if not include_image and not ocr_text:
            continue
        mode = "vision+ocr" if (include_image and mime_type in {"image/png", "image/jpeg", "application/pdf"}) else "text+ocr"
        tier = f"tier_{idx}_{'vision' if include_image else 'text'}"
        t0 = time.perf_counter()
        try:
            if custom_fn is not None:
                raw_text = custom_fn(spec, model, include_image, data, mime_type, ocr_text)
            elif spec["protocol"] == "gemini":
                raw_text = _call_gemini(spec["api_key"], data, mime_type, ocr_text, model)
            else:
                raw_text = _call_openai_protocol(spec, data, mime_type, ocr_text, model, include_image=include_image)
            cleaned_json = _strip_json_fences(raw_text)
            parsed = json.loads(cleaned_json)
            sanitized = sanitize_llm_payload(parsed, ocr_text=ocr_text)
            if not sanitized.get("items") and not sanitized.get("document_id"):
                raise ValueError("Model returned empty extraction without items or document ID.")
            latency = round((time.perf_counter() - t0) * 1000.0, 1)
            chain.append({"tier": tier, "provider": spec["id"], "model": model, "mode": mode, "ok": True, "latency_ms": latency, "error": None})
            failed_before = [c for c in chain[:-1] if not c["ok"]]
            return {
                "provider": spec["id"],
                "model": model,
                "mode": mode,
                "latency_ms": latency,
                "fallback_used": len(failed_before) > 0,
                "failed_providers": list(dict.fromkeys(c["provider"] for c in failed_before)),
                "fallback_chain": chain,
                "extracted": sanitized,
            }
        except Exception as exc:
            latency = round((time.perf_counter() - t0) * 1000.0, 1)
            err_msg = _scrub_secret(exc, spec.get("api_key", ""))
            if _is_fatal_auth_error(err_msg):
                dead_auth_providers.add(spec["id"])
            chain.append({"tier": tier, "provider": spec["id"], "model": model, "mode": mode, "ok": False, "latency_ms": latency, "error": err_msg})
            errors.append(f"{spec['id']}:{model}: {err_msg}")
            continue

    err = DocumentError("All configured LLM models failed: " + " | ".join(errors[:6]))
    err.fallback_chain = chain
    return {"provider": None, "model": None, "mode": "failed", "latency_ms": 0.0, "fallback_used": True, "fallback_chain": chain, "error": str(err), "extracted": None}
