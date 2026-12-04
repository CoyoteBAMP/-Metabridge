"""Utilidades de seguridad: firma de webhooks de Meta y límite de peticiones de la API."""
import hashlib
import hmac
import threading
import time
from collections import defaultdict, deque


def verify_meta_signature(raw_body: bytes, signature_header: str | None, app_secret: str) -> bool:
    """Valida el header X-Hub-Signature-256 que Meta manda en cada webhook.

    Meta firma el body crudo con HMAC-SHA256 usando el App Secret y manda
    "sha256=<hex>". Hay que comparar contra el body exacto, antes de parsear JSON.
    """
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    received = signature_header[len("sha256="):]
    return hmac.compare_digest(expected, received)


class RateLimiter:
    """Ventana deslizante en memoria: máximo `limit` peticiones por `window` segundos por clave.

    Vive en la memoria del proceso, así que si se levantan varios workers cada uno
    lleva su propia cuenta. Para un solo servidor es suficiente.
    """

    def __init__(self, limit: int, window: float = 60.0):
        self.limit = limit
        self.window = window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque:
        hits = self._hits[key]
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        return hits

    def _retry_after(self, hits: deque, now: float) -> int:
        return int(hits[0] + self.window - now) + 1

    def hit(self, key: str, now: float | None = None) -> tuple[bool, int]:
        """Registra una petición. Devuelve (permitida, segundos_para_reintentar)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._prune(key, now)
            if len(hits) >= self.limit:
                return False, self._retry_after(hits, now)
            hits.append(now)
            return True, 0

    def check(self, key: str, now: float | None = None) -> tuple[bool, int]:
        """Como hit() pero sin registrar nada: solo dice si la clave está bloqueada."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._prune(key, now)
            if len(hits) >= self.limit:
                return False, self._retry_after(hits, now)
            return True, 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


class DbRateLimiter:
    """Mismo uso que RateLimiter, pero los contadores viven en la base de datos
    (tabla rate_limit_hits), así todos los procesos/workers comparten la cuenta.

    Usa ventanas fijas: como máximo `limit` peticiones por bloque de `window` segundos.
    """

    def __init__(self, limit: int, window: float = 60.0, session_factory=None):
        self.limit = limit
        self.window = int(window)
        self._session_factory = session_factory

    def _sf(self):
        if self._session_factory is None:
            from app.database import SessionLocal
            self._session_factory = SessionLocal
        return self._session_factory

    @staticmethod
    def _key(key: str) -> str:
        import hashlib
        return key if len(key) <= 180 else "h:" + hashlib.sha256(key.encode()).hexdigest()

    def _window_start(self, now: float) -> int:
        return int(now // self.window) * self.window

    def _count(self, db, key: str, ws: int) -> int:
        from app.models.shared_state import RateLimitHit
        row = db.query(RateLimitHit.count).filter(RateLimitHit.key == key, RateLimitHit.window_start == ws).first()
        return row[0] if row else 0

    def hit(self, key: str, now: float | None = None) -> tuple[bool, int]:
        from sqlalchemy.exc import IntegrityError
        from app.models.shared_state import RateLimitHit
        now = time.time() if now is None else now
        ws, key = self._window_start(now), self._key(key)
        retry_after = int(ws + self.window - now) + 1
        db = self._sf()()
        try:
            if self._count(db, key, ws) >= self.limit:
                return False, retry_after
            updated = db.query(RateLimitHit).filter(RateLimitHit.key == key, RateLimitHit.window_start == ws) \
                        .update({RateLimitHit.count: RateLimitHit.count + 1}, synchronize_session=False)
            if not updated:
                db.add(RateLimitHit(key=key, window_start=ws, count=1))
                try:
                    db.commit()
                except IntegrityError:  # otro proceso la creó al mismo tiempo
                    db.rollback()
                    db.query(RateLimitHit).filter(RateLimitHit.key == key, RateLimitHit.window_start == ws) \
                      .update({RateLimitHit.count: RateLimitHit.count + 1}, synchronize_session=False)
            db.commit()
            if ws % (self.window * 50) == 0:  # de vez en cuando se borran ventanas viejas
                db.query(RateLimitHit).filter(RateLimitHit.window_start < ws - self.window).delete(synchronize_session=False)
                db.commit()
            return True, 0
        finally:
            db.close()

    def check(self, key: str, now: float | None = None) -> tuple[bool, int]:
        now = time.time() if now is None else now
        ws, key = self._window_start(now), self._key(key)
        db = self._sf()()
        try:
            if self._count(db, key, ws) >= self.limit:
                return False, int(ws + self.window - now) + 1
            return True, 0
        finally:
            db.close()

    def reset(self, key: str) -> None:
        from app.models.shared_state import RateLimitHit
        db = self._sf()()
        try:
            db.query(RateLimitHit).filter(RateLimitHit.key == self._key(key)).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()


def make_limiter(limit: int, window: float):
    """Límite en memoria (un solo proceso) o en la base (varios workers), según RATE_LIMIT_BACKEND."""
    from app.config import RATE_LIMIT_BACKEND
    if RATE_LIMIT_BACKEND == "database":
        return DbRateLimiter(limit, window)
    return RateLimiter(limit, window)
