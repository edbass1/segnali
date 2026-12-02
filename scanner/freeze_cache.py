#!/usr/bin/env python3
"""Unisce le cache FotMob salvate da GitHub Actions (scanner/.cache/cache.json di piu' run)
in un unico file congelato: per ogni voce tiene la copia piu' recente. Usato una volta sola
dopo il blocco 401 di FotMob (dicembre 2026), prima che GitHub cancelli le cache vecchie."""
import gzip, json, os, sys
src, out = sys.argv[1], sys.argv[2]
merged, n = {}, 0
for f in sorted(os.listdir(src)):
    try: c = json.load(open(os.path.join(src, f), encoding="utf-8"))
    except Exception as e: print("salto", f, e); continue
    n += 1
    for b, d in c.items():
        if not isinstance(d, dict): continue
        M = merged.setdefault(b, {})
        for k, e in d.items():
            if isinstance(e, dict) and "t" in e and (k not in M or e["t"] > M[k]["t"]): M[k] = e
print("cache lette:", n, {b: len(d) for b, d in merged.items()})
if not n: sys.exit("nessuna cache trovata")
os.makedirs(os.path.dirname(out), exist_ok=True)
with gzip.open(out, "wt", encoding="utf-8") as f: json.dump(merged, f, ensure_ascii=False, separators=(",", ":"))
print("scritto", out, os.path.getsize(out), "byte")
