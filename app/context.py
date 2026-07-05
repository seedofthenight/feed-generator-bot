from contextvars import ContextVar

_current_user_id: ContextVar[int | None] = ContextVar('current_user_id', default=None)


def set_current_user_id(user_id: int | None):
    return _current_user_id.set(int(user_id) if user_id is not None else None)


def reset_current_user_id(token) -> None:
    _current_user_id.reset(token)


def get_current_user_id() -> int | None:
    return _current_user_id.get()


_current_store_id: ContextVar[int | None] = ContextVar('current_store_id', default=None)

def set_current_store_id(store_id: int | None):
    return _current_store_id.set(int(store_id) if store_id is not None else None)

def reset_current_store_id(token) -> None:
    _current_store_id.reset(token)

def get_current_store_id() -> int | None:
    return _current_store_id.get()
