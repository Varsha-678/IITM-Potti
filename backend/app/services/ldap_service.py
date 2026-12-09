"""IIT Madras LDAP authentication service using ldap3."""

import logging
import ssl
from dataclasses import dataclass
from typing import Optional

from ldap3 import ALL, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import (
    LDAPBindError,
    LDAPCommunicationError,
    LDAPException,
    LDAPInvalidCredentialsResult,
    LDAPSocketOpenError,
)
from ldap3.utils.conv import escape_filter_chars

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LdapConfigError(Exception):
    """Raised when LDAP environment configuration is incomplete."""


class LdapUnavailableError(Exception):
    """Raised when the IITM LDAP server cannot be reached or times out."""


class LdapAuthError(Exception):
    """Raised when user credentials fail LDAP verification."""


@dataclass
class LdapUserInfo:
    username: str
    name: Optional[str] = None
    email: Optional[str] = None
    designation: Optional[str] = None


def _extract_attr(entry, *names: str) -> Optional[str]:
    for attr in names:
        if attr in entry and entry[attr].value:
            val = entry[attr].value
            if isinstance(val, list):
                return str(val[0]).strip() if val else None
            return str(val).strip()
    return None


def authenticate_iitm_ldap(username: str, password: str) -> LdapUserInfo:
    """
    Authenticate an IIT Madras user against the institutional LDAP server:
    1. Bind with the Computer Centre service account (LDAP_BIND_DN / LDAP_BIND_PASSWORD).
    2. Search approved LDAP_SEARCH_BASES for (uid=<escaped_username>).
    3. Verify the user's own password by binding with the discovered DN.
    """
    settings = get_settings()
    clean_user = username.strip()
    if not clean_user or not password:
        raise LdapAuthError("Username and password are required.")

    if not settings.LDAP_URL or not settings.LDAP_BIND_DN or not settings.LDAP_BIND_PASSWORD:
        raise LdapConfigError(
            "LDAP authentication is not configured yet. Set LDAP_URL, LDAP_BIND_DN, "
            "LDAP_BIND_PASSWORD, and LDAP_SEARCH_BASES in backend/.env."
        )

    search_bases = [b for b in settings.ldap_search_bases_list if b]
    if not search_bases:
        raise LdapConfigError(
            "LDAP_SEARCH_BASES is not configured yet. Wait for Computer Centre approval."
        )

    attr_name = settings.LDAP_USER_ATTR.strip()
    if not attr_name:
        raise LdapConfigError(
            "LDAP_USER_ATTR is not configured yet. Wait for Computer Centre confirmation."
        )

    if settings.LDAP_USE_STARTTLS is None or settings.LDAP_USE_SSL is None:
        raise LdapConfigError(
            "LDAP TLS policy (LDAP_USE_STARTTLS / LDAP_USE_SSL) is not configured yet."
        )

    tls_config = None
    if settings.LDAP_USE_STARTTLS or settings.LDAP_USE_SSL:
        tls_config = Tls(
            validate=ssl.CERT_REQUIRED if settings.LDAP_VALIDATE_CERT else ssl.CERT_NONE,
            ca_certs_file=settings.LDAP_CA_CERT_FILE or None,
        )

    server = Server(
        settings.LDAP_URL,
        use_ssl=bool(settings.LDAP_USE_SSL),
        tls=tls_config,
        get_info=ALL,
        connect_timeout=settings.LDAP_TIMEOUT_SECONDS,
    )

    user_dn: Optional[str] = None
    user_info = LdapUserInfo(username=clean_user)

    try:
        with Connection(
            server,
            user=settings.LDAP_BIND_DN,
            password=settings.LDAP_BIND_PASSWORD,
            auto_bind=False,
            raise_exceptions=True,
            receive_timeout=settings.LDAP_TIMEOUT_SECONDS,
        ) as service_conn:
            if settings.LDAP_USE_STARTTLS and not settings.LDAP_USE_SSL:
                service_conn.open()
                service_conn.start_tls()
            service_conn.bind()

            escaped_uid = escape_filter_chars(clean_user)
            search_filter = f"({attr_name}={escaped_uid})"
            attributes = ["cn", "displayName", "mail", "title", "ou"]

            for base_dn in search_bases:
                found = service_conn.search(
                    search_base=base_dn,
                    search_filter=search_filter,
                    search_scope=SUBTREE,
                    attributes=attributes,
                    size_limit=2,
                )
                if found and service_conn.entries:
                    entry = service_conn.entries[0]
                    user_dn = entry.entry_dn
                    user_info.name = _extract_attr(entry, "displayName", "cn")
                    user_info.email = _extract_attr(entry, "mail")
                    user_info.designation = _extract_attr(entry, "title", "ou")
                    break
    except (LDAPSocketOpenError, LDAPCommunicationError, TimeoutError) as exc:
        logger.warning("LDAP server connection failed: %s", exc.__class__.__name__)
        raise LdapUnavailableError(
            "Unable to reach the IIT Madras LDAP server. Verify campus/VPN connectivity or contact the Computer Centre."
        ) from exc
    except LDAPInvalidCredentialsResult as exc:
        logger.error("LDAP service account bind failed.")
        raise LdapConfigError(
            "LDAP service account credentials failed. Contact the Computer Centre administrator."
        ) from exc
    except LDAPException as exc:
        logger.warning("LDAP directory lookup error: %s", exc.__class__.__name__)
        raise LdapUnavailableError(
            "LDAP directory lookup failed. Please try again or contact the Computer Centre."
        ) from exc

    if not user_dn:
        raise LdapAuthError("Invalid LDAP username or password.")

    # Verify the user's own LDAP credentials (never allow anonymous bind)
    try:
        with Connection(
            server,
            user=user_dn,
            password=password,
            auto_bind=False,
            raise_exceptions=True,
            receive_timeout=settings.LDAP_TIMEOUT_SECONDS,
        ) as user_conn:
            if settings.LDAP_USE_STARTTLS and not settings.LDAP_USE_SSL:
                user_conn.open()
                user_conn.start_tls()
            user_conn.bind()
    except (LDAPInvalidCredentialsResult, LDAPBindError) as exc:
        raise LdapAuthError("Invalid LDAP username or password.") from exc
    except (LDAPSocketOpenError, LDAPCommunicationError, TimeoutError) as exc:
        raise LdapUnavailableError(
            "Unable to reach the IIT Madras LDAP server during credential verification."
        ) from exc
    except LDAPException as exc:
        raise LdapAuthError("LDAP authentication failed.") from exc

    return user_info
