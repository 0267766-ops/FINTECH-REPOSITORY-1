# VALORA AI Work Log

One entry per work session. Record what the AI did, what the project partners
decided, and any reviewer flags. Keep credentials and real personal or financial
information out of this file.

## 2026-11-16 - VALORA MVP implementation

- **Goal:** Build the classroom prototype's core flow in line with the VALORA scope.
- **AI did:** Implemented account creation and sign-in, a financial profile form,
  explainable investor-profile and category-level portfolio logic, and a dashboard
  with invented activity and performance data.
- **We decided:** Continue with the limited four-step MVP and use fictional demo
  information; the application does not connect to real financial services.
- **Reviewer flags:** Four automated tests passed for the core flow, profile-rule
  boundaries, cross-user portfolio access, and login/logout with CSRF protection.

## 2026-11-17 - Render deployment setup

- **Goal:** Make the classroom demo accessible through a shareable URL.
- **AI did:** Added Gunicorn, configured the Flask factory for Render's port and
  secret-key environment variable, and documented the Render build and start
  commands.
- **We decided:** The project owner confirmed that both partners approved the
  Gunicorn dependency and its documentation.
- **Reviewer flags:** The Render service reached Live at
  <https://fintech-repository-1-1.onrender.com>. Its local SQLite storage is
  ephemeral; use fictional demo data only.

## 2026-11-17 - Text encoding and color contrast

- **Goal:** Correct garbled punctuation visible in the interface and reverse the
  page's light/dark contrast as requested.
- **AI did:** Replaced malformed text punctuation with plain-text separators and
  updated the styles to use a forest-green page background with ivory cards.
- **We decided:** Keep the requested green background and maintain high contrast on
  cards, forms, and controls.
- **Reviewer flags:** Five automated tests passed, including a homepage encoding
  and color-style check. The updated local files still need to be committed to the
  deployment repository before Render can serve these visual changes.

## Outstanding review item

- **Goal:** Confirm that all publicly accessible repository content uses fictional
  data only.
- **AI did:** Noted that the public deployment repository contains `valora.db`.
- **We decided:** Confirmation of the database contents and any required cleanup
  remains with the project partners/repository owner.
- **Reviewer flags:** Do not assume the database is safe based only on the app's
  demo-data labels. If it contains real personal information, restrict access and
  remove the file from repository history following the team's process.

## 2026-11-17 - Activity page error fix

- **Goal:** Fix the authenticated Activity page that failed while rendering.
- **AI did:** Passed the existing MXN formatting function into the Activity
  template and added a regression test for rendered simulated entries and
  per-user activity isolation.
- **We decided:** Keep Activity limited to the current simulated history; no real
  money movements or expanded marketplace features were added.
- **Reviewer flags:** The regression test reproduced the missing `format_mxn`
  template variable before the fix. Final test results are recorded after running
  the suite.

## 2026-11-17 - Approved simulated investment marketplace

- **Goal:** Add the requested portfolio catalog and company marketplace while
  staying within a safe classroom simulation.
- **AI did:** Added four illustrative portfolio categories, company search and
  sector filters, detail pages, user-specific favorites, and account/profile/favorite
  events in each user's simulated activity. Current prices, daily changes, market
  capitalization, and historical returns are explicitly unavailable; no external
  market API or financial transaction was added.
- **We decided:** Both partners approved the simulated-only scope. The exclusions
  and assumptions are recorded in `SPEC.md`.
- **Reviewer flags:** Automated coverage added for authentication, filtering,
  detail pages, favorite privacy, CSRF, and activity history. All 10 automated
  tests passed, including the existing core-flow and cross-user privacy tests.

## 2026-11-17 - Premium value-proposition page

- **Goal:** Present VALORA as a trustworthy financial-education brand with a
  freemium path to a future investment-management service.
- **AI did:** Updated the Premium proposal page to describe the proposed free tier
  (education, basic health assessment, calculator, goal setting, and portfolio
  simulation) and future paid service. Added proposed pricing of MXN 129/month plus
  0.75% annual AUM, with the MXN 50,000 AUM example clearly labeled illustrative.
- **We decided:** The informational page is not an active service. The current app
  does not manage assets, provide an advisor, connect to a bank, or accept payments.
- **Reviewer flags:** Automated test checks the freemium benefits, pricing math, and
  disclosures. The public deployment returned 404 for `/premium` before these local
  changes; push the updated files and wait for Render before claiming the public
  page is available. The final pricing assumption should be confirmed by both
  partners before use as a final forecast.

## 2026-11-17 - Premium pricing and alliance update

- **Goal:** Update the Premium proposal after the project changed its pricing model.
- **AI did:** Removed the proposed 0.75% AUM fee and its example from the page,
  tests, and project documents. Kept the proposed MXN 129/month subscription and
  disclosed the Visa and Mastercard alliances.
- **We decided:** The project owner confirmed the alliances are formal and
  authorized to announce. The business model assigns transaction processing to
  the partners and personalized investment guidance to VALORA for MXN 129/month;
  VALORA does not receive or custody funds. These services are not active in the
  classroom prototype.
- **Reviewer flags:** Run the automated suite and deploy the updated files before
  claiming the public page reflects this change.

## 2026-11-17 - Financial profile dashboard and distinct account sections

- **Goal:** Separate Overview, My Portfolio, and My Profile, and show questionnaire
  results as a financial dashboard without changing the existing questionnaire.
- **AI did:** Added an optional supplementary details form for missing financial
  values, KPI cards, responsive cash-flow visualizations, and calculations for
  savings rate, debt-to-income, expense ratio, net worth, emergency-fund coverage,
  and disposable income. My Portfolio now shows simulated profile-linked stock
  examples and a government-bond category from the Investments catalog.
- **We decided:** Unknown values remain "Not provided"; missing expenses, assets, or
  debt are never inferred. Portfolio examples are educational and not recommendations
  or actual positions. Approximate questionnaire income is not assumed to be net;
  the user provides net monthly income separately for the requested calculations.
- **Reviewer flags:** All 14 automated tests passed, including distinct-page
  navigation, derived financial values, deficit and missing-data handling, and
  profile-linked illustrative holdings.

## 2026-11-17 - Six requested financial indicators

- **Goal:** Calculate the user's Savings Rate, Debt-to-Income, Expense Ratio, Net
  Worth, Emergency Fund, and Disposable Income in My Profile.
- **AI did:** Added optional entry fields for monthly net income, savings, expenses,
  debt payments, liquid savings, total assets, and liabilities; implemented each
  requested formula and added database migration for existing local databases.
- **We decided:** Do not assume the questionnaire's approximate monthly income is
  net income; retain "Not provided" until the required user-entered values exist.
- **Reviewer flags:** All 16 automated tests passed, including exact formula
  examples, missing-input behavior, and migration coverage. The updated page is
  still local until `app.py` is uploaded and Render finishes deployment.

## 2026-12-01 - Financial model and resubmission alignment

- **Goal:** Align the local VALORA prototype and project documents with the
  provided financial model without changing the existing questionnaire.
- **AI did:** Updated Premium pricing disclosures to the model's proposed 0.75%
  annual AUM fee before IVA and optional MXN 129/month plan; clarified that
  Premium take-up is 0% in the base case and 15% only in an unvalidated scenario.
  Reused questionnaire income only after the user confirms it is net, added
  required classroom-demo privacy/terms consent, and updated README, SPEC, and
  DECISIONS.
- **We decided:** Pricing is proposed, not active; the prototype is not integrated
  with Visa/Mastercard and assumes no network revenue. Privacy and terms are
  classroom drafts, not legal approval.
- **Reviewer flags:** `py_compile` passed and all 18 tests passed. The confirmed
  GitHub repository still has older pricing/alliance claims and contains a tracked
  `valora.db`; its contents were not inspected. The available GitHub connection is
  read-only, so remote files were not updated. The shared PDF is blocked by viewer
  permissions; provide the editable PPTX to revise the deck.

## 2026-12-01 - Legal, comparative, and GitHub reconciliation

- **Goal:** Make the app and project records consistent on legal drafting,
  competitive positioning, and repository evidence.
- **AI did:** Added a profiling-first home-page message and an illustrative
  VALORA/Fintual fee comparison; expanded the English privacy draft with Mexican
  constitutional, LFPDPPP, Fintech Law, ARCO-rights, security, anti-fraud, and
  netiquette content; and added a deck/repository reconciliation rule.
- **We decided:** Fintual and pricing comparisons remain unverified classroom
  examples that must be rechecked. The Fintech Law reference is to the 2018
  Mexican Law to Regulate Financial Technology Institutions, not 2008. No pull
  request or partner merge approval is represented without an actual record.
- **Reviewer flags:** Run the full test suite. The privacy notice is a draft and
  still requires Mexican legal review before real personal or financial data is
  collected.

## 2026-12-01 - Premium sales presentation and demo checkout

- **Goal:** Make Premium visually and commercially compelling without implying
  active advisory or payment operations.
- **AI did:** Replaced the AUM-percentage proposal with the flat MXN 129/month
  Premium offer, removed the repeated prototype footer and home-page redundancy,
  added stronger sales language, and created a fictional checkout form.
- **We decided:** Premium states "No management fees. No percentage charged on
  your investments." Checkout accepts only a clearly identified demo card,
  processes no real payment, stores no card data, and creates no subscription.
- **Reviewer flags:** Run the complete test suite and verify that no real card
  fields or payment-provider integration remain in the data model.

## 2026-12-01 - Provider-backed market discovery dashboard

- **Goal:** Replace the static company directory with a responsive market
  discovery dashboard while preventing fabricated market values.
- **AI did:** Added a backend Twelve Data client for quote, symbol-search, and
  historical-series requests; introduced categories, sorting, quote-derived
  movers, charts, instrument details, and a private watchlist; and added explicit
  provider-error and unavailable states. Updated README, SPEC, and DECISIONS.
- **We decided:** Market requests require a server-side key and are not made on
  initial marketplace loads. The dashboard hides provider data unless written
  customer-display and exchange rights are confirmed through server configuration.
  No key or license confirmation is present in this workspace; market-cap,
  fundamentals, and news remain unavailable rather than being inferred.
- **Reviewer flags:** `py_compile` passed and all 22 tests passed using provider
  fixtures. No live API request or license verification was possible without
  credentials and written rights confirmation.

## 2026-12-01 - Twelve Data JSON endpoints and local credentials

- **Goal:** Expose authenticated backend endpoints for latest price, quote, time
  series, indices, and market categories, while keeping credentials off the client.
- **AI did:** Added authenticated JSON routes, provider quote payload redaction,
  `.env` loading, placeholder-key rejection, and API endpoint documentation.
  Added fixture-based tests for quote calculations, access gates, category results,
  and error behavior.
- **We decided:** A Twelve Data credential pasted into chat is treated as exposed;
  rotate it in the provider account and place only the replacement in the ignored
  local `.env`. No credential was copied from chat or sent to the provider.
- **Reviewer flags:** `py_compile` passed and all 23 tests passed. No live provider
  JSON can be shown until a rotated key is installed locally and display rights
  are confirmed; fixture responses are not represented as real market data.

## 2026-12-01 - Explicit illustrative marketplace mode

- **Goal:** Allow a classroom demo of the marketplace while Twelve Data credentials
  are unavailable, without presenting example values as live market quotes.
- **AI did:** Added an opt-in local demo client with labeled examples for six indices
  and selected stocks/ETFs, including price, daily change, example volume, example
  market cap, and a non-live status. The button restores their fixed baseline. No
  Yahoo data is fetched or copied; fundamentals and historical data stay unavailable.
  Updated tests and scope documentation.
- **We decided:** Use the demo only when both partners authorize the scope and the
  illustrative notice remains visible; keep the normal Twelve Data/unavailable
  behavior as the default.
- **Reviewer flags:** Verify all tests and inspect rendered marketplace, details,
  watchlist, and JSON output before enabling demo mode in `.env`.

## 2026-12-01 - Marketplace copy and unavailable data

- **Goal:** Remove repetitive demo/example labels from the Marketplace and use the
  approved Premium notice wherever data is unavailable.
- **AI did:** Updated Marketplace and instrument detail copy, made Reset restore
  the static values, corrected the unavailable table row to span the five quote
  columns, and cleaned up exchange/type/status labels.
- **We decided:** Use “Data unavailable; Premium is not yet enabled.” for missing
  data; retain the app-wide disclosure that live market data is not connected.
- **Reviewer flags:** All 28 automated tests and Python syntax checks passed.

## 2026-12-01 - Remove demo labels outside checkout

- **Goal:** Remove illustrative, demo, and example labels across the app while
  preserving the existing payment-checkout wording.
- **AI did:** Cleaned up portfolio, profile, legal, watchlist, and market copy;
  kept checkout warnings and labels unchanged; updated static quote metadata.
- **We decided:** Continue to disclose in the terms that financial activity and
  portfolio information are simulated, without repeating those labels throughout
  the interface.
- **Reviewer flags:** All 29 automated tests and Python syntax checks passed.

## 2026-12-01 - Personalized investment profiling and recommendations

- **Goal:** Connect existing Overview and Profile answers to risk classification,
  recommendations from the existing Investments catalog, and a user-specific
  model portfolio without adding questions or products.
- **AI did:** Separated risk tolerance from financial capacity; used existing
  liquidity, cash-flow, debt, savings, net-worth, income-stability, objective,
  horizon, and experience data to explain profile decisions. Added ranked
  recommendation groups, risk/liquidity/horizon explanations, dynamic MXN
  allocations, reserve handling, and clear catalog gaps. Preserved saved user data
  and removed the new portfolio view's dependency on fixed sample holdings and
  generated return history. Updated README and SPEC.
- **We decided:** Missing financial details do not qualify a user for Growth.
  Recommendations use only existing catalog items; benchmarks are not treated as
  purchasable products. Model allocations are illustrative and educational, not
  holdings, trades, regulated advice, or guarantees.
- **Reviewer flags:** All 31 automated tests and Python syntax checks passed.
  Public deployment has not been updated by this local change.
