from forensic_screen.universe.base import (
  ProviderContext,
  UniverseProvider,
  entry_from_ticker,
  normalize_ticker,
  to_moomoo_code,
)
from forensic_screen.universe.inline import InlineTickersProvider
from forensic_screen.universe.screener import ScreenerProvider
from forensic_screen.universe.sp500 import SP500Provider
from forensic_screen.universe.watchlist import WatchlistProvider

__all__ = [
  "ProviderContext",
  "UniverseProvider",
  "get_provider",
  "entry_from_ticker",
  "normalize_ticker",
  "to_moomoo_code",
]


def get_provider(source: str, ctx: ProviderContext) -> UniverseProvider:
  providers = {
    "screener": lambda: ScreenerProvider(ctx.screener_config),
    "watchlist": lambda: WatchlistProvider(ctx.watchlist_path),
    "sp500": lambda: SP500Provider(ctx.sp500_cache_path, refresh=ctx.sp500_refresh),
    "tickers": lambda: InlineTickersProvider(ctx.tickers or []),
  }
  if source not in providers:
    raise ValueError(f"Unknown universe source: {source}")
  return providers[source]()
