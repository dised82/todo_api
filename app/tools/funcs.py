import logging

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from psycopg.errors import UniqueViolation

from ..data.models import do_list, element, user
from .conn_inst import conn
from .errors import AlreadyExists, InvalidData, NotFound, Unauthorized

ALLOWED_ELEMENT_FIELDS = {"name", "content", "state"}

ph = PasswordHasher()
log = logging.getLogger(__name__)


def verify(stored_hash, password) -> bool:
    try:
        return ph.verify(stored_hash, password)
    except VerifyMismatchError:
        log.warning("password verification failed: incorrect password")
        return False
    except InvalidHashError:
        log.warning("invalid password hash")
        return False
    except VerificationError:
        log.warning("password verification Error")
        return False


# here lies every functions we need


def authenticate(username: str, password: str) -> user:
    if not isinstance(username, str) or not isinstance(password, str):
        raise InvalidData("username and password must be strings")
    x = conn.get_x("users", username=username)
    if x and verify(x["password_hash"], password):
        return user.dict_put(x)
    raise Unauthorized("Wrong username or password.")


def validate_credentials(username: str, password: str) -> None:
    if not isinstance(username, str) or not isinstance(password, str):
        raise InvalidData("username and password must be strings")
    if not username.strip():
        raise InvalidData("username is required")
    if len(username) > 25:
        raise InvalidData("username must be at most 25 characters")
    if len(password) < 8:
        raise InvalidData("password must be at least 8 characters")


def validate_name(name: str) -> None:
    if not isinstance(name, str):
        raise InvalidData("name must be a string")
    if not name.strip():
        raise InvalidData("name is required")
    if len(name) > 255:
        raise InvalidData("name must be at most 255 characters")


# managing the lists as entities


def post_user(username: str, password: str) -> user:
    try:
        data = conn.post(
            "users", ["username", "password_hash"], [username, ph.hash(password)]
        )
    except UniqueViolation:
        raise AlreadyExists("username already taken") from None
    return user.dict_put(data)


def post_list(user_id, name: str) -> do_list:
    validate_name(name)
    data = conn.post("list", ["user_id", "name"], [user_id, name])

    return do_list.dict_put(data)


def post_element(user_id, list_id, name, content="") -> element:
    validate_name(name)
    if not isinstance(content, str):
        raise InvalidData("content must be a string")
    if not conn.get_x("list", id=list_id, user_id=user_id):
        raise NotFound("list not found")
    if content == "":
        content = name

    data = conn.post(
        "element",
        ["user_id", "list_id", "name", "content"],
        [user_id, list_id, name, content],
    )
    return element.dict_put(data)


def get_user(user_id: int) -> user | None:
    data = conn.get_x("users", id=user_id)
    return user.dict_put(data) if data is not None else None


def get_lists(user_id) -> list[do_list]:
    data = conn.get_all("list", user_id=user_id)
    return [do_list.dict_put(x) for x in data]


def get_list(user_id, list_id) -> dict:
    row = conn.get_x("list", id=list_id, user_id=user_id)
    if row is None:
        raise NotFound("list not found")
    data = conn.get_all("element", list_id=list_id, user_id=user_id)
    row["elements"] = [element.dict_put(i) for i in data]
    return row


def get_element(user_id, list_id, element_id) -> element:
    data = conn.get_x("element", id=element_id, list_id=list_id, user_id=user_id)
    if data is None:
        raise NotFound("element not found")

    return element.dict_put(data)


def patch_list(user_id, list_id, name) -> do_list:
    validate_name(name)
    data = conn.patch("list", {"name": name}, id=list_id, user_id=user_id)
    if data is None:
        raise NotFound("list not found")
    return do_list.dict_put(data)


def patch_element(user_id, list_id, element_id, changes: dict) -> element:
    changes = {k: v for k, v in changes.items() if k in ALLOWED_ELEMENT_FIELDS}

    if not changes:
        raise InvalidData("nothing to update")

    if "name" in changes:
        validate_name(changes["name"])

    if "content" in changes and not isinstance(changes["content"], str):
        raise InvalidData("content must be a string")

    if "state" in changes and not isinstance(changes["state"], bool):
        raise InvalidData("state must be a boolean")

    data = conn.patch(
        "element", changes, user_id=user_id, list_id=list_id, id=element_id
    )
    if data is None:
        raise NotFound("element not found")
    return element.dict_put(data)


def delete_list(user_id, list_id):
    data = conn.delete("list", user_id=user_id, id=list_id)
    if data is None:
        raise NotFound("list not found")
    return do_list.dict_put(data)


def delete_element(user_id, list_id, element_id):
    data = conn.delete("element", user_id=user_id, list_id=list_id, id=element_id)
    if data is None:
        raise NotFound("element not found")
    return element.dict_put(data)
