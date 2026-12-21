import json
import time
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.api.context import ScenarioContext
from src.api.explain import DISCLAIMER, build_facts, check_output, explain
from src.api.intake import (MAX_TEXT, amounts_in, assets_in, build_draft, integers_in, period_in, read_description, recurring_amounts_in, retire_age_in,
                            retire_in_years_in, retirement_need_in, rupees, saving_in)
from src.api.llm import LLMError, OllamaClient
from src.api.main import create_app
from src.api.schemas import PlanRequest
from src.data.lifetable import LifeTable
from src.scenarios.bootstrap import BlockBootstrap
from src.scenarios.generators import BootstrapGenerator

TODAY = date(2026, 12, 10)
TEXT = ("I'm 38, we can save about 75k a month. Our daughter's college needs around 20 lakh in 4 years and we want a "
        "25 lakh down payment for a house in 3 years. I'd like to retire at 60. We have 8 lakh in mutual funds and 4 lakh in FDs.")


def draft_json(**over):
    base = dict(age=38, saving_amount=75000, saving_period="month", saving_growth_percent=None, equity_now=800000, debt_now=400000,
                gold_now=None, savings_now=None, retire_age=60, retirement_monthly_need=None,
                goals=[dict(kind="education", label=None, amount=2000000, years_from_now=4, calendar_year=None),
                       dict(kind="home", label=None, amount=2500000, years_from_now=3, calendar_year=None)])
    base.update(over)
    return base


class Stub:
    """Stands in for the local model: returns what it is told to, and records what it was asked."""
    model = "stub"

    def __init__(self, reply="", fail=None):
        self.reply, self.fail, self.calls = reply, fail, []

    def chat(self, system, user, schema=None, examples=None, max_tokens=700):
        self.calls.append((system, user, schema))
        if self.fail:
            raise self.fail
        return self.reply(user) if callable(self.reply) else self.reply

    def available(self):
        return True


# ------------------------------------------------------------------------------------------------ reading the text
def test_amounts_are_read_the_way_people_write_them():
    got = amounts_in("75k a month, 20 lakh, 1.5 crore, ₹60,000, Rs.5,00,000, 2 cr, a lakh, 30L and 1200")
    for want in (75_000, 2_000_000, 15_000_000, 60_000, 500_000, 20_000_000, 100_000, 3_000_000, 1200):
        assert want in got, want


def test_numbers_words_and_devanagari_digits():
    assert {38, 4} <= integers_in("I am 38 and in four years")
    assert 60 in integers_in("retire at sixty") and 25 in integers_in("२५ lakh")
    assert 36 in integers_in("I am thirty six") and 25 in integers_in("twenty-five")
    got = amounts_in("invest fifty thousand rupees a month, and ten lakh for fees")
    assert 50_000 in got and 1_000_000 in got


def test_retirement_age_and_period_are_read_with_patterns():
    assert retire_age_in("I want to retire at 55") == 55 and retire_age_in("retirement at age of 60") == 60
    assert retire_age_in("retire in 20 years") is None and retire_age_in("retire by 2050") is None and retire_age_in("retire at 30") is None
    assert period_in("save 50k per month") == "month" and period_in("5 lakh a year") == "year" and period_in("5 lakh a year, 40k a month") is None


def test_holdings_saving_and_retirement_need_are_read_with_patterns():
    from src.api.intake import assets_in, retirement_need_in, saving_in
    assert assets_in("8 lakh in mutual funds and 4 lakh in FDs, ₹5 lakh in gold, ₹10 lakh PPF") == {"equity": 800_000, "debt": 1_400_000, "gold": 500_000}
    assert assets_in("I've saved 60 lakh, all of it in fixed deposits.") == {"debt": 6_000_000}
    assert assets_in("I invest 5 lakh in equity every year. I owe 2 lakh on a credit card. Keep 5 lakh aside for medical.") == {}
    assert saving_in("Together we can invest 1 lakh per month and have 7 lakh in gold.") == (100_000, "month")
    assert saving_in("I'm 47 with 3 lakh to invest every year.") == (300_000, "year")
    assert saving_in("My salary is 2.4 lakh a month. We can invest 80,000 monthly.") == (80_000, "month")
    assert saving_in("I invest 20k monthly and my wife 15k monthly") is None               # two figures: left to the model
    assert retirement_need_in("20k/month SIP, retire at 60 with 50k per month") == 50_000
    assert retirement_need_in("I want 70k a month after I retire") == 70_000 and retirement_need_in("retire at 60. I invest 30k a month") is None


def test_money_the_text_already_placed_is_not_counted_twice():
    t = "I'm 50 and have saved 60 lakh, all of it in fixed deposits. I can invest 1 lakh a month. 15 lakh renovation in 2 years."
    goals = [dict(kind="home", label=None, amount=1500000, years_from_now=2, calendar_year=None)]
    d = build_draft(t, draft_json(savings_now=6_000_000, equity_now=None, debt_now=None, retire_age=None, goals=goals), TODAY)
    assert d["household"]["initial_wealth"] == {"equity": 0, "debt": 6_000_000, "gold": 0}
    more = build_draft(t + " Plus another 5 lakh in savings.", draft_json(savings_now=500_000, equity_now=None, debt_now=None, retire_age=None, goals=goals), TODAY)
    assert sum(more["household"]["initial_wealth"].values()) == 6_000_000 + 500_000        # a different amount is still counted


def test_the_saving_figure_is_not_confused_by_retirement_spending():
    from src.api.intake import saving_in
    assert saving_in("35 yrs, 20k/month SIP, retire at 60 with 50k per month") == (20_000, "month")


def test_debts_and_money_set_aside_are_not_counted_as_savings():
    from src.api.intake import not_savings_in
    assert not_savings_in("I owe 2 lakh on a credit card. I pay 40k EMI. Keep 5 lakh aside for medical. I invest 30k a month.") == [200_000, 40_000, 500_000]
    t = "I'm 26. I invest 15,000 per month and still owe 2 lakh on a credit card. A 6 lakh trip next year."
    goals = [dict(kind="other", label="Trip", amount=600000, years_from_now=1, calendar_year=None)]
    d = build_draft(t, draft_json(savings_now=200_000, equity_now=None, debt_now=None, retire_age=None, goals=goals), TODAY)
    assert sum(d["household"]["initial_wealth"].values()) == 0 and any("debt" in a for a in d["assumed"])
    assert [g["year"] for g in d["goals"]] == [1]                                  # 'next year' is 1 year ahead


def test_rupee_formatting():
    assert rupees(75_000) == "₹75,000" and rupees(2_000_000) == "₹20 lakh" and rupees(15_000_000) == "₹1.5 crore" and rupees(250_000) == "₹2.5 lakh"


# ------------------------------------------------------------------------------------------------ from the model's reading to a draft
def test_a_good_reading_becomes_a_valid_draft():
    d = build_draft(TEXT, draft_json(), TODAY)
    assert d["household"]["age"] == 38 and d["household"]["surplus"] == 900_000
    assert d["household"]["initial_wealth"] == {"equity": 800_000, "debt": 400_000, "gold": 0}
    by = {g["name"]: g for g in d["goals"]}
    assert by["Child education"]["inflation"] == "education" and by["Child education"]["high_priority"] and by["Child education"]["year"] == 4
    assert by["Home down payment"]["type"] == "FLEXIBLE" and by["Home down payment"]["max_postpone"] == 1
    assert by["Retirement"]["retire_age"] == 60 and by["Retirement"]["year"] == 22
    assert d["valid"] is True
    PlanRequest(household=d["household"], goals=d["goals"])
    assert any("5%" in a for a in d["assumed"]) and any("medical" in a.lower() for a in d["assumed"])


def test_a_number_not_in_the_text_is_dropped_and_reported():
    vague = "I'm 38. We can invest roughly 75k. We hold some mutual funds. 20 lakh college in 4 years, retire at 60."
    d = build_draft(vague, draft_json(saving_amount=90000, equity_now=1_200_000), TODAY)
    assert "surplus" not in d["household"] and d["household"]["initial_wealth"]["equity"] == 0
    assert any("₹90,000" in c for c in d["check"]) and any("₹12 lakh" in c for c in d["check"])
    assert d["valid"] is False


def test_figures_the_text_states_plainly_are_read_from_the_text_not_the_model():
    d = build_draft(TEXT, draft_json(saving_amount=90000, saving_period="year", equity_now=1_200_000, debt_now=None), TODAY)
    assert d["household"]["surplus"] == 900_000                                                   # '75k a month' in the text
    assert d["household"]["initial_wealth"] == {"equity": 800_000, "debt": 400_000, "gold": 0}    # '8 lakh in mutual funds', '4 lakh in FDs'
    assert not any("₹90,000" in c for c in d["check"])


def test_the_text_decides_retirement_age_and_period_over_the_model():
    d = build_draft(TEXT, draft_json(retire_age=None, saving_period="year"), TODAY)
    assert d["household"]["surplus"] == 900_000 and any(g["name"] == "Retirement" and g["retire_age"] == 60 for g in d["goals"])


def test_an_unclear_period_is_assumed_monthly_and_said_so():
    d = build_draft("I'm 38 and can save 75k. Need 20 lakh for college in 4 years.", draft_json(saving_period=None, retire_age=None, equity_now=None, debt_now=None,
                    goals=draft_json()["goals"][:1]), TODAY)
    assert d["household"]["surplus"] == 900_000 and any("per month or per year" in a for a in d["assumed"])


def test_a_goal_without_amount_or_timing_is_not_added_and_is_listed():
    goals = [dict(kind="car", label=None, amount=800000, years_from_now=None, calendar_year=None),
             dict(kind="marriage", label=None, amount=None, years_from_now=10, calendar_year=None)]
    d = build_draft("I'm 38, save 75k a month. A car around 800000 and a wedding in 10 years.", draft_json(goals=goals, retire_age=None), TODAY)
    assert d["goals"] == [] and len([c for c in d["check"] if "was not clear" in c]) == 2


def test_calendar_years_and_repeated_goals():
    t = "I'm 38, save 75k a month. College 20 lakh in 2031 for one child and 15 lakh in 2034 for the other."
    goals = [dict(kind="education", label=None, amount=2000000, years_from_now=None, calendar_year=2031),
             dict(kind="education", label=None, amount=1500000, years_from_now=None, calendar_year=2034)]
    d = build_draft(t, draft_json(goals=goals, retire_age=None), TODAY)
    assert [(g["name"], g["year"]) for g in d["goals"]] == [("Child education", 5), ("Child education 2", 8)]


def test_existing_savings_of_unknown_type_are_split_and_flagged():
    t = "I'm 38, save 75k a month, 10 lakh saved so far. 20 lakh college in 4 years."
    d = build_draft(t, draft_json(equity_now=None, debt_now=None, savings_now=1_000_000, retire_age=None, goals=draft_json()["goals"][:1]), TODAY)
    assert d["household"]["initial_wealth"] == {"equity": 500_000, "debt": 500_000, "gold": 0} and any("half" in a for a in d["assumed"])


def test_things_the_draft_cannot_hold_are_pointed_out_and_retirement_must_fit():
    d = build_draft(TEXT + " We also pay an EMI.", draft_json(), TODAY)
    assert any("emi" in c for c in d["check"])
    far = build_draft("I'm 38, save 75k a month, 20 lakh college in 4 years. Retire at 90.", draft_json(retire_age=90, goals=draft_json()["goals"][:1]), TODAY)
    assert not any(g["type"] == "RETIREMENT" for g in far["goals"]) and any("outside what the planner can model" in c for c in far["check"])


def test_the_description_is_checked_before_the_model_is_asked():
    stub = Stub(json.dumps(draft_json()))
    with pytest.raises(ValueError):
        read_description("too short", stub, TODAY)
    with pytest.raises(ValueError):
        read_description("x" * (MAX_TEXT + 1), stub, TODAY)
    assert stub.calls == []
    out = read_description(TEXT, stub, TODAY)
    assert out["valid"] and out["model"] == "stub" and stub.calls[0][2]["type"] == "object"        # the model was held to a schema
    with pytest.raises(LLMError):
        read_description(TEXT, Stub("not json at all"), TODAY)


# ------------------------------------------------------------------------------------------------ explaining a result
RESULT = {
    "meta": {"leaves": 120},
    "goals": [
        {"goal": "Child education", "type": "FIXED", "priority": 3.0, "p_fully_funded": 1.0},
        {"goal": "Retirement", "type": "RETIREMENT", "priority": 3.0, "p_fully_funded": 0.84},
        {"goal": "Medical emergency", "type": "RANDOM", "priority": 2.5, "p_fully_funded": 0.05, "p_funded_given_needed": 0.97},
    ],
    "first_stage": {"invest_now": 900000.0, "asset_split": {"equity": 0.35, "debt": 0.21, "gold": 0.44}},
    "give_way": [{"goal": "Retirement", "tail_mean_shortfall": 0.29}, {"goal": "Child education", "tail_mean_shortfall": 0.0}],
    "warnings": ["Child education fall beyond the 3-year scenario tree and are valued with a terminal credit rather than simulated.",
                 "Only 12 simulated futures: use more."],
}


def test_facts_come_from_the_result_and_carry_the_complement():
    facts = build_facts(RESULT)
    text = " ".join(facts)
    assert "2 of them are fully funded" in text and "Retirement (priority 3): fully funded in 84% of futures, which is below the 90% line. In the other 16%" in text
    assert "if it happens, it is fully covered in 97%" in text and "₹9 lakh" in text and "35% in equity" in text
    assert "Retirement is the goal the plan lets slip first" in text and "terminal credit" not in text and "Only 12 simulated futures" in text


def test_without_a_model_the_plain_summary_is_served():
    out = explain(RESULT, None)
    assert out["source"] == "template" and out["text"].endswith(DISCLAIMER) and out["model"] is None


def test_wording_from_the_model_is_used_only_if_it_adds_no_numbers_or_advice():
    ok = ("Four goals are looked at across 120 futures. Retirement is funded in 84% of them and falls short in the other 16%. "
          "This year ₹9 lakh goes in: 35% equity, 21% debt and 44% gold. Retirement is the goal that slips first if markets go badly.")
    got = explain(RESULT, Stub(ok))
    assert got["source"] == "model" and got["model"] == "stub" and got["text"].startswith("Four goals") and got["text"].endswith(DISCLAIMER)

    invented = ok.replace("84%", "86%")
    r = explain(RESULT, Stub(invented))
    assert r["source"] == "template" and "86" in r["note"] and "not in the results" in r["note"]

    advice = ok + " You should invest more in equity to be safe."
    assert explain(RESULT, Stub(advice))["source"] == "template"
    assert explain(RESULT, Stub(ok + " It will definitely work out."))["source"] == "template"
    assert explain(RESULT, Stub("Too short."))["source"] == "template"


def test_devanagari_digits_are_checked_like_any_others():
    facts = build_facts(RESULT)
    hindi = "योजना ५ लक्ष्यों और 120 भविष्यों को देखती है और रिटायरमेंट 84% में पूरा होता है। इस साल ₹9 lakh लगते हैं: 35% equity, 21% debt, 44% gold. यह सिर्फ अनुमान है।"
    assert "(5)" in check_output(hindi, facts)                     # '५' is a 5, and 5 is not one of the facts
    assert check_output(hindi.replace("५", "३"), facts) is None   # '३' is a 3, which is


def test_hindi_must_keep_goal_names_exactly():
    facts = build_facts(RESULT)
    names = [g["goal"] for g in RESULT["goals"]]
    keeps = ("योजना 3 लक्ष्यों और 120 भविष्यों को देखती है। Child education 100% में, Retirement 84% में और Medical emergency 97% में पूरा होता है। "
             "इस साल ₹9 lakh लगते हैं: 35% equity, 21% debt, 44% gold. यह सिर्फ अनुमान है।")
    assert check_output(keeps, facts, names) is None
    translated = keeps.replace("Retirement", "वृद्धावस्था")
    assert "changed goal names (Retirement)" in check_output(translated, facts, names)
    hi = explain(RESULT, Stub(translated), "hi")
    assert hi["source"] == "template" and "goal names" in hi["note"]
    assert explain(RESULT, Stub(keeps), "hi")["source"] == "model"


def test_the_corpus_fact_is_not_shown_to_the_model():
    seen = []

    class Spy(Stub):
        def chat(self, system, user, **kw):
            seen.append(user)
            return super().chat(system, user, **kw)

    warning = "Retirement: the corpus this goal aims for is an average. If you retired with exactly that, the money would run out in 23% of lives; about 123% of it gives 90% confidence."
    res = dict(RESULT, warnings=list(RESULT.get("warnings", [])) + [warning])
    assert any("corpus" in f for f in build_facts(res))                               # the fact exists...
    out = explain(res, Spy("Retirement is the goal most at risk. " * 6 + "36 futures."), "en")
    assert seen and "corpus" not in seen[0].lower()                                    # ...but the model is not shown it
    assert any("corpus" in f for f in out["facts"])                                    # and the figures list still carries it


def test_a_model_that_fails_leaves_the_plain_summary_with_a_note():
    out = explain(RESULT, Stub(fail=LLMError("The local model did not answer.")))
    assert out["source"] == "template" and "did not answer" in out["note"]


# ------------------------------------------------------------------------------------------------ the local client
def test_the_client_is_off_without_an_address(monkeypatch):
    monkeypatch.delenv("GOALWISE_OLLAMA_URL", raising=False)
    assert OllamaClient.from_env() is None
    monkeypatch.setenv("GOALWISE_OLLAMA_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("GOALWISE_OLLAMA_MODEL", "llama3.2")
    c = OllamaClient.from_env()
    assert c is not None and c.model == "llama3.2" and c.available() is False
    with pytest.raises(LLMError, match="did not answer"):
        c.chat("s", "u")


def test_reading_and_wording_can_use_different_models(monkeypatch):
    from src.api.llm import DEFAULT_READ_MODEL, DEFAULT_WRITE_MODEL
    monkeypatch.setenv("GOALWISE_OLLAMA_URL", "http://127.0.0.1:1")
    monkeypatch.delenv("GOALWISE_OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("GOALWISE_OLLAMA_EXPLAIN_MODEL", raising=False)
    assert OllamaClient.from_env("read").model == DEFAULT_READ_MODEL and OllamaClient.from_env("write").model == DEFAULT_WRITE_MODEL
    monkeypatch.setenv("GOALWISE_OLLAMA_MODEL", "llama3.2")                       # one model named: it does both jobs
    assert OllamaClient.from_env("read").model == OllamaClient.from_env("write").model == "llama3.2"
    monkeypatch.setenv("GOALWISE_OLLAMA_EXPLAIN_MODEL", "gemma3:4b")
    assert OllamaClient.from_env("read").model == "llama3.2" and OllamaClient.from_env("write").model == "gemma3:4b"


# ------------------------------------------------------------------------------------------------ the API
@pytest.fixture()
def make_app(joint, tmp_path):
    def build(assistant):
        life = LifeTable("total", np.concatenate([np.full(60, 0.002), np.linspace(0.01, 1.0, 51)]), is_placeholder=True)
        factory = lambda: (BootstrapGenerator(BlockBootstrap.from_frame(joint, 12), n_target=4000), dict(generator="test"))
        return create_app(lambda: ScenarioContext(life=life, generator_factory=factory), results_dir=tmp_path, rate_per_minute=0, assistant=assistant)
    return build


def wait(c, jid, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = c.get(f"/api/plans/{jid}").json()
        if r["status"] in ("done", "error"):
            return r
        time.sleep(0.2)
    raise AssertionError("did not finish")


def test_assistant_is_off_unless_configured(make_app):
    with TestClient(make_app(None)) as c:
        assert c.get("/api/defaults").json()["assistant"] == {"enabled": False, "model": None, "explain_model": None}
        r = c.post("/api/ai/intake", json={"text": TEXT})
        assert r.status_code == 503 and "not switched on" in r.json()["detail"]


def test_intake_endpoint(make_app):
    stub = Stub(json.dumps(draft_json()))
    with TestClient(make_app(stub)) as c:
        assert c.get("/api/defaults").json()["assistant"] == {"enabled": True, "model": "stub", "explain_model": "stub"}
        r = c.post("/api/ai/intake", json={"text": TEXT})
        assert r.status_code == 200 and r.json()["household"]["surplus"] == 900_000 and r.json()["valid"] is True
        assert c.post("/api/ai/intake", json={"text": "short"}).status_code == 422
        assert c.post("/api/ai/intake", json={"text": TEXT, "extra": 1}).status_code == 422
    with TestClient(make_app(Stub("garbage"))) as c:
        r = c.post("/api/ai/intake", json={"text": TEXT})
        assert r.status_code == 502 and "could not be read" in r.json()["detail"]
    with TestClient(make_app(Stub(fail=LLMError("The local model did not answer.")))) as c:
        assert c.post("/api/ai/intake", json={"text": TEXT}).status_code == 502


def test_explain_endpoint_uses_the_stored_result(make_app):
    echo = Stub(lambda user: " ".join(line[2:] for line in user.splitlines() if line.startswith("- ")))        # a model that only repeats the facts
    body = {"household": {"age": 40, "surplus": 800_000, "initial_wealth": {"equity": 300_000, "debt": 200_000, "gold": 0}},
            "goals": [{"name": "Education", "type": "FIXED", "year": 3, "target": 1_500_000, "priority": 3, "high_priority": True}],
            "settings": {"branching": [3, 2, 2], "time_limit": 20, "mip_gap": 0.02, "retirement_check": False}}
    with TestClient(make_app(echo)) as c:
        jid = c.post("/api/plans", json=body).json()["id"]
        assert c.post("/api/ai/explain", json={"job_id": "nope"}).status_code == 404
        wait(c, jid)
        r = c.post("/api/ai/explain", json={"job_id": jid})
        assert r.status_code == 200 and r.json()["source"] == "model" and "Education" in r.json()["text"] and r.json()["facts"]
        assert c.post("/api/ai/explain", json={"job_id": jid, "language": "fr"}).status_code == 422
    with TestClient(make_app(None)) as c:                                          # no assistant: the plain summary still works
        jid = c.post("/api/plans", json=body).json()["id"]
        wait(c, jid)
        r = c.post("/api/ai/explain", json={"job_id": jid})
        assert r.status_code == 200 and r.json()["source"] == "template"


# ------------------------------------------------------------------------------------------------ readers fixed after the 20-case fresh test
def test_a_total_and_its_breakdown_are_counted_once():
    assert assets_in("I hold 22 lakh across equity funds and gold (15 lakh equity, 7 lakh gold).") == {"equity": 1_500_000.0, "gold": 700_000.0}
    assert assets_in("2.5 crore in equity funds and debt funds (1.5 cr equity, 1 cr debt).") == {"equity": 15_000_000.0, "debt": 10_000_000.0}
    # a coincidence is not a total: 5 + 5 = 10 but nothing says the first figure sums the others
    assert assets_in("10 lakh in equity, 5 lakh in FD, 5 lakh in gold") == {"equity": 1_000_000.0, "debt": 500_000.0, "gold": 500_000.0}


def test_a_decimal_point_does_not_end_the_sentence():
    assert retirement_need_in("Retire at 60. I need 1.2 lakh a month after retirement.") == 120_000.0
    assert retirement_need_in("I want to retire at 58 and spend 1.5 lakh a month.") == 150_000.0


def test_abbreviations_and_hinglish_amounts():
    assert assets_in("37 yo. 30L in MFs, 1cr in a business I can't sell.") == {"equity": 3_000_000.0}
    assert saving_in("Har mahine 55 hazaar invest kar sakta hoon.") == (55_000.0, "month")
    assert saving_in("Every year I invest 3 lakh.") == (300_000.0, "year")
    assert amounts_in("55 hazaar") == [55_000.0]


def test_a_period_phrase_belongs_to_its_own_clause():
    t = "28 years old, thirty thousand a month into SIP, 1.5 lakh in FDs, want to buy a 50 lakh home in ten years and retire at 55."
    assert saving_in(t) is None                                 # the figure in digits is the FD, not a monthly saving (the words-figure is the model's job)
    assert recurring_amounts_in(t) == []
    assert assets_in(t) == {"debt": 150_000.0}


def test_money_put_into_sips_is_a_saving_not_a_holding():
    assert assets_in("My salary is 90k a month, of which I put 20k into SIPs. I have 3 lakh in mutual funds.") == {"equity": 300_000.0}
    assert assets_in("I put 5 lakh in mutual funds last year.") == {"equity": 500_000.0}              # 'in' is a holding


def test_retire_in_n_years_gives_the_age_and_is_shown():
    assert retire_in_years_in("I am 45 and will retire in 15 years") == 15
    assert retire_in_years_in("I plan to retire in twelve years.") == 12
    assert retire_in_years_in("retire in 50 years") is None and retire_in_years_in("I will retire at 60") is None
    d = build_draft("I'm 45 and will retire in 15 years. I can invest 90000 a month.", dict(age=45, saving_amount=90_000, saving_period="month"), date(2026, 12, 14))
    ret = [g for g in d["goals"] if g["type"] == "RETIREMENT"]
    assert ret and ret[0]["retire_age"] == 60 and any("15 years" in u for u in d["understood"])


def test_two_regular_amounts_are_flagged_for_the_user_not_guessed():
    t = "Age 33. I get a 6 lakh bonus every year that I will invest, plus 30,000 a month. Wedding 28 lakh in 9 years."
    assert recurring_amounts_in(t) == [30_000.0, 600_000.0]
    d = build_draft(t, dict(age=33, saving_amount=30_000, saving_period="month"), date(2026, 12, 14))
    assert any("more than one regular amount" in c for c in d["check"])
    one = build_draft("Age 33. I invest 30,000 a month.", dict(age=33, saving_amount=30_000, saving_period="month"), date(2026, 12, 14))
    assert not any("more than one regular amount" in c for c in one["check"])
