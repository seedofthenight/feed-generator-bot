from typing import Any, Awaitable, Callable, Dict

from aiogram import BaseMiddleware
from aiogram.types import Message, CallbackQuery, TelegramObject

from app.config import settings
from app.security import SlidingWindowLimiter, CooldownLimiter
from app.database import upsert_user_from_tg, log_activity
from app.context import set_current_user_id, reset_current_user_id


class UserActivityMiddleware(BaseMiddleware):
    """Записывает каждого, кто открыл бота, и основные действия.

    В лог не сохраняется полный текст сообщений. Храним только тип действия,
    callback_data или команду, чтобы понимать активность и не собирать лишнее.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        token = None
        try:
            if isinstance(event, Message) and event.from_user:
                token = set_current_user_id(event.from_user.id)
                await upsert_user_from_tg(event.from_user, event_type="message")
                text = event.text or event.caption or ""
                if text.startswith("/"):
                    action = "command"
                    details = text.split()[0][:80]
                elif event.document:
                    action = "send_document"
                    details = event.document.file_name or "document"
                else:
                    action = "message"
                    details = "text" if text else "other"
                await log_activity(event.from_user.id, action, details)

            elif isinstance(event, CallbackQuery) and event.from_user:
                token = set_current_user_id(event.from_user.id)
                await upsert_user_from_tg(event.from_user, event_type="callback")
                await log_activity(event.from_user.id, "button", event.data or "")
        except Exception:
            # a logging failure should never take down the bot itself
            pass

        try:
            return await handler(event, data)
        finally:
            if token is not None:
                reset_current_user_id(token)


class AdminOnlyMiddleware(BaseMiddleware):
    """Controls access.

    If ALLOW_PUBLIC_USERS=true, normal users can use the bot, but admin
    commands/callbacks remain protected. If false, only ADMIN_IDS can use it.
    """

    def __init__(self, admin_ids: set[int]) -> None:
        self.admin_ids = admin_ids
        self.admin_commands = {"/admin", "/admin_stats", "/grant", "/payments", "/payment", "/approve", "/reject", "/errors"}

    def _is_admin_action(self, event: TelegramObject) -> bool:
        if isinstance(event, Message):
            text = event.text or ""
            cmd = text.split()[0] if text.startswith("/") else ""
            return cmd in self.admin_commands
        if isinstance(event, CallbackQuery):
            data = event.data or ""
            return data.startswith("admin:") or data.startswith("payment:admin:")
        return False

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        user = None
        if isinstance(event, Message):
            user = event.from_user
        elif isinstance(event, CallbackQuery):
            user = event.from_user

        is_admin = bool(user and user.id in self.admin_ids)

        if user and not is_admin:
            if not settings.allow_public_users or self._is_admin_action(event):
                if isinstance(event, Message):
                    await event.answer("⛔ Нет доступа к этой админ-функции.")
                elif isinstance(event, CallbackQuery):
                    await event.answer("⛔ Нет доступа", show_alert=True)
                return None

        return await handler(event, data)


class AntiSpamMiddleware(BaseMiddleware):
    """Protects bot from button spam and message floods.

    This is not a replacement for server/firewall protection, but it prevents
    accidental or intentional rapid clicking from overloading imports/exports.
    """

    def __init__(self) -> None:
        self.message_limiter = SlidingWindowLimiter(settings.max_messages_per_minute, 60)
        self.callback_limiter = SlidingWindowLimiter(settings.max_callbacks_per_minute, 60)
        self.callback_cooldown = CooldownLimiter(settings.callback_cooldown_seconds)

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        if isinstance(event, Message):
            user = event.from_user
            if user:
                result = self.message_limiter.check(user.id)
                if not result.allowed:
                    await event.answer(
                        f"⏳ Слишком много сообщений. Подожди примерно {result.retry_after} сек."
                    )
                    return None

        elif isinstance(event, CallbackQuery):
            user = event.from_user
            if user:
                result = self.callback_limiter.check(user.id)
                if not result.allowed:
                    await event.answer(
                        f"⏳ Слишком много нажатий. Подожди {result.retry_after} сек.",
                        show_alert=False,
                    )
                    return None
                action = event.data or "callback"
                cool = self.callback_cooldown.check(user.id, action)
                if not cool.allowed:
                    await event.answer("⏳ Не так быстро", show_alert=False)
                    return None

        return await handler(event, data)
