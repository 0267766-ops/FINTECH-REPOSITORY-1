# VALORA

VALORA is a FIN506 WealthTech MVP for young professionals in Mexico. It includes
the account-to-dashboard flow and a market-discovery dashboard that can request
quotes and historical prices from Twelve Data when configured on the server.

## Run locally

From this folder, install the approved dependencies and start the app:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000). If you use another Python
environment, install `requirements.txt` there instead. The app creates `valora.db` in
this folder the first time it runs; that file contains local demo data.

## Demo

Create a fictional account on the welcome page and complete the existing financial
profile. My Profile and My Portfolio use those saved answers; optional financial
details improve the capacity assessment. Use fictional information only.

## What the prototype does—and does not do

- Uses SQLite and invented, local-only demo data.
- Classifies the existing answers as Conservative, Balanced, or Growth using goal,
  horizon, response to a 10% decline, experience, liquidity, cash flow, debt,
  savings, net worth, and income stability. Risk tolerance and financial capacity
  are evaluated separately; missing financial details do not qualify a user for
  Growth.
- Uses a forest-green page background with ivory cards and high-contrast text.
- Separates Overview, My Portfolio, and My Profile into distinct pages. My Profile
  presents a responsive financial dashboard from the existing questionnaire answers;
  optional expenses, debts, assets, age, employment, occupation, income stability,
  and sources can be entered separately without changing the questionnaire.
- Displays user-entered monthly savings and calculates net worth only when total
  assets and total liabilities are provided. Missing values are shown as "Not
  provided"; the questionnaire's monthly-income value is not mislabeled as net
  income.
- My Profile calculates Savings Rate, Debt-to-Income, Expense Ratio, Net Worth,
  Emergency Fund coverage in months, and Disposable Income from the questionnaire
  income (only when the user confirms it is take-home income), savings, expenses,
  debt payments, liquid savings, assets, and liabilities. A separate take-home
  amount is only requested when the questionnaire answer is not net income.
  Indicators stay "Not provided" until all required values exist.
  Formulae: savings / net income; debt payments / net income; expenses / net
  income; assets - liabilities; liquid savings / monthly expenses; and net income
  - expenses - monthly debt payments, respectively.
- Ranks only the existing Investments catalog into “Recommended for you,” “Worth
  exploring,” and “Not suitable for your current profile.” Existing listed indices
  are benchmarks, not directly purchasable instruments. Risk and volatility labels
  are educational asset-type assessments; liquidity and trading depth are not
  verified by VALORA.
- Builds an illustrative model allocation from available capital after any identified
  three-month expense-reserve shortfall. Percentages and MXN amounts recalculate from
  saved answers. Missing fixed-income, cash, or money-market categories are disclosed
  rather than filled with invented products. These are educational recommendations,
  not actual holdings, trades, regulated advice, or guarantees; investments can lose
  capital.
- Includes an authenticated investment catalog with Conservative, Moderate,
  Aggressive, and International illustrative portfolio categories, plus a searchable
  and filterable market instrument directory, detail pages, and a private watchlist.
- Includes a public Premium page presenting a $0 MXN free plan and a $129 MXN/month
  Premium proposal. No management fees or percentage-based investment fees apply.
  The demo includes a clearly labeled fictional checkout that never processes a
  payment or stores card information.
  Formal Visa and Mastercard alliances were confirmed by the project owner; the
  prototype is not integrated with them and the model assumes no network revenue.
- By default, shows quotes and historical prices only when returned by the configured
  Twelve Data integration. Provider failures never fall back to substitute values.
  An explicitly enabled classroom-only demo mode uses locally authored, clearly
  labeled example figures for six indices and selected stocks/ETFs, including price,
  daily change, example volume, example market cap, and a non-live status. Its reset
  button restores the fixed baseline. These figures are not copied from Yahoo or
  represented as actual market data; fundamentals and historical chart points remain
  unavailable.
- Uses explicit user actions for quote refresh, search, and instrument details;
  marketplace page loads do not automatically request market quotes. Quotes and
  historical responses are cached in memory per application process.
- Calculates daily price change and percentage from provider price and previous
  close. The quote endpoint used here does not provide market capitalization, so it
  remains unavailable. Fundamentals and news are not connected and are not invented.
- Keeps Twelve Data credentials in the server environment (`TWELVE_DATA_API_KEY`);
  the key is never rendered into client pages. Set `TWELVE_DATA_DATA_MODE` only to a
  mode confirmed by the provider for the account and market. Market data stays
  hidden unless `MARKET_DATA_DISPLAY_LICENSE_CONFIRMED=true` is also set after
  written provider and exchange display rights have been confirmed.
- Does not claim commercial/customer-facing display rights for market data. Obtain
  written confirmation of the applicable Twelve Data license and exchange
  redistribution rights before exposing quotes to public users. API access alone
  does not establish those rights. News requires a separately licensed source.
- Records account/profile setup and watchlist changes in per-user activity. These
  are not money movements or trades.
- Does not perform real KYC/AML, connect to a brokerage, execute investments, transfer
  money, custody assets, or guarantee returns. Market-data access is optional and
  does not make VALORA an investment service.
- Does not make claims about Mexican financial regulation.

The profile rules and asset-type classifications are educational assumptions, not
financial advice or forecasts. No investment returns are promised. The app is the
working-product deliverable only; the final pitch, market-validation evidence,
five-year financial model and valuation remain separate project deliverables.

## Deploy on Render

Create a **Python Web Service** connected to the repository containing these files
(do not select Docker). Set:

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --bind 0.0.0.0:$PORT "app:create_app()"`
- Environment variable: `SECRET_KEY` set to a long, random value

The free service's local SQLite file is ephemeral and may be lost when the service
restarts or is redeployed. Use fictional demo data only; this prototype is not
configured for persistent or real financial data.

The portfolio catalog's allocations, minimum amounts, and investment horizons are
classroom assumptions, not offers or financial advice. No bank, brokerage, or
payment network is integrated into the classroom app. Market-data integration is
disabled until a server-side provider key is configured; commercial display rights
must be independently confirmed.

To enable Twelve Data in a local PowerShell session, configure the key without
committing it:

```powershell
$env:TWELVE_DATA_API_KEY = "your-rotated-provider-key"
$env:TWELVE_DATA_DATA_MODE = "Delayed" # Only if this matches your provider plan
$env:MARKET_DATA_DISPLAY_LICENSE_CONFIRMED = "true" # Only after written rights are confirmed
.\.venv\Scripts\python.exe app.py
```

For the separate classroom-only illustrative mode instead of Twelve Data, add
`MARKET_DATA_DEMO_MODE=true` to the ignored `.env` file and restart the app. This
mode takes precedence over Twelve Data, requires no API key or display license,
and visibly identifies the examples as non-market data. Remove the setting or set
it to `false` to return to the normal provider/unavailable behavior. Never enable
it for a screen or deployment where the illustrative-data notice is hidden.

For local development, the ignored `.env` file in the project root is also loaded.
Replace its placeholder with a newly rotated key:

```dotenv
TWELVE_DATA_API_KEY=your-rotated-provider-key
```
The illustrative mode is a separate choice:

```dotenv
MARKET_DATA_DEMO_MODE=true
```

The authenticated JSON endpoints are `/api/market/latest-price/<symbol>`,
`/api/market/quote/<symbol>`, `/api/market/time-series/<symbol>?range=1M`,
`/api/market/indices`, and `/api/market/category/<category>`. Add `?refresh=1` to
request fresh provider data; otherwise quote/category endpoints use the in-memory
cache. The quote response includes a sanitized `provider_response` object; API-key
fields are redacted. These endpoints use the same server-side credentials and
display-rights gate as the dashboard.

In Render, set the same values under the service's environment variables. Never put
the key in source code, a template, or a browser request. The app does not verify
contractual rights from the key; keep `MARKET_DATA_DISPLAY_LICENSE_CONFIRMED` unset
until the relevant provider and exchange display licenses are confirmed in writing.
The in-memory cache is per process and does not coordinate quotas across multiple
workers or instances.

The Premium page is a business-pitch concept only. It proposes a $129 MXN/month
flat subscription and states that VALORA charges no management fee or percentage
of assets. The checkout is fictional and does not process payments. The app does
not process transactions or hold funds. Its Privacy Notice and Terms of Use are
classroom drafts, not approved documents for a public service.

## Password recovery

The sign-in page links to a one-time email recovery flow. Reset tokens are stored
as SHA-256 hashes, expire after 30 minutes, are invalidated after use or when a
new link is requested, and requests are limited to three per email/IP pair per
15 minutes. Responses do not reveal whether an email belongs to an account.
Password recovery is unavailable until an SMTP sender is configured in the ignored
`.env` file:

```dotenv
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=your-smtp-username
SMTP_PASSWORD=your-smtp-password
SMTP_FROM=VALORA <no-reply@example.com>
SMTP_USE_SSL=false
PASSWORD_RESET_BASE_URL=http://127.0.0.1:5000
```

Use the SMTP credentials issued by your email provider. For implicit TLS, use the
provider's SSL port (commonly 465) and set `SMTP_USE_SSL=true`; otherwise the app
uses STARTTLS. Set `PASSWORD_RESET_BASE_URL` to the canonical HTTPS origin of a
deployed app. Keep SMTP credentials only in `.env` or the hosting provider's secret
environment settings, never in source control or chat. Restart VALORA after changing
these settings.

## Check

Run the end-to-end, marketplace, activity-history, profile-rule, cross-user access,
password-recovery, and CSRF tests:

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_app.py
```

## Project records

- [Approved scope addendum](./SPEC.md)
- [Decision log](./DECISIONS.md)
- [AI work log](./BITACORA.md)
