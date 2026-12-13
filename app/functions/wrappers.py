from flask import (
    g, redirect, url_for, request, flash
)

import logging
from functools import wraps

logging.basicConfig(level=logging.INFO)


def exception_handler(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception:
            logging.exception(f"Exception occurred in {func.__name__}")
            return None
    return wrapper

def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Log in to continue.", "info")
            return redirect(url_for('auth.login', next=request.full_path.rstrip('?')))
        return view(**kwargs)
    return wrapped_view