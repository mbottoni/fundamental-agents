"""DCF scenarios: a user's own assumptions, with every check still applied."""

import pytest

from app.agents import rating, scenario
from app.agents.valuation_agent import ValuationAgent
from tests.test_rating import M, statements
from tests.test_ratings_api import TODAY, filings, valued  # noqa: F401 - a fixture


def run(found=None, **chosen):
    return scenario.run(found or valued(), TODAY, chosen)


class TestValue:
    def test_the_usual_assumptions_give_the_usual_value(self):
        found = run()
        assert found.value == rating.estimate_value(valued(), TODAY).central
        assert found.reason is None
        assert found.defaults["discount_rate"] == 0.09
        assert found.defaults["terminal_growth"] == 0.025
        assert run(**found.defaults).value == found.value

    @pytest.mark.parametrize(
        "name, lower_is_worth_more",
        [
            ("discount_rate", True),
            ("growth", False),
            ("terminal_growth", False),
            ("margin", False),
        ],
    )
    def test_each_assumption_moves_the_value_the_right_way(self, name, lower_is_worth_more):
        usual = run().defaults[name]
        low, high = run(**{name: usual - 0.01}).value, run(**{name: usual + 0.01}).value
        assert (low > high) is lower_is_worth_more

    def test_the_margin_is_a_share_of_the_newest_revenue(self):
        agent = ValuationAgent(discount_rate=0.09, margin=0.2)
        assert agent.run(rating.dcf_input(valued()))["base_fcff"] == 1000 * M * 0.2

    def test_the_usual_ones_do_not_change_with_the_chosen_ones(self):
        chosen = {"discount_rate": 0.12, "growth": 0.01, "terminal_growth": 0.01, "margin": 0.2}
        assert run(**chosen).defaults == run().defaults


class TestLimits:
    @pytest.mark.parametrize("name", list(scenario.LIMITS))
    def test_each_end_is_allowed_and_just_past_it_is_refused(self, name):
        label, low, high = scenario.LIMITS[name]
        # Far enough apart that only the limit being tested can refuse it.
        other = {} if name == "discount_rate" else {"discount_rate": 0.15}
        if name == "discount_rate":
            other = {"terminal_growth": 0.01}
        for value in (low, high):
            assert run(**{**other, name: value}).reason is None
        for value in (low - 0.0001, high + 0.0001, float("nan"), float("inf"), float("-inf")):
            found = run(**{**other, name: value})
            assert found.value is None and found.reason.startswith(label)
            assert found.defaults == run().defaults

    def test_every_problem_is_named(self):
        found = run(growth=5.0, margin=-1.0)
        assert "Growth must be between -15% and 25%." in found.reason
        assert "cash flow margin must be between 0.1% and 100%." in found.reason

    def test_the_rates_must_be_three_percent_apart(self):
        found = run(discount_rate=0.06, terminal_growth=0.0301)
        assert found.value is None and "at least 3%" in found.reason
        # Also against the usual one, when only one of the two is chosen.
        assert "at least 3%" in run(discount_rate=0.06, terminal_growth=0.035).reason

    def test_exactly_three_percent_apart_is_allowed_despite_rounding(self):
        for long_term in range(300, 401):
            rates = {
                "discount_rate": (long_term + 300) / 10000,
                "terminal_growth": long_term / 10000,
            }
            assert run(**rates).reason is None, rates


class TestCompany:
    @pytest.mark.parametrize(
        "found, defaults",
        [
            (valued(freeCashFlow=-100 * M), False),  # whatever the margin chosen
            (valued(totalDebt=None), False),
            (statements(), False),  # one year of cash flow
            (valued(end="2014-12-31"), False),
        ],
    )
    def test_a_company_the_dcf_does_not_suit_has_no_scenario(self, found, defaults):
        result = run(found, margin=0.5)
        assert result.value is None and result.reason
        assert (result.defaults is not None) is defaults

    def test_no_statements(self):
        assert scenario.run(None, TODAY, {}).reason == rating.NO_STATEMENTS

    def test_debt_above_the_value_still_leaves_other_assumptions_to_try(self):
        found = valued(totalDebt=3000 * M)
        usual = run(found)
        assert usual.value is None and "net debt" in usual.reason
        assert usual.defaults is not None
        assert run(found, margin=0.5).value > 0

    def test_a_value_that_rounds_to_zero_has_a_reason_instead(self, monkeypatch):
        real = ValuationAgent.run

        def tiny(self, raw_data):
            result = real(self, raw_data)
            return {**result, "dcf_intrinsic_value_per_share": 0.0} if self.margin else result

        monkeypatch.setattr(ValuationAgent, "run", tiny)
        found = run(margin=0.01)
        assert (found.value, found.reason) == (None, scenario.ALMOST_NOTHING)
        assert found.defaults is not None


class TestEndpoint:
    def get(self, client, headers, query="", ticker="AAPL"):
        return client.get(f"/api/v1/ratings/{ticker}/scenario{query}", headers=headers)

    def test_it_uses_what_is_chosen(self, client, auth_headers):
        usual = self.get(client, auth_headers).json()
        chosen = self.get(client, auth_headers, "?growth=0.2&margin=0.2").json()
        assert chosen["value"] > usual["value"]
        assert chosen["defaults"] == usual["defaults"]

    @pytest.mark.parametrize(
        "query",
        [
            "?growth=9",
            "?margin=nan",
            "?discount_rate=inf",
            "?growth=1e999",
            "?discount_rate=0.06&terminal_growth=0.04",
        ],
    )
    def test_a_refused_scenario_is_an_answer_with_a_reason(self, client, auth_headers, query):
        response = self.get(client, auth_headers, query)
        assert response.status_code == 200
        assert response.json()["value"] is None and response.json()["reason"]

    def test_what_is_not_a_number_is_an_error(self, client, auth_headers):
        assert self.get(client, auth_headers, "?growth=fast").status_code == 422

    def test_an_unknown_company_has_a_reason(self, client, auth_headers):
        body = self.get(client, auth_headers, ticker="NOPE").json()
        assert (body["reason"], body["defaults"]) == (rating.NO_STATEMENTS, None)
