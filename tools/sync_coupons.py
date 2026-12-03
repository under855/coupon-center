#!/usr/bin/env python3
"""Check or regenerate read-only coupon snapshots against the canonical JSON."""
import argparse
import json
import re
import subprocess
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

PUBLIC_FIELDS = frozenset("id name brand platform region store code offer published start end limit terms source claim checked evidence category verified long review".split())
ARRAY = re.compile(r"const embeddedCoupons\s*=\s*")
CATS = re.compile(r"const cats\s*=\s*\[([^\]]*)\]")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
BLOCK = re.compile(r"大[國国](?:藥妝|薬粧|ドラッグ)|daikoku\s*drug|抖音|小紅書|xiaohongshu|douyin|指定(?:信用)?卡|信用卡專屬|虛擬寶物|抽卡券|新手禮包", re.I)

def time_field(raw, zone, *, end=False):
    if not raw:
        return None
    if DAY.fullmatch(raw):
        t = datetime.combine(date.fromisoformat(raw), datetime.min.time(), tzinfo=zone)
        return t + timedelta(days=1, milliseconds=-1) if end else t
    t = datetime.fromisoformat(raw)
    if t.tzinfo is None:
        raise ValueError("time of day needs explicit offset")
    return t

def load(source, categories, now, *, prune=False):
    rows = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Expected canonical coupon array")
    out, ids, codes = [], set(), set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != PUBLIC_FIELDS:
            raise ValueError("Unknown or missing fields on public coupon")
        key = row["id"]
        if not isinstance(key, str) or not key or key in ids:
            raise ValueError(f"Missing or duplicate ID: {key}")
        ids.add(key)
        cats = row["category"] if isinstance(row["category"], list) else [row["category"]]
        if not cats or len(set(cats)) != len(cats) or not set(cats) <= categories:
            raise ValueError(f"Bad category mapping: {key}: {cats}")
        if not row["name"] or row["review"] == "排除" or BLOCK.search(" ".join(str(row[k]) for k in ("name", "brand", "platform", "store", "terms", "source", "claim"))):
            raise ValueError(f"Ineligible public record: {key}")
        for field in ("source", "claim"):
            u = urlparse(row[field])
            if (field=="source" or row[field]) and (u.scheme not in ("https", "http") or not u.hostname or u.username or u.password):
                raise ValueError(f"Invalid URL {field}: {key}")
        if "免券優惠" in cats and row["code"]:
            raise ValueError(f"No-coupon offer includes a code: {key}")
        zone = ZoneInfo("Asia/Tokyo" if row["region"] == "日本" else "Asia/Taipei")
        start, end = time_field(row["start"], zone), time_field(row["end"], zone, end=True)
        if start and end and start > end:
            raise ValueError(f"Date range reversed: {key}")
        if prune and end and now >= end + timedelta(hours=24):
            continue
        if row["code"]:
            sig = (row["brand"].casefold(), row["code"].casefold(), row["start"], row["end"])
            if sig in codes:
                raise ValueError(f"Duplicate public code and time window: {key}")
            codes.add(sig)
        out.append(row)
    return out

def template_text(path):
    t = path.read_text(encoding="utf-8")
    m = ARRAY.search(t)
    cats = CATS.search(t)
    if not m or not cats or len(ARRAY.findall(t)) != 1:
        raise ValueError(f"Missing/duplicate template anchor: {path}")
    data, size = json.JSONDecoder().raw_decode(t[m.end():])
    categories = set(re.findall(r"'([^']+)'", cats[1]))
    return t, categories, m.end(), size, data

def node_check(text, path):
    scripts = re.findall(r"<script>(.*?)</script>", text, re.S)
    if not scripts:
        raise ValueError(f"No inline JavaScript: {path}")
    with tempfile.TemporaryDirectory() as d:
        for i, script in enumerate(scripts):
            p = Path(d) / f"script-{i}.js"
            p.write_text(script, encoding="utf-8")
            subprocess.run(["node", "--check", str(p)], check=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--html", type=Path, nargs="+", required=True)
    parser.add_argument("--mirror-json", type=Path, nargs="*", default=[])
    parser.add_argument("--prune", action="store_true", help="Filter expired 24+ hour rows (publish only after reviewing the diff)")
    parser.add_argument("--write", action="store_true", help="Replace existing HTML seeds and JSON mirrors; by default, verify only")
    a = parser.parse_args()
    templates = [(p, template_text(p)) for p in a.html]
    categories = templates[0][1][1]
    rows = load(a.input, categories, datetime.now(ZoneInfo("Asia/Taipei")), prune=a.prune)
    embedded = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    outputs = {}
    for path, (text, cats, pos, size, data) in templates:
        if cats != categories:
            raise ValueError(f"Category definitions differ: {path}")
        if not a.write and data != rows:
            raise ValueError(f"Stale embedded database: {path}")
        updated = text[:pos]+embedded+text[pos+size:]
        node_check(updated, path)
        outputs[path] = updated
    for path in a.mirror_json:
        if not a.write and json.loads(path.read_text(encoding="utf-8")) != rows:
            raise ValueError(f"Stale JSON database: {path}")
        outputs[path] = json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
    if a.write:
        for path, text in outputs.items():
            tmp = path.with_name(path.name+".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
    print(f"Verified canonical content: {len(rows)} unique records, {len(templates)} templates.")

if __name__ == "__main__":
    main()
