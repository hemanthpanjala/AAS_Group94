"""Writes the synthetic dataset (4 employee cases + catalogues + schedule + ad-hoc docs).

Run:  python data/generate_synthetic.py
All names, numbers and IDs are made up.
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "synthetic"


def jdump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def tdump(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.strip() + "\n", encoding="utf-8")


# ---------------------------------------------------------------- catalogue
JDS = [
    {"jd_id": "JD-BE-02", "version": 2, "role": "Backend Engineer II", "level": "L2",
     "status": "superseded", "effective_date": "2025-04-01",
     "required_skills": ["Java", "Spring Boot", "SQL", "REST APIs", "Git"],
     "responsibilities": ["Build and maintain backend services", "Write unit and integration tests"]},
    {"jd_id": "JD-BE-02", "version": 3, "role": "Backend Engineer II", "level": "L2",
     "status": "current", "effective_date": "2026-06-01",
     "required_skills": ["Java", "Spring Boot", "SQL", "REST APIs", "Git", "Docker", "Kafka", "CI/CD"],
     "responsibilities": ["Build and maintain backend services",
                          "Own deployment of services through CI/CD pipelines",
                          "Write unit and integration tests",
                          "Work with Kafka based event flows"]},
    {"jd_id": "JD-BE-03", "version": 1, "role": "Senior Backend Engineer", "level": "L3",
     "status": "superseded", "effective_date": "2025-04-01",
     "required_skills": ["Java", "Spring Boot", "System design", "Mentoring"],
     "responsibilities": ["Design services end to end", "Mentor junior engineers"]},
    {"jd_id": "JD-BE-03", "version": 2, "role": "Senior Backend Engineer", "level": "L3",
     "status": "current", "effective_date": "2026-06-01",
     "required_skills": ["Java", "Spring Boot", "System design", "Kafka", "CI/CD", "Mentoring",
                         "Stakeholder communication"],
     "responsibilities": ["Design services end to end", "Mentor junior engineers",
                          "Lead technical discussions with stakeholders"]},
]

MODULES = [
    {"module_id": "M-JAVA-ADV", "title": "Advanced Java and concurrency", "prerequisites": [],
     "skills": ["Java"], "est_hours": 8, "rubric_id": "RB-BACKEND"},
    {"module_id": "M-SPRING-DEEP", "title": "Spring Boot in depth", "prerequisites": ["M-JAVA-ADV"],
     "skills": ["Spring Boot"], "est_hours": 8, "rubric_id": "RB-BACKEND"},
    {"module_id": "M-KAFKA-101", "title": "Kafka basics", "prerequisites": [],
     "skills": ["Kafka"], "est_hours": 6, "rubric_id": "RB-BACKEND"},
    {"module_id": "M-KAFKA-ADV", "title": "Kafka for production services", "prerequisites": ["M-KAFKA-101"],
     "skills": ["Kafka"], "est_hours": 8, "rubric_id": "RB-BACKEND"},
    {"module_id": "M-CICD", "title": "CI/CD pipelines and Jenkins basics", "prerequisites": [],
     "skills": ["CI/CD", "Jenkins"], "est_hours": 6, "rubric_id": "RB-BACKEND"},
    {"module_id": "M-TERRAFORM-101", "title": "Terraform basics", "prerequisites": [],
     "skills": ["Terraform"], "est_hours": 6, "rubric_id": "RB-BACKEND"},
    {"module_id": "M-SYSDESIGN", "title": "System design for services", "prerequisites": ["M-SPRING-DEEP", "M-KAFKA-101"],
     "skills": ["System design"], "est_hours": 10, "rubric_id": "RB-PROMO"},
    {"module_id": "M-MENTORING", "title": "Mentoring and technical leadership", "prerequisites": [],
     "skills": ["Mentoring", "Stakeholder communication"], "est_hours": 6, "rubric_id": "RB-PROMO"},
    {"module_id": "M-AZ-FUNC", "title": "Azure Functions quick start", "prerequisites": [],
     "skills": ["Azure Functions"], "est_hours": 5, "rubric_id": "RB-POC"},
    {"module_id": "M-COSMOS-101", "title": "Cosmos DB for Java developers", "prerequisites": ["M-AZ-FUNC"],
     "skills": ["Cosmos DB"], "est_hours": 5, "rubric_id": "RB-POC"},
]

RUBRICS = [
    {"rubric_id": "RB-BACKEND", "version": 1, "status": "superseded", "task_type": "hands_on_task",
     "criteria": [{"name": "Correctness", "weight": 0.6}, {"name": "Code quality", "weight": 0.4}],
     "pass_threshold": 0.6, "reviewer_role": "manager"},
    {"rubric_id": "RB-BACKEND", "version": 3, "status": "current", "task_type": "hands_on_task",
     "criteria": [{"name": "Correctness", "weight": 0.4}, {"name": "Code quality", "weight": 0.3},
                  {"name": "Tests", "weight": 0.3}],
     "pass_threshold": 0.7, "reviewer_role": "sme_assessor"},
    {"rubric_id": "RB-PROMO", "version": 2, "status": "current", "task_type": "design_review",
     "criteria": [{"name": "Design depth", "weight": 0.5}, {"name": "Trade-off reasoning", "weight": 0.3},
                  {"name": "Communication", "weight": 0.2}],
     "pass_threshold": 0.75, "reviewer_role": "manager"},
    {"rubric_id": "RB-POC", "version": 1, "status": "current", "task_type": "poc_demo",
     "criteria": [{"name": "Working demo", "weight": 0.6}, {"name": "Handover notes", "weight": 0.4}],
     "pass_threshold": 0.7, "reviewer_role": "sme_assessor"},
]

POC_GUIDE = """
# Azure Functions with Cosmos DB: PoC guide

Use this guide when an engineer from a Java and Spring Boot background builds a short PoC on Azure.

- Start with one HTTP triggered function. Keep the first demo small.
- Model order events as documents in Cosmos DB, partitioned by order id.
- Deploy with Terraform so the setup can be repeated.
- Plan the demo with the product owner at least two days before the delivery date.
"""

# ---------------------------------------------------------------- schedule
FEED_DATE = "2026-12-09"
FEED = [
    # employee, entry_type, start, end, weekly_hours_available
    ("E1001", "capacity", "2026-12-08", "2027-03-31", 6),
    ("E1001", "leave", "2026-12-24", "2026-12-26", 0),
    ("E1002", "capacity", "2026-12-08", "2027-03-31", 6),
    ("E1002", "night_shift", "2027-01-04", "2027-01-31", 4),
    ("E1003", "capacity", "2026-12-08", "2027-03-31", 6),
]
CALENDAR = [
    {"employee_id": "E1001", "type": "release", "title": "Quarter end release", "start": "2026-12-21", "end": "2026-12-23"},
    {"employee_id": "E1002", "type": "audit", "title": "Internal audit support", "start": "2027-01-11", "end": "2027-01-15"},
    {"employee_id": "E1003", "type": "release", "title": "Billing release 4.2 freeze", "start": "2026-12-16", "end": "2026-12-18"},
    {"employee_id": "E1003", "type": "poc_milestone", "title": "PoC demo to the product owner", "start": "2026-12-28", "end": "2026-12-28"},
]

# ---------------------------------------------------------------- employees
def write_case1():
    d = OUT / "employees" / "E1001_new_hire"
    jdump(d / "case.json", {"employee_id": "E1001", "case_type": "new_hire", "manager_id": "M2001",
                            "jd_ref": {"jd_id": "JD-BE-02", "version": 3},
                            "rubric_ref": {"rubric_id": "RB-BACKEND", "version": 3},
                            "joining_date": "2026-12-01"})
    tdump(d / "resume.txt", """
Name: Arjun Mehta
Email: arjun.mehta@example.com
Phone: +91 98765 43210
Experience: 3 years
Skills: Java, Spring Boot, SQL, REST APIs, Git, Docker
Summary: Backend developer with three years in retail and payments. Worked on order and invoice services.
""")
    jdump(d / "interview_feedback.json", {
        "employee_id": "E1001", "interview_date": "2026-11-10",
        "interviewers": [
            {"interviewer": "INT-A",
             "skill_ratings": {"Java": 4, "Spring Boot": 4, "SQL": 3, "Kafka": 2, "CI/CD": 2, "Docker": 3},
             "positives": ["Strong core Java and clean code"],
             "improvements": ["Limited hands-on work with event streaming", "Has not owned a deployment pipeline"],
             "comments": "Good problem solving. Will need support on Kafka."},
            {"interviewer": "INT-B",
             "skill_ratings": {"Java": 4, "Spring Boot": 3, "SQL": 3, "Kafka": 1, "CI/CD": 2, "Docker": 3},
             "positives": ["Explains trade-offs well"],
             "improvements": ["Needs more exposure to production support"],
             "comments": "Learns fast. Confident with databases."}]})
    tdump(d / "week1_notes.txt", """
Week-1 check-in | E1001 | 2026-12-07
- The nightly build still runs on an old Jenkins job. There is no documentation. Ravi has the access and handled it until now.
- Expected to attend the Tuesday sync with the billing team and give a short status update every week.
- Infra changes go through Terraform modules owned by the platform team. Any change needs a request to them.
- Code reviews need sign off from Meena before merge, even for small fixes.
- The service is Java with Spring Boot 2.x and uses Kafka for events.
""")


def write_case2():
    d = OUT / "employees" / "E1002_promotion"
    jdump(d / "case.json", {"employee_id": "E1002", "case_type": "promotion", "manager_id": "M2002",
                            "jd_ref": {"jd_id": "JD-BE-02", "version": 3},
                            "target_jd_ref": {"jd_id": "JD-BE-03", "version": 2},
                            "rubric_ref": {"rubric_id": "RB-PROMO", "version": 2}})
    tdump(d / "resume.txt", """
Name: Priya Nair
Email: priya.nair@example.com
Phone: 98765 11223
Experience: 6 years
Skills: Java, Spring Boot, SQL, REST APIs, Git, Docker, Kafka, CI/CD
Summary: Backend engineer who led the Billing API v2 rewrite. You can reach me on 98765 11223 for references.
""")
    jdump(d / "appraisals.json", [
        {"year": 2024, "rating": 3.8, "summary": "Meets expectations", "comments": "Reliable delivery, needs wider ownership."},
        {"year": 2025, "rating": 4.2, "summary": "Exceeds expectations", "comments": "Led the Billing API v2 work and mentored two juniors."}])
    jdump(d / "feedback_360.json", [
        {"reviewer_role": "peer", "ratings": {"System design": 3, "Mentoring": 4, "Stakeholder communication": 3, "Kafka": 3},
         "comments": "Helpful in reviews. Designs are sound but sometimes miss failure cases."},
        {"reviewer_role": "mentor", "ratings": {"System design": 3, "Mentoring": 5, "Stakeholder communication": 4, "Kafka": 4},
         "comments": "Natural mentor. Should present designs to wider groups."},
        {"reviewer_role": "skip_level", "ratings": {"System design": 4, "Mentoring": 4, "Stakeholder communication": 3, "Kafka": 3},
         "comments": "Ready for more scope with some support on design reviews."}])
    jdump(d / "delivery_history.json", [
        {"project": "Billing API v2", "year": 2025, "role": "Backend lead", "outcome": "Delivered on time"},
        {"project": "Invoice export", "year": 2024, "role": "Developer", "outcome": "Delivered with one week delay"}])
    jdump(d / "committee_input.json", {
        "date": "2026-11-28", "recommendation": "Ready in two quarters with a focus on system design",
        "notes": "Panel liked the mentoring record. Wants one more large design led end to end."})


def write_case3():
    d = OUT / "employees" / "E1003_poc"
    jdump(d / "case.json", {"employee_id": "E1003", "case_type": "poc", "manager_id": "M2003",
                            "jd_ref": {"jd_id": "JD-BE-02", "version": 3},
                            "rubric_ref": {"rubric_id": "RB-POC", "version": 1}})
    tdump(d / "resume.txt", """
Name: Karan Shah
Email: karan.shah@example.com
Phone: +91 91234 56780
Experience: 4 years
Skills: Java, Spring Boot, MySQL, REST APIs, Docker
Summary: Backend developer, mostly on order management. No cloud platform work so far.
""")
    tdump(d / "poc_brief.txt", """
Project: Order status PoC on serverless
Target platform: Azure Functions with Cosmos DB
Current stack: Java, Spring Boot, MySQL
Required skills: Azure Functions, Cosmos DB, Terraform, Java
Delivery window: 2026-12-14 to 2026-12-28
Scope:
- Build an HTTP triggered function that returns order status
- Store order events in Cosmos DB
- Demo to the product owner on the last day
""")


def write_case4():
    """Intentionally broken. Faults: no manager_id, no JD version, old rubric version,
    conflicting ratings, target role same as current role, no schedule rows, PII in free text."""
    d = OUT / "employees" / "E1004_malformed"
    jdump(d / "case.json", {"employee_id": "E1004", "case_type": "promotion",
                            "jd_ref": {"jd_id": "JD-BE-02"},
                            "target_jd_ref": {"jd_id": "JD-BE-02", "version": 3},
                            "rubric_ref": {"rubric_id": "RB-BACKEND", "version": 1}})
    tdump(d / "resume.txt", """
Name: Rohan Das
Email: rohan.das@example.com
Phone: 90000 12345
Experience: 5 years
Skills: Java, Spring Boot, SQL
Summary: Backend developer. PAN for the HR file is ABCDE1234F.
""")
    jdump(d / "appraisals.json", [{"year": 2025, "rating": 3.5, "summary": "Meets expectations", "comments": "Steady."}])
    jdump(d / "feedback_360.json", [
        {"reviewer_role": "peer", "ratings": {"Spring Boot": 5, "System design": 3}, "comments": "Very strong on Spring."},
        {"reviewer_role": "mentor", "ratings": {"Spring Boot": 1, "System design": 3}, "comments": "Struggles with Spring basics."}])
    jdump(d / "committee_input.json", {
        "date": "2026-11-28", "recommendation": "Hold",
        "notes": "Identity verified with Aadhaar 2345 6789 0123 for the HR file."})


# ---------------------------------------------------------------- ad hoc
def write_adhoc():
    tdump(OUT / "adhoc" / "meeting_notes_2026-12-03.txt", """
Billing team sync, 3 Dec
- Nightly build moves to the new pipeline in January.
- For Jenkins access ask Ravi (ravi.k@example.com or 90123 45678).
- Release freeze for 4.2 starts on 16 Dec.
""")
    tdump(OUT / "adhoc" / "kt_billing_service.md", """
# Billing service handover

The billing service is a Spring Boot application. It publishes invoice events to Kafka.

Deployment is done through the nightly Jenkins job. The job needs a service account that only the platform team can create.

Known quirk: the invoice export endpoint times out for accounts with more than 50,000 invoices. Use the batch export instead.
""")


def main():
    jdump(OUT / "catalogue" / "jds.json", JDS)
    jdump(OUT / "catalogue" / "modules.json", MODULES)
    jdump(OUT / "catalogue" / "rubrics.json", RUBRICS)
    tdump(OUT / "catalogue" / "poc_guides" / "azure_functions_cosmos_guide.md", POC_GUIDE)

    (OUT / "schedule").mkdir(parents=True, exist_ok=True)
    with open(OUT / "schedule" / "leave_shift_feed.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["employee_id", "entry_type", "start_date", "end_date", "weekly_hours_available", "source", "feed_date"])
        for e, t, s, en, h in FEED:
            w.writerow([e, t, s, en, h, "HRMS", FEED_DATE])
    jdump(OUT / "schedule" / "calendar_events.json", CALENDAR)

    write_case1()
    write_case2()
    write_case3()
    write_case4()
    write_adhoc()
    n = sum(1 for p in OUT.rglob("*") if p.is_file())
    print(f"wrote {n} files under {OUT}")


if __name__ == "__main__":
    main()
