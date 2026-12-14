"""Resolve document item names against an explicit merchant catalog."""

import csv
import io
import re
import unicodedata
from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer

from .documents import DocumentError, normalize_indic_digits


BASE_UNITS = {"pack", "bottle", "bag", "piece", "pouch", "jar", "tin", "tube", "sachet"}
PACK_UNITS = {"carton", "case", "box"}
UNIT_ALIASES = {
    "ctn": "carton", "ctns": "carton",
    "packet": "pack", "packets": "pack", "pkt": "pack", "pkts": "pack",
    "btl": "bottle", "btls": "bottle",
    "pc": "piece", "pcs": "piece", "no": "piece", "nos": "piece",
    "pouch": "pouch", "pouches": "pouch", "pch": "pouch", "pchs": "pouch",
    "jar": "jar", "jars": "jar",
    "tin": "tin", "tins": "tin",
    "tube": "tube", "tubes": "tube",
    "sachet": "sachet", "sachets": "sachet",
    "box": "box", "boxes": "box", "bx": "box",
    "case": "case", "cases": "case",
}


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    base_unit: str
    aliases: tuple[str, ...]


def unit_name(value):
    value = value.strip().lower()
    return UNIT_ALIASES.get(value, value.removesuffix("s"))


def normalized(value):
    value = normalize_indic_digits(unicodedata.normalize("NFKC", value)).casefold()
    value = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", value)
    return re.sub(r"[^\w]+", " ", value).strip()


def load_catalog(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 45_000:
        raise DocumentError("A catalog CSV of up to 45,000 characters is required.")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    required = {"sku", "name", "base_unit", "aliases"}
    if not reader.fieldnames or set(reader.fieldnames) != required or len(reader.fieldnames) != len(required):
        raise DocumentError("Catalog needs sku, name, base_unit and aliases headers.")
    products = {}
    for row in reader:
        if None in row or any(row[field] is None for field in required):
            raise DocumentError("Every catalog row needs four columns.")
        sku, name = row["sku"].strip().upper(), row["name"].strip()
        unit = unit_name(row["base_unit"])
        aliases = tuple(alias.strip() for alias in row["aliases"].split("|") if alias.strip())
        if (not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,39}", sku) or sku in products or not normalized(name)
                or len(name) > 160 or unit not in BASE_UNITS or len(aliases) > 16
                or any(len(alias) > 160 for alias in aliases)):
            raise DocumentError("Catalog contains an invalid or duplicate SKU, name, base unit or alias.")
        products[sku] = Product(sku, name, unit, aliases)
        if len(products) > 200:
            raise DocumentError("The prototype supports up to 200 catalog products.")
    if not products:
        raise DocumentError("Add at least one product to the catalog.")
    return products


class ItemMatcher:
    def __init__(self, products):
        self.products = products
        self.aliases = sorted({(normalized(alias), product.sku)
                               for product in products.values()
                               for alias in (product.name, *product.aliases) if normalized(alias)})
        self.vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5))
        self.matrix = self.vectorizer.fit_transform([alias for alias, _ in self.aliases])

    def resolve(self, item, explicit_sku):
        query = normalized(item)
        exact = {sku for alias, sku in self.aliases if alias == query}
        code = explicit_sku.strip().upper()
        if code:
            if code not in self.products or (exact and code not in exact):
                return None, "Source SKU is unknown or conflicts with the item name.", [], None
            return code, "SKU on document", [], 1.0
        if len(exact) == 1:
            return next(iter(exact)), "Exact catalog name or alias", [], 1.0
        if exact:
            return None, "This name identifies more than one product.", sorted(exact), None

        vector = self.vectorizer.transform([query])
        similarities = (self.matrix @ vector.T).toarray().ravel()
        rankings = {}
        tokens = set(re.findall(r"\d+", query))
        for (alias, sku), similarity in zip(self.aliases, similarities):
            # Preserve sizes and counts such as 250 g versus 500 g.
            if tokens != set(re.findall(r"\d+", alias)):
                continue
            rankings[sku] = max(rankings.get(sku, 0.0), float(similarity))
        ordered = sorted(rankings.items(), key=lambda pair: (-pair[1], pair[0]))
        candidates = [sku for sku, score in ordered[:3] if score >= 0.24]
        if ordered:
            sku, best = ordered[0]
            second = ordered[1][1] if len(ordered) > 1 else 0.0
            if best >= 0.58 and best - second >= 0.12:
                return sku, "AI catalog match", candidates, round(best, 3)
        return None, "Select the matching SKU after checking the source.", candidates, None
