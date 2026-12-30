"""Core data models: Transfer (a decoded on-chain token movement) and Alert
(the enriched, user-facing version of a transfer, which renders its own
subscriber text)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

# Rate classes by USD size (inclusive lower bounds).
RATE_MEGA = "MEGA MOVE"
RATE_LARGE = "LARGE"
RATE_WATCH = "WATCH"
RATE_CLASSES = ((Decimal(10_000_000), RATE_MEGA), (Decimal(1_000_000), RATE_LARGE), (Decimal(100_000), RATE_WATCH))


@dataclass(frozen=True)
class Transfer:
    """A decoded ERC-20 (or fixture) transfer between two addresses."""

    tx_hash: str
    log_index: int
    block: int
    timestamp: int | None  # unix seconds; None when unknown (live scanning without ts)
    token: str            # symbol, e.g. "USDT", "ETH"
    token_address: str    # token contract (zero address for native ETH fixtures)
    from_addr: str        # normalized lowercase
    to_addr: str          # normalized lowercase
    amount: Decimal       # human units (decimals applied)
    value_usd: Decimal | None = None

    def amount_fmt(self) -> str:
        """3,000 / 45,200,000 — comma-grouped integer part (fraction kept ≤2)."""
        q = self.amount.quantize(Decimal("0.01"))
        return f"{q:,.2f}".rstrip("0").rstrip(".")

    def __post_init__(self) -> None:
        # Lowercase only identifiers (addresses/hashes); token symbols keep case.
        for attr in ("tx_hash", "token_address", "from_addr", "to_addr"):
            object.__setattr__(self, attr, str(getattr(self, attr)).lower())


@dataclass(frozen=True)
class Alert:
    """A transfer ready to be delivered: enriched, summarized, rendered.

    Carries the full (name, kind) enrichment tags it was built with and
    derives its own rate class and subscriber text, so every renderer reads
    this one object instead of re-tagging addresses behind its back.
    """

    transfer: Transfer
    from_tag: tuple[str, str] | None  # (name, kind) from enrich.tag_address, else None
    to_tag: tuple[str, str] | None    # (name, kind) from enrich.tag_address, else None
    direction: str            # to_exchange | from_exchange | p2p | internal
    narrative: str            # one-two sentence LLM-style summary (template fallback)
    source: str               # "live" | "fixture"
    rate_class: str = field(init=False)
    summary: str = field(init=False)  # exactly what a subscriber sees

    def __post_init__(self) -> None:
        object.__setattr__(self, "rate_class", rate_class_for(self.transfer.value_usd))
        object.__setattr__(self, "summary", render_alert(self))


def rate_class_for(value_usd: Decimal | None) -> str:
    if not value_usd:
        return RATE_WATCH
    for floor, label in RATE_CLASSES:
        if value_usd >= floor:
            return label
    return RATE_WATCH


def fmt_usd(value: Decimal | None) -> str:
    """$7.20M · $123.4K · $123.45 — compact USD formatting."""
    if value is None:
        return "USD estimate unavailable"
    x = float(value)
    if x >= 1e9:
        return f"${x / 1e9:.2f}B"
    if x >= 1e6:
        return f"${x / 1e6:.2f}M"
    if x >= 1e3:
        return f"${x / 1e3:.1f}K"
    return f"${x:,.2f}"


def short_addr(address: str) -> str:
    """0x28c6c062…bf21d60 — readable truncation of a hex address."""
    return f"{address[:10]}…{address[-8:]}"


def render_alert(alert: Alert) -> str:
    """The exact message a subscriber receives (Telegram-flavored plain text).

    Example:
      🐋 Whale alert · ETH · LARGE ($7.20M)

      3,000 ETH (≈ $7.20M) → Binance
      Likely sell pressure: large inflow to a centralized exchange.

      From 0x8a355f52…1b4f2e (untagged)
      To   0x28c6c062…bf21d60 (Binance · exchange)
      Tx   0x00000000…000001 · block 19,999,991 · ethereum
      2026-08-23 12:00:00 UTC

      Demo fixture — informational only, not trading advice.
    """
    transfer = alert.transfer
    at = (
        datetime.fromtimestamp(transfer.timestamp, tz=timezone.utc)
        if transfer.timestamp
        else datetime.now(timezone.utc)
    )
    from_tag, to_tag = alert.from_tag, alert.to_tag
    target = to_tag[0] if to_tag else "an unknown address"
    lines = [
        f"🐋 Whale alert · {transfer.token} · {alert.rate_class} ({fmt_usd(transfer.value_usd)})",
        "",
        f"{transfer.amount_fmt()} {transfer.token} (≈ {fmt_usd(transfer.value_usd)}) → {target}",
        alert.narrative,
        "",
        f"From {short_addr(transfer.from_addr)} ({from_tag[0] + ' · ' + from_tag[1] if from_tag else 'untagged'})",
        f"To   {short_addr(transfer.to_addr)} ({to_tag[0] + ' · ' + to_tag[1] if to_tag else 'untagged'})",
        f"Tx   {short_addr(transfer.tx_hash)} · block {transfer.block:,} · {transfer.token_address[:10]}…",
        at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "",
    ]
    if alert.source == "fixture":
        lines.append("Demo fixture — informational only, not trading advice.")
    return "\n".join(lines).strip()


def _norm16(hex_address: str) -> str:
    """Padding-only fix: strip leading zeros from a 32-byte topic field."""
    h = hex_address.removeprefix("0x")
    return "0x" + h[-40:].lower()