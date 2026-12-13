from flask import (
    Blueprint, render_template, request, flash, redirect, url_for, g
)
import re, requests, pycountry, datetime

from app.functions.wrappers import login_required
from app.functions.db import get_db
from app.functions.security import turnstileVerify
from app.functions import speeds
from app.views.network import displayName

bp = Blueprint('speedtest', __name__, url_prefix='/speedtests')

URL_PATTERN = re.compile(r'https:\/\/www\.speedtest\.net\/(?:result|i|my-result|[a-z])\/(?:[a-z]\/)?[0-9a-zA-Z\-]+(?:\.png)?')
REQUEST_HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/67.0.3396.87 Safari/537.36'}
MAX_URLS = 5

@bp.route('/', methods = ['GET'])
def index():
    data = speeds.countryData()
    selected = request.args.get('country', default = '', type = str).lower()
    if selected == 'all' or selected not in data['areas']:
        selected = ''
    names = {code: displayName(code.upper()) for code in data['areas'] if code != 'all'}
    return render_template('speedtest/index.html', data=data, names=names, selected=selected)

@bp.route('/region/<string:region>', methods = ['GET'])
def region(region):
    code = region.lower()
    if len(code) == 2 and pycountry.countries.get(alpha_2=code):
        return redirect(url_for('speedtest.index', country=code))
    return redirect(url_for('speedtest.index'))

@bp.route('/user/<string:username>', methods = ['GET'])
def user(username):
    userId = get_db().execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone()
    if not userId:
        flash("User not found", "warning")
        return redirect(url_for('speedtest.index'))

    listDict, statDict = getUserResults(userId[0])
    return render_template('speedtest/user.html', title=username, heading=username, listDict=listDict, statDict=statDict)

@bp.route('/me', methods = ['GET'])
@login_required
def me():
    listDict, statDict = getUserResults(g.user['id'])
    return render_template('speedtest/user.html', title="My Results", heading=g.user['email'], listDict=listDict, statDict=statDict, own=True)

def mbps(value, digits):
    return '' if value is None else f'{value / 1000:.{digits}f}'

def resultList(rows):
    listDict = {}
    for id, url, date_run, country, latency, download, upload in rows:
        listDict[id] = {'url': url, 'dateRun': date_run, 'country': country, 'countryName': displayName(country.upper()) if country else 'Unknown', 'latency': '' if latency is None else latency, 'download': mbps(download, 1), 'upload': mbps(upload, 1)}
    return listDict

def getUserResults(userId):
    listDb = get_db().execute('''
        SELECT id, url, datetime(date_run), country, latency, download, upload
        FROM speedtests
        WHERE user_id = ?
        ''', (userId,)).fetchall()
    return resultList(listDb), speeds.personalStats(userId)

@bp.route('/leaderboard', methods = ['GET'])
def leaderboard():
    db = get_db()
    statDict = {}
    for metric, order in (('latency', 'ASC'), ('download', 'DESC'), ('upload', 'DESC')):
        rows = db.execute(f'''
            SELECT {metric}, url, country, date(date_run)
            FROM speedtests
            WHERE {metric} IS NOT NULL AND country IS NOT NULL AND country != ''
            ORDER BY {metric} {order} LIMIT 3
            ''').fetchall()
        statDict[metric] = [{
            metric: value if metric == 'latency' else mbps(value, 2),
            'url': url,
            'country': country,
            'countryName': displayName(country.upper()),
            'date': dateRun or '',
        } for value, url, country, dateRun in rows]

    return render_template('speedtest/leaderboard.html', statDict=statDict)

@bp.route('/add', methods = ['GET', 'POST'])
def add():
    db = get_db()
    error = None
    source = ""
    userId = None
    added = 0

    if request.method == 'POST':
        if request.is_json:
            data = request.get_json(silent=True)
            urls = data.get('speedtest_url') if isinstance(data, dict) else None
        else:
            urls = request.form.get('urls')

        apiKey = request.args.get('api-key') or request.form.get('api-key')

        if apiKey:
            apiDetails = db.execute('SELECT user_id, source FROM users_api_keys WHERE key = ?', (apiKey,)).fetchone()
            if apiDetails:
                userId = apiDetails['user_id']
                source = apiDetails['source']
                if source == 'discord-starlink':
                    discordUserId = request.form['discord-user-id']
                    userIdCheck = db.execute('SELECT id FROM users WHERE discord_id = ?', (discordUserId,)).fetchone()
                    if userIdCheck:
                        userId = int(userIdCheck['id'])

                db.execute('UPDATE users_api_keys SET use_counter = use_counter + 1 WHERE key = ?', (apiKey,))
                db.commit()
            else:
                error = "API key is not valid"
        else:
            if g.user:
                userId = g.user['id']
            source = "website-official"
            if not turnstileVerify(request.form.get('cf-turnstile-response')):
                error = "Invalid captcha. Please try again"

        found = []
        if error is None:
            for url in URL_PATTERN.findall(urls if isinstance(urls, str) else ''):
                url = url.replace(".png", "").replace("my-result", "result")
                if url not in found:
                    found.append(url)
            if not found:
                error = "No Speedtest.net result links found."
            elif len(found) > MAX_URLS:
                error = f"You can submit up to {MAX_URLS} results at a time."

        if error is None:
            results = [(url, addResult(db, url, source, userId)) for url in found]
            failures = [f"Link {number}: {problem}" for number, (url, problem) in enumerate(results, 1) if problem]
            added = len(results) - len(failures)
            if len(results) == 1 and failures:
                error = results[0][1]
            elif failures:
                error = "\n".join([f"Added {added} of {len(results)} results."] + failures)

        if error is None:
            message = "Speedtest added successfully" if added == 1 else f"{added} speedtests added successfully"
            if source == "website-official":
                flash(message + ".", "success")
            else:
                return message + ", thanks!"
        else:
            if source == "website-official":
                flash(error, "warning")
            else:
                return error
        return redirect(url_for('speedtest.add'))

    return render_template('speedtest/add.html')

def fetchJson(url, params=None):
    response = requests.get(url, params=params, timeout=5, headers=REQUEST_HEADERS)
    if response.status_code != 200:
        return None
    try:
        return response.json()
    except ValueError:
        return None

def addResult(db, url, source, userId):
    if db.execute('SELECT EXISTS (SELECT 1 FROM speedtests WHERE url = ? LIMIT 1)', (url,)).fetchone()[0]:
        return "Speedtest result already exists."

    # Keep the optional client-type segment (e.g. /a/) as Ookla reuses ids across client types, pointing to different results
    resultPath = re.search(r'net/(?:result|i|my-result|[a-z])/((?:[a-z]/)?[0-9a-zA-Z\-]+)', url).group(1)
    try:
        data = fetchJson(f"https://www.speedtest.net/api/result/{resultPath}")
        if not isinstance(data, dict) or 'isp_name' not in data:
            return "Speedtest result could not be found. Ensure the URL is correct."
        if data['isp_name'] != "SpaceX Starlink":
            return "Speedtest was not run on Starlink."

        # Resolve country code by looking up the test servers in the public server list API
        server_name = data['server_name']
        country_code = None
        additionalServers = {str(server['server_id']): server['server_name'] for server in data.get('additional_servers', [])}
        lookups = [(server_name, lambda server: server.get('name') == server_name and server.get('sponsor') == data.get('sponsor_name'))]
        lookups += [(addName, lambda server, addId=addId: server.get('id') == addId) for addId, addName in additionalServers.items()]

        for searchName, matcher in lookups:
            servers = fetchJson("https://www.speedtest.net/api/js/servers", {'engine': 'js', 'search': searchName, 'limit': 50})
            if not isinstance(servers, list):
                continue
            match = next((server for server in servers if matcher(server)), None)
            if match and match.get('cc'):
                country_code = match['cc'].lower()
                break
    except requests.RequestException:
        return "Speedtest.net could not be reached. Please try again later."

    if country_code is None:
        return f"Could not detect country from {server_name}."
    if int(data['latency']) <= 5 or int(data['download']) >= 600000 or int(data['download']) <= 500 or int(data['upload']) >= 150000 or int(data['upload']) <= 500:
        return "This result is outside the accepted range, so it wasn't added. Latency must be above 5 ms, download between 0.5 and 600 Mbps, and upload between 0.5 and 150 Mbps."

    db.execute('INSERT INTO speedtests (date_added, date_run, url, country, server, latency, download, upload, source, user_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (datetime.datetime.now(datetime.UTC), datetime.datetime.fromtimestamp(data['date'], tz=datetime.timezone.utc), url, country_code, server_name, int(data['latency']), int(data['download']), int(data['upload']), source, userId))
    db.commit()
    return None
