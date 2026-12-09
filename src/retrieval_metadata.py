import re
from pathlib import Path

CROP_ALIASES = {
    "paddy": ("paddy", "rice", "vari", "వరి", "धान"),
    "cotton": ("cotton", "pratti", "prathi", "పత్తి", "कपास"),
    "groundnut": ("groundnut", "peanut", "verusanaga", "వేరుశనగ", "मूंगफली"),
    "tomato": ("tomato", "tamata", "టమాటా", "टमाटर"),
    "chilli": ("chilli", "chili", "mirchi", "మిరప", "मिर्च"),
    "brinjal": ("brinjal", "vankaya", "వంకాయ", "बैंगन"),
    "okra": ("okra", "bhendi", "బెండ", "भिंडी"),
    "blackgram": ("black gram", "blackgram", "minumulu", "మినుము"),
    "greengram": ("green gram", "greengram", "pesara", "పెసర"),
    "redgram": ("red gram", "redgram", "కందులు", "अरहर"),
    "sugarcane": ("sugarcane", "cheruku", "చెరకు", "गन्ना"),
    "mango": ("mango", "mamidi", "మామిడి", "आम"),
    "banana": ("banana", "arati", "అరటి", "केला"),
    "coconut": ("coconut", "కొబ్బరి", "नारियल"),
    "arecanut": ("arecanut", "అడక", "सुपारी"),
}

_SOURCE_CROPS = {
    "paddy": "paddy",
    "cotton": "cotton",
    "groundnut": "groundnut",
    "blackgram": "blackgram",
    "greengram": "greengram",
    "redgram": "redgram",
    "sugarcane": "sugarcane",
}

_REGION_ALIASES = {
    "north_coastal_andhra": (
        "north coastal zone",
        "north coastal andhra",
        "northern coastal zone",
    ),
    "south_coastal_andhra": ("south coastal zone", "southern coastal zone"),
    "godavari_delta": ("godavari delta",),
    "krishna_delta": ("krishna delta",),
    "rayalaseema": ("rayalaseema", "rayalaseema region"),
    "coastal_andhra": ("coastal andhra", "coastal region"),
    "andhra_pradesh": ("andhra pradesh", "andhra"),
    "telangana": ("telangana",),
}

_REGION_GROUPS = {
    "andhra_pradesh": (
        "andhra_pradesh",
        "north_coastal_andhra",
        "south_coastal_andhra",
        "godavari_delta",
        "krishna_delta",
        "rayalaseema",
        "coastal_andhra",
    ),
    "coastal_andhra": (
        "coastal_andhra",
        "north_coastal_andhra",
        "south_coastal_andhra",
        "godavari_delta",
        "krishna_delta",
    ),
}

_VEGETABLE_CROPS = ("vegetable", "tomato", "chilli", "brinjal", "okra")
_HORTICULTURE_CROPS = ("horticulture", "mango", "banana", "coconut", "arecanut")


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(
        rf"(?<!\w){re.escape(phrase.casefold())}(?!\w)",
        text.casefold(),
        flags=re.UNICODE,
    ) is not None


def _matched_terms(text: str, aliases: dict[str, tuple[str, ...]]) -> list[str]:
    return [
        canonical
        for canonical, terms in aliases.items()
        if any(_contains_phrase(text, term) for term in terms)
    ]


def query_metadata_filters(query: str) -> dict[str, list[str]]:
    crops = _matched_terms(query, CROP_ALIASES)
    if _contains_phrase(query, "vegetable") or _contains_phrase(query, "vegetables"):
        crops.extend(_VEGETABLE_CROPS)
    if _contains_phrase(query, "horticulture"):
        crops.extend(_HORTICULTURE_CROPS)
    crops = list(dict.fromkeys(crops))

    regions = _matched_terms(query, _REGION_ALIASES)
    if len(regions) == 1:
        regions = list(_REGION_GROUPS.get(regions[0], regions))
    elif regions:
        regions = [regions[0]]

    filters = {}
    if crops:
        filters["crop"] = crops
    if regions:
        filters["region"] = regions
    return filters


def infer_document_metadata(source: str, text: str) -> dict[str, str]:
    filename = Path(source).name.casefold()
    source_crop = next(
        (crop for marker, crop in _SOURCE_CROPS.items() if marker in filename),
        None,
    )

    if source_crop:
        crop = source_crop
    elif "pop_veg_culti" in filename:
        matches = _matched_terms(text, CROP_ALIASES)
        crop = matches[0] if len(matches) == 1 else "vegetable"
    elif "pop_hf" in filename:
        matches = _matched_terms(text, CROP_ALIASES)
        crop = matches[0] if len(matches) == 1 else "horticulture"
    else:
        matches = _matched_terms(text, CROP_ALIASES)
        crop = matches[0] if len(matches) == 1 else "general"

    regions = _matched_terms(text, _REGION_ALIASES)
    region = regions[0] if regions else "general"
    return {"crop": crop, "region": region}


def metadata_matches_filters(
    metadata: dict,
    filters: dict[str, list[str]],
) -> bool:
    crop_filters = filters.get("crop", [])
    if crop_filters and metadata.get("crop") not in {*crop_filters, "general"}:
        if not (metadata.get("crop") == "vegetable" and set(crop_filters) & set(_VEGETABLE_CROPS)):
            if not (metadata.get("crop") == "horticulture" and set(crop_filters) & set(_HORTICULTURE_CROPS)):
                return False

    region_filters = filters.get("region", [])
    if region_filters and metadata.get("region") not in {*region_filters, "general"}:
        return False
    return True


def chroma_where_filter(filters: dict[str, list[str]]) -> dict | None:
    clauses = []
    for field in ("crop", "region"):
        values = filters.get(field, [])
        if values:
            options = list(dict.fromkeys([*values, "general"]))
            clauses.append(
                {"$or": [{field: {"$eq": value}} for value in options]}
            )
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}
