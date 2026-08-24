"""
Flask web API for the Steam Regional Price Comparator.

Wraps the existing CLI logic from steam_region_prices.py in a simple
web endpoint, so it can be called from a browser or frontend instead
of the command line.

Run with:
    python app.py

Then visit, e.g.:
    http://localhost:5000/api/prices?game=elden+ring&currency=GBP&fee=3
"""

from flask import Flask, request, jsonify, render_template

# Reuse everything we already built — no logic is duplicated here.
from steam_region_prices import (
    REGIONS,
    get_fx_rates,
    get_price_for_region,
    search_game_by_name,
)

app = Flask(__name__)


@app.route("/api/prices")
def api_prices():
    game_query = request.args.get("game")
    home_currency = request.args.get("currency", "GBP").upper()
    fee_percent = float(request.args.get("fee", 3))

    if not game_query:
        return jsonify({"error": "Missing 'game' query parameter"}), 400

    # Resolve the game name to an appid.
    # Note: unlike the CLI version, we can't ask the user to pick from
    # a list interactively here — a web request has to return an
    # answer immediately. So for now, just take the top search match.
    # (We can improve this later, e.g. returning all matches and letting
    # the frontend show a picker.)
    if game_query.isdigit():
        appid = game_query
        game_name_hint = None
    else:
        matches = search_game_by_name(game_query, limit=1)
        if not matches:
            return jsonify({"error": f"No game found matching '{game_query}'"}), 404
        appid = str(matches[0]["appid"])
        game_name_hint = matches[0]["name"]

    rates = get_fx_rates()
    card_fee = fee_percent / 100

    results = []
    game_name = game_name_hint

    for cc, info in REGIONS.items():
        price = get_price_for_region(appid, cc)
        if price is None:
            continue

        game_name = price["name"]
        currency = price["currency"]
        local_price = price["final_price_units"]

        rate_for_currency = rates.get(currency)
        rate_for_home = 1.0 if home_currency == "USD" else rates.get(home_currency)
        if not (rate_for_currency and rate_for_home):
            continue

        usd_equivalent = local_price / rate_for_currency
        home_equivalent = usd_equivalent * rate_for_home
        home_equivalent_with_fee = home_equivalent * (1 + card_fee)

        results.append({
            "region": info["name"],
            "country_code": cc,
            "local_price": local_price,
            "local_currency": currency,
            "converted_price": round(home_equivalent, 2),
            "converted_price_with_fee": round(home_equivalent_with_fee, 2),
            "is_baseline": cc in ("us", "gb"),
        })

    results.sort(key=lambda r: r["converted_price_with_fee"])

    return jsonify({
        "game": game_name,
        "appid": appid,
        "home_currency": home_currency,
        "fee_percent": fee_percent,
        "results": results,
    })

@app.route("/")
def index():
    return render_template("index.html")

if __name__ == "__main__":
    app.run(debug=True)