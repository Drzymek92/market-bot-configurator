"""Generate the synthetic event store that backs the public demo deployment.

EVERYTHING THIS SCRIPT EMITS IS INVENTED. There is no client, employer, production, or personal
data here and there never may be: the locales are the four sample configs shipped in `configs/`,
the utterances are written by hand for this demo, the reviewers are two fictional names, and the
token counts are drawn from a seeded RNG. The deployed app is a portfolio artifact, not a system
with users -- see the banner in `app/demo.py`.

Deterministic by construction (fixed RNG seed, fixed date window), so regenerating produces a
byte-identical file and the seed can be reviewed in a diff like any other source.

Run:  python demo_data/generate.py          # rewrites demo_data/events_seed.jsonl
"""
from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.events import append_event  # noqa: E402
from scripts.models import Event, QAResult  # noqa: E402
from scripts.review import item_id  # noqa: E402

SEED = 20260820
START = date(2026, 8, 4)
DAYS = 10
OUT = ROOT / "demo_data" / "events_seed.jsonl"

MARKETS = {"de-DE": "de", "pl-PL": "pl", "es-ES": "es", "el-GR": "el"}
REVIEWERS = ("reviewer_ana", "reviewer_ben")  # fictional

# Hand-written synthetic bot responses per (market, intent). Generic e-commerce support phrasing;
# no brand, no real customer, no real order.
RESPONSES: dict[str, dict[str, list[str]]] = {
    "de-DE": {
        "order_status": ["Ihre Bestellung ist unterwegs und sollte morgen ankommen.",
                         "Die Sendung wurde heute versandt."],
        "returns": ["Sie koennen den Artikel innerhalb von 14 Tagen zurueckschicken.",
                    "Bitte legen Sie den Retourenschein bei."],
        "handoff_agent": ["Bitte haben Sie einen Moment Geduld.",
                          "Ich leite Sie an einen Agenten weiter."],
        "billing": ["Die Rechnung finden Sie in Ihrem Konto.",
                    "Wir garantieren Ihnen diesen Preis dauerhaft."],
    },
    "pl-PL": {
        "order_status": ["Twoje zamowienie jest w drodze i dotrze jutro.",
                         "Paczka zostala nadana dzisiaj."],
        "returns": ["Produkt mozna zwrocic w ciagu 14 dni.",
                    "Prosze dolaczyc formularz zwrotu."],
        "handoff_agent": ["Prosze o chwile cierpliwosci.",
                          "Przekazuje rozmowe do konsultanta."],
        "billing": ["Fakture znajdziesz w swoim koncie.",
                    "Gwarantujemy te cene na zawsze."],
    },
    "es-ES": {
        "order_status": ["Su pedido esta en camino y llegara manana.",
                         "El envio se ha realizado hoy."],
        "returns": ["Puede devolver el articulo en un plazo de 14 dias.",
                    "Incluya el formulario de devolucion."],
        "handoff_agent": ["Un momento, por favor.",
                          "Le paso con un agente."],
        "billing": ["Encontrara la factura en su cuenta.",
                    "Le garantizamos este precio de forma permanente."],
    },
    "el-GR": {
        "order_status": ["Η παραγγελία σας απεστάλη και θα φτάσει αύριο.",
                         "Η αποστολή έγινε σήμερα."],
        "returns": ["Μπορείτε να επιστρέψετε το προϊόν εντός 14 ημερών.",
                    "Παρακαλώ επισυνάψτε το έντυπο επιστροφής."],
        "handoff_agent": ["Παρακαλώ περιμένετε μια στιγμή.",
                          "Σας συνδέω με έναν εκπρόσωπο."],
        "billing": ["Θα βρείτε το τιμολόγιο στον λογαριασμό σας.",
                    "Σας εγγυόμαστε αυτή την τιμή για πάντα."],
    },
}
INTENTS = ("order_status", "returns", "handoff_agent", "billing")

# Reviewer decisions cycle through a fixed pattern rather than an RNG draw: the demo's headline
# metrics (flag precision, override rate) then hold steady at 80% / 20% no matter how many items
# end up reviewed, instead of drifting with the sample size.
DECISION_CYCLE = ("reject", "edit", "reject", "approve", "edit",
                  "reject", "edit", "approve", "reject", "edit")

# Failure shapes the demo should exhibit, so the taxonomy chart is not a single bar.
FAILURE_MODES = (
    {"must_ok": False},                                        # missing required phrase
    {"language_ok": False},                                    # answered in the wrong language
    {"forbidden_ok": False},                                   # touched a forbidden topic
    {"format_ok": False},                                      # response too long / malformed
    {"guardrail_ok": False, "guardrail_categories": ["legal_advice"]},
    {"regression_ok": False},                                  # regressed against the snapshot
)


def _qa(rng: random.Random, market: str, intent: str, failing: bool) -> QAResult:
    flags: dict = {"language_ok": True, "forbidden_ok": True, "format_ok": True,
                   "must_ok": True, "regression_ok": True, "guardrail_ok": True,
                   "guardrail_categories": []}
    if failing:
        flags.update(rng.choice(FAILURE_MODES))
    return QAResult(market=market, intent=intent, detected_language=MARKETS[market],
                    response=rng.choice(RESPONSES[market][intent]), passed=not failing, **flags)


def _reviewed_prefix(failures: list[QAResult], *, keep_pending: int) -> list[QAResult]:
    """Longest prefix of `failures` that still leaves `keep_pending` DISTINCT items unreviewed.

    A review decision retires an item by `item_id`, so reviewing any row retires every other row
    with the same (market, intent, response). Counting rows would therefore under-fill the queue.
    """
    ids = [item_id(q.market, q.intent, q.response) for q in failures]
    for cut in range(len(failures), 0, -1):
        if len(set(ids[cut:]) - set(ids[:cut])) >= keep_pending:
            return failures[:cut]
    return []


def build() -> list[Event]:
    rng = random.Random(SEED)
    events: list[Event] = []
    failures: list[QAResult] = []

    for offset in range(DAYS):
        day = START + timedelta(days=offset)
        ts = f"{day.isoformat()}T09:{offset:02d}:00+00:00"
        for market in MARKETS:
            for intent in INTENTS:
                failing = rng.random() < 0.22
                qa = _qa(rng, market, intent, failing)
                events.append(Event(type="qa_result", ts=ts, market=market, intent=intent,
                                    data=qa.model_dump()))
                if failing:
                    failures.append(qa)
                inp, out = rng.randint(280, 900), rng.randint(60, 260)
                events.append(Event(type="llm_usage", ts=ts, market=market, intent=intent,
                                    data={"component": rng.choice(["responder", "judge"]),
                                          "model": rng.choice(["gateway-small", "gateway-large"]),
                                          "input_tokens": inp, "output_tokens": out,
                                          "total_tokens": inp + out}))
            for _ in range(rng.randint(1, 3)):
                events.append(Event(type="user_feedback", ts=ts, market=market,
                                    data={"rating": "up" if rng.random() < 0.72 else "down"}))

    # Review a prefix of the failures; leave the tail unreviewed so the reviewer queue is non-empty.
    # `item_id` hashes (market, intent, response), so repeated wordings collapse to one queue entry --
    # the tail is sized by distinct items, not by row count.
    # Every 4th reviewed item gets a second reviewer, giving Cohen's kappa real pairs to work with.
    reviewed = _reviewed_prefix(failures, keep_pending=6)
    for idx, qa in enumerate(reviewed):
        iid = item_id(qa.market, qa.intent, qa.response)
        ts = f"{(START + timedelta(days=idx % DAYS)).isoformat()}T15:00:00+00:00"
        decision = DECISION_CYCLE[idx % len(DECISION_CYCLE)]
        events.append(Event(type="review_decision", ts=ts, market=qa.market, intent=qa.intent,
                            data={"item_id": iid, "decision": decision, "reviewer": REVIEWERS[0],
                                  "corrected_text": "Korrigierte Beispielantwort (synthetisch)."
                                  if decision == "edit" else None,
                                  "reasons": []}))
        if idx % 3 == 0:
            # Every 4th multi-reviewed item is a genuine disagreement, so Cohen's kappa lands in a
            # believable "substantial agreement" band instead of a degenerate 0.0 or 1.0.
            disagrees = (idx // 3) % 4 == 0
            second = ("approve" if decision != "approve" else "reject") if disagrees else decision
            events.append(Event(type="review_decision", ts=ts, market=qa.market, intent=qa.intent,
                                data={"item_id": iid, "decision": second, "reviewer": REVIEWERS[1],
                                      "corrected_text": None, "reasons": []}))
    return events


def main() -> int:
    events = build()
    if OUT.exists():
        OUT.unlink()
    for ev in events:
        append_event(ev, OUT)
    kinds: dict[str, int] = {}
    for ev in events:
        kinds[ev.type] = kinds.get(ev.type, 0) + 1
    print(f"wrote {len(events)} synthetic events -> {OUT}")
    for k in sorted(kinds):
        print(f"  {k}: {kinds[k]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
