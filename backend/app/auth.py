"""Accounts, passwords and the login cookie."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, WebSocketException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.requests import HTTPConnection

from app.db import Login, User, get_db

COOKIE = "craft_session"
STAY_LOGGED_IN = timedelta(days=30)


def hash_password(password):
    # scrypt is made to be slow and use a lot of memory, so guessing passwords from a
    # stolen database takes forever. the salt is random so two same passwords look different
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${key.hex()}"


def check_password(password, stored):
    salt, key = stored.split("$")
    attempt = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    # compare_digest takes the same time no matter where they differ, so timing gives nothing away
    return hmac.compare_digest(attempt.hex(), key)


# checked when the username doesn't exist, so a wrong name takes as long as a wrong password
NOBODY = hash_password(secrets.token_hex(16))


def hash_token(token):
    # only the hash goes in the database, so someone who reads craft.db can't log in with it.
    # the token is already long and random, so a fast hash is fine here
    return hashlib.sha256(token.encode()).hexdigest()


def find_user(db, username, password):
    user = db.scalar(select(User).where(User.username == username))
    if not check_password(password, user.password_hash if user else NOBODY):
        return None
    return user


def start_login(db, user):
    """Saves a new login and returns the token that goes in the cookie."""
    now = datetime.now(timezone.utc)
    db.execute(delete(Login).where(Login.expires_at < now))  # clean up old ones while we're here
    token = secrets.token_urlsafe(32)
    db.add(Login(token_hash=hash_token(token), user_id=user.id, expires_at=now + STAY_LOGGED_IN))
    db.commit()
    return token


def end_login(db, token):
    db.execute(delete(Login).where(Login.token_hash == hash_token(token)))
    db.commit()


def user_from_cookie(conn: HTTPConnection, db):
    token = conn.cookies.get(COOKIE)
    if not token:
        return None
    login = db.get(Login, hash_token(token))
    # sqlite forgets the time zone, and these were saved in utc
    if login is None or login.expires_at.replace(tzinfo=timezone.utc) < datetime.now(timezone.utc):
        return None
    return db.get(User, login.user_id)


def current_user(conn: HTTPConnection, db: Session = Depends(get_db)):
    """Every route that needs a login depends on this. HTTPConnection is the part that
    normal requests and websockets have in common, so the same check works for both."""
    user = user_from_cookie(conn, db)
    if user is None:
        if conn.scope["type"] == "websocket":
            raise WebSocketException(status.WS_1008_POLICY_VIOLATION, "log in first")
        raise HTTPException(401, "log in first")
    return user


class LoginLimit:
    """Counts wrong passwords per address. Too many in a short time and that address waits.

    Like the empty timer, the time gets passed in so the tests don't have to wait.
    """

    MAX_TRIES = 5
    WINDOW = 10 * 60

    def __init__(self):
        self.failures = {}

    def blocked(self, who, now):
        recent = [t for t in self.failures.get(who, []) if now - t < self.WINDOW]
        self.failures[who] = recent  # forget the old ones so this doesn't grow forever
        return len(recent) >= self.MAX_TRIES

    def failed(self, who, now):
        self.failures.setdefault(who, []).append(now)

    def clear(self, who):
        self.failures.pop(who, None)


limit = LoginLimit()
