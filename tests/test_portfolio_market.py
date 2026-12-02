from datetime import date

from app.portfolio_market import market_blocked


def test_market_calendar_uses_only_public_information_at_decision_time():
    league = "Runes of Aldur"
    assert not market_blocked(league, date(2026, 6, 18))  # publication time within day unknown
    assert market_blocked(league, date(2026, 6, 19))
    assert market_blocked(league, date(2026, 9, 4))  # launch was already announced on Aug 27
    assert not market_blocked(league, date(2026, 9, 11))
    assert market_blocked(league, date(2026, 12, 4))
