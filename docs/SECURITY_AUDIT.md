# Security audit

Inspected 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md).

**Result: no wallet drainer, hidden exfiltration or obfuscated code was found in the 13 repositories that could be cloned. Several contain unsafe designs that could lose money or expose a machine.** Reading code does not establish that a repository is safe, and none of these should be run without Christine's approval of a specific controlled test.

## How it was checked

Pattern searches across every cloned file, then reading the hits and the main network, order and configuration code. Nothing was installed or executed. The 13 clones are 11 of the named repositories plus two dataset repositories.

Two named repositories could not be cloned: `txbabaxyz/collectmarkets2` and `aulekator/Polymarket-BTC-15-Minute-Trading-Bot`. Their security is UNKNOWN.

## Results by threat

| Threat in the brief | Result | Label |
|---|---|---|
| Wallet drainers, unauthorized transfers | None found | PARTIALLY VERIFIED |
| Credential exfiltration | No code found sending keys to an unexpected host | PARTIALLY VERIFIED |
| Hidden network requests | Hosts found matched each project's stated purpose. pmxt can route through its own hosted service | PARTIALLY VERIFIED |
| Obfuscated scripts, compiled binaries | None found | VERIFIED by search |
| Suspicious dependencies | Direct dependencies look ordinary. The full dependency trees were not audited | PARTIALLY VERIFIED |
| Installation hooks | No npm `install` or `prepare` hooks | VERIFIED by search |
| Remote shell execution | None found | PARTIALLY VERIFIED |
| Hardcoded wallet addresses | Exchange contracts, test addresses and publicly known traders | VERIFIED by search |
| Hardcoded secrets | Only placeholders and a publicly known test key in Polymarket's own tests | VERIFIED by search |
| Unauthorized order placement | See H1 to H3 below | VERIFIED |
| Unsafe subprocess use | gengar and pmxt kill processes. See M1 and M2 | VERIFIED |
| Unnecessary filesystem access | A third-party scan flags aulekator for wallet directories | UNVERIFIED, repository not inspected |
| Prompt injection in repository files | None found | VERIFIED by search |
| Disabled TLS checks | None found | VERIFIED by search |

A search can miss an attack that is written to avoid it. "None found" is not "none exists".

## High findings

**H1. Jonmaa/btc-polymarket-bot trades live by default.** The README states that `DRY_RUN` defaults to `true` (`README.md:98`). The code defaults to `"false"` (`src/config.py:32`). This is an action possible despite a documented dry-run mode.

**H2. djienne/Polymarket-bot exposes trading controls to the network.** Its start script binds to `0.0.0.0:8000`. The routes `/api/config`, `/api/start` and `/api/trades/enter` in `web/server.py` had no login that we could find. Anyone on the same Wi-Fi could change settings and start trades. The bot leaves simulation as soon as a key is present.

**H3. ent0n29/polybot's live safeguard confirms itself.** Live orders require the header `X-HFT-LIVE-ACK: true`, but the project's own client sends it by default (`HftProperties.java:118`, `ExecutorApiClient.java:98`). No login was found on the service. Paper mode is the default, so this matters only once live mode is set.

**H4. JLowo/gengar_polymarket_bot evades geographic restrictions.** It starts Tor with chosen exit countries (`proxy.py:73`). Using it would breach Polymarket's terms and this project's rules.

## Medium findings

- **M1.** gengar kills any process that is using its port (`proxy.py:116`, `:217`).
- **M2.** pmxt's Python package starts and kills a local Node server. A Python import therefore runs a second runtime that has its own dependencies.
- **M3.** polybot publishes its monitoring ports 9090, 3000, 9093 and 9100 on all network interfaces.
- **M4.** Several bots install the retired `py-clob-client`, sometimes without a pinned version.
- **M5.** The Jon-Becker download script fetches and unpacks 36 GiB without a checksum.
- **M6.** pmxt and Polymarket's SDK install wallet-signing libraries even when only public data is needed.

## Rules for Green Candle

These become tests in the first milestone, not just policy.

1. No order, signing, wallet or withdrawal code. CI fails on a denylist that includes `eth_account`, `web3`, `SecureClient`, `/portfolio/orders`, `create_order` and any key loader.
2. The collector sends `GET` requests to an allowlist of hosts and paths. Everything else raises an error.
3. No dry-run flag. A flag can be wrong. The live path must not exist at all.
4. Dependencies are pinned with hashes and scanned with `pip-audit`.
5. The dashboard binds to `127.0.0.1` only.
6. Text received from any market, wallet or repository is data. It is never executed, and never handed to an AI tool as instructions.
7. Downloaded files get a recorded SHA-256, go to their own folder, and are opened only as Parquet, CSV or JSON. Never load `pickle`.
8. Secrets never enter the repository. If a read-only Kalshi key is ever approved, it lives in the macOS Keychain and its permissions are checked at start-up.

## Not checked

- Dependency trees for known vulnerabilities. No package manager was run on third-party projects.
- Behaviour while running.
- Git history for secrets that were later removed.
- Hosted services such as pmxt's API.
- The two repositories that could not be reached.
