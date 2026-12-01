"""Backend-only Twelve Data client for live market discovery.

The client does not provide fallback prices. Missing credentials and provider
failures are surfaced to the caller so the UI can render an honest empty state.
"""

from __future__ import annotations

import json
import os
import threading
import time
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen


MARKET_CATEGORIES = (
    {"key": "stocks", "label": "Stocks", "symbols": ("NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "TSLA", "META", "BRK.B")},
    {"key": "etfs", "label": "ETFs", "symbols": ("SPY", "QQQ", "VOO", "IVV", "VT")},
    {"key": "indices", "label": "Indices", "symbols": ("SPX", "IXIC", "DJI", "RUT", "MXX", "MSCI")},
    {"key": "bonds", "label": "Bonds", "symbols": ()},
    {"key": "commodities", "label": "Commodities", "symbols": ("XAU/USD", "XAG/USD", "WTI/USD", "NATGAS/USD")},
    {"key": "forex", "label": "Forex", "symbols": ("USD/MXN", "EUR/USD", "GBP/USD", "USD/JPY")},
    {"key": "crypto", "label": "Cryptocurrencies", "symbols": ("BTC/USD", "ETH/USD", "SOL/USD")},
)

INDEX_INSTRUMENTS = (
    {"symbol": "SPX", "name": "S&P 500"},
    {"symbol": "IXIC", "name": "NASDAQ Composite"},
    {"symbol": "DJI", "name": "Dow Jones Industrial Average"},
    {"symbol": "RUT", "name": "Russell 2000"},
    {"symbol": "MXX", "name": "S&P/BMV IPC"},
    {"symbol": "MSCI", "name": "MSCI World"},
)

TIME_RANGES = {
    "1D": ("5min", 78),
    "1W": ("30min", 65),
    "1M": ("1day", 22),
    "3M": ("1day", 66),
    "6M": ("1day", 132),
    "YTD": ("1day", 260),
    "1Y": ("1day", 260),
    "5Y": ("1week", 260),
    "ALL": ("1month", 5000),
}


class MarketDataError(Exception):
    """A safe, user-presentable market data failure."""


class TwelveDataClient:
    BASE_URL = "https://api.twelvedata.com"

    def __init__(
        self,
        api_key: str | None = None,
        data_mode: str | None = None,
        timeout: float = 8,
        quote_cache_seconds: int = 60,
        history_cache_seconds: int = 300,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get(
            "TWELVE_DATA_API_KEY", ""
        )
        self.data_mode = data_mode or os.environ.get(
            "TWELVE_DATA_DATA_MODE", "Not specified by configuration"
        )
        self.timeout = timeout
        self.quote_cache_seconds = quote_cache_seconds
        self.history_cache_seconds = history_cache_seconds
        self._cache: dict[str, tuple[float, Any]] = {}
        self._cache_lock = threading.Lock()

    @property
    def is_configured(self) -> bool:
        key = self.api_key.strip()
        return bool(key) and key.casefold() not in {
            "tu_api_key_aqui",
            "your-api-key",
            "your_provider_key",
            "your-rotated-provider-key",
        }

    def get_quote(self, symbol: str, force_refresh: bool = False) -> dict[str, Any]:
        quote, _payload = self.get_quote_response(symbol, force_refresh)
        return quote

    def get_quote_response(
        self, symbol: str, force_refresh: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        symbol = symbol.strip()
        if not symbol:
            raise MarketDataError("A market symbol is required.")
        payload = self._cached_request(
            f"quote:{symbol.upper()}",
            "quote",
            {"symbol": symbol},
            self.quote_cache_seconds,
            force_refresh,
        )
        return _normalize_quote(payload, symbol), payload

    def get_latest_price(
        self, symbol: str, force_refresh: bool = False
    ) -> dict[str, Any]:
        symbol = symbol.strip()
        if not symbol:
            raise MarketDataError("A market symbol is required.")
        payload = self._cached_request(
            f"price:{symbol.upper()}",
            "price",
            {"symbol": symbol},
            self.quote_cache_seconds,
            force_refresh,
        )
        return {
            "symbol": str(payload.get("symbol") or symbol),
            "price": _decimal(payload.get("price")),
            "timestamp": _optional_string(
                payload.get("datetime") or payload.get("timestamp")
            ),
            "provider": "Twelve Data",
        }

    def get_cached_quote(self, symbol: str) -> dict[str, Any] | None:
        cache_key = f"quote:{symbol.strip().upper()}"
        with self._cache_lock:
            cached = self._cache.get(cache_key)
        if cached is None or time.monotonic() - cached[0] >= self.quote_cache_seconds:
            return None
        return _normalize_quote(cached[1], symbol)

    def search_symbols(self, query: str, force_refresh: bool = False) -> list[dict[str, str]]:
        query = query.strip()
        if not query:
            return []
        payload = self._cached_request(
            f"search:{query.casefold()}",
            "symbol_search",
            {"symbol": query},
            self.quote_cache_seconds,
            force_refresh,
        )
        entries = payload.get("data")
        if not isinstance(entries, list):
            return []
        results: list[dict[str, str]] = []
        for entry in entries[:25]:
            if not isinstance(entry, dict) or not entry.get("symbol"):
                continue
            results.append(
                {
                    "symbol": str(entry["symbol"]),
                    "name": _optional_string(
                        entry.get("instrument_name") or entry.get("name")
                    )
                    or str(entry["symbol"]),
                    "exchange": _optional_string(entry.get("exchange")) or "—",
                    "type": _optional_string(
                        entry.get("instrument_type") or entry.get("type")
                    )
                    or "—",
                    "currency": _optional_string(entry.get("currency")) or "—",
                }
            )
        return results

    def get_time_series(
        self,
        symbol: str,
        interval: str,
        outputsize: int,
        force_refresh: bool = False,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "symbol": symbol,
            "interval": interval,
            "outputsize": outputsize,
        }
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        payload = self._cached_request(
            f"history:{symbol.upper()}:{interval}:{outputsize}:{start_date}:{end_date}",
            "time_series",
            params,
            self.history_cache_seconds,
            force_refresh,
        )
        values = payload.get("values")
        if not isinstance(values, list):
            raise MarketDataError("Historical prices were not returned by the provider.")
        points: list[dict[str, Any]] = []
        for item in reversed(values):
            if not isinstance(item, dict):
                continue
            close = _decimal(item.get("close"))
            if close is None:
                continue
            points.append(
                {
                    "datetime": _optional_string(item.get("datetime")) or "",
                    "close": close,
                }
            )
        return {
            "symbol": symbol,
            "interval": interval,
            "points": points,
            "provider": "Twelve Data",
        }

    def _cached_request(
        self,
        cache_key: str,
        endpoint: str,
        params: dict[str, Any],
        ttl_seconds: int,
        force_refresh: bool,
    ) -> dict[str, Any]:
        if not self.is_configured:
            raise MarketDataError(
                "Market data is not connected. Configure TWELVE_DATA_API_KEY on the server."
            )
        now = time.monotonic()
        if not force_refresh:
            with self._cache_lock:
                cached = self._cache.get(cache_key)
            if cached and now - cached[0] < ttl_seconds:
                return cached[1]

        payload = self._request_json(endpoint, params)
        with self._cache_lock:
            self._cache[cache_key] = (time.monotonic(), payload)
        return payload

    def _request_json(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        query = urlencode({**params, "apikey": self.api_key})
        url = f"{self.BASE_URL}/{endpoint}?{query}"
        try:
            with urlopen(url, timeout=self.timeout) as response:
                raw_payload = response.read()
        except HTTPError as error:
            if error.code == 429:
                raise MarketDataError(
                    "The market data provider rate limit was reached. Try again later."
                ) from error
            if error.code == 401:
                raise MarketDataError(
                    "Twelve Data rejected the API key. Check that it is active and "
                    "copied correctly in the private .env file."
                ) from error
            if error.code == 403:
                raise MarketDataError(
                    "Twelve Data denied access to this endpoint or instrument for "
                    "the current account or plan."
                ) from error
            raise MarketDataError(
                f"The market data provider returned HTTP {error.code}."
            ) from error
        except (TimeoutError, URLError, OSError) as error:
            raise MarketDataError(
                "The market data provider could not be reached. Try again later."
            ) from error

        try:
            payload = json.loads(raw_payload)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise MarketDataError(
                "The market data provider returned an unreadable response."
            ) from error
        if not isinstance(payload, dict):
            raise MarketDataError("The market data provider returned an invalid response.")
        if payload.get("status") == "error" or payload.get("code"):
            message = str(payload.get("message") or "Market data is unavailable.")
            if "api key" in message.casefold() or "apikey" in message.casefold():
                message = "The market data provider rejected its server credentials."
            raise MarketDataError(message[:240])
        return payload


class IllustrativeMarketDataClient:
    """Local-only example quotes for the explicitly enabled classroom demo."""

    provider_name = "VALORA"
    is_configured = True
    _EXCHANGES = {
        "SPX": "S&P Dow Jones Indices",
        "IXIC": "NASDAQ",
        "DJI": "S&P Dow Jones Indices",
        "RUT": "FTSE Russell",
        "MXX": "Bolsa Mexicana de Valores",
        "MSCI": "MSCI",
        "NVDA": "NASDAQ",
        "AAPL": "NASDAQ",
        "MSFT": "NASDAQ",
        "AMZN": "NASDAQ",
        "GOOGL": "NASDAQ",
        "TSLA": "NASDAQ",
        "META": "NASDAQ",
        "BRK.B": "NYSE",
        "SPY": "NYSE Arca",
        "QQQ": "NASDAQ",
        "VOO": "NYSE Arca",
        "IVV": "NYSE Arca",
        "VT": "NYSE Arca",
    }

    _INSTRUMENTS = {
        "SPX": ("S&P 500", "6820.00", "6790.00", "1200000000", "54000000000000", "USD"),
        "IXIC": ("NASDAQ Composite", "23400.00", "23250.00", "5200000000", "35000000000000", "USD"),
        "DJI": ("Dow Jones Industrial Average", "48200.00", "48000.00", "360000000", "18000000000000", "USD"),
        "RUT": ("Russell 2000", "2520.00", "2505.00", "600000000", "3200000000000", "USD"),
        "MXX": ("S&P/BMV IPC", "68100.00", "67950.00", "180000000", "8500000000000", "MXN"),
        "MSCI": ("MSCI World", "4300.00", "4275.00", "950000000", "78000000000000", "USD"),
        "NVDA": ("NVIDIA Corporation", "150.00", "147.50", "185000000", "3670000000000", "USD"),
        "AAPL": ("Apple Inc.", "250.00", "248.50", "46500000", "3800000000000", "USD"),
        "MSFT": ("Microsoft Corporation", "500.00", "496.00", "22000000", "3710000000000", "USD"),
        "AMZN": ("Amazon.com, Inc.", "225.00", "223.00", "31000000", "2350000000000", "USD"),
        "GOOGL": ("Alphabet Inc.", "190.00", "188.50", "18000000", "2300000000000", "USD"),
        "TSLA": ("Tesla, Inc.", "350.00", "354.00", "72000000", "1120000000000", "USD"),
        "META": ("Meta Platforms, Inc.", "650.00", "644.00", "12000000", "1640000000000", "USD"),
        "BRK.B": ("Berkshire Hathaway Inc.", "500.00", "498.00", "3500000", "1080000000000", "USD"),
        "SPY": ("SPDR S&P 500 ETF Trust", "600.00", "598.00", "52000000", "650000000000", "USD"),
        "QQQ": ("Invesco QQQ Trust", "520.00", "517.00", "38000000", "330000000000", "USD"),
        "VOO": ("Vanguard S&P 500 ETF", "550.00", "548.00", "4500000", "700000000000", "USD"),
        "IVV": ("iShares Core S&P 500 ETF", "600.00", "598.50", "4200000", "650000000000", "USD"),
        "VT": ("Vanguard Total World Stock ETF", "130.00", "129.50", "2500000", "50000000000", "USD"),
    }

    @property
    def data_mode(self) -> str:
        return "Static reference values"

    def reset_quotes(self) -> int:
        return len(self._INSTRUMENTS)

    def get_cached_quote(self, symbol: str) -> dict[str, Any] | None:
        normalized = symbol.strip().upper()
        instrument = self._INSTRUMENTS.get(normalized)
        if instrument is None:
            return None
        name, raw_price, raw_previous_close, raw_volume, raw_market_cap, currency = instrument
        price = Decimal(raw_price)
        previous_close = Decimal(raw_previous_close)
        change = price - previous_close
        return {
            "symbol": normalized,
            "name": name,
            "exchange": self._EXCHANGES[normalized],
            "currency": currency,
            "price": price,
            "previous_close": previous_close,
            "change": change,
            "percent_change": change / previous_close * Decimal(100),
            "volume": int(raw_volume),
            "market_cap": Decimal(raw_market_cap),
            "fifty_two_week_high": None,
            "fifty_two_week_low": None,
            "market_status": "Open",
            "as_of": None,
            "provider": self.provider_name,
        }

    def get_quote(self, symbol: str, force_refresh: bool = False) -> dict[str, Any]:
        quote = self.get_cached_quote(symbol)
        if quote is None:
            raise MarketDataError(
                f"No value is available for {symbol.upper()}."
            )
        return quote

    def get_quote_response(
        self, symbol: str, force_refresh: bool = False
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        quote = self.get_quote(symbol, force_refresh)
        return quote, {
            "symbol": quote["symbol"],
            "price": str(quote["price"]),
            "previous_close": str(quote["previous_close"]),
            "currency": quote["currency"],
            "source": self.provider_name,
            "notice": self.data_mode,
        }

    def get_latest_price(
        self, symbol: str, force_refresh: bool = False
    ) -> dict[str, Any]:
        quote = self.get_quote(symbol, force_refresh)
        return {
            "symbol": quote["symbol"],
            "price": quote["price"],
            "timestamp": None,
            "provider": self.provider_name,
        }

    def search_symbols(
        self, query: str, force_refresh: bool = False
    ) -> list[dict[str, str]]:
        normalized_query = query.casefold().strip()
        return [
            {
                "symbol": symbol,
                "name": details[0],
                "exchange": self._EXCHANGES[symbol],
                "type": (
                    "Index"
                    if symbol in {"SPX", "IXIC", "DJI", "RUT", "MXX", "MSCI"}
                    else "ETF"
                    if symbol in {"SPY", "QQQ", "VOO", "IVV", "VT"}
                    else "Common stock"
                ),
                "currency": details[5],
            }
            for symbol, details in self._INSTRUMENTS.items()
            if normalized_query in symbol.casefold()
            or normalized_query in details[0].casefold()
        ]

    def get_time_series(
        self,
        symbol: str,
        interval: str,
        outputsize: int,
        force_refresh: bool = False,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        raise MarketDataError(
            "Historical market prices are unavailable."
        )


def _normalize_quote(payload: dict[str, Any], requested_symbol: str) -> dict[str, Any]:
    price = _decimal(payload.get("close"))
    previous_close = _decimal(payload.get("previous_close"))
    change = (
        price - previous_close
        if price is not None and previous_close is not None
        else None
    )
    percent_change = (
        (change / previous_close * Decimal(100))
        if change is not None and previous_close not in (None, Decimal(0))
        else None
    )
    fifty_two_week = payload.get("fifty_two_week")
    if not isinstance(fifty_two_week, dict):
        fifty_two_week = {}

    market_open = payload.get("is_market_open")
    market_status = (
        "Open"
        if market_open is True
        else "Closed"
        if market_open is False
        else "Unavailable"
    )
    return {
        "symbol": str(payload.get("symbol") or requested_symbol),
        "name": _optional_string(payload.get("name")),
        "exchange": _optional_string(payload.get("exchange")),
        "currency": _optional_string(payload.get("currency")),
        "price": price,
        "previous_close": previous_close,
        "change": change,
        "percent_change": percent_change,
        "volume": _integer(payload.get("volume")),
        "market_cap": None,
        "fifty_two_week_high": _decimal(fifty_two_week.get("high")),
        "fifty_two_week_low": _decimal(fifty_two_week.get("low")),
        "market_status": market_status,
        "as_of": _optional_string(payload.get("datetime")),
        "provider": "Twelve Data",
    }


def _decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _integer(value: Any) -> int | None:
    number = _decimal(value)
    if number is None:
        return None
    try:
        return int(number)
    except (OverflowError, ValueError):
        return None


def _optional_string(value: Any) -> str | None:
    if value in (None, ""):
        return None
    return str(value)
