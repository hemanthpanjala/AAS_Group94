"""Find and mask personal data (India focus: Aadhaar, PAN, mobile numbers, email).

Findings never carry the raw value, so they are safe to log.
"""
import re
from dataclasses import dataclass

# Order matters: when two patterns overlap, the earlier one wins.
PATTERNS = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")),
    ("AADHAAR", re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")),
]


@dataclass
class Finding:
    type: str
    start: int
    end: int


def scan(text):
    found, taken = [], []
    for name, pat in PATTERNS:
        for m in pat.finditer(text):
            s, e = m.span()
            if any(s < te and e > ts for ts, te in taken):
                continue
            taken.append((s, e))
            found.append(Finding(name, s, e))
    return sorted(found, key=lambda f: f.start)


def _mask_value(kind, value):
    digits = re.sub(r"\D", "", value)
    if kind == "AADHAAR":
        return "XXXX XXXX " + digits[-4:]
    if kind == "PAN":
        return "XXXXX****" + value[-1]
    if kind == "EMAIL":
        local, domain = value.split("@", 1)
        return local[0] + "***@" + domain
    if kind == "PHONE":
        return "******" + digits[-4:]
    return "****"


def mask_text(text):
    findings = scan(text)
    out, last = [], 0
    for f in findings:
        out.append(text[last:f.start])
        out.append(_mask_value(f.type, text[f.start:f.end]))
        last = f.end
    out.append(text[last:])
    return "".join(out), findings


def mask_structure(obj, path="$", skip_keys=()):
    """Mask every string in nested dicts/lists. Returns (masked_copy, findings).
    skip_keys (ids, hashes) are not scanned: a hash can look like a phone number."""
    if isinstance(obj, str):
        masked, found = mask_text(obj)
        return masked, [{"path": path, "type": f.type} for f in found]
    if isinstance(obj, dict):
        out, all_f = {}, []
        for k, v in obj.items():
            if k in skip_keys:
                out[k] = v
                continue
            m, f = mask_structure(v, f"{path}.{k}", skip_keys)
            out[k] = m
            all_f.extend(f)
        return out, all_f
    if isinstance(obj, list):
        out, all_f = [], []
        for i, v in enumerate(obj):
            m, f = mask_structure(v, f"{path}[{i}]", skip_keys)
            out.append(m)
            all_f.extend(f)
        return out, all_f
    return obj, []
