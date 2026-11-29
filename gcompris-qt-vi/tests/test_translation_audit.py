import json

with open('build/translations/vi_catalog_3753.json', 'r', encoding='utf-8') as f:
    cat = json.load(f)

keywords = ['color', 'shape', 'number', 'maze', 'memory', 'baby', 'alphabet', 'letter']

print("=== CHECKING PRESCHOOL ACTIVITY INFO TITLES & INSTRUCTIONS ===")
for e in cat:
    s = e['source']
    t = e['translation']
    c = e['context']
    if c == 'ActivityInfo':
        if any(k in s.lower() for k in keywords):
            print(f"[{c}] {s!r}\n  -> {t!r}")
