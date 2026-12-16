from django.core.cache import cache


class PreferredLanguageCacheAccessor:
    CACHE_TIMEOUT = 60 * 60 * 24

    @staticmethod
    def get_cache_key(user_id: int) -> str:
        return f"user_language:{user_id}"

    @classmethod
    def get(cls, user_id: int) -> str | None:
        return cache.get(cls.get_cache_key(user_id))

    @classmethod
    def set(cls, user_id: int, language: str) -> None:
        cache.set(
            cls.get_cache_key(user_id),
            language,
            timeout=cls.CACHE_TIMEOUT,
        )

    @classmethod
    def delete(cls, user_id: int) -> None:
        cache.delete(cls.get_cache_key(user_id))


class PasswordResetOTPCacheAccessor:
    CACHE_TIMEOUT = 60 * 5
    MAX_ATTEMPTS = 5

    @staticmethod
    def get_cache_key(user_id: int) -> str:
        return f"password_reset_otp:{user_id}"

    @classmethod
    def set(cls, user_id: int, code: str) -> None:
        cache.set(
            cls.get_cache_key(user_id), code, timeout=cls.CACHE_TIMEOUT
        )
        cache.delete(f"{cls.get_cache_key(user_id)}:attempts")

    @classmethod
    def check(cls, user_id: int, code: str) -> bool:
        key = cls.get_cache_key(user_id)
        attempts_key = f"{key}:attempts"
        cache.add(attempts_key, 0, timeout=cls.CACHE_TIMEOUT)
        if cache.incr(attempts_key) > cls.MAX_ATTEMPTS:
            cache.delete(key)
            return False
        return cache.get(key) == code

    @classmethod
    def delete(cls, user_id: int) -> None:
        key = cls.get_cache_key(user_id)
        cache.delete_many([key, f"{key}:attempts"])
