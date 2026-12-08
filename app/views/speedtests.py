from flask import (
    Blueprint, current_app, render_template, request, flash, redirect, url_for, g
)
import re, requests, json, pycountry, datetime

from app.functions.wrappers import login_required
from app.functions.db import get_db
from app.functions.security import turnstileVerify
from app.functions import speeds
from app.views.network import displayName

bp = Blueprint('speedtest', __name__, url_prefix='/speedtests')

@bp.route('/', methods = ['GET'])
def index():
    data = speeds.mapData()
    selected = request.args.get('country', default = '', type = str).lower()
    if selected == 'all' or selected not in data['areas']:
        selected = ''
    names = {code: displayName(code.upper()) for code in data['areas'] if code != 'all'}

    mapBounds = None
    if selected:
        with open(current_app.root_path + '/static/other/regions-bbox.json') as f:
            box = json.load(f).get(selected)
        if box:
            mapBounds = [[box['sw']['lon'], box['sw']['lat']], [box['ne']['lon'], box['ne']['lat']]]

    listDb = get_db().execute('''
            SELECT id, url, datetime(date_run), country, latency, download, upload
            FROM speedtests
            ORDER BY date_run DESC
            LIMIT 10
            ''').fetchall()

    return render_template('speedtest/index.html', data=data, names=names, selected=selected, mapBounds=mapBounds, listDict=resultList(listDb))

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

def resultList(rows):
    listDict = {}
    for id, url, date_run, country, latency, download, upload in rows:
        listDict[id] = {'url': url, 'dateRun': date_run, 'country': country, 'latency': latency, 'download': f'{download / 1000:.1f}', 'upload': f'{upload / 1000:.1f}'}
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
    statDict = {'latency': [], 'download': [], 'upload': []}
    
    latency = db.execute('''
        SELECT latency, url, country, date_run
        FROM speedtests
        ORDER BY latency asc LIMIT 3
        ''').fetchall()
    download = db.execute('''
        SELECT download, url, country, date_run
        FROM speedtests
        ORDER BY download DESC LIMIT 3
        ''').fetchall()
    upload = db.execute('''
        SELECT upload, url, country, date_run
        FROM speedtests
        ORDER BY upload DESC LIMIT 3
        ''').fetchall()

    for result in latency:
        statDict['latency'].append({
            'latency': result[0], 
            'url': result[1], 
            'country': result[2], 
            'date': datetime.datetime.fromisoformat(str(result[3])).date().strftime("%Y-%m-%d")
        })

    for result in download:
        statDict['download'].append({
            'download': f'{result[0]/1000:.2f}', 
            'url': result[1], 
            'country': result[2], 
            'date': datetime.datetime.fromisoformat(str(result[3])).date().strftime("%Y-%m-%d")
        })

    for result in upload:
        statDict['upload'].append({
            'upload': f'{result[0]/1000:.2f}', 
            'url': result[1], 
            'country': result[2], 
            'date': datetime.datetime.fromisoformat(str(result[3])).date().strftime("%Y-%m-%d")
        })
        
    return render_template('speedtest/leaderboard.html', statDict=statDict)

@bp.route('/add', methods = ['GET', 'POST'])
def add():
    db = get_db()
    error = None
    source = ""

    if request.method == 'POST':
        if request.is_json:
            data = request.get_json()
            urls = data.get('speedtest_url') 
        else:
            urls = request.form['urls']

        if request.args.get('api-key'):
            apiKey = request.args.get('api-key')
        elif request.form.get('api-key'):
            apiKey = request.form.get('api-key')
        else:
            apiKey = None            

        if apiKey:
            apiDetails = db.execute('SELECT user_id, source, use_counter FROM users_api_keys WHERE key = ?', (apiKey,)).fetchone()
            if apiDetails:
                userId = apiDetails['user_id']
                source = apiDetails['source']
                if source == 'discord-starlink':
                    discordUserId = request.form['discord-user-id']
                    userIdCheck = db.execute('SELECT id FROM users WHERE discord_id = ?', (discordUserId,)).fetchone()
                    if userIdCheck:
                        userId = int(userIdCheck['id'])

                db.execute('UPDATE users_api_keys SET use_counter = ? WHERE key = ?', (apiDetails['use_counter'] + 1, apiKey))
                db.commit()
            else:
                error = "API key is not valid"
        else:
            if g.user:
                userId = g.user['id']
                source = "website-official"
            else:
                userId = None
                source = "website-official"
            if not turnstileVerify(request.form.get('cf-turnstile-response')):
                error = "Invalid captcha. Please try again"

        urlPattern = re.compile(r'https:\/\/www\.speedtest\.net\/(?:result|i|my-result|[a-z])\/(?:[a-z]\/)?[0-9a-zA-Z\-]+(?:\.png)?')
        urls = urlPattern.findall(urls) if error is None else []
        if len(urls) > 5:
            error = "You can submit up to 5 results at a time."
            urls = []

        for url in urls:
            if re.search('png', url):
                        url = url.replace(".png", "")
            if re.search('my-result', url):
                        url = url.replace("my-result", "result")

            dbCheck = db.execute('SELECT EXISTS (SELECT 1 FROM speedtests WHERE url = ? LIMIT 1)', (url,)).fetchone()[0]
            if dbCheck == 0:
                # Keep the optional client-type segment (e.g. /a/) as Ookla reuses ids across client types, pointing to different results
                resultPath = re.search(r'net/(?:result|i|my-result|[a-z])/((?:[a-z]/)?[0-9a-zA-Z\-]+)', url).group(1)
                response = requests.get(f"https://www.speedtest.net/api/result/{resultPath}", timeout=5, headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/67.0.3396.87 Safari/537.36'})
                data = None
                if response.status_code == 200:
                    try:
                        data = response.json()
                    except ValueError:
                        data = None
                if data and 'isp_name' in data:
                    country_code = None

                    if data['isp_name'] == "SpaceX Starlink":
                        server_name = data['server_name']
                        requestHeaders = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/67.0.3396.87 Safari/537.36'}

                        # Resolve country code by looking up the test servers in the public server list API
                        additionalServers = {str(server['server_id']): server['server_name'] for server in data.get('additional_servers', [])}
                        lookups = [(server_name, lambda server: server.get('name') == server_name and server.get('sponsor') == data.get('sponsor_name'))]
                        lookups += [(addName, lambda server, addId=addId: server.get('id') == addId) for addId, addName in additionalServers.items()]

                        for searchName, matcher in lookups:
                            serversResponse = requests.get("https://www.speedtest.net/api/js/servers", params={'engine': 'js', 'search': searchName, 'limit': 50}, timeout=5, headers=requestHeaders)
                            if serversResponse.status_code == 200:
                                try:
                                    servers = serversResponse.json()
                                except ValueError:
                                    servers = []
                                match = next((server for server in servers if matcher(server)), None)
                                if match and match.get('cc'):
                                    country_code = match['cc'].lower()
                                    break

                        if country_code is None:
                            error = f"Could not detect country from {server_name}."
                        elif int(data['latency']) <= 5 or int(data['download']) >= 600000 or int(data['download']) <= 500 or int(data['upload']) >= 150000 or int(data['upload']) <= 500:
                            error = "Speedtest contains potentially inaccurate results. Please try again.\nLimits: Latency (> 5ms), Download (600Mbps - 0.5Mbps), Upload(150Mbps - 0.5Mbps)."
                        else:
                            db.execute('INSERT INTO speedtests (date_added, date_run, url, country, server, latency, download, upload, source, user_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', 
                                (datetime.datetime.now(datetime.UTC), datetime.datetime.fromtimestamp(data['date'], tz=datetime.timezone.utc), url, country_code, server_name, int(data['latency']), int(data['download']), int(data['upload']), source, userId))
                            db.commit()
                    else:
                        error = "Speedtest was not run on Starlink."
                else:
                    error = "Speedtest result could not be found. Ensure the URL is correct."
            else:
                error = "Speedtest result already exists."

        if error is None:
            if source == "website-official":
                flash("Speedtest added successfully.", "success")
            else:
                return "Speedtest added successfully, thanks!"
        else:
            if source == "website-official":
                flash(error, "warning")
            else:
                return error

    return render_template('speedtest/add.html')
