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