"""Startup bootstrap helpers (non-destructive admin seeding from environment variables)."""

import logging
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models import AdminAccount

logger = logging.getLogger(__name__)


def ensure_bootstrap_admin(db: Session) -> None:
    """Create initial admin account from .env only if no admin accounts exist yet."""
    settings = get_settings()
    if not settings.ADMIN_BOOTSTRAP_USERNAME or not settings.ADMIN_BOOTSTRAP_PASSWORD:
        return

    existing_any = db.execute(select(AdminAccount.id).limit(1)).first()
    if existing_any is not None:
        return

    admin = AdminAccount(
        username=settings.ADMIN_BOOTSTRAP_USERNAME.strip(),
        password_hash=hash_password(settings.ADMIN_BOOTSTRAP_PASSWORD),
        full_name=settings.ADMIN_BOOTSTRAP_FULL_NAME.strip() or "Computer Centre Admin",
        is_active=True,
    )
    db.add(admin)
    db.commit()
    logger.info("Initialized bootstrap admin account '%s'.", admin.username)
