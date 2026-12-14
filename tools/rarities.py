"""Rarity codes: the one place that maps a source's rarity string onto ygjson's canonical code.

YGOPRODeck's `set_rarity` and TCGplayer's `Rarity` are free text. `canonical` turns either into a code from CODES,
or `unknown` (the importers keep the raw string and count it in review/rarities.json). `is_foil` and `tier` are the
two facts AutoMana derives from a code; its SQL functions `rarity_is_foil` and `rarity_tier` must agree with them.
"""
from __future__ import annotations

ALIASES: dict[str, str] = {
    "Common": "common",
    "Rare": "rare",
    "Super Rare": "super_rare",
    "Ultra Rare": "ultra_rare",
    "Secret Rare": "secret_rare",
    "Ultimate Rare": "ultimate_rare",
    "Quarter Century Secret Rare": "qc_secret_rare",
    "Platinum Secret Rare": "platinum_secret_rare",
    "Prismatic Secret Rare": "prismatic_secret",
    "Collector's Rare": "collectors_rare",
    "Starlight Rare": "starlight_rare",
    "Short Print": "short_print",
    "Super Short Print": "super_short_print",
    "Gold Rare": "gold_rare",
    "Gold Secret Rare": "gold_secret_rare",
    "Premium Gold Rare": "premium_gold_rare",
    "Ghost Rare": "ghost_rare",
    "Ghost/Gold Rare": "ghost_gold_rare",
    "Starfoil Rare": "starfoil_rare",
    "Mosaic Rare": "mosaic_rare",
    "Shatterfoil Rare": "shatterfoil_rare",
    "Platinum Rare": "platinum_rare",
    "Grand Master Rare": "grand_master_rare",
    "Ultra Rare (Pharaoh's Rare)": "pharaohs_rare",
    "Secret Rare (Pharaoh's Rare)": "secret_pharaohs_rare",
    "Extra Secret Rare": "extra_secret_rare",
    "Ultra Secret Rare": "ultra_secret_rare",
    "10000 Secret Rare": "10000_secret_rare",
    "Normal Parallel Rare": "normal_parallel_rare",
    "Super Parallel Rare": "super_parallel_rare",
    "Ultra Parallel Rare": "ultra_parallel_rare",
    "Secret Parallel Rare": "secret_parallel_rare",
    "Duel Terminal Normal Parallel Rare": "dt_normal_parallel",
    "Duel Terminal Rare Parallel Rare": "dt_rare_parallel",
    "Duel Terminal Super Parallel Rare": "dt_super_parallel",
    "Duel Terminal Ultra Parallel Rare": "dt_ultra_parallel",
    "Duel Terminal Secret Parallel Rare": "dt_secret_parallel",
    "Millennium Rare": "millennium_rare",
    "Millennium Super Rare": "millennium_super",
    "Millennium Ultra Rare": "millennium_ultra",
    "Millennium Secret Rare": "millennium_secret",
    "Millennium Gold Rare": "millennium_gold_rare",
    # Misspellings and abbreviations seen on YGOPRODeck.
    "PLatinum Secret Rare": "platinum_secret_rare",
    "Starfoil": "starfoil_rare",
    "Extra Secret": "extra_secret_rare",
    "Cr": "collectors_rare",
    "Duel Terminal Normal Rare Parallel Rare": "dt_rare_parallel",
    # Spellings only TCGplayer uses. Each pairs with the one print YGOPRODeck leaves uncovered at that number
    # (measured over the TCGCSV cache: 388 numbers pair Prismatic Collector's and Ultimate, 137 and 25 pair the
    # Duel Terminal Technology rarities, 12 pair Parallel Rare).
    "Prismatic Collector's Rare": "collectors_rare",
    "Prismatic Ultimate Rare": "ultimate_rare",
    "Duel Terminal Technology Common": "dt_normal_parallel",
    "Duel Terminal Technology Ultra Rare": "dt_ultra_parallel",
    "Parallel Rare": "normal_parallel_rare",
    "Ultra Pharaoh's Rare": "pharaohs_rare",
    "Ultra Pharaoh\u2019s Rare": "pharaohs_rare",
    "Secret Pharaoh's Rare": "secret_pharaohs_rare",
    "Secret Pharaoh\u2019s Rare": "secret_pharaohs_rare",
    # Emblazoned is a foil treatment of an Ultra or Secret Rare, not a rarity of its own. TCGplayer says it in the
    # Rarity field for Limited Pack World Championship 2025 and in the name for 2026; the name's "(EUR)" or "(ESR)"
    # makes the product a version beside the plain one (import_tcgcsv._SPELLED_OUT), as 2026's "(Emblazoned)" does.
    "Emblazoned Ultra Rare": "ultra_rare",
    "Emblazoned Secret Rare": "secret_rare",
    # OCG canonical rarities.
    "Holographic Rare": "holographic_rare",
    "Holographic Parallel Rare": "holographic_parallel_rare",
    "20th Secret Rare": "20th_secret_rare",
    "Extra Secret Parallel Rare": "extra_secret_parallel",
    "Rare Parallel Rare": "rare_parallel_rare",
    "Kaiba Corporation Common": "kc_common",
    "Kaiba Corporation Rare": "kc_rare",
    "Kaiba Corporation Ultra Rare": "kc_ultra",
    # OCG official name for Short Print and Yugipedia {{Set list}} abbreviations.
    "Normal Rare": "short_print",
    "C": "common",
    "R": "rare",
    "SR": "super_rare",
    "UR": "ultra_rare",
    "ScR": "secret_rare",
    "UtR": "ultimate_rare",
    "QCScR": "qc_secret_rare",
    "PlScR": "platinum_secret_rare",
    "URPR": "pharaohs_rare",
    "ScRPR": "secret_pharaohs_rare",
    "NPR": "normal_parallel_rare",
    "PScR": "prismatic_secret",
    "NR": "short_print",
    "EScR": "extra_secret_rare",
    "HGR": "holographic_rare",
    "HgR": "holographic_rare",
    "20ScR": "20th_secret_rare",
    "UPR": "ultra_parallel_rare",
    "ScPR": "secret_parallel_rare",
    "SPR": "super_parallel_rare",
    "RPR": "rare_parallel_rare",
    "DNPR": "dt_normal_parallel",
    "DRPR": "dt_rare_parallel",
    "DNRPR": "dt_rare_parallel",
    "DSPR": "dt_super_parallel",
    "DUPR": "dt_ultra_parallel",
    "DScPR": "dt_secret_parallel",
    "PGR": "premium_gold_rare",
    "GUR": "gold_rare",
    "MR": "millennium_rare",
    "10000ScR": "10000_secret_rare",
    "KCC": "kc_common",
    "KCR": "kc_rare",
    "KCUR": "kc_ultra",
}

# YGOJSON's rarity names, in its sets' contents. A colour suffix ("rare-blue") marks a version, which is not here.
# The Duel Terminal short print dtpsp and the few parallels of extra secret, ghost and rare have no code of ours and
# are left out too.
YGOJSON: dict[str, str] = {
    "common": "common", "rare": "rare", "super": "super_rare", "ultra": "ultra_rare", "secret": "secret_rare",
    "25thsecret": "qc_secret_rare", "ultimate": "ultimate_rare", "commonparallel": "normal_parallel_rare",
    "prismaticsecret": "prismatic_secret", "platinumsecret": "platinum_secret_rare", "collectors": "collectors_rare",
    "shortprint": "short_print", "starfoil": "starfoil_rare", "gold": "gold_rare", "dtpc": "dt_normal_parallel",
    "shatterfoil": "shatterfoil_rare", "starlight": "starlight_rare", "mosaic": "mosaic_rare",
    "goldsecret": "gold_secret_rare", "premiumgold": "premium_gold_rare", "ultraparallel": "ultra_parallel_rare",
    "extrasecret": "extra_secret_rare", "ghost": "ghost_rare", "dtupr": "dt_ultra_parallel",
    "millenium": "millennium_rare", "superparallel": "super_parallel_rare", "dtspr": "dt_super_parallel",
    "platinum": "platinum_rare", "secretparallel": "secret_parallel_rare", "pharaohs": "pharaohs_rare",
    "dtscpr": "dt_secret_parallel", "dtrpr": "dt_rare_parallel", "goldghost": "ghost_gold_rare",
    "ultrasecret": "ultra_secret_rare", "milleniumultra": "millennium_ultra", "milleniumgold": "millennium_gold_rare",
    "10000secret": "10000_secret_rare", "milleniumsecret": "millennium_secret",
    "kccommon": "kc_common", "kcrare": "kc_rare", "kcultra": "kc_ultra",
}

# Konami Card Database numeric rarity IDs (`rid_<N>` / `t_rid_<N>`), language-independent across TCG and OCG.
KONAMI: dict[int, str] = {
    1: "common",
    2: "rare",
    3: "super_rare",
    4: "ultra_rare",
    5: "secret_rare",
    6: "ultimate_rare",
    7: "ghost_rare",
    8: "gold_rare",
    9: "normal_parallel_rare",
    11: "ultra_parallel_rare",
    12: "super_parallel_rare",
    14: "gold_secret_rare",
    15: "platinum_secret_rare",
    16: "collectors_rare",
    17: "platinum_rare",
    18: "starfoil_rare",
    20: "shatterfoil_rare",
    28: "millennium_super",
    29: "millennium_ultra",
    30: "millennium_secret",
    34: "secret_parallel_rare",
    36: "prismatic_secret",
    37: "10000_secret_rare",
    38: "premium_gold_rare",
    44: "pharaohs_rare",
    47: "starlight_rare",
    51: "qc_secret_rare",
}

UNKNOWN = "unknown"
CODES: tuple[str, ...] = (*sorted(set(ALIASES.values())), UNKNOWN)

_FOLDED = {raw.casefold(): code for raw, code in ALIASES.items()}
_NONFOIL = {"common", "short_print", "super_short_print", "rare"}
_TIERS = {
    1: ("common", "short_print", "super_short_print"),
    2: ("rare", "rare_parallel_rare", "normal_parallel_rare", "dt_normal_parallel", "dt_rare_parallel",
        "kc_common", "kc_rare"),
    3: ("super_rare", "super_parallel_rare", "dt_super_parallel"),
    4: ("ultra_rare", "ultimate_rare", "ultra_parallel_rare", "dt_ultra_parallel", "gold_rare", "premium_gold_rare",
        "platinum_rare", "starfoil_rare", "mosaic_rare", "shatterfoil_rare", "millennium_rare", "millennium_super",
        "millennium_ultra", "kc_ultra"),
}
_TIER_OF = {code: tier for tier, codes in _TIERS.items() for code in codes}


def canonical(raw: str | None) -> str:
    """The code for a source's rarity string: exact alias, else case-insensitive alias, else `unknown`."""
    if raw is None:
        return UNKNOWN
    raw = raw.strip()
    return ALIASES.get(raw) or _FOLDED.get(raw.casefold(), UNKNOWN)


def konami(rid: int | None, raw_name: str | None = None) -> str:
    """The code for a Konami Card DB rarity ID (`rid_<N>`), falling back to `canonical(raw_name)` when unmapped."""
    if rid is not None and rid in KONAMI:
        return KONAMI[rid]
    return canonical(raw_name)


def is_foil(code: str | None) -> bool | None:
    """False for the plain-card rarities, None when the code is unknown (the importer decides), else True."""
    if code is None or code == UNKNOWN:
        return None
    return code not in _NONFOIL


def tier(code: str | None) -> int | None:
    """Value ladder 1..5, a parallel following its base rarity; 5 is every other code (the secret families, ghost,
    starlight, collector's, grand master, Pharaoh's, Millennium secret and gold). None for None and `unknown`."""
    if code is None or code == UNKNOWN:
        return None
    return _TIER_OF.get(code, 5)
