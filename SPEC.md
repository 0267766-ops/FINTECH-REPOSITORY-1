# VALORA Scope Addendum: Investment Marketplace and Market Discovery

The illustrative portfolio catalog and initial company directory below record the
scope approved by both project partners on 2026-11-17. The market-data dashboard is a
later user-requested expansion. Its code does not establish provider approval,
commercial display rights, or authorization to provide financial services.

## Investment portfolio catalog

- Add Conservative, Moderate, Aggressive, and International illustrative portfolio
  categories.
- Show a plainly labeled classroom risk description, asset allocation, illustrative
  minimum amount in MXN, and illustrative investment horizon for each category.
- Do not invent historical performance or present simulated performance factors as
  historical returns. Display that historical performance is unavailable because
  no market-data provider is connected.
- Provide a detail page for each portfolio with the same assumptions and disclaimers.

## Market discovery dashboard

- Use Twelve Data through a backend-only service when `TWELVE_DATA_API_KEY` is
  configured and `MARKET_DATA_DISPLAY_LICENSE_CONFIRMED=true` is set after written
  display rights are confirmed. Never expose the key in templates, browser requests,
  or source control. Without the key, display-rights gate, or a successful provider
  response, show explicit unavailable states and no substitute values unless the
  separate classroom demo mode below is explicitly enabled.
- The optional `MARKET_DATA_DEMO_MODE=true` classroom mode uses locally defined,
  examples for six indices (SPX, IXIC, DJI, RUT, MXX, MSCI), selected stocks, and
  ETFs. Their price, daily change, volume, market cap, and status are illustrative
  values dated for the current demo session, not actual market data for that date.
  It does not retrieve or reproduce Yahoo Finance data and is not a market feed.
  Place a clear illustrative/non-market-data notice beside values and on detail
  pages. The demo button resets all sample values to their fixed baseline; it does
  not increment prices or run on a timer. Do not generate fundamentals, news, or
  historical series in this mode. This explicit mode takes precedence over Twelve
  Data and must remain off for any view that cannot display its notice.
- Do not fetch quotes automatically when the marketplace page loads. Quote refresh,
  provider search, and individual instrument details are explicit user actions.
- Derive price change and percentage from the provider's latest price and previous
  close. Display provider and returned timestamp, and label data mode only when
  configured. Do not claim real-time availability without provider evidence.
- Generate gainers, losers, most-active lists, and performance bars only from valid
  provider quotes. Search, category selection, sorting, user-scoped watchlists, and
  historical chart ranges must remain functional.
- The current quote response does not supply market capitalization. Do not infer it.
  Do not invent issuer/fund descriptions, fundamentals, company logos, or news.
  Show these as unavailable until connected to verified sources with appropriate
  rights.
- Historical charts use provider-returned time series only. A missing API key,
  unsupported symbol, or provider error must render an honest empty/error state.
- Obtain written confirmation of Twelve Data's commercial display license and any
  exchange redistribution rights before exposing data in a customer-facing service.
  The application must keep its display-rights gate disabled until that confirmation
  is received. API credentials alone are not evidence of those rights. News needs a
  separately approved and licensed source.
- The dashboard is discovery and education, not a buy/sell recommendation. Explain
  generic instrument risks and avoid promises of returns.

## Account features and activity

- Require authentication for the marketplace, details, and favorites.
- Store favorites by the signed-in user and prevent users from viewing or changing
  another user's favorites.
- Keep each user's watchlist and account activity scoped to that user. Watchlist
  changes are not trades or transactions.

## Profile dashboard and navigation

- Keep Overview, My Portfolio, and My Profile as distinct pages; do not render the
  same questionnaire or portfolio view for all three navigation items.
- Preserve the existing questionnaire fields and response logic. After completion,
  My Profile presents the saved answers in a responsive financial dashboard.
- Show the existing monthly-income answer as entered; do not call it net income
  because the questionnaire does not specify net versus gross.
- Allow users to optionally add missing expenses, debt, total assets, age,
  employment status, occupation, income stability, and income sources in a separate
  supplementary form. These optional details do not alter the questionnaire.
- Reuse the questionnaire's monthly-income answer for calculations only when the
  user confirms that it is take-home income. If it is gross or uncertain, let the
  user optionally enter a different take-home amount; do not ask them to re-enter
  the same amount.
- Collect monthly savings, monthly debt payments, liquid savings, monthly expenses,
  total assets, and total liabilities in the optional details form for the requested
  indicators. These optional details do not change the questionnaire.
- Show unavailable values as "Not provided". Calculate monthly savings only when
  provided; calculate the indicators only when all their required values are
  provided. Do not infer missing data.
- Use these exact calculations: Savings Rate = monthly savings / net income × 100;
  Debt-to-Income = monthly debt payments / net income × 100; Expense Ratio =
  monthly expenses / net income × 100; Net Worth = total assets − total liabilities;
  Emergency Fund = liquid savings / monthly expenses (months covered); and
  Disposable Income = net income − expenses − monthly debt payments.
- Visualize income versus expenses, monthly cash flow, income distribution, and
  savings rate using the entered values only. Explain calculations and handle
  expenses above income without depicting a positive savings amount.
- Classify users as Conservative — Capital Protector, Balanced — Strategic Builder,
  or Growth-Oriented — Long-Term Growth Seeker using the saved goal, horizon,
  response to a 10% decline, investment experience, financial capacity, and
  liquidity needs. Risk tolerance and risk capacity are distinct. Age, occupation,
  and income sources provide context but do not independently raise a user's risk
  classification.
- Financial capacity is assessed from existing details: take-home income, expenses,
  monthly debt payments, liquid savings, assets/liabilities, monthly savings, and
  reported income stability. Low-capacity indicators include non-positive
  disposable income, debt payments at least 40% of take-home income, liquid savings
  below one month of expenses, negative net worth, or a reserve shortfall at least
  as large as starting capital. High capacity requires positive cash flow, debt
  payments no more than 20% of take-home income, at least three months of liquid
  savings, non-negative net worth, positive monthly savings, and stable income.
  Incomplete details cannot establish high capacity and do not qualify a user for
  Growth.
- Keep the existing Investments catalog; do not add products or questions.
  Categorize catalog instruments as Recommended for you, Worth exploring, or Not
  suitable for your current profile. Rank using profile risk limits, horizon,
  objective, diversification, and experience. Explain each instrument's risk,
  volatility, liquidity caveat, horizon, estimated allocation, suitability, and
  main risks. Existing indices are benchmarks, not directly purchasable instruments.
- Generate an educational, illustrative model allocation from the user's saved
  starting capital after reserving any identified shortfall against three months
  of expenses. Recalculate MXN amounts when saved capital changes. Use only currently
  recommended items from the existing catalog: the present policy targets VT at
  40% for Balanced and VT 35%, QQQ 25%, AAPL 15% for Growth; Conservative has no
  currently modeled instrument. Unallocated capital remains outside investments.
  Identify missing bond, cash, or money-market categories rather than inventing
  substitutes.
- Clearly state that model allocations are educational and illustrative, not actual
  holdings, trades, or regulated investment advice. Investments involve risk,
  including possible loss of capital; do not promise or guarantee returns.

## Premium subscription concept page

- Establish VALORA as a trustworthy financial-education brand, rather than only
  promoting an app.
- Present the free tier as a proposed freemium strategy containing financial
  education, a basic financial-health assessment, an investment calculator,
  goal-setting tools, and a basic portfolio simulation. Do not imply that tools not
  implemented in the prototype are already available.
- Present conversion to a future paid personalized investment-guidance service as
  a business proposal, not a currently available service. Explain that VALORA helps
  customers consider where to invest, but does not receive or custody their money.
- Present the MXN 129/month Premium plan as the proposed flat subscription only.
  Do not charge an additional 0.75% of assets under management fee. The 0.75% AUM
  assumption was removed from the final Premium presentation.
- The project owner confirmed formal Visa and Mastercard alliances. Do not claim a
  specific transaction-processing role or model network revenue without supporting
  agreement details. Clearly state that neither network is technically integrated
  into the classroom demo.
- Clearly state that VALORA does not currently manage assets, provide a live
  advisor or personalized investment advice, connect a bank or brokerage, accept
  subscription payments, or enroll customers.
- Label the Premium page as a business-model proposal. Any actual asset management,
  advisory service, banking/brokerage integration, or billing requires separate
  operational, legal, regulatory, and partner approval.
- Do not collect payment details, financial documents, or additional sensitive
  personal information on this page.
- Provide a clearly labeled fictional checkout for Premium. It must not charge
  money, connect to a payment provider, collect or store real card details, or
  create a real subscription.
- Reconciliation is deck-first: the implementation and project documents must not
  claim that GitHub changes were merged or partner-approved unless a real pull
  request, merge record, and explicit partner approval are available. The comment
  "the deck says every change was merged by a pull request" is therefore a deck
  evidence requirement, not a confirmation of repository activity.

## Explicit exclusions

- No fallback, randomly generated, or hardcoded market values or news.
- Twelve Data access is optional and is not considered verified until a key has been
  configured and a live response tested. No customer-facing data may be enabled
  until provider and exchange display rights are confirmed.
- Market-capitalization data, fundamentals, and news are not available in the
  current integration and must not be inferred or fabricated.
- No bank, brokerage, or payment network is technically integrated into the
  classroom prototype; the app does not administer funds.
- No real trades, deposits, withdrawals, payments, transfers, or custody of money.
- No real KYC/AML, credit-bureau checks, or personalized financial advice.
- No active Premium subscription, human-advisor service, or subscription payment.
- The proposed MXN 129/month Premium plan is not charged. No management fee or
  percentage-based investment fee is charged.
- The Premium plan has 0% take-up in the base case; 15% belongs only to an
  unvalidated scenario and is not customer evidence.
- Privacy Notice and Terms of Use are draft classroom disclosures and require
  legal review before any real service or real user data.
- All amounts, allocations, minimums, and horizons in the added catalog are
  classroom assumptions. Use fictional user data only.

## Approval record

Both project partners approved the original simulated marketplace scope in the
project conversation on 2026-11-17. That historical approval does not constitute
approval of a live data integration or its commercial display rights. The later
market-discovery expansion remains subject to provider credentials, licensing, and
project-partner review before any public launch.

The project owner later confirmed that the Visa and Mastercard alliances are
formal and authorized to announce. Their specific operational roles are not
established by the provided financial model. Neither partner is integrated into
the classroom prototype, and no partner revenue is included in the model.
