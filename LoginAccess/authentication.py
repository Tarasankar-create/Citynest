from datetime import datetime, timedelta, timezone as datetime_timezone

from django.conf import settings
from django.utils import timezone
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken


def _exp_datetime(token_obj, fallback_delta: timedelta):
    exp = token_obj.get("exp")
    if isinstance(exp, (int, float)):
        return datetime.fromtimestamp(exp, tz=datetime_timezone.utc)
    return timezone.now() + fallback_delta


def resolve_user_from_token_obj(token_obj):
    """Resolve an active Admin user from a decoded JWT token payload."""
    from LoginAccess.models import Admin

    uid = token_obj.get("user_id")
    if uid is None:
        return None
    user = Admin.objects.filter(user_id=uid).first()
    if user is None and str(uid).isdigit():
        user = Admin.objects.filter(pk=int(uid)).first()
    return user


def extract_bearer_token(request) -> str:
    """Return raw Bearer token string from Authorization header, or empty string."""
    auth_header = (request.headers.get("Authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def is_token_revoked(token_obj) -> bool:
    """Return True if the token's JTI or parent session_id has been blacklisted."""
    jtis_to_check = []
    jti = token_obj.get("jti")
    if jti:
        if token_obj.get("token_type") == "access":
            jtis_to_check.append(f"acc:{jti}")
        jtis_to_check.append(str(jti))

    session_id = token_obj.get("session_id")
    if session_id:
        jtis_to_check.append(f"sid:{session_id}")

    if not jtis_to_check:
        return False

    return BlacklistedToken.objects.filter(token__jti__in=jtis_to_check).exists()


def is_session_revoked(session_id: str) -> bool:
    """Return True if the given session_id has been blacklisted."""
    if not session_id:
        return False
    return BlacklistedToken.objects.filter(token__jti=f"sid:{session_id}").exists()


def blacklist_jti(jti: str, user=None, raw_token: str = "", expires_at=None):
    """Persistently blacklist a synthetic or token JTI via simplejwt's blacklist tables."""
    if not jti:
        return
    if expires_at is None:
        expires_at = timezone.now() + settings.SIMPLE_JWT.get("REFRESH_TOKEN_LIFETIME", timedelta(days=30))
    outstanding, _ = OutstandingToken.objects.get_or_create(
        jti=jti,
        defaults={
            "user": user,
            "token": raw_token or "",
            "expires_at": expires_at,
        },
    )
    BlacklistedToken.objects.get_or_create(token=outstanding)


def revoke_logout_tokens(request, refresh_token: str = None):
    """
    Revoke the caller's refresh token, access token, and shared session_id.
    Returns (resolved_authenticated_user_or_None, session_revoked_bool).
    """
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        user = None

    revoked = False
    session_ids = set()

    if refresh_token:
        try:
            refresh_obj = RefreshToken(refresh_token)
            if user is None:
                user = resolve_user_from_token_obj(refresh_obj)
            sid = refresh_obj.get("session_id")
            if sid:
                session_ids.add(str(sid))
            refresh_obj.blacklist()
            revoked = True
        except TokenError:
            outstanding = OutstandingToken.objects.filter(token=refresh_token).first()
            if outstanding is not None:
                if user is None and outstanding.user is not None:
                    user = outstanding.user
                BlacklistedToken.objects.get_or_create(token=outstanding)
                revoked = True

    raw_access = extract_bearer_token(request)
    if raw_access:
        try:
            access_obj = AccessToken(raw_access)
            if user is None:
                user = resolve_user_from_token_obj(access_obj)
            sid = access_obj.get("session_id")
            if sid:
                session_ids.add(str(sid))
            access_jti = access_obj.get("jti")
            if access_jti:
                blacklist_jti(
                    f"acc:{access_jti}",
                    user=user,
                    expires_at=_exp_datetime(
                        access_obj,
                        settings.SIMPLE_JWT.get("ACCESS_TOKEN_LIFETIME", timedelta(days=1)),
                    ),
                )
                revoked = True
        except TokenError:
            pass

    for sid in session_ids:
        blacklist_jti(
            f"sid:{sid}",
            user=user,
            expires_at=timezone.now() + settings.SIMPLE_JWT.get("REFRESH_TOKEN_LIFETIME", timedelta(days=30)),
        )
        revoked = True

    return user, revoked


def revoke_all_user_tokens(user):
    """Blacklist all outstanding tokens for a user (used on account deletion/deactivation)."""
    if not user or not getattr(user, "is_authenticated", False):
        return
    for outstanding in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding)


def resolve_user_from_access_token(token_str: str):
    """Decode an access token, reject revoked/logged-out tokens, and return active user."""
    if not token_str:
        return None
    try:
        token_obj = AccessToken(token_str)
    except TokenError:
        return None
    if is_token_revoked(token_obj):
        return None
    user = resolve_user_from_token_obj(token_obj)
    if not user or not getattr(user, "is_active", False):
        return None
    return user


class CityNestJWTAuthentication(JWTAuthentication):
    """JWT authentication that rejects access tokens whose JTI or session_id was revoked on logout."""

    def get_validated_token(self, raw_token):
        token = super().get_validated_token(raw_token)
        if is_token_revoked(token):
            raise InvalidToken("Token has been revoked.")
        return token
