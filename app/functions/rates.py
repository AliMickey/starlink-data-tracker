import bisect, datetime
import click, requests
from flask.cli import with_appcontext

from app.functions.db import get_db

SOURCE = "https://open.er-api.com/v6/latest/USD"
ATTRIBUTION = ("Rates By Exchange Rate API", "https://www.exchangerate-api.com")


def update():
    response = requests.get(SOURCE, timeout=15)
    response.raise_for_status()
    data = response.json()
    if data.get('result') != 'success' or data.get('base_code') != 'USD':
        raise RuntimeError(f"Unexpected exchange rate response: {data.get('result')}")
    date = datetime.datetime.fromtimestamp(data['time_last_update_unix'], datetime.UTC).date().isoformat()
    rates = [(date, code, float(rate)) for code, rate in data['rates'].items() if isinstance(rate, (int, float)) and rate > 0]
    db = get_db()
    db.executemany('INSERT OR REPLACE INTO exchange_rates (date, currency, per_usd) VALUES (?, ?, ?)', rates)
    db.commit()
    return date, len(rates)


class Converter:
    def __init__(self, currencies):
        self.series = {}
        currencies = sorted(set(currencies) - {'USD'})
        if currencies:
            marks = ','.join('?' * len(currencies))
            for date, currency, perUsd in get_db().execute(
                    f'SELECT date, currency, per_usd FROM exchange_rates WHERE currency IN ({marks}) ORDER BY date', currencies):
                dates, values = self.series.setdefault(currency, ([], []))
                dates.append(date)
                values.append(float(perUsd))
        self.latestDate = get_db().execute('SELECT max(date) FROM exchange_rates').fetchone()[0]

    def rate(self, currency, date):
        if currency == 'USD':
            return 1.0
        series = self.series.get(currency)
        if not series:
            return None
        dates, values = series
        position = bisect.bisect_right(dates, date) - 1
        return values[max(position, 0)]

    def convert(self, amount, source, target, date):
        if source == target:
            return float(amount)
        sourceRate, targetRate = self.rate(source, date), self.rate(target, date)
        if sourceRate is None or targetRate is None:
            return None
        return float(amount) / sourceRate * targetRate


@click.command('update-rates')
@with_appcontext
def update_rates_command():
    try:
        date, count = update()
    except Exception as e:
        raise click.ClickException(f"Could not update exchange rates: {e}")
    click.echo(f"Stored {count} exchange rates for {date}.")


def init_app(app):
    app.cli.add_command(update_rates_command)
