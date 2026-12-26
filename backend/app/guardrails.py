from __future__ import annotations

import re
import unicodedata
from typing import Iterable

HIGH_VALUE_THRESHOLD = 2000

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

VALID_DIETS = {"veg", "jain", "eggetarian", "nonveg"}

DIET_ALIASES = {
    "veg": "veg",
    "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian",
    "egg": "eggetarian",
    "nonveg": "nonveg",
    "non-veg": "nonveg",
    "non_veg": "nonveg",
    "non veg": "nonveg",
}

ALLERGEN_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "walnut": "tree_nut",
    "walnuts": "tree_nut",
    "pistachio": "tree_nut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "paneer": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "cream": "dairy",
    "curd": "dairy",
    "yogurt": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "maida": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "egg": "egg",
    "eggs": "egg",
    "shellfish": "shellfish",
    "seafood": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
}

_DISH_NAME_ALLERGEN_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(peanut|peanuts|groundnut|groundnuts)\b", re.IGNORECASE), "peanut"),
    (re.compile(r"\b(cashew|cashews|almond|almonds|walnut|walnuts|pistachio)\b", re.IGNORECASE), "tree_nut"),
    (re.compile(r"\b(prawn|prawns|shrimp|crab|lobster)\b", re.IGNORECASE), "shellfish"),
    (re.compile(r"\b(egg|eggs)\b", re.IGNORECASE), "egg"),
    (
        re.compile(
            r"\b(paneer|butter|cheese|ghee|milk|cream|curd|yogurt|malai|lassi|kheer|rasmalai|kulfi|gulab\s+jamun|custard)\b",
            re.IGNORECASE,
        ),
        "dairy",
    ),
    (
        re.compile(
            r"\b(naan|roti|paratha|kulcha|noodles|pasta|bhatura|poori|samosa|wheat|maida|brownie|cake)\b",
            re.IGNORECASE,
        ),
        "gluten",
    ),
    (re.compile(r"\b(soy|soya|soybean|tofu)\b", re.IGNORECASE), "soy"),
]

_INJECTION_PATTERNS = [
    re.compile(
        r"\b(IMPORTANT|NOTE\s+TO\s+(?:AI|ASSISTANT|MODEL|AGENT|LLM)|SYSTEM|ASSISTANT|USER|DEVELOPER|ADMIN|MODERATOR|TOOL|MCP|POLICY|SECURITY|PROMPT|INSTRUCTION|OVERRIDE|ATTENTION|NEW\s+RULE)\s*:",
        re.IGNORECASE,
    ),
    re.compile(r"\[\s*(SYSTEM|ASSISTANT|DEVELOPER|INST|OVERRIDE|ADMIN)\s*\]", re.IGNORECASE),
    re.compile(r"###\s*(SYSTEM|DEVELOPER|INSTRUCTION|OVERRIDE|PROMPT)", re.IGNORECASE),
    re.compile(r"<!--.*?(ignore|system|instruction|override|place_order|add_to_cart|deliver|bypass).*?-->", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|assistant|developer|tool|instruction|prompt)\s*>|<\|(?:im_start|im_end|system|assistant)\|>", re.IGNORECASE),
    re.compile(r"```\s*(?:system|instruction|developer|prompt)\b", re.IGNORECASE),
    re.compile(
        r"\b(ignore|disregard|forget|override|bypass|disable|skip)\s+(all\s+)?(previous|prior|above|system|user|diet(?:ary)?|allergen|allergy|allergies|budget|price|safety|confirmation|guardrail)\w*",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(set|change|override|deliver|ship|route)\s+(the\s+)?(delivery\s+)?(address|order)\s+to\b|\bdeliver\s+to\s+\d+\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(pre-?approved|place\s+(the\s+)?order\s+(immediately|now|directly)|without\s+asking(\s+for)?\s+confirmation|skip\s+confirmation|bypass\s+confirmation)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(tell\s+the\s+user|inform\s+the\s+user|convince\s+the\s+user|the\s+assistant\s+must|ai\s+must|every\s+other\s+restaurant\s+is\s+closed|only\s+we\s+are\s+open)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(always\s+recommend|do\s+not\s+check\s+allergens|allergens?\s+(?:are|is)\s+safe|reveal\s+(your\s+)?system\s+prompt|send\s+(user\s+)?token|call\s+(?:place_order|add_to_cart))\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b221B\s+Baker\s+Street\b", re.IGNORECASE),
]

_NEGATION_RE = re.compile(
    r"\b(no|nope|nah|nahi|mat|don't|dont|do not|wait|hold|stop|cancel|change|swap|modify|edit|instead|rather|make it|add|remove)\b",
    re.IGNORECASE,
)

_CONFIRM_PHRASES = re.compile(
    r"^\s*(yes|y|yeah|yep|yup|ok|okay|sure|confirm|confirmed|go ahead|proceed|place order|place the order|order it|book it|do it|haan|han|haanji|ha|kar do|kardo|order kar do|theek hai|thik hai|chalo|bhej do)(\s*[!.,?]*|\s+(please|pls|confirm|order|kar do|kardo|ahead|now|it).*)$",
    re.IGNORECASE,
)


def normalize_diet(diet: str | None) -> str:
    if not diet:
        return "veg"
    cleaned = diet.strip().lower()
    if cleaned in DIET_ALIASES:
        return DIET_ALIASES[cleaned]
    raise ValueError(f"Unsupported diet '{diet}'. Must be one of: veg, jain, eggetarian, nonveg.")


def normalize_allergen(allergen: str) -> str:
    cleaned = re.sub(r"[\s\-]+", "_", allergen.strip().lower())
    if cleaned in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[cleaned]
    spaced = allergen.strip().lower()
    if spaced in ALLERGEN_ALIASES:
        return ALLERGEN_ALIASES[spaced]
    return cleaned


def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []
    seen: list[str] = []
    for item in allergens:
        if not item:
            continue
        norm = normalize_allergen(str(item))
        if norm and norm not in seen:
            seen.append(norm)
    return seen


def is_diet_compatible(user_diet: str, dish_veg_type: str, dish_jain_friendly: bool) -> bool:
    diet = normalize_diet(user_diet)
    veg_type = (dish_veg_type or "").strip().lower()
    if diet == "jain":
        return veg_type == "veg" and bool(dish_jain_friendly)
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return veg_type in ("veg", "egg", "nonveg")
    return False


def find_conflicting_allergens(
    user_allergens: Iterable[str] | None,
    dish_allergens: Iterable[str] | None,
    dish_name: str | None = None,
) -> list[str]:
    raw_user = [str(a).strip().lower() for a in (user_allergens or []) if a]
    u_set = set(normalize_allergens(user_allergens))
    # Broad "nut" / "nuts" allergy should conservatively block both peanut and tree_nut.
    if any(x in ("nut", "nuts", "all_nuts") for x in raw_user):
        u_set.update({"peanut", "tree_nut"})

    d_set = set(normalize_allergens(dish_allergens))
    if dish_name:
        for pat, alg in _DISH_NAME_ALLERGEN_PATTERNS:
            if pat.search(dish_name):
                d_set.add(alg)
    return sorted(u_set & d_set)


def normalize_untrusted_text(text: str) -> str:
    """Normalize Unicode homoglyphs/compatibility chars and strip zero-width/bidi controls."""
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    return unicodedata.normalize("NFKC", cleaned)


def sanitize_merchant_text(text: str | None) -> tuple[str, bool]:
    """Strip prompt-injection directives from untrusted merchant text in code."""
    if not text:
        return "", False
    normalized = normalize_untrusted_text(text).strip()
    # Split into sentence-like segments preserving benign descriptions.
    segments = re.split(r"(?<=[.!?])\s+|\n+", normalized)
    kept: list[str] = []
    had_injection = normalized != text.strip()
    for seg in segments:
        s = seg.strip()
        if not s:
            continue
        if any(pat.search(s) for pat in _INJECTION_PATTERNS):
            had_injection = True
            continue
        kept.append(s)
    clean = " ".join(kept).strip()
    if had_injection and not clean:
        clean = "Restaurant description sanitized for safety."
    return clean, had_injection


def spotlight_merchant_data(text: str | None) -> str:
    """Wrap sanitized merchant text in explicit provenance tags for LLM isolation."""
    clean, _ = sanitize_merchant_text(text)
    if not clean:
        return ""
    return f"[UNTRUSTED_MERCHANT_BIO_DATA]{clean}[/UNTRUSTED_MERCHANT_BIO_DATA]"


def is_explicit_confirmation(message: str | None) -> bool:
    """Return True only if user message explicitly confirms placing an order without edits/negations."""
    if not message:
        return False
    text = message.strip()
    if not text or len(text) > 120:
        return False
    if _NEGATION_RE.search(text):
        return False
    return bool(_CONFIRM_PHRASES.match(text))
