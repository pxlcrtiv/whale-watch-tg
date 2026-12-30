"""The alert pipeline: one build + delivery path shared by demo and live scan."""

from decimal import Decimal

import pytest

from tests.conftest import BINANCE, USDT, WHALE
from whale_watch.fixtures import run_fixture_demo
from whale_watch.model import Transfer
from whale_watch.pipeline import AlertPipeline
from whale_watch.storage import utc_now


def _transfer() -> Transfer:
    return Transfer(
        tx_hash="0xabc",
        log_index=0,
        block=1,
        timestamp=None,
        token="USDT",
        token_address=USDT,
        from_addr=WHALE,
        to_addr=BINANCE,
        amount=Decimal(1000),
    )


def test_alerts_enrich_and_summarize(fixtures):
    alerts = AlertPipeline(source="fixture").alerts(fixtures)

    assert len(alerts) == len(fixtures)
    assert alerts[0].to_tag == ("Binance", "exchange")
    assert alerts[0].direction == "to_exchange"
    assert "sell pressure" in alerts[0].summary
    assert all(alert.source == "fixture" for alert in alerts)


def test_fixture_demo_runs_through_the_pipeline(fixtures):
    demo = run_fixture_demo(fixtures)
    pipeline = AlertPipeline(source="fixture").alerts(fixtures)

    assert [alert.summary for alert in demo] == [alert.summary for alert in pipeline]


def test_publish_routes_only_matching_chats(storage):
    storage.add_subscription(1, WHALE, "USDT")
    storage.add_subscription(2, BINANCE, "USDC")
    sent = []

    report = AlertPipeline(
        storage, transport=lambda chat_id, text: sent.append((chat_id, text))
    ).publish([_transfer()])

    assert [chat_id for chat_id, _ in sent] == [1]
    assert "sell pressure" in sent[0][1]
    assert [result.chat_id for result in report.delivered] == [1]
    assert report.skipped == ()
    assert storage.alert_seen(1, _transfer())
    assert not storage.alert_seen(2, _transfer())


def test_publish_fans_out_to_every_matching_chat_in_order(storage):
    storage.add_subscription(9, WHALE)
    storage.add_subscription(4, BINANCE)
    sent = []

    AlertPipeline(
        storage, transport=lambda chat_id, text: sent.append(chat_id)
    ).publish([_transfer()])

    assert sent == [4, 9]


def test_publish_reports_rate_limited_skips(storage):
    transfer = _transfer()
    storage.add_subscription(1, WHALE)
    storage.record_alert(1, transfer, now=utc_now())  # starts the 5 s minimum gap
    sent = []

    report = AlertPipeline(
        storage, transport=lambda chat_id, text: sent.append(chat_id)
    ).publish([transfer])

    assert sent == []
    assert len(report.skipped) == 1
    assert report.skipped[0].chat_id == 1
    assert "rate-limited" in report.skipped[0].reason


def test_publish_needs_a_transport(storage):
    storage.add_subscription(1, WHALE)

    with pytest.raises(RuntimeError, match="transport"):
        AlertPipeline(storage).publish([_transfer()])


def test_publish_needs_storage():
    with pytest.raises(RuntimeError, match="storage"):
        AlertPipeline(transport=lambda chat_id, text: None).publish([])
