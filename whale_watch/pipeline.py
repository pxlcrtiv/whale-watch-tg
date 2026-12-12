"""The subscriber alert pipeline: transfers -> enriched Alerts -> chat delivery.

Both delivery paths run this module. `whale-watch demo` builds Alerts from the
bundled fixtures; `whale-watch watch` builds them from freshly scanned
transfers and publishes them. Enrichment, summarization, per-chat routing,
rate gates and the delivered-alert ledger therefore live in exactly one place.

The transport is a callable seam: the console prints, Telegram sends, tests
record. Adding a transport never touches routing.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from .enrich import classify_direction, load_known_addresses, tag_address
from .model import Alert, Transfer
from .storage import Storage
from .summarizer import Summarizer

Transport = Callable[[int, str], None]


@dataclass(frozen=True)
class DeliveryResult:
    """One chat's outcome for one alert."""

    chat_id: int
    delivered: bool
    reason: str = "ok"


@dataclass(frozen=True)
class DeliveryReport:
    """Per-chat outcomes for one publish() call."""

    results: tuple[DeliveryResult, ...] = ()

    @property
    def delivered(self) -> tuple[DeliveryResult, ...]:
        return tuple(r for r in self.results if r.delivered)

    @property
    def skipped(self) -> tuple[DeliveryResult, ...]:
        return tuple(r for r in self.results if not r.delivered)


class AlertPipeline:
    def __init__(
        self,
        storage: Storage | None = None,
        *,
        summarizer: Summarizer | None = None,
        transport: Transport | None = None,
        source: str = "live",
        known: dict[str, dict] | None = None,
    ) -> None:
        self.storage = storage
        self.summarizer = summarizer or Summarizer()
        self.transport = transport
        self.source = source
        self.known = known if known is not None else load_known_addresses()

    # ------------------------------------------------------------------ building
    def alerts(self, transfers: Iterable[Transfer]) -> list[Alert]:
        """Enrich, classify, summarize and render each transfer."""
        alerts: list[Alert] = []
        for transfer in transfers:
            from_tag = tag_address(transfer.from_addr, self.known)
            to_tag = tag_address(transfer.to_addr, self.known)
            alerts.append(
                self.summarizer.build_alert(
                    transfer,
                    from_tag,
                    to_tag,
                    classify_direction(from_tag, to_tag),
                    source=self.source,
                )
            )
        return alerts

    # ------------------------------------------------------------------ delivery
    def publish(self, transfers: Iterable[Transfer]) -> DeliveryReport:
        """Build alerts, route each to subscribed chats, gate and record delivery."""
        if self.storage is None:
            raise RuntimeError("AlertPipeline.publish() needs storage")
        if self.transport is None:
            raise RuntimeError("AlertPipeline.publish() needs a transport")
        alerts = self.alerts(transfers)
        plan = self.storage.watch_plan()
        results: list[DeliveryResult] = []
        for alert in alerts:
            for chat_id in sorted(plan.chats_for(alert.transfer)):
                allowed, reason = self.storage.alert_allowed(chat_id)
                if allowed:
                    self.transport(chat_id, alert.summary)
                    self.storage.record_alert(chat_id, alert.transfer)
                results.append(DeliveryResult(chat_id, allowed, reason))
        return DeliveryReport(tuple(results))
