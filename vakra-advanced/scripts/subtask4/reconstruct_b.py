import json, tempfile
from pathlib import Path

root = Path.home() / "vakra4-k40-paired-v1"
src = root / "improved"
def read(p):
    return json.loads(p.read_text())

rows, missing, changed = {}, [], []
for d, uid in read(root / "config.json")["ids"].items():
    row, = read(src / (d + ".json"))
    row.pop("decision", None)
    if row["uuid"] != uid:
        raise ValueError(d)
    trace, = [t for t in src.glob(d + "-*/trace.json")
              if read(t.parent / (d + ".json")) == [row]]
    draft = read(trace).get("draft")
    if row["status"] == "success" and draft:
        turn, = row["output"]
        if turn["answer"] != draft:
            changed.append(d)
        turn["answer"] = draft
    elif row["status"] != "success" and not draft:
        missing.append(d)
    else:
        raise ValueError("Check draft: " + d)
    rows[d] = [row]

if len(rows) != 25 or len(missing) != 4:
    raise ValueError("Check counts")
out = Path(tempfile.mkdtemp(prefix="ablation-B-", dir=root))
for d, data in rows.items():
    (out / (d + ".json")).write_text(json.dumps(data))
print("Saved:", out)
print("Drafts:", len(rows)-len(missing))
print("Failed:", missing)
print("Changed:", changed)
