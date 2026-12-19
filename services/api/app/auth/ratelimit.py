"""Fixed-window rate limits for the auth endpoints, counted in Redis.

If Redis is not reachable the limiter lets the request through (the service stays usable) and logs one
`rate_limit_unavailable` event without any personal data. Keys hold a hash of the email, never the email itself.
"""

import hashlib
import logging
import uuid

from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.common.errors import ApiError
from app.core.config import get_settings

log = logging.getLogger("humantwin.auth")


def _client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _email_key(email: str) -> str:
    return hashlib.sha256(email.strip().casefold().encode()).hexdigest()[:32]


async def _hit(key: str, window_s: int) -> int | None:
    client: Redis = Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    try:
        async with client.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, window_s, nx=True)
            count, _ = await pipe.execute()
        return int(count)
    except (RedisError, OSError):
        log.warning("rate limiter unavailable", extra={"event": "rate_limit_unavailable"})
        return None
    finally:
        await client.aclose()


async def _get(key: str) -> int:
    client: Redis = Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    try:
        value = await client.get(key)
        return int(value) if value is not None else 0
    except (RedisError, OSError):
        return 0
    finally:
        await client.aclose()


async def _clear(key: str) -> None:
    client: Redis = Redis.from_url(get_settings().redis_url, socket_connect_timeout=1, socket_timeout=1)
    try:
        await client.delete(key)
    except (RedisError, OSError):
        pass
    finally:
        await client.aclose()


def _too_many() -> ApiError:
    return ApiError(429, "rate_limited", "Too many attempts. Wait a minute and try again.")


async def limit_auth_requests(request: Request) -> None:
    """Dependency: at most N requests per minute per client address and endpoint."""
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    count = await _hit(f"rl:auth:{path}:{_client_address(request)}", 60)
    if count is not None and count > get_settings().auth_rate_limit_per_minute:
        raise _too_many()


async def limit_quick_add(user_id: uuid.UUID) -> None:
    """At most 20 sentences per minute per user: each one may use the free quota of the language model."""
    count = await _hit(f"rl:quickadd:{user_id}", 60)
    if count is not None and count > 20:
        raise _too_many()


async def limit_share_codes(user_id: uuid.UUID) -> None:
    """At most 10 share codes per minute per user, so codes cannot be guessed one by one."""
    count = await _hit(f"rl:sharecode:{user_id}", 60)
    if count is not None and count > 10:
        raise _too_many()


async def check_login_failures(email: str) -> None:
    if await _get(f"rl:loginfail:{_email_key(email)}") >= get_settings().login_failures_per_email:
        raise ApiError(429, "rate_limited", "Too many failed sign-ins for this account. Wait 15 minutes.")


async def record_login_failure(email: str) -> None:
    await _hit(f"rl:loginfail:{_email_key(email)}", 15 * 60)


async def clear_login_failures(email: str) -> None:
    await _clear(f"rl:loginfail:{_email_key(email)}")
