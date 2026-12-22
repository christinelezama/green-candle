# Data permissions

As of 2026-12-22. Labels are defined in [PROJECT_STATE.md](PROJECT_STATE.md). This is a reading of published terms, not legal advice.

**No real market data may be collected, stored or modelled today.** The register in `config/permissions.toml` says so, and the code reads it before every connection and every import. Anything unlisted is refused.

Three things are easy to confuse:

- **Reachable** is not **permitted**. A public address can still have terms.
- A **code licence** is not a **data licence**. MIT on a repository says nothing about the files it downloaded.
- A **publisher's licence** covers only the rights the publisher has. It may not settle what the exchange allows.

## Register

| Source | Collect | Store | Model | Why |
|---|---|---|---|---|
| Polymarket US API | Blocked | Blocked | Blocked | Terms sections 5 and 7(i), below |
| Polymarket US daily reports | Unknown | Unknown | Blocked | Published for download, with no terms on the page. Section 7(i) covers "any data" |
| Kalshi API | Blocked | Blocked | Blocked | [API_AUDIT.md](API_AUDIT.md), unchanged |
| Binance Vision files | Unknown | Unknown | Unknown | Terms look compatible. Needs your approval of a specific download |
| Polymarket International | Not listed, so refused | | | Terms ambiguous for an individual |
| Synthetic fixtures | Granted | Granted | Granted | Our own invention |

## Polymarket US

Source: the [Terms of Service](https://polymarket.us/tos), effective 2026-10-22, read from a copy stored on 2026-10-21. PARTIALLY VERIFIED. The live page still embeds a Google document, which could not be opened directly on 2026-12-22. A newer version may exist.

| Section | What it says | Effect on us |
|---|---|---|
| 1 | Using the site or APIs counts as accepting the terms. No account is needed for that | They bind keyless use too |
| 5 | Market data is "for personal, non-commercial use in connection with your trading activities" | Paper research without trading is not clearly covered |
| 5 | "Redistribution, resale, scraping, bulk downloads, and commercialization of derived works are prohibited" without a licence | An always-on collector looks like a bulk download |
| 7(c) | No bots or automation "except through authorized APIs" | Polling the documented API is an allowed **method** |
| 7(i) | Do not use the app "or any data, analytics or documentation to train, fine tune or otherwise improve" an AI or ML model, tool, agent or platform | Blocks fitting models as QUANT was designed |
| 19 | Copy content only where expressly permitted in writing | No stated right to a database |

The [participant agreement](https://polymarketexchange.com/files/legal/latest/participant-agreement), version 1.4 of 2026-08-06, says in clause 22 that data available through the system is proprietary, may be used "solely as permitted" by the agreement, the rules and the law, and may not be redistributed without permission. It binds account holders. VERIFIED, read 2026-12-22.

Pointing the other way, the Polymarket Institute says its exchange data is "accessible to students, researchers, and learners" and lists the US public API and both daily reports ([Institute](https://institute.polymarket.com/data), read 2026-12-22). It states no licence. It is a good reason to ask, and not a permission.

### Where the line probably falls

| Activity | Reading | Label |
|---|---|---|
| A few API calls to learn field names, with nothing kept | Uses the API as documented. Low risk | ASSUMPTION |
| Polling all day into a database | Likely a bulk download | ASSUMPTION |
| Comparing price with outcome in a table (calibration) | A statistic, arguably not "training a model" | UNKNOWN |
| Fitting a logistic regression to their prices | Arguably machine learning | UNKNOWN |
| Fitting a model on other price data, then comparing it with their price | The model learns nothing from their data, though the comparison still uses it | UNKNOWN |
| Sharing files or publishing a dataset | Prohibited | PARTIALLY VERIFIED |
| Giving their data to an AI assistant | Not training in itself, but it depends on that provider's own terms | UNKNOWN |

### Draft question, not sent

To `data@polymarket.us`, which the exchange lists on its [regulatory page](https://polymarketexchange.com/regulatory.html), with a copy to `support@polymarket.us`:

> Subject: Permission for personal research with public market data
>
> Hello. I am an individual in the United States doing personal, non-commercial research on your BTC, ETH, SOL and XRP Up/Down markets. I am not placing orders at this stage, and I would not share or sell any data.
>
> Your Terms of Service (sections 5 and 7(i)) restrict bulk downloads and the training of AI or machine-learning models. Could you please confirm in writing whether I may:
>
> 1. Poll the public gateway API, at no more than 4 requests per second, and keep the responses in a private database?
> 2. Download the Time and Sales and Daily Market reports, and keep them?
> 3. Calculate statistics from that data, such as how often contracts priced at 60¢ settle Yes?
> 4. Fit simple statistical models, such as a logistic regression, to that data for my own use?
> 5. Use the same data and results later for my own trading on Polymarket US?
>
> If any of these needs a licence or an account, please tell me which, and what it costs. Thank you.

## External crypto prices

This is the most promising way to build features without training on exchange data.

| Source | Terms | Fit | Label |
|---|---|---|---|
| [Binance Vision](https://data.binance.vision/Binance_Vision-Terms_of_Use.pdf), 1-second candles and trades with checksums | CC BY-NC-SA 4.0, **plus** a permission to use the data and derived models to trade your own account with your own money. No trading for others, no selling signals | **Best candidate.** The terms do not mention US persons: UNKNOWN. An AI provider that processes the files may not keep or train on them | PARTIALLY VERIFIED |
| [Kraken](https://support.kraken.com/articles/360047124832-downloadable-historical-ohlcvt-open-high-low-close-volume-trades-data), candles from 1 minute | None stated on the page | 1 minute is coarse for a 5-minute contract | UNKNOWN |
| Coinbase | Page could not be read | | BLOCKED |
| Coin Metrics community data | Its documentation has moved to another company's site. Not read | | UNKNOWN |
| CF Benchmarks, the settlement index | Licensed product | Needed for exact settlement values, not for features | UNKNOWN |

Changed since the first design: Binance Vision was then treated as unusable for any later trading. Its current terms allow personal trading.

A model trained only on these files can state a fair price from the coin's own movement. Testing whether it beats the market still needs the market's price, and so still needs permission.

## Datasets from the first audit

All five hold **Polymarket International** or Kalshi data. None covers Polymarket US, so none can show that a strategy works there.

| Dataset | Licence given | Original source | Dates | Order book | Settlement rules inside | Imported? |
|---|---|---|---|---|---|---|
| Marketlens samples | CC BY 4.0 | Own live recording of Polymarket International | 2026-06-15, 2026-12-12 | Yes, every event | Two different rules, one per day | No |
| PolyOrderbooks | CC BY 4.0 | Own recording. [Its page](https://polyorderbooks.com/datasets) does not name the exchange or dates | UNKNOWN | Yes, 1-second | UNKNOWN | No |
| PMData | CC BY 4.0 | Own recording plus chain data | 2026-08-08 to 08-21 | Yes | Rule changed on 08-14, mid-sample | No, 5.6 GB |
| Jon-Becker | MIT for code. **None for data** | Kalshi API and chain logs | To 2025-11-25 | No | Many | No, 36 GiB |
| SII-WANGZJ | MIT on the dataset page | Public Polygon chain logs and the market API | 2022-11-21 to 2026-12-12 | No | Many | No, 311 GB |

Labels are as in [DATA_INVENTORY.md](DATA_INVENTORY.md), with SII and PolyOrderbooks checked again today. The Zenodo record could not be opened.

**Decision: import none for now.** The publishers' licences are clear for three of them, but Polymarket International's [terms](https://polymarket.com/tos) bar scraping, and no publisher states that it had permission to record. Your rule is to import only what is established as permitted. If you accept the publisher's licence as enough, the Marketlens samples are the right first import: 184 MB, already inspected, and good for testing the pipeline on real books.

## How a permission is granted

1. The answer is saved in `docs/`, with its date.
2. `config/permissions.toml` is changed to `granted`, naming who, when and the evidence. The loader refuses a grant without all three.
3. The test `test_no_real_source_may_be_collected_stored_or_modelled` is changed in the same pull request. It fails on purpose until then.
