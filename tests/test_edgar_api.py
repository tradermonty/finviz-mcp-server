"""Live EDGAR API smoke tests (opt-in via the e2e marker / --run-e2e)."""

import os

import pytest

pytestmark = pytest.mark.e2e


@pytest.fixture
def edgar_client():
    user_agent = os.getenv("EDGAR_USER_AGENT")
    if not user_agent:
        pytest.skip("EDGAR_USER_AGENT is not set; skipping live EDGAR test.")
    from src.finviz_client.edgar_client import EdgarAPIClient

    return EdgarAPIClient(user_agent=user_agent)


def test_edgar_company_facts_live(edgar_client):
    facts = edgar_client.client.get_company_facts("0000320193")
    assert facts.get("entityName")
    assert facts.get("cik")


def test_edgar_company_filings_live(edgar_client):
    filings = edgar_client.get_company_filings(
        ticker="AAPL", form_types=["10-K", "10-Q"], max_count=5
    )
    assert isinstance(filings, list)


def test_edgar_company_concept_live(edgar_client):
    concept_data = edgar_client.get_company_concept(
        ticker="AAPL", concept="Assets", taxonomy="us-gaap"
    )
    assert isinstance(concept_data, dict)
    assert "error" not in concept_data or "units" in concept_data
