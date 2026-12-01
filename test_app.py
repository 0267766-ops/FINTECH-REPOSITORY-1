import re
import sqlite3
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from app import create_app, initialize_database
from market_data import (
    IllustrativeMarketDataClient,
    MarketDataError,
    TwelveDataClient,
)


class FixtureMarketDataClient:
    is_configured = True
    data_mode = "test fixture; not a live feed"

    def __init__(self):
        self.quotes = {
            "NVDA": self.quote("NVDA", "NVIDIA Corporation", "112", "100", 9000),
            "AAPL": self.quote("AAPL", "Apple Inc.", "95", "100", 12000),
            "MSFT": self.quote("MSFT", "Microsoft Corporation", "210", "200", 8000),
        }
        self.refresh_calls = []

    @staticmethod
    def quote(symbol, name, price, previous_close, volume):
        price_value = Decimal(price)
        previous_value = Decimal(previous_close)
        change = price_value - previous_value
        return {
            "symbol": symbol,
            "name": name,
            "exchange": "Fixture Exchange",
            "currency": "USD",
            "price": price_value,
            "previous_close": previous_value,
            "change": change,
            "percent_change": change / previous_value * Decimal(100),
            "volume": volume,
            "market_cap": None,
            "fifty_two_week_high": Decimal("250"),
            "fifty_two_week_low": Decimal("50"),
            "market_status": "Closed",
            "as_of": "2025-01-02 16:00:00",
            "provider": "Twelve Data",
        }

    def get_cached_quote(self, symbol):
        return self.quotes.get(symbol.upper())

    def get_quote(self, symbol, force_refresh=False):
        self.refresh_calls.append((symbol, force_refresh))
        quote = self.quotes.get(symbol.upper())
        if quote is None:
            raise MarketDataError(f"No fixture quote for {symbol}.")
        return quote

    def get_quote_response(self, symbol, force_refresh=False):
        quote = self.get_quote(symbol, force_refresh)
        return quote, {
            "symbol": quote["symbol"],
            "close": str(quote["price"]),
            "previous_close": str(quote["previous_close"]),
            "currency": quote["currency"],
            "apikey": "fixture-secret",
        }

    def get_latest_price(self, symbol, force_refresh=False):
        quote = self.get_quote(symbol, force_refresh)
        return {
            "symbol": symbol,
            "price": quote["price"],
            "timestamp": quote["as_of"],
            "provider": "Twelve Data",
        }

    def search_symbols(self, query, force_refresh=False):
        return [
            {
                "symbol": "NVDA",
                "name": "NVIDIA Corporation",
                "exchange": "Fixture Exchange",
                "type": "Common stock",
                "currency": "USD",
            }
        ] if "nvidia" in query.casefold() or "nvda" in query.casefold() else []

    def get_time_series(
        self,
        symbol,
        interval,
        outputsize,
        force_refresh=False,
        start_date=None,
        end_date=None,
    ):
        return {
            "symbol": symbol,
            "interval": interval,
            "provider": "Twelve Data",
            "points": [
                {"datetime": "2025-01-01", "close": Decimal("100")},
                {"datetime": "2025-01-02", "close": Decimal("110")},
            ],
        }


class ValoraAppTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        database_path = Path(self.temporary_directory.name) / "test.sqlite"
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": str(database_path),
                "SECRET_KEY": "test-only-secret",
                "TWELVE_DATA_API_KEY": "",
                "TWELVE_DATA_DATA_MODE": "test configuration",
                "MARKET_DATA_DISPLAY_LICENSE_CONFIRMED": False,
                "MARKET_DATA_DEMO_MODE": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def test_homepage_text_encoding_and_reversed_color_contrast(self):
        response = self.client.get("/")
        self.assertIn("charset=utf-8", response.content_type)
        self.assertIn(b"Clarity that compounds.", response.data)
        self.assertIn(b"Profile before prescription", response.data)
        self.assertNotIn(b"A class prototype using invented", response.data)
        self.assertNotIn(b"\xc3\x82", response.data)
        self.assertNotIn(b"\xc3\xa2\xe2\x82\xac", response.data)
        self.assertIn(b"--forest: #173b32", response.data)
        self.assertIn(b"background: var(--ivory); color: var(--charcoal)", response.data)

    def test_premium_freemium_and_partnership_disclosures_are_transparent(self):
        response = self.client.get("/premium")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your financial future", response.data)
        self.assertIn(b"on your terms", response.data)
        self.assertIn(b"$0 MXN", response.data)
        self.assertIn(b"$129 MXN/month", response.data)
        self.assertIn(b"No management fees", response.data)
        self.assertIn(b"No percentage charged", response.data)
        self.assertNotIn(b"0.75% of assets under management", response.data)
        self.assertIn(b"Proceed to Premium checkout", response.data)
        self.assertNotIn(b"demo", response.data.lower())
        checkout = self.client.get("/premium/checkout")
        self.assertEqual(checkout.status_code, 200)
        self.assertIn(b"Demo checkout", checkout.data)
        self.assertIn(b"4242 4242 4242 4242", checkout.data)
        response = self.client.post(
            "/premium/checkout",
            data={
                "csrf_token": self.csrf_token(checkout),
                "name": "Demo User",
                "email": "demo@example.test",
                "card_number": "4242 4242 4242 4242",
                "expiration": "12/30",
                "cvc": "123",
            },
        )
        self.assertIn(b"Demo upgrade complete", response.data)
        self.assertIn(b"No charge was made", response.data)

    def test_signup_password_creation_ui_has_live_requirements_and_confirm(self):
        response = self.client.get("/signup")
        self.assertIn(b'id="password" name="password"', response.data)
        self.assertIn(b'id="confirm_password" name="confirm_password"', response.data)
        self.assertIn(b"data-password-toggle", response.data)
        self.assertIn(b"At least 12 characters", response.data)
        self.assertIn(b"One uppercase letter", response.data)
        self.assertIn(b"One lowercase letter", response.data)
        self.assertIn(b"One number", response.data)
        self.assertIn(b"One special character", response.data)
        self.assertIn(b'id="create-account-button" type="submit" disabled>Create account', response.data)
        self.assertIn(b"Your security matters. Your password is securely hashed and protected.", response.data)

    def test_password_recovery_requires_mail_configuration(self):
        response = self.client.get("/login")
        self.assertIn(b"Forgot your password?", response.data)
        recovery = self.client.get("/forgot-password")
        self.assertEqual(recovery.status_code, 200)
        self.assertIn(b"Account recovery", recovery.data)
        response = self.client.post(
            "/forgot-password",
            data={
                "csrf_token": self.csrf_token(recovery),
                "email": "someone@example.test",
            },
        )
        self.assertIn(b"email is not configured yet", response.data)

    def test_password_reset_email_uses_one_time_hashed_expiring_token(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.app.config["SMTP_HOST"] = "smtp.example.test"
        self.app.config["SMTP_FROM"] = "no-reply@example.test"
        recovery = self.client.get("/forgot-password")
        with patch("app.send_password_reset_email") as send_email:
            response = self.client.post(
                "/forgot-password",
                data={
                    "csrf_token": self.csrf_token(recovery),
                    "email": "demo@example.test",
                },
            )
        self.assertIn(b"If an account exists and email delivery is available", response.data)
        send_email.assert_called_once()
        sent_recipient, reset_url = send_email.call_args.args
        self.assertEqual(sent_recipient, "demo@example.test")
        token = reset_url.rsplit("/", 1)[-1]
        self.assertNotIn(token.encode(), response.data)

        with self.app.app_context():
            from app import get_db

            stored_token = get_db().execute(
                "SELECT token_hash, expires_at FROM password_reset_tokens"
            ).fetchone()
            self.assertNotEqual(stored_token["token_hash"], token)
            self.assertEqual(len(stored_token["token_hash"]), 64)

        reset_page = self.client.get(f"/reset-password/{token}")
        self.assertEqual(reset_page.status_code, 200)
        self.assertEqual(reset_page.headers["Cache-Control"], "no-store")
        self.assertEqual(reset_page.headers["Referrer-Policy"], "no-referrer")
        mismatch = self.client.post(
            f"/reset-password/{token}",
            data={
                "csrf_token": self.csrf_token(reset_page),
                "password": "New-password-123!",
                "confirm_password": "Different-password-123!",
            },
        )
        self.assertIn(b"Passwords do not match", mismatch.data)
        updated = self.client.post(
            f"/reset-password/{token}",
            data={
                "csrf_token": self.csrf_token(mismatch),
                "password": "New-password-123!",
                "confirm_password": "New-password-123!",
            },
        )
        self.assertEqual(updated.status_code, 302)
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("user_id", browser_session)
        self.assertEqual(
            self.client.get(f"/reset-password/{token}").status_code,
            404,
        )

        login_client = self.app.test_client()
        login_page = login_client.get("/login")
        old_password = login_client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token(login_page),
                "email": "demo@example.test",
                "password": "Demo-password-123!",
            },
        )
        self.assertIn(b"Email or password not recognized", old_password.data)
        login_page = login_client.get("/login")
        new_password = login_client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token(login_page),
                "email": "demo@example.test",
                "password": "New-password-123!",
            },
        )
        self.assertEqual(new_password.status_code, 302)

    def test_password_reset_link_expiry_and_mail_failure_are_handled(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.app.config["SMTP_HOST"] = "smtp.example.test"
        self.app.config["SMTP_FROM"] = "no-reply@example.test"
        recovery = self.client.get("/forgot-password")
        with patch("app.send_password_reset_email", side_effect=OSError("mail offline")):
            response = self.client.post(
                "/forgot-password",
                data={
                    "csrf_token": self.csrf_token(recovery),
                    "email": "demo@example.test",
                },
            )
        self.assertIn(b"If an account exists and email delivery is available", response.data)
        with self.app.app_context():
            from app import get_db

            self.assertEqual(
                get_db().execute(
                    "SELECT COUNT(*) AS count FROM password_reset_tokens"
                ).fetchone()["count"],
                0,
            )

        with patch("app.send_password_reset_email") as send_email:
            self.client.post(
                "/forgot-password",
                data={
                    "csrf_token": self.csrf_token(response),
                    "email": "demo@example.test",
                },
            )
        token = send_email.call_args.args[1].rsplit("/", 1)[-1]
        with self.app.app_context():
            from app import get_db

            get_db().execute(
                "UPDATE password_reset_tokens SET expires_at = ?",
                ("2000-01-01T00:00:00+00:00",),
            )
            get_db().commit()
        expired = self.client.get(f"/reset-password/{token}")
        self.assertEqual(expired.status_code, 410)
        self.assertIn(b"reset link has expired", expired.data)

    @staticmethod
    def csrf_token(response):
        match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
        if not match:
            raise AssertionError("Page did not contain a CSRF token")
        return match.group(1).decode()

    def create_account(self, client, name, email):
        page = client.get("/signup")
        return client.post(
            "/signup",
            data={
                "csrf_token": self.csrf_token(page),
                "name": name,
                "email": email,
                "password": "Demo-password-123!",
                "confirm_password": "Demo-password-123!",
                "privacy_consent": "yes",
                "terms_consent": "yes",
            },
            follow_redirects=True,
        )

    def test_signup_requires_and_records_privacy_and_terms_consent(self):
        page = self.client.get("/signup")
        response = self.client.post(
            "/signup",
            data={
                "csrf_token": self.csrf_token(page),
                "name": "Demo User",
                "email": "demo@example.test",
                "password": "Demo-password-123!",
                "confirm_password": "Demo-password-123!",
            },
        )
        self.assertIn(b"Read and accept the Privacy Notice and Terms of Use", response.data)
        with self.app.app_context():
            from app import get_db

            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)

        self.assertEqual(self.client.get("/privacy").status_code, 200)
        self.assertEqual(self.client.get("/terms").status_code, 200)
        privacy = self.client.get("/privacy")
        self.assertIn(b"Article 16", privacy.data)
        self.assertIn(b"LFPDPPP", privacy.data)
        self.assertIn(b"Fintech Law", privacy.data)
        self.assertIn(b"Anti-fraud and netiquette recommendations", privacy.data)
        self.create_account(self.client, "Demo User", "demo@example.test")
        with self.app.app_context():
            from app import get_db

            user = get_db().execute(
                "SELECT privacy_consent_at, terms_consent_at FROM users"
            ).fetchone()
            self.assertIsNotNone(user["privacy_consent_at"])
            self.assertIsNotNone(user["terms_consent_at"])

    def test_signup_enforces_password_rules_and_confirmation_on_server(self):
        page = self.client.get("/signup")
        csrf = self.csrf_token(page)
        invalid_passwords = (
            ("Abc1!", "Abc1!", "at least 12 characters"),
            ("lowercase123!x", "lowercase123!x", "uppercase letter"),
            ("UPPERCASE123!", "UPPERCASE123!", "lowercase letter"),
            ("NoNumbersHere!", "NoNumbersHere!", "include a number"),
            ("NoSpecial123AB", "NoSpecial123AB", "special character"),
            ("Secure-pass-123!", "Secure-pass-123?x", "Passwords do not match"),
        )
        for password, confirm_password, expected_error in invalid_passwords:
            with self.subTest(expected_error=expected_error):
                response = self.client.post(
                    "/signup",
                    data={
                        "csrf_token": csrf,
                        "name": "Demo User",
                        "email": "demo@example.test",
                        "password": password,
                        "confirm_password": confirm_password,
                        "privacy_consent": "yes",
                        "terms_consent": "yes",
                    },
                )
                self.assertIn(expected_error.encode(), response.data)

        with self.app.app_context():
            from app import get_db

            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)

    def complete_profile(
        self,
        client,
        *,
        horizon="10",
        decline_response="add",
        starting_balance="50000",
        objective="home",
        experience="new",
    ):
        page = client.get("/profile")
        return client.post(
            "/profile",
            data={
                "csrf_token": self.csrf_token(page),
                "monthly_income": "45000",
                "starting_balance": starting_balance,
                "objective": objective,
                "horizon_years": horizon,
                "decline_response": decline_response,
                "experience": experience,
            },
            follow_redirects=True,
        )

    def test_end_to_end_signup_profile_recommendation_and_dashboard(self):
        response = self.create_account(self.client, "Demo User", "demo@example.test")
        self.assertIn(b"financial profile", response.data.lower())

        response = self.complete_profile(self.client)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your financial picture", response.data)
        self.assertIn(b"Monthly net income", response.data)
        self.assertIn(b"$45,000.00 MXN", response.data)

        response = self.client.get("/my-portfolio")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Balanced", response.data)
        self.assertIn(b"My Portfolio", response.data)
        self.assertIn(b"60%", response.data)
        self.assertIn(b"Why VALORA recommends this", response.data)
        self.assertIn(b"Unallocated capital reserve", response.data)
        self.assertIn(b"Fixed-income/bond instruments are not present", response.data)
        self.assertIn(b"possible loss of capital", response.data)

        with self.app.app_context():
            from app import get_db

            user = get_db().execute("SELECT id FROM users").fetchone()
            profile = get_db().execute(
                "SELECT investor_profile FROM financial_profiles WHERE user_id = ?",
                (user["id"],),
            ).fetchone()
            portfolio = get_db().execute(
                "SELECT id FROM portfolios WHERE user_id = ?", (user["id"],)
            ).fetchone()
            products = get_db().execute(
                "SELECT allocation_percent FROM products WHERE portfolio_id = ?",
                (portfolio["id"],),
            ).fetchall()
            activity = get_db().execute(
                "SELECT is_simulated FROM transactions WHERE portfolio_id = ?",
                (portfolio["id"],),
            ).fetchall()
            performance = get_db().execute(
                "SELECT is_simulated FROM performance WHERE portfolio_id = ?",
                (portfolio["id"],),
            ).fetchall()

        self.assertEqual(profile["investor_profile"], "Balanced")
        self.assertEqual(sum(row["allocation_percent"] for row in products), 0)
        self.assertTrue(all(row["is_simulated"] for row in activity))
        self.assertEqual(len(performance), 0)
        self.assertTrue(all(row["is_simulated"] for row in performance))

    def test_profile_dashboard_optional_details_and_derived_values(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        initial = self.complete_profile(self.client)
        self.assertIn(b"Not provided", initial.data)
        self.assertIn(b"Financial situation", initial.data)
        self.assertNotIn(b'name="horizon_years"', initial.data)

        self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(initial),
                "age": "25",
                "employment_status": "Full-time",
                "occupation": "Analyst",
                "income_stability": "Stable",
                "income_sources": "Salary",
                "income_basis": "questionnaire",
                "monthly_savings": "30000",
                "monthly_expenses": "15000",
                "monthly_debt_payments": "2000",
                "liquid_savings": "45000",
                "total_liabilities": "20000",
                "total_assets": "100000",
            },
            follow_redirects=True,
        )
        response = self.client.get("/profile")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"$30,000.00 MXN", response.data)
        self.assertIn(b"$80,000.00 MXN", response.data)
        self.assertIn(b"25", response.data)
        self.assertIn(b"Full-time", response.data)
        self.assertIn(b"Analyst", response.data)
        self.assertIn(b"Salary", response.data)
        self.assertIn(b"66.7%", response.data)
        self.assertIn(b"33.3%", response.data)
        self.assertIn(b"4.4%", response.data)
        self.assertIn(b"3.0 months", response.data)
        self.assertIn(b"$28,000.00 MXN", response.data)
        self.assertIn(b"Income vs. expenses", response.data)
        self.assertIn(b"Financial distribution", response.data)

    def test_overview_profile_and_portfolio_are_distinct_and_user_scoped(self):
        self.create_account(self.client, "First User", "first@example.test")
        self.complete_profile(self.client, horizon="1", decline_response="add")

        overview = self.client.get("/dashboard")
        profile = self.client.get("/profile")
        portfolio = self.client.get("/my-portfolio")
        self.assertIn(b"Welcome back", overview.data)
        self.assertNotIn(b"name=\"monthly_income\"", overview.data)
        self.assertIn(b"Your financial picture", profile.data)
        self.assertNotIn(b'name="horizon_years"', profile.data)
        self.assertIn(b"Personalized investment plan", portfolio.data)
        self.assertIn(b"Fixed-income/bond instruments are not present", portfolio.data)
        self.assertNotIn(b"The Coca-Cola Company", portfolio.data)
        self.assertIn(b"Recommended for you", portfolio.data)

        second_client = self.app.test_client()
        self.create_account(second_client, "Second User", "second@example.test")
        self.complete_profile(second_client, horizon="10", decline_response="add")
        second_profile = second_client.get("/profile")
        self.assertIn(b"Not provided", second_profile.data)
        self.assertNotIn(b"Analyst", second_profile.data)
        self.assertIn(b"NVDA", second_client.get("/my-portfolio").data)

    def test_profile_dashboard_shows_deficit_without_fabricating_net_worth(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        initial = self.complete_profile(self.client)
        self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(initial),
                "income_basis": "custom",
                "monthly_net_income": "45000",
                "monthly_savings": "0",
                "monthly_expenses": "60000",
                "monthly_debt_payments": "0",
                "total_assets": "100000",
            },
        )

        response = self.client.get("/profile")
        self.assertIn(b"$-15,000.00 MXN", response.data)
        self.assertIn(b"Shortfall", response.data)
        self.assertIn(b"Enter net income, expenses, debt payments, and savings", response.data)
        self.assertIn(b"Net worth</div><div class=\"metric-value\">Not provided", response.data)

    def test_zero_net_income_is_not_replaced_by_questionnaire_income_in_chart(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        initial = self.complete_profile(self.client)
        self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(initial),
                "income_basis": "custom",
                "monthly_net_income": "0",
                "monthly_expenses": "1000",
            },
        )

        response = self.client.get("/profile")
        self.assertIn(b"Not calculable (zero net income)", response.data)
        self.assertIn(b"Net income: $0.00 MXN", response.data)
        self.assertNotIn(b"Net income: $45,000.00 MXN", response.data)

    def test_financial_indicator_formulas_and_missing_value_handling(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        initial = self.complete_profile(self.client)
        response = self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(initial),
                "income_basis": "custom",
                "monthly_net_income": "50000",
                "monthly_savings": "10000",
                "monthly_expenses": "25000",
                "monthly_debt_payments": "5000",
                "liquid_savings": "75000",
                "total_assets": "200000",
                "total_liabilities": "60000",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"20.0%", response.data)  # Savings rate
        self.assertIn(b"10.0%", response.data)  # Debt-to-income
        self.assertIn(b"50.0%", response.data)  # Expense ratio
        self.assertIn(b"$140,000.00 MXN", response.data)  # Net worth
        self.assertIn(b"3.0 months", response.data)  # Emergency fund
        self.assertIn(b"$20,000.00 MXN", response.data)  # Disposable income
        self.assertIn(b"Unallocated: 20.0%", response.data)

        update_page = self.client.get("/profile")
        response = self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(update_page),
                "income_basis": "questionnaire",
                "monthly_net_income": "50000",
                "monthly_expenses": "25000",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Savings Rate</div><div class=\"metric-value\">Not provided", response.data)
        self.assertIn(b"Debt-to-Income</div><div class=\"metric-value\">Not provided", response.data)
        self.assertIn(b"Net Worth</div><div class=\"metric-value\">Not provided", response.data)
        self.assertIn(b"Emergency Fund</div><div class=\"metric-value\">Not provided", response.data)
        self.assertIn(b"Disposable Income</div><div class=\"metric-value\">Not provided", response.data)

    def test_existing_database_is_migrated_for_new_financial_inputs(self):
        database_path = Path(self.temporary_directory.name) / "legacy.sqlite"
        connection = sqlite3.connect(database_path)
        connection.executescript(
            """
            CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE financial_details (
                user_id INTEGER PRIMARY KEY,
                monthly_expenses_cents INTEGER,
                total_debt_cents INTEGER,
                total_assets_cents INTEGER,
                age INTEGER,
                employment_status TEXT,
                occupation TEXT,
                income_stability TEXT,
                income_sources TEXT,
                updated_at TEXT
            );
            INSERT INTO users (id, name) VALUES (1, 'Demo');
            INSERT INTO financial_details (user_id, total_debt_cents)
                VALUES (1, 2000000);
            """
        )
        connection.close()

        initialize_database(str(database_path))

        connection = sqlite3.connect(database_path)
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(financial_details)")
        }
        legacy_debt = connection.execute(
            "SELECT total_debt_cents FROM financial_details WHERE user_id = 1"
        ).fetchone()[0]
        connection.close()
        self.assertIn("monthly_net_income_cents", columns)
        self.assertIn("monthly_debt_payments_cents", columns)
        self.assertIn("liquid_savings_cents", columns)
        self.assertIn("total_liabilities_cents", columns)
        self.assertEqual(legacy_debt, 2000000)
        connection = sqlite3.connect(database_path)
        user_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(users)")
        }
        connection.close()
        self.assertIn("privacy_consent_at", user_columns)
        self.assertIn("terms_consent_at", user_columns)

    def test_profile_rule_boundaries(self):
        cases = (
            ("1", "add", b"Conservative"),
            ("5", "wait", b"Conservative"),
            ("7", "add", b"Balanced"),
            ("10", "sell", b"Conservative"),
        )
        for index, (horizon, response, expected) in enumerate(cases):
            with self.subTest(horizon=horizon, response=response):
                client = self.app.test_client()
                self.create_account(client, f"User {index}", f"user{index}@example.test")
                result = self.complete_profile(
                    client, horizon=horizon, decline_response=response
                )
                self.assertIn(expected, result.data)

    def test_capacity_tolerance_experience_and_goal_control_profile(self):
        self.create_account(self.client, "Growth User", "growth@example.test")
        initial = self.complete_profile(
            self.client,
            horizon="10",
            decline_response="add",
            objective="wealth",
            experience="active",
        )
        self.assertIn(b"Limited data", initial.data)
        self.assertIn(b"Balanced", initial.data)

        self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(initial),
                "income_basis": "questionnaire",
                "monthly_savings": "10000",
                "age": "25",
                "employment_status": "Full-time",
                "occupation": "Analyst",
                "income_stability": "Stable",
                "income_sources": "Salary",
                "monthly_expenses": "15000",
                "monthly_debt_payments": "2000",
                "liquid_savings": "45000",
                "total_assets": "100000",
                "total_liabilities": "20000",
            },
            follow_redirects=True,
        )
        profile = self.client.get("/profile")
        self.assertIn(b"Growth-Oriented", profile.data)
        self.assertIn(b">High</div>", profile.data)
        self.assertIn(b"Age 25", profile.data)
        self.assertIn(b"occupation Analyst", profile.data)
        self.assertIn(b"Main objective: Build long-term savings", profile.data)
        self.assertIn(b"10 years", profile.data)

        overview = self.client.get("/dashboard")
        self.assertIn(b"Growth-Oriented", overview.data)
        portfolio = self.client.get("/my-portfolio")
        self.assertIn(b"VT", portfolio.data)
        self.assertIn(b"QQQ", portfolio.data)
        self.assertIn(b"AAPL", portfolio.data)
        self.assertIn(b"$17,500.00 MXN", portfolio.data)
        self.assertIn(b"$12,500.00 MXN", portfolio.data)
        self.assertIn(b"$7,500.00 MXN", portfolio.data)
        self.assertIn(b"Not suitable for your current profile", portfolio.data)

        edit_page = self.client.get("/profile?edit=1")
        updated = self.client.post(
            "/profile",
            data={
                "csrf_token": self.csrf_token(edit_page),
                "monthly_income": "45000",
                "starting_balance": "20000",
                "objective": "wealth",
                "horizon_years": "10",
                "decline_response": "add",
                "experience": "active",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Growth-Oriented", updated.data)
        updated_portfolio = self.client.get("/my-portfolio")
        self.assertIn(b"$7,000.00 MXN", updated_portfolio.data)
        self.assertIn(b"$5,000.00 MXN", updated_portfolio.data)
        self.assertIn(b"$3,000.00 MXN", updated_portfolio.data)

    def test_low_capacity_overrides_high_tolerance_and_reserves_capital(self):
        self.create_account(self.client, "Capacity User", "capacity@example.test")
        initial = self.complete_profile(
            self.client,
            horizon="10",
            decline_response="add",
            objective="wealth",
            experience="active",
        )
        response = self.client.post(
            "/profile/details",
            data={
                "csrf_token": self.csrf_token(initial),
                "income_basis": "questionnaire",
                "monthly_savings": "0",
                "income_stability": "Variable",
                "monthly_expenses": "45000",
                "monthly_debt_payments": "5000",
                "liquid_savings": "0",
                "total_assets": "10000",
                "total_liabilities": "50000",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Conservative", response.data)
        self.assertIn(b">Low</div>", response.data)
        self.assertIn(b"higher tolerance alone", response.data)
        portfolio = self.client.get("/my-portfolio")
        self.assertIn(b"Unallocated capital reserve", portfolio.data)
        self.assertIn(b"100%", portfolio.data)
        self.assertIn(b"0.00 MXN", portfolio.data)
        self.assertIn(b"Not suitable for your current profile", portfolio.data)

    def test_users_cannot_access_another_users_portfolio(self):
        self.create_account(self.client, "First User", "first@example.test")
        self.complete_profile(self.client)
        with self.app.app_context():
            from app import get_db

            first_portfolio_id = get_db().execute(
                "SELECT id FROM portfolios"
            ).fetchone()["id"]

        second_client = self.app.test_client()
        self.create_account(second_client, "Second User", "second@example.test")
        response = second_client.get(f"/portfolio/{first_portfolio_id}")
        self.assertEqual(response.status_code, 404)

    def test_activity_page_renders_and_shows_only_current_users_entries(self):
        first_client = self.client
        self.create_account(first_client, "First User", "first@example.test")
        self.complete_profile(first_client, starting_balance="50000")

        first_activity = first_client.get("/activity")
        self.assertEqual(first_activity.status_code, 200)
        self.assertIn(b"Starting amount", first_activity.data)
        self.assertIn(b"$50,000.00 MXN", first_activity.data)
        self.assertIn(b"Recorded", first_activity.data)

        second_client = self.app.test_client()
        self.create_account(second_client, "Second User", "second@example.test")
        self.complete_profile(second_client, starting_balance="12345")
        second_activity = second_client.get("/activity")
        self.assertEqual(second_activity.status_code, 200)
        self.assertIn(b"$12,345.00 MXN", second_activity.data)
        self.assertNotIn(b"$50,000.00 MXN", second_activity.data)

    def test_marketplace_requires_login_and_shows_honest_unavailable_state(self):
        response = self.client.get("/marketplace")
        self.assertEqual(response.status_code, 302)

        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)
        response = self.client.get("/marketplace")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            b"Data unavailable; Premium is not yet enabled.",
            response.data,
        )
        self.assertNotIn(b"$112.00", response.data)
        self.app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"] = True
        response = self.client.get("/marketplace")
        self.assertIn(
            b"Data unavailable; Premium is not yet enabled.",
            response.data,
        )
        self.assertIn(b"Global indices", response.data)
        self.assertIn(b"Stocks", response.data)
        self.assertIn(b"ETFs", response.data)
        self.assertIn(b"Top gainers", response.data)
        self.assertIn(b"Most active by volume", response.data)
        self.assertIn(
            b'<td colspan="5" class="market-note">Data unavailable; Premium is not yet enabled.</td>',
            response.data,
        )
        self.assertNotIn(b"$112.00", response.data)
        self.assertNotIn(b"+12.00%", response.data)

        fixture_client = FixtureMarketDataClient()
        self.app.config["MARKET_DATA_CLIENT"] = fixture_client
        self.app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"] = True
        response = self.client.get("/marketplace?category=stocks&sort=change")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"NVIDIA Corporation", response.data)
        self.assertIn(b"USD 112.00", response.data)
        self.assertIn(b"+12.00%", response.data)
        self.assertIn(b"Apple Inc.", response.data)
        self.assertIn(b"Most active by volume", response.data)
        self.assertLess(response.data.index(b"NVDA"), response.data.index(b"AAPL"))
        self.assertEqual(fixture_client.refresh_calls, [])

        response = self.client.get("/marketplace?q=NVIDIA&category=stocks")
        self.assertIn(b"Provider search results", response.data)
        self.assertIn(b"Fixture Exchange", response.data)
        self.assertEqual(fixture_client.refresh_calls, [])

    def test_marketplace_refresh_requires_csrf_and_requests_quotes_on_demand(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)
        fixture_client = FixtureMarketDataClient()
        self.app.config["MARKET_DATA_CLIENT"] = fixture_client
        self.app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"] = True
        response = self.client.get("/marketplace")
        token = self.csrf_token(response)
        invalid = self.client.post(
            "/marketplace/refresh",
            data={"category": "stocks", "csrf_token": "invalid"},
        )
        self.assertEqual(invalid.status_code, 400)
        refreshed = self.client.post(
            "/marketplace/refresh",
            data={"category": "stocks", "csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(refreshed.status_code, 200)
        self.assertIn(b"Updated 3 of 8 quotes", refreshed.data)
        self.assertTrue(all(force for _, force in fixture_client.refresh_calls))

    def test_marketplace_shows_quotes_without_demo_copy_and_resets_values(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)
        demo_client = IllustrativeMarketDataClient()
        self.app.config["MARKET_DATA_CLIENT"] = demo_client
        self.app.config["MARKET_DATA_DEMO_MODE"] = True

        page = self.client.get("/marketplace")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Global market snapshot", page.data)
        self.assertIn(b">Reset<", page.data)
        self.assertIn(b"USD 250.00", page.data)
        self.assertIn(b"1,200,000,000", page.data)
        self.assertIn(b"USD 54,000,000,000,000.00", page.data)
        self.assertIn(b"Top gainers", page.data)
        self.assertIn(b"Most active by volume", page.data)
        self.assertNotIn(b"illustrative", page.data.lower())
        self.assertNotIn(b"example", page.data.lower())
        self.assertNotIn(b"demo", page.data.lower())
        self.assertIn(b"S&amp;P 500", page.data)
        self.assertIn(b"NASDAQ Composite", page.data)
        self.assertIn(b"Dow Jones Industrial Average", page.data)
        self.assertIn(b"Russell 2000", page.data)
        self.assertIn(b"S&amp;P/BMV IPC", page.data)
        self.assertIn(b"MSCI World", page.data)

        before = demo_client.get_quote("AAPL")["price"]
        refresh = self.client.post(
            "/marketplace/refresh",
            data={
                "category": "stocks",
                "csrf_token": self.csrf_token(page),
            },
            follow_redirects=True,
        )
        self.assertIn(b"Reset 19 values.", refresh.data)
        after = demo_client.get_quote("AAPL")["price"]
        self.assertEqual(after, before)
        self.assertEqual(
            demo_client.get_quote("AAPL")["percent_change"],
            Decimal("150") / Decimal("248.5"),
        )

        api_response = self.client.get("/api/market/quote/AAPL")
        self.assertEqual(api_response.status_code, 200)
        self.assertEqual(
            api_response.get_json()["provider"],
            "VALORA",
        )
        self.assertEqual(
            api_response.get_json()["data_mode"],
            "Static reference values",
        )
        self.assertEqual(
            api_response.get_json()["quote"]["market_cap"],
            "3800000000000",
        )
        detail = self.client.get("/instruments/AAPL")
        self.assertIn(
            b"Data unavailable; Premium is not yet enabled.",
            detail.data,
        )
        self.assertNotIn(b"illustrative", detail.data.lower())
        self.assertNotIn(b"example", detail.data.lower())
        self.assertNotIn(b"demo", detail.data.lower())

    def test_nonpayment_pages_hide_demo_and_illustrative_labels(self):
        self.create_account(self.client, "Alex User", "alex@sample.test")
        self.complete_profile(self.client)
        self.app.config["MARKET_DATA_CLIENT"] = IllustrativeMarketDataClient()
        self.app.config["MARKET_DATA_DEMO_MODE"] = True

        pages = (
            "/premium",
            "/privacy",
            "/terms",
            "/dashboard",
            "/profile",
            "/my-portfolio",
            "/marketplace",
            "/favorites",
            "/instruments/AAPL",
        )
        for path in pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                content = response.data.lower()
                if path == "/my-portfolio":
                    self.assertIn(b"model portfolio", content)
                    self.assertIn(b"illustrative", content)
                    self.assertIn(b"possible loss of capital", content)
                    continue
                self.assertNotIn(b"illustrative", content)
                self.assertNotIn(b"demo", content)
                self.assertNotIn(b"example", content)

    def test_market_data_json_endpoints_are_authenticated_gated_and_provider_backed(self):
        self.assertEqual(self.client.get("/api/market/quote/AAPL").status_code, 302)
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)

        gated = self.client.get("/api/market/quote/AAPL")
        self.assertEqual(gated.status_code, 503)
        self.assertIn(b"display rights are not enabled", gated.data)

        fixture_client = FixtureMarketDataClient()
        self.app.config["MARKET_DATA_CLIENT"] = fixture_client
        self.app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"] = True
        quote = self.client.get("/api/market/quote/AAPL?refresh=1")
        self.assertEqual(quote.status_code, 200)
        quote_json = quote.get_json()
        self.assertEqual(quote_json["quote"]["price"], "95")
        self.assertEqual(quote_json["quote"]["percent_change"], "-5.00")
        self.assertEqual(quote_json["provider_response"]["close"], "95")
        self.assertEqual(quote_json["provider_response"]["apikey"], "[redacted]")
        self.assertNotIn("apikey", quote_json)

        latest = self.client.get("/api/market/latest-price/MSFT")
        self.assertEqual(latest.status_code, 200)
        self.assertEqual(latest.get_json()["price"], "210")
        history = self.client.get("/api/market/time-series/AAPL?range=1M")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.get_json()["points"]), 2)
        indices = self.client.get("/api/market/indices")
        self.assertEqual(indices.status_code, 200)
        etfs = self.client.get("/api/market/category/etfs")
        self.assertEqual(etfs.status_code, 200)
        self.assertEqual(
            [row["symbol"] for row in etfs.get_json()["results"]],
            ["SPY", "QQQ", "VOO", "IVV", "VT"],
        )
        self.assertEqual(
            self.client.get("/api/market/quote/INVALID%20SYMBOL").status_code,
            400,
        )

    def test_portfolio_and_company_detail_pages(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)

        portfolio = self.client.get("/portfolios/moderate")
        self.assertEqual(portfolio.status_code, 200)
        self.assertIn(b"Asset allocation", portfolio.data)
        self.assertEqual(self.client.get("/portfolios/not-a-portfolio").status_code, 404)

        fixture_client = FixtureMarketDataClient()
        self.app.config["MARKET_DATA_CLIENT"] = fixture_client
        self.app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"] = True
        company = self.client.get("/companies/AAPL", follow_redirects=True)
        self.assertEqual(company.status_code, 200)
        self.assertIn(b"Apple Inc.", company.data)
        self.assertIn("Historical price · close".encode(), company.data)
        self.assertIn(b"1D", company.data)
        self.assertIn(b"USD 95.00", company.data)
        self.assertIn(b"<polyline", company.data)
        self.assertIn(b"Risk and horizon", company.data)
        self.assertEqual(self.client.get("/instruments/%21").status_code, 404)

    def test_market_data_client_normalizes_provider_values_and_history(self):
        client = TwelveDataClient(api_key="server-secret")
        responses = {
            "quote": {
                "symbol": "TEST",
                "name": "Test Instrument",
                "currency": "USD",
                "close": "101.25",
                "previous_close": "100",
                "volume": "2500",
                "datetime": "2025-01-02",
                "is_market_open": False,
                "fifty_two_week": {"high": "120", "low": "80"},
            },
            "time_series": {
                "values": [
                    {"datetime": "2025-01-02", "close": "101.25"},
                    {"datetime": "2025-01-01", "close": "100"},
                ]
            },
            "symbol_search": {
                "data": [
                    {
                        "symbol": "TEST",
                        "instrument_name": "Test Instrument",
                        "exchange": "Fixture Exchange",
                        "instrument_type": "Common stock",
                        "currency": "USD",
                    }
                ]
            },
        }
        client._request_json = lambda endpoint, params: responses[endpoint]

        quote = client.get_quote("TEST")
        self.assertEqual(quote["change"], Decimal("1.25"))
        self.assertEqual(quote["percent_change"], Decimal("1.2500"))
        self.assertEqual(quote["volume"], 2500)
        self.assertEqual(quote["market_status"], "Closed")
        history = client.get_time_series("TEST", "1day", 2)
        self.assertEqual([point["datetime"] for point in history["points"]], [
            "2025-01-01",
            "2025-01-02",
        ])
        self.assertEqual(client.search_symbols("TEST")[0]["exchange"], "Fixture Exchange")
        self.assertNotIn("server-secret", repr(quote))

        unconfigured_client = TwelveDataClient(api_key="")
        with self.assertRaises(MarketDataError):
            unconfigured_client.get_quote("TEST")
        placeholder_client = TwelveDataClient(api_key="tu_api_key_aqui")
        self.assertFalse(placeholder_client.is_configured)
        with self.assertRaises(MarketDataError):
            placeholder_client.get_quote("TEST")

    def test_market_data_client_explains_provider_authentication_errors(self):
        client = TwelveDataClient(api_key="server-side-test-key")
        unauthorized = HTTPError(
            "https://api.twelvedata.com/quote", 401, "Unauthorized", None, None
        )
        with patch("market_data.urlopen", side_effect=unauthorized):
            with self.assertRaisesRegex(MarketDataError, "rejected the API key"):
                client.get_quote("AAPL", force_refresh=True)

    def test_watchlist_is_private_and_logged_as_account_activity(self):
        first_client = self.client
        self.create_account(first_client, "First User", "first@example.test")
        self.complete_profile(first_client)

        marketplace = first_client.get("/marketplace")
        first_client.post(
            "/favorites/AAPL",
            data={
                "csrf_token": self.csrf_token(marketplace),
                "next": "/favorites",
            },
            follow_redirects=True,
        )
        first_favorites = first_client.get("/favorites")
        self.assertIn(b"AAPL", first_favorites.data)
        self.assertIn(b"My watchlist", first_favorites.data)
        first_activity = first_client.get("/activity")
        self.assertIn(b"Added AAPL to watchlist", first_activity.data)

        second_client = self.app.test_client()
        self.create_account(second_client, "Second User", "second@example.test")
        self.complete_profile(second_client)
        self.assertNotIn(b"AAPL", second_client.get("/favorites").data)
        self.assertNotIn(
            b"Added AAPL to watchlist",
            second_client.get("/activity").data,
        )

        detail = first_client.get("/companies/AAPL", follow_redirects=True)
        remove = first_client.post(
            "/favorites/AAPL",
            data={
                "csrf_token": self.csrf_token(detail),
                "next": "/favorites",
            },
            follow_redirects=True,
        )
        self.assertIn(b"You have no saved instruments yet.", remove.data)
        self.assertIn(
            b"Removed AAPL from watchlist",
            first_client.get("/activity").data,
        )

    def test_favorite_changes_require_valid_csrf(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)
        response = self.client.post("/favorites/AAPL", data={"csrf_token": "invalid"})
        self.assertEqual(response.status_code, 400)

    def test_login_logout_and_csrf_protection(self):
        self.create_account(self.client, "Demo User", "demo@example.test")
        self.complete_profile(self.client)
        logout_page = self.client.get("/dashboard")
        token = self.csrf_token(logout_page)
        response = self.client.post("/logout", data={"csrf_token": "invalid"})
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/logout", data={"csrf_token": token})
        self.assertEqual(response.status_code, 302)

        login_page = self.client.get("/login")
        response = self.client.post(
            "/login",
            data={
                "csrf_token": self.csrf_token(login_page),
                "email": "demo@example.test",
                "password": "Demo-password-123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Welcome back", response.data)


if __name__ == "__main__":
    unittest.main()
