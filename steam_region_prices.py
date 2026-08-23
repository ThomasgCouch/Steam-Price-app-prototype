"""
Steam Regional Price Comparator — prototype

Pulls the price of a given Steam app (game) across multiple country
regions and shows you where it's cheapest, converted to a common
currency using live exchange rates — with an optional adjustment for
typical card foreign-transaction fees.

Usage:
    python steam_region_prices.py <appid_or_name> [home_currency] [fee_percent]

Arguments:
    appid_or_name  Either a Steam app ID (e.g. 1245620) or a game name
                   to search for (e.g. "elden ring"). Names with spaces
                   need quotes.
    home_currency  3-letter currency code, e.g. GBP, USD, EUR (default: GBP)
    fee_percent    Foreign transaction fee as a percent, e.g. 3 for 3%
                   (default: 3). Use 0 if you use a fee-free card like
                   Monzo, Starling, Revolut, Wise, or a no-FX-fee US
                   credit card.

Examples:
    python steam_region_prices.py 1245620               # by appid
    python steam_region_prices.py "elden ring"           # by name
    python steam_region_prices.py "elden ring" USD 0     # US, fee-free card
    python steam_region_prices.py "elden ring" EUR 2     # Eurozone, 2% fee

If your search matches multiple games, you'll be shown a numbered list
to pick from.

Typical fee ranges by region, if you're not sure what to use:
    UK:     ~2.75-3% on standard debit/credit cards; 0% on Monzo/Starling/
            Revolut/Wise
    US:     0% on many travel credit cards (Chase Sapphire, Amex, Capital
            One Venture); ~2.5-3% on basic cards and most debit cards
    Europe: ~1.5-2.5% on standard bank cards; ~0% on N26/Revolut/Wise.
            Note: EUR-priced regions (e.g. Germany) have zero FX cost for
            Eurozone users buying in EUR.

Requires:
    pip install requests
"""

import sys
import time
import requests

# A starting set of regions known for larger price gaps vs US/EU pricing.
# cc = Steam's country code param, currency = the code Steam returns
# prices in for that region.
REGIONS = {
    "us": {"name": "United States", "currency": "USD"},
    "ar": {"name": "Argentina", "currency": "ARS"},
    "tr": {"name": "Turkey", "currency": "TRY"},
    "ua": {"name": "Ukraine", "currency": "UAH"},
    "in": {"name": "India", "currency": "INR"},
    "br": {"name": "Brazil", "currency": "BRL"},
    "kz": {"name": "Kazakhstan", "currency": "KZT"},
    "id": {"name": "Indonesia", "currency": "IDR"},
    "co": {"name": "Colombia", "currency": "COP"},
    "za": {"name": "South Africa", "currency": "ZAR"},
    "gb": {"name": "United Kingdom", "currency": "GBP"},
    "de": {"name": "Germany", "currency": "EUR"},
}

STEAM_APPDETAILS_URL = "https://store.steampowered.com/api/appdetails"
STEAM_SEARCH_URL = "https://store.steampowered.com/api/storesearch/"
FX_API_URL = "https://api.exchangerate-api.com/v4/latest/USD"  # free, no key needed

DEFAULT_HOME_CURRENCY = "GBP"
DEFAULT_CARD_FEE_PERCENT = 3.0


def get_fx_rates(base="USD"):
    """Fetch exchange rates so we can compare all prices on equal footing."""
    resp = requests.get(FX_API_URL, timeout=10)
    resp.raise_for_status()
    return resp.json()["rates"]


def get_price_for_region(appid, cc):
    """
    Query Steam's storefront API for a single region.
    Returns a dict with raw price info, or None if unavailable
    (e.g. game not sold in that region, or it's free).
    """
    params = {"appids": appid, "cc": cc, "filters": "price_overview,name"}
    try:
        resp = requests.get(STEAM_APPDETAILS_URL, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as e:
        print(f"  [{cc}] request failed: {e}")
        return None

    app_data = data.get(str(appid))
    if not app_data or not app_data.get("success"):
        return None

    game = app_data.get("data")
    if not isinstance(game, dict):
        # Steam sometimes returns an empty list here instead of a dict,
        # e.g. for free-to-play games or games with no store price in
        # this region. Treat it the same as "no price data".
        return None

    price_info = game.get("price_overview")
    if not price_info:
        # Could be free-to-play, unreleased, or not sold in this region
        return None

    return {
        "name": game.get("name"),
        "currency": price_info["currency"],
        # Steam returns prices in the smallest currency unit (cents-equivalent)
        "final_price_units": price_info["final"] / 100,
        "initial_price_units": price_info["initial"] / 100,
        "discount_percent": price_info["discount_percent"],
    }


def search_game_by_name(query, limit=5):
    """
    Search Steam's store for games matching a text query.

    Returns a list of dicts like {"appid": 1245620, "name": "ELDEN RING"},
    ordered by Steam's own relevance ranking (best match first).
    Returns an empty list if nothing matched or the request failed.
    """
    params = {"term": query, "cc": "us", "l": "english"}
    try:
        resp = requests.get(STEAM_SEARCH_URL, params=params, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as e:
        print(f"Search request failed: {e}")
        return []

    items = data.get("items", [])
    results = [{"appid": item["id"], "name": item["name"]} for item in items]
    return results[:limit]


def resolve_appid(user_input):
    """
    Take whatever the user typed and return a single appid to use.

    If it's already a number, use it directly (fast path — skips search).
    Otherwise, search by name and let the user pick from the matches.
    Returns None if nothing could be resolved.
    """
    if user_input.isdigit():
        return user_input

    print(f"Searching for '{user_input}'...")
    matches = search_game_by_name(user_input)

    if not matches:
        print(f"No games found matching '{user_input}'.")
        return None

    if len(matches) == 1:
        print(f"Found: {matches[0]['name']}")
        return str(matches[0]["appid"])

    # Multiple matches — ask the user which one they meant.
    print("\nMultiple matches found:")
    for i, m in enumerate(matches, start=1):
        print(f"  {i}. {m['name']}")
    choice = input(f"Pick a number (1-{len(matches)}), or press Enter to cancel: ").strip()

    if not choice.isdigit() or not (1 <= int(choice) <= len(matches)):
        print("No valid selection made.")
        return None

    selected = matches[int(choice) - 1]
    return str(selected["appid"])


def main():
    if len(sys.argv) < 2 or len(sys.argv) > 4:
        print(f"Usage: python {sys.argv[0]} <steam_appid> [home_currency] [fee_percent]")
        print(f"Example: python {sys.argv[0]} 1245620 GBP 3")
        sys.exit(1)

    appid = resolve_appid(sys.argv[1])
    if appid is None:
        sys.exit(1)

    home_currency = sys.argv[2].upper() if len(sys.argv) >= 3 else DEFAULT_HOME_CURRENCY
    try:
        fee_percent = float(sys.argv[3]) if len(sys.argv) == 4 else DEFAULT_CARD_FEE_PERCENT
    except ValueError:
        print(f"fee_percent must be a number, e.g. 3 or 0. Got: {sys.argv[3]!r}")
        sys.exit(1)
    card_fee = fee_percent / 100

    print("Fetching exchange rates...")
    rates = get_fx_rates()

    if home_currency != "USD" and home_currency not in rates:
        print(f"Warning: '{home_currency}' not recognized by the exchange rate API. "
              f"Falling back to USD.")
        home_currency = "USD"

    results = []
    game_name = None

    print(f"Querying {len(REGIONS)} regions for appid {appid}...\n")
    for cc, info in REGIONS.items():
        price = get_price_for_region(appid, cc)
        if price is None:
            print(f"  [{cc}] {info['name']}: no price data (unavailable / free / region-locked)")
            time.sleep(0.3)  # be polite to Steam's API
            continue

        game_name = price["name"]
        currency = price["currency"]
        local_price = price["final_price_units"]

        # Convert local price -> USD -> home_currency
        # rates are expressed as "1 USD = X currency"
        rate_for_currency = rates.get(currency)
        rate_for_home = 1.0 if home_currency == "USD" else rates.get(home_currency)
        if rate_for_currency and rate_for_home:
            usd_equivalent = local_price / rate_for_currency
            home_equivalent = usd_equivalent * rate_for_home
            # What you'd actually be charged once the card's foreign
            # transaction fee is added on top.
            home_equivalent_with_fee = home_equivalent * (1 + card_fee)
        else:
            usd_equivalent = None
            home_equivalent = None
            home_equivalent_with_fee = None

        results.append({
            "region": info["name"],
            "cc": cc,
            "local_price": local_price,
            "currency": currency,
            "usd_equivalent": usd_equivalent,
            "home_equivalent": home_equivalent,
            "home_equivalent_with_fee": home_equivalent_with_fee,
            "discount_percent": price["discount_percent"],
        })
        if home_equivalent is not None:
            print(f"  [{cc}] {info['name']}: {local_price:.2f} {currency}"
                  f"  (~{home_equivalent:.2f} {home_currency}, "
                  f"~{home_equivalent_with_fee:.2f} {home_currency} w/ card fee)")
        else:
            print(f"  [{cc}] {info['name']}: {local_price:.2f} {currency} (no FX rate found)")
        time.sleep(0.3)

    if not results:
        print("\nNo price data found for any region. Check the appid and try again.")
        return

    # Sort by the fee-adjusted price — that's what you'd realistically pay,
    # so it's the fairer ranking than raw price.
    results.sort(key=lambda r: r["home_equivalent_with_fee"] or float("inf"))

    print(f"\n=== Cheapest regions for '{game_name}' ===")
    print(f"(Prices shown in {home_currency}. 'Raw' = simple currency conversion. "
          f"'Realistic' = with a {fee_percent:.1f}% card fee added \u2014 "
          f"pass a different fee_percent argument if your card charges "
          f"differently, or 0 for a fee-free card like Monzo/Starling/"
          f"Revolut/Wise.)\n")
    print(f"{'Region':<20} {'Local price':>18} {'Raw ' + home_currency:>10} {'Realistic ' + home_currency:>14}")
    for r in results:
        if r["home_equivalent"] is None:
            continue
        marker = " <-- baseline" if r["cc"] in ("us", "gb") else ""
        print(f"{r['region']:<20} {r['local_price']:>10.2f} {r['currency']:<5} "
              f"{r['home_equivalent']:>10.2f} {r['home_equivalent_with_fee']:>14.2f}{marker}")

    if len(results) > 1:
        best = results[0]
        # Find US and UK specifically to use as fixed comparison baselines,
        # rather than whichever region happened to be most expensive.
        us_result = next((r for r in results if r["cc"] == "us"), None)
        gb_result = next((r for r in results if r["cc"] == "gb"), None)

        for baseline, label in [(us_result, "US"), (gb_result, "UK")]:
            if baseline and best["home_equivalent_with_fee"] and baseline["home_equivalent_with_fee"]:
                if baseline["cc"] == best["cc"]:
                    continue  # best region IS this baseline, nothing to compare
                pct = (1 - best["home_equivalent_with_fee"] / baseline["home_equivalent_with_fee"]) * 100
                print(f"Even after card fees, {best['region']} is ~{pct:.0f}% cheaper than {label} pricing.")


if __name__ == "__main__":
    main()