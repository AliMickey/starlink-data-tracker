from flask import current_app, request
import logging, requests

# Visitor's real IP address. Cloudflare proxies all traffic and passes the
# visitor's address in CF-Connecting-IP; the socket address is only used when
# running locally without Cloudflare in front.
def getClientIp():
    return request.headers.get('CF-Connecting-IP') or request.remote_addr

# Verify a Cloudflare Turnstile token submitted with a form
def turnstileVerify(token):
    secret = current_app.config.get('TURNSTILE_SECRET_KEY')
    if not secret:
        logging.error("TURNSTILE_SECRET_KEY is not set, rejecting captcha")
        return False
    if not token:
        return False

    try:
        response = requests.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data={'secret': secret, 'response': token, 'remoteip': getClientIp()},
            timeout=5
        )
        return response.json().get('success', False) is True
    except (requests.RequestException, ValueError):
        logging.exception("Turnstile verification request failed")
        return False
