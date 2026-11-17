from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import current_user, signed_in_user
from app.models import User, UserStatus
from app.ratelimit import (
    LOGIN_FAILURES_PER_EMAIL, LOGIN_FAILURES_PER_IP, RESET_REQUESTS_PER_IP, client_ip, too_many,
)
from app.schemas import Credentials, ForgotPasswordIn, PasswordChangeIn, SetupIn, UserOut
from app.security import DUMMY_HASH, hash_password, verify_password
from app.sessions import revoke_sessions, session_account, start_session

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(body: Credentials, request: Request, db: Session = Depends(get_db)) -> UserOut:
    ip = client_ip(request)
    # Checked before the password, so a locked-out account can't be guessed at all.
    if wait := max(LOGIN_FAILURES_PER_EMAIL.retry_after(body.email), LOGIN_FAILURES_PER_IP.retry_after(ip)):
        raise too_many(wait, "failed sign-in attempts")
    user = db.scalar(select(User).where(User.email == body.email))
    password_ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not password_ok:
        LOGIN_FAILURES_PER_EMAIL.record(body.email)
        LOGIN_FAILURES_PER_IP.record(ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if user.status == UserStatus.pending:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your application is still awaiting approval")
    if user.status == UserStatus.rejected:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your application was rejected")
    start_session(request, user)
    return UserOut.model_validate(user)


@router.post("/setup")
def setup(body: SetupIn, request: Request, db: Session = Depends(get_db), user: User = Depends(signed_in_user)) -> UserOut:
    """First sign-in, or the sign-in after an administrator reset your password: set your name and
    replace the password the administrator gave you."""
    # Only allowed while setup is due, so it can't be used to change a password without knowing the current one.
    if not user.needs_setup:
        raise HTTPException(status.HTTP_409_CONFLICT, "Your account is already set up")
    if verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a new password, not the one you were given")
    user.full_name = body.full_name
    user.password_hash = hash_password(body.password)
    user.must_change_password = False
    user.reset_requested_at = None
    # Sign out every other session that used the first password, then keep this one signed in.
    revoke_sessions(user, db)
    start_session(request, user)
    return UserOut.model_validate(user)


FORGOT_REPLY = {
    "message": "If an account exists for that email, an administrator has been asked to reset its password. "
               "They will give you a temporary password."
}


@router.post("/forgot-password")
def forgot_password(body: ForgotPasswordIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """Ask an administrator to reset your password. The reply is the same whether or not the account
    exists, so this can't be used to find out who has one."""
    if wait := RESET_REQUESTS_PER_IP.hit(client_ip(request)):
        raise too_many(wait, "password reset requests")
    user = db.scalar(select(User).where(User.email == body.email))
    if user is not None and user.status == UserStatus.approved and user.reset_requested_at is None:
        user.reset_requested_at = func.now()
        db.commit()
    return FORGOT_REPLY


@router.post("/password")
def change_password(
    body: PasswordChangeIn, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)
) -> dict:
    """Change your own password. Your other sessions are signed out; this one stays signed in."""
    # Wrong current passwords count as failed sign-ins, so a stolen session can't be used to guess it.
    ip = client_ip(request)
    if wait := max(LOGIN_FAILURES_PER_EMAIL.retry_after(user.email), LOGIN_FAILURES_PER_IP.retry_after(ip)):
        raise too_many(wait, "failed password attempts")
    if not verify_password(body.current_password, user.password_hash):
        LOGIN_FAILURES_PER_EMAIL.record(user.email)
        LOGIN_FAILURES_PER_IP.record(ip)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The new password must be different from the current one")
    user.password_hash = hash_password(body.new_password)
    revoke_sessions(user, db)
    start_session(request, user)
    return {"message": "Password changed. You've been signed out everywhere else."}


@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)) -> dict:
    """Sign out everywhere: every session cookie issued to this account stops working."""
    user = session_account(request, db)
    if user is not None:
        revoke_sessions(user, db)
    request.session.clear()
    return {"message": "Logged out"}


@router.get("/me")
def me(user: User = Depends(signed_in_user)) -> UserOut:
    return UserOut.model_validate(user)
