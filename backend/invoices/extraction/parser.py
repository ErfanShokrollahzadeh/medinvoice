"""Conservative, line-oriented matching. Values stay independent of invoice metadata."""
import re
from datetime import datetime
from decimal import Decimal

LABELS = {
    "number": r"rechnungsnummer|rechnungs[- ]?nr\.?|invoice (?:number|no\.?|#)",
    "issue_date": r"rechnungsdatum|invoice date|issue date|date of issue",
    "provider_name": r"leistungserbringer|anbieter|praxis|provider(?: name)?",
    "patient_reference": r"patientenreferenz|patienten[- ]?nr\.?|patient (?:reference|ref\.?|id)",
    "currency": r"währung|currency",
    "total": r"gesamtbetrag|rechnungsbetrag|grand total|total(?: amount)?|amount due",
    "items": r"position|item",
}
PATTERNS = {key: re.compile(rf"^(?:{label})(?:\s*:\s*|\s+)(.+)$", re.I)
            for key, label in LABELS.items()}
UNIT = re.compile(r"€|₺|(?<![a-z])(?:eur|usd|try)(?![a-z])", re.I)


def money(raw):
    raw = raw.strip()
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+,\d{2}", raw):
        raw = raw.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{2}", raw):
        raw = raw.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(?: \d{3})+[.,]\d{2}", raw):
        raw = raw.replace(" ", "")
    if not re.fullmatch(r"\d{1,10}(?:[.,]\d{1,2})?", raw):
        return None
    return format(Decimal(raw.replace(",", ".")), ".2f")


def normalize(key, raw):
    if key == "issue_date":
        for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d %B %Y", "%B %d, %Y"):
            try:
                return datetime.strptime(raw, fmt).date().isoformat()
            except ValueError:
                continue
    elif key == "currency":
        if UNIT.fullmatch(raw):
            return {"€": "EUR", "₺": "TRY"}.get(raw, raw.upper())
    elif key == "total":
        return money(UNIT.sub("", raw))
    elif key == "provider_name":
        if len(raw) <= 120 and any(c.isalpha() for c in raw):
            return raw
    elif re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./_-]*", raw) and len(raw) <= (
            40 if key == "patient_reference" else 64):
        return raw
    return None


def parse(pages):
    found = {key: set() for key in LABELS if key != "items"}
    evidence, items, warnings = {}, [], []
    for page, text in enumerate(pages, 1):
        for line in text.splitlines():
            line = " ".join(line.split())
            if len(line) > 240:
                continue
            for key, pattern in PATTERNS.items():
                match = pattern.match(line)
                if not match:
                    continue
                raw = match[1]
                source = {"page": page, "excerpt": line}
                evidence.setdefault(key, []).append(source)
                if key == "items":
                    parts = [part.strip() for part in raw.split("|")]
                    if len(parts) == 2 and parts[0] and money(parts[1]) is not None:
                        items.append({"description": parts[0], "amount": money(parts[1])})
                    else:
                        warnings.append("items: unclear row")
                    break
                if key == "total":
                    for unit in UNIT.findall(raw):
                        found["currency"].add(normalize("currency", unit))
                        evidence.setdefault("currency", []).append(source)
                    if "-" in raw or "−" in raw:
                        warnings.append("total: negative amount")
                found[key].add(normalize(key, raw))
                break

    candidates = {}
    for key, values in found.items():
        candidates[key] = next(iter(values)) if len(values) == 1 else None
        if candidates[key] is None:
            reason = "missing" if not values else "invalid or ambiguous"
            warnings.append(f"{key}: {reason}")
    candidates["items"] = items if items and len(items) == len(evidence["items"]) else None
    if candidates["items"] is None:
        warnings.append("items: no reliable item list")
    if candidates["items"] and candidates["total"]:
        if sum(Decimal(i["amount"]) for i in items) != Decimal(candidates["total"]):
            warnings.append("items: sum differs from total")
    return dict(candidates=candidates, evidence=evidence, warnings=warnings)
