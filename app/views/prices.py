from flask import (
    Blueprint, render_template, request, flash, redirect, url_for, g, jsonify
)
import datetime, math, statistics
from collections import Counter, defaultdict
from functools import lru_cache
import h3

# App imports
from app.functions.wrappers import exception_handler, login_required
from app.functions.db import get_db
from app.functions.security import turnstileVerify, getClientIp
from app.functions import catalog, places
from app.functions.rates import Converter, ATTRIBUTION
from app.views.network import isStarlinkIp

bp = Blueprint('prices', __name__, url_prefix='/prices')

RESOLUTION = 5
PERIODS = {'3m': ('Last 3 months', 92), '6m': ('Last 6 months', 183), '12m': ('Last 12 months', 366), 'all': ('All time', None)}
METHODS = ('city', 'map', 'gps')
FIRST_DATE = datetime.date(2025, 1, 1)
MAX_DISTANCE_KM = 300
WORLD_BOUNDS = [[-165, -50], [180, 72]]

CURRENT_REPORTS = '''
    SELECT p.id, p.price_date, p.monthly_price, p.currency, p.upfront_fee, p.cell, p.country
    FROM prices p
    WHERE p.status = 'visible' AND p.plan = ? {filters}
    AND (p.user_id IS NULL OR p.id = (
        SELECT q.id FROM prices q
        WHERE q.user_id = p.user_id AND q.cell = p.cell AND q.plan = p.plan AND q.status = 'visible'
        ORDER BY q.price_date DESC, q.id DESC LIMIT 1))
    ORDER BY p.price_date DESC, p.id DESC
'''


@bp.app_template_filter('money')
def money(value, currency='USD', explicit=False):
    return catalog.formatMoney(value, currency, explicit)


@lru_cache(maxsize=8192)
def areaLabel(cell, country):
    place, _ = places.nearest(*h3.cell_to_latlng(cell), country=country)
    return place['label'] if place else cell


def boundary(cell):
    ring = [[round(lng, 5), round(lat, 5)] for lat, lng in h3.cell_to_boundary(cell)]
    return ring + [ring[0]]


def today():
    return datetime.datetime.now(datetime.UTC).date()


def latestDate():
    return today() + datetime.timedelta(days=1)


def parseNumber(value):
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parsePoint(lat, lng):
    lat, lng = parseNumber(lat), parseNumber(lng)
    if lat is None or lng is None or not -90 <= lat <= 90 or not -180 <= lng <= 180:
        return None
    return lat, lng


def parseDate(value):
    try:
        return datetime.date.fromisoformat(value or '')
    except ValueError:
        return None


def filters():
    period = request.args.get('period', '6m')
    plan = request.args.get('plan', catalog.DEFAULT_PLAN)
    return (period if period in PERIODS else '6m'), (plan if plan in catalog.fixedLocationPlans() else catalog.DEFAULT_PLAN)


def currentReports(plan, period, country=None):
    clauses, args = '', [plan]
    days = PERIODS[period][1]
    if days:
        clauses += ' AND p.price_date >= ?'
        args.append((today() - datetime.timedelta(days=days)).isoformat())
    if country:
        clauses += ' AND p.country = ?'
        args.append(country.lower())
    return get_db().execute(CURRENT_REPORTS.format(filters=clauses), args).fetchall()


def convertAll(rows, currency, converter):
    return [(row, converter.convert(row['monthly_price'], row['currency'], currency, row['price_date'])) for row in rows]


def cellFeatures(converted, view, plan):
    cells = defaultdict(list)
    for row, value in converted:
        if value is not None:
            cells[row['cell']].append((row, value))

    standard = catalog.standardPrice(view, plan) if view else None
    digits = 0 if view is None else 2
    features = []
    for cell, items in cells.items():
        values = [value for _, value in items]
        country = Counter(row['country'].upper() for row, _ in items).most_common(1)[0][0]
        currencies = {row['currency'] for row, _ in items}
        median = statistics.median(values)
        lat, lng = h3.cell_to_latlng(cell)
        properties = {
            'cell': cell,
            'area': areaLabel(cell, country),
            'country': country,
            'countryName': places.countryName(country),
            'value': round(median, digits),
            'min': round(min(values), digits),
            'max': round(max(values), digits),
            'count': len(items),
            'latest': max(row['price_date'] for row, _ in items),
            'lat': round(lat, 5),
            'lng': round(lng, 5),
        }
        if view is None and len(currencies) == 1:
            properties['localCurrency'] = currencies.pop()
            properties['localValue'] = round(statistics.median(float(row['monthly_price']) for row, _ in items), 2)
        if standard:
            properties['vsStandard'] = round((median / standard - 1) * 100)
        features.append({'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': [boundary(cell)]}, 'properties': properties})
    return features


def resolveView(code):
    if code in (None, '', 'global'):
        return None
    code = code.upper()
    return code if code in places.countries() else False


def render(view):
    period, plan = filters()
    rows = currentReports(plan, period, view)
    currency = 'USD' if view is None else catalog.currencyFor(view)
    explicit = view is None
    converter = Converter({row['currency'] for row in rows} | {currency})
    converted = convertAll(rows, currency, converter)
    values = [value for _, value in converted if value is not None]

    standard = catalog.standardPrice(view, plan) if view else None
    reference = standard or (statistics.median(values) if values else None)
    thresholds = catalog.USD_THRESHOLDS if view is None else (catalog.thresholdsAround(reference) if reference else None)
    approximate = (lambda value: round(value)) if view is None else (lambda value: value)
    stats = {
        'count': len(rows),
        'unconverted': len(rows) - len(values),
        'areas': len({row['cell'] for row in rows}),
        'countries': len({row['country'] for row in rows}),
        'median': approximate(statistics.median(values)) if values else None,
        'min': approximate(min(values)) if values else None,
        'max': approximate(max(values)) if values else None,
    }

    recent = []
    for row, value in converted[:50]:
        country = row['country'].upper()
        recent.append({
            'date': row['price_date'],
            'cell': row['cell'],
            'area': areaLabel(row['cell'], country),
            'country': country,
            'countryName': places.countryName(country),
            'price': catalog.formatMoney(row['monthly_price'], row['currency'], explicit),
            'converted': catalog.formatMoney(approximate(value), currency, explicit) if value is not None and row['currency'] != currency else '',
            'fee': catalog.formatMoney(row['upfront_fee'], row['currency'], explicit) if row['upfront_fee'] is not None else '',
        })

    summary = []
    if view is None:
        byCountry = defaultdict(list)
        for row, value in converted:
            byCountry[row['country'].upper()].append((row, value))
        for country, items in byCountry.items():
            local = catalog.currencyFor(country)
            localValues = [v for v in (converter.convert(row['monthly_price'], row['currency'], local, row['price_date']) for row, _ in items) if v is not None]
            usdValues = [value for _, value in items if value is not None]
            countryStandard = catalog.standardPrice(country, plan)
            summary.append({
                'code': country,
                'name': places.countryName(country),
                'count': len(items),
                'median': catalog.formatMoney(statistics.median(localValues), local, True) if localValues else '',
                'usd': catalog.formatMoney(round(statistics.median(usdValues)), 'USD', True) if usdValues else '',
                'standard': catalog.formatMoney(countryStandard, local, True) if countryStandard else '',
            })
        summary.sort(key=lambda item: (-item['count'], item['name']))

    reported = [row[0].upper() for row in get_db().execute("SELECT DISTINCT country FROM prices WHERE status = 'visible'")]
    regions = sorted({code for code in reported if code in places.countries()} | ({view} if view else set()), key=places.countryName)
    focus = request.args.get('cell')
    currencies = {currency} | {row['currency'] for row in rows}
    return render_template('prices/index.html',
        view=view, viewName=places.countryName(view) if view else 'Worldwide', currency=currency, explicit=explicit,
        plan=plan, planName=catalog.planLabel(plan), plans=catalog.fixedLocationPlans(), period=period,
        periods=PERIODS, stats=stats, standard=standard, recent=recent, summary=summary,
        bands={'thresholds': thresholds, 'labels': catalog.bandLabels(thresholds, currency, explicit) if thresholds else []},
        regions=[(code, places.countryName(code)) for code in regions],
        bounds=WORLD_BOUNDS if view is None else places.countryBounds().get(view, WORLD_BOUNDS),
        focus=focus if focus and h3.is_valid_cell(focus) else None,
        formats=catalog.formatInfo(currencies, explicit), ratesDate=converter.latestDate, attribution=ATTRIBUTION)


@bp.route('/')
@exception_handler
def index():
    return render(None)


@bp.route('/<string(length=2):country>/')
@exception_handler
def countryView(country):
    view = resolveView(country)
    if not view:
        return render_template('main/error-404.html'), 404
    return render(view)


@bp.route('/data')
@exception_handler
def data():
    view = resolveView(request.args.get('view'))
    if view is False:
        return jsonify({'error': 'Unknown country'}), 404
    period, plan = filters()
    rows = currentReports(plan, period, view)
    currency = 'USD' if view is None else catalog.currencyFor(view)
    converter = Converter({row['currency'] for row in rows} | {currency})
    return jsonify({'type': 'FeatureCollection', 'features': cellFeatures(convertAll(rows, currency, converter), view, plan)})


@bp.route('/lookup')
@exception_handler
def lookup():
    return jsonify(places.search(request.args.get('q', '')[:60], (request.args.get('country') or '').upper() or None))


@bp.route('/cell')
@exception_handler
def cell():
    point = parsePoint(request.args.get('lat'), request.args.get('lng'))
    if point is None:
        return jsonify({'error': 'Invalid location'}), 400
    place, distance = places.nearest(*point, weighted=False)
    supported = place is not None and distance <= MAX_DISTANCE_KM
    country = place['country'] if supported else None
    cellId = h3.latlng_to_cell(point[0], point[1], RESOLUTION)
    return jsonify({
        'cell': cellId,
        'area': areaLabel(cellId, country) if country else None,
        'country': country,
        'countryName': places.countryName(country) if country else None,
        'supported': supported,
        'boundary': boundary(cellId),
    })


def addFormContext(form):
    countries = places.countries()
    info = {code: {'currencies': catalog.allowedCurrencies(code), 'taxIncluded': catalog.taxIncluded(code)} for code in countries}
    currencies = {currency for item in info.values() for currency in item['currencies']}
    plans = [(key, catalog.planLabel(key, withFormerName=True)) for key in catalog.fixedLocationPlans()]
    return dict(form=form, plans=plans, defaultPlan=catalog.DEFAULT_PLAN,
                countryOptions=sorted(((code, item['name']) for code, item in countries.items()), key=lambda c: c[1]),
                countryInfo=info, formats=catalog.formatInfo(currencies),
                latestDate=latestDate().isoformat(), firstDate=FIRST_DATE.isoformat())


@bp.route('/add', methods=['GET', 'POST'])
@exception_handler
def add():
    if request.method == 'POST':
        form = request.form
        error = None
        plan = form.get('plan')
        country = (form.get('country') or '').upper()
        currency = (form.get('currency') or '').upper()
        price = parseNumber(form.get('price'))
        feeText = form.get('fee', '').strip()
        fee = parseNumber(feeText) if feeText else None
        priceDate = parseDate(form.get('price_date'))
        point = parsePoint(form.get('lat'), form.get('lng'))
        method = form.get('method') if form.get('method') in METHODS else 'map'
        place = None

        if not turnstileVerify(form.get('cf-turnstile-response')):
            error = "Invalid captcha. Please try again"
        elif plan not in catalog.fixedLocationPlans():
            error = "Choose your plan."
        elif point is None:
            error = "Choose where this price is for: search for a town, or click the map."
        elif country not in places.countries():
            error = "Choose the country this price is for."
        elif currency not in catalog.allowedCurrencies(country):
            error = "Choose the currency you are billed in."
        elif price is None or price <= 0:
            error = "Enter the monthly price."
        elif priceDate is None or not FIRST_DATE <= priceDate <= latestDate():
            error = f"Enter the date of the bill, between {FIRST_DATE.isoformat()} and today."
        elif feeText and (fee is None or fee < 0):
            error = "Enter the one-time fee, or leave it empty."
        else:
            place, distance = places.nearest(*point, country=country, weighted=False)
            converter = Converter({currency})
            usdPrice = converter.convert(price, currency, 'USD', priceDate.isoformat())
            usdFee = converter.convert(fee, currency, 'USD', priceDate.isoformat()) if fee is not None else None
            if place is None or distance > MAX_DISTANCE_KM:
                error = f"That location doesn't look like it's in {places.countryName(country)}. Check the pin and the country."
            elif usdPrice is not None and not catalog.SANE_USD_PRICE[0] <= usdPrice <= catalog.SANE_USD_PRICE[1]:
                error = "That doesn't look like a monthly Starlink price. Check the amount and the currency."
            elif usdFee is not None and usdFee > catalog.SANE_USD_FEE:
                error = "That one-time fee looks too high. Check the amount and the currency."

        if error:
            flash(error, "warning")
            return render_template('prices/add.html', **addFormContext(form))

        cellId = h3.latlng_to_cell(point[0], point[1], RESOLUTION)
        db = get_db()
        db.execute('''INSERT INTO prices (date_added, price_date, plan, monthly_price, currency, upfront_fee, country, region, cell, location_method, on_starlink_ip, user_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (datetime.datetime.now(datetime.UTC).isoformat(timespec='seconds'), priceDate.isoformat(), plan, price, currency, fee,
             country.lower(), place['region'] or None, cellId, method, isStarlinkIp(getClientIp()), g.user['id'] if g.user else None))
        db.commit()
        flash("Thanks, your price has been added.", "success")
        return redirect(url_for('prices.countryView', country=country.lower(), plan=plan, cell=cellId))

    return render_template('prices/add.html', **addFormContext({}))


@bp.route('/admin', methods=['GET', 'POST'])
@exception_handler
@login_required
def admin():
    if g.user['role'] != 'admin':
        flash("Admin privileges required", "warning")
        return redirect(url_for('prices.index'))

    db = get_db()
    if request.method == 'POST':
        db.execute("UPDATE prices SET status = CASE status WHEN 'visible' THEN 'hidden' ELSE 'visible' END WHERE id = ?", (request.form.get('id'),))
        db.commit()
        return redirect(url_for('prices.admin'))

    rows = db.execute('''SELECT prices.*, users.email FROM prices LEFT JOIN users ON users.id = prices.user_id
        ORDER BY prices.id DESC LIMIT 500''').fetchall()
    reports = [dict(row,
                    area=areaLabel(row['cell'], row['country'].upper()),
                    countryName=places.countryName(row['country'].upper()),
                    planName=catalog.planLabel(row['plan'])) for row in rows]
    return render_template('prices/admin.html', reports=reports)
