from pathlib import Path
from uuid import uuid4

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, FSInputFile

from app.config import settings
from app.database import (
    bulk_update_prices,
    bulk_upsert_products,
    update_product_price_by_sku,
    log_activity,
    log_error,
    upsert_category,
    update_store,
    can_import_rows,
    create_job,
    count_active_user_jobs,
    count_jobs_before,
    get_current_store,
)
from app.keyboards import main_menu, tools_menu, price_tools_menu, price_scope_menu, backup_formats_menu, validation_platform_menu
from app.services.catalog_tools import (
    create_backup_xlsx,
    create_backup_csv,
    create_backup_feed,
    create_backup_db,
    create_backup_zip,
    export_products_xlsx,
    parse_xml_yml_feed,
    validate_catalog,
    validation_report_xlsx,
    validation_text,
)
from app.states import CatalogToolState
from app.utils.telegram import edit_or_send
from app.utils.text import h
from app.utils.files import safe_unlink, public_export_filename
from app.services.task_queue import enqueue_job

router = Router()

PRICE_MODE_LABELS = {
    "percent_up": "увеличить на %",
    "percent_down": "уменьшить на %",
    "add_sum": "прибавить сумму",
    "sub_sum": "вычесть сумму",
    "round": "округлить до",
}


@router.callback_query(F.data == "tools:menu")
async def tools_menu_cb(call: CallbackQuery):
    await edit_or_send(
        call,
        "🧪 <b>Проверка, цены и backup</b>\n\n"
        "Здесь можно проверить товары, изменить цены, экспортировать Excel, сделать backup или загрузить готовый XML/YML фид.",
        reply_markup=tools_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "tools:check_menu")
async def check_menu(call: CallbackQuery):
    await edit_or_send(
        call,
        "🧪 <b>Проверка товаров</b>\n\nВыбери, под какую площадку проверить каталог. У Kaspi, Google, Meta и YML разные требования.",
        reply_markup=validation_platform_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("tools:check:"))
@router.message(Command("check_catalog"))
async def check_catalog(event):
    user_id = event.from_user.id if event.from_user else 0
    platform = None
    if isinstance(event, CallbackQuery):
        platform = event.data.split(":")[-1]
        if platform == "current":
            platform = None
    report = await validate_catalog(platform_override=platform)
    path = await validation_report_xlsx(report)
    text = validation_text(report)
    try:
        if isinstance(event, CallbackQuery):
            await edit_or_send(event, text, reply_markup=tools_menu(), parse_mode="HTML")
            await event.message.answer_document(FSInputFile(path, filename=public_export_filename("validation", ".xlsx")), caption="📄 Отчёт проверки каталога в Excel")
            await event.answer()
        else:
            await event.answer(text, reply_markup=tools_menu(), parse_mode="HTML")
            await event.answer_document(FSInputFile(path, filename=public_export_filename("validation", ".xlsx")), caption="📄 Отчёт проверки каталога в Excel")
    finally:
        await safe_unlink(path)
    await log_activity(user_id, "catalog_check", f"platform={report.get('platform')};errors={len(report['errors'])};warnings={len(report['warnings'])}")


@router.callback_query(F.data == "tools:export_excel")
@router.message(Command("export_excel"))
async def export_excel(event):
    user_id = event.from_user.id if event.from_user else 0
    try:
        path = await export_products_xlsx()
        target = event.message if isinstance(event, CallbackQuery) else event
        try:
            await target.answer_document(
                FSInputFile(path, filename=public_export_filename("excel", ".xlsx")),
                caption="📤 Экспорт товаров в Excel. Можно сохранить как backup или отредактировать и импортировать обратно.",
                reply_markup=main_menu(user_id),
            )
        finally:
            await safe_unlink(path)
        if isinstance(event, CallbackQuery):
            await event.answer("Excel создан")
        await log_activity(user_id, "export_excel", Path(path).name)
    except Exception as e:
        await log_error(user_id, "export_excel", str(e))
        if isinstance(event, CallbackQuery):
            await event.answer("Ошибка экспорта", show_alert=True)
        else:
            await event.answer(f"❌ Ошибка экспорта: {e}")


@router.callback_query(F.data == "tools:backup")
async def backup_menu(call: CallbackQuery):
    await edit_or_send(
        call,
        "💾 <b>Backup товаров</b>\n\n"
        "Выбери формат backup.\n\n"
        "📗 XLSX — удобно открыть в Excel.\n"
        "📄 CSV — универсально для импорта/экспорта.\n"
        "🧾 Фид — готовый XML/YML по текущей площадке.\n"
        "🗄 DB — вся SQLite-база для восстановления.\n"
        "📦 ZIP — всё сразу в одном архиве.",
        reply_markup=backup_formats_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("tools:backup:"))
@router.message(Command("backup"))
async def backup_products(event):
    user_id = event.from_user.id if event.from_user else 0
    try:
        kind = "xlsx"
        if isinstance(event, CallbackQuery):
            kind = event.data.split(":")[-1]
        if kind == "csv":
            path = await create_backup_csv()
            caption = "💾 Backup товаров CSV создан. Его можно открыть в Excel или импортировать обратно."
        elif kind == "feed":
            path = await create_backup_feed()
            caption = "💾 Backup текущего фида создан. Это готовый XML/YML/CSV по выбранной площадке."
        elif kind == "db":
            path = create_backup_db()
            caption = "💾 Backup SQLite-базы создан. Это техническая копия всей базы бота."
        elif kind == "zip":
            path = await create_backup_zip()
            caption = "📦 Полный backup создан: XLSX + CSV + фид + SQLite-база."
        else:
            path = await create_backup_xlsx()
            caption = "💾 Backup товаров XLSX создан. Храни этот файл — его можно будет импортировать обратно."
        target = event.message if isinstance(event, CallbackQuery) else event
        try:
            await target.answer_document(
                FSInputFile(path, filename=public_export_filename(kind if kind in {"db", "zip"} else "backup", Path(path).suffix)),
                caption=caption,
                reply_markup=main_menu(user_id),
            )
        finally:
            await safe_unlink(path)
        if isinstance(event, CallbackQuery):
            await event.answer("Backup создан")
        await log_activity(user_id, "backup", f"{kind}:{Path(path).name}")
    except Exception as e:
        await log_error(user_id, "backup", str(e))
        if isinstance(event, CallbackQuery):
            await event.answer("Ошибка backup", show_alert=True)
        else:
            await event.answer(f"❌ Ошибка backup: {e}")


@router.callback_query(F.data == "tools:prices")
async def price_tools(call: CallbackQuery):
    await edit_or_send(
        call,
        "📈 <b>Массовое изменение цен</b>\n\n"
        "Перед изменением бот сам создаст backup товаров в Excel.\n\n"
        "Выбери действие:",
        reply_markup=price_tools_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("tools:price:"))
async def price_mode(call: CallbackQuery, state: FSMContext):
    mode = call.data.split(":")[-1]
    await state.clear()
    await edit_or_send(
        call,
        f"📈 <b>{PRICE_MODE_LABELS.get(mode, mode)}</b>\n\n"
        "Что менять?\n\n"
        "📦 Все товары — массово по каталогу.\n"
        "🔎 Один товар — только выбранный SKU.",
        reply_markup=price_scope_menu(mode),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data.startswith("tools:pricescope:"))
async def price_scope(call: CallbackQuery, state: FSMContext):
    _, _, mode, scope = call.data.split(":")
    await state.update_data(price_mode=mode, price_scope=scope)
    if scope == "one":
        await state.set_state(CatalogToolState.waiting_price_sku)
        await edit_or_send(
            call,
            f"🔎 <b>{PRICE_MODE_LABELS.get(mode, mode)}</b> для одного товара\n\n"
            "Введите SKU/артикул товара. Например: <code>6500</code>\n\n"
            "Для отмены нажми /cancel или открой главное меню.",
            parse_mode="HTML",
        )
    else:
        await state.set_state(CatalogToolState.waiting_price_value)
        hint = "Введите число. Например: 15" if mode != "round" else "Введите шаг округления. Например: 10, 50 или 100"
        await edit_or_send(
            call,
            f"📦 <b>{PRICE_MODE_LABELS.get(mode, mode)}</b> для всех товаров\n\n{hint}\n\n"
            "Перед изменением будет создан backup. Для отмены нажми /cancel или открой главное меню.",
            parse_mode="HTML",
        )
    await call.answer()


@router.message(CatalogToolState.waiting_price_sku, F.text)
async def price_sku_receive(message: Message, state: FSMContext):
    sku = (message.text or "").strip()
    if not sku:
        await message.answer("❌ Введите SKU/артикул товара. Например: 6500")
        return
    await state.update_data(price_sku=sku)
    await state.set_state(CatalogToolState.waiting_price_value)
    data = await state.get_data()
    mode = data.get("price_mode")
    hint = "Введите число. Например: 15" if mode != "round" else "Введите шаг округления. Например: 10, 50 или 100"
    await message.answer(
        f"✅ Товар выбран: <code>{sku}</code>\n\n"
        f"Действие: <b>{PRICE_MODE_LABELS.get(mode, mode)}</b>\n\n{hint}",
        parse_mode="HTML",
    )


@router.message(CatalogToolState.waiting_price_value, F.text)
async def price_value_receive(message: Message, state: FSMContext):
    data = await state.get_data()
    mode = data.get("price_mode")
    scope = data.get("price_scope", "all")
    sku = data.get("price_sku")
    raw = (message.text or "").replace(",", ".").strip()
    try:
        value = float(raw)
        if value < 0:
            raise ValueError("число должно быть больше 0")
    except Exception:
        await message.answer("❌ Напиши число. Например: 15")
        return
    try:
        backup = await create_backup_xlsx()
        if scope == "one":
            item = await update_product_price_by_sku(str(sku), mode, value)
            await state.clear()
            lines = [
                "✅ <b>Цена товара изменена</b>",
                "",
                f"Товар: <b>{h(item['sku'])} — {h(item['name'])}</b>",
                f"Действие: <b>{PRICE_MODE_LABELS.get(mode, mode)}</b>",
                f"Значение: <b>{value:g}</b>",
                f"Цена: <b>{item['old']} → {item['new']}</b>",
                "",
                "💾 Backup перед изменением создан и отправлен ниже.",
            ]
            await message.answer("\n".join(lines), reply_markup=main_menu(message.from_user.id), parse_mode="HTML")
        else:
            result = await bulk_update_prices(mode, value)
            await state.clear()
            lines = [
                "✅ <b>Цены изменены</b>",
                "",
                f"Область: <b>все товары</b>",
                f"Действие: <b>{PRICE_MODE_LABELS.get(mode, mode)}</b>",
                f"Значение: <b>{value:g}</b>",
                f"Изменено товаров: <b>{result['count']}</b>",
                "",
                "<b>Примеры изменений:</b>",
            ]
            for p in result["preview"]:
                lines.append(f"• {h(p['sku'])} — {h(p['old'])} → <b>{h(p['new'])}</b>")
            if not result["preview"]:
                lines.append("Изменений нет.")
            lines.append("\n💾 Backup перед изменением создан и отправлен ниже.")
            await message.answer("\n".join(lines), reply_markup=main_menu(message.from_user.id), parse_mode="HTML")
        try:
            await message.answer_document(FSInputFile(backup, filename=public_export_filename("backup", ".xlsx")), caption="💾 Backup товаров до изменения цен")
        finally:
            await safe_unlink(backup)
        await log_activity(message.from_user.id, "price_update", f"{scope} {sku or ''} {mode} {value}")
    except Exception as e:
        await state.clear()
        await log_error(message.from_user.id, "price_update", str(e), f"scope={scope};sku={sku};mode={mode};value={value}")
        await message.answer(f"❌ Ошибка изменения цен: {e}", reply_markup=main_menu(message.from_user.id))


@router.callback_query(F.data == "tools:import_xml")
async def import_xml_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(CatalogToolState.waiting_xml_feed)
    await edit_or_send(
        call,
        "📥 <b>Импорт готового XML/YML фида</b>\n\n"
        "Отправь файл <b>.xml</b> или <b>.yml</b> документом.\n\n"
        "Бот попробует достать из него магазин, категории и товары. Старый фид можно будет превратить в управляемый каталог внутри Telegram.",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(CatalogToolState.waiting_xml_feed, F.document)
async def import_xml_receive(message: Message, state: FSMContext):
    doc = message.document
    filename = doc.file_name or "feed.xml"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".xml", ".yml"}:
        await message.answer("❌ Нужен XML/YML файл. Например: feed.xml или price.yml")
        return
    max_bytes = settings.max_import_file_mb * 1024 * 1024
    if doc.file_size and doc.file_size > max_bytes:
        await message.answer(
            f"❌ Файл слишком большой: {doc.file_size / 1024 / 1024:.1f} МБ. "
            f"Лимит: {settings.max_import_file_mb} МБ."
        )
        return

    active = await count_active_user_jobs(message.from_user.id)
    if active >= settings.max_user_pending_jobs:
        await message.answer(
            f"⏳ У вас уже есть активные задачи: {active}. "
            f"Лимит: {settings.max_user_pending_jobs}. Дождитесь завершения."
        )
        return

    tmp_dir = Path(settings.export_dir) / "imports"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    path = tmp_dir / f"{uuid4().hex}{suffix}"
    try:
        await message.bot.download(doc, destination=path)
        store = await get_current_store()
        job_id = await create_job(message.from_user.id, "xml_import", "Импорт XML/YML фида", {"path": str(path), "filename": filename, "store_id": int(store["id"])})
        await enqueue_job(job_id)
        pos = await count_jobs_before(job_id) + 1
        await state.clear()
        await message.answer(
            f"✅ XML/YML импорт поставлен в очередь.\n\n"
            f"Задача: <b>#{job_id}</b>\n"
            f"Позиция в очереди: <b>{pos}</b>\n\n"
            "Файл будет разобран в фоне, а результат я пришлю сюда.",
            reply_markup=main_menu(message.from_user.id),
            parse_mode="HTML",
        )
    except Exception as e:
        await state.clear()
        await log_error(message.from_user.id, "import_xml_yml_enqueue", str(e), filename)
        await message.answer(f"❌ Не получилось поставить XML/YML импорт в очередь: {e}", reply_markup=main_menu(message.from_user.id))
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass


@router.message(CatalogToolState.waiting_xml_feed)
async def import_xml_wrong(message: Message):
    await message.answer("Пришли именно файл <b>.xml</b> или <b>.yml</b> документом.", parse_mode="HTML")
