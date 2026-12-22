"""Build the KVU policy test pack.  Usage: python build.py OUTDIR [--oversize-mb N]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pdflib import build_pdf
import policies, datafiles, edge_and_submissions as es, answer_key

out = sys.argv[1] if len(sys.argv) > 1 else "kvu_test_pack"
mb = 26
if "--oversize-mb" in sys.argv:
    mb = float(sys.argv[sys.argv.index("--oversize-mb") + 1])

dirs = {k: os.path.join(out, k) for k in ["policies", "submissions", "edge_cases", "answer_key"]}
for d in dirs.values():
    os.makedirs(d, exist_ok=True)

for name, (meta, blocks) in policies.DOCS.items():
    build_pdf(os.path.join(dirs["policies"], name), meta, blocks)
datafiles.write_all(dirs["policies"])
es.make_oversized_pdf.__defaults__ = (mb,)
es.write_all(dirs["edge_cases"], dirs["submissions"])
answer_key.write_all(dirs["answer_key"])
print("built", out)
