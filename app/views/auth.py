from flask import (
    Blueprint, g, redirect, render_template, request, session, url_for, flash
)
from werkzeug.security import check_password_hash, generate_password_hash
import functools, re, uuid, datetime

from app.functions.wrappers import exception_handler, login_required
from app.functions.db import get_db
from app.functions.notifications import sendEmail
from app.functions.security import turnstileVerify

bp = Blueprint('auth', __name__, url_prefix='/auth')

USERNAME_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,9}')
NEXT_PATTERN = re.compile(r'/(?!/)[\x21-\x5b\x5d-\x7e]*')

def safeNext(target):
    return target if target and NEXT_PATTERN.fullmatch(target) else None

def startSession(user):
    session.clear()
    session['user_id'] = user['id']
    session['session_version'] = user['session_version']

@bp.before_app_request
def load_logged_in_user():
    user_id = session.get('user_id')
    g.user = None
    if user_id is not None:
        user = get_db().execute(
            'SELECT * FROM users WHERE id = ?', (user_id,)).fetchone()
        if user is None or session.get('session_version', 0) != user['session_version']:
            session.clear()
        else:
            g.user = user

@bp.route('/register', methods=('GET', 'POST'))
def register():
    error = None
    nextPage = safeNext(request.args.get('next'))
    if request.method == 'POST':
        email = request.form['email'].strip()
        password = request.form['password']
        passwordRepeat = request.form['passwordRepeat']
        captcha = request.form.get('cf-turnstile-response')
        db = get_db()

        userEmailCheck = db.execute('SELECT EXISTS (SELECT 1 FROM users WHERE email = ? COLLATE NOCASE LIMIT 1)', (email,)).fetchone()[0]
        emailRegex = r'''(?:[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*|"(?:[\x01-\x08\x0b\x0c\x0e-\x1f\x21\x23-\x5b\x5d-\x7f]|\\[\x01-\x09\x0b\x0c\x0e-\x7f])*")@(?:(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?|\[(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?|[a-z0-9-]*[a-z0-9]:(?:[\x01-\x08\x0b\x0c\x0e-\x1f\x21-\x5a\x53-\x7f]|\\[\x01-\x09\x0b\x0c\x0e-\x7f])+)\])'''
        
        if not turnstileVerify(captcha):
            error = "Invalid captcha. Please try again"
        elif not email:
            error = "Email address is required"
        elif not re.fullmatch(emailRegex, email, re.IGNORECASE):
            error = "Email address is not valid"
        elif userEmailCheck == 1:
            error = "Email address is already registered"
        elif not password or not passwordRepeat:
            error = "Password is required"
        elif len(password) < 8:
            error = "Password must be a minimum of 8 characters"
        elif password != passwordRepeat:
            error = "Passwords do not match"

        if error is None:
            userId = db.execute(
                'INSERT INTO users (email, password, role, time_zone) VALUES (?, ?, ?, ?)', (email, generate_password_hash(password), "user", "UTC")).lastrowid
            db.commit()
            startSession(db.execute('SELECT id, session_version FROM users WHERE id = ?', (userId,)).fetchone())
            flash("Account created. You're now logged in.", "success")
            return redirect(nextPage or url_for('main.index'))
        else:
            flash(error, "warning")

    return render_template('auth/register.html', nextPage=nextPage)

@bp.route('/login', methods=('GET', 'POST'))
def login():
    error = None
    nextPage = safeNext(request.args.get('next'))
    if request.method == 'POST':
        email = request.form['email'].strip()
        password = request.form['password']
        db = get_db()
        if not turnstileVerify(request.form.get('cf-turnstile-response')):
            error = "Invalid captcha. Please try again"
        else:
            matches = db.execute('SELECT * FROM users WHERE email = ? COLLATE NOCASE', (email,)).fetchall()
            user = next((match for match in sorted(matches, key=lambda match: match['email'] != email) if check_password_hash(match['password'], password)), None)
            if user is None:
                error = "Incorrect email address or password. Please try again."
        
        if error:
            flash(error, "warning")
        else:
            startSession(user)
            return redirect(nextPage or url_for('main.index'))

    return render_template('auth/login.html', nextPage=nextPage)

@bp.route('/account', methods=('GET', 'POST'))
@login_required
def account():
    error = None
    db = get_db()
    userDetails = db.execute('SELECT id, email, username, discord_id FROM users WHERE id = ?', (g.user['id'],)).fetchone()
    userApiKeys = db.execute('SELECT key, name, use_counter FROM users_api_keys WHERE user_id = ?', (g.user['id'],)).fetchall()

    if request.method == 'POST':
        if request.form["btn"] == "user":
            username = request.form.get('username', '').strip() or None
            userUsernameCheck = db.execute('SELECT EXISTS (SELECT 1 FROM users WHERE username = ? AND id != ? LIMIT 1)', (username, g.user['id'])).fetchone()[0]

            if username and userUsernameCheck == 1:
                error = "Username is taken"
            elif username and len(username) > 10:
                error = "Username must be a maximum of 10 characters"
            elif username and not USERNAME_PATTERN.fullmatch(username):
                error = "Username can only use letters, numbers, dots, dashes and underscores, and must start with a letter or number"

            if error is None:
                db.execute('UPDATE users SET username = ? WHERE id = ?', (username, g.user['id']))
                db.commit()
                flash("Username saved." if username else "Username removed. You no longer have a public page.", "success")

        elif request.form["btn"] == "delete-user":
            if request.form.get('email', '').strip().lower() != userDetails['email'].lower():
                error = "Type your email address to confirm deleting your account"
            else:
                userId = g.user['id']
                db.execute('DELETE FROM users WHERE id = ?', (userId,))
                db.execute('DELETE FROM users_api_keys WHERE user_id = ?', (userId,))
                db.execute('DELETE FROM users_password_reset WHERE user_id = ?', (userId,))
                db.commit()
                session.clear()
                flash("Your account has been deleted", "success")
                return redirect(url_for('main.index'))

        elif request.form["btn"] == "logout-others":
            newVersion = g.user['session_version'] + 1
            db.execute('UPDATE users SET session_version = ? WHERE id = ?', (newVersion, g.user['id']))
            db.commit()
            session['session_version'] = newVersion
            flash("You have been logged out on all other devices", "success")

        elif request.form["btn"] == "api-key-new":
            apiKeyName = request.form['apiKeyNewName']

            if len(userApiKeys) == 3:
                error = "API Key limit reached"
            elif not apiKeyName:
                error = "An API key name is required"
            
            if error is None:
                apiKey = str(uuid.uuid4())
                db.execute('INSERT INTO users_api_keys (key, date_time, source, name, use_counter, user_id) VALUES (?, ?, ?, ?, ?, ?)', 
                        (apiKey, datetime.datetime.now(datetime.UTC), 'script-official', apiKeyName, 0, g.user['id']))
                db.commit()
                flash("API key added.", "success")

        elif request.form["btn"] == "api-key-delete":
            apiKey = request.form['apiKey']
            if any(apiKey == key['key'] for key in userApiKeys):
                db.execute('DELETE FROM users_api_keys WHERE key = ?', (apiKey,))
                db.commit()
                flash("API key deleted.", "success")
            else:
                error = "API key not found."

        elif request.form["btn"] == "speedtest":
            discordId = request.form['discordId'].strip() or None

            if discordId and not (discordId.isascii() and discordId.isdigit()):
                error = "Discord ID must be a number"

            if error is None:
                db.execute('UPDATE users SET discord_id = ? WHERE id = ?', (discordId, g.user['id']))
                db.commit()
                flash("Discord ID saved." if discordId else "Discord ID removed.", "success")

        if error:
            flash(error, "warning")
        return redirect(url_for('auth.account'))

    return render_template('auth/account.html', userDetails=userDetails, userApiKeys=userApiKeys)

@bp.route('/forgot-password', methods=('GET', 'POST'))
def forgotPassword():
    error = None

    if request.method == 'POST':
        email = request.form['email'].strip()
        captcha = request.form.get('cf-turnstile-response')
        db = get_db()

        if not turnstileVerify(captcha):
            error = "Invalid captcha. Please try again"

        if error is None:
            for user in db.execute('SELECT * FROM users WHERE email = ? COLLATE NOCASE', (email,)).fetchall():
                userID = user['id']
                # Allow only two password reset requests per day
                datePastDay = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=1)
                resetPassCount = db.execute('SELECT count(id) FROM users_password_reset WHERE user_id = ? AND date_time BETWEEN ? AND ?', (userID, datePastDay, datetime.datetime.now(datetime.UTC))).fetchone()            
                if resetPassCount[0] < 2:
                    resetKey = uuid.uuid4()
                    db.execute('INSERT INTO users_password_reset (reset_key, user_id, date_time, activated) VALUES (?, ?, ?, ?) ', 
                        (str(resetKey), userID, datetime.datetime.now(datetime.UTC), False))
                    db.commit()

                    sendEmail(user['email'], "Reset password", f"Use the following link to reset your password for Starlink Data Tracker. It expires in 24 hours. https://starlinktrack.com/auth/reset-password/{resetKey}")
            
            # Generic message to prevent brute email validity checks
            message = "If the provided email exists, you will soon receive an email with instructions. Please check your spam folder. (You can only change your password twice per day)"
            flash(message, "success")
        
        else:
            flash(error, "warning")

    return render_template('auth/forgot-password.html')

@bp.route('/reset-password/<string:resetKey>', methods=('GET', 'POST'))
def resetPassword(resetKey):
    error = None
    db = get_db()
    resetPassDetails = db.execute('SELECT user_id, datetime(date_time), activated FROM users_password_reset WHERE reset_key = ?', (resetKey,)).fetchone()

    if not resetPassDetails or not checkPasswordResetValidity(resetPassDetails[1], resetPassDetails['activated']):
        flash("This reset link has expired or has already been used. Request a new one below.", "warning")
        return redirect(url_for('auth.forgotPassword'))

    if request.method == 'POST':
        password = request.form['password']
        passwordRepeat = request.form['passwordRepeat']

        if not password or not passwordRepeat:
            error = 'Password is required'
        elif len(password) < 8:
            error = "Password must be a minimum of 8 characters"
        elif password != passwordRepeat:
            error = 'Passwords do not match'

        if error is None:
            db.execute(
                'UPDATE users SET password = ?, session_version = session_version + 1 WHERE id = ?',
                (generate_password_hash(password), resetPassDetails['user_id']))
            db.execute(
                'UPDATE users_password_reset SET activated = 1 WHERE user_id = ?',
                (resetPassDetails['user_id'],))
            db.commit()
            sendEmail(db.execute('SELECT email FROM users WHERE id = ?', (resetPassDetails['user_id'],)).fetchone()[0], "Account activity", "Your password has been succesfully reset.")
            session.clear()
            flash("Password reset successfully", "success")
            return redirect(url_for('auth.login'))
        flash(error, "warning")

    return render_template('auth/reset-password.html')
    
@bp.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('main.index'))

@exception_handler  
def checkPasswordResetValidity(genTime, activated):
    generatedDateTime = datetime.datetime.strptime(genTime, "%Y-%m-%d %H:%M:%S").replace(tzinfo=datetime.UTC)
    age = datetime.datetime.now(datetime.UTC) - generatedDateTime
    return activated == 0 and datetime.timedelta(0) <= age < datetime.timedelta(hours=24)
