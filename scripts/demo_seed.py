"""Seed a plausible postnatal pelvic-floor diary, for screenshots and for trying it out.

Point it at a throwaway instance and it fills three weeks of data with a shape on
purpose: practice is steady, load events (the car seat, carrying the baby) cluster
on certain days, and "Heaviness / Dragging" arrives 2-5 hours after a *Heavy
Lifting* day far more often than on a day without one — so the "what follows a
session" card has something genuinely there to find, and severity trends gently
downward. The README and docs/media screenshots came from exactly this seed.

    SYMPHYSIO_DATA_DIR=$HOME/scratch/sypdemo SYMPHYSIO_MAIL_BACKEND=null \
      SYMPHYSIO_COOKIE_SECURE=0 uv run uvicorn app.main:app --port 8011
    python3 scripts/demo_seed.py            # then open http://127.0.0.1:8011

Running it twice against the same database doubles the data rather than failing,
which is fine for a demo install.
"""

import os
import random
from datetime import UTC, datetime, timedelta

import httpx

random.seed(7)
BASE = os.environ.get("SYMPHYSIO_DEMO_URL", "http://127.0.0.1:8011") + "/api/v1"
# The demo account's credentials. Overridable so the script can point at any
# install; the defaults are invented and are the one value gitleaks is told to
# ignore (see .gitleaks.toml) - they guard a throwaway account full of made-up
# logs, and the screenshots in this repo are built on them.
EMAIL = os.environ.get("SYMPHYSIO_DEMO_EMAIL", "demo@symphysio.example")
PASSPHRASE = os.environ.get("SYMPHYSIO_DEMO_PASSPHRASE", "sunlit-origami-42")
client = httpx.Client(base_url=BASE, timeout=30)

# Register on a fresh install, log in on one that has been seeded already.
if client.post("/auth/register", json={"email": EMAIL, "password": PASSPHRASE}).status_code == 409:
    client.post("/auth/login", json={"email": EMAIL, "password": PASSPHRASE})
if "symphysio_session" not in client.cookies:
    raise SystemExit(f"could not sign in to {BASE}")
csrf = client.cookies.get("symphysio_csrf", "")

ids = {}
for path in ("/catalog/exercises", "/catalog/symptoms", "/catalog/contexts"):
    for row in client.get(path).json():
        ids[row["name"]] = row["id"]

now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
start = now - timedelta(days=23)


def at(day: int, hour: int, minute: int = 0) -> int:
    return int((start + timedelta(days=day, hours=hour, minutes=minute)).timestamp())


def post(path: str, kind: str, name: str, when: int, **extra) -> None:
    body = {f"{kind}_id": ids[name], "occurred_at_utc": when, "tz_offset_min": -240, **extra}
    response = client.post(path, json=body,
                           headers={"X-CSRF-Token": client.cookies.get("symphysio_csrf", "")})
    assert response.status_code in (200, 201), (name, response.text)


routine = ["Pelvic Floor Lifts", "Diaphragm Breathing", "Deep Core Draw-In",
           "Glute Bridge", "Clamshell", "Bird Dog"]

for day in range(24):
    week = day // 7
    # practice: twice a day most days, a little less variety as it settles in
    for slot, hour in ((0, 8), (1, 20)):
        name = routine[(day * 2 + slot) % min(6, 3 + week)]
        post("/logs/exercises", "exercise", name, at(day, hour),
             sets_done=random.choice([3, 3, 5]), reps_done=random.choice([8, 10, 12]),
             effort_rpe=random.choice([3, 4, 5]), pain_during=random.choice([0, 0, 0, 1]))

    # load events: the everyday stuff that stresses a healing pelvic floor
    post("/logs/contexts", "context", "Carrying Baby", at(day, 10, 20), intensity=random.choice([4, 6, 7]))
    if day % 3 == 1:
        post("/logs/contexts", "context", "Heavy Lifting", at(day, 15, 10),
             intensity=random.choice([6, 7, 8]), note="car seat in and out of the car")
    if day % 4 == 2:
        post("/logs/contexts", "context", "Long Standing", at(day, 17), intensity=5)
    if day % 5 == 3:
        post("/logs/contexts", "context", "Cough or Sneeze", at(day, 21, 30), intensity=4)
    if day % 6 == 0:
        post("/logs/contexts", "context", "Straining", at(day, 7, 40), intensity=5)

    # symptoms. "Heaviness / Dragging" mostly follows a Heavy Lifting day, 2-5 h
    # later, and only rarely shows up on a day without one — that difference is
    # real *in this data*, which is what lets the association card call it
    # `worth a look`. The same maths stays silent on the independent diaries in
    # tests/test_insights_null.py, so the demo proves the finding without the
    # card having been rigged to always say yes.
    lifting_today = day % 3 == 1
    chance = ([0.85, 0.8, 0.7, 0.6][min(week, 3)] if lifting_today else 0.15)
    if random.random() < chance:
        lag = random.randint(2, 5)
        hour = 15 if lifting_today else random.choice([9, 12, 19])
        post("/logs/symptoms", "symptom", "Heaviness / Dragging", at(day, hour + lag // 2, 30),
             severity=random.choice([4, 5, 5, 6]) - week // 2, body_region="low pelvis",
             duration_min=random.choice([30, 60, 120]))
    if day % 4 == 1 and week < 3:
        post("/logs/symptoms", "symptom", "Urine Leak", at(day, 11, 15),
             severity=random.choice([3, 4]), duration_min=5, note="sneezed")
    if day % 7 in (2, 5) and week < 2:
        post("/logs/symptoms", "symptom", "Low Back Pain", at(day, 19, 45),
             severity=random.choice([4, 5]), body_region="lower back", duration_min=180)
    if day < 6:
        post("/logs/symptoms", "symptom", "Perineal Pain", at(day, 13),
             severity=random.choice([5, 6]), duration_min=90)

    # what actually helps
    if day % 2 == 0:
        post("/logs/contexts", "context", "Heat Pack", at(day, 21, 15), intensity=3)
    if day % 3 == 0:
        post("/logs/contexts", "context", "Rest", at(day, 14), intensity=4)
    if day % 7 == 4:
        post("/logs/contexts", "context", "Pelvic Floor PT", at(day, 16), intensity=5,
             note="checked the draw-in, told to stop holding my breath")
    if day % 5 == 2:
        post("/logs/contexts", "context", "Belly Support", at(day, 9, 30), intensity=4)

# The appointment layer and the two honest labels, so a fresh demo install has
# something to show for them: a physio review that explains the change in shape,
# a session that was not done, and one severity that was left on the default.
for path, text, when in (
    ("/plan-events", "Physio review — programme changed to 3x/week", at(9, 10, 30)),
    ("/plan-events", "Started the taper after two good weeks", at(2, 18, 0)),
):
    response = client.post(
        path,
        json={"kind": "appointment" if "review" in text else "programme_change",
              "text": text, "occurred_at_utc": when, "tz_offset_min": -240},
        headers={"X-CSRF-Token": client.cookies.get("symphysio_csrf", "")},
    )
    assert response.status_code == 201, (text, response.text)

post("/logs/exercises", "exercise", "Glute Bridge", at(1, 8, 0),
     sets_done=0, reps_done=0)
post("/logs/symptoms", "symptom", "Urine Leak", at(0, 9, 20),
     severity=5, severity_default=True)

# The one-tap bar and a flare that is open *right now*, so a fresh install shows
# both surfaces instead of an empty strip. The bar carries its own numbers — that
# is what makes one tap enough — except Low Back Pain, which deliberately leaves
# the length unset to show the preset's usual duration taking over, flagged as
# assumed. The open flare is Low Back Pain rather than Heaviness / Dragging: the
# latter is the demo's one genuine association, and an extra onset would move it.
BAR = [
    ("symptom", "Heaviness / Dragging", 5, 120),
    ("exercise", "Pelvic Floor Lifts", None, None),
    ("context", "Heat Pack", None, None),
    ("symptom", "Low Back Pain", 6, None),
]
response = client.put(
    "/catalog/quick-add",
    json={
        "items": [
            {
                "event_type": kind,
                "definition_id": ids[name],
                **({"severity": severity} if severity is not None else {}),
                **({"duration_min": minutes} if minutes is not None else {}),
            }
            for kind, name, severity, minutes in BAR
        ]
    },
    headers={"X-CSRF-Token": csrf},
)
assert response.status_code == 200, response.text

post("/logs/symptoms", "symptom", "Low Back Pain",
     int((now - timedelta(minutes=90)).timestamp()),
     severity=6, body_region="lower back", duration_min=240)

for path in ("/catalog/exercises", "/catalog/symptoms", "/catalog/contexts"):
    kind = path.split("/")[-1]
    print(f"{kind}: {len(client.get(path).json())} presets")
print("daily rows:", len(client.get("/analytics/summary", params={"days": 30}).json().get("daily", [])))
print(f"sign in at {BASE.rsplit('/api', 1)[0]} with {EMAIL} / {PASSPHRASE}")
