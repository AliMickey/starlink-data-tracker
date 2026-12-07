from flask import request

# Visitor's real IP address. Cloudflare proxies all traffic and passes the
# visitor's address in CF-Connecting-IP; the socket address is only used when
# running locally without Cloudflare in front.
def getClientIp():
    return request.headers.get('CF-Connecting-IP') or request.remote_addr
