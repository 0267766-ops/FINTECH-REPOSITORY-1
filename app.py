from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from functools import wraps
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)
from markupsafe import Markup
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash

from market_data import (
    INDEX_INSTRUMENTS,
    IllustrativeMarketDataClient,
    MARKET_CATEGORIES,
    TIME_RANGES,
    MarketDataError,
    TwelveDataClient,
)


ROOT = Path(__file__).resolve().parent
DEFAULT_DATABASE = ROOT / "valora.db"
ASSET_SYMBOL_PATTERN = re.compile(r"^[A-Za-z0-9.^/_:-]{1,32}$")
load_dotenv(ROOT / ".env")

MARKETPLACE_PORTFOLIOS = {
    "conservative": {
        "name": "Conservative",
        "risk": "Lower risk",
        "allocation": (
            ("Fixed-income category", 70),
            ("Diversified equity category", 20),
            ("Liquidity category", 10),
        ),
        "minimum_cents": 100000,
        "horizon": "1-3 years (classroom assumption)",
        "description": "A mix with a larger fixed-income share.",
    },
    "moderate": {
        "name": "Moderate",
        "risk": "Moderate risk",
        "allocation": (
            ("Fixed-income category", 50),
            ("Diversified equity category", 40),
            ("Liquidity category", 10),
        ),
        "minimum_cents": 100000,
        "horizon": "3-7 years (classroom assumption)",
        "description": "A mix balancing fixed-income and equity categories.",
    },
    "aggressive": {
        "name": "Aggressive",
        "risk": "Higher risk",
        "allocation": (
            ("Fixed-income category", 20),
            ("Diversified equity category", 70),
            ("Liquidity category", 10),
        ),
        "minimum_cents": 100000,
        "horizon": "7+ years (classroom assumption)",
        "description": "A mix with a larger diversified-equity share.",
    },
    "international": {
        "name": "International",
        "risk": "Varies by allocation",
        "allocation": (
            ("International equity category", 60),
            ("International fixed-income category", 30),
            ("Liquidity category", 10),
        ),
        "minimum_cents": 100000,
        "horizon": "5+ years (classroom assumption)",
        "description": "An allocation across broad international categories.",
    },
}

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    privacy_consent_at TEXT,
    terms_consent_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS password_reset_attempts (
    attempt_key TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_user
    ON password_reset_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_password_reset_attempts_key_created
    ON password_reset_attempts(attempt_key, created_at);

CREATE TABLE IF NOT EXISTS financial_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    monthly_income_cents INTEGER NOT NULL,
    starting_balance_cents INTEGER NOT NULL,
    objective TEXT NOT NULL,
    horizon_years INTEGER NOT NULL,
    decline_response TEXT NOT NULL,
    experience TEXT NOT NULL,
    investor_profile TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS financial_details (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    monthly_expenses_cents INTEGER,
    total_debt_cents INTEGER,
    monthly_net_income_cents INTEGER,
    monthly_savings_cents INTEGER,
    monthly_debt_payments_cents INTEGER,
    liquid_savings_cents INTEGER,
    total_liabilities_cents INTEGER,
    total_assets_cents INTEGER,
    age INTEGER,
    employment_status TEXT,
    occupation TEXT,
    income_stability TEXT,
    income_sources TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS portfolios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    investor_profile TEXT NOT NULL,
    starting_balance_cents INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    allocation_percent INTEGER NOT NULL,
    rationale TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    description TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    month_index INTEGER NOT NULL,
    value_cents INTEGER NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 1,
    UNIQUE (portfolio_id, month_index)
);

CREATE TABLE IF NOT EXISTS favorites (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    ticker TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, ticker)
);

CREATE TABLE IF NOT EXISTS user_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


BASE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#173b32">
  <title>{{ page_title }} | VALORA</title>
  <style>
    :root {
      color-scheme: light;
      --forest: #173b32;
      --ivory: #f3f0e7;
      --champagne: #c7b58a;
      --sage: #a7b5a2;
      --charcoal: #252a27;
      --white: #fff;
      --muted: #65716a;
      --line: #dedfd6;
      --danger: #8d392f;
      --radius: 16px;
      font-family: Inter, "Segoe UI", Arial, sans-serif;
      color: var(--ivory);
      background: var(--forest);
    }
    * { box-sizing: border-box; }
    body { margin: 0; min-width: 320px; background: var(--forest); color: var(--ivory); }
    a { color: inherit; }
    button, input, select { font: inherit; }
    .shell { width: min(1120px, calc(100% - 40px)); margin: 0 auto; }
    .topbar { background: var(--forest); border-bottom: 1px solid #456157; }
    .nav { min-height: 76px; display: flex; align-items: center; justify-content: space-between; gap: 24px; }
    .wordmark { color: var(--ivory); font-weight: 750; letter-spacing: .19em; text-decoration: none; }
    .nav-links { display: flex; align-items: center; flex-wrap: wrap; gap: 22px; }
    .nav-links a, .nav-links button { color: var(--ivory); background: none; border: 0; padding: 8px 0; text-decoration: none; font-size: .9rem; cursor: pointer; }
    .nav-links a:hover, .nav-links button:hover { color: var(--champagne); text-decoration: underline; text-underline-offset: 5px; }
    .nav-links .nav-cta { padding: 11px 16px; border-radius: 999px; background: var(--ivory); color: var(--forest); text-decoration: none; }
    main { min-height: calc(100vh - 150px); padding: 42px 0 64px; }
    .hero { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(240px, .8fr); gap: 50px; align-items: center; padding: 68px 0 78px; }
    .eyebrow { color: #d6c69d; text-transform: uppercase; letter-spacing: .14em; font-size: .72rem; font-weight: 700; }
    h1, .editorial { font-family: "DM Serif Display", Georgia, serif; font-weight: 400; }
    h1 { font-size: clamp(2.65rem, 5vw, 4.65rem); line-height: 1.04; letter-spacing: -.035em; margin: 14px 0 20px; color: var(--ivory); }
    h2 { font-size: clamp(1.35rem, 2.8vw, 2rem); color: var(--ivory); margin: 0 0 14px; }
    h3 { color: var(--forest); margin: 0 0 10px; }
    p { line-height: 1.7; }
    .lead { max-width: 600px; color: #d6dfd8; font-size: 1.05rem; }
    .hero-panel, .card, .form-card { background: var(--ivory); color: var(--charcoal); }
    .hero-panel { border: 1px solid var(--line); border-radius: 22px; padding: 26px; box-shadow: 0 18px 55px #00000020; }
    .hero-panel h2, .card h2, .form-card h2 { color: var(--forest); }
    .hero-mark { width: 52px; height: 52px; display: grid; place-items: center; border: 1px solid var(--champagne); border-radius: 50%; color: var(--forest); font-family: Georgia, serif; font-size: 1.6rem; }
    .hero-panel blockquote { margin: 22px 0 8px; color: var(--forest); font: 1.55rem/1.35 Georgia, serif; }
    .muted, .small { color: #c6d1c9; }
    .hero-panel .muted, .hero-panel .small, .card .muted, .card .small, .form-card .muted, .form-card .small { color: var(--muted); }
    .small { font-size: .84rem; line-height: 1.6; }
    .section { padding: 34px 0; }
    .three-grid, .metric-grid, .allocation-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }
    .card { border: 1px solid var(--line); border-radius: var(--radius); padding: 22px; }
    .step-number { color: #746342; font-size: .78rem; font-weight: 700; letter-spacing: .12em; }
    .button { display: inline-flex; align-items: center; justify-content: center; border: 0; border-radius: 999px; padding: 13px 20px; background: var(--ivory); color: var(--forest); font-weight: 650; text-decoration: none; cursor: pointer; }
    .button:hover { background: #ded8c9; }
    .button.secondary { background: transparent; color: var(--ivory); border: 1px solid var(--ivory); }
    .card .button { background: var(--forest); color: var(--ivory); }
    .card .button:hover { background: #244a40; }
    .card .button.secondary { background: transparent; color: var(--forest); border-color: var(--forest); }
    .button-row { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 24px; }
    .form-wrap { width: min(650px, 100%); margin: 14px auto; }
    .form-card { border: 1px solid var(--line); border-radius: 20px; padding: clamp(22px, 5vw, 38px); }
    .signup-card { width: min(100%, 560px); margin: 0 auto; box-shadow: 0 22px 65px #071b2b20; }
    .signup-heading { display: flex; align-items: flex-start; gap: 16px; margin-bottom: 24px; }
    .signup-shield { width: 46px; height: 46px; flex: 0 0 46px; display: grid; place-items: center; border-radius: 14px; background: #e8eee9; color: var(--forest); }
    .signup-shield svg, .security-message svg { width: 23px; height: 23px; }
    .signup-heading h1 { margin: 5px 0 6px; color: #17283b; font-size: clamp(2rem, 8vw, 2.65rem) !important; }
    .signup-heading p { margin: 0; color: var(--muted); }
    .password-control { display: flex; align-items: center; border: 1px solid #b9c0b7; border-radius: 10px; background: var(--white); overflow: hidden; }
    .password-control:focus-within { outline: 3px solid #c7b58a; outline-offset: 2px; }
    .password-control input { min-width: 0; border: 0; outline: 0; box-shadow: none; }
    .password-control input:focus { outline: 0; }
    .password-toggle { border: 0; padding: 10px 13px; background: transparent; color: #26443a; font-size: .84rem; font-weight: 700; cursor: pointer; }
    .password-strength { margin: 8px 0 14px; }
    .strength-heading { display: flex; justify-content: space-between; gap: 12px; color: var(--muted); font-size: .82rem; }
    .strength-heading strong { color: #65716a; }
    .strength-bars { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 8px; }
    .strength-bars span { height: 5px; border-radius: 99px; background: #e1e4df; transition: background-color .18s ease; }
    .password-strength[data-strength="weak"] .strength-bars span:first-child { background: #bd6257; }
    .password-strength[data-strength="medium"] .strength-bars span:nth-child(-n+2) { background: #c39b4b; }
    .password-strength[data-strength="strong"] .strength-bars span { background: #39805f; }
    .password-checklist { display: grid; gap: 9px; margin: 12px 0 20px; padding: 14px 16px; border: 1px solid var(--line); border-radius: 12px; background: #fbfcfa; list-style: none; }
    .password-checklist li { display: flex; align-items: center; gap: 10px; color: #66716b; font-size: .88rem; }
    .password-checklist .requirement-icon { width: 19px; height: 19px; flex: 0 0 19px; display: grid; place-items: center; border: 1px solid #b9c0b7; border-radius: 50%; color: transparent; font-size: .75rem; font-weight: 800; }
    .password-checklist li.met { color: #286547; }
    .password-checklist li.met .requirement-icon { border-color: #39805f; background: #39805f; color: #fff; }
    .password-match { min-height: 1.3em; margin: -7px 0 16px; color: var(--muted); font-size: .82rem; }
    .password-match.match { color: #286547; }
    .password-match.no-match { color: var(--danger); }
    .signup-consent { display: flex; align-items: flex-start; gap: 9px; margin: 14px 0; color: #394740; font-size: .86rem; line-height: 1.5; }
    .signup-consent input { flex: 0 0 auto; margin: 3px 0 0; accent-color: #286547; }
    .signup-consent a { color: #244b3b; font-weight: 650; }
    .signup-submit { width: 100%; background: #173b32; color: #fff; }
    .signup-submit:disabled { background: #abb5af; color: #f7f8f6; cursor: not-allowed; }
    .security-message { display: flex; align-items: center; justify-content: center; gap: 9px; margin: 19px 0 0; color: #506357; font-size: .84rem; text-align: center; }
    .security-message svg { color: #39805f; }
    .form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
    .field { display: grid; gap: 7px; margin-bottom: 17px; }
    .field.full { grid-column: 1 / -1; }
    label { color: var(--charcoal); font-weight: 650; font-size: .91rem; }
    input, select { width: 100%; min-height: 46px; border: 1px solid #b9c0b7; border-radius: 9px; background: var(--white); color: var(--charcoal); padding: 10px 12px; }
    input[type="checkbox"] { width: auto; min-height: auto; margin: 0 7px 0 0; vertical-align: middle; }
    input:focus, select:focus, button:focus-visible, a:focus-visible { outline: 3px solid #c7b58a; outline-offset: 2px; }
    .hint { margin: 0; color: var(--muted); font-size: .81rem; line-height: 1.5; }
    .alert { padding: 13px 16px; margin: 16px 0; border-radius: 10px; background: #f8e9e6; border: 1px solid #d5aaa2; color: var(--danger); }
    .alert.success { background: #e8eee6; border-color: var(--sage); color: var(--forest); }
    .dashboard-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 20px; margin-bottom: 28px; }
    .metric { min-height: 125px; }
    .metric-label { color: var(--muted); font-size: .85rem; }
    .metric-value { margin: 10px 0 6px; color: var(--forest); font-size: clamp(1.45rem, 2.5vw, 2rem); font-weight: 650; }
    .chart { display: flex; align-items: end; gap: 9px; height: 180px; margin: 26px 0 8px; padding: 12px 6px 0; border-bottom: 1px solid var(--line); }
    .chart-column { display: flex; flex: 1; height: 100%; flex-direction: column; justify-content: end; align-items: center; gap: 8px; }
    .chart-bar { width: min(38px, 68%); min-height: 4px; background: var(--forest); border-radius: 5px 5px 0 0; }
    .chart-label { color: var(--muted); font-size: .72rem; }
    .financial-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
    .financial-fact { padding: 16px; border-radius: 12px; background: #fff; border: 1px solid var(--line); }
    .financial-fact dt { color: var(--muted); font-size: .82rem; }
    .financial-fact dd { margin: 8px 0 0; color: var(--forest); font-weight: 650; }
    .cashflow-row { display: grid; grid-template-columns: 110px 1fr auto; align-items: center; gap: 12px; margin: 14px 0; }
    .cashflow-track { height: 12px; border-radius: 99px; overflow: hidden; background: #e8e9e2; }
    .cashflow-fill { height: 100%; background: var(--forest); border-radius: inherit; }
    .cashflow-fill.expense { background: #b19d70; }
    .donut-wrap { display: flex; align-items: center; gap: 22px; flex-wrap: wrap; }
    .donut { width: 150px; height: 150px; flex: 0 0 150px; display: grid; place-items: center; border-radius: 50%; position: relative; }
    .donut::after { content: ""; width: 92px; height: 92px; border-radius: 50%; background: var(--ivory); position: absolute; }
    .donut-label { position: relative; z-index: 1; text-align: center; color: var(--forest); font-weight: 700; }
    .legend { display: grid; gap: 9px; }
    .legend-item { display: flex; align-items: center; gap: 8px; }
    .legend-swatch { width: 11px; height: 11px; border-radius: 50%; background: var(--forest); }
    .legend-swatch.debt { background: #b19d70; }
    .legend-swatch.savings { background: var(--champagne); }
    .legend-swatch.unallocated { background: #e8e9e2; border: 1px solid var(--line); }
    .allocation-row { display: grid; grid-template-columns: 1fr auto; gap: 6px 12px; margin: 16px 0; }
    .allocation-track { grid-column: 1 / -1; height: 8px; overflow: hidden; border-radius: 99px; background: #e8e9e2; }
    .allocation-track span { display: block; height: 100%; background: var(--forest); }
    .recommendation-suitable { border-top: 4px solid #397350; }
    .recommendation-warning { border-top: 4px solid #b19d70; }
    .allocation-row:nth-of-type(2) .allocation-track span { background: #738774; }
    .allocation-row:nth-of-type(3) .allocation-track span { background: #b19d70; }
    .badge { display: inline-flex; padding: 7px 10px; border-radius: 99px; background: #e8eee6; color: var(--forest); font-size: .78rem; font-weight: 700; }
    .notice { border-left: 3px solid var(--champagne); background: #f8f6f0; padding: 13px 16px; color: #47544c; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; }
    th, td { padding: 13px 12px; border-bottom: 1px solid var(--line); text-align: left; }
    th { color: var(--muted); font-size: .8rem; font-weight: 650; }
    footer { border-top: 1px solid #456157; padding: 24px 0; color: #c6d1c9; font-size: .82rem; }
    .footer-row { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 10px 24px; }
    @media (max-width: 760px) {
      .hero { grid-template-columns: 1fr; gap: 26px; padding: 38px 0; }
      .nav { align-items: flex-start; flex-direction: column; padding: 16px 0; gap: 10px; }
      .nav-links { gap: 12px 18px; }
      .three-grid, .metric-grid, .allocation-grid { grid-template-columns: 1fr; }
      .financial-facts { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .dashboard-head { flex-direction: column; }
    }
    @media (max-width: 500px) { .shell { width: min(100% - 28px, 1120px); } .form-grid, .financial-facts { grid-template-columns: 1fr; } .field.full { grid-column: auto; } main { padding-top: 26px; } .cashflow-row { grid-template-columns: 90px 1fr; } .cashflow-row strong { grid-column: 2; } }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="shell nav">
      <a class="wordmark" href="{{ url_for('home') }}" aria-label="VALORA home">VALORA</a>
      <nav class="nav-links" aria-label="Main navigation">
        {% if current_user %}
          <a href="{{ url_for('dashboard') }}">Overview</a>
          <a href="{{ url_for('marketplace') }}">Investments</a>
          <a href="{{ url_for('premium') }}">Premium</a>
          <a href="{{ url_for('my_portfolio') }}">My Portfolio</a>
          <a href="{{ url_for('activity') }}">Activity</a>
          <a href="{{ url_for('profile') }}">My Profile</a>
          <form method="post" action="{{ url_for('logout') }}" style="margin:0">
            <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
            <button type="submit">Sign out</button>
          </form>
        {% else %}
          <a href="{{ url_for('home') }}#how-it-works">How it works</a>
          <a href="{{ url_for('premium') }}">Premium</a>
          <a href="{{ url_for('login') }}">Sign in</a>
          <a class="nav-cta" href="{{ url_for('signup') }}">Get started</a>
        {% endif %}
      </nav>
    </div>
  </header>
  <main class="shell">
    {% with messages = get_flashed_messages(with_categories=true) %}
      {% if messages %}
        <div aria-live="polite">
          {% for category, message in messages %}
            <div class="alert {{ 'success' if category == 'success' else '' }}" role="status">{{ message }}</div>
          {% endfor %}
        </div>
      {% endif %}
    {% endwith %}
    {{ content }}
  </main>
  <footer>
    <div class="shell footer-row">
      <span class="wordmark">VALORA</span>
      <span>Academic prototype · Live market data is not connected.</span>
    </div>
  </footer>
</body>
</html>"""


HOME_TEMPLATE = """
<section class="hero">
  <div>
    <div class="eyebrow">Digital wealth management | Mexico</div>
    <h1>Your future,<br>thoughtfully invested.</h1>
    <p class="lead">A clearer way to understand your money and explore an investment approach connected to your goals, time horizon and comfort with risk.</p>
    <article class="card" style="margin-top:18px; max-width:760px">
      <div class="eyebrow">Profile before prescription</div>
      <h2 style="font-size:1.35rem; margin:8px 0">Know the investor before suggesting the portfolio.</h2>
      <p class="small">VALORA turns the information you provide into a clear financial view and a personalized allocation designed around your goals.</p>
    </article>
    <div class="button-row">
      <a class="button" href="{{ url_for('signup') }}">Start with your goals</a>
      <a class="button secondary" href="#how-it-works">How VALORA works</a>
    </div>
  </div>
  <aside class="hero-panel">
    <div class="hero-mark" aria-hidden="true">V</div>
    <blockquote>"Clarity that compounds."</blockquote>
    <p class="small">Understand your profile first. Then explore why a portfolio approach matches the answers you shared.</p>
  </aside>
</section>
<section id="how-it-works" class="section">
  <div class="eyebrow">A considered first step</div>
  <h2>Understand before you invest.</h2>
  <div class="three-grid">
    <article class="card"><span class="step-number">01 | YOUR PROFILE</span><h3>Start with what matters</h3><p class="small">Share an objective, an investment horizon and how you might react to a temporary decline.</p></article>
    <article class="card"><span class="step-number">02 | YOUR APPROACH</span><h3>See the reasoning</h3><p class="small">Explore a transparent, rules-based investor profile and a category-level allocation.</p></article>
    <article class="card"><span class="step-number">03 | YOUR DASHBOARD</span><h3>Follow your progress</h3><p class="small">Review your financial overview, portfolio approach, and account activity in one place.</p></article>
  </div>
</section>
"""

PREMIUM_TEMPLATE = """
<section class="hero">
  <div>
    <div class="eyebrow">VALORA | financial education first</div>
    <h1>Your financial future,<br>on your terms.</h1>
    <p class="lead">Get personalized investment guidance designed around your goals, timeline, and budget.</p>
    <p class="lead"><strong>Start for free. Upgrade when you're ready.</strong></p>
    <div class="button-row">
      <a class="button" href="#free-plan">Explore the free plan</a>
      <a class="button secondary" href="#premium-plan">Explore Premium</a>
    </div>
  </div>
  <aside class="hero-panel">
    <div class="eyebrow">Your money, your control</div>
    <blockquote>Guidance, not guesswork.</blockquote>
    <p class="small">VALORA provides the insight and tools. You stay in control of every investment decision.</p>
  </aside>
</section>
<section id="free-plan" class="section">
  <div class="eyebrow">Free Plan | $0 MXN</div>
  <h2>Build a confident foundation.</h2>
  <div class="card">
    <ul>
      <li>Personalized guidance based on your financial goals.</li>
      <li>Easy-to-understand investment options and risk explanations.</li>
      <li>Insights to help you make more informed financial decisions.</li>
    </ul>
  </div>
</section>
<section id="premium-plan" class="section">
  <div class="eyebrow">VALORA Premium | $129 MXN/month</div>
  <h2>More insight. More momentum.</h2>
  <article class="card">
    <p class="lead" style="color:var(--charcoal)">Take a more complete approach to your financial goals with enhanced Premium tools and deeper personalized insights.</p>
    <ul>
      <li>Access to exclusive Premium features.</li>
      <li>More personalized financial insights.</li>
      <li>Enhanced tools to track your progress and financial goals.</li>
      <li>A more complete experience to help you invest with confidence.</li>
    </ul>
    <h3><strong>No management fees. No percentage charged on your investments.</strong></h3>
    <p>Your money stays yours. VALORA provides the guidance and tools; you stay in control of your investments.</p>
    <a class="button" href="{{ url_for('premium_checkout') }}">Proceed to Premium checkout</a>
    <p class="small">Checkout is not connected to a payment provider.</p>
  </article>
</section>
"""


PREMIUM_CHECKOUT_TEMPLATE = """
<section class="form-wrap">
  <div class="form-card">
    <div class="eyebrow">Demo checkout | no payment is processed</div>
    <h1>Upgrade to Premium</h1>
    <p class="lead">$129 MXN/month</p>
    {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}
    {% if success %}
      <div class="alert success" role="status">
        <strong>Demo upgrade complete.</strong><br>
        No charge was made. You used the demonstration checkout successfully.
      </div>
      <a class="button" href="{{ url_for('premium') }}">Return to Premium</a>
    {% else %}
      <form method="post" action="{{ url_for('premium_checkout') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
        <div class="form-grid">
          <div class="field"><label for="name">Name</label><input id="name" name="name" maxlength="80" required value="{{ values.name }}"></div>
          <div class="field"><label for="email">Email</label><input id="email" name="email" type="email" maxlength="254" required value="{{ values.email }}"></div>
          <div class="field full"><label for="card_number">Demo card number</label><input id="card_number" name="card_number" inputmode="numeric" maxlength="19" placeholder="4242 4242 4242 4242" required><p class="hint">Use only the demonstration number shown here. Do not enter a real card.</p></div>
          <div class="field"><label for="expiration">Demo expiration</label><input id="expiration" name="expiration" maxlength="5" placeholder="12/30" required></div>
          <div class="field"><label for="cvc">Demo CVC</label><input id="cvc" name="cvc" maxlength="3" inputmode="numeric" placeholder="123" required></div>
        </div>
        <button class="button" type="submit">Complete demo checkout</button>
      </form>
      <p class="notice small">This prototype does not connect to a payment provider, charge money, store card details, or create a subscription. Use fictional information only.</p>
    {% endif %}
  </div>
</section>
"""


SIGNUP_TEMPLATE = """
<section class="form-wrap">
  <div class="form-card signup-card">
    <div class="signup-heading">
      <div class="signup-shield" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 19 6v5c0 4.7-3 8-7 10-4-2-7-5.3-7-10V6l7-3Z"/><path d="m9 12 2 2 4-4"/></svg>
      </div>
      <div>
        <div class="eyebrow">VALORA | secure account</div>
        <h1>Create your account</h1>
        <p>Start with a password only you know.</p>
      </div>
    </div>
    {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}
    <form method="post" action="{{ url_for('signup') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="name">Name</label><input id="name" name="name" autocomplete="name" maxlength="80" required value="{{ values.name }}"></div>
      <div class="field"><label for="email">Email</label><input id="email" name="email" type="email" autocomplete="email" maxlength="254" required value="{{ values.email }}"></div>
      <div class="field">
        <label for="password">Password</label>
        <div class="password-control">
          <input id="password" name="password" type="password" autocomplete="new-password" required aria-describedby="password-strength password-requirements">
          <button class="password-toggle" type="button" data-password-toggle="password" aria-label="Show password" aria-pressed="false">Show</button>
        </div>
      </div>
      <div class="password-strength" id="password-strength" data-strength="weak" aria-live="polite">
        <div class="strength-heading"><span>Password strength</span><strong id="password-strength-label">Weak</strong></div>
        <div class="strength-bars" aria-hidden="true"><span></span><span></span><span></span></div>
      </div>
      <ul class="password-checklist" id="password-requirements" aria-label="Password requirements">
        <li data-requirement="length"><span class="requirement-icon" aria-hidden="true">✓</span>At least 12 characters</li>
        <li data-requirement="uppercase"><span class="requirement-icon" aria-hidden="true">✓</span>One uppercase letter</li>
        <li data-requirement="lowercase"><span class="requirement-icon" aria-hidden="true">✓</span>One lowercase letter</li>
        <li data-requirement="number"><span class="requirement-icon" aria-hidden="true">✓</span>One number</li>
        <li data-requirement="special"><span class="requirement-icon" aria-hidden="true">✓</span>One special character</li>
      </ul>
      <div class="field">
        <label for="confirm_password">Confirm password</label>
        <div class="password-control">
          <input id="confirm_password" name="confirm_password" type="password" autocomplete="new-password" required>
          <button class="password-toggle" type="button" data-password-toggle="confirm_password" aria-label="Show confirmation password" aria-pressed="false">Show</button>
        </div>
        <p class="password-match" id="password-match" aria-live="polite"></p>
      </div>
      <label class="signup-consent"><input type="checkbox" name="privacy_consent" value="yes" required {{ 'checked' if values.privacy_consent else '' }}> <span>I have read and agree to the <a href="{{ url_for('privacy_notice') }}" target="_blank" rel="noopener">Privacy Notice</a>.</span></label>
      <label class="signup-consent"><input type="checkbox" name="terms_consent" value="yes" required {{ 'checked' if values.terms_consent else '' }}> <span>I have read and agree to the <a href="{{ url_for('terms_of_use') }}" target="_blank" rel="noopener">Terms of Use</a>.</span></label>
      <button class="button signup-submit" id="create-account-button" type="submit" disabled>Create account</button>
    </form>
    <p class="security-message">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3 19 6v5c0 4.7-3 8-7 10-4-2-7-5.3-7-10V6l7-3Z"/><path d="m9 12 2 2 4-4"/></svg>
      <span>Your security matters. Your password is securely hashed and protected.</span>
    </p>
    <p class="small" style="text-align:center; margin-top:18px">Already have an account? <a href="{{ url_for('login') }}">Sign in</a></p>
  </div>
</section>
<script>
  (() => {
    const form = document.querySelector('.signup-card form');
    const password = document.getElementById('password');
    const confirmation = document.getElementById('confirm_password');
    const strength = document.getElementById('password-strength');
    const strengthLabel = document.getElementById('password-strength-label');
    const matchMessage = document.getElementById('password-match');
    const submitButton = document.getElementById('create-account-button');
    const privacyConsent = form.elements.privacy_consent;
    const termsConsent = form.elements.terms_consent;
    const requirements = {
      length: value => value.length >= 12,
      uppercase: value => /[A-Z]/.test(value),
      lowercase: value => /[a-z]/.test(value),
      number: value => /[0-9]/.test(value),
      special: value => /[^A-Za-z0-9]/.test(value)
    };

    document.querySelectorAll('[data-password-toggle]').forEach(toggle => {
      toggle.addEventListener('click', () => {
        const input = document.getElementById(toggle.dataset.passwordToggle);
        const isVisible = input.type === 'text';
        input.type = isVisible ? 'password' : 'text';
        toggle.textContent = isVisible ? 'Show' : 'Hide';
        toggle.setAttribute('aria-pressed', String(!isVisible));
        toggle.setAttribute('aria-label', `${isVisible ? 'Show' : 'Hide'} ${input.id === 'password' ? 'password' : 'confirmation password'}`);
      });
    });

    const updatePasswordState = () => {
      const currentPassword = password.value;
      const checks = Object.entries(requirements).map(([name, check]) => {
        const passes = check(currentPassword);
        const item = document.querySelector(`[data-requirement="${name}"]`);
        item.classList.toggle('met', passes);
        item.setAttribute('aria-label', `${passes ? 'Met' : 'Not met'}: ${item.textContent.trim()}`);
        return passes;
      });
      const passedCount = checks.filter(Boolean).length;
      const strengthValue = passedCount === 5 ? 'strong' : passedCount >= 3 ? 'medium' : 'weak';
      const strengthText = strengthValue.charAt(0).toUpperCase() + strengthValue.slice(1);
      strength.dataset.strength = strengthValue;
      strengthLabel.textContent = strengthText;

      const matches = confirmation.value.length > 0 && currentPassword === confirmation.value;
      matchMessage.textContent = confirmation.value ? (matches ? 'Passwords match.' : 'Passwords do not match.') : '';
      matchMessage.classList.toggle('match', matches);
      matchMessage.classList.toggle('no-match', confirmation.value.length > 0 && !matches);
      submitButton.disabled = !checks.every(Boolean) || !matches || !privacyConsent.checked || !termsConsent.checked;
    };

    password.addEventListener('input', updatePasswordState);
    confirmation.addEventListener('input', updatePasswordState);
    privacyConsent.addEventListener('change', updatePasswordState);
    termsConsent.addEventListener('change', updatePasswordState);
    updatePasswordState();
  })();
</script>
"""

PRIVACY_TEMPLATE = """
<section class="section">
  <div class="eyebrow">Academic prototype | draft disclosure | English legal summary</div>
  <h1>Privacy Notice</h1>
  <div class="card">
    <h2>Responsible party, purpose, and scope</h2>
    <p>This academic prototype is not a commercial financial service or a data-processing entity holding a validated responsible-party record. It processes the name, email address, password hash, timestamped privacy and terms consents, questionnaire answers, optional financial details, favorites, simulated activity, and password-recovery token hashes and request limits. When configured, an email provider delivers password-reset links to the account address. Use fictional information only.</p>
    <h2>Constitutional and statutory basis</h2>
    <p>Mexican law protects privacy and personal data under Political Constitution of the United States of Mexico, Articles 16 and 6. Article 16 recognizes the protection of personal data in possession of private persons and the right to access, rectify, cancel, and oppose processing, subject to law. Article 6 supports access to information while requiring protection of personal data, and Article 7 protects the privacy of correspondence and communications. This notice is also drafted in light of the Federal Law on Protection of Personal Data Held by Private Parties (“LFPDPPP”) and the Law to Regulate Financial Technology Institutions (“Fintech Law”), published in 2018 and applicable only to regulated or authorized activities.</p>
    <h2>Data subjects' rights and obligations</h2>
    <p>For a real service, each person retains the rights to: be informed of the purposes of processing; access and obtain a copy of information; rectify inaccurate or incomplete data; cancel information when the processing basis ends or the purpose ceases; and oppose processing for legitimate reasons or for commercial communications. These rights are commonly referred to as ARCO rights. Requests should identify the data subject, specify the right sought, and provide supporting evidence. A real responsible party must acknowledge, verify identity, respond within the applicable statutory period, and explain any lawful restriction or refusal.</p>
    <h2>Security duties</h2>
    <p>A production responsible party must maintain administrative, technical, and physical safeguards proportionate to the risk; restrict access to authorized personnel; record access; use strong password hashing and encrypted connections; report and document security incidents; and retain, anonymize, or delete data only according to a documented purpose and retention schedule. VALORA currently provides an educational prototype and must not be represented as having implemented a certified privacy, cybersecurity, or retention program.</p>
    <h2>Storage and sharing</h2>
    <p>Account and profile records, hashed reset tokens, and short-lived reset-request limits are stored in a local SQLite database. If recovery email is enabled, the configured SMTP provider receives the account email address and one-time reset link. The hosting provider and project team must define access control, backup retention, deletion, and incident procedures before real use. VALORA does not connect to a bank, brokerage, payment network, or live market-data service and does not sell or transfer financial data through this prototype. It does not process payments or execute investments.</p>
    <h2>Your choices</h2>
    <p>Do not enter payment credentials, identity documents, passwords you use elsewhere, or real financial information. This app is not designed for sensitive production data. Separate consent is required at registration for this notice and the Terms of Use; consent timestamps are stored for the academic record.</p>
    <h2>Draft status and legal review</h2>
    <p>This English-language draft is not a legal opinion or a substitute for the responsible-party notice required for a real launch. Before collecting real data, the project team must identify a responsible party and address, define purposes and transfer conditions, retention periods, security measures, ARCO procedures, privacy officer or contact details, consent mechanisms, and applicable Fintech Law or sector obligations. Mexican legal counsel should complete this review.</p>
    <h2>Anti-fraud and netiquette recommendations</h2>
    <ul>
      <li>Never share your password, reset link, OTP, bank card, CURP, tax identifier, or identity document through chat or email. Reset links are sent only to the account email and must not be forwarded.</li>
      <li>Check that the address uses the official VALORA domain or approved local address; do not follow shortened or unexpected links.</li>
      <li>VALORA will never ask you to move money, share an OTP, or guarantee investment returns.</li>
      <li>Use a unique password and enable additional authentication when available.</li>
      <li>Do not enter or upload real documents, statements, balances, or personal identifiers for academic use.</li>
      <li>Use respectful, accurate communication and verify information before forwarding screenshots or account details.</li>
      <li>Report suspected impersonation, account misuse, or fraudulent activity through an approved course or institutional channel.</li>
    </ul>
  </div>
</section>
"""

TERMS_TEMPLATE = """
<section class="section">
  <div class="eyebrow">Academic prototype | draft disclosure</div>
  <h1>Terms of Use</h1>
  <div class="card">
    <h2>Educational simulation only</h2>
    <p>VALORA is a student academic prototype. Its profiles, portfolio categories, balances, activity, and performance data are simulated. The app does not open investment accounts, hold or transfer funds, execute trades, or provide individualized financial, legal, or tax advice.</p>
    <h2>No offer or promised result</h2>
    <p>Nothing in the prototype is an offer, recommendation, forecast, or promise of return. Any proposed fees, Premium features, and business-model scenarios are unvalidated educational assumptions, not an available service or an agreement to provide one.</p>
    <h2>Use fictional information</h2>
    <p>Use invented details and do not enter payment credentials, identity documents, or real financial information. The prototype is not designed for production use or sensitive data.</p>
    <h2>Limits</h2>
    <p>This draft is for an academic prototype and is not a substitute for reviewed legal terms. The project team must obtain legal and regulatory review before offering any real service.</p>
  </div>
</section>
"""


LOGIN_TEMPLATE = """
<section class="form-wrap">
  <div class="form-card">
    <div class="eyebrow">Welcome back</div>
    <h1 style="font-size:2.55rem">Sign in to VALORA.</h1>
    {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}
    <form method="post" action="{{ url_for('login') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="email">Email</label><input id="email" name="email" type="email" autocomplete="email" required value="{{ values.email }}"></div>
      <div class="field"><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required></div>
      <button class="button" type="submit">Sign in</button>
    </form>
    <p class="small"><a href="{{ url_for('forgot_password') }}">Forgot your password?</a></p>
    <p class="small">New to VALORA? <a href="{{ url_for('signup') }}">Create an account</a></p>
  </div>
</section>
"""

FORGOT_PASSWORD_TEMPLATE = """
<section class="form-wrap">
  <div class="form-card">
    <div class="eyebrow">Account recovery</div>
    <h1 style="font-size:2.55rem">Reset your password.</h1>
    <p class="muted">Enter the email address on your account. If it exists, we'll send a one-time reset link.</p>
    {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}
    {% if message %}<div class="alert" role="status">{{ message }}</div>{% endif %}
    <form method="post" action="{{ url_for('forgot_password') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="email">Account email</label><input id="email" name="email" type="email" autocomplete="email" required maxlength="254" value="{{ email }}"></div>
      <button class="button" type="submit">Send reset link</button>
    </form>
    <p class="small"><a href="{{ url_for('login') }}">Back to sign in</a></p>
  </div>
</section>
"""

RESET_PASSWORD_TEMPLATE = """
<section class="form-wrap">
  <div class="form-card">
    <div class="eyebrow">Account recovery</div>
    <h1 style="font-size:2.55rem">Choose a new password.</h1>
    <p class="muted">Use at least 12 characters with uppercase, lowercase, a number, and a special character.</p>
    {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}
    {% if token_valid %}
    <form method="post" action="{{ url_for('reset_password', token=token) }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field"><label for="password">New password</label><input id="password" name="password" type="password" autocomplete="new-password" minlength="12" required></div>
      <div class="field"><label for="confirm_password">Confirm new password</label><input id="confirm_password" name="confirm_password" type="password" autocomplete="new-password" minlength="12" required></div>
      <button class="button" type="submit">Reset password</button>
    </form>
    {% endif %}
  </div>
</section>
"""


PROFILE_TEMPLATE = """
<section class="form-wrap">
  <div class="form-card">
    <div class="eyebrow">Step 1 of 2 | Your financial profile</div>
    <h1 style="font-size:2.55rem">What are you working toward?</h1>
    {% if error %}<div class="alert" role="alert">{{ error }}</div>{% endif %}
    <form method="post" action="{{ url_for('profile') }}">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="form-grid">
        <div class="field"><label for="monthly_income">Approximate monthly income (MXN)</label><input id="monthly_income" name="monthly_income" type="number" min="0" step="0.01" required value="{{ values.monthly_income }}"></div>
        <div class="field"><label for="starting_balance">Starting amount (MXN)</label><input id="starting_balance" name="starting_balance" type="number" min="0" step="0.01" required value="{{ values.starting_balance }}"></div>
        <div class="field full"><label for="objective">What is your main financial objective?</label><select id="objective" name="objective" required>
          {% for value, label in objectives %}<option value="{{ value }}" {{ 'selected' if values.objective == value else '' }}>{{ label }}</option>{% endfor %}
        </select></div>
        <div class="field"><label for="horizon_years">When might you need this money?</label><select id="horizon_years" name="horizon_years" required>
          {% for years in horizons %}<option value="{{ years }}" {{ 'selected' if values.horizon_years|string == years|string else '' }}>{{ years }} years</option>{% endfor %}
        </select></div>
        <div class="field"><label for="experience">How familiar are you with investing?</label><select id="experience" name="experience" required>
          {% for value, label in experiences %}<option value="{{ value }}" {{ 'selected' if values.experience == value else '' }}>{{ label }}</option>{% endfor %}
        </select></div>
        <div class="field full"><label for="decline_response">If the portfolio value fell by 10%, what would you most likely do?</label><select id="decline_response" name="decline_response" required>
          {% for value, label in decline_responses %}<option value="{{ value }}" {{ 'selected' if values.decline_response == value else '' }}>{{ label }}</option>{% endfor %}
        </select></div>
      </div>
      <button class="button" type="submit">See my financial profile</button>
    </form>
  </div>
</section>
"""


PROFILE_DASHBOARD_TEMPLATE = """
<section class="dashboard-head">
  <div>
    <div class="eyebrow">My profile | financial overview</div>
    <h1 style="font-size:2.65rem">Your financial picture, {{ user_name }}.</h1>
    <p class="muted">Based on your questionnaire answers and any additional details you chose to provide.</p>
  </div>
  <div>  <span class="badge">{{ investor_profile_label }}</span> <a class="button secondary" href="{{ url_for('profile', edit='1') }}">Edit questionnaire</a></div>
</section>
<section class="section metric-grid" aria-label="Investment assessment">
  <article class="card metric"><div class="metric-label">Risk classification</div><div class="metric-value">{{ risk_classification }}</div><p class="small">Tolerance answer: {{ risk_tolerance_label }}. Capacity is assessed separately.</p></article>
  <article class="card metric"><div class="metric-label">Investment horizon</div><div class="metric-value">{{ horizon_years }} years</div><p class="small">{{ objective_label }}</p></article>
  <article class="card metric"><div class="metric-label">Financial capacity</div><div class="metric-value">{{ capacity_label }}</div><p class="small">{{ capacity_explanation }}</p></article>
  <article class="card metric"><div class="metric-label">Capital available to invest</div><div class="metric-value">{{ format_mxn(available_capital_cents) }}</div><p class="small">Starting amount less any identified emergency-reserve shortfall.</p></article>
</section>
<section class="section card">
  <div class="eyebrow">Why VALORA assigned this profile</div>
  <h2>{{ investor_profile_label }}</h2>
  <p>{{ profile_explanation }}</p>
  <ul>{% for reason in assessment_reasons %}<li>{{ reason }}</li>{% endfor %}</ul>
  <p><strong>Main objective:</strong> {{ objective_label }}. <strong>Horizon:</strong> {{ horizon_years }} years.</p>
  <a class="button" href="{{ url_for('my_portfolio') }}">Explore your recommendations</a>
</section>
<section class="metric-grid" aria-label="Personal financial overview">
  <article class="card metric"><div class="metric-label">Monthly net income</div><div class="metric-value">{{ format_mxn(monthly_net_income_cents) if monthly_net_income_cents is not none else "Not provided" }}</div><p class="small">Uses your questionnaire amount only if you confirm it is take-home income; otherwise it stays “Not provided.”</p></article>
  <article class="card metric"><div class="metric-label">Monthly expenses</div><div class="metric-value">{{ format_mxn(monthly_expenses_cents) if monthly_expenses_cents is not none else "Not provided" }}</div><p class="small">Optional amount you entered.</p></article>
  <article class="card metric"><div class="metric-label">Monthly savings</div><div class="metric-value">{{ format_mxn(monthly_savings_cents) if monthly_savings_cents is not none else "Not provided" }}</div><p class="small">Entered by you; used to calculate savings rate.</p></article>
  <article class="card metric"><div class="metric-label">Monthly debt payments</div><div class="metric-value">{{ format_mxn(monthly_debt_payments_cents) if monthly_debt_payments_cents is not none else "Not provided" }}</div><p class="small">Used for debt-to-income and disposable income.</p></article>
  <article class="card metric"><div class="metric-label">Net worth</div><div class="metric-value">{{ format_mxn(net_worth_cents) if net_worth_cents is not none else "Not provided" }}</div><p class="small">Calculated only when total assets and total liabilities are provided.</p></article>
</section>
<section class="section">
  <div class="eyebrow">Key financial indicators</div><h2>Calculated from your entries</h2>
  <div class="allocation-grid">
    <article class="card metric"><div class="metric-label">Savings Rate</div><div class="metric-value">{{ savings_rate_label }}</div><p class="small">Monthly savings / net income × 100</p></article>
    <article class="card metric"><div class="metric-label">Debt-to-Income</div><div class="metric-value">{{ debt_to_income_label }}</div><p class="small">Monthly debt payments / net income × 100</p></article>
    <article class="card metric"><div class="metric-label">Expense Ratio</div><div class="metric-value">{{ expense_ratio_label }}</div><p class="small">Monthly expenses / net income × 100</p></article>
    <article class="card metric"><div class="metric-label">Net Worth</div><div class="metric-value">{{ format_mxn(net_worth_cents) if net_worth_cents is not none else "Not provided" }}</div><p class="small">Total assets − total liabilities</p></article>
    <article class="card metric"><div class="metric-label">Emergency Fund</div><div class="metric-value">{{ emergency_fund_label }}</div><p class="small">Liquid savings / monthly expenses (months covered)</p></article>
    <article class="card metric"><div class="metric-label">Disposable Income</div><div class="metric-value">{{ format_mxn(disposable_income_cents) if disposable_income_cents is not none else "Not provided" }}</div><p class="small">Net income − expenses − monthly debt payments</p></article>
  </div>
</section>
<section class="section">
  <div class="dashboard-head"><div><div class="eyebrow">Financial situation</div><h2>Income profile</h2></div></div>
  <dl class="card financial-facts">
    <div class="financial-fact"><dt>Age</dt><dd>{{ details_values.age or "Not provided" }}</dd></div>
    <div class="financial-fact"><dt>Employment status</dt><dd>{{ details_values.employment_status or "Not provided" }}</dd></div>
    <div class="financial-fact"><dt>Occupation</dt><dd>{{ details_values.occupation or "Not provided" }}</dd></div>
    <div class="financial-fact"><dt>Monthly income (questionnaire)</dt><dd>{{ format_mxn(monthly_income_cents) }}</dd></div>
    <div class="financial-fact"><dt>Income stability</dt><dd>{{ details_values.income_stability or "Not provided" }}</dd></div>
    <div class="financial-fact"><dt>Income sources</dt><dd>{{ details_values.income_sources or "Not provided" }}</dd></div>
  </dl>
</section>
<section class="section">
  <div class="eyebrow">Visualizations</div><h2>Your monthly cash flow</h2>
  <div class="three-grid">
    <article class="card">
      <h3>Income vs. expenses</h3>
      {% if monthly_expenses_cents is not none %}
        <div class="cashflow-row"><span>{{ chart_income_label }}</span><div class="cashflow-track"><div class="cashflow-fill" style="width:{{ income_bar_width }}%" title="{{ chart_income_label }}: {{ format_mxn(chart_income_cents) }}"></div></div><strong>{{ format_mxn(chart_income_cents) }}</strong></div>
        <div class="cashflow-row"><span>Expenses</span><div class="cashflow-track"><div class="cashflow-fill expense" style="width:{{ expense_bar_width }}%" title="Monthly expenses: {{ format_mxn(monthly_expenses_cents) }}"></div></div><strong>{{ format_mxn(monthly_expenses_cents) }}</strong></div>
      {% else %}<p class="small">Add monthly expenses below to compare income and expenses.</p>{% endif %}
    </article>
    <article class="card">
      <h3>Monthly cash flow</h3>
      {% if disposable_income_cents is not none %}
        <p><strong>{{ "Available" if disposable_income_cents >= 0 else "Shortfall" }}:</strong> {{ format_mxn(disposable_income_cents) }}</p>
        <p class="small">Net income − expenses − monthly debt payments.</p>
      {% else %}<p class="small">Not available until net income, expenses, and monthly debt payments are provided.</p>{% endif %}
    </article>
    <article class="card">
      <h3>Financial distribution</h3>
      {% if distribution_available %}
        <div class="donut-wrap">
          <div class="donut" role="img" aria-label="Monthly net income distribution: expenses {{ expense_ratio_label }}, debt payments {{ debt_to_income_label }}, savings {{ savings_rate_label }}, unallocated {{ remaining_share_label }}" title="Net income distribution" style="background:conic-gradient(var(--forest) 0 {{ expense_share }}%, #b19d70 {{ expense_share }}% {{ expense_plus_debt_share }}%, #c7b58a {{ expense_plus_debt_share }}% {{ committed_share }}%, #e8e9e2 {{ committed_share }}% 100%)">
            <span class="donut-label">Net income</span>
          </div>
          <div class="legend">
            <div class="legend-item"><span class="legend-swatch"></span><span>Expenses: {{ expense_ratio_label }}</span></div>
            <div class="legend-item"><span class="legend-swatch debt"></span><span>Debt payments: {{ debt_to_income_label }}</span></div>
            <div class="legend-item"><span class="legend-swatch savings"></span><span>Savings: {{ savings_rate_label }}</span></div>
            <div class="legend-item"><span class="legend-swatch unallocated"></span><span>Unallocated: {{ remaining_share_label }}</span></div>
          </div>
        </div>
      {% else %}<p class="small">Enter net income, expenses, debt payments, and savings to see the distribution. If those amounts exceed income, the chart is withheld and the indicators show the entered values.</p>{% endif %}
    </article>
  </div>
  <article class="card section">
    <h3>Savings overview</h3>
    {% if savings_rate is not none %}
      <p><strong>{{ savings_rate_label }}</strong> of monthly net income</p>
      <div class="cashflow-track" role="img" aria-label="Savings rate {{ savings_rate_label }}"><div class="cashflow-fill" style="width:{{ savings_bar_width }}%" title="Savings rate: {{ savings_rate_label }}"></div></div>
      <p class="small">Calculated from monthly savings and net income you entered.</p>
    {% else %}<p class="small">Not available until monthly savings and positive net income are provided.</p>{% endif %}
  </article>
</section>
<section class="section">
  <details class="card">
    <summary><strong>Add or update optional financial details</strong></summary>
    <p class="small">These optional fields supplement—but do not change—the original questionnaire. Your questionnaire income is shown above and is not entered again. Choose whether it is take-home income; only then will it be used for net-income calculations. If it is not, you can optionally enter a different take-home amount. Leave unknown amounts blank; they will remain “Not provided.”</p>
    <form method="post" action="{{ url_for('save_profile_details') }}" class="form-grid">
      <input type="hidden" name="csrf_token" value="{{ csrf_token }}">
      <div class="field full"><label for="income_basis">How should the dashboard use your questionnaire income?</label><select id="income_basis" name="income_basis" required>
        <option value="unknown" {{ "selected" if details_values.income_basis == "unknown" else "" }}>Gross or unsure — do not use it as net income</option>
        <option value="questionnaire" {{ "selected" if details_values.income_basis == "questionnaire" else "" }}>It is take-home income — use the amount already provided</option>
        <option value="custom" {{ "selected" if details_values.income_basis == "custom" else "" }}>Use a different take-home income amount</option>
      </select></div>
      <div class="field full" id="custom-net-income-field" {{ "hidden" if details_values.income_basis != "custom" else "" }}><label for="monthly_net_income">Different monthly take-home income (MXN)</label><input id="monthly_net_income" name="monthly_net_income" type="number" min="0" step="0.01" value="{{ details_values.monthly_net_income }}" placeholder="After deductions" {{ "required" if details_values.income_basis == "custom" else "" }}></div>
      <div class="field"><label for="monthly_savings">Monthly savings (MXN)</label><input id="monthly_savings" name="monthly_savings" type="number" min="0" step="0.01" value="{{ details_values.monthly_savings }}"></div>
      <div class="field"><label for="age">Age</label><input id="age" name="age" type="number" min="0" max="120" value="{{ details_values.age }}"></div>
      <div class="field"><label for="employment_status">Employment status</label><input id="employment_status" name="employment_status" maxlength="80" value="{{ details_values.employment_status }}"></div>
      <div class="field"><label for="occupation">Occupation</label><input id="occupation" name="occupation" maxlength="120" value="{{ details_values.occupation }}"></div>
      <div class="field"><label for="income_stability">Income stability</label><select id="income_stability" name="income_stability">
        <option value="">Not provided</option>{% for option in ("Stable", "Variable", "Seasonal", "Other") %}<option value="{{ option }}" {{ "selected" if details_values.income_stability == option else "" }}>{{ option }}</option>{% endfor %}
      </select></div>
      <div class="field full"><label for="income_sources">Income sources</label><input id="income_sources" name="income_sources" maxlength="240" value="{{ details_values.income_sources }}" placeholder="Salary, freelance work"></div>
      <div class="field"><label for="monthly_expenses">Monthly expenses (MXN)</label><input id="monthly_expenses" name="monthly_expenses" type="number" min="0" step="0.01" value="{{ details_values.monthly_expenses }}"></div>
      <div class="field"><label for="monthly_debt_payments">Monthly debt payments (MXN)</label><input id="monthly_debt_payments" name="monthly_debt_payments" type="number" min="0" step="0.01" value="{{ details_values.monthly_debt_payments }}"></div>
      <div class="field"><label for="liquid_savings">Liquid savings / emergency fund (MXN)</label><input id="liquid_savings" name="liquid_savings" type="number" min="0" step="0.01" value="{{ details_values.liquid_savings }}"></div>
      <div class="field"><label for="total_assets">Total assets (MXN)</label><input id="total_assets" name="total_assets" type="number" min="0" step="0.01" value="{{ details_values.total_assets }}"></div>
      <div class="field"><label for="total_liabilities">Total liabilities (MXN)</label><input id="total_liabilities" name="total_liabilities" type="number" min="0" step="0.01" value="{{ details_values.total_liabilities }}"></div>
      <div class="field full"><button class="button" type="submit">Save optional details</button></div>
    </form>
    <script>
      const incomeBasis = document.getElementById("income_basis");
      const customIncomeField = document.getElementById("custom-net-income-field");
      const customIncomeInput = document.getElementById("monthly_net_income");
      incomeBasis.addEventListener("change", () => {
        const useCustomIncome = incomeBasis.value === "custom";
        customIncomeField.hidden = !useCustomIncome;
        customIncomeInput.required = useCustomIncome;
      });
    </script>
  </details>
</section>
"""


OVERVIEW_TEMPLATE = """
<section class="dashboard-head">
  <div><div class="eyebrow">Overview</div><h1 style="font-size:2.65rem">Welcome back, {{ user_name }}.</h1><p class="muted">Your financial answers, investor profile, and investment recommendations are connected.</p></div>
</section>
<section class="metric-grid" aria-label="Account overview">
  <article class="card metric"><div class="metric-label">Investor profile</div><div class="metric-value">{{ investor_profile_label }}</div><p class="small">Risk tolerance and financial capacity are assessed separately.</p></article>
  <article class="card metric"><div class="metric-label">Financial objective</div><div class="metric-value" style="font-size:1.15rem">{{ objective_label }}</div><p class="small">{{ horizon_years }}-year horizon</p></article>
  <article class="card metric"><div class="metric-label">Available investment capital</div><div class="metric-value">{{ format_mxn(available_capital_cents) }}</div><p class="small">From the amount already saved in your profile.</p></article>
  <article class="card metric"><div class="metric-label">Saved companies</div><div class="metric-value">{{ favorite_count }}</div><p class="small">Private to your account.</p></article>
</section>
<section class="section card">
  <div class="eyebrow">Your financial assessment</div>
  <h2>{{ investor_profile_label }}</h2>
  <p>{{ profile_explanation }}</p>
  <p><strong>Financial capacity: {{ capacity_label }}.</strong> {{ capacity_explanation }}</p>
  <a class="button secondary" href="{{ url_for('profile') }}">Review your profile</a>
  <a class="button" href="{{ url_for('my_portfolio') }}">See personalized recommendations</a>
</section>
<section class="section three-grid">
  <article class="card"><div class="eyebrow">Personal finances</div><h2>My Profile</h2><p class="small">Review your financial overview and update optional details.</p><a class="button" href="{{ url_for('profile') }}">Open my profile</a></article>
  <article class="card"><div class="eyebrow">Investments</div><h2>My Portfolio</h2><p class="small">Review your allocation and investment approach.</p><a class="button" href="{{ url_for('my_portfolio') }}">Open my portfolio</a></article>
  <article class="card"><div class="eyebrow">Explore</div><h2>Investments</h2><p class="small">Browse portfolio approaches and company listings.</p><a class="button" href="{{ url_for('marketplace') }}">Explore investments</a></article>
</section>
"""


MY_PORTFOLIO_TEMPLATE = """
<section class="dashboard-head">
  <div>
    <div class="eyebrow">My Portfolio</div>
    <h1 style="font-size:2.65rem">Your personalized investment plan.</h1>
    <p class="muted">Educational model based on your saved answers and the existing Investments catalog. It is not regulated investment advice; investments can lose value.</p>
  </div>
  <span class="badge">{{ investor_profile_label }}</span>
</section>
<section class="metric-grid" aria-label="Personalized investment plan summary">
  <article class="card metric"><div class="metric-label">Starting capital</div><div class="metric-value">{{ format_mxn(starting_capital_cents) }}</div><p class="small">Amount you entered in your existing profile.</p></article>
  <article class="card metric"><div class="metric-label">Capital after reserve need</div><div class="metric-value">{{ format_mxn(available_capital_cents) }}</div><p class="small">{{ reserve_explanation }}</p></article>
  <article class="card metric"><div class="metric-label">Risk classification</div><div class="metric-value">{{ risk_classification }}</div><p class="small">{{ capacity_label }} financial capacity · {{ horizon_years }}-year horizon</p></article>
  <article class="card metric"><div class="metric-label">Main objective</div><div class="metric-value" style="font-size:1.25rem">{{ objective_label }}</div><p class="small">Experience level: {{ experience_label }}</p></article>
</section>
<section class="section">
  <article class="card">
    <div class="eyebrow">Why VALORA assigned this profile</div><h2>{{ investor_profile_label }}</h2>
    <p>{{ profile_explanation }}</p>
    <p><strong>Financial capacity: {{ capacity_label }}.</strong> {{ capacity_explanation }}</p>
    <ul>{% for reason in assessment_reasons %}<li>{{ reason }}</li>{% endfor %}</ul>
    <a class="button secondary" href="{{ url_for('profile') }}">Review your saved financial details</a>
  </article>
</section>
<section class="section">
  <div class="eyebrow">Model portfolio · illustrative</div>
  <h2>Allocation based on your available capital</h2>
  <p class="small">Percentages apply to capital after the identified reserve need. MXN amounts recalculate from your saved starting amount. Any unallocated share remains outside investments; no product is invented to fill a missing category.</p>
  <div class="allocation-grid">
    {% for item in model_allocations %}
      <article class="card">
        <div class="allocation-row"><strong>{{ item.name }}</strong><strong>{{ item.percent }}%</strong>
          <div class="allocation-track" role="img" aria-label="{{ item.percent }} percent allocation"><span style="width:{{ item.percent }}%"></span></div>
        </div>
        <p>{{ format_mxn(item.amount_cents) }}</p>
        <p class="small">{{ item.purpose }}</p>
        {% if item.symbol %}<a href="{{ url_for('asset_detail', symbol=item.symbol) }}">View {{ item.symbol }}</a>{% endif %}
      </article>
    {% endfor %}
  </div>
  {% if missing_categories %}<div class="card section"><strong>Catalog gaps</strong><ul>{% for missing in missing_categories %}<li>{{ missing }}</li>{% endfor %}</ul></div>{% endif %}
</section>
<section class="section">
  <div class="eyebrow">Existing Investments catalog</div><h2>Personalized recommendations</h2>
  <p class="small">Risk and volatility are broad educational classifications by asset type, not live risk measurements. Liquidity is not verified by VALORA; check current market and provider information before any decision.</p>
  {% for group in recommendation_groups %}
    <section class="section">
      <h3>{{ group.title }} <span class="market-note">({{ group["items"]|length }})</span></h3>
      {% if group["items"] %}
        <div class="allocation-grid">
          {% for item in group["items"] %}
            <article class="card recommendation-card {% if item.group == 'recommended' %}recommendation-suitable{% elif item.group == 'not_suitable' %}recommendation-warning{% endif %}">
              <div class="eyebrow">{{ item.asset_category }} · {{ item.symbol }}</div>
              <h3><a href="{{ url_for('asset_detail', symbol=item.symbol) }}">{{ item.name }}</a></h3>
              <p><strong>Risk:</strong> {{ item.risk_label }} · <strong>Potential volatility:</strong> {{ item.volatility }}</p>
              <p><strong>Liquidity:</strong> {{ item.liquidity }}</p>
              <p><strong>Recommended allocation:</strong> {{ item.allocation_percent }}% · {{ format_mxn(item.allocation_amount_cents) }}</p>
              <p><strong>Suggested horizon:</strong> {{ item.horizon_label }}</p>
              <p><strong>Why VALORA recommends this</strong><br>{{ item.reason }}</p>
              <p class="small"><strong>Main risks:</strong> {{ item.risks }}</p>
              {% if item.experience_note %}<p class="small">{{ item.experience_note }}</p>{% endif %}
            </article>
          {% endfor %}
        </div>
      {% else %}<p class="small">No catalog items fall into this group with the information currently available.</p>{% endif %}
    </section>
  {% endfor %}
  <a class="button secondary" href="{{ url_for('marketplace') }}">Browse Investments catalog</a>
  <p class="small">VALORA provides educational information, not regulated investment advice. Investments involve risk, including possible loss of capital. No returns are promised or guaranteed.</p>
</section>
"""


ACTIVITY_TEMPLATE = """
<section class="section">
  <div class="eyebrow">Account activity</div>
  <h1 style="font-size:2.8rem">Your recent activity.</h1>
  <div class="card table-wrap">
    <table><thead><tr><th>Description</th><th>Amount</th><th>Status</th></tr></thead>
      <tbody>{% for item in activity_items %}<tr><td>{{ item.description }}</td><td>{% if item.amount_cents is not none %}{{ format_mxn(item.amount_cents) }}{% else %}Not applicable{% endif %}</td><td><span class="badge">Recorded</span></td></tr>{% else %}<tr><td colspan="3">No recent activity.</td></tr>{% endfor %}</tbody>
    </table>
  </div>
</section>
"""

MARKETPLACE_TEMPLATE = """
<style>
  .marketplace { --market-bg:#101713; --market-panel:#17211b; --market-line:#2a3930; --market-text:#edf3ee; --market-muted:#9ba99f; --market-green:#65c18c; --market-red:#e17878; margin:0 calc((min(100vw - 48px, 1120px) - 100vw)/2); padding:34px max(24px, calc((100vw - 1120px)/2)) 56px; background:var(--market-bg); color:var(--market-text); min-height:70vh; }
  .marketplace h1,.marketplace h2,.marketplace h3,.marketplace strong { color:var(--market-text); }
  .marketplace h1 { font-size:clamp(2rem,4vw,3rem)!important; margin:4px 0 8px; }
  .marketplace h2 { font-size:1.15rem; margin:0; }
  .marketplace p { color:var(--market-muted); }
  .marketplace .eyebrow { color:#82cda0; letter-spacing:.14em; }
  .market-topline,.market-toolbar,.market-section-head,.market-asset-head { display:flex; justify-content:space-between; align-items:center; gap:16px; }
  .market-topline { align-items:flex-start; margin-bottom:26px; }
  .market-topline p { margin:0; }
  .market-panel { background:var(--market-panel); border:1px solid var(--market-line); padding:18px; }
  .market-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; }
  .market-index { min-width:0; }
  .market-index-name { color:var(--market-muted); font-size:.8rem; }
  .market-index-price { display:block; font-size:1.2rem; margin:8px 0 4px; font-variant-numeric:tabular-nums; }
  .market-positive { color:var(--market-green)!important; }
  .market-negative { color:var(--market-red)!important; }
  .market-neutral { color:var(--market-muted)!important; }
  .market-subline { color:var(--market-muted); font-size:.77rem; line-height:1.6; }
  .market-section { margin-top:34px; }
  .market-section-head { margin-bottom:14px; }
  .market-tabs { display:flex; gap:7px; overflow-x:auto; padding:3px 0 14px; }
  .market-tabs a,.market-range a { white-space:nowrap; border:1px solid var(--market-line); padding:8px 12px; color:var(--market-muted); text-decoration:none; font-size:.84rem; }
  .market-tabs a.active,.market-range a.active { background:#234332; color:#dff4e6; border-color:#397350; }
  .market-search { display:flex; gap:9px; margin:0 0 13px; }
  .market-search input { background:#111a14; border-color:var(--market-line); color:var(--market-text); }
  .marketplace .button { border-radius:4px; padding:10px 14px; min-height:unset; }
  .marketplace .button.secondary { background:transparent; color:var(--market-text); border:1px solid var(--market-line); }
  .market-actions { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  .market-note { color:var(--market-muted); font-size:.78rem; }
  .marketplace table { min-width:720px; }
  .marketplace th { color:#aab8ae; border-bottom-color:var(--market-line); }
  .marketplace td { color:var(--market-text); border-bottom-color:var(--market-line); font-variant-numeric:tabular-nums; }
  .marketplace a:not(.button) { color:#a7ddb8; }
  .market-ticker { display:inline-grid; width:34px; height:34px; place-items:center; background:#24372a; color:#a7ddb8; margin-right:9px; font-size:.68rem; font-weight:800; }
  .market-empty { border:1px dashed #3b4c40; padding:22px; color:var(--market-muted); }
  .market-mover-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; }
  .market-mover-list { list-style:none; margin:12px 0 0; padding:0; }
  .market-mover-list li { display:flex; justify-content:space-between; gap:12px; padding:9px 0; border-top:1px solid var(--market-line); font-size:.86rem; }
  .market-data-label { text-transform:uppercase; font-size:.68rem; letter-spacing:.1em; color:#aec0b3; }
  .market-bars { display:grid; gap:8px; }
  .market-bar-row { display:grid; grid-template-columns:70px 1fr 65px; gap:10px; align-items:center; font-size:.78rem; }
  .market-bar-track { height:7px; background:#26342b; }
  .market-bar { display:block; height:100%; background:var(--market-green); }
  .market-bar.negative { background:var(--market-red); }
  .market-search-results { margin-top:12px; }
  .market-search-results td { vertical-align:middle; }
  .market-news-placeholder { color:var(--market-muted); padding:20px; border:1px dashed var(--market-line); }
  @media(max-width:760px) { .marketplace { margin:0 -14px; padding:26px 14px 42px; } .market-topline,.market-toolbar,.market-section-head,.market-asset-head { align-items:flex-start; flex-direction:column; } .market-grid,.market-mover-grid { grid-template-columns:1fr; } .market-search { flex-direction:column; } }
</style>
<main class="marketplace">
  <header class="market-topline">
    <div><div class="eyebrow">VALORA · MARKET DISCOVERY</div><h1>Markets, made legible.</h1><p>Explore instruments, compare market information, and learn what moves them.</p></div>
    <a class="button secondary" href="{{ url_for('favorites') }}">Watchlist · {{ favorite_count }}</a>
  </header>
  <section aria-labelledby="market-indices-title">
    <div class="market-section-head"><div><div class="market-data-label">Market overview</div><h2 id="market-indices-title">Global indices</h2></div><span class="market-note">{% if demo_mode %}Global market snapshot{% else %}Quotes from {{ provider_name }} · configured mode: {{ data_mode }} · display rights must be confirmed{% endif %}</span></div>
    <div class="market-grid">
      {% for index in indices %}
        {% set quote = index_quotes.get(index.symbol) %}
        <article class="market-panel market-index">
          <span class="market-index-name">{{ index.name }} · {{ index.symbol }}</span>
          {% if quote and quote.price is not none %}
            <strong class="market-index-price">{{ format_price(quote.price, quote.currency) }}</strong>
            <span class="{% if quote.percent_change is none %}market-neutral{% elif quote.percent_change >= 0 %}market-positive{% else %}market-negative{% endif %}">{{ format_change(quote.change, quote.currency) }} · {{ format_percent(quote.percent_change) }}</span>
            <div class="market-subline">Previous close {{ format_price(quote.previous_close, quote.currency) }}</div>
            {% if demo_mode %}<div class="market-subline">Volume · {{ format_volume(quote.volume) }}</div><div class="market-subline">Market cap · {{ format_price(quote.market_cap, quote.currency) }}</div>{% endif %}
            <div class="market-subline">Status · {{ quote.market_status }}</div>
            {% if not demo_mode %}<div class="market-subline">{{ quote.as_of or "timestamp unavailable" }}</div>{% endif %}
          {% else %}
            <strong class="market-index-price">—</strong><span class="market-neutral">Data unavailable</span>
            <div class="market-subline">Data unavailable; Premium is not yet enabled.</div>
          {% endif %}
        </article>
      {% endfor %}
    </div>
  </section>
  <section class="market-section">
    <nav class="market-tabs" aria-label="Instrument category">
      {% for item in categories %}<a class="{% if item.key == category %}active{% endif %}" href="{{ url_for('marketplace', category=item.key) }}">{{ item.label }}</a>{% endfor %}
    </nav>
    <div class="market-toolbar">
      <form class="market-search" method="get" action="{{ url_for('marketplace') }}">
        <input type="hidden" name="category" value="{{ category }}">
        <input type="search" name="q" value="{{ search }}" placeholder="Search symbol or instrument" aria-label="Search symbol or instrument">
        <select name="sort" aria-label="Sort instruments">
          <option value="change" {% if sort_option == "change" %}selected{% endif %}>Sort: daily change</option>
          <option value="price" {% if sort_option == "price" %}selected{% endif %}>Sort: price</option>
          <option value="volume" {% if sort_option == "volume" %}selected{% endif %}>Sort: volume</option>
          <option value="market_cap" {% if sort_option == "market_cap" %}selected{% endif %}>Sort: market cap</option>
        </select>
        <button class="button" type="submit">Search</button>
      </form>
      <form method="post" action="{{ url_for('refresh_market_data') }}">
        <input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="category" value="{{ category }}">
        <input type="hidden" name="q" value="{{ search }}">
        <button class="button secondary" type="submit">{{ "Reset" if demo_mode else "Refresh quotes" }}</button>
      </form>
    </div>
    {% if market_message %}<div class="market-empty" role="status">{{ market_message }}</div>{% endif %}
    {% if search_results %}
      <div class="market-panel market-search-results table-wrap">
        <div class="market-section-head"><h2>{{ "Symbol matches" if demo_mode else "Provider search results" }}</h2><span class="market-note">{% if demo_mode %}Instrument names and exchanges{% else %}Instrument names and exchanges returned by {{ provider_name }}{% endif %}</span></div>
        <table><thead><tr><th>Instrument</th><th>Exchange</th><th>Type</th><th>Currency</th><th></th></tr></thead><tbody>
          {% for result in search_results %}
            <tr><td><strong>{{ result.name }}</strong><br><span class="market-note">{{ result.symbol }}</span></td><td>{{ result.exchange }}</td><td>{{ result.type }}</td><td>{{ result.currency }}</td><td><a href="{{ url_for('asset_detail', symbol=result.symbol) }}">View details</a></td></tr>
          {% endfor %}
        </tbody></table>
      </div>
    {% endif %}
    <div class="market-panel table-wrap">
      <table><thead><tr><th>Instrument</th><th>Price</th><th>Daily change</th><th>Volume</th><th>Market cap</th><th>{{ "Market status" if demo_mode else "Status / updated" }}</th><th>Watchlist</th></tr></thead>
      <tbody>
        {% for instrument in instruments %}
          {% set quote = instrument.quote %}
          <tr>
            <td><span class="market-ticker">{{ instrument.symbol[:4] }}</span><a href="{{ url_for('asset_detail', symbol=instrument.symbol) }}"><strong>{{ quote.name or instrument.symbol if quote else instrument.symbol }}</strong></a><br><span class="market-note">{{ instrument.symbol }}{% if quote and quote.exchange %} · {{ quote.exchange }}{% endif %}</span></td>
            {% if quote %}
              <td>{{ format_price(quote.price, quote.currency) }}</td>
              <td><span class="{% if quote.percent_change is none %}market-neutral{% elif quote.percent_change >= 0 %}market-positive{% else %}market-negative{% endif %}">{{ format_change(quote.change, quote.currency) }} ({{ format_percent(quote.percent_change) }})</span></td>
              <td>{{ format_volume(quote.volume) }}</td>
              <td>{{ format_price(quote.market_cap, quote.currency) if quote.market_cap else "—" }}</td>
              <td>{{ quote.market_status }}{% if not demo_mode %}<br><span class="market-note">{{ quote.as_of or "Not updated" }}</span>{% endif %}</td>
            {% else %}
              <td colspan="5" class="market-note">Data unavailable; Premium is not yet enabled.</td>
            {% endif %}
            <td><form method="post" action="{{ url_for('toggle_favorite', ticker=instrument.symbol) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="next" value="{{ request.full_path }}"><button class="button secondary" type="submit">{{ "Remove" if instrument.symbol in favorites else "Save" }}</button></form></td>
          </tr>
        {% else %}
          <tr><td colspan="7">Data unavailable; Premium is not yet enabled.</td></tr>
        {% endfor %}
      </tbody></table>
    </div>
  </section>
  <section class="market-section">
    <div class="market-section-head"><div><div class="market-data-label">From available quotes</div><h2>Market activity</h2></div><span class="market-note">Movers and activity are based on available quote data in this category.</span></div>
    <div class="market-mover-grid">
      {% for title, items, value_kind in mover_groups %}
        <article class="market-panel"><h3>{{ title }}</h3><ul class="market-mover-list">{% for item in items %}<li><a href="{{ url_for('asset_detail', symbol=item.symbol) }}">{{ item.name or item.symbol }} <span class="market-note">{{ item.symbol }}</span></a><strong class="{% if item.percent_change is none %}market-neutral{% elif item.percent_change >= 0 %}market-positive{% else %}market-negative{% endif %}">{% if value_kind == "volume" %}{{ format_volume(item.volume) }}{% else %}{{ format_percent(item.percent_change) }}{% endif %}</strong></li>{% else %}<li class="market-note">Data unavailable; Premium is not yet enabled.</li>{% endfor %}</ul></article>
      {% endfor %}
    </div>
  </section>
  <section class="market-section">
    <div class="market-section-head"><div><div class="market-data-label">Daily moves</div><h2>Category performance</h2></div><span class="market-note">Based on latest available daily percentage changes</span></div>
    {% if performance_rows %}
      <div class="market-panel market-bars">{% for row in performance_rows %}<div class="market-bar-row"><span>{{ row.symbol }}</span><span class="market-bar-track"><span class="market-bar {% if row.value < 0 %}negative{% endif %}" style="width:{{ row.width }}%"></span></span><strong class="{% if row.value >= 0 %}market-positive{% else %}market-negative{% endif %}">{{ format_percent(row.value) }}</strong></div>{% endfor %}</div>
    {% else %}<div class="market-empty">Data unavailable; Premium is not yet enabled.</div>{% endif %}
  </section>
  <section class="market-section">
    <div class="market-section-head"><div><div class="market-data-label">Market intelligence</div><h2>News and context</h2></div></div>
    <div class="market-news-placeholder">Data unavailable; Premium is not yet enabled.</div>
  </section>
</main>
"""

PORTFOLIO_CATALOG_DETAIL_TEMPLATE = """
<section class="section">
  <a href="{{ url_for('marketplace') }}">Back to investments</a>
  <div class="eyebrow" style="margin-top:20px">Investment portfolio</div>
  <h1 style="font-size:2.8rem">{{ item.name }}</h1>
  <p class="lead">{{ item.description }}</p>
  <div class="metric-grid">
    <article class="card"><div class="metric-label">Risk level</div><h3>{{ item.risk }}</h3></article>
    <article class="card"><div class="metric-label">Minimum investment</div><h3>{{ format_mxn(item.minimum_cents) }}</h3></article>
    <article class="card"><div class="metric-label">Investment horizon</div><h3>{{ item.horizon }}</h3></article>
  </div>
  <section class="section">
    <h2>Asset allocation</h2>
    <div class="card table-wrap"><table><thead><tr><th>Asset category</th><th>Allocation</th></tr></thead>
      <tbody>{% for category, percent in item.allocation %}<tr><td>{{ category }}</td><td>{{ percent }}%</td></tr>{% endfor %}</tbody>
    </table></div>
  </section>
</section>
"""

COMPANY_DETAIL_TEMPLATE = """
<style>
  .asset-page { --market-bg:#101713; --market-panel:#17211b; --market-line:#2a3930; --market-text:#edf3ee; --market-muted:#9ba99f; --market-green:#65c18c; --market-red:#e17878; margin:0 calc((min(100vw - 48px, 1120px) - 100vw)/2); padding:34px max(24px, calc((100vw - 1120px)/2)) 56px; background:var(--market-bg); color:var(--market-text); min-height:70vh; }
  .asset-page h1,.asset-page h2,.asset-page h3,.asset-page strong { color:var(--market-text); }
  .asset-page p,.asset-muted { color:var(--market-muted); }
  .asset-page .eyebrow { color:#82cda0; }
  .asset-page .market-positive { color:var(--market-green)!important; }
  .asset-page .market-negative { color:var(--market-red)!important; }
  .asset-panel { background:var(--market-panel); border:1px solid var(--market-line); padding:18px; }
  .asset-metrics { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; margin:20px 0; }
  .asset-metric { background:var(--market-panel); border:1px solid var(--market-line); padding:16px; }
  .asset-metric span { color:var(--market-muted); display:block; font-size:.8rem; }
  .asset-metric strong { display:block; margin-top:8px; font-size:1.1rem; font-variant-numeric:tabular-nums; }
  .asset-range { display:flex; gap:6px; flex-wrap:wrap; margin:14px 0; }
  .asset-range a { border:1px solid var(--market-line); padding:7px 10px; color:#a7ddb8; text-decoration:none; }
  .asset-range a.active { background:#234332; border-color:#397350; color:#fff; }
  .asset-chart { width:100%; height:280px; display:block; background:#121a15; border:1px solid var(--market-line); }
  .asset-chart polyline { fill:none; stroke:#65c18c; stroke-width:2.4; vector-effect:non-scaling-stroke; }
  .asset-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; }
  @media(max-width:720px) { .asset-page { margin:0 -14px; padding:26px 14px 42px; } .asset-metrics,.asset-grid { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>
<main class="asset-page">
  <a href="{{ url_for('marketplace') }}">← Market discovery</a>
  <div class="eyebrow" style="margin-top:20px">INSTRUMENT DETAIL</div>
  <div class="market-asset-head"><div><h1 style="font-size:clamp(2rem,4vw,3rem)">{{ quote.name or symbol if quote else symbol }}</h1><p>{{ symbol }}{% if quote and quote.exchange %} · {{ quote.exchange }}{% endif %}{% if quote and quote.currency %} · {{ quote.currency }}{% endif %}</p>{% if not demo_mode %}<a href="{{ url_for('asset_detail', symbol=symbol, range=selected_range, refresh=1) }}">Refresh latest provider data</a>{% endif %}</div>
    <form method="post" action="{{ url_for('toggle_favorite', ticker=symbol) }}"><input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="next" value="{{ request.full_path }}"><button class="button" type="submit">{{ "Remove from watchlist" if is_favorite else "Add to watchlist" }}</button></form>
  </div>
  {% if quote and quote.price is not none %}
    <div class="asset-metrics">
      <article class="asset-metric"><span>Latest available price</span><strong>{{ format_price(quote.price, quote.currency) }}</strong></article>
      <article class="asset-metric"><span>Daily change</span><strong class="{% if quote.percent_change is none %}asset-muted{% elif quote.percent_change >= 0 %}market-positive{% else %}market-negative{% endif %}">{{ format_change(quote.change, quote.currency) }} · {{ format_percent(quote.percent_change) }}</strong></article>
      <article class="asset-metric"><span>Market capitalization</span><strong>{{ format_price(quote.market_cap, quote.currency) if quote.market_cap else "Not provided by quote feed" }}</strong></article>
      <article class="asset-metric"><span>Trading volume</span><strong>{{ format_volume(quote.volume) }}</strong></article>
      <article class="asset-metric"><span>52-week high</span><strong>{{ format_price(quote.fifty_two_week_high, quote.currency) }}</strong></article>
      <article class="asset-metric"><span>52-week low</span><strong>{{ format_price(quote.fifty_two_week_low, quote.currency) }}</strong></article>
      <article class="asset-metric"><span>Market status</span><strong>{{ quote.market_status }}</strong></article>
      <article class="asset-metric"><span>Last updated</span><strong>{{ quote.as_of or "Timestamp unavailable" }}</strong></article>
    </div>
  {% else %}<div class="asset-panel">Data unavailable; Premium is not yet enabled.</div>{% endif %}
  <section class="market-section">
    <div class="market-section-head"><h2>Historical price · close</h2></div>
    <nav class="asset-range" aria-label="Chart time range">{% for time_range in time_ranges %}<a class="{% if time_range == selected_range %}active{% endif %}" href="{{ url_for('asset_detail', symbol=symbol, range=time_range) }}">{{ time_range }}</a>{% endfor %}</nav>
    {% if chart_points %}<div class="asset-panel"><svg class="asset-chart" viewBox="0 0 1000 280" preserveAspectRatio="none" role="img" aria-label="{{ symbol }} historical closing prices for {{ selected_range }}"><polyline points="{{ chart_points }}"></polyline></svg><p class="asset-muted">Showing {{ chart_count }} provider-returned observations, {{ selected_range }}. Historical performance does not predict future results.</p></div>
    {% else %}<div class="asset-panel">{{ "Data unavailable; Premium is not yet enabled." if demo_mode else history_message }}</div>{% endif %}
  </section>
  <section class="market-section">
    <div class="market-section-head"><h2>Understand this instrument</h2></div>
    <div class="asset-grid">
      <article class="asset-panel"><h3>What it is</h3><p>{{ category_label }} instrument {{ symbol }}. Product-specific description is unavailable unless returned by a verified data source.</p></article>
      <article class="asset-panel"><h3>Why people follow it</h3><p>Investors may monitor its price, exposure, liquidity, and role in a broader portfolio. This is general education, not a recommendation.</p></article>
      <article class="asset-panel"><h3>Risk and horizon</h3><p>Prices can fall; risks may include volatility, issuer, market, currency, and liquidity factors. Suitability depends on individual goals, finances, and time horizon.</p></article>
    </div>
  </section>
  <section class="market-section asset-grid">
    <article class="asset-panel"><h2>Company / fund overview</h2><p>{{ overview_message }}</p></article>
    <article class="asset-panel"><h2>Related news</h2><p>News is unavailable until a licensed, verifiable news provider is configured.</p></article>
    <article class="asset-panel"><h2>Key fundamentals</h2><p>Fundamental metrics are not included in the configured quote response. No values are inferred.</p></article>
  </section>
</main>
"""

FAVORITES_TEMPLATE = """
<section class="section">
  <div class="eyebrow">Your saved instruments</div>
  <h1 style="font-size:2.8rem">My watchlist</h1>
  <p class="muted">Your watchlist is private to your account. Prices appear only when available from the configured provider.</p>
  <div class="card table-wrap"><table><thead><tr><th>Instrument</th><th>Latest price</th><th>Daily change</th><th>Updated</th><th></th></tr></thead><tbody>
    {% for company in companies %}
      {% set quote = company.quote %}
      <tr>
        <td><a href="{{ url_for('asset_detail', symbol=company.ticker) }}"><strong>{{ quote.name or company.ticker if quote else company.ticker }}</strong></a><br><span class="small">{{ company.ticker }}</span></td>
        <td>{{ format_price(quote.price, quote.currency) if quote else "—" }}</td>
        <td>{% if quote %}{{ format_percent(quote.percent_change) }}{% else %}—{% endif %}</td>
        <td>{{ quote.as_of or "Not updated" if quote else "Not updated" }}</td>
        <td><form method="post" action="{{ url_for('toggle_favorite', ticker=company.ticker) }}">
          <input type="hidden" name="csrf_token" value="{{ csrf_token }}"><input type="hidden" name="next" value="{{ url_for('favorites') }}">
          <button class="button secondary" type="submit">Remove</button>
        </form></td>
      </tr>
    {% else %}
      <tr><td colspan="5">You have no saved instruments yet. <a href="{{ url_for('marketplace') }}">Explore markets</a></td></tr>
    {% endfor %}
  </tbody></table></div>
</section>
"""


OBJECTIVES = (
    ("home", "Save toward a home"),
    ("retirement", "Plan for the long term"),
    ("wealth", "Build long-term savings"),
    ("flexible", "Keep my options open"),
)
EXPERIENCES = (
    ("new", "I have not invested before"),
    ("some", "I have tried a few investments"),
    ("active", "I have some investment experience"),
)
DECLINE_RESPONSES = (
    ("sell", "I would sell most or all of it"),
    ("wait", "I would wait and review my goal"),
    ("add", "I might consider adding more"),
)
HORIZONS = (1, 3, 5, 7, 10, 15)
OBJECTIVE_LABELS = dict(OBJECTIVES)
PROFILE_PRESENTATION = {
    "Conservative": {
        "name": "Conservative — Capital Protector",
        "risk": "Lower",
        "target_risk_score": 1,
        "max_risk_score": 1,
    },
    "Balanced": {
        "name": "Balanced — Strategic Builder",
        "risk": "Moderate",
        "target_risk_score": 2,
        "max_risk_score": 2,
    },
    "Growth": {
        "name": "Growth-Oriented — Long-Term Growth Seeker",
        "risk": "Higher",
        "target_risk_score": 3,
        "max_risk_score": 3,
    },
}
RISK_TOLERANCE = {"sell": 1, "wait": 2, "add": 3}
PLAN_INVESTMENT_WEIGHTS = {
    "Conservative": (),
    "Balanced": (("VT", 40),),
    "Growth": (("VT", 35), ("QQQ", 25), ("AAPL", 15)),
}
ASSET_RISK = {
    "stocks": {"score": 3, "volatility": "High", "minimum_horizon": 7},
    "etfs": {"score": 2, "volatility": "Moderate", "minimum_horizon": 5},
    "indices": {"score": 2, "volatility": "Moderate", "minimum_horizon": 5},
    "commodities": {"score": 3, "volatility": "High", "minimum_horizon": 5},
    "forex": {"score": 4, "volatility": "Very high", "minimum_horizon": 7},
    "crypto": {"score": 4, "volatility": "Very high", "minimum_horizon": 7},
}


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=str(DEFAULT_DATABASE),
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_urlsafe(32),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=64 * 1024,
        TWELVE_DATA_API_KEY=os.environ.get("TWELVE_DATA_API_KEY", ""),
        TWELVE_DATA_DATA_MODE=os.environ.get(
            "TWELVE_DATA_DATA_MODE", "Not specified by provider configuration"
        ),
        MARKET_DATA_DISPLAY_LICENSE_CONFIRMED=(
            os.environ.get("MARKET_DATA_DISPLAY_LICENSE_CONFIRMED", "").casefold()
            == "true"
        ),
        MARKET_DATA_DEMO_MODE=(
            os.environ.get("MARKET_DATA_DEMO_MODE", "").casefold() == "true"
        ),
        SMTP_HOST=os.environ.get("SMTP_HOST", "").strip(),
        SMTP_PORT=int(os.environ.get("SMTP_PORT", "587")),
        SMTP_USERNAME=os.environ.get("SMTP_USERNAME", ""),
        SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD", ""),
        SMTP_FROM=os.environ.get("SMTP_FROM", "").strip(),
        SMTP_USE_SSL=os.environ.get("SMTP_USE_SSL", "").casefold() == "true",
        PASSWORD_RESET_BASE_URL=os.environ.get(
            "PASSWORD_RESET_BASE_URL", "http://127.0.0.1:5000"
        ).rstrip("/"),
        MARKET_DATA_CLIENT=None,
    )
    if test_config:
        app.config.update(test_config)
    if app.config["MARKET_DATA_CLIENT"] is None:
        if app.config["MARKET_DATA_DEMO_MODE"]:
            app.config["MARKET_DATA_CLIENT"] = IllustrativeMarketDataClient()
        else:
            app.config["MARKET_DATA_CLIENT"] = TwelveDataClient(
                api_key=app.config["TWELVE_DATA_API_KEY"],
                data_mode=app.config["TWELVE_DATA_DATA_MODE"],
            )

    initialize_database(app.config["DATABASE"])

    @app.before_request
    def load_request_state() -> None:
        session.setdefault("_csrf_token", secrets.token_urlsafe(32))
        user_id = session.get("user_id")
        g.current_user = None
        if user_id is not None:
            g.current_user = get_db().execute(
                "SELECT id, name, email FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            if g.current_user is None:
                session.clear()
                session["_csrf_token"] = secrets.token_urlsafe(32)

    @app.teardown_appcontext
    def close_database(_error: BaseException | None = None) -> None:
        connection = g.pop("database", None)
        if connection is not None:
            connection.close()

    @app.after_request
    def protect_password_reset_response(response):
        if request.path.startswith("/reset-password/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    @app.get("/")
    def home():
        if g.current_user:
            profile = get_profile(g.current_user["id"])
            if profile:
                return redirect(url_for("dashboard"))
            return redirect(url_for("profile"))
        return render_page(HOME_TEMPLATE, "Thoughtfully invested")

    @app.get("/premium")
    def premium():
        return render_page(PREMIUM_TEMPLATE, "Premium proposal")

    @app.route("/premium/checkout", methods=["GET", "POST"])
    def premium_checkout():
        values = {"name": "", "email": ""}
        error = None
        success = False
        if request.method == "POST":
            validate_csrf()
            values["name"] = request.form.get("name", "").strip()
            values["email"] = request.form.get("email", "").strip()
            card_number = "".join(request.form.get("card_number", "").split())
            expiration = request.form.get("expiration", "").strip()
            cvc = request.form.get("cvc", "").strip()
            if not values["name"] or "@" not in values["email"]:
                error = "Enter a fictional name and email address."
            elif card_number != "4242424242424242":
                error = "Use the demo card number 4242 4242 4242 4242."
            elif not re.fullmatch(r"(0[1-9]|1[0-2])/(\d{2})", expiration):
                error = "Enter a valid demo expiration in MM/YY format."
            elif not re.fullmatch(r"\d{3}", cvc):
                error = "Enter a three-digit demo CVC."
            else:
                success = True
        return render_page(
            PREMIUM_CHECKOUT_TEMPLATE,
            "Premium demo checkout",
            values=values,
            error=error,
            success=success,
        )

    @app.get("/privacy")
    def privacy_notice():
        return render_page(PRIVACY_TEMPLATE, "Privacy Notice")

    @app.get("/terms")
    def terms_of_use():
        return render_page(TERMS_TEMPLATE, "Terms of Use")

    @app.route("/signup", methods=["GET", "POST"])
    def signup():
        if g.current_user:
            return redirect(url_for("dashboard"))
        values = {
            "name": "",
            "email": "",
            "privacy_consent": False,
            "terms_consent": False,
        }
        error = None
        if request.method == "POST":
            validate_csrf()
            name = request.form.get("name", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            privacy_consent = request.form.get("privacy_consent") == "yes"
            terms_consent = request.form.get("terms_consent") == "yes"
            values = {
                "name": name,
                "email": email,
                "privacy_consent": privacy_consent,
                "terms_consent": terms_consent,
            }
            if not name or len(name) > 80:
                error = "Enter a name of 1 to 80 characters."
            elif "@" not in email or len(email) > 254:
                error = "Enter a valid email address."
            elif len(password) < 12:
                error = "Password must be at least 12 characters long."
            elif not re.search(r"[A-Z]", password):
                error = "Password must include an uppercase letter."
            elif not re.search(r"[a-z]", password):
                error = "Password must include a lowercase letter."
            elif not re.search(r"[0-9]", password):
                error = "Password must include a number."
            elif not re.search(r"[^A-Za-z0-9]", password):
                error = "Password must include a special character."
            elif password != confirm_password:
                error = "Passwords do not match."
            elif not privacy_consent or not terms_consent:
                error = "Read and accept the Privacy Notice and Terms of Use to create an account."
            else:
                try:
                    cursor = get_db().execute(
                        """
                        INSERT INTO users (
                            name, email, password_hash, privacy_consent_at, terms_consent_at
                        ) VALUES (?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                        """,
                        (name, email, generate_password_hash(password)),
                    )
                    get_db().commit()
                except sqlite3.IntegrityError:
                    error = "An account with that email already exists. Try signing in."
                else:
                    session.clear()
                    session["user_id"] = cursor.lastrowid
                    get_db().execute(
                        "INSERT INTO user_activity (user_id, description) VALUES (?, ?)",
                        (cursor.lastrowid, "Created a VALORA account"),
                    )
                    get_db().commit()
                    flash("Account created. Next, complete your financial profile.", "success")
                    return redirect(url_for("profile"))
        return render_page(SIGNUP_TEMPLATE, "Create account", error=error, values=values)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.current_user:
            return redirect(url_for("dashboard"))
        values = {"email": ""}
        error = None
        if request.method == "POST":
            validate_csrf()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            values = {"email": email}
            user = get_db().execute(
                "SELECT id, password_hash FROM users WHERE email = ?", (email,)
            ).fetchone()
            if user is None or not check_password_hash(user["password_hash"], password):
                error = "Email or password not recognized."
            else:
                session.clear()
                session["user_id"] = user["id"]
                flash("You are signed in.", "success")
                return redirect(url_for("dashboard"))
        return render_page(LOGIN_TEMPLATE, "Sign in", error=error, values=values)

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        email = ""
        error = None
        message = None
        if request.method == "POST":
            validate_csrf()
            email = request.form.get("email", "").strip().lower()
            if not current_app.config["SMTP_HOST"] or not current_app.config["SMTP_FROM"]:
                error = (
                    "Password recovery email is not configured yet. Contact the "
                    "VALORA project administrator."
                )
            elif len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                error = "Enter a valid account email address."
            else:
                connection = get_db()
                attempt_key = hmac.new(
                    current_app.config["SECRET_KEY"].encode("utf-8"),
                    f"{email}\0{request.remote_addr or ''}".encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
                attempts = connection.execute(
                    """
                    SELECT COUNT(*) AS count
                    FROM password_reset_attempts
                    WHERE attempt_key = ?
                      AND created_at >= datetime('now', '-15 minutes')
                    """,
                    (attempt_key,),
                ).fetchone()["count"]
                connection.execute(
                    "DELETE FROM password_reset_attempts WHERE created_at < datetime('now', '-1 day')"
                )
                if attempts < 3:
                    connection.execute(
                        "INSERT INTO password_reset_attempts (attempt_key) VALUES (?)",
                        (attempt_key,),
                    )
                    connection.commit()
                user = (
                    connection.execute(
                        "SELECT id FROM users WHERE email = ?", (email,)
                    ).fetchone()
                    if attempts < 3
                    else None
                )
                if user is not None:
                    token = secrets.token_urlsafe(32)
                    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
                    expires_at = (
                        datetime.now(timezone.utc) + timedelta(minutes=30)
                    ).isoformat()
                    connection.execute(
                        "DELETE FROM password_reset_tokens WHERE user_id = ?",
                        (user["id"],),
                    )
                    connection.execute(
                        """
                        INSERT INTO password_reset_tokens (token_hash, user_id, expires_at)
                        VALUES (?, ?, ?)
                        """,
                        (token_hash, user["id"], expires_at),
                    )
                    connection.commit()
                    reset_url = (
                        f"{current_app.config['PASSWORD_RESET_BASE_URL']}"
                        f"/reset-password/{token}"
                    )
                    try:
                        send_password_reset_email(email, reset_url)
                    except (smtplib.SMTPException, OSError) as mail_error:
                        connection.execute(
                            "DELETE FROM password_reset_tokens WHERE token_hash = ?",
                            (token_hash,),
                        )
                        connection.commit()
                        current_app.logger.error(
                            "Password reset email delivery failed (%s).",
                            type(mail_error).__name__,
                        )
                message = (
                            "If an account exists and email delivery is available, a reset "
                            "link will arrive within a few minutes. The link expires in "
                            "30 minutes. If it does not arrive, contact the project administrator."
                        )
        return render_page(
            FORGOT_PASSWORD_TEMPLATE,
            "Recover password",
            error=error,
            message=message,
            email=email,
        )

    @app.route("/reset-password/<token>", methods=["GET", "POST"])
    def reset_password(token: str):
        if len(token) > 128:
            abort(404)
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        reset_record = get_db().execute(
            """
            SELECT user_id, expires_at
            FROM password_reset_tokens
            WHERE token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if reset_record is None:
            abort(404)
        try:
            expires_at = datetime.fromisoformat(reset_record["expires_at"])
        except ValueError:
            current_app.logger.error("Invalid password reset token expiry in database.")
            abort(404)
        if expires_at <= datetime.now(timezone.utc):
            get_db().execute(
                "DELETE FROM password_reset_tokens WHERE token_hash = ?",
                (token_hash,),
            )
            get_db().commit()
            return render_page(
                RESET_PASSWORD_TEMPLATE,
                "Reset password",
                token=token,
                error="This reset link has expired. Request a new one.",
                token_valid=False,
            ), 410

        error = None
        if request.method == "POST":
            validate_csrf()
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")
            if len(password) < 12:
                error = "Password must be at least 12 characters."
            elif not re.search(r"[A-Z]", password):
                error = "Password must include an uppercase letter."
            elif not re.search(r"[a-z]", password):
                error = "Password must include a lowercase letter."
            elif not re.search(r"[0-9]", password):
                error = "Password must include a number."
            elif not re.search(r"[^A-Za-z0-9]", password):
                error = "Password must include a special character."
            elif password != confirm_password:
                error = "Passwords do not match."
            else:
                connection = get_db()
                connection.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (
                        generate_password_hash(password),
                        reset_record["user_id"],
                    ),
                )
                connection.execute(
                    "DELETE FROM password_reset_tokens WHERE user_id = ?",
                    (reset_record["user_id"],),
                )
                connection.commit()
                session.clear()
                flash("Your password was reset. Sign in with your new password.", "success")
                return redirect(url_for("login"))
        return render_page(
            RESET_PASSWORD_TEMPLATE,
            "Reset password",
            token=token,
            error=error,
            token_valid=True,
        )

    @app.post("/logout")
    def logout():
        validate_csrf()
        session.clear()
        flash("You have signed out.", "success")
        return redirect(url_for("home"))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        existing = get_profile(g.current_user["id"])
        if (
            request.method == "GET"
            and existing is not None
            and request.args.get("edit") != "1"
        ):
            details = get_financial_details(g.current_user["id"])
            dashboard_values = financial_dashboard_values(existing, details)
            assessment = assess_investment_profile(existing, details)
            return render_page(
                PROFILE_DASHBOARD_TEMPLATE,
                "My financial profile",
                user_name=g.current_user["name"].split()[0],
                details_values=profile_details_form_values(details, existing),
                format_mxn=format_mxn,
                **dashboard_values,
                **assessment,
            )
        values = profile_form_values(existing)
        error = None
        if request.method == "POST":
            validate_csrf()
            values = {key: request.form.get(key, "").strip() for key in values}
            try:
                monthly_income_cents = parse_money_to_cents(values["monthly_income"])
                starting_balance_cents = parse_money_to_cents(values["starting_balance"])
                horizon_years = int(values["horizon_years"])
            except (InvalidOperation, ValueError):
                error = "Enter valid amounts and select an available time horizon."
            else:
                objective = values["objective"]
                decline_response = values["decline_response"]
                experience = values["experience"]
                if horizon_years not in HORIZONS:
                    error = "Choose one of the listed investment horizons."
                elif objective not in OBJECTIVE_LABELS:
                    error = "Choose one of the listed objectives."
                elif decline_response not in dict(DECLINE_RESPONSES):
                    error = "Choose one of the listed responses."
                elif experience not in dict(EXPERIENCES):
                    error = "Choose one of the listed experience levels."
                else:
                    profile_values = {
                        "monthly_income_cents": monthly_income_cents,
                        "starting_balance_cents": starting_balance_cents,
                        "objective": objective,
                        "horizon_years": horizon_years,
                        "decline_response": decline_response,
                        "experience": experience,
                    }
                    existing_details = get_financial_details(g.current_user["id"])
                    if (
                        existing is not None
                        and existing_details is not None
                        and existing_details["monthly_net_income_cents"]
                        == existing["monthly_income_cents"]
                    ):
                        get_db().execute(
                            """
                            UPDATE financial_details
                            SET monthly_net_income_cents = ?, updated_at = CURRENT_TIMESTAMP
                            WHERE user_id = ?
                            """,
                            (monthly_income_cents, g.current_user["id"]),
                        )
                        existing_details = get_financial_details(
                            g.current_user["id"]
                        )
                    assessment = assess_investment_profile(
                        profile_values,
                        existing_details,
                    )
                    investor_profile = assessment["investor_profile"]
                    save_financial_profile(
                        get_db(),
                        user_id=g.current_user["id"],
                        monthly_income_cents=monthly_income_cents,
                        starting_balance_cents=starting_balance_cents,
                        objective=objective,
                        horizon_years=horizon_years,
                        decline_response=decline_response,
                        experience=experience,
                        investor_profile=investor_profile,
                    )
                    get_db().execute(
                        "INSERT INTO user_activity (user_id, description) VALUES (?, ?)",
                        (
                            g.current_user["id"],
                            "Completed or updated a financial profile",
                        ),
                    )
                    get_db().commit()
                    synchronize_portfolio_profile(
                        get_db(),
                        g.current_user["id"],
                        investor_profile,
                    )
                    flash("Your profile and portfolio are ready.", "success")
                    return redirect(url_for("profile"))
        return render_page(
            PROFILE_TEMPLATE,
            "Financial profile",
            error=error,
            values=values,
            objectives=OBJECTIVES,
            horizons=HORIZONS,
            experiences=EXPERIENCES,
            decline_responses=DECLINE_RESPONSES,
        )

    @app.post("/profile/details")
    @login_required
    def save_profile_details():
        validate_csrf()
        if get_profile(g.current_user["id"]) is None:
            return redirect(url_for("profile"))

        values = {
            "income_basis": request.form.get("income_basis", "").strip(),
            "monthly_net_income": request.form.get("monthly_net_income", "").strip(),
            "monthly_savings": request.form.get("monthly_savings", "").strip(),
            "age": request.form.get("age", "").strip(),
            "employment_status": request.form.get("employment_status", "").strip(),
            "occupation": request.form.get("occupation", "").strip(),
            "income_stability": request.form.get("income_stability", "").strip(),
            "income_sources": request.form.get("income_sources", "").strip(),
            "monthly_expenses": request.form.get("monthly_expenses", "").strip(),
            "monthly_debt_payments": request.form.get("monthly_debt_payments", "").strip(),
            "liquid_savings": request.form.get("liquid_savings", "").strip(),
            "total_liabilities": request.form.get("total_liabilities", "").strip(),
            "total_assets": request.form.get("total_assets", "").strip(),
        }
        if values["income_basis"] not in {"unknown", "questionnaire", "custom"}:
            flash("Choose how the dashboard should use your questionnaire income.", "error")
            return redirect(url_for("profile"))
        try:
            age = int(values["age"]) if values["age"] else None
            if values["income_basis"] == "questionnaire":
                monthly_net_income_cents = get_profile(g.current_user["id"])[
                    "monthly_income_cents"
                ]
            elif values["income_basis"] == "custom":
                monthly_net_income_cents = parse_optional_money(
                    values["monthly_net_income"]
                )
                if monthly_net_income_cents is None:
                    raise ValueError("A different take-home income amount is required.")
            else:
                monthly_net_income_cents = None
            monthly_savings_cents = parse_optional_money(values["monthly_savings"])
            monthly_expenses_cents = parse_optional_money(values["monthly_expenses"])
            monthly_debt_payments_cents = parse_optional_money(
                values["monthly_debt_payments"]
            )
            liquid_savings_cents = parse_optional_money(values["liquid_savings"])
            total_liabilities_cents = parse_optional_money(values["total_liabilities"])
            total_assets_cents = parse_optional_money(values["total_assets"])
        except (InvalidOperation, ValueError):
            flash("Enter valid non-negative amounts and a whole-number age.", "error")
            return redirect(url_for("profile"))

        if age is not None and not 0 <= age <= 120:
            flash("Enter an age from 0 to 120, or leave it blank.", "error")
            return redirect(url_for("profile"))
        if (
            len(values["employment_status"]) > 80
            or len(values["occupation"]) > 120
            or len(values["income_sources"]) > 240
            or values["income_stability"] not in {"", "Stable", "Variable", "Seasonal", "Other"}
        ):
            flash("Review the optional profile details and try again.", "error")
            return redirect(url_for("profile"))

        with get_db():
            get_db().execute(
                """
                INSERT INTO financial_details (
                    user_id, monthly_expenses_cents, total_debt_cents,
                    monthly_net_income_cents, monthly_savings_cents,
                    monthly_debt_payments_cents, liquid_savings_cents,
                    total_liabilities_cents, total_assets_cents, age,
                    employment_status, occupation, income_stability, income_sources
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    monthly_expenses_cents = excluded.monthly_expenses_cents,
                    monthly_net_income_cents = excluded.monthly_net_income_cents,
                    monthly_savings_cents = excluded.monthly_savings_cents,
                    monthly_debt_payments_cents = excluded.monthly_debt_payments_cents,
                    liquid_savings_cents = excluded.liquid_savings_cents,
                    total_liabilities_cents = excluded.total_liabilities_cents,
                    total_assets_cents = excluded.total_assets_cents,
                    age = excluded.age,
                    employment_status = excluded.employment_status,
                    occupation = excluded.occupation,
                    income_stability = excluded.income_stability,
                    income_sources = excluded.income_sources,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    g.current_user["id"],
                    monthly_expenses_cents,
                    None,
                    monthly_net_income_cents,
                    monthly_savings_cents,
                    monthly_debt_payments_cents,
                    liquid_savings_cents,
                    total_liabilities_cents,
                    total_assets_cents,
                    age,
                    values["employment_status"] or None,
                    values["occupation"] or None,
                    values["income_stability"] or None,
                    values["income_sources"] or None,
                ),
            )
        current_profile = get_profile(g.current_user["id"])
        current_details = get_financial_details(g.current_user["id"])
        assessment = assess_investment_profile(current_profile, current_details)
        synchronize_portfolio_profile(
            get_db(),
            g.current_user["id"],
            assessment["investor_profile"],
        )
        flash("Your optional financial details were saved.", "success")
        return redirect(url_for("profile"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        profile_row = get_profile(g.current_user["id"])
        if profile_row is None:
            return redirect(url_for("profile"))
        favorite_count = get_db().execute(
            "SELECT COUNT(*) AS count FROM favorites WHERE user_id = ?",
            (g.current_user["id"],),
        ).fetchone()["count"]
        details = get_financial_details(g.current_user["id"])
        recommendations = assess_investment_profile(profile_row, details)
        return render_page(
            OVERVIEW_TEMPLATE,
            "Overview",
            user_name=g.current_user["name"].split()[0],
            favorite_count=favorite_count,
            format_mxn=format_mxn,
            **recommendations,
        )

    @app.get("/my-portfolio")
    @login_required
    def my_portfolio():
        profile_row = get_profile(g.current_user["id"])
        if profile_row is None:
            return redirect(url_for("profile"))
        portfolio = get_db().execute(
            "SELECT id FROM portfolios WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (g.current_user["id"],),
        ).fetchone()
        if portfolio is None:
            abort(404)
        return render_portfolio(portfolio["id"])

    @app.get("/portfolio/<int:portfolio_id>")
    @login_required
    def portfolio_detail(portfolio_id: int):
        return render_portfolio(portfolio_id)

    @app.get("/activity")
    @login_required
    def activity():
        transactions = get_db().execute(
            """
            SELECT t.description, t.amount_cents, t.created_at
            FROM transactions AS t
            JOIN portfolios AS p ON p.id = t.portfolio_id
            WHERE p.user_id = ? AND t.is_simulated = 1
            ORDER BY t.created_at DESC, t.id DESC
            """,
            (g.current_user["id"],),
        ).fetchall()
        user_events = get_db().execute(
            """
            SELECT description, created_at
            FROM user_activity
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            """,
            (g.current_user["id"],),
        ).fetchall()
        items = [
            {
                "description": row["description"],
                "amount_cents": row["amount_cents"],
                "created_at": row["created_at"],
            }
            for row in transactions
        ]
        items.extend(
            {
                "description": row["description"],
                "amount_cents": None,
                "created_at": row["created_at"],
            }
            for row in user_events
        )
        items.sort(key=lambda item: item["created_at"], reverse=True)
        return render_page(
            ACTIVITY_TEMPLATE,
            "Account activity",
            activity_items=items,
            format_mxn=format_mxn,
        )

    def market_api_client():
        demo_mode = current_app.config["MARKET_DATA_DEMO_MODE"]
        if (
            not demo_mode
            and not current_app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"]
        ):
            return None, (jsonify({"error": "Market data display rights are not enabled."}), 503)
        client = current_app.config["MARKET_DATA_CLIENT"]
        if not client.is_configured:
            return None, (jsonify({"error": "Market data is not configured on the server."}), 503)
        return client, None

    def validate_market_symbol(symbol: str) -> str:
        normalized = symbol.strip().upper()
        if not ASSET_SYMBOL_PATTERN.fullmatch(normalized):
            abort(400, description="A valid market symbol is required.")
        return normalized

    def api_error_response(error: MarketDataError):
        status = 429 if "rate limit" in str(error).casefold() else 502
        return jsonify({"error": str(error), "provider": "Twelve Data"}), status

    @app.get("/api/market/latest-price/<path:symbol>")
    @login_required
    def api_latest_price(symbol: str):
        client, error_response = market_api_client()
        if error_response:
            return error_response
        symbol = validate_market_symbol(symbol)
        try:
            latest = client.get_latest_price(
                symbol, force_refresh=request.args.get("refresh") == "1"
            )
        except MarketDataError as error:
            return api_error_response(error)
        return jsonify(
            {
                **latest,
                "data_mode": client.data_mode,
            }
        )

    @app.get("/api/market/quote/<path:symbol>")
    @login_required
    def api_market_quote(symbol: str):
        client, error_response = market_api_client()
        if error_response:
            return error_response
        symbol = validate_market_symbol(symbol)
        try:
            quote, provider_response = client.get_quote_response(
                symbol, force_refresh=request.args.get("refresh") == "1"
            )
        except MarketDataError as error:
            return api_error_response(error)
        return jsonify(
            {
                "quote": quote,
                "provider_response": redact_provider_secrets(provider_response),
                "provider": getattr(client, "provider_name", "Twelve Data"),
                "data_mode": client.data_mode,
            }
        )

    @app.get("/api/market/time-series/<path:symbol>")
    @login_required
    def api_market_time_series(symbol: str):
        client, error_response = market_api_client()
        if error_response:
            return error_response
        symbol = validate_market_symbol(symbol)
        selected_range = request.args.get("range", "1M").upper()
        if selected_range not in TIME_RANGES:
            abort(400, description="Choose a supported historical range.")
        interval, outputsize = TIME_RANGES[selected_range]
        start_date = (
            date.today().replace(month=1, day=1).isoformat()
            if selected_range == "YTD"
            else None
        )
        end_date = date.today().isoformat() if selected_range == "YTD" else None
        try:
            history = client.get_time_series(
                symbol,
                interval,
                outputsize,
                force_refresh=request.args.get("refresh") == "1",
                start_date=start_date,
                end_date=end_date,
            )
        except MarketDataError as error:
            return api_error_response(error)
        return jsonify(
            {
                **history,
                "range": selected_range,
                "data_mode": client.data_mode,
            }
        )

    @app.get("/api/market/indices")
    @app.get("/api/market/category/<category>")
    @login_required
    def api_market_category(category: str = "indices"):
        client, error_response = market_api_client()
        if error_response:
            return error_response
        category = category.strip().casefold()
        categories_by_key = {item["key"]: item for item in MARKET_CATEGORIES}
        if category == "indices":
            symbols = tuple(item["symbol"] for item in INDEX_INSTRUMENTS)
        elif category in categories_by_key:
            symbols = categories_by_key[category]["symbols"]
        else:
            abort(404)
        refresh = request.args.get("refresh") == "1"
        results = []
        for symbol in symbols:
            try:
                quote = (
                    client.get_quote(symbol, force_refresh=True)
                    if refresh
                    else client.get_cached_quote(symbol)
                )
            except MarketDataError as error:
                results.append(
                    {"symbol": symbol, "status": "Data unavailable", "error": str(error)}
                )
                continue
            results.append(
                {
                    "symbol": symbol,
                    "status": "available" if quote else "Data unavailable",
                    "quote": quote,
                }
            )
        return jsonify(
            {
                "category": category,
                "provider": getattr(client, "provider_name", "Twelve Data"),
                "data_mode": client.data_mode,
                "results": results,
            }
        )

    @app.get("/marketplace")
    @login_required
    def marketplace():
        search = request.args.get("q", "").strip()[:80]
        category = request.args.get("category", "stocks").strip().casefold()
        category_by_key = {item["key"]: item for item in MARKET_CATEGORIES}
        if category not in category_by_key:
            category = "stocks"
        sort_option = request.args.get("sort", "change")
        if sort_option not in {"price", "change", "volume", "market_cap"}:
            sort_option = "change"

        client = current_app.config["MARKET_DATA_CLIENT"]
        selected_category = category_by_key[category]
        symbol_universe = selected_category["symbols"]
        if category == "indices":
            symbol_universe = tuple(item["symbol"] for item in INDEX_INSTRUMENTS)

        search_results: list[dict[str, str]] = []
        market_message = ""
        demo_mode = current_app.config["MARKET_DATA_DEMO_MODE"]
        display_license_confirmed = (
            current_app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"] or demo_mode
        )
        if not display_license_confirmed:
            market_message = "Data unavailable; Premium is not yet enabled."
        elif not client.is_configured:
            market_message = "Data unavailable; Premium is not yet enabled."
        elif search:
            try:
                search_results = client.search_symbols(search)
                if not search_results:
                    market_message = "Data unavailable; Premium is not yet enabled."
            except MarketDataError:
                current_app.logger.exception("Marketplace symbol search failed")
                market_message = "Data unavailable; Premium is not yet enabled."
        elif not symbol_universe:
            market_message = "Data unavailable; Premium is not yet enabled."
        elif not any(client.get_cached_quote(symbol) for symbol in symbol_universe):
            market_message = "Data unavailable; Premium is not yet enabled."

        favorite_rows = get_db().execute(
            "SELECT ticker FROM favorites WHERE user_id = ?",
            (g.current_user["id"],),
        ).fetchall()
        favorite_tickers = {row["ticker"] for row in favorite_rows}
        search_lower = search.casefold()
        instruments = []
        for symbol in symbol_universe:
            quote = (
                client.get_cached_quote(symbol)
                if display_license_confirmed
                else None
            )
            known_name = next(
                (item["name"] for item in INDEX_INSTRUMENTS if item["symbol"] == symbol),
                symbol,
            )
            if search_lower and search_lower not in symbol.casefold() and not (
                quote
                and quote.get("name")
                and search_lower in quote["name"].casefold()
            ):
                continue
            instruments.append(
                {
                    "symbol": symbol,
                    "name": quote.get("name") if quote else known_name,
                    "quote": quote,
                }
            )
        sort_fields = {
            "price": "price",
            "change": "percent_change",
            "volume": "volume",
            "market_cap": "market_cap",
        }
        available_instruments = [
            item
            for item in instruments
            if item["quote"] is not None
            and item["quote"].get(sort_fields[sort_option]) is not None
        ]
        unavailable_instruments = [
            item for item in instruments if item not in available_instruments
        ]
        available_instruments.sort(
            key=lambda item: item["quote"][sort_fields[sort_option]],
            reverse=True,
        )
        instruments = available_instruments + unavailable_instruments
        quote_rows = [
            item["quote"]
            for item in instruments
            if item["quote"] is not None
        ]
        by_change = [
            item for item in quote_rows if item.get("percent_change") is not None
        ]
        gainers = sorted(
            (item for item in by_change if item["percent_change"] > 0),
            key=lambda item: item["percent_change"],
            reverse=True,
        )[:5]
        losers = sorted(
            (item for item in by_change if item["percent_change"] < 0),
            key=lambda item: item["percent_change"],
        )[:5]
        most_active = sorted(
            (item for item in quote_rows if item.get("volume") is not None),
            key=lambda item: item["volume"],
            reverse=True,
        )[:5]
        performance_rows = []
        max_change = max(
            (abs(item["percent_change"]) for item in by_change),
            default=Decimal(0),
        )
        for item in by_change:
            value = item["percent_change"]
            performance_rows.append(
                {
                    "symbol": item["symbol"],
                    "value": value,
                    "width": float(abs(value) / max_change * 100)
                    if max_change
                    else 0,
                }
            )
        index_quotes = {
            item["symbol"]: (
                client.get_cached_quote(item["symbol"])
                if display_license_confirmed
                else None
            )
            for item in INDEX_INSTRUMENTS
        }
        mover_groups = (
            ("Top gainers", gainers, "change"),
            ("Top losers", losers, "change"),
            ("Most active by volume", most_active, "volume"),
        )
        return render_page(
            MARKETPLACE_TEMPLATE,
            "Market discovery",
            indices=INDEX_INSTRUMENTS,
            index_quotes=index_quotes,
            categories=MARKET_CATEGORIES,
            category=category,
            search_results=search_results,
            instruments=instruments,
            mover_groups=mover_groups,
            performance_rows=performance_rows,
            market_message=market_message,
            provider_name=getattr(client, "provider_name", "Twelve Data"),
            data_mode=client.data_mode,
            demo_mode=demo_mode,
            search=search,
            sort_option=sort_option,
            favorites=favorite_tickers,
            favorite_count=len(favorite_tickers),
            format_price=format_market_price,
            format_change=format_market_change,
            format_percent=format_market_percent,
            format_volume=format_market_volume,
            request=request,
        )

    @app.post("/marketplace/refresh")
    @login_required
    def refresh_market_data():
        validate_csrf()
        category = request.form.get("category", "stocks").strip().casefold()
        category_by_key = {item["key"]: item for item in MARKET_CATEGORIES}
        if category not in category_by_key:
            category = "stocks"
        client = current_app.config["MARKET_DATA_CLIENT"]
        demo_mode = current_app.config["MARKET_DATA_DEMO_MODE"]
        if demo_mode:
            refreshed = client.reset_quotes()
            flash(f"Reset {refreshed} values.", "success")
        elif not current_app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"]:
            flash(
                "Confirm written market-data display rights before requesting quotes.",
                "error",
            )
        elif not client.is_configured:
            flash(
                "Market data is not connected. Configure the provider key on the server.",
                "error",
            )
        else:
            symbols = category_by_key[category]["symbols"]
            if category == "indices":
                symbols = tuple(item["symbol"] for item in INDEX_INSTRUMENTS)
            if not symbols:
                flash(
                    "Search for a provider-supported instrument in this category.",
                    "error",
                )
            else:
                refreshed = 0
                unavailable_symbols: list[tuple[str, str]] = []
                selected_symbols = symbols[:8]
                for symbol in selected_symbols:
                    try:
                        client.get_quote(symbol, force_refresh=True)
                        refreshed += 1
                    except MarketDataError as error:
                        unavailable_symbols.append((symbol, str(error)))
                        if any(
                            term in str(error).casefold()
                            for term in ("rate limit", "credit", "quota")
                        ):
                            break
                if unavailable_symbols:
                    unavailable_summary = "; ".join(
                        f"{symbol}: {message}"
                        for symbol, message in unavailable_symbols[:2]
                    )
                    remaining_failures = len(unavailable_symbols) - 2
                    if remaining_failures > 0:
                        unavailable_summary += (
                            f"; and {remaining_failures} additional symbol(s)"
                        )
                    flash(
                        f"Updated {refreshed} of {len(selected_symbols)} quotes. "
                        f"Provider errors: {unavailable_summary}.",
                        "error",
                    )
                else:
                    flash(f"Updated {refreshed} quotes from Twelve Data.", "success")
        return redirect(
            url_for(
                "marketplace",
                category=category,
                q=request.form.get("q", "").strip()[:80],
            )
        )

    @app.get("/instruments/<path:symbol>")
    @login_required
    def asset_detail(symbol: str):
        symbol = symbol.strip().upper()
        if not ASSET_SYMBOL_PATTERN.fullmatch(symbol):
            abort(404)
        selected_range = request.args.get("range", "1M").upper()
        if selected_range not in TIME_RANGES:
            selected_range = "1M"
        interval, outputsize = TIME_RANGES[selected_range]
        start_date = (
            date.today().replace(month=1, day=1).isoformat()
            if selected_range == "YTD"
            else None
        )
        end_date = date.today().isoformat() if selected_range == "YTD" else None
        client = current_app.config["MARKET_DATA_CLIENT"]
        quote = None
        chart_points = ""
        history_points: list[dict[str, Any]] = []
        history_message = ""
        force_refresh = request.args.get("refresh") == "1"
        demo_mode = current_app.config["MARKET_DATA_DEMO_MODE"]
        if (
            not demo_mode
            and not current_app.config["MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"]
        ):
            history_message = "Data unavailable; Premium is not yet enabled."
        elif not client.is_configured:
            history_message = "Data unavailable; Premium is not yet enabled."
        else:
            try:
                quote = client.get_quote(symbol, force_refresh=force_refresh)
            except MarketDataError:
                current_app.logger.exception("Instrument quote request failed")
                history_message = "Data unavailable; Premium is not yet enabled."
            if demo_mode:
                history_message = "Data unavailable; Premium is not yet enabled."
            else:
                try:
                    history = client.get_time_series(
                        symbol,
                        interval,
                        outputsize,
                        force_refresh=force_refresh,
                        start_date=start_date,
                        end_date=end_date,
                    )
                    history_points = history["points"]
                    chart_points = build_market_chart_points(history_points)
                    if not chart_points:
                        history_message = (
                            "Data unavailable; Premium is not yet enabled."
                        )
                except MarketDataError:
                    current_app.logger.exception("Instrument history request failed")
                    history_message = "Data unavailable; Premium is not yet enabled."
        is_favorite = get_db().execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND ticker = ?",
            (g.current_user["id"], symbol),
        ).fetchone() is not None
        category_label = next(
            (
                item["label"]
                for item in MARKET_CATEGORIES
                if symbol in item["symbols"]
            ),
            "Market",
        )
        if any(index["symbol"] == symbol for index in INDEX_INSTRUMENTS):
            category_label = "Indices"
        overview_message = (
            f"No verified business or fund description is available for {symbol}."
        )
        return render_page(
            COMPANY_DETAIL_TEMPLATE,
            f"{symbol} · Market details",
            symbol=symbol,
            quote=quote,
            is_favorite=is_favorite,
            provider_name=getattr(client, "provider_name", "Twelve Data"),
            data_mode=client.data_mode,
            demo_mode=demo_mode,
            time_ranges=TIME_RANGES.keys(),
            selected_range=selected_range,
            chart_points=chart_points,
            chart_count=len(history_points) if chart_points else 0,
            history_message=history_message,
            category_label=category_label,
            overview_message=overview_message,
            format_price=format_market_price,
            format_change=format_market_change,
            format_percent=format_market_percent,
            format_volume=format_market_volume,
            request=request,
        )

    @app.get("/portfolios/<portfolio_key>")
    @login_required
    def portfolio_catalog_detail(portfolio_key: str):
        item = MARKETPLACE_PORTFOLIOS.get(portfolio_key)
        if item is None:
            abort(404)
        return render_page(
            PORTFOLIO_CATALOG_DETAIL_TEMPLATE,
            f"{item['name']} portfolio",
            item=item,
            format_mxn=format_mxn,
        )

    @app.get("/companies/<path:ticker>")
    @login_required
    def company_detail(ticker: str):
        ticker = ticker.strip().upper()
        if not ASSET_SYMBOL_PATTERN.fullmatch(ticker):
            abort(404)
        return redirect(url_for("asset_detail", symbol=ticker))

    @app.get("/favorites")
    @login_required
    def favorites():
        rows = get_db().execute(
            """
            SELECT ticker
            FROM favorites
            WHERE user_id = ?
            ORDER BY created_at DESC, ticker
            """,
            (g.current_user["id"],),
        ).fetchall()
        client = current_app.config["MARKET_DATA_CLIENT"]
        display_license_confirmed = current_app.config[
            "MARKET_DATA_DISPLAY_LICENSE_CONFIRMED"
        ]
        demo_mode = current_app.config["MARKET_DATA_DEMO_MODE"]
        companies = [
            {
                "ticker": row["ticker"],
                "quote": (
                    client.get_cached_quote(row["ticker"])
                    if display_license_confirmed or demo_mode
                    else None
                ),
            }
            for row in rows
        ]
        return render_page(
            FAVORITES_TEMPLATE,
            "My watchlist",
            companies=companies,
            demo_mode=demo_mode,
            format_price=format_market_price,
            format_percent=format_market_percent,
            request=request,
        )

    @app.post("/favorites/<path:ticker>")
    @login_required
    def toggle_favorite(ticker: str):
        validate_csrf()
        ticker = ticker.strip().upper()
        if not ASSET_SYMBOL_PATTERN.fullmatch(ticker):
            abort(404)
        user_id = g.current_user["id"]
        connection = get_db()
        existing = connection.execute(
            "SELECT 1 FROM favorites WHERE user_id = ? AND ticker = ?",
            (user_id, ticker),
        ).fetchone()
        if existing:
            connection.execute(
                "DELETE FROM favorites WHERE user_id = ? AND ticker = ?",
                (user_id, ticker),
            )
            description = f"Removed {ticker} from watchlist"
            flash(f"{ticker} removed from watchlist.", "success")
        else:
            connection.execute(
                "INSERT INTO favorites (user_id, ticker) VALUES (?, ?)",
                (user_id, ticker),
            )
            description = f"Added {ticker} to watchlist"
            flash(f"{ticker} added to watchlist.", "success")
        connection.execute(
            "INSERT INTO user_activity (user_id, description) VALUES (?, ?)",
            (user_id, description),
        )
        connection.commit()

        return_to = request.form.get("next", "")
        parsed_return_to = urlsplit(return_to)
        if return_to.startswith("/") and not return_to.startswith("//") and not parsed_return_to.netloc:
            return redirect(return_to)
        return redirect(url_for("marketplace"))

    def render_portfolio(portfolio_id: int):
        portfolio = get_db().execute(
            """
            SELECT p.id, p.user_id, p.investor_profile, p.starting_balance_cents,
                   f.monthly_income_cents, f.objective, f.horizon_years,
                   f.decline_response, f.experience
            FROM portfolios AS p
            JOIN financial_profiles AS f ON f.user_id = p.user_id
            WHERE p.id = ? AND p.user_id = ?
            """,
            (portfolio_id, g.current_user["id"]),
        ).fetchone()
        if portfolio is None:
            abort(404)
        details = get_financial_details(portfolio["user_id"])
        recommendations = build_personalized_recommendations(
            portfolio,
            details,
            current_app.config["MARKET_DATA_CLIENT"],
        )
        return render_page(
            MY_PORTFOLIO_TEMPLATE,
            "My portfolio",
            format_mxn=format_mxn,
            **recommendations,
        )

    return app


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any):
        if g.current_user is None:
            flash("Sign in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def validate_csrf() -> None:
    submitted = request.form.get("csrf_token", "")
    expected = session.get("_csrf_token", "")
    if not expected or not hmac.compare_digest(submitted, expected):
        abort(400, description="The form expired. Reload the page and try again.")


def send_password_reset_email(recipient: str, reset_url: str) -> None:
    message = EmailMessage()
    message["Subject"] = "Reset your VALORA password"
    message["From"] = current_app.config["SMTP_FROM"]
    message["To"] = recipient
    message.set_content(
        "A password reset was requested for your VALORA account.\n\n"
        f"Use this one-time link within 30 minutes:\n{reset_url}\n\n"
        "If you did not request this, you can ignore this email."
    )

    host = current_app.config["SMTP_HOST"]
    port = current_app.config["SMTP_PORT"]
    timeout = 10
    if current_app.config["SMTP_USE_SSL"]:
        with smtplib.SMTP_SSL(
            host,
            port,
            timeout=timeout,
            context=ssl.create_default_context(),
        ) as server:
            _send_smtp_message(server, message)
    else:
        with smtplib.SMTP(host, port, timeout=timeout) as server:
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
            _send_smtp_message(server, message)


def _send_smtp_message(server: smtplib.SMTP, message: EmailMessage) -> None:
    username = current_app.config["SMTP_USERNAME"]
    password = current_app.config["SMTP_PASSWORD"]
    if username:
        server.login(username, password)
    server.send_message(message)


def get_db() -> sqlite3.Connection:
    if "database" not in g:
        connection = sqlite3.connect(current_app_database())
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        g.database = connection
    return g.database


def current_app_database() -> str:
    from flask import current_app

    return current_app.config["DATABASE"]


def initialize_database(path: str) -> None:
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path)
    try:
        connection.executescript(SCHEMA)
        existing_user_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(users)")
        }
        consent_columns = {
            "privacy_consent_at": "TEXT",
            "terms_consent_at": "TEXT",
        }
        for column, column_type in consent_columns.items():
            if column not in existing_user_columns:
                connection.execute(f"ALTER TABLE users ADD COLUMN {column} {column_type}")
        existing_columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(financial_details)")
        }
        detail_columns = {
            "monthly_net_income_cents": "INTEGER",
            "monthly_savings_cents": "INTEGER",
            "monthly_debt_payments_cents": "INTEGER",
            "liquid_savings_cents": "INTEGER",
            "total_liabilities_cents": "INTEGER",
        }
        for column, column_type in detail_columns.items():
            if column not in existing_columns:
                connection.execute(
                    f"ALTER TABLE financial_details ADD COLUMN {column} {column_type}"
                )
        connection.commit()
    finally:
        connection.close()


def get_profile(user_id: int) -> sqlite3.Row | None:
    return get_db().execute(
        "SELECT * FROM financial_profiles WHERE user_id = ?", (user_id,)
    ).fetchone()


def synchronize_portfolio_profile(
    connection: sqlite3.Connection,
    user_id: int,
    investor_profile: str,
) -> None:
    connection.execute(
        "UPDATE financial_profiles SET investor_profile = ? WHERE user_id = ?",
        (investor_profile, user_id),
    )
    connection.execute(
        "UPDATE portfolios SET investor_profile = ? WHERE user_id = ?",
        (investor_profile, user_id),
    )
    connection.commit()


def get_financial_details(user_id: int) -> sqlite3.Row | None:
    return get_db().execute(
        "SELECT * FROM financial_details WHERE user_id = ?", (user_id,)
    ).fetchone()


def profile_form_values(profile: sqlite3.Row | None) -> dict[str, str]:
    if profile is None:
        return {
            "monthly_income": "",
            "starting_balance": "",
            "objective": "home",
            "horizon_years": "5",
            "decline_response": "wait",
            "experience": "new",
        }
    return {
        "monthly_income": format_input_mxn(profile["monthly_income_cents"]),
        "starting_balance": format_input_mxn(profile["starting_balance_cents"]),
        "objective": profile["objective"],
        "horizon_years": str(profile["horizon_years"]),
        "decline_response": profile["decline_response"],
        "experience": profile["experience"],
    }

def profile_details_form_values(
    details: sqlite3.Row | None, profile: sqlite3.Row
) -> dict[str, str]:
    monthly_net_income_cents = (
        details["monthly_net_income_cents"] if details is not None else None
    )
    if monthly_net_income_cents is None:
        income_basis = "unknown"
    elif monthly_net_income_cents == profile["monthly_income_cents"]:
        income_basis = "questionnaire"
    else:
        income_basis = "custom"
    if details is None:
        return {
            "income_basis": income_basis,
            "monthly_net_income": "",
            "monthly_savings": "",
            "age": "",
            "employment_status": "",
            "occupation": "",
            "income_stability": "",
            "income_sources": "",
            "monthly_expenses": "",
            "monthly_debt_payments": "",
            "liquid_savings": "",
            "total_liabilities": "",
            "total_assets": "",
        }
    return {
        "age": str(details["age"]) if details["age"] is not None else "",
        "employment_status": details["employment_status"] or "",
        "occupation": details["occupation"] or "",
        "income_stability": details["income_stability"] or "",
        "income_sources": details["income_sources"] or "",
        "monthly_expenses": (
            format_input_mxn(details["monthly_expenses_cents"])
            if details["monthly_expenses_cents"] is not None
            else ""
        ),
        "monthly_debt_payments": (
            format_input_mxn(details["monthly_debt_payments_cents"])
            if details["monthly_debt_payments_cents"] is not None
            else ""
        ),
        "liquid_savings": (
            format_input_mxn(details["liquid_savings_cents"])
            if details["liquid_savings_cents"] is not None
            else ""
        ),
        "total_liabilities": (
            format_input_mxn(details["total_liabilities_cents"])
            if details["total_liabilities_cents"] is not None
            else ""
        ),
        "total_assets": (
            format_input_mxn(details["total_assets_cents"])
            if details["total_assets_cents"] is not None
            else ""
        ),
    }


def financial_dashboard_values(
    profile: sqlite3.Row, details: sqlite3.Row | None
) -> dict[str, Any]:
    monthly_income_cents = profile["monthly_income_cents"]
    monthly_net_income_cents = (
        details["monthly_net_income_cents"] if details is not None else None
    )
    monthly_savings_cents = (
        details["monthly_savings_cents"] if details is not None else None
    )
    monthly_expenses_cents = (
        details["monthly_expenses_cents"] if details is not None else None
    )
    monthly_debt_payments_cents = (
        details["monthly_debt_payments_cents"] if details is not None else None
    )
    liquid_savings_cents = (
        details["liquid_savings_cents"] if details is not None else None
    )
    total_liabilities_cents = (
        details["total_liabilities_cents"] if details is not None else None
    )
    total_assets_cents = details["total_assets_cents"] if details is not None else None
    net_worth_cents = (
        total_assets_cents - total_liabilities_cents
        if total_assets_cents is not None and total_liabilities_cents is not None
        else None
    )
    disposable_income_cents = (
        monthly_net_income_cents - monthly_expenses_cents - monthly_debt_payments_cents
        if monthly_net_income_cents is not None
        and monthly_expenses_cents is not None
        and monthly_debt_payments_cents is not None
        else None
    )
    chart_income_cents = (
        monthly_net_income_cents
        if monthly_net_income_cents is not None
        else monthly_income_cents
    )
    chart_income_label = (
        "Net income" if monthly_net_income_cents is not None
        else "Questionnaire income"
    )
    bar_maximum = max(chart_income_cents, monthly_expenses_cents or 0)
    income_bar_width = (
        round(chart_income_cents / bar_maximum * 100) if bar_maximum else 0
    )
    expense_bar_width = (
        round(monthly_expenses_cents / bar_maximum * 100)
        if monthly_expenses_cents is not None and bar_maximum
        else 0
    )
    if monthly_net_income_cents is not None and monthly_net_income_cents > 0:
        expense_ratio = (
            Decimal(monthly_expenses_cents) / Decimal(monthly_net_income_cents) * 100
            if monthly_expenses_cents is not None
            else None
        )
        debt_ratio = (
            Decimal(monthly_debt_payments_cents)
            / Decimal(monthly_net_income_cents)
            * 100
            if monthly_debt_payments_cents is not None
            else None
        )
        savings_rate = (
            Decimal(monthly_savings_cents) / Decimal(monthly_net_income_cents) * 100
            if monthly_savings_cents is not None
            else None
        )
    else:
        expense_ratio = None
        debt_ratio = None
        savings_rate = None

    ratio_unavailable_label = (
        "Not calculable (zero net income)"
        if monthly_net_income_cents == 0
        else "Not provided"
    )
    expense_ratio_label = (
        f"{expense_ratio:.1f}%" if expense_ratio is not None else ratio_unavailable_label
    )
    debt_to_income_label = (
        f"{debt_ratio:.1f}%" if debt_ratio is not None else ratio_unavailable_label
    )
    savings_rate_label = (
        f"{savings_rate:.1f}%" if savings_rate is not None else ratio_unavailable_label
    )
    savings_bar_width = (
        float(min(max(savings_rate, Decimal(0)), Decimal(100)))
        if savings_rate is not None
        else 0
    )
    emergency_fund_months = (
        Decimal(liquid_savings_cents) / Decimal(monthly_expenses_cents)
        if liquid_savings_cents is not None
        and monthly_expenses_cents is not None
        and monthly_expenses_cents > 0
        else None
    )
    emergency_fund_label = (
        f"{emergency_fund_months:.1f} months"
        if emergency_fund_months is not None
        else (
            "Not calculable (zero expenses)"
            if monthly_expenses_cents == 0 and liquid_savings_cents is not None
            else "Not provided"
        )
    )
    distribution_available = (
        monthly_net_income_cents is not None
        and monthly_net_income_cents > 0
        and monthly_expenses_cents is not None
        and monthly_debt_payments_cents is not None
        and monthly_savings_cents is not None
        and monthly_expenses_cents + monthly_debt_payments_cents + monthly_savings_cents
        <= monthly_net_income_cents
    )
    if distribution_available:
        expense_share = float(
            Decimal(monthly_expenses_cents) / Decimal(monthly_net_income_cents) * 100
        )
        debt_share = float(
            Decimal(monthly_debt_payments_cents) / Decimal(monthly_net_income_cents) * 100
        )
        savings_share = float(
            Decimal(monthly_savings_cents) / Decimal(monthly_net_income_cents) * 100
        )
        expense_plus_debt_share = expense_share + debt_share
        committed_share = expense_plus_debt_share + savings_share
        remaining_share_label = f"{100 - committed_share:.1f}%"
    else:
        expense_share = debt_share = savings_share = 0
        expense_plus_debt_share = committed_share = 0
        remaining_share_label = "Not available"
    return {
        "monthly_income_cents": monthly_income_cents,
        "monthly_net_income_cents": monthly_net_income_cents,
        "monthly_expenses_cents": monthly_expenses_cents,
        "monthly_savings_cents": monthly_savings_cents,
        "monthly_debt_payments_cents": monthly_debt_payments_cents,
        "liquid_savings_cents": liquid_savings_cents,
        "net_worth_cents": net_worth_cents,
        "disposable_income_cents": disposable_income_cents,
        "emergency_fund_label": emergency_fund_label,
        "savings_rate": savings_rate,
        "income_bar_width": income_bar_width,
        "expense_bar_width": expense_bar_width,
        "expense_share": expense_share,
        "debt_share": debt_share,
        "expense_plus_debt_share": expense_plus_debt_share,
        "committed_share": committed_share,
        "distribution_available": distribution_available,
        "remaining_share_label": remaining_share_label,
        "chart_income_cents": chart_income_cents,
        "chart_income_label": chart_income_label,
        "expense_ratio_label": expense_ratio_label,
        "debt_to_income_label": debt_to_income_label,
        "savings_rate_label": savings_rate_label,
        "savings_bar_width": savings_bar_width,
    }


def assess_investment_profile(
    profile: sqlite3.Row | dict[str, Any],
    details: sqlite3.Row | dict[str, Any] | None,
) -> dict[str, Any]:
    horizon_years = profile["horizon_years"]
    objective = profile["objective"]
    decline_response = profile["decline_response"]
    experience = profile["experience"]
    starting_balance_cents = profile["starting_balance_cents"]
    net_income = (
        details["monthly_net_income_cents"] if details is not None else None
    )
    expenses = details["monthly_expenses_cents"] if details is not None else None
    debt_payments = (
        details["monthly_debt_payments_cents"] if details is not None else None
    )
    liquid_savings = details["liquid_savings_cents"] if details is not None else None
    monthly_savings = (
        details["monthly_savings_cents"] if details is not None else None
    )
    total_assets = details["total_assets_cents"] if details is not None else None
    liabilities = (
        details["total_liabilities_cents"] if details is not None else None
    )
    income_stability = details["income_stability"] if details is not None else None
    disposable_income = (
        net_income - expenses - debt_payments
        if net_income is not None
        and expenses is not None
        and debt_payments is not None
        else None
    )
    debt_ratio = (
        Decimal(debt_payments) / Decimal(net_income)
        if net_income and net_income > 0 and debt_payments is not None
        else None
    )
    emergency_fund_months = (
        Decimal(liquid_savings) / Decimal(expenses)
        if liquid_savings is not None and expenses is not None and expenses > 0
        else None
    )
    net_worth = (
        total_assets - liabilities
        if total_assets is not None and liabilities is not None
        else None
    )
    reserve_shortfall_cents = (
        max(0, expenses * 3 - liquid_savings)
        if expenses is not None and liquid_savings is not None
        else None
    )
    available_capital_cents = (
        max(0, starting_balance_cents - reserve_shortfall_cents)
        if reserve_shortfall_cents is not None
        else starting_balance_cents
    )

    low_capacity_reasons = []
    if disposable_income is not None and disposable_income <= 0:
        low_capacity_reasons.append("monthly cash flow is not positive")
    if debt_ratio is not None and debt_ratio >= Decimal("0.40"):
        low_capacity_reasons.append("monthly debt payments are at least 40% of take-home income")
    if emergency_fund_months is not None and emergency_fund_months < 1:
        low_capacity_reasons.append("liquid savings cover less than one month of expenses")
    if net_worth is not None and net_worth < 0:
        low_capacity_reasons.append("reported liabilities exceed reported assets")
    if reserve_shortfall_cents is not None and reserve_shortfall_cents >= starting_balance_cents:
        low_capacity_reasons.append("the identified three-month reserve need uses the available capital")

    essential_inputs_present = all(
        value is not None
        for value in (net_income, expenses, debt_payments, liquid_savings)
    )
    if low_capacity_reasons:
        capacity = "Low"
        capacity_explanation = (
            "The saved financial details indicate " + "; ".join(low_capacity_reasons) + "."
        )
    elif (
        essential_inputs_present
        and disposable_income is not None
        and disposable_income > 0
        and net_worth is not None
        and net_worth >= 0
        and emergency_fund_months is not None
        and emergency_fund_months >= 3
        and debt_ratio is not None
        and debt_ratio <= Decimal("0.20")
        and monthly_savings is not None
        and monthly_savings > 0
        and income_stability == "Stable"
    ):
        capacity = "High"
        capacity_explanation = (
            "Saved details show positive monthly cash flow, debt payments at or below "
            "20% of take-home income, at least three months of liquid savings, positive "
            "net worth, savings, and stable income."
        )
    elif essential_inputs_present and disposable_income is not None and disposable_income > 0:
        capacity = "Moderate"
        capacity_explanation = (
            "Saved details show positive monthly cash flow, but do not meet every "
            "higher-capacity indicator."
        )
    else:
        capacity = "Limited data"
        capacity_explanation = (
            "Take-home income, expenses, debt payments, and liquid savings are not all "
            "available, so loss capacity cannot be confirmed. Growth classification is "
            "not assigned on missing information."
        )

    risk_tolerance_score = RISK_TOLERANCE.get(decline_response, 2)
    if decline_response == "sell":
        risk_tolerance_label = "Lower — you would sell most or all after a 10% decline"
    elif decline_response == "add":
        risk_tolerance_label = "Higher — you might consider adding after a 10% decline"
    else:
        risk_tolerance_label = "Moderate — you would wait and review your goal"

    if (
        horizon_years <= 3
        or decline_response == "sell"
        or capacity == "Low"
        or (objective == "home" and horizon_years <= 5)
    ):
        investor_profile = "Conservative"
    elif (
        horizon_years >= 7
        and decline_response == "add"
        and capacity == "High"
        and objective in {"retirement", "wealth"}
        and experience in {"some", "active"}
    ):
        investor_profile = "Growth"
    else:
        investor_profile = "Balanced"

    reasons = [
        f"Main objective: {OBJECTIVE_LABELS.get(objective, objective)}; planned horizon: {horizon_years} years.",
        f"Your 10% decline response indicates {risk_tolerance_label.casefold()}.",
        f"Financial capacity is assessed separately as {capacity.casefold()}: {capacity_explanation}",
        f"Reported monthly income is {format_mxn(profile['monthly_income_cents'])}; it is treated as take-home income only when you confirmed that in your existing financial details.",
        f"Available starting capital is {format_mxn(starting_balance_cents)}; the model reserves {format_mxn(reserve_shortfall_cents)} for a three-month expense buffer when both expenses and liquid savings are available."
        if reserve_shortfall_cents is not None
        else f"Available starting capital is {format_mxn(starting_balance_cents)}; the emergency reserve could not be calculated because existing expense or liquid-savings details are missing.",
    ]
    if details is not None:
        personal_context = [
            f"Age {details['age']}" if details["age"] is not None else "",
            f"employment status {details['employment_status']}" if details["employment_status"] else "",
            f"occupation {details['occupation']}" if details["occupation"] else "",
            f"income sources {details['income_sources']}" if details["income_sources"] else "",
        ]
        supplied_context = [item for item in personal_context if item]
        if supplied_context:
            reasons.append(
                "Your " + ", ".join(supplied_context)
                + " are retained as financial context; age and job title alone do not raise your risk classification."
            )
        if details["total_debt_cents"] is not None:
            reasons.append(
                f"Reported outstanding debt of {format_mxn(details['total_debt_cents'])} is noted; monthly debt payments determine cash-flow capacity."
            )
        if income_stability:
            reasons.append(
                f"You reported {income_stability.casefold()} income stability; this is considered when confirming higher financial capacity."
            )
    experience_labels = dict(EXPERIENCES)
    reasons.append(
        f"Investment experience: {experience_labels.get(experience, 'Not provided')}; "
        + (
            "recommendations favor simpler, diversified options and explain added complexity."
            if experience == "new"
            else "experience informs complexity but does not remove investment risk."
        )
    )
    profile_copy = PROFILE_PRESENTATION[investor_profile]
    profile_explanation = (
        f"{profile_copy['name']} reflects your saved goal and {horizon_years}-year "
        f"horizon, your response to a 10% decline, and a separate {capacity.casefold()} "
        "assessment of your financial capacity. "
        + (
            "Growth requires a long horizon, a higher tolerance, sufficient documented "
            "capacity, a long-term objective, and prior investment experience."
            if investor_profile == "Growth"
            else "A higher tolerance alone does not increase the profile when capacity, "
            "liquidity needs, objective, experience, or available information do not support it."
        )
    )
    return {
        "investor_profile": investor_profile,
        "investor_profile_label": profile_copy["name"],
        "risk_classification": profile_copy["risk"],
        "risk_tolerance_label": risk_tolerance_label,
        "risk_tolerance_score": risk_tolerance_score,
        "capacity_label": capacity,
        "capacity_explanation": capacity_explanation,
        "available_capital_cents": available_capital_cents,
        "starting_capital_cents": starting_balance_cents,
        "reserve_shortfall_cents": reserve_shortfall_cents,
        "reserve_explanation": (
            f"Sets aside {format_mxn(reserve_shortfall_cents)} to complete a three-month "
            "expense reserve before modeling investments."
            if reserve_shortfall_cents is not None
            else "Emergency-reserve data is incomplete; no reserve shortfall is assumed."
        ),
        "profile_explanation": profile_explanation,
        "assessment_reasons": reasons,
        "experience_label": experience_labels.get(experience, "Not provided"),
        "objective_label": OBJECTIVE_LABELS.get(objective, objective),
        "horizon_years": horizon_years,
    }


def build_personalized_recommendations(
    profile: sqlite3.Row | dict[str, Any],
    details: sqlite3.Row | dict[str, Any] | None,
    client: Any,
) -> dict[str, Any]:
    assessment = assess_investment_profile(profile, details)
    investor_profile = assessment["investor_profile"]
    profile_rules = PROFILE_PRESENTATION[investor_profile]
    capacity = assessment["capacity_label"]
    experience = profile["experience"]
    horizon_years = profile["horizon_years"]
    objective = profile["objective"]
    max_risk_score = profile_rules["max_risk_score"]
    if capacity == "Low":
        max_risk_score = min(max_risk_score, 1)
    elif capacity == "Limited data":
        max_risk_score = min(max_risk_score, 2)
    if experience == "new":
        max_risk_score = min(max_risk_score, 2)

    catalog_items: list[dict[str, Any]] = []
    for category in MARKET_CATEGORIES:
        category_key = category["key"]
        if category_key not in ASSET_RISK:
            continue
        for symbol in category["symbols"]:
            quote = client.get_cached_quote(symbol)
            metadata = ASSET_RISK[category_key]
            risk_score = metadata["score"]
            if category_key == "etfs" and symbol == "QQQ":
                risk_score = 3
            broad_fund = category_key == "etfs" and symbol in {"VT", "SPY", "VOO", "IVV"}
            risk_labels = {1: "Lower", 2: "Moderate", 3: "Higher", 4: "Very high"}
            minimum_horizon = metadata["minimum_horizon"]
            if category_key == "stocks":
                minimum_horizon = 7
            elif category_key == "etfs" and not broad_fund:
                minimum_horizon = 7
            direct_instrument = category_key != "indices"
            diversification = (
                "Broad basket exposure can spread issuer-specific risk; market risk remains."
                if broad_fund
                else "Exposure is concentrated in one issuer or asset class."
                if category_key == "stocks"
                else "Exposure is concentrated in this market or instrument type."
            )
            category_label = category["label"]
            name = quote.get("name") if quote else symbol
            risk = f"{risk_labels[risk_score]} (asset-type assessment)"
            horizon_ok = horizon_years >= minimum_horizon
            objective_fit = (
                objective in {"retirement", "wealth"}
                and horizon_years >= minimum_horizon
            ) or (
                objective == "home"
                and horizon_years >= minimum_horizon
                and risk_score <= 2
            )
            score = 70 - abs(
                risk_score - profile_rules["target_risk_score"]
            ) * 22
            if broad_fund:
                score += 15
            if objective_fit:
                score += 8
            if horizon_ok:
                score += 8
            else:
                score -= 24
            if experience == "new" and risk_score >= 3:
                score -= 12
            if assessment["risk_tolerance_score"] == 1 and risk_score >= 3:
                score -= 14
            score = max(0, min(100, score))

            if not direct_instrument:
                group = "explore"
                reason = (
                    "This listed index is a market benchmark, not an instrument available "
                    "for direct purchase in the current catalog. Use it to learn about "
                    "market performance; it has no model allocation."
                )
            elif assessment["available_capital_cents"] == 0:
                group = "not_suitable"
                reason = (
                    "No capital is currently available to invest."
                    if assessment["starting_capital_cents"] == 0
                    else "Your identified liquidity reserve currently uses all available investment capital; prioritize that need before taking investment risk."
                )
            elif risk_score > max_risk_score:
                group = (
                    "not_suitable"
                    if risk_score >= max_risk_score + 2 or capacity == "Low"
                    else "explore"
                )
                reason = (
                    f"Its {risk.casefold()} classification is above the current "
                    f"{assessment['risk_classification'].casefold()} risk limit. "
                    f"Your {assessment['risk_tolerance_label'].casefold()} and "
                    f"{capacity.casefold()} financial capacity are considered separately."
                )
            elif not horizon_ok and objective == "home":
                group = "not_suitable"
                reason = (
                    f"Your {horizon_years}-year horizon for {assessment['objective_label'].casefold()} "
                    f"is shorter than the {minimum_horizon}-year educational horizon used "
                    "for this asset type."
                )
            elif not horizon_ok or not objective_fit:
                group = "explore"
                reason = (
                    f"It may diversify the existing catalog, but its {minimum_horizon}-year "
                    f"educational horizon and {risk.casefold()} profile need to be weighed "
                    f"against your {assessment['objective_label'].casefold()} objective."
                )
            else:
                group = "recommended"
                reason = (
                    f"It fits your {assessment['investor_profile_label'].casefold()} "
                    f"profile and {horizon_years}-year horizon. {diversification} "
                    f"Your {experience_labels_value(experience).casefold()} experience "
                    "level is reflected in the amount of explanation shown."
                )

            if category_key == "indices":
                liquidity = "Not applicable for direct purchase; benchmark only."
                risks = "Index values fluctuate; the benchmark itself is not a purchasable product here."
            elif category_key in {"stocks", "etfs"}:
                liquidity = "Exchange-traded; current trading depth is not verified here."
                risks = (
                    "Market price declines, issuer or index concentration, and possible loss of capital."
                )
            elif category_key == "crypto":
                liquidity = "Varies by provider and trading venue; not verified here."
                risks = "Very high price volatility, custody and regulatory risks, and possible total loss."
            elif category_key == "forex":
                liquidity = "Varies by provider and trading venue; not verified here."
                risks = "Exchange-rate volatility, leverage if used, and possible rapid losses."
            else:
                liquidity = "Varies by contract and provider; not verified here."
                risks = "Supply and demand shocks, sharp price volatility, and possible loss of capital."
            experience_note = (
                "You indicated you are new to investing; review the fundamentals before considering complex or high-volatility assets."
                if experience == "new" and risk_score >= 3
                else ""
            )
            catalog_items.append(
                {
                    "symbol": symbol,
                    "name": name,
                    "asset_category": category_label,
                    "group": group,
                    "score": score,
                    "risk_score": risk_score,
                    "risk_label": risk,
                    "volatility": metadata["volatility"],
                    "liquidity": liquidity,
                    "horizon_label": f"{minimum_horizon}+ years (educational asset-type guide)",
                    "risks": risks,
                    "reason": reason,
                    "experience_note": experience_note,
                    "diversification": diversification,
                    "allocation_percent": 0,
                    "allocation_amount_cents": 0,
                }
            )

    group_titles = {
        "recommended": "Recommended for you",
        "explore": "Worth exploring",
        "not_suitable": "Not suitable for your current profile",
    }
    recommendation_groups = []
    for group_key in ("recommended", "explore", "not_suitable"):
        group_items = sorted(
            (item for item in catalog_items if item["group"] == group_key),
            key=lambda item: (-item["score"], item["symbol"]),
        )
        recommendation_groups.append(
            {"title": group_titles[group_key], "items": group_items}
        )

    recommended_by_symbol = {
        item["symbol"]: item
        for item in catalog_items
        if item["group"] == "recommended"
    }
    model_allocations = []
    allocated_percent = 0
    available_capital_cents = assessment["available_capital_cents"]
    for symbol, percent in PLAN_INVESTMENT_WEIGHTS[investor_profile]:
        item = recommended_by_symbol.get(symbol)
        if item is None:
            continue
        amount_cents = available_capital_cents * percent // 100
        item["allocation_percent"] = percent
        item["allocation_amount_cents"] = amount_cents
        allocated_percent += percent
        model_allocations.append(
            {
                "symbol": symbol,
                "name": item["name"],
                "percent": percent,
                "amount_cents": amount_cents,
                "purpose": item["diversification"],
            }
        )
    reserve_percent = 100 - allocated_percent
    reserve_amount = available_capital_cents - sum(
        item["amount_cents"] for item in model_allocations
    )
    model_allocations.append(
        {
            "symbol": "",
            "name": "Unallocated capital reserve",
            "percent": reserve_percent,
            "amount_cents": reserve_amount,
            "purpose": "Remains outside the model investments; this is not a new product or a return guarantee.",
        }
    )
    for group in recommendation_groups:
        for item in group["items"]:
            if item["allocation_percent"] == 0:
                item["allocation_amount_cents"] = 0

    missing_categories = []
    if not next(
        (category for category in MARKET_CATEGORIES if category["key"] == "bonds" and category["symbols"]),
        None,
    ):
        missing_categories.append(
            "Fixed-income/bond instruments are not present in the current catalog; no substitute product has been added."
        )
    missing_categories.append(
        "No cash or money-market product is listed; the reserve stays unallocated and is not an investment recommendation."
    )
    return {
        **assessment,
        "recommendation_groups": recommendation_groups,
        "model_allocations": model_allocations,
        "missing_categories": missing_categories,
    }


def experience_labels_value(experience: str) -> str:
    return dict(EXPERIENCES).get(experience, "Not provided")


def parse_money_to_cents(raw: str) -> int:
    value = Decimal(raw)
    if not value.is_finite() or value < 0:
        raise InvalidOperation
    return int((value * 100).quantize(Decimal("1")))

def parse_optional_money(raw: str) -> int | None:
    return parse_money_to_cents(raw) if raw else None


def format_mxn(amount_cents: int) -> str:
    amount = Decimal(amount_cents) / Decimal(100)
    return f"${amount:,.2f} MXN"


def format_market_price(value: Decimal | None, currency: str | None = None) -> str:
    if value is None:
        return "—"
    formatted = f"{value:,.2f}"
    return f"{currency} {formatted}" if currency else formatted


def format_market_change(value: Decimal | None, currency: str | None = None) -> str:
    if value is None:
        return "—"
    formatted = f"{value:+,.2f}"
    return f"{currency} {formatted}" if currency else formatted


def format_market_percent(value: Decimal | None) -> str:
    return f"{value:+.2f}%" if value is not None else "—"


def format_market_volume(value: int | None) -> str:
    return f"{value:,}" if value is not None else "—"


def redact_provider_secrets(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                "[redacted]"
                if key.casefold() in {"apikey", "api_key", "token", "access_token"}
                else redact_provider_secrets(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_provider_secrets(item) for item in value]
    return value


def build_market_chart_points(points: list[dict[str, Any]]) -> str:
    values = [
        point["close"]
        for point in points
        if isinstance(point.get("close"), Decimal)
    ]
    if not values:
        return ""
    low, high = min(values), max(values)
    spread = high - low
    chart_coordinates = []
    for index, value in enumerate(values):
        x = Decimal(500) if len(values) == 1 else Decimal(index) * Decimal(1000) / Decimal(len(values) - 1)
        y = (
            Decimal(250)
            if spread == 0
            else Decimal(260) - (value - low) / spread * Decimal(240)
        )
        chart_coordinates.append(f"{x:.2f},{y:.2f}")
    return " ".join(chart_coordinates)


def format_input_mxn(amount_cents: int) -> str:
    amount = Decimal(amount_cents) / Decimal(100)
    return f"{amount:.2f}"


def save_financial_profile(
    connection: sqlite3.Connection,
    *,
    user_id: int,
    monthly_income_cents: int,
    starting_balance_cents: int,
    objective: str,
    horizon_years: int,
    decline_response: str,
    experience: str,
    investor_profile: str,
) -> None:
    with connection:
        connection.execute(
            """
            INSERT INTO financial_profiles (
                user_id, monthly_income_cents, starting_balance_cents, objective,
                horizon_years, decline_response, experience, investor_profile
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                monthly_income_cents = excluded.monthly_income_cents,
                starting_balance_cents = excluded.starting_balance_cents,
                objective = excluded.objective,
                horizon_years = excluded.horizon_years,
                decline_response = excluded.decline_response,
                experience = excluded.experience,
                investor_profile = excluded.investor_profile,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                user_id,
                monthly_income_cents,
                starting_balance_cents,
                objective,
                horizon_years,
                decline_response,
                experience,
                investor_profile,
            ),
        )
        portfolio = connection.execute(
            "SELECT id FROM portfolios WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if portfolio is None:
            cursor = connection.execute(
                """
                INSERT INTO portfolios (user_id, investor_profile, starting_balance_cents)
                VALUES (?, ?, ?)
                """,
                (user_id, investor_profile, starting_balance_cents),
            )
            portfolio_id = cursor.lastrowid
            connection.execute(
                """
                INSERT INTO transactions (portfolio_id, description, amount_cents, is_simulated)
                VALUES (?, ?, ?, 1)
                """,
                (portfolio_id, "Starting amount", starting_balance_cents),
            )
        else:
            connection.execute(
                """
                UPDATE portfolios
                SET investor_profile = ?, starting_balance_cents = ?
                WHERE id = ?
                """,
                (investor_profile, starting_balance_cents, portfolio["id"]),
            )


def render_page(template: str, page_title: str, **context: Any):
    csrf_token = session.get("_csrf_token", "")
    content = Markup(
        render_template_string(
            template,
            csrf_token=csrf_token,
            **context,
        )
    )
    return render_template_string(
        BASE_TEMPLATE,
        page_title=page_title,
        content=content,
        csrf_token=csrf_token,
        current_user=g.current_user,
        url_for=url_for,
    )


if __name__ == "__main__":
    application = create_app()
    application.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=False,
    )
