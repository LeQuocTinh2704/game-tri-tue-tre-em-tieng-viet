import struct, sys, traceback
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from tools.rcc_packer import RCCBuilder, RCCValidator

builder = RCCBuilder()
long_content = b"PRESCHOOL VIETNAMESE DATASET PAYLOAD " * 100
builder.add_file("resource/data.json", long_content, compress=True)
valid_rcc = bytearray(builder.build())

magic, ver, tree_off, data_off, names_off = struct.unpack(">4sIIII", valid_rcc[:20])
print(f"data_off={data_off}, names_off={names_off}, tree_off={tree_off}, len={len(valid_rcc)}")

# Corrupt payload
valid_rcc[data_off + 12 : data_off + 25] = b"CORRUPTED_STREAM_HEADER"

val = RCCValidator(bytes(valid_rcc))
stats = val.validate()
print("Stats errors:", stats["errors"])
for err in stats["errors"]:
    print(" - Error:", err)
assert any("Failed decompressing" in err for err in stats["errors"])
print("1.7 passed!")
