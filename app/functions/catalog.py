import math

from app.functions import places

CATEGORIES = {
    'residential': {'name': 'Residential', 'fixedLocation': True},
}

PLANS = {
    'residential-max': {'name': 'Residential Max', 'category': 'residential', 'formerly': 'Residential'},
    'residential-200': {'name': 'Residential 200 Mbps', 'category': 'residential', 'formerly': 'Residential Lite'},
    'residential-100': {'name': 'Residential 100 Mbps', 'category': 'residential', 'formerly': None},
}

DEFAULT_PLAN = 'residential-max'

STANDARD_PRICES = {
    'US': {'residential-100': 55, 'residential-200': 85, 'residential-max': 130},
    'CA': {'residential-100': 75, 'residential-200': 115, 'residential-max': 150},
    'AU': {'residential-100': 75, 'residential-200': 110, 'residential-max': 150},
    'GB': {'residential-100': 40, 'residential-200': 60, 'residential-max': 80},
    'DE': {'residential-100': 35, 'residential-200': 55, 'residential-max': 75},
}

TAX_ADDED_COUNTRIES = {'US', 'CA'}
ALTERNATIVE_CURRENCIES = ('USD', 'EUR')
USD_THRESHOLDS = [100, 120, 140, 160]
SANE_USD_PRICE = (10, 600)
SANE_USD_FEE = 2000

SYMBOLS = {
    'USD': '$', 'CAD': 'CA$', 'AUD': 'A$', 'NZD': 'NZ$', 'GBP': '£', 'EUR': '€', 'JPY': '¥', 'MXN': 'MX$',
    'BRL': 'R$', 'INR': '₹', 'PHP': '₱', 'ZAR': 'R', 'KRW': '₩', 'ILS': '₪', 'NGN': '₦', 'TRY': '₺', 'PLN': 'zł',
}
SUFFIX_SYMBOLS = {'PLN'}
ZERO_DECIMAL = {'JPY', 'KRW', 'CLP', 'ISK', 'VND', 'IDR', 'COP', 'HUF', 'PYG', 'UGX', 'XAF', 'XOF', 'RWF', 'KMF', 'MGA', 'TZS', 'KES'}


def fixedLocationPlans():
    return {key: plan for key, plan in PLANS.items() if CATEGORIES[plan['category']]['fixedLocation']}


def planLabel(key, withFormerName=False):
    plan = PLANS.get(key)
    if not plan:
        return key
    return f"{plan['name']} (formerly {plan['formerly']})" if withFormerName and plan['formerly'] else plan['name']


def currencyFor(country):
    return places.countries().get(country, {}).get('currency', 'USD')


def allowedCurrencies(country):
    local = currencyFor(country)
    return [local] + [currency for currency in ALTERNATIVE_CURRENCIES if currency != local]


def taxIncluded(country):
    return country not in TAX_ADDED_COUNTRIES


def standardPrice(country, plan):
    return STANDARD_PRICES.get(country, {}).get(plan)


def symbol(currency, explicit=False):
    if currency == 'USD' and explicit:
        return 'US$'
    return SYMBOLS.get(currency)


def formatMoney(value, currency='USD', explicit=False):
    value = float(value)
    decimals = 0 if currency in ZERO_DECIMAL or value == round(value) else 2
    amount = f"{value:,.{decimals}f}"
    mark = symbol(currency, explicit)
    if mark is None:
        return f"{amount} {currency}"
    return f"{amount} {mark}" if currency in SUFFIX_SYMBOLS else f"{mark}{amount}"


def formatInfo(currencies, explicit=False):
    return {currency: {'symbol': symbol(currency, explicit), 'suffix': currency in SUFFIX_SYMBOLS, 'zeroDecimal': currency in ZERO_DECIMAL}
            for currency in currencies}


def thresholdsAround(reference):
    magnitude = 10 ** max(math.floor(math.log10(reference)) - 1, 0)
    step = magnitude / 2 if magnitude >= 10 else magnitude
    thresholds = []
    for factor in (0.85, 0.95, 1.05, 1.15):
        value = math.floor(reference * factor / step + 0.5 + 1e-9) * step
        if thresholds and value <= thresholds[-1]:
            value = thresholds[-1] + step
        thresholds.append(int(value) if value == int(value) else value)
    return thresholds


def bandLabels(thresholds, currency, explicit=False):
    labels = [f"Under {formatMoney(thresholds[0], currency, explicit)}"]
    for low, high in zip(thresholds, thresholds[1:]):
        labels.append(f"{formatMoney(low, currency, explicit)}–{formatMoney(high, currency, explicit).lstrip(symbol(currency, explicit) or '')}")
    labels.append(f"{formatMoney(thresholds[-1], currency, explicit)}+")
    return labels
