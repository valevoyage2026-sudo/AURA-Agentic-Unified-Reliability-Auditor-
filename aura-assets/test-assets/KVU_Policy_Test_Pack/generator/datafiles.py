"""Non-PDF policy files: #10 tuition CSV, #20 scholarship CSV, #23 library TXT, #24 offerings JSON."""
import csv, json, os

TUITION_ROWS = [
    # fee_type, amount, term, program
    ("Undergraduate tuition, flat rate (12-18 credits)", "5100.00", "Fall 2026", "All undergraduate programs"),
    ("Undergraduate tuition, flat rate (12-18 credits)", "5100.00", "Spring 2027", "All undergraduate programs"),
    ("Undergraduate tuition, per credit (under 12 or above 18 credits)", "425.00", "Fall 2026", "All undergraduate programs"),
    ("Undergraduate tuition, per credit (under 12 or above 18 credits)", "425.00", "Spring 2027", "All undergraduate programs"),
    ("Undergraduate tuition, per credit", "410.00", "Summer 2027", "All undergraduate programs"),
    ("Graduate tuition, per credit", "690.00", "Fall 2026", "MS Data Science"),
    ("Graduate tuition, per credit", "690.00", "Spring 2027", "MS Data Science"),
    ("Technology fee", "150.00", "Fall 2026", "All programs"),
    ("Technology fee", "150.00", "Spring 2027", "All programs"),
    ("Technology fee", "75.00", "Summer 2027", "All programs"),
    ("Student activity fee", "85.00", "Fall 2026", "All programs"),
    ("Student activity fee", "85.00", "Spring 2027", "All programs"),
    ("Lab fee, per lab course", "220.00", "Fall 2026", "BS Computer Science"),
    ("Lab fee, per lab course", "220.00", "Spring 2027", "BS Computer Science"),
    ("Lab fee, per lab course", "260.00", "Fall 2026", "BSN Nursing"),
    ("Lab fee, per lab course", "260.00", "Spring 2027", "BSN Nursing"),
    ("Clinical placement fee", "650.00", "Spring 2027", "BSN Nursing"),
    ("Program fee", "300.00", "Fall 2026", "BA Economics"),
    ("Program fee", "300.00", "Spring 2027", "BA Economics"),
    ("Graduation application fee", "100.00", "Spring 2027", "All programs"),
    ("Late graduation application fee", "50.00", "Spring 2027", "All programs"),
    ("Late registration fee", "75.00", "Spring 2027", "All programs"),
    ("Thesis binding and deposit fee", "120.00", "Spring 2027", "MS Data Science"),
]

SCHOLARSHIPS = [
    ("Presidential Scholarship", "3.50", "15", "6000", "8"),
    ("Dean's Merit Scholarship", "3.25", "12", "3500", "8"),
    ("STEM Excellence Award", "3.30", "15", "4000", "6"),
    ("Founders Need-Based Grant", "2.50", "12", "2000", "8"),
    ("Transfer Achievement Scholarship", "3.00", "12", "2500", "4"),
]

LIBRARY_TXT = """KESTREL VALLEY UNIVERSITY
University Libraries and Academic Computing Labs
LIBRARY AND LAB ACCESS RULES
Document: KVU-LIB-023   Version 1.1   Issued: July 20, 2026   Effective: August 24, 2026

1. BORROWING LIMITS
   Undergraduate students ........ 25 items at a time, 21-day loan, 2 renewals
   Graduate students ............. 50 items at a time, 42-day loan, 3 renewals
   Faculty and staff ............. 100 items at a time, semester loan
   Course reserve items .......... 3-hour in-library loan, no renewals
   Laptops and tablets ........... 1 device at a time, 3-day loan, no renewals

2. OVERDUE FINES
   General collection books ...... $0.25 per day
   Course reserve items .......... $1.00 per hour
   Laptops and tablets ........... $5.00 per day
   Maximum fine per item ......... $20.00 for books; $100.00 for devices
   An item 30 days overdue is treated as lost. The replacement cost plus a
   $15.00 processing fee is charged, and the overdue fine is waived.
   Borrowing is blocked when unpaid fines reach $25.00 or more.

3. COMPUTING LAB HOURS (Fall and Spring terms)
   Monday - Thursday ............. 8:00 a.m. - 10:00 p.m.
   Friday ........................ 8:00 a.m. - 6:00 p.m.
   Saturday ...................... 10:00 a.m. - 4:00 p.m.
   Sunday ........................ Closed
   During final examination week, the Engineering Lab (Room E-210) is open
   24 hours from Sunday noon to Friday 6:00 p.m.
   Summer hours: Monday - Friday, 9:00 a.m. - 5:00 p.m.

4. EQUIPMENT DAMAGE AND LOSS CHARGES
   Damage to lab or loaned equipment is charged at the actual repair cost
   plus a $25.00 processing fee.
   Lost or unrepairable laptop ...... $1,200.00
   Lost or unrepairable tablet ...... $450.00
   Lost charger or adapter .......... $45.00
   Damaged 3D printer component ..... actual repair cost, at least $75.00

5. CONDUCT IN LABS
   No food in computing labs; covered drinks only. Users must badge in with
   a KVU student ID card. Lab workstations are logged off automatically after
   30 minutes of inactivity, and unsaved work is lost.

Questions: library@kestrelvalley.edu (fictional address for testing)
"""

OFFERINGS = [
    {"course_code": "CS 101", "term": "Fall 2026", "section": "01", "seats": 120, "instructor": "Dr. Maya Okafor", "prerequisites": []},
    {"course_code": "CS 101", "term": "Spring 2027", "section": "01", "seats": 120, "instructor": "Prof. Daniel Reyes", "prerequisites": []},
    {"course_code": "CS 201", "term": "Fall 2026", "section": "01", "seats": 60, "instructor": "Dr. Priya Raman", "prerequisites": ["CS 101"]},
    {"course_code": "CS 201", "term": "Spring 2027", "section": "01", "seats": 60, "instructor": "Dr. Priya Raman", "prerequisites": ["CS 101"]},
    {"course_code": "CS 250", "term": "Fall 2026", "section": "01", "seats": 45, "instructor": "Dr. Henrik Larsen", "prerequisites": ["MATH 120"]},
    {"course_code": "CS 310", "term": "Fall 2026", "section": "01", "seats": 40, "instructor": "Dr. Henrik Larsen", "prerequisites": ["CS 201", "CS 250"]},
    {"course_code": "CS 340", "term": "Spring 2027", "section": "01", "seats": 40, "instructor": "Dr. Lena Fischer", "prerequisites": ["CS 201"]},
    {"course_code": "CS 420", "term": "Spring 2027", "section": "01", "seats": 35, "instructor": "Dr. Samuel Adeyemi", "prerequisites": ["CS 310", "STAT 210"]},
    {"course_code": "CS 495", "term": "Fall 2026", "section": "01", "seats": 24, "instructor": "Prof. Daniel Reyes", "prerequisites": ["CS 310"], "notes": "Senior standing (90+ credits) required"},
    {"course_code": "CS 495", "term": "Spring 2027", "section": "01", "seats": 24, "instructor": "Dr. Maya Okafor", "prerequisites": ["CS 310"], "notes": "Senior standing (90+ credits) required"},
    {"course_code": "CS 610", "term": "Fall 2026", "section": "01", "seats": 20, "instructor": "Dr. Samuel Adeyemi", "prerequisites": ["CS 420"]},
    {"course_code": "MATH 120", "term": "Fall 2026", "section": "01", "seats": 90, "instructor": "Dr. Grace Liu", "prerequisites": []},
    {"course_code": "MATH 120", "term": "Summer 2027", "section": "S1", "seats": 30, "instructor": "Dr. Grace Liu", "prerequisites": []},
    {"course_code": "MATH 121", "term": "Spring 2027", "section": "01", "seats": 60, "instructor": "Dr. Omar Haddad", "prerequisites": ["MATH 120"]},
    {"course_code": "STAT 210", "term": "Fall 2026", "section": "01", "seats": 70, "instructor": "Dr. Omar Haddad", "prerequisites": ["MATH 120"]},
    {"course_code": "STAT 210", "term": "Spring 2027", "section": "01", "seats": 70, "instructor": "Dr. Grace Liu", "prerequisites": ["MATH 120"]},
    {"course_code": "ECON 101", "term": "Fall 2026", "section": "01", "seats": 150, "instructor": "Prof. Ruth Abernathy", "prerequisites": []},
    {"course_code": "ECON 301", "term": "Fall 2026", "section": "01", "seats": 40, "instructor": "Prof. Ruth Abernathy", "prerequisites": ["ECON 101", "MATH 120"]},
    {"course_code": "BIOL 150", "term": "Fall 2026", "section": "01", "seats": 80, "instructor": "Dr. Isabel Moreno", "prerequisites": []},
    {"course_code": "NURS 210", "term": "Spring 2027", "section": "01", "seats": 32, "instructor": "Prof. Hannah Whitfield", "prerequisites": ["BIOL 150"], "notes": "BIOL 150 grade of B- or better"},
    {"course_code": "ENGL 110", "term": "Fall 2026", "section": "01", "seats": 25, "instructor": "Dr. Thomas Byrne", "prerequisites": []},
    {"course_code": "PHIL 220", "term": "Spring 2027", "section": "01", "seats": 35, "instructor": "Dr. Thomas Byrne", "prerequisites": ["ENGL 110"]},
    {"course_code": "INTN 390", "term": "Summer 2027", "section": "S1", "seats": 50, "instructor": "Career Development Center (faculty sponsor assigned)", "prerequisites": [], "notes": "Variable 1-6 credits; see KVU-CAR-017"},
]


def write_all(outdir):
    with open(os.path.join(outdir, "Tuition_and_Fees_Schedule_2026-2027.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fee_type", "amount_usd", "term", "program"])
        w.writerows(TUITION_ROWS)
    with open(os.path.join(outdir, "Scholarship_Renewal_Table_2026-2027.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["scholarship", "minimum_cumulative_gpa", "minimum_credits_per_term",
                    "award_per_term_usd", "renewal_limit_terms"])
        w.writerows(SCHOLARSHIPS)
    with open(os.path.join(outdir, "Library_and_Lab_Access_Rules.txt"), "w", encoding="utf-8") as f:
        f.write(LIBRARY_TXT)
    with open(os.path.join(outdir, "Course_Offerings_by_Term_2026-2027.json"), "w", encoding="utf-8") as f:
        json.dump({"institution": "Kestrel Valley University", "document": "KVU-REG-024",
                   "academic_year": "2026-2027", "generated": "2026-07-15",
                   "offerings": OFFERINGS}, f, indent=2)
