from flask import (
    Blueprint, render_template, request
)
import ipaddress, pycountry, socket, re, datetime
import pandas as pd
from time import time

# App imports
from app.functions.wrappers import exception_handler
from app.functions.db import get_db
from app.functions.security import getClientIp
from app.functions.addresses import ipBlock, ipPop
from app.functions.places import countries, countryName
from app.functions.pops import popCity, popPlace

bp = Blueprint('network', __name__, url_prefix='/network')

bp.add_app_template_filter(popCity, 'popCity')
bp.add_app_template_filter(popPlace, 'popPlace')

geoip_cache = {
    "data": None,
    "last_updated": 0,
}

starlink_networks = {
    "networks": [],
    "last_updated": None,
}

# Dashboard for network page
@bp.route('/')
@exception_handler
def index():
    cloudflareIp = getClientIp()

    geoIp = fetch_geoip_csv()
    visit = None

    for index, row in geoIp.iterrows():       
        if ipaddress.ip_address(cloudflareIp) in ipaddress.ip_network(row['subnet']): 
            isp = "Starlink"
            pop = ipPop(cloudflareIp)
            
            country = displayName(row['country'])
            city = row['city'] if isinstance(row['city'], str) else ''
            visit = recordBlock(cloudflareIp, row['country'], pop)
            break

        else:
            isp = "Not Starlink"
            pop = None
            country = "N/A"
            city = "N/A"
    
    userNetwork = {'ip': cloudflareIp, 'isp': isp, 'pop': pop, 'location': ', '.join(part for part in (city, country) if part and part != 'N/A')}

    return render_template('network/index.html', userNetwork=userNetwork, visit=visit, rollout=rolloutData())

@bp.route('/<string(length=2):country>/')
@exception_handler
def countryView(country):
    code = country.upper()
    rows = get_db().execute('SELECT block, protocol_type, pop, days_seen, date(first_seen), date(last_seen) FROM network WHERE country = ? ORDER BY last_seen DESC', (code,)).fetchall()
    if not rows and code not in countries():
        return render_template('main/error-404.html'), 404
    summary = {'ipv4': 0, 'ipv6': 0, 'reports': 0, 'firstSeen': None, 'lastSeen': None}
    pops, blocks = {}, []
    for block, protocol, pop, days, firstSeen, lastSeen in rows:
        if protocol not in ('ipv4', 'ipv6'):
            continue
        totals = [summary, pops.setdefault(pop, {'ipv4': 0, 'ipv6': 0, 'reports': 0, 'lastSeen': None})] if pop else [summary]
        for entry in totals:
            entry[protocol] += 1
            entry['reports'] += days
            if lastSeen and (entry['lastSeen'] is None or lastSeen > entry['lastSeen']):
                entry['lastSeen'] = lastSeen
        if firstSeen and (summary['firstSeen'] is None or firstSeen < summary['firstSeen']):
            summary['firstSeen'] = firstSeen
        blocks.append({'block': block, 'protocol': 'IPv6' if protocol == 'ipv6' else 'IPv4', 'pop': pop, 'reports': days, 'firstSeen': firstSeen, 'lastSeen': lastSeen})
    pops = sorted(pops.items(), key=lambda item: (-(item[1]['ipv4'] + item[1]['ipv6']), item[0]))
    return render_template('network/country.html', code=code, name=displayName(code), summary=summary, pops=pops, blocks=blocks)

def displayName(code):
    name = countryName(code)
    if name == code:
        match = pycountry.countries.get(alpha_2=code)
        name = getattr(match, 'common_name', None) or match.name if match else code
    return name

def recency(lastSeen, today):
    if not lastSeen:
        return 'older'
    age = (today - datetime.date.fromisoformat(lastSeen)).days
    return 'month' if age <= 30 else 'year' if age <= 365 else 'older'

def rolloutData():
    today = datetime.datetime.now(datetime.UTC).date()
    reports = {}
    rows = get_db().execute('SELECT block, protocol_type, country, pop, days_seen, date(first_seen), date(last_seen) FROM network ORDER BY last_seen DESC').fetchall()
    for block, protocol, country, pop, days, firstSeen, lastSeen in rows:
        if protocol not in ('ipv4', 'ipv6') or not country:
            continue
        report = reports.setdefault(country, {'name': displayName(country), 'ipv4': 0, 'ipv6': 0, 'reports': 0, 'pops': {}, 'firstSeen': None, 'lastSeen': None})
        report[protocol] += 1
        report['reports'] += days
        if pop:
            report['pops'][pop] = report['pops'].get(pop, 0) + 1
        if firstSeen and (report['firstSeen'] is None or firstSeen < report['firstSeen']):
            report['firstSeen'] = firstSeen
        if lastSeen and (report['lastSeen'] is None or lastSeen > report['lastSeen']):
            report['lastSeen'] = lastSeen
    for report in reports.values():
        report['recency'] = recency(report['lastSeen'], today)
        codes = sorted(report['pops'], key=lambda pop: (-report['pops'][pop], pop))
        report['pops'] = [popCity(code) for code in codes]
        report['popSearch'] = ' '.join(codes + report['pops'])
    return dict(sorted(reports.items(), key=lambda item: item[1]['lastSeen'] or '', reverse=True))

@exception_handler
def recordBlock(ip, country, pop):
    block = ipBlock(ip)
    if block is None:
        return None
    protocol = 'ipv6' if ':' in block else 'ipv4'
    now = datetime.datetime.now(datetime.UTC).strftime('%Y-%m-%d %H:%M:%S')
    db = get_db()
    previous = db.execute('SELECT 1 FROM network WHERE block = ?', (block,)).fetchone()
    isFirst = db.execute('SELECT 1 FROM network WHERE country = ? AND protocol_type = ?', (country, protocol)).fetchone() is None
    db.execute('''INSERT INTO network (block, protocol_type, country, pop, days_seen, first_seen, last_seen) VALUES (?, ?, ?, ?, 1, ?, ?)
        ON CONFLICT (block) DO UPDATE SET country = excluded.country, pop = coalesce(excluded.pop, network.pop),
        days_seen = network.days_seen + (date(network.last_seen) IS NOT date(excluded.last_seen)), last_seen = excluded.last_seen''',
        (block, protocol, country, pop, now, now))
    db.commit()
    return {'block': block, 'protocol': 'IPv6' if protocol == 'ipv6' else 'IPv4', 'country': displayName(country), 'code': country, 'pop': pop, 'new': previous is None, 'firstInCountry': isFirst}

# Function to fetch geoip data
@exception_handler
def fetch_geoip_csv():
    refresh_interval = 43200  # 12 hours

    # Access and modify the global cache
    global geoip_cache

    current_time = time()

    # Refresh cache if it's expired or not initialized
    if geoip_cache["data"] is None or current_time - geoip_cache["last_updated"] > refresh_interval:
        geoip_cache["data"] = pd.read_csv(
            'https://geoip.starlinkisp.net/feed.csv',
            names=['subnet', 'country', 'state', 'city', 'NaN'], header=None
        )
        geoip_cache["last_updated"] = current_time

    return geoip_cache["data"]

def isStarlinkIp(ip):
    try:
        address = ipaddress.ip_address(ip)
        geoIp = fetch_geoip_csv()
        if geoIp is None:
            return None
        if starlink_networks["last_updated"] != geoip_cache["last_updated"]:
            starlink_networks["networks"] = [ipaddress.ip_network(subnet, strict=False) for subnet in geoIp['subnet']]
            starlink_networks["last_updated"] = geoip_cache["last_updated"]
        return any(address in network for network in starlink_networks["networks"])
    except Exception:
        return None
