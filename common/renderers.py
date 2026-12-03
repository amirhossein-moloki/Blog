import threading
import time
from django.conf import settings
from rest_framework.renderers import JSONRenderer


class StandardResponseRenderer(JSONRenderer):
    """
    EN:
    A custom JSON renderer that ensures all API responses follow a standardized format.
    The format includes 'data', 'pagination', and 'messagesList'.

    FA:
    یک نمایش‌دهنده (Renderer) JSON سفارشی که اطمینان حاصل می‌کند تمامی پاسخ‌های API از یک قالب استاندارد پیروی می‌کنند.
    این قالب شامل 'data'، 'pagination' و 'messagesList' است.
    """

    _bytes_lock = threading.Lock()
    _bytes_cache = {}
    _bytes_max = 256
    _bytes_ttl_sec = 1.0

    def render(self, data, accepted_media_type=None, renderer_context=None):
        """
        EN: Renders the response data into a standardized JSON structure.
        FA: داده‌های پاسخ را در یک ساختار JSON استاندارد نمایش می‌دهد.
        """
        response = renderer_context.get("response") if renderer_context else None
        cache_key = getattr(response, "_cache_key_hint", None) if response is not None else None
        use_cache = bool(
            cache_key
            and not getattr(settings, "IS_TESTING", False)
            and getattr(response, "status_code", 200) == 200
        )

        if use_cache:
            now = time.monotonic()
            data_id = id(data)
            with self._bytes_lock:
                entry = self._bytes_cache.get(cache_key)
                if entry is not None and entry[0] == data_id and now < entry[2]:
                    return entry[1]

        # EN: Check if the response is already in the standardized structure
        # FA: بررسی اینکه آیا پاسخ در حال حاضر در ساختار استاندارد هست یا خیر
        # EN: We now only require 'data' and 'messagesList' to consider it standardized.
        # FA: اکنون فقط به 'data' و 'messagesList' نیاز داریم تا آن را استاندارد در نظر بگیریم.
        if isinstance(data, dict) and "data" in data and "messagesList" in data:
            rendered = super().render(data, accepted_media_type, renderer_context)
        else:
            standardized_data = {
                "data": data,
                "messagesList": [],
            }
            if isinstance(data, dict) and "pagination" in data:
                standardized_data["pagination"] = data.get("pagination")
                if "data" in data:
                    standardized_data["data"] = data.get("data")
                if "messagesList" in data:
                    standardized_data["messagesList"] = data.get("messagesList")
            rendered = super().render(standardized_data, accepted_media_type, renderer_context)

        if use_cache:
            with self._bytes_lock:
                if len(self._bytes_cache) >= self._bytes_max:
                    self._bytes_cache.pop(next(iter(self._bytes_cache)), None)
                self._bytes_cache[cache_key] = (id(data), rendered, time.monotonic() + self._bytes_ttl_sec)

        return rendered
