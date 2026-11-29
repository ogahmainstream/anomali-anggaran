from collections import defaultdict
import math
import re
import threading
import time
from typing import Optional

from fastapi import HTTPException, Request, status


def get_client_ip(request: Request) -> str:
    """Mengambil alamat IP asli klien dengan dukungan reverse proxy Hugging Face Spaces."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # Ambil IP pertama sebelum koma jika melewati rangkaian proxy
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip

    if request.client and request.client.host:
        return request.client.host

    return "127.0.0.1"


class InMemoryRateLimiter:
    """Rate limiter berbasis memori (in-memory) ringan dan thread-safe."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: dict[str, list[float]] = defaultdict(list)

    def check(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
        error_message: str,
    ) -> None:
        now = time.time()
        cutoff = now - window_seconds

        with self._lock:
            timestamps = [ts for ts in self._requests[key] if ts > cutoff]
            if len(timestamps) >= max_requests:
                earliest = timestamps[0]
                retry_after = max(1, int(math.ceil(earliest + window_seconds - now)))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=error_message,
                    headers={"Retry-After": str(retry_after)},
                )
            timestamps.append(now)
            self._requests[key] = timestamps

    def reset(self) -> None:
        with self._lock:
            self._requests.clear()


limiter = InMemoryRateLimiter()


def sanitize_input_text(val: Optional[str], max_len: int = 1000) -> Optional[str]:
    """Membersihkan karakter kontrol berbahaya dari input teks pengguna."""
    if val is None:
        return None
    # Hapus karakter kontrol ASCII non-printable (kecuali newline dan tab)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", val)
    return cleaned.strip()[:max_len]
