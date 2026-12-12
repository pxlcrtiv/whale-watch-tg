# Domain Context — whale-watch-tg

## Scope
This repo's domain vocabulary and architectural decisions.

## Glossary

- **Transfer** — one decoded on-chain token movement (tx, block, token, sender, receiver, amount).
- **Alert** — a Transfer enriched with tags and direction, summarized, and rendered as subscriber text.
- **Alert pipeline** — the module that turns Transfers into Alerts and routes each Alert through per-chat
  rate gates to a transport (console or Telegram).

## Architecture Decisions
<!-- ADRs go here when they exist -->

## Hot Spots
<!-- Areas that change frequently — identified by architecture scan -->
