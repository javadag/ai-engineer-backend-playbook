from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "clinic_workers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # Retry re-delivery if a worker dies mid-task; tasks must be idempotent.
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # Eager mode executes tasks inline in-process (no Redis needed).
    # Used for local dev and tests via CELERY_TASK_ALWAYS_EAGER=true.
    task_always_eager=settings.CELERY_TASK_ALWAYS_EAGER,
    task_eager_propagates=settings.CELERY_TASK_ALWAYS_EAGER,
)

# Ensure eager mode is applied even when settings change after import
# (e.g. tests flipping the flag at runtime).
def set_eager_mode(eager: bool) -> None:
    celery_app.conf.task_always_eager = eager
    celery_app.conf.task_eager_propagates = eager
