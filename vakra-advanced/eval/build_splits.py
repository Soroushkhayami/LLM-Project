"""Build the team's fixed question sets from VAKRA's public training split.

    .venv-vakra/bin/python eval/build_splits.py

mini_dev: 25 questions per capability, for daily work.
final:    50 questions per capability, only for the numbers in the report.

A question often appears in several capabilities (754 are in both 1 and 2), and
dialogues in capability 4 reuse questions from elsewhere. Questions sharing any
turn's text are therefore grouped, and a group is used in one set only.

Writes eval/splits.json (the chosen ids) and data/splits/<set>/<capability>/
{input,output}/<domain>.json, the layout VAKRA's runner and evaluator read.
"""
import collections, hashlib, json, mmap, re, shutil
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "vendor/vakra/data/train"
MAPPING = ROOT / "docker/vakra-train-configs/mcp_tool_universe_id_mapping.yaml"
TOOL_COUNTS = json.loads((ROOT / "eval/tool_counts.json").read_text())
OUT = ROOT / "data/splits"
CAPS = {1: "capability_1_bi_apis", 2: "capability_2_dashboard_apis",
        3: "capability_3_multihop_reasoning", 4: "capability_4_multiturn"}
# Answer files hold full tool responses (4.5 GB in all, one file is 2.2 GB), so
# records are located by their id and read one at a time. 39 of the 4,421
# questions have answers over 5 MB, up to 1.7 GB; they are left out because
# evaluating them on our 16 GB machine is not practical.
RECORD = re.compile(rb'\{\s*"uuid":\s*"([0-9a-f]{12}-[0-9a-f]{12})"')
MAX_GOLD_BYTES = 5 * 2**20
SEED = "vakra-pgv-1"
SIZE = {"mini_dev": 1, "final": 2}  # multiplier on QUOTA
# "large" means more tools than VAKRA's default shortlist of 128 keeps.
QUOTA = {
    1: {"slot": 12, "sel": 13},
    2: {"small": 8, "medium": 9, "large": 8},
    3: {"small": 8, "medium": 9, "large": 8},
    4: {"no_policy/api": 8, "no_policy/retriever": 2,
        "global/answer": 3, "global/abstain": 3,
        "conditional/answer": 5, "conditional/abstain": 4},
}


def norm(text):
    return re.sub(r"\W+", " ", text.lower()).strip()


def size(domain):
    n = TOOL_COUNTS[domain]
    return "small" if n < 64 else "medium" if n <= 128 else "large"


def gold_index(cap, domain):
    """Map uuid -> (start, end) of its answer record in the domain's file."""
    with open(gold_path(cap, domain), "rb") as f, \
            mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        starts = [(x.start(), x.group(1).decode()) for x in RECORD.finditer(m)]
        ends = [s for s, _ in starts[1:]] + [len(m)]
    return {uuid: (start, end) for (start, uuid), end in zip(starts, ends)}


def gold_path(cap, domain):
    return TRAIN / CAPS[cap] / "output" / f"{domain}.json"


def read_gold(cap, domain, span):
    with open(gold_path(cap, domain), "rb") as f:
        f.seek(span[0])
        text = f.read(span[1] - span[0]).decode()
    return json.JSONDecoder().raw_decode(text)[0]


def stratum(cap, item, calls, server_type):
    if cap == 1:
        return "slot" if server_type[item["uuid"]] == "slot_filling" else "sel"
    if cap in (2, 3):
        return size(item["domain"])
    policy = (item.get("additional_instructions") or "").strip()
    if not policy:
        retr = any(c.startswith("retriever_") for c in calls)
        return "no_policy/retriever" if retr else "no_policy/api"
    kind = "conditional" if policy.startswith("If") else "global"
    return f"{kind}/{'answer' if calls else 'abstain'}"


def main():
    server_type = {k: v["server_type"] for k, v in
                   yaml.load(MAPPING.read_text(), Loader=yaml.CSafeLoader).items()}
    items = []
    for cap, name in CAPS.items():
        for f in sorted((TRAIN / name / "input").glob("*.json")):
            spans = gold_index(cap, f.stem)
            for it in json.loads(f.read_text()):
                span = spans[it["uuid"]]
                calls = None
                if cap == 4:  # only capability 4's groups depend on the answer
                    last = read_gold(cap, f.stem, span)["output"][-1]
                    calls = [c["name"] for c in last["sequence"]["tool_call"]]
                items.append(dict(cap=cap, item=it, span=span,
                                  stratum=stratum(cap, it, calls, server_type)))

    # Union-find: items that share any turn's question belong to one group.
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for x in items:
        x["key"] = (x["cap"], x["item"]["uuid"])
        for t in x["item"]["dialogue"]["turns"]:
            parent[find(("q", x["item"]["domain"], norm(t["query"])))] = find(x["key"])

    used, chosen = set(), {}
    order = lambda x: hashlib.sha256(f"{SEED}:{x['key']}".encode()).hexdigest()
    for split, mult in SIZE.items():
        chosen[split] = {}
        for cap, quota in QUOTA.items():
            picked, per_domain = [], collections.Counter()
            # Rarest strata first, so they are not used up by the common ones.
            pools = {s: sorted((x for x in items if x["cap"] == cap and x["stratum"] == s), key=order)
                     for s in quota}
            for s in sorted(quota, key=lambda s: len(pools[s])):
                for _ in range(quota[s] * mult):
                    free = [x for x in pools[s] if find(x["key"]) not in used
                            and x["span"][1] - x["span"][0] <= MAX_GOLD_BYTES]
                    if not free:
                        raise SystemExit(f"{split} capability {cap}: not enough '{s}' questions")
                    x = min(free, key=lambda x: per_domain[x["item"]["domain"]])
                    used.add(find(x["key"])); per_domain[x["item"]["domain"]] += 1
                    picked.append(x)
            chosen[split][cap] = picked

    if OUT.exists():
        shutil.rmtree(OUT)
    for split, caps in chosen.items():
        for cap, picked in caps.items():
            by_domain = collections.defaultdict(list)
            for x in picked:
                by_domain[x["item"]["domain"]].append(x)
            dirs = {part: OUT / split / CAPS[cap] / part for part in ("input", "output")}
            for d in dirs.values():
                d.mkdir(parents=True)
            for domain, xs in by_domain.items():
                rows = {"input": [x["item"] for x in xs],
                        "output": [read_gold(cap, domain, x["span"]) for x in xs]}
                for part, d in dirs.items():
                    (d / f"{domain}.json").write_text(json.dumps(rows[part]))
            print(split, cap, len(picked), "questions,", len(by_domain), "domains,",
                  dict(collections.Counter(x["stratum"] for x in picked)))
    ids = {s: {CAPS[c]: [dict(uuid=x["item"]["uuid"], domain=x["item"]["domain"], stratum=x["stratum"])
                         for x in p] for c, p in caps.items()} for s, caps in chosen.items()}
    (ROOT / "eval/splits.json").write_text(json.dumps(ids, indent=1) + "\n")


if __name__ == "__main__":
    main()
