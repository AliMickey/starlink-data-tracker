from flask import (
    current_app
)

import logging, smtplib
from threading import Thread
from email.mime.text import MIMEText
from email.header import Header
from email.utils import formataddr

def sendEmail(recipient, header, message):
    password = current_app.config['MIGADU_KEY']
    thread = Thread(target=sendEmailThread, args=(recipient,header,message,password))
    thread.start()

def sendEmailThread(recipient, header, message, password):
    msg = MIMEText(message, 'plain', 'utf-8')
    msg['Subject'] =  Header(header, 'utf-8')
    msg['From'] = formataddr((str(Header("Starlink Data Tracker", 'utf-8')), "admin@starlinktrack.com"))
    msg['To'] = recipient
    try:
        with smtplib.SMTP_SSL('smtp.migadu.com', 465, timeout=30) as server:
            server.login('admin@starlinktrack.com', password)
            server.sendmail("admin@starlinktrack.com", [recipient], msg.as_string() + "\n")
    except Exception:
        logging.exception("Sending email failed")