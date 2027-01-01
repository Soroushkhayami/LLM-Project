"""Issue 4, S4-4. Fixed topic rules and a separate offline training audit.

Use Python 3.10+ and the existing VAKRA training files. No API, model or
Docker service is needed. The agent can import source_rule without any I/O.
Never infer a topic from a reference answer or tool path.
"""
from collections import Counter
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import tempfile

CAP = "capability_4_multiturn"
# v1 manual assignments from database names and available API names.
# A policy may mention a subject for which this catalog has no domain.
TOPICS = {
    "Movies, TV & Entertainment, Social Media": "disney law_episode music_tracker",
    "Technology & Software": "app_store image_and_language talkingdata",
    "Geography & Demographics": "address mondial_geo world",
    "Literature, Language & Publishing": "authors book_publishing_company books shakespeare",
    "Government, Law & Public Services, Human Capital": "",
    "Retail, Sales & Commerce": "sales_in_weather",
    "Health & Medicine": "",
    "Education & Students": "computer_student student_loan university",
    "Transportation & Mobility": "airline bike_share_1 cars",
    "Sports & Athletics": "hockey ice_hockey_draft olympics professional_basketball soccer_2016",
    "Finance & Economics": "coinmarketcap world_development_indicators",
    "Food, Restaurants & Beverage": "beer_factory cookbook food_inspection menu restaurant",
}
DB = {d: topic for topic, names in TOPICS.items() for d in names.split()}
if len(DB) != sum(len(s.split()) for s in TOPICS.values()) or len(DB) != 32:
    raise ValueError("Check domain assignments")
TOPIC_NAMES = {s.casefold(): s for s in TOPICS}
TOPIC_RE = re.compile(r"pertains to (.+?), which is/are about", re.I)


def parse(text):
    """Return policy topic (None for global) and the permitted source if active."""
    policy = " ".join((text or "").split())
    if not policy:
        return None, "BOTH"
    low = policy.casefold()
    topic = None
    if low.startswith("if "):
        match = TOPIC_RE.search(policy)
        if not match:
            return None, "UNKNOWN"
        topic = TOPIC_NAMES.get(match.group(1).casefold())
        if not topic:
            return None, "UNKNOWN"
    docs = ("only using document retrievers" in low or
            low.startswith("use document retrievers to answer questions. do not use any other"))
    api = "do not use document retrievers" in low
    if docs == api:
        return topic, "UNKNOWN"
    return topic, "DOCS" if docs else "API"


def source_rule(domain, instructions):
    """Use only the current primary database and policy, never a retriever distractor."""
    topic, allowed = parse(instructions)
    if topic is None or allowed == "UNKNOWN":
        return allowed
    if domain not in DB:
        return "UNKNOWN"
    return allowed if DB[domain] == topic else "BOTH"


# Everything below this line is for offline measurement only.
def infer_reference(turn, allowed):
    """Derive a proxy label only if the path distinguishes the two cases."""
    calls = turn["sequence"]["tool_call"]
    if not isinstance(calls, list):
        return "invalid_path"
    if not calls:
        answer = re.sub("[^a-z]", "", str(turn.get("answer", "")).casefold())
        return "yes" if answer in {"icannotanswer", "icantanswer"} else "empty_other"
    used = set()
    for c in calls:
        name = c["name"]
        if name.startswith(("retriever_", "query_")):
            used.add("DOCS")
        else:
            used.add("API")
    # Calling a source forbidden by an active rule indicates the rule was inactive.
    return "no" if used - {allowed} else "ambiguous"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def predict(root):
    split = read(root / "eval/splits.json")
    dev, final = [{r["uuid"] for r in split[s][CAP]} for s in ("mini_dev", "final")]
    if (len(dev), len(final), len(dev & final)) != (25, 50, 0):
        raise SystemExit("Check split IDs before continuing")
    excluded = dev | final
    seen, predictions, topics = set(), {}, Counter()
    base = root / "vendor/vakra/data/train" / CAP
    for f in sorted((base / "input").glob("*.json")):
        for record in read(f):
            uid = record["uuid"]
            if uid in seen:
                raise ValueError("Duplicate training UUID")
            seen.add(uid)
            if uid in excluded:
                continue
            text = (record.get("additional_instructions") or "").strip()
            if not text.casefold().startswith("if "):
                continue
            domain = record["domain"]
            if f.stem != domain:
                raise ValueError("Domain file mismatch")
            topic, restriction = parse(text)
            rule = source_rule(domain, text)
            topics[topic or "UNKNOWN"] += 1
            last = record["dialogue"]["turns"][-1]
            predictions[uid] = (domain, last["turn_id"], restriction, rule)
    if not excluded <= seen or len(seen - excluded) != 823 or len(predictions) != 268:
        raise SystemExit(f"Unexpected data: total={len(seen)} conditional={len(predictions)}")
    return predictions, topics


# Same UUID record boundaries as the team's eval/build_splits.py. Only parse
# the requested training records, never materialize an entire large output file.
RECORD = re.compile(rb'\{\s*"uuid":\s*"([0-9a-f]{12}-[0-9a-f]{12})"')


def selected_outputs(path, wanted):
    decoder = json.JSONDecoder()
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        offsets = [(m.start(), m[1].decode()) for m in RECORD.finditer(mm)]
        for idx, (start, uid) in enumerate(offsets):
            if uid not in wanted:
                continue
            end = offsets[idx+1][0] if idx+1 < len(offsets) else len(mm)
            if end - start > 64 * 1024**2:
                yield uid, None
                continue
            row, _ = decoder.raw_decode(mm[start:end].decode("utf-8"))
            if row["uuid"] != uid:
                raise ValueError("Output ID mismatch")
            yield uid, row


def audit(root):
    # Finalize all predictions and fingerprint them before reading any labels.
    pred, topics = predict(root)
    fingerprint = hashlib.sha256(json.dumps(pred, sort_keys=True).encode()).hexdigest()
    counts, confusion, mismatches = Counter(), Counter(), Counter()
    domains = sorted({v[0] for v in pred.values()})
    out = root / "vendor/vakra/data/train" / CAP / "output"
    for domain in domains:
        wanted = {k for k, v in pred.items() if v[0] == domain}
        done = set()
        for uid, record in selected_outputs(out / (domain + ".json"), wanted):
            if uid in done:
                raise ValueError("Duplicate reference UUID")
            done.add(uid)
            _, turn_id, allowed, rule = pred[uid]
            if record is None:
                counts["too_large"] += 1
                continue
            if allowed not in ("DOCS", "API"):
                counts["unknown_policy"] += 1
                continue
            turn, = [t for t in record["output"] if t["turn_id"] == turn_id]
            label = infer_reference(turn, allowed)
            counts[label] += 1
            if label not in ("yes", "no"):
                continue
            guess = {"BOTH":"no", "UNKNOWN":"unknown"}.get(rule, "yes")
            key = {("yes","yes"):"TP", ("no","no"):"TN",
                   ("yes","no"):"FN", ("no","yes"):"FP"}.get((label, guess), "unknown")
            confusion[key] += 1
            if key not in ("TP", "TN"):
                mismatches[domain] += 1
        if wanted != done:
            raise ValueError(f"{domain}: missing {len(wanted-done)} reference records")
    if sum(counts.values()) != len(pred):
        raise ValueError("Incomplete audit")
    n = counts["yes"] + counts["no"]
    correct = confusion["TP"] + confusion["TN"]
    result = {
        "version": "topic-v1", "excluded": {"mini_dev":25, "final":50},
        "remaining": 823, "conditional": len(pred), "domains":len(domains),
        "topics":dict(topics), "proxy_counts":dict(counts),
        "confusion":{k:confusion[k] for k in ("TP","TN","FP","FN","unknown")},
        "errors_by_domain":dict(mismatches), "correct":correct, "scorable":n,
        "prediction_sha256":fingerprint,
        "script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "metric":"Policy applicability on identifiable paths only. No answer judging."
    }
    return result


def main():
    root = Path(os.environ.get("VAKRA_ADVANCED", "~/LLM-Project/vakra-advanced")).expanduser()
    data = audit(root)
    n = data["scorable"]
    dest = Path(tempfile.mkdtemp(prefix="vakra4-topic-v1-", dir=Path.home())) / "summary.json"
    dest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("Conditional:", data["conditional"], "| Topics:", len(data["topics"]),
          "| Domains:", data["domains"])
    print("Reference proxies:", data["proxy_counts"])
    print("Confusion:", data["confusion"])
    print("Policy agreement:", f"{data['correct']}/{n}",
          f"({100*data['correct']/n:.1f}%)" if n else "unavailable")
    print("Errors by domain:", data["errors_by_domain"])
    print("Report:", dest)


if __name__ == "__main__":
    main()
