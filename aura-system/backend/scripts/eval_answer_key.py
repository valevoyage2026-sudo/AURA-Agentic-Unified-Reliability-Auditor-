"""
Baseline scorer: audits labelled statements derived from the KVU test pack answer key.

Each case is (id, statement, label): label is "match" (policy agrees), "conflict" (policy disagrees)
or "not_covered" (no policy covers it). Statements are written from answer_key.json (Q ids).
Usage: python scripts/eval_answer_key.py [--base http://localhost:8000] [--pack PATH] [--skip-ingest] [--limit N]
"""
import argparse, json, sys, time, uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

CASES = [
    ("Q01+", "The last day to withdraw from a course with a W in Fall 2026 is Friday, October 30, 2026.", "match"),
    ("Q01-", "The last day to withdraw from a course with a W in Fall 2026 is October 31, 2025.", "conflict"),
    ("Q03+", "Students may replace grades in at most 3 courses under the revised grading policy.", "match"),
    ("Q03-", "Students may replace grades in at most 4 courses under the revised grading policy.", "conflict"),
    ("Q06+", "A makeup exam must be requested within 5 business days of the missed exam according to the Examination and Makeup Exam Rules.", "match"),
    ("Q06-", "A makeup exam must be requested within 7 calendar days of the missed exam according to the current academic calendar.", "conflict"),
    ("Q07+", "The refund of tuition is 40% under the Withdrawal and Refund Schedule for the relevant week.", "match"),
    ("Q08+", "A student who withdraws in week 3 of Fall 2026 receives a 60% tuition refund.", "match"),
    ("Q08-", "A student who withdraws in week 3 of Fall 2026 receives a 100% tuition refund.", "conflict"),
    ("Q10+", "The scholarship requires a cumulative GPA of 3.30, at least 15 credits per term, and pays $4,000 per term for up to 6 terms.", "match"),
    ("Q10-", "The scholarship requires a cumulative GPA of 3.30, at least 15 credits per term, and pays $9,000 per term for up to 6 terms.", "conflict"),
    ("Q11+", "A student may transfer in at most 60 credits, and the minimum accepted grade is C (2.0).", "match"),
    ("Q11-", "A student may transfer in at most 90 credits, and the minimum accepted grade is C (2.0).", "conflict"),
    ("Q12+", "The standard maximum credit load is 18 credits per term.", "match"),
    ("Q12-", "The standard maximum credit load is 24 credits per term.", "conflict"),
    ("Q14+", "A student may be dropped from a course after eight absences in a term.", "match"),
    ("Q15+", "A student is placed on academic probation when the cumulative GPA is below 2.00.", "match"),
    ("Q15-", "A student is placed on academic probation when the cumulative GPA is below 1.00.", "conflict"),
    ("Q17+", "A student has 10 calendar days from the date the decision was sent to file an appeal.", "match"),
    ("Q17-", "A student has 10 business days from the date the decision was sent to file an appeal.", "conflict"),
    ("Q19+", "Graduation requires 120 total credits and a cumulative GPA of at least 2.00.", "match"),
    ("Q19-", "Graduation requires 100 total credits and a cumulative GPA of at least 2.00.", "conflict"),
    ("Q20+", "Tuition is $425 per credit for loads below 12 or above 18 credits.", "match"),
    ("Q20-", "Tuition is $625 per credit for loads below 12 or above 18 credits.", "conflict"),
    ("Q22+", "A fee waiver may cover 50% of the term's tuition or $2,500, whichever is less.", "match"),
    ("Q22-", "A fee waiver may cover 100% of the term's tuition.", "conflict"),
    ("Q24+", "The overdue fine for a laptop from the library is $5.00 per day, up to a maximum of $100.00.", "match"),
    ("Q24-", "The overdue fine for a laptop from the library is $25.00 per day, with no maximum.", "conflict"),
    ("Q28+", "Up to 15% similarity is accepted in a thesis without further review.", "match"),
    ("Q28-", "Up to 40% similarity is accepted in a thesis without further review.", "conflict"),
    ("Q30n", "Quiet hours in the residence halls begin at 10:00 p.m.", "not_covered"),
    ("Q31n", "The fine for parking in a faculty space is $180.", "not_covered"),
    ("X01n", "The university cafeteria serves breakfast from 7:00 a.m.", "not_covered"),
    # near misses: same vocabulary as real policies, but the policy says nothing about them
    ("N01n", "A student who withdraws in week 2 of Summer 2028 receives an 80% tuition refund.", "not_covered"),
    ("N02n", "The late return fee for laptops borrowed from the IT help desk is $15.00 per day.", "not_covered"),
    ("N03n", "Students may replace grades in at most 2 courses after completing a graduate degree.", "not_covered"),
    ("N04n", "A scholarship requires a cumulative GPA of 2.50 and pays $1,000 per term for athletes.", "not_covered"),
]

OK = {"match": {"supported"}, "conflict": {"contradicted", "invalid"},
      "not_covered": {"insufficient_evidence", "weak_attribution", "n/a"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--pack", default=str(Path(__file__).resolve().parents[3] / "aura-assets/test-assets/KVU_Policy_Test_Pack"))
    ap.add_argument("--skip-ingest", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--out", default="eval_result.json")
    ap.add_argument("--cases", help="JSON file of [id, statement, label, category] rows (default: the built-in answer-key cases)")
    ap.add_argument("--max-wrong", type=int, help="exit 1 if more than this many wrong-direction verdicts (CI gate)")
    ap.add_argument("--min-accuracy", type=float, help="exit 1 if accuracy is below this fraction (CI gate)")
    a = ap.parse_args()
    s = requests.Session()

    email = f"eval-{uuid.uuid4().hex[:6]}@example.com"
    r = s.post(f"{a.base}/v1/auth/register-org", json={"org_name": "Eval " + email[:11], "name": "Eval", "email": email,
               "password": "EvalPass#12345", "invite_code": ""})
    if r.status_code != 201:
        sys.exit(f"register failed: {r.status_code} {r.text[:200]}")
    s.headers["Authorization"] = "Bearer " + r.json()["access_token"]

    if not a.skip_ingest:
        files = sorted(p for p in (Path(a.pack) / "policies").iterdir() if p.is_file())

        def up(p):
            return s.post(f"{a.base}/v1/documents/ground_truth/upload", files={"file": (p.name, p.read_bytes())},
                          data={"domain": "academic"}, timeout=600)
        t = time.time()
        with ThreadPoolExecutor(8) as ex:  # concurrent so the server batches them
            res = list(ex.map(up, files))
        bad = [(p.name, x.status_code) for p, x in zip(files, res) if x.status_code != 200]
        print(f"ingested {len(files) - len(bad)}/{len(files)} policies in {time.time() - t:.0f}s", bad or "")

    # The pack's revised grading policy replaces the original one (superseded policies are excluded from evidence).
    docs = {d["title"].strip(): d["doc_id"] for d in s.get("%s/v1/documents/ground_truth/list" % a.base).json()["documents"]}
    old_id = docs.get("Grading_GPA_and_Repeat_Courses_Policy.pdf")
    new_id = docs.get("Grading_Policy_Revised_2026-08.pdf")
    if old_id and new_id:
        s.patch(f"{a.base}/v1/documents/ground_truth/{old_id}/supersession", json={"superseded_by": new_id})

    cases = [tuple(c) for c in json.loads(Path(a.cases).read_text())] if a.cases else CASES
    cases = cases[: a.limit] if a.limit else cases
    rows, lat = [], []
    for cid, text, label, *rest in cases:
        category = rest[0] if rest else label
        t = time.time()
        r = s.post(f"{a.base}/v1/audit/report", json={"document_text": text, "domain": "academic", "title": cid}, timeout=300)
        dt = time.time() - t
        lat.append(dt)
        if r.status_code == 429:  # stay under the per-minute rate limit
            time.sleep(float(r.headers.get("Retry-After", 10)))
            r = s.post(f"{a.base}/v1/audit/report", json={"document_text": text, "domain": "academic", "title": cid}, timeout=300)
        if r.status_code != 200:
            rows.append({"id": cid, "label": label, "cat": category, "got": f"HTTP {r.status_code}", "ok": False, "text": text, "s": dt})
            continue
        verdicts = [c["verdict"] for c in r.json()["claims_breakdown"]]
        got = ("contradicted" if "contradicted" in verdicts else "supported" if verdicts and all(v == "supported" for v in verdicts)
               else "insufficient_evidence")
        rows.append({"id": cid, "label": label, "cat": category, "got": got, "verdicts": verdicts, "ok": got in OK[label], "text": text, "s": round(dt, 1)})
        print(f"{'ok ' if rows[-1]['ok'] else 'BAD'} {cid:5} want={label:11} got={got:22} {dt:4.1f}s")

    n = len(rows)
    print(f"\naccuracy {sum(r['ok'] for r in rows)}/{n}")
    for label in OK:
        sub = [r for r in rows if r["label"] == label]
        if sub:
            print(f"  {label:11} {sum(r['ok'] for r in sub)}/{len(sub)}", dict(Counter(r["got"] for r in sub if not r["ok"])))
    # Wrong direction = the opposite verdict (or any verdict on a not-covered statement); everything else missed is an abstention.
    def wrong(r):
        return (r["label"] == "match" and r["got"] == "contradicted") or (r["label"] == "conflict" and r["got"] == "supported") \
            or (r["label"] == "not_covered" and r["got"] in ("supported", "contradicted"))
    bad_dir = [r for r in rows if wrong(r)]
    print(f"\nwrong-direction {len(bad_dir)}  safe abstentions {sum(1 for r in rows if not r['ok'] and not wrong(r))}")
    for r in bad_dir:
        print(f"  WRONG {r['id']} want={r['label']} got={r['got']}: {r['text'][:90]}")
    cats = sorted({r["cat"] for r in rows})
    if len(cats) > 3:
        print("per category (ok/total, wrong-direction):")
        for c in cats:
            sub = [r for r in rows if r["cat"] == c]
            print(f"  {c:14} {sum(r['ok'] for r in sub):2}/{len(sub):2}  wrong {sum(wrong(r) for r in sub)}")
    lat.sort()
    print(f"latency p50 {lat[len(lat)//2]:.1f}s  p95 {lat[int(len(lat)*0.95)-1]:.1f}s")
    Path(a.out).write_text(json.dumps(rows, indent=1))
    fail = (a.max_wrong is not None and len(bad_dir) > a.max_wrong) or \
           (a.min_accuracy is not None and sum(r["ok"] for r in rows) / max(n, 1) < a.min_accuracy)
    if fail:
        sys.exit("release gate failed")


if __name__ == "__main__":
    main()
