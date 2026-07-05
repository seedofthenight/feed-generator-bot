from pathlib import Path
from uuid import uuid4

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, FSInputFile

from app.utils.telegram import edit_or_send
from app.utils.text import h
from app.config import settings
from app.database import create_job, count_active_user_jobs, count_jobs_before, get_user_plan, get_current_store
from app.keyboards import import_menu, main_menu
from app.states import ImportState
from app.services.importer import create_template_xlsx
from app.services.task_queue import enqueue_job

router = Router()


@router.callback_query(F.data == "import:menu")
async def import_menu_cb(call: CallbackQuery):
    await edit_or_send(
        call,
        "📥 <b>Импорт товаров из Excel/CSV</b>\n\n"
        "Загрузи таблицу, и бот сам добавит или обновит товары по SKU.\n\n"
        "<b>Защита от перегруза:</b>\n"
        f"• максимум файла: <b>{settings.max_import_file_mb} МБ</b>\n"
        f"• максимум строк за раз: <b>{settings.max_import_rows}</b>\n"
        "• повторный импорт не запустится, пока предыдущий не закончился\n\n"
        "<b>Минимум колонок:</b>\n"
        "• <code>sku</code> — артикул / ID товара\n"
        "• <code>name</code> — название товара\n"
        "• <code>price</code> — цена числом\n\n"
        "<b>Можно по-русски:</b> <code>артикул</code>, <code>название</code>, <code>цена</code>.\n\n"
        "<b>Дополнительно:</b> <code>category_id</code>, <code>brand</code>, <code>model</code>, "
        "<code>description</code>, <code>url</code>, <code>image_url</code>, <code>availability</code>, <code>stock</code>.\n\n"
        "Совет: сначала скачай шаблон XLSX и заполни его.",
        reply_markup=import_menu(),
        parse_mode="HTML",
    )
    await call.answer()


@router.callback_query(F.data == "import:file")
async def import_file_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(ImportState.waiting_file)
    await edit_or_send(
        call,
        "📤 Отправь файл <b>.xlsx</b> или <b>.csv</b> как документ.\n\n"
        "Я прочитаю таблицу, обновлю товары по SKU и добавлю новые товары, если их ещё нет.\n\n"
        "<b>Как должна выглядеть таблица:</b>\n"
        "<code>sku | name | price | brand | model | description</code>\n\n"
        "Пример строки:\n"
        "<code>6500 | Мороженое клубничное | 500 | Veyes | Клубничное 100 г | Описание товара</code>\n\n"
        f"Лимиты: до <b>{settings.max_import_file_mb} МБ</b> и до <b>{settings.max_import_rows}</b> строк за один импорт.\n"
        "Если файл CSV — лучше разделитель <code>;</code>.",
        parse_mode="HTML",
    )
    await call.answer()


@router.message(ImportState.waiting_file, F.document)
async def import_file_receive(message: Message, state: FSMContext):
    doc = message.document
    filename = doc.file_name or "products.xlsx"
    suffix = Path(filename).suffix.lower()
    if suffix not in {".csv", ".xlsx", ".xlsm"}:
        await message.answer(
            "❌ Нужен файл <b>.csv</b> или <b>.xlsx</b>.\n\n"
            "Отправь именно документ, не фото и не текст. Можно нажать «Скачать шаблон XLSX», заполнить его и отправить обратно.",
            reply_markup=main_menu(message.from_user.id),
            parse_mode="HTML",
        )
        return

    max_bytes = settings.max_import_file_mb * 1024 * 1024
    if doc.file_size and doc.file_size > max_bytes:
        await state.clear()
        await message.answer(
            f"❌ Файл слишком большой.\n\n"
            f"Максимум: <b>{settings.max_import_file_mb} МБ</b>.\n"
            f"Разбей таблицу на несколько файлов или уменьши количество строк.",
            reply_markup=main_menu(message.from_user.id),
            parse_mode="HTML",
        )
        return

    user_id = message.from_user.id if message.from_user else 0
    active = await count_active_user_jobs(user_id)
    if active >= settings.max_user_pending_jobs:
        await state.clear()
        await message.answer(
            f"❌ У тебя уже много активных задач: <b>{active}</b>.\n\n"
            f"Лимит: <b>{settings.max_user_pending_jobs}</b>. Дождись выполнения старых задач или проверь «🕘 Мои задачи».",
            reply_markup=main_menu(message.from_user.id),
            parse_mode="HTML",
        )
        return

    tmp_dir = Path(settings.export_dir) / "imports"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    path = tmp_dir / f"{uuid4().hex}{suffix}"

    try:
        await message.answer("⏳ Файл получен. Скачиваю и ставлю импорт в очередь…")
        await message.bot.download(doc, destination=path)
        title = f"Импорт Excel/CSV: {filename}"
        store = await get_current_store()
        job_id = await create_job(user_id, "import", title, {"path": str(path), "filename": filename, "store_id": int(store["id"])})
        await enqueue_job(job_id)
        pos = await count_jobs_before(job_id) + 1
        await state.clear()

        await message.answer(
            f"✅ Импорт поставлен в очередь.\n\n"
            f"Номер задачи: <b>#{job_id}</b>\n"
            f"Файл: <b>{h(filename)}</b>\n"
            f"Очередь: <b>№{pos}</b>\n\n"
            "Можно закрыть Telegram. Когда импорт закончится, я напишу результат сюда.\n"
            "Статус можно смотреть в «🕘 Мои задачи».",
            reply_markup=main_menu(message.from_user.id),
            parse_mode="HTML",
        )
    except Exception as e:
        await state.clear()
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass
        await message.answer(
            f"❌ Не получилось поставить импорт в очередь: {e}",
            reply_markup=main_menu(message.from_user.id),
        )

@router.message(ImportState.waiting_file)
async def import_file_wrong(message: Message):
    await message.answer(
        "Пришли именно файл <b>.xlsx</b> или <b>.csv</b> документом.\n\n"
        "В Telegram нажми 📎 → Файл → выбери таблицу.\n"
        "Не отправляй таблицу как фото или просто текст.",
        parse_mode="HTML",
    )


@router.callback_query(F.data == "import:template")
async def import_template(call: CallbackQuery):
    path = Path(settings.export_dir) / "template_products.xlsx"
    create_template_xlsx(path)
    await call.message.answer_document(
        FSInputFile(path, filename="products_import_template.xlsx"),
        caption=(
            "📄 Шаблон таблицы для импорта.\n\n"
            "Заполни строки и отправь файл обратно в бота через «📥 Импорт Excel/CSV».\n"
            "Минимально нужны: sku, name, price. Остальные колонки можно оставить пустыми."
        ),
        reply_markup=main_menu(call.from_user.id),
    )
    await call.answer()
