import json, os

base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "translations")
with open(os.path.join(base, "reference_catalog_3753.json"), "r", encoding="utf-8") as f:
    ref = json.load(f)

shard_dir = os.path.join(base, "shards")
os.makedirs(shard_dir, exist_ok=True)

# Split by byte budget <= 38000 bytes and <= 250 lines so each shard fits in 1 read_file call
shards = []
cur = []
cur_bytes = 0
for e in ref:
    line = json.dumps({"i": e["index"], "c": e["context"], "s": e["source"], "fr": e.get("french", "")}, ensure_ascii=False) + "\n"
    b = len(line.encode("utf-8"))
    if cur and (len(cur) >= 240 or cur_bytes + b > 38000):
        shards.append(cur)
        cur = []
        cur_bytes = 0
    cur.append(line)
    cur_bytes += b
if cur:
    shards.append(cur)

for idx, lines in enumerate(shards):
    out_p = os.path.join(shard_dir, f"in_{idx:02d}.jsonl")
    with open(out_p, "w", encoding="utf-8") as f:
        f.writelines(lines)
    print(f"Shard {idx:02d}: {len(lines)} lines, {os.path.getsize(out_p)} bytes")
print("Total shards:", len(shards))
