from flask import (
    Blueprint, flash, redirect, render_template, request, abort, url_for, current_app, g
)
from discord_webhook import DiscordWebhook, DiscordEmbed
import re, datetime

from app.functions.wrappers import exception_handler, login_required
from app.functions.db import get_db
from app.functions.security import turnstileVerify

bp = Blueprint('firmware', __name__, url_prefix='/firmware')

REDDIT_THREAD = re.compile(r'https://(?:www\.)?reddit\.com/r/starlink/(?:comments|s)/[a-z0-9]+(?:/[\w-]+)*/?(?:\?[\w=&-]*)?', re.IGNORECASE | re.ASCII)


def validRedditThread(url):
    return REDDIT_THREAD.fullmatch(url) is not None

@bp.route('/')
def index():
    dishyListDict = getFirmwareData(listType="dishy", range=5)
    routerListDict = getFirmwareData(listType="router", range=4)
    appListDict = getFirmwareData(listType="app", range=4)

    return render_template('firmware/index.html', dishyListDict=dishyListDict, routerListDict=routerListDict, appListDict=appListDict)

@bp.route('/<string:listType>', methods = ['GET', 'POST'])
def list(listType):
    if request.method == 'POST':
        db = get_db()
        if request.form["btn"] == "addRedditThread":
            redditThread = request.form['redditThread'].strip()
            versionID = request.form['id']
            if not turnstileVerify(request.form.get('cf-turnstile-response')):
                flash("Invalid captcha. Please try again", "warning")
            elif not validRedditThread(redditThread):
                flash("Reddit link must point to a post on r/Starlink", "warning")
            elif db.execute("UPDATE firmware SET reddit_thread = ? WHERE id = ? AND coalesce(reddit_thread, '') = ''", (redditThread, versionID)).rowcount:
                db.commit()
                flash("Reddit Thread updated successfully", "success")
            else:
                flash("This version already has a Reddit thread", "warning")
            return redirect(url_for('firmware.list', listType=listType))

    if listType in ['dishy', 'router', 'app', 'web', 'hardware']:
        listDict = getFirmwareData(listType)
        return render_template('firmware/list.html', listType=listType, listDict=listDict)

    else:
        abort(404)

@bp.route('/<string:listType>/admin', methods = ['GET', 'POST'])
@login_required
def listAdmin(listType):
    db = get_db()  
    if g.user['role'] == "admin":
        if request.method == 'POST':
            if request.form["btn"] == "updateVersion":
                versionID = request.form['versionID']
                dateTimeAdded = request.form['dateTimeAdded'].strip()
                version = request.form['version']
                redditThread = request.form['redditThread']

                try:
                    dateTimeAdded = datetime.datetime.strptime(dateTimeAdded, "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M:%S")
                except ValueError:
                    flash("Date must be in the format YYYY-MM-DD HH:MM:SS", "warning")
                    return redirect(url_for('firmware.listAdmin', listType=listType))

                db.execute('UPDATE firmware SET date_added = ?, version_info = ?, reddit_thread = ? WHERE id = ?', (dateTimeAdded, version, redditThread, versionID))
                db.commit()
                flash("Version updated successfully", "success")
                return redirect(url_for('firmware.listAdmin', listType=listType))

            if request.form["btn"] == "removeVersion":
                versionID = request.form['versionID']
                db.execute('DELETE FROM firmware WHERE id = ?', (versionID,))
                db.commit()
                flash("Version removed successfully", "success")
                return redirect(url_for('firmware.listAdmin', listType=listType))

        listDict = getFirmwareData(listType)
        return render_template('firmware/listAdmin.html', listType=listType, listDict=listDict)

    else:
        flash("Admin privileges required", "warning")
        return redirect(url_for('firmware.index'))

@bp.route('/add', methods = ['GET', 'POST'])
def add():
    db = get_db()
    error = None

    if request.method == 'POST':
        listDetails = {'dishy': r'^\d{4}[.]\d{2}[.]\d{2}.*$',
                        'router': r'^\d{4}[.]\d{2}[.]\d{2}.*$',
                        'app': r'^\d{4}[.]\d{2}[.]\d{1}$',
                        'web': r'^\d{1}[.]\d{1}[.]\d{1,2}$',
                        'hardware': ''}

        listType = request.form['listType']
        version = request.form['version'].strip()
        redditThread = request.form['redditThread'].strip()

        if not turnstileVerify(request.form.get('cf-turnstile-response')):
            error = "Invalid captcha. Please try again"
        elif not version:
            error = "Version is required"
        elif listType in listDetails:
            dbCheck = db.execute('SELECT EXISTS (SELECT 1 FROM firmware WHERE type = ? AND version_info = ? LIMIT 1)', (listType, version)).fetchone()[0]
            listRegex = re.compile(listDetails[listType])
            if dbCheck == 1:
                error = "This version already exists"

            elif not re.search(listRegex, version):
                error = "Version format is not correct, refer to existing entries for the correct format"
            
            elif redditThread and not validRedditThread(redditThread):
                error = "Reddit link must point to a post on r/Starlink"
        else:
            error = "Invalid list type"

        if error is None:
            db.execute('INSERT INTO firmware (date_added, type, version_info, reddit_thread) VALUES (?, ?, ?, ?)', (datetime.datetime.now(datetime.UTC), listType, version, redditThread))
            db.commit()
            sendNotification(version, listType)
            return redirect(url_for('firmware.list', listType=listType))

        else:
            flash(error, "warning")
            return redirect(url_for('firmware.add'))
            
    return render_template('firmware/add.html')


def getFirmwareData(listType, range=-1):
    listDict = {}
    rowData = get_db().execute('''
        SELECT id, date_added, date(date_added), datetime(date_added), version_info, reddit_thread
        FROM firmware
        WHERE type = ?
        ORDER BY date_added
        DESC LIMIT ?
    ''', (listType, range)).fetchall()

    for id, stored, dateAdded, dateTimeAdded, version, reddit in rowData:
        listDict[id] = {'dateAdded': dateAdded or stored, 'dateTimeAdded': dateTimeAdded or stored, 'id': id, 'version': version, 'reddit': reddit}

    return listDict

@exception_handler
def sendNotification(version, type):
    webhook = DiscordWebhook(url=current_app.config['DISCORD_WEBHOOK'], timeout=10)
    hostDomain = url_for('index', _external=True)
    embed = DiscordEmbed(title=version, description=f"[starlinktrack.com]({hostDomain}firmware/{type})", color=242424)
    embed.add_embed_field(name='Firmware Type', value=type.capitalize())
    embed.set_thumbnail(url=hostDomain[:-1] + url_for('static', filename=f'img/firmware/thumbnails/{type}.png'))
    embed.set_timestamp()
    webhook.add_embed(embed)
    webhook.execute()
