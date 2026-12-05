"""Client wrapper for the Pronote integration."""

### Hotfix for python 3.13/3.14 https://github.com/bain3/pronotepy/pull/317#issuecomment-2523257656
import autoslot
import dis


def assignments_to_self(method) -> set:
    instance_var = next(iter(method.__code__.co_varnames), "self")
    instructions = list(dis.Bytecode(method))
    names = set()
    for i, inst in enumerate(instructions):
        if inst.opname == "STORE_ATTR" and i > 0:
            prev = instructions[i - 1]
            # Handle any LOAD_FAST variant (LOAD_FAST, LOAD_FAST_BORROW, etc.) or LOAD_DEREF
            is_load = "LOAD_FAST" in prev.opname or prev.opname == "LOAD_DEREF"
            if not is_load:
                continue
            if isinstance(prev.argval, tuple):
                # Combined instruction (e.g. LOAD_FAST_LOAD_FAST), self is in the tuple
                if instance_var in prev.argval:
                    names.add(inst.argval)
            elif prev.argval == instance_var:
                names.add(inst.argval)
    return names


autoslot.assignments_to_self = assignments_to_self
### End Hotfix

import pronotepy

### Hotfix for pronotepy 2.15.6 login on migrated PRONOTE instances
### https://github.com/delphiki/hass-pronote/issues/172
from . import pronotepy_hotfix  # noqa: F401
### End Hotfix

from .pronote_formatter import format_unread_message

import json
import logging
import re

_LOGGER = logging.getLogger(__name__)

# Errors meaning Pronote rejected auth and not just server failures :
# - wrong password
# - expired token
# - invalid PIN
class AuthenticationFailed(Exception):
    """Pronote did not log us in (wrong password or revoked token)."""


AUTH_ERRORS = (
    pronotepy.exceptions.CryptoError,
    pronotepy.exceptions.MFAError,
    AuthenticationFailed,
)

# Erreur.G codes, from the TypeHttpErreurRequete enum of the PRONOTE.net server
PRONOTE_ERRORS = {
    1: "site_unavailable",
    2: "maintenance",
    3: "access_denied",
    4: "proxy_refused",
    5: "ip_blocked",
    6: "invalid_auth",
    7: "invalid_auth",
    **dict.fromkeys(range(8, 18), "session_expired"),
    **dict.fromkeys(range(18, 22), "pronote_error"),
    22: "space_not_published",
    23: "account_locked",
}


def pronote_error(err) -> str | None:
    if isinstance(err, pronotepy.exceptions.ExpiredObject):
        # pronotepy raises it for G=22 without setting the code
        return PRONOTE_ERRORS[22]
    if not isinstance(err, pronotepy.exceptions.PronoteAPIError):
        return None
    return PRONOTE_ERRORS.get(err.pronote_error_code)


class PronoteParentClient(pronotepy.ParentClient):
    # pronotepy raises KeyError('dataSec') instead of logged_in=False
    def __init__(self, *args, **kwargs):
        try:
            super().__init__(*args, **kwargs)
        except KeyError:
            if not getattr(self, "logged_in", True):
                raise AuthenticationFailed("parent login rejected") from None
            raise


def get_pronote_server_version(client) -> str:
    """Return the PRONOTE version of the instance, e.g. "2026.2.5.7".

    Read from the ``Server`` header of the last response received, which every
    PRONOTE response carries. Unlike ``versionPN``, it is available even when
    the login itself failed, which is when it is the most useful. Returns
    "unknown" when the header is missing (a reverse proxy may strip it).
    """
    try:
        server = client.communication.last_response.headers.get("Server", "")
    except AttributeError:
        return "unknown"

    match = re.search(r"PRONOTE\s+([\d.]+)", server)
    return match.group(1) if match else "unknown"


def get_pronote_client(data) -> pronotepy.Client | pronotepy.ParentClient | None:
    _LOGGER.debug(f"Coordinator uses connection: {data['connection_type']}")

    if data["connection_type"] == "qrcode":
        client = get_client_from_qr_code(data)
    else:
        client = get_client_from_username_password(data)

    if client is None:
        _LOGGER.warning("Client creation failed")
        return None

    _LOGGER.debug("Connected to PRONOTE %s", get_pronote_server_version(client))

    try:
        client.session_check()
    except Exception as e:
        _LOGGER.error("Session check failed: %s", e)

    return client


def get_client_from_username_password(
    data,
) -> pronotepy.Client | pronotepy.ParentClient | None:
    url = data["url"].split("?", 1)[0]
    url = re.sub(r"/[^/]+\.html$", "/", url)
    if not url.endswith("/"):
        url += "/"
    url = url + ("parent" if data["account_type"] == "parent" else "eleve") + ".html"

    ent = None
    if "ent" in data:
        ent = getattr(pronotepy.ent, data["ent"])

    if not ent:
        url += "?login=true"

    try:
        client = (
            PronoteParentClient
            if data["account_type"] == "parent"
            else pronotepy.Client
        )(
            pronote_url=url,
            username=data["username"],
            password=data["password"],
            account_pin=data.get("account_pin", None),
            device_name=data.get("device_name", None),
            client_identifier=data.get("client_identifier", None),
            ent=ent,
        )
        if not client.logged_in:
            raise AuthenticationFailed("username/password rejected")
        del ent
        del client.account_pin
        _LOGGER.info(client.info.name)
    except AUTH_ERRORS:
        raise
    except Exception as err:
        if pronote_error(err):
            raise
        _LOGGER.critical(err)
        return None

    return client


def get_client_from_qr_code(data) -> pronotepy.Client | pronotepy.ParentClient | None:

    if "qr_code_json" in data:  # first login from QR Code JSON

        # login with qrcode json
        qr_code_json = json.loads(data["qr_code_json"])
        qr_code_pin = data["qr_code_pin"]
        uuid = data["qr_code_uuid"]

        # get the initial client using qr_code
        client = (
            PronoteParentClient
            if data["account_type"] == "parent"
            else pronotepy.Client
        ).qrcode_login(
            qr_code=qr_code_json,
            pin=qr_code_pin,
            uuid=uuid,
            account_pin=data.get("account_pin", None),
            client_identifier=data.get("client_identifier", None),
            device_name=data.get("device_name", None),
        )

        qr_code_url = client.pronote_url
        qr_code_username = client.username
        qr_code_password = client.password
        qr_code_uuid = client.uuid
        qr_code_account_pin = client.account_pin
        qr_code_device_name = client.device_name
        qr_code_client_identifier = client.client_identifier
    else:
        qr_code_url = data["qr_code_url"]
        qr_code_username = data["qr_code_username"]
        qr_code_password = data["qr_code_password"]
        qr_code_uuid = data.get("uuid", data["qr_code_uuid"])
        qr_code_account_pin = data.get("account_pin", None)
        qr_code_device_name = data.get("device_name", None)
        qr_code_client_identifier = data.get("client_identifier", None)

    _LOGGER.info("Coordinator uses qr_code_username: %s", qr_code_username)

    client = (
        PronoteParentClient if data["account_type"] == "parent" else pronotepy.Client
    ).token_login(
        pronote_url=qr_code_url,
        username=qr_code_username,
        password=qr_code_password,
        uuid=qr_code_uuid,
        account_pin=qr_code_account_pin,
        device_name=qr_code_device_name,
        client_identifier=qr_code_client_identifier,
    )
    if not client.logged_in:
        raise AuthenticationFailed("QR/token login rejected")
    return client


def get_discussions(
    client, limit: int, previous_discussions=None, previous_messages=None
) -> tuple[list, list]:
    """Discussions, and the unread messages of those that have some.

    Reading the messages costs one request per discussion and does not mark them as read,
    so the ones of a discussion unchanged since the previous refresh are reused.
    """
    # trash and drafts are not conversations to follow
    discussions = [
        d for d in client.discussions() if not {"Trash", "Drafts"} & set(d.labels)
    ][:limit]
    known = {}
    if previous_discussions is not None and previous_messages is not None:
        known = {_discussion_state(d): [] for d in previous_discussions if d.unread}
        for message in previous_messages:
            for state, messages in known.items():
                if state[:2] == (message["subject"], message["creator"]):
                    messages.append(message)
    unread_messages = []
    for discussion in discussions:
        if not discussion.unread:
            continue
        state = _discussion_state(discussion)
        if state in known:
            unread_messages += known[state]
        else:
            unread_messages += [
                format_unread_message(discussion, message)
                for message in discussion.messages[-discussion.unread:]
            ]
    return discussions, unread_messages


def _discussion_state(discussion) -> tuple:
    # no stable id in pronotepy; a new message changes the unread or message count
    return (
        discussion.subject,
        discussion.creator,
        discussion.unread,
        len(getattr(discussion, "_possessions", None) or []),
    )


def get_day_start_at(lessons):
    day_start_at = None

    if lessons is not None:
        for lesson in lessons:
            if not lesson.canceled:
                day_start_at = lesson.start
                break

    return day_start_at
