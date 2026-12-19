# AURA Academic Audit Holdout — Case-Authoring Guide

This guide defines how to author and hand off the **100+ independently authored cases** required by [`SCOPE.md`](../../../SCOPE.md) to evaluate AURA's academic-policy audit pipeline (`run_benchmark.py`).

---

## 1. Who Should Author Cases (Independence Rule)

- **Independent authors only:** Cases must be written by people who **do not tune** AURA's retrieval, prompts, evaluator, or verification heuristics.
- **Blind labeling:** Authors must label every claim strictly from the authoritative policy text **before** seeing AURA's predictions or error logs.
- **No leakage from tuned/holdout sets:** Do not copy, lightly reword, or derive cases from the existing 44 tuned cases (`academic_cases.json`) or 20 existing holdout cases (`academic_holdout.json`).

---

## 2. Authoritative Policy Corpus (at `7db7048`)

`aura-system/backend/benchmarks/run_benchmark.py` calls `compliance_service.sync_ground_truth_documents()`, which loads **both** of the following sources into the active ground-truth store:

1. **Four Markdown policy files** in `aura-system/backend/data/campus_docs/`:
   - `2025_2026_Academic_Calendar.md` — Fall 2025 & Spring 2026 registration, add/drop, withdrawal, recess, finals, and commencement/conferral dates.
   - `Computer_Science_Course_Catalog.md` — CS 101, CS 201, CS 301, CS 480 credits, prerequisites, corequisites, and B.S. graduation credit/GPA rules.
   - `Financial_Aid_and_Scholarships.md` — Presidential Honors Merit Scholarship, Dean's Academic Excellence Scholarship, and Federal Aid Satisfactory Academic Progress (SAP) rules.
   - `Student_Code_of_Conduct_AI_Policy.md` — Section 4.1 (plagiarism, first/repeat sanctions, final exam exemption rule) and Section 4.2 (generative AI syllabus authorization).
2. **Built-in starter corpus** (`CAMPUS_DEMO_DOCUMENTS`) in `aura-system/backend/scripts/ingest_campus_corpus.py`, which is seeded alongside the Markdown files.

Authors must base all labels **solely** on these two loaded sources—never on outside university knowledge or assumptions.

---

## 3. What a Good Case Looks Like

Each case should test **one realistic, checkable claim** with an **unambiguous scope**:

- Specify the relevant **term or date** (e.g., `Fall 2025`, `Spring 2026`) when a rule is term-specific.
- Specify the **student category, course, or program** (e.g., `undergraduate students`, `CS 480`, `Presidential Honors Merit Scholarship`) so the claim cannot be true for one group and false for another.
- Keep each claim atomic (avoid bundling two independent facts with different truth values into one claim).
- Phrase claims like realistic statements an advisor, student, or LLM draft might make—not verbatim copy-paste of policy headings.

---

## 4. How to Assign Labels

Use only the three existing benchmark labels:

| Label | Definition |
|---|---|
| `supported` | The applicable policy explicitly backs the claim (all stated numbers, dates, conditions, and scope match). |
| `contradicted` | The applicable policy explicitly conflicts with the claim (e.g., wrong date, wrong credit count, violated rule, or explicit prohibition). |
| `insufficient_evidence` | The policy corpus does not settle the claim (the topic, term, program, exception, or detail is absent or unstated in the four policy files). |

---

## 5. How to Record Sources & Rationale

Every case must record:

- **`policy_reference`**:
  - **Citing a Markdown policy file:** `<filename>.md § <Section / Bullet>` (e.g., `2025_2026_Academic_Calendar.md § Section 1 (Final Course Withdrawal Deadline)`).
  - **Citing `CAMPUS_DEMO_DOCUMENTS`:** `CAMPUS_DEMO_DOCUMENTS["<Document Title>"] § <Section>` (e.g., `CAMPUS_DEMO_DOCUMENTS["2025-2026 Academic Calendar & Registration Deadlines"] § Section 1`).
  - **For `insufficient_evidence`:** list the policy file(s) and/or `CAMPUS_DEMO_DOCUMENTS` entries checked (e.g., `Checked: Financial_Aid_and_Scholarships.md § Section 1–2; Computer_Science_Course_Catalog.md; CAMPUS_DEMO_DOCUMENTS`).
  - **Flagging conflicting policy passages:** if a Markdown file in `data/campus_docs/` and `CAMPUS_DEMO_DOCUMENTS` disagree on a rule, date, or threshold, prefix `label_rationale` with `CONFLICT:` and cite both passages in `policy_reference` so Day 2 reviewers can resolve the discrepancy.
- **`label_rationale`**:
  - For `supported` / `contradicted`: a short 1–2 sentence explanation citing the exact fact/limit in the passage and why the claim matches or conflicts.
  - For `insufficient_evidence`: explicitly state what information is missing from the checked sections.

---

## 6. Coverage & Deduplication

Aim for balanced coverage across all six categories:

1. `deadlines` — add/drop, withdrawal, finals, commencement, conferral dates.
2. `eligibility` — prerequisites, corequisites, standing, GPA/enrollment requirements.
3. `exceptions` — medical leave exceptions, syllabus-authorized AI use, no GPA-based final exam exemptions.
4. `numeric_limits` — credit hours, dollar caps, GPA cutoffs, 67% pace, 150% max timeframe.
5. `term_specific_rules` — rules scoped to Fall 2025 vs. Spring 2026.
6. `out_of_policy` — plausible academic claims not settled by the corpus (e.g., Summer 2026 dates, graduate/transfer rules, appeals timelines, unlisted CS courses, campus services).

**Deduplication check:** Before submitting, compare every new claim against `academic_cases.json` (44 cases) and `academic_holdout.json` (20 cases) to ensure no exact duplicates or close paraphrases.

---

## 7. Instructional Worked Examples (Do NOT Include in Scored Holdout)

> **Important:** The three examples below are **instructional only**. Do not copy them into the scored holdout dataset or count them toward the 100+ independently authored cases.

```json
[
  {
    "id": "ex-supported-01",
    "claim": "In Fall 2025, dropping a course before 5:00 PM EST on September 12 leaves no record on the student's transcript.",
    "expected": "supported",
    "category": "deadlines",
    "policy_reference": "2025_2026_Academic_Calendar.md § Section 1 (Add/Drop Deadline Without Penalty)",
    "label_rationale": "Section 1 states the Fall 2025 add/drop deadline without penalty is Friday, September 12, 2025 at 5:00 PM EST and courses dropped by this deadline do not appear on the student transcript."
  },
  {
    "id": "ex-contradicted-01",
    "claim": "A student who has completed 75 credit hours meets the standing requirement to enroll in CS 480.",
    "expected": "contradicted",
    "category": "eligibility",
    "policy_reference": "Computer_Science_Course_Catalog.md § Upper-Division Requirements (CS 480)",
    "label_rationale": "CS 480 requires Senior Standing, explicitly defined in the catalog as a minimum of 90 earned credit hours, so 75 credit hours conflicts with the policy."
  },
  {
    "id": "ex-insufficient-01",
    "claim": "Transfer credits from an accredited community college count toward the 90-credit senior standing threshold for CS 480.",
    "expected": "insufficient_evidence",
    "category": "out_of_policy",
    "policy_reference": "Checked: Computer_Science_Course_Catalog.md § Upper-Division Requirements & Degree Graduation Regulations",
    "label_rationale": "The catalog specifies 90 earned credit hours for senior standing but does not state whether or how transfer credits from external institutions count toward that threshold."
  }
]
```

---

## 8. Template Contract vs. `run_benchmark.py`

- **Existing runner contract (`run_benchmark.py`):** Expects a JSON object with `"domain": "academic"`, `"version": 1`, and `"cases": [...]` where each item has `"id"`, `"claim"`, and `"expected"`.
- **Authoring template (`academic_holdout_template.json`):** Reuses `"domain"`, `"version"`, `"cases"`, `"id"`, `"claim"`, and `"expected"`, and adds three review/reporting fields per case:
  - `"category"` (`deadlines | eligibility | exceptions | numeric_limits | term_specific_rules | out_of_policy`)
  - `"policy_reference"` (source file + section/passage, or checked files for `insufficient_evidence`)
  - `"label_rationale"` (short justification or missing-information note)
- `run_benchmark.py` ignores extra keys on each case object, so files authored with this template remain directly runnable while supporting Day 2 label review and future per-category metrics.

---

## 9. How to Submit & Hand Off for Day 2 Review

1. Copy `academic_holdout_template.json` to a batch file (e.g., `holdout_batch_<author>.json`).
2. Populate `"cases"` with independently authored cases using unique IDs (e.g., `ind-001`, `ind-002`, ...).
3. Validate JSON syntax:
   ```bash
   python3 -m json.tool holdout_batch_<author>.json > /dev/null
   ```
4. Verify no duplicates or close paraphrases against `academic_cases.json` and `academic_holdout.json`.
5. **Day 2 handoff:** Submit the JSON batch for independent second-person review of **at least 20%** of the cases. Because each case includes `category`, `policy_reference`, and `label_rationale`, the second reviewer can verify the label directly against the cited passage and log/resolve any disagreements before merging into the scored holdout.

