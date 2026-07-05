import aiosqlite
from uuid import uuid4
from app.config import settings
from app.context import get_current_user_id, get_current_store_id
from app.utils.text import h

DEFAULT_STORES = [
    ("default", "Мой магазин", "ТОО Моя компания", "https://example.kz", "KZ", "KZT", "universal"),
]

PLATFORMS = {
    "universal": "Универсальный YML/XML",
    "yandex": "Yandex / YML",
    "google": "Google Merchant XML",
    "kaspi": "Kaspi.kz XML",
    "meta": "Meta/Facebook CSV",
}

PLANS = {
    "free": {
        "label": "Free",
        "price": "0 ₸",
        "products_limit": 10,
        "daily_feeds_limit": 3,
        "import_rows_limit": 50,
        "pending_jobs_limit": 2,
        "description": "Для теста: до 10 товаров, 3 генерации фида в день, импорт до 50 строк.",
    },
    "pro": {
        "label": "Pro",
        "price": "2990 ₸/мес",
        "products_limit": 1000,
        "daily_feeds_limit": 100,
        "import_rows_limit": 5000,
        "pending_jobs_limit": 5,
        "description": "Для магазинов: до 1000 товаров, импорт Excel/CSV, все форматы фидов.",
    },
    "business": {
        "label": "Business",
        "price": "6990 ₸/мес",
        "products_limit": 10000,
        "daily_feeds_limit": 1000,
        "import_rows_limit": 50000,
        "pending_jobs_limit": 15,
        "description": "Для больших каталогов: до 10000 товаров, большие импорты и больше задач.",
    },
}


def connect():
    # timeout helps when several operations touch SQLite at the same time
    return aiosqlite.connect(settings.db_path, timeout=30)


async def init_db() -> None:
    async with connect() as db:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute("PRAGMA foreign_keys=ON")
        await db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            telegram_id INTEGER PRIMARY KEY,
            username TEXT DEFAULT '',
            first_name TEXT DEFAULT '',
            last_name TEXT DEFAULT '',
            language_code TEXT DEFAULT '',
            is_bot INTEGER DEFAULT 0,
            is_admin INTEGER DEFAULT 0,
            is_blocked INTEGER DEFAULT 0,
            plan TEXT DEFAULT 'free',
            plan_expires_at TEXT DEFAULT '',
            first_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,
            messages_count INTEGER DEFAULT 0,
            callbacks_count INTEGER DEFAULT 0
        )
        """)
        await db.execute("""
        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_activity_user_time ON activity_logs(user_id, created_at)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_activity_action_time ON activity_logs(action, created_at)")
        await db.execute("""
        CREATE TABLE IF NOT EXISTS change_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            store_id INTEGER DEFAULT 0,
            action TEXT NOT NULL,
            entity TEXT DEFAULT '',
            entity_id TEXT DEFAULT '',
            details TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_change_logs_user_time ON change_logs(user_id, created_at)")
        # soft migration for old SQLite databases that predate the plans/tiers feature
        for col_sql in [
            "ALTER TABLE users ADD COLUMN plan TEXT DEFAULT 'free'",
            "ALTER TABLE users ADD COLUMN plan_expires_at TEXT DEFAULT ''",
            "ALTER TABLE users ADD COLUMN active_store_id INTEGER DEFAULT 0",
        ]:
            try:
                await db.execute(col_sql)
            except Exception:
                pass

        await db.execute("""
        CREATE TABLE IF NOT EXISTS stores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER DEFAULT 0,
            slug TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            company TEXT NOT NULL,
            url TEXT NOT NULL,
            country TEXT NOT NULL DEFAULT 'KZ',
            currency TEXT NOT NULL DEFAULT 'KZT',
            platform TEXT NOT NULL DEFAULT 'universal',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        for col_sql in [
            "ALTER TABLE stores ADD COLUMN owner_id INTEGER DEFAULT 0",
        ]:
            try:
                await db.execute(col_sql)
            except Exception:
                pass

        await db.execute("""
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL,
            external_id TEXT NOT NULL,
            name TEXT NOT NULL,
            parent_id TEXT,
            UNIQUE(store_id, external_id),
            FOREIGN KEY(store_id) REFERENCES stores(id) ON DELETE CASCADE
        )
        """)

        await db.execute("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            title TEXT NOT NULL DEFAULT '',
            payload TEXT NOT NULL DEFAULT '{}',
            result_path TEXT DEFAULT '',
            error TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            started_at TEXT DEFAULT '',
            finished_at TEXT DEFAULT ''
        )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_user_status ON jobs(user_id,status,id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_jobs_status_id ON jobs(status,id)")
        await db.execute("""
        CREATE TABLE IF NOT EXISTS payment_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            plan TEXT NOT NULL,
            days INTEGER NOT NULL DEFAULT 30,
            status TEXT NOT NULL DEFAULT 'pending',
            receipt_type TEXT DEFAULT '',
            receipt_info TEXT DEFAULT '',
            admin_comment TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            reviewed_at TEXT DEFAULT ''
        )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_payment_status_id ON payment_requests(status,id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_payment_user_id ON payment_requests(user_id,id)")

        await db.execute("""
        CREATE TABLE IF NOT EXISTS error_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER DEFAULT 0,
            action TEXT NOT NULL,
            error TEXT NOT NULL,
            details TEXT DEFAULT '',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_error_logs_time ON error_logs(created_at)")
        await db.execute("""
        CREATE TABLE IF NOT EXISTS referrals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER NOT NULL,
            referred_id INTEGER NOT NULL UNIQUE,
            status TEXT NOT NULL DEFAULT 'pending',
            reward_plan TEXT NOT NULL DEFAULT 'pro',
            reward_days INTEGER NOT NULL DEFAULT 3,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            activated_at TEXT DEFAULT '',
            rewarded_at TEXT DEFAULT ''
        )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_referrals_referrer ON referrals(referrer_id,status)")
        await db.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            store_id INTEGER NOT NULL,
            sku TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            price INTEGER NOT NULL DEFAULT 0,
            category_id TEXT DEFAULT '1',
            brand TEXT DEFAULT 'Без бренда',
            model TEXT DEFAULT '',
            url TEXT DEFAULT '',
            image_url TEXT DEFAULT '',
            availability TEXT DEFAULT 'in_stock',
            condition TEXT DEFAULT 'new',
            stock INTEGER DEFAULT 1,
            pp1 TEXT DEFAULT 'yes',
            pp2 TEXT DEFAULT '',
            pp3 TEXT DEFAULT '',
            pp4 TEXT DEFAULT '',
            pp5 TEXT DEFAULT '',
            preorder TEXT DEFAULT '',
            city_id TEXT DEFAULT '',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(store_id, sku),
            FOREIGN KEY(store_id) REFERENCES stores(id) ON DELETE CASCADE
        )
        """)
        for row in DEFAULT_STORES:
            await db.execute(
                "INSERT OR IGNORE INTO stores(slug,name,company,url,country,currency,platform) VALUES(?,?,?,?,?,?,?)",
                row,
            )
        await db.commit()


async def get_current_store():
    """Return active store for current Telegram user."""
    user_id = get_current_user_id()
    if user_id is None:
        raise RuntimeError("user context is not set for current store operation")

    async with connect() as db:
        db.row_factory = aiosqlite.Row
        forced_store_id = get_current_store_id()
        if forced_store_id:
            cur = await db.execute("SELECT * FROM stores WHERE id=? AND owner_id=?", (int(forced_store_id), int(user_id)))
            row = await cur.fetchone()
            if row:
                return row
            raise RuntimeError("store context does not belong to current user")

        cur = await db.execute("SELECT active_store_id FROM users WHERE telegram_id=?", (int(user_id),))
        u = await cur.fetchone()
        active_id = int(u["active_store_id"] or 0) if u else 0
        if active_id:
            cur = await db.execute("SELECT * FROM stores WHERE id=? AND owner_id=?", (active_id, int(user_id)))
            row = await cur.fetchone()
            if row:
                return row

        cur = await db.execute("SELECT * FROM stores WHERE owner_id=? ORDER BY id LIMIT 1", (int(user_id),))
        row = await cur.fetchone()
        if row:
            await db.execute("INSERT OR IGNORE INTO users(telegram_id) VALUES(?)", (int(user_id),))
            await db.execute("UPDATE users SET active_store_id=? WHERE telegram_id=?", (int(row["id"]), int(user_id)))
            await db.commit()
            return row

        slug = f"user_{int(user_id)}_{uuid4().hex[:10]}"
        cur = await db.execute(
            """
            INSERT INTO stores(owner_id,slug,name,company,url,country,currency,platform)
            VALUES(?,?,?,?,?,?,?,?)
            """,
            (int(user_id), slug, "Мой магазин", "Моя компания", "https://example.kz", "KZ", "KZT", "universal"),
        )
        store_id = int(cur.lastrowid)
        await db.execute("INSERT OR IGNORE INTO users(telegram_id) VALUES(?)", (int(user_id),))
        await db.execute("UPDATE users SET active_store_id=? WHERE telegram_id=?", (store_id, int(user_id)))
        await db.execute(
            "INSERT OR IGNORE INTO categories(store_id,external_id,name,parent_id) VALUES(?,?,?,?)",
            (store_id, "1", "Товары", None),
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM stores WHERE id=?", (store_id,))
        return await cur.fetchone()

async def update_store(**kwargs):
    store = await get_current_store()
    if not store:
        raise RuntimeError("Магазин не найден")
    allowed = {"name", "company", "url", "country", "currency", "platform"}
    fields = [k for k in kwargs if k in allowed]
    if not fields:
        return
    sql = "UPDATE stores SET " + ", ".join(f"{f}=?" for f in fields) + " WHERE id=?"
    values = [kwargs[f] for f in fields] + [store["id"]]
    async with connect() as db:
        await db.execute(sql, values)
        await db.commit()
    try:
        await log_change(get_current_user_id() or 0, "update_store", "store", str(store["id"]), ", ".join(fields), store_id=int(store["id"]))
    except Exception:
        pass


async def upsert_category(external_id: str, name: str, parent_id: str | None = None):
    store = await get_current_store()
    async with connect() as db:
        await db.execute(
            "INSERT INTO categories(store_id,external_id,name,parent_id) VALUES(?,?,?,?) ON CONFLICT(store_id,external_id) DO UPDATE SET name=excluded.name,parent_id=excluded.parent_id",
            (store["id"], external_id, name, parent_id),
        )
        await db.commit()


async def list_categories():
    store = await get_current_store()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM categories WHERE store_id=? ORDER BY CAST(external_id AS INTEGER), external_id", (store["id"],))
        return await cur.fetchall()


async def upsert_product(data: dict):
    data["sku"] = str(data.get("sku") or "").strip()
    data["name"] = str(data.get("name") or "").strip()
    if not data["sku"]:
        raise ValueError("SKU не может быть пустым")
    if not data["name"]:
        raise ValueError("Название товара не может быть пустым")
    store = await get_current_store()
    async with connect() as db:
        await db.execute(
            """
            INSERT INTO products(store_id,sku,name,description,price,category_id,brand,model,url,image_url,availability,condition,stock,pp1,pp2,pp3,pp4,pp5,preorder,city_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(store_id,sku) DO UPDATE SET
                name=excluded.name, description=excluded.description, price=excluded.price,
                category_id=excluded.category_id, brand=excluded.brand, model=excluded.model,
                url=excluded.url, image_url=excluded.image_url, availability=excluded.availability,
                condition=excluded.condition, stock=excluded.stock, pp1=excluded.pp1, pp2=excluded.pp2,
                pp3=excluded.pp3, pp4=excluded.pp4, pp5=excluded.pp5, preorder=excluded.preorder,
                city_id=excluded.city_id, updated_at=CURRENT_TIMESTAMP
            """,
            (
                store["id"], data["sku"], data["name"], data.get("description", ""), int(data.get("price") or 0),
                data.get("category_id", "1"), data.get("brand", "Без бренда"), data.get("model", ""),
                data.get("url", ""), data.get("image_url", ""), data.get("availability", "in_stock"),
                data.get("condition", "new"), int(data.get("stock") or 1), data.get("pp1", "yes"),
                data.get("pp2", ""), data.get("pp3", ""), data.get("pp4", ""), data.get("pp5", ""),
                data.get("preorder", ""), data.get("city_id", ""),
            ),
        )
        await db.commit()
    try:
        await log_change(get_current_user_id() or 0, "upsert_product", "product", data["sku"], f"{data['name']} — {data.get('price', 0)}")
    except Exception:
        pass


async def list_products(limit: int = 20, offset: int = 0):
    store = await get_current_store()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM products WHERE store_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
            (store["id"], int(limit), int(offset)),
        )
        return await cur.fetchall()


async def count_products() -> int:
    store = await get_current_store()
    async with connect() as db:
        cur = await db.execute("SELECT COUNT(*) FROM products WHERE store_id=?", (store["id"],))
        row = await cur.fetchone()
        return int(row[0] or 0)


async def search_products(q: str, limit: int = 15, offset: int = 0):
    store = await get_current_store()
    like = f"%{q}%"
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM products WHERE store_id=? AND (sku LIKE ? OR name LIKE ? OR brand LIKE ? OR model LIKE ?) ORDER BY id DESC LIMIT ? OFFSET ?",
            (store["id"], like, like, like, like, int(limit), int(offset)),
        )
        return await cur.fetchall()


async def count_search_products(q: str) -> int:
    store = await get_current_store()
    like = f"%{q}%"
    async with connect() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM products WHERE store_id=? AND (sku LIKE ? OR name LIKE ? OR brand LIKE ? OR model LIKE ?)",
            (store["id"], like, like, like, like),
        )
        row = await cur.fetchone()
        return int(row[0] or 0)


async def delete_product(sku: str) -> int:
    store = await get_current_store()
    async with connect() as db:
        cur = await db.execute("DELETE FROM products WHERE store_id=? AND sku=?", (store["id"], sku))
        await db.commit()
        count = cur.rowcount
    if count:
        await log_change(get_current_user_id() or 0, "delete_product", "product", str(sku), "Удаление товара", store_id=int(store["id"]))
    return count


async def bulk_upsert_products(items: list[dict]) -> int:
    """Fast bulk import in one SQLite transaction using executemany."""
    if not items:
        return 0

    store = await get_current_store()
    values = []
    for data in items:
        sku = str(data.get("sku") or "").strip()
        name = str(data.get("name") or "").strip()
        if not sku or not name:
            continue
        values.append((
            store["id"], sku, name, data.get("description", ""), int(data.get("price") or 0),
            data.get("category_id", "1"), data.get("brand", "Без бренда"), data.get("model", ""),
            data.get("url", ""), data.get("image_url", ""), data.get("availability", "in_stock"),
            data.get("condition", "new"), int(data.get("stock") or 1), data.get("pp1", "yes"),
            data.get("pp2", ""), data.get("pp3", ""), data.get("pp4", ""), data.get("pp5", ""),
            data.get("preorder", ""), data.get("city_id", ""),
        ))
    if not values:
        return 0

    sql = """
        INSERT INTO products(store_id,sku,name,description,price,category_id,brand,model,url,image_url,availability,condition,stock,pp1,pp2,pp3,pp4,pp5,preorder,city_id)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(store_id,sku) DO UPDATE SET
            name=excluded.name, description=excluded.description, price=excluded.price,
            category_id=excluded.category_id, brand=excluded.brand, model=excluded.model,
            url=excluded.url, image_url=excluded.image_url, availability=excluded.availability,
            condition=excluded.condition, stock=excluded.stock, pp1=excluded.pp1, pp2=excluded.pp2,
            pp3=excluded.pp3, pp4=excluded.pp4, pp5=excluded.pp5, preorder=excluded.preorder,
            city_id=excluded.city_id, updated_at=CURRENT_TIMESTAMP
    """
    async with connect() as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.executemany(sql, values)
        await db.commit()
    return len(values)




# ---------- Stores / multi-shop ----------

async def list_my_stores(user_id: int | None = None):
    user_id = int(user_id if user_id is not None else get_current_user_id() or 0)
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT active_store_id FROM users WHERE telegram_id=?", (user_id,))
        u = await cur.fetchone()
        active_id = int(u["active_store_id"] or 0) if u else 0
        cur = await db.execute("SELECT * FROM stores WHERE owner_id=? ORDER BY id", (user_id,))
        rows = await cur.fetchall()
        return rows, active_id


async def create_user_store(user_id: int, name: str) -> int:
    name = (name or "").strip()[:120] or "Новый магазин"
    slug = f"user_{int(user_id)}_{uuid4().hex[:10]}"
    async with connect() as db:
        cur = await db.execute(
            """
            INSERT INTO stores(owner_id,slug,name,company,url,country,currency,platform)
            VALUES(?,?,?,?,?,?,?,?)
            """,
            (int(user_id), slug, name, name, "https://example.kz", "KZ", "KZT", "universal"),
        )
        store_id = int(cur.lastrowid)
        await db.execute("INSERT OR IGNORE INTO users(telegram_id) VALUES(?)", (int(user_id),))
        await db.execute("UPDATE users SET active_store_id=? WHERE telegram_id=?", (store_id, int(user_id)))
        await db.execute(
            "INSERT OR IGNORE INTO categories(store_id,external_id,name,parent_id) VALUES(?,?,?,?)",
            (store_id, "1", "Товары", None),
        )
        await db.commit()
    await log_change(int(user_id), "create_store", "store", str(store_id), f"Создан магазин: {name}", store_id=store_id)
    return store_id


async def switch_user_store(user_id: int, store_id: int) -> bool:
    async with connect() as db:
        cur = await db.execute("SELECT id FROM stores WHERE id=? AND owner_id=?", (int(store_id), int(user_id)))
        if not await cur.fetchone():
            return False
        await db.execute("UPDATE users SET active_store_id=? WHERE telegram_id=?", (int(store_id), int(user_id)))
        await db.commit()
    await log_change(int(user_id), "switch_store", "store", str(store_id), "Переключение магазина", store_id=store_id)
    return True


async def delete_user_store(user_id: int, store_id: int) -> tuple[bool, str]:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT COUNT(*) FROM stores WHERE owner_id=?", (int(user_id),))
        cnt = int((await cur.fetchone())[0])
        if cnt <= 1:
            return False, "Нельзя удалить последний магазин. Создай новый магазин и потом удаляй старый."
        cur = await db.execute("SELECT * FROM stores WHERE id=? AND owner_id=?", (int(store_id), int(user_id)))
        row = await cur.fetchone()
        if not row:
            return False, "Магазин не найден"
        # SQLite foreign keys are enabled per connection, but we also delete explicitly
        # so old databases without ON DELETE CASCADE do not leave orphan products/categories.
        await db.execute("DELETE FROM products WHERE store_id=?", (int(store_id),))
        await db.execute("DELETE FROM categories WHERE store_id=?", (int(store_id),))
        await db.execute("DELETE FROM stores WHERE id=? AND owner_id=?", (int(store_id), int(user_id)))
        cur = await db.execute("SELECT id FROM stores WHERE owner_id=? ORDER BY id LIMIT 1", (int(user_id),))
        next_row = await cur.fetchone()
        if next_row:
            await db.execute("UPDATE users SET active_store_id=? WHERE telegram_id=?", (int(next_row["id"]), int(user_id)))
        await db.commit()
    await log_change(int(user_id), "delete_store", "store", str(store_id), f"Удалён магазин: {row['name']}")
    return True, "Магазин удалён"


async def current_store_id_for_user(user_id: int) -> int:
    rows, active_id = await list_my_stores(user_id)
    if active_id:
        return active_id
    return int(rows[0]["id"]) if rows else 0


# ---------- Change history ----------

async def log_change(user_id: int, action: str, entity: str = "", entity_id: str = "", details: str = "", store_id: int | None = None) -> None:
    try:
        if store_id is None:
            try:
                store = await get_current_store()
                store_id = int(store["id"])
            except Exception:
                store_id = 0
        async with connect() as db:
            await db.execute(
                "INSERT INTO change_logs(user_id,store_id,action,entity,entity_id,details) VALUES(?,?,?,?,?,?)",
                (int(user_id or 0), int(store_id or 0), action[:80], entity[:80], str(entity_id)[:120], (details or "")[:1000]),
            )
            await db.commit()
    except Exception:
        pass


async def list_change_logs(user_id: int, limit: int = 20):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT cl.*, s.name AS store_name
            FROM change_logs cl
            LEFT JOIN stores s ON s.id=cl.store_id
            WHERE cl.user_id=?
            ORDER BY cl.id DESC
            LIMIT ?
            """,
            (int(user_id), int(limit)),
        )
        return await cur.fetchall()


async def history_text(user_id: int, limit: int = 20) -> str:
    rows = await list_change_logs(user_id, limit)
    if not rows:
        return "🕘 <b>История изменений</b>\n\nПока изменений нет."
    labels = {
        "create_store": "создан магазин",
        "switch_store": "переключение магазина",
        "delete_store": "удалён магазин",
        "update_store": "настройки магазина",
        "upsert_product": "добавлен/обновлён товар",
        "update_product": "изменён товар",
        "delete_product": "удалён товар",
        "bulk_price_update": "массовое изменение цен",
        "price_update": "изменена цена",
        "xml_import": "импортирован XML/YML-фид",
        "excel_import": "импортирован Excel/CSV",
        "grant_plan": "выдан тариф",
    }
    lines = ["🕘 <b>История изменений</b>\n"]
    for r in rows:
        action = h(labels.get(r["action"], r["action"]))
        store = f" · {h(r['store_name'])}" if r["store_name"] else ""
        details = h((r["details"] or "")[:180])
        ent = f" <code>{h(r['entity_id'])}</code>" if r["entity_id"] else ""
        lines.append(f"• {h(r['created_at'])} — <b>{action}</b>{ent}{store}\n{details}")
    return "\n".join(lines)


# ---------- Product editing helpers ----------

async def get_product_by_id(product_id: int):
    store = await get_current_store()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM products WHERE id=? AND store_id=?", (int(product_id), int(store["id"])))
        return await cur.fetchone()


async def update_product_field_by_id(product_id: int, field: str, value) -> dict:
    allowed = {"name", "price", "description", "category_id", "brand", "model", "url", "image_url", "availability", "stock"}
    if field not in allowed:
        raise ValueError("Это поле нельзя редактировать")
    store = await get_current_store()
    product = await get_product_by_id(product_id)
    if not product:
        raise ValueError("Товар не найден")
    old = product[field]
    if field in {"price", "stock"}:
        value = int(value or 0)
    else:
        value = str(value or "").strip()
    async with connect() as db:
        await db.execute(
            f"UPDATE products SET {field}=?, updated_at=CURRENT_TIMESTAMP WHERE id=? AND store_id=?",
            (value, int(product_id), int(store["id"])),
        )
        await db.commit()
    user_id = get_current_user_id() or 0
    await log_change(int(user_id), "update_product", "product", str(product["sku"]), f"{field}: {old} → {value}", store_id=int(store["id"]))
    return {"sku": product["sku"], "name": product["name"], "field": field, "old": old, "new": value}


async def delete_product_by_id(product_id: int) -> int:
    store = await get_current_store()
    product = await get_product_by_id(product_id)
    if not product:
        return 0
    async with connect() as db:
        cur = await db.execute("DELETE FROM products WHERE id=? AND store_id=?", (int(product_id), int(store["id"])))
        await db.commit()
    user_id = get_current_user_id() or 0
    await log_change(int(user_id), "delete_product", "product", str(product["sku"]), f"Удалён товар: {product['name']}", store_id=int(store["id"]))
    return int(cur.rowcount)

# ---------- Users / activity ----------

async def upsert_user_from_tg(user, *, event_type: str = "message") -> None:
    """Save every user who touched the bot and update last activity.

    We store only safe technical/profile fields from Telegram, not message text.
    """
    if not user:
        return
    is_admin = 1 if int(user.id) in settings.admin_ids else 0
    msg_inc = 1 if event_type == "message" else 0
    cb_inc = 1 if event_type == "callback" else 0
    async with connect() as db:
        await db.execute(
            """
            INSERT INTO users(telegram_id,username,first_name,last_name,language_code,is_bot,is_admin,messages_count,callbacks_count)
            VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                last_name=excluded.last_name,
                language_code=excluded.language_code,
                is_bot=excluded.is_bot,
                is_admin=excluded.is_admin,
                last_seen_at=CURRENT_TIMESTAMP,
                messages_count=users.messages_count + ?,
                callbacks_count=users.callbacks_count + ?
            """,
            (
                int(user.id),
                user.username or "",
                user.first_name or "",
                user.last_name or "",
                user.language_code or "",
                1 if user.is_bot else 0,
                is_admin,
                msg_inc,
                cb_inc,
                msg_inc,
                cb_inc,
            ),
        )
        await db.commit()


async def log_activity(user_id: int, action: str, details: str = "") -> None:
    details = (details or "")[:500]
    async with connect() as db:
        await db.execute(
            "INSERT INTO activity_logs(user_id,action,details) VALUES(?,?,?)",
            (int(user_id), action[:80], details),
        )
        await db.commit()


async def list_recent_users(limit: int = 20):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT u.*,
                   (SELECT COUNT(*) FROM products p JOIN stores s ON s.id=p.store_id WHERE s.owner_id=u.telegram_id) AS total_products_global,
                   (SELECT COUNT(*) FROM jobs j WHERE j.user_id=u.telegram_id) AS jobs_count
            FROM users u
            ORDER BY last_seen_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        return await cur.fetchall()


async def get_admin_stats() -> dict:
    async with connect() as db:
        async def one(sql: str, args=()):
            cur = await db.execute(sql, args)
            row = await cur.fetchone()
            return int(row[0] if row and row[0] is not None else 0)

        return {
            "users_total": await one("SELECT COUNT(*) FROM users"),
            "users_24h": await one("SELECT COUNT(*) FROM users WHERE last_seen_at >= datetime('now','-1 day')"),
            "users_7d": await one("SELECT COUNT(*) FROM users WHERE last_seen_at >= datetime('now','-7 day')"),
            "products_total": await one("SELECT COUNT(*) FROM products"),
            "jobs_total": await one("SELECT COUNT(*) FROM jobs"),
            "jobs_queued": await one("SELECT COUNT(*) FROM jobs WHERE status='queued'"),
            "jobs_running": await one("SELECT COUNT(*) FROM jobs WHERE status='running'"),
            "jobs_done": await one("SELECT COUNT(*) FROM jobs WHERE status='done'"),
            "jobs_error": await one("SELECT COUNT(*) FROM jobs WHERE status='error'"),
            "imports_total": await one("SELECT COUNT(*) FROM jobs WHERE job_type='import'"),
            "feeds_total": await one("SELECT COUNT(*) FROM jobs WHERE job_type='feed'"),
        }


async def get_activity_summary(limit: int = 10):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT action, COUNT(*) AS cnt
            FROM activity_logs
            WHERE created_at >= datetime('now','-7 day')
            GROUP BY action
            ORDER BY cnt DESC
            LIMIT ?
            """,
            (limit,),
        )
        return await cur.fetchall()


# ---------- Background jobs ----------
import json


async def create_job(user_id: int, job_type: str, title: str, payload: dict) -> int:
    async with connect() as db:
        cur = await db.execute(
            "INSERT INTO jobs(user_id,job_type,title,payload,status) VALUES(?,?,?,?, 'queued')",
            (user_id, job_type, title, json.dumps(payload, ensure_ascii=False)),
        )
        await db.commit()
        return int(cur.lastrowid)


async def get_job(job_id: int):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM jobs WHERE id=?", (job_id,))
        return await cur.fetchone()


async def set_job_status(job_id: int, status: str, *, result_path: str = "", error: str = "") -> None:
    if status == "running":
        sql = "UPDATE jobs SET status=?, started_at=CURRENT_TIMESTAMP WHERE id=?"
        args = (status, job_id)
    elif status in {"done", "error"}:
        sql = "UPDATE jobs SET status=?, result_path=?, error=?, finished_at=CURRENT_TIMESTAMP WHERE id=?"
        args = (status, result_path, error, job_id)
    else:
        sql = "UPDATE jobs SET status=? WHERE id=?"
        args = (status, job_id)
    async with connect() as db:
        await db.execute(sql, args)
        await db.commit()


async def list_user_jobs(user_id: int, limit: int = 10):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM jobs WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        return await cur.fetchall()


async def count_active_user_jobs(user_id: int) -> int:
    async with connect() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM jobs WHERE user_id=? AND status IN ('queued','running')",
            (user_id,),
        )
        row = await cur.fetchone()
        return int(row[0] if row else 0)


async def count_jobs_before(job_id: int) -> int:
    async with connect() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status='queued' AND id < ?",
            (job_id,),
        )
        row = await cur.fetchone()
        return int(row[0] if row else 0)


async def get_queued_job_ids(limit: int = 100):
    async with connect() as db:
        cur = await db.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT ?", (limit,))
        rows = await cur.fetchall()
        return [int(r[0]) for r in rows]


async def reset_running_jobs() -> int:
    """If bot crashed while a job was running, return it to queue on next start."""
    async with connect() as db:
        cur = await db.execute("UPDATE jobs SET status='queued', started_at='' WHERE status='running'")
        await db.commit()
        return cur.rowcount


# ---------- Tariffs / plans ----------
from datetime import datetime, timedelta


def _parse_sqlite_dt(value: str | None):
    if not value:
        return None
    text = str(value).replace("T", " ").split("+")[0].strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except Exception:
            pass
    try:
        return datetime.fromisoformat(text)
    except Exception:
        return None


def _is_paid_active(raw_plan: str, expires_at: str | None) -> bool:
    if raw_plan == "free":
        return True
    exp = _parse_sqlite_dt(expires_at)
    return bool(exp and exp > datetime.now())


async def get_user_plan(user_id: int) -> dict:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT plan, plan_expires_at FROM users WHERE telegram_id=?", (int(user_id),))
        row = await cur.fetchone()
    raw_plan = (row["plan"] if row else "free") or "free"
    expires_at = row["plan_expires_at"] if row else ""
    active = _is_paid_active(raw_plan, expires_at)
    plan_code = raw_plan if active and raw_plan in PLANS else "free"
    return {"plan": plan_code, "raw_plan": raw_plan, "expires_at": expires_at, "active": active, **PLANS[plan_code]}


async def grant_plan(user_id: int, plan: str, days: int) -> None:
    plan = (plan or "").lower().strip()
    if plan not in PLANS:
        raise ValueError("Неизвестный тариф. Доступно: free, pro, business")
    days = max(1, int(days))

    # extend, don't replace: if a subscription is already active, new days
    # get added on top of the current expiry instead of being wasted
    now = datetime.now()
    base = now
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT plan, plan_expires_at FROM users WHERE telegram_id=?", (int(user_id),))
        row = await cur.fetchone()
        if row:
            old_exp = _parse_sqlite_dt(row["plan_expires_at"])
            if old_exp and old_exp > now:
                base = old_exp
        expires = (base + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        await db.execute(
            """
            INSERT INTO users(telegram_id, plan, plan_expires_at)
            VALUES(?,?,?)
            ON CONFLICT(telegram_id) DO UPDATE SET
                plan=excluded.plan,
                plan_expires_at=excluded.plan_expires_at,
                last_seen_at=CURRENT_TIMESTAMP
            """,
            (int(user_id), plan, expires),
        )
        await db.commit()
    try:
        await log_change(int(user_id), "grant_plan", "user", str(user_id), f"{plan} на {days} дней")
    except Exception:
        pass


async def set_free_plan(user_id: int) -> None:
    async with connect() as db:
        await db.execute("UPDATE users SET plan='free', plan_expires_at='' WHERE telegram_id=?", (int(user_id),))
        await db.commit()


async def get_products_count(user_id: int | None = None) -> int:
    async with connect() as db:
        if user_id:
            cur = await db.execute(
                "SELECT COUNT(*) FROM products p JOIN stores s ON s.id=p.store_id WHERE s.owner_id=?",
                (int(user_id),),
            )
        else:
            cur = await db.execute("SELECT COUNT(*) FROM products")
        row = await cur.fetchone()
        return int(row[0] if row else 0)


async def get_today_feed_count(user_id: int) -> int:
    async with connect() as db:
        cur = await db.execute(
            "SELECT COUNT(*) FROM jobs WHERE user_id=? AND job_type='feed' AND created_at >= date('now')",
            (int(user_id),),
        )
        row = await cur.fetchone()
        return int(row[0] if row else 0)


async def can_add_products(user_id: int, incoming: int = 1) -> tuple[bool, str]:
    plan = await get_user_plan(user_id)
    current = await get_products_count(user_id)
    limit = int(plan["products_limit"])
    if current + incoming > limit:
        return False, (
            f"Лимит тарифа {plan['label']}: {limit} товаров.\n"
            f"Сейчас товаров: {current}, пытаешься добавить: {incoming}.\n\n"
            "Открой ⭐ Тарифы или выдай Pro/Business через /grant."
        )
    return True, ""


async def can_generate_feed(user_id: int) -> tuple[bool, str]:
    plan = await get_user_plan(user_id)
    used = await get_today_feed_count(user_id)
    limit = int(plan["daily_feeds_limit"])
    if used >= limit:
        return False, (
            f"Лимит генераций на сегодня для тарифа {plan['label']}: {limit}.\n"
            "Попробуй завтра или перейди на тариф выше."
        )
    return True, ""


async def can_import_rows(user_id: int, rows_count: int) -> tuple[bool, str]:
    plan = await get_user_plan(user_id)
    row_limit = int(plan["import_rows_limit"])
    if rows_count > row_limit:
        return False, (
            f"Лимит импорта для тарифа {plan['label']}: {row_limit} строк за раз.\n"
            f"В файле найдено: {rows_count}."
        )
    return await can_add_products(user_id, rows_count)


async def plan_text(user_id: int) -> str:
    plan = await get_user_plan(user_id)
    products = await get_products_count(user_id)
    feeds_today = await get_today_feed_count(user_id)
    exp = plan.get("expires_at")
    exp_text = "не ограничено" if plan["plan"] == "free" else (str(exp) if exp else "истёк")
    return (
        "⭐ <b>Мой тариф</b>\n\n"
        f"Тариф: <b>{plan['label']}</b>\n"
        f"Действует до: <b>{exp_text}</b>\n\n"
        f"Товары: <b>{products}/{plan['products_limit']}</b>\n"
        f"Генерации сегодня: <b>{feeds_today}/{plan['daily_feeds_limit']}</b>\n"
        f"Импорт за раз: <b>до {plan['import_rows_limit']} строк</b>\n"
        f"Активные задачи: <b>до {plan['pending_jobs_limit']}</b>"
    )


def plans_text() -> str:
    lines = ["⭐ <b>Тарифы</b>\n"]
    for code, p in PLANS.items():
        lines.append(
            f"<b>{p['label']}</b> — {p['price']}\n"
            f"• товаров: {p['products_limit']}\n"
            f"• генераций/день: {p['daily_feeds_limit']}\n"
            f"• импорт: до {p['import_rows_limit']} строк\n"
            f"• {p['description']}\n"
        )
    lines.append("Пока оплата вручную. Можно выбрать срок 7/30/60/90 дней. Админ может выдать или продлить тариф командой: <code>/grant USER_ID pro 30</code>. Если подписка активна, дни прибавятся к текущей дате окончания.")
    return "\n".join(lines)


# ---------- Catalog utility helpers ----------

async def list_all_products():
    store = await get_current_store()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM products WHERE store_id=? ORDER BY id ASC", (store["id"],))
        return await cur.fetchall()


async def get_store_categories_map() -> dict:
    rows = await list_categories()
    return {str(r["external_id"]): r["name"] for r in rows}


async def replace_all_products(items: list[dict]) -> int:
    store = await get_current_store()
    async with connect() as db:
        await db.execute("BEGIN")
        await db.execute("DELETE FROM products WHERE store_id=?", (store["id"],))
        for data in items:
            await db.execute(
                """
                INSERT INTO products(store_id,sku,name,description,price,category_id,brand,model,url,image_url,availability,condition,stock,pp1,pp2,pp3,pp4,pp5,preorder,city_id)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    store["id"], data["sku"], data["name"], data.get("description", ""), int(data.get("price") or 0),
                    data.get("category_id", "1"), data.get("brand", "Без бренда"), data.get("model", ""),
                    data.get("url", ""), data.get("image_url", ""), data.get("availability", "in_stock"),
                    data.get("condition", "new"), int(data.get("stock") or 1), data.get("pp1", "yes"),
                    data.get("pp2", ""), data.get("pp3", ""), data.get("pp4", ""), data.get("pp5", ""),
                    data.get("preorder", ""), data.get("city_id", ""),
                ),
            )
        await db.commit()
    return len(items)


async def bulk_update_prices(mode: str, value: float) -> dict:
    rows = await list_all_products()
    changed = []
    store = await get_current_store()
    def calc(price: int) -> int:
        if mode == "percent_up":
            return max(0, round(price * (1 + value / 100)))
        if mode == "percent_down":
            return max(0, round(price * (1 - value / 100)))
        if mode == "add_sum":
            return max(0, round(price + value))
        if mode == "sub_sum":
            return max(0, round(price - value))
        if mode == "round":
            step = max(1, int(value))
            return int(round(price / step) * step)
        return price
    updates = []
    for r in rows:
        old = int(r["price"] or 0)
        new = calc(old)
        if new != old:
            updates.append((new, store["id"], r["sku"]))
            changed.append({"sku": r["sku"], "name": r["name"], "old": old, "new": new})
    async with connect() as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.executemany(
            "UPDATE products SET price=?, updated_at=CURRENT_TIMESTAMP WHERE store_id=? AND sku=?",
            updates,
        )
        await db.commit()
    await log_change(get_current_user_id() or 0, "bulk_price_update", "products", "all", f"{mode} {value}; изменено {len(changed)}", store_id=int(store["id"]))
    return {"count": len(changed), "preview": changed[:10]}


async def get_product_by_sku(sku: str):
    store = await get_current_store()
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM products WHERE store_id=? AND sku=?", (store["id"], str(sku).strip()))
        return await cur.fetchone()


def calculate_new_price(price: int, mode: str, value: float) -> int:
    price = int(price or 0)
    if mode == "percent_up":
        return max(0, round(price * (1 + value / 100)))
    if mode == "percent_down":
        return max(0, round(price * (1 - value / 100)))
    if mode == "add_sum":
        return max(0, round(price + value))
    if mode == "sub_sum":
        return max(0, round(price - value))
    if mode == "round":
        step = max(1, int(value))
        return int(round(price / step) * step)
    return price


async def update_product_price_by_sku(sku: str, mode: str, value: float) -> dict:
    store = await get_current_store()
    product = await get_product_by_sku(sku)
    if not product:
        raise ValueError(f"Товар с SKU {sku} не найден")
    old = int(product["price"] or 0)
    new = calculate_new_price(old, mode, value)
    async with connect() as db:
        await db.execute(
            "UPDATE products SET price=?, updated_at=CURRENT_TIMESTAMP WHERE store_id=? AND sku=?",
            (new, store["id"], str(sku).strip()),
        )
        await db.commit()
    await log_change(get_current_user_id() or 0, "price_update", "product", str(product["sku"]), f"{old} → {new}", store_id=int(store["id"]))
    return {"sku": product["sku"], "name": product["name"], "old": old, "new": new}


# ---------- Errors ----------

async def log_error(user_id: int, action: str, error: str, details: str = "") -> None:
    async with connect() as db:
        await db.execute(
            "INSERT INTO error_logs(user_id,action,error,details) VALUES(?,?,?,?)",
            (int(user_id or 0), action[:80], str(error)[:1000], (details or "")[:1000]),
        )
        await db.commit()


async def list_errors(limit: int = 10):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM error_logs ORDER BY id DESC LIMIT ?", (limit,))
        return await cur.fetchall()


async def errors_text(limit: int = 10) -> str:
    rows = await list_errors(limit)
    if not rows:
        return "⚠️ <b>Ошибки</b>\n\nПока ошибок нет."
    lines = ["⚠️ <b>Последние ошибки</b>\n"]
    for r in rows:
        lines.append(
            f"#{r['id']} · <code>{h(r['user_id'])}</code> · <b>{h(r['action'])}</b>\n"
            f"{h(r['created_at'])}\n"
            f"<code>{h(str(r['error'])[:500])}</code>\n"
        )
    return "\n".join(lines)


# ---------- Referrals ----------

async def create_referral(referrer_id: int, referred_id: int) -> tuple[bool, str]:
    referrer_id, referred_id = int(referrer_id), int(referred_id)
    if referrer_id == referred_id:
        return False, "self"
    async with connect() as db:
        cur = await db.execute("SELECT id FROM referrals WHERE referred_id=?", (referred_id,))
        if await cur.fetchone():
            return False, "exists"
        await db.execute(
            "INSERT INTO referrals(referrer_id,referred_id,status,reward_plan,reward_days) VALUES(?,?, 'pending', 'pro', 3)",
            (referrer_id, referred_id),
        )
        await db.commit()
    return True, "created"


async def try_reward_referral(referred_id: int, action: str = "") -> bool:
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM referrals WHERE referred_id=? AND status='pending'", (int(referred_id),))
        ref = await cur.fetchone()
    if not ref:
        return False
    # cap at 5 rewarded referrals per inviter, to limit abuse
    async with connect() as db:
        cur = await db.execute("SELECT COUNT(*) FROM referrals WHERE referrer_id=? AND status='rewarded'", (int(ref["referrer_id"]),))
        row = await cur.fetchone()
        rewarded_count = int(row[0] if row else 0)
    if rewarded_count >= 5:
        async with connect() as db:
            await db.execute("UPDATE referrals SET status='rejected', activated_at=CURRENT_TIMESTAMP WHERE id=?", (int(ref["id"]),))
            await db.commit()
        return False
    await grant_plan(int(ref["referrer_id"]), ref["reward_plan"], int(ref["reward_days"]))
    async with connect() as db:
        await db.execute(
            "UPDATE referrals SET status='rewarded', activated_at=CURRENT_TIMESTAMP, rewarded_at=CURRENT_TIMESTAMP WHERE id=?",
            (int(ref["id"]),),
        )
        await db.commit()
    return True


async def referral_stats(user_id: int) -> dict:
    async with connect() as db:
        async def one(sql, args=()):
            cur = await db.execute(sql, args)
            row = await cur.fetchone()
            return int(row[0] if row and row[0] is not None else 0)
        return {
            "total": await one("SELECT COUNT(*) FROM referrals WHERE referrer_id=?", (int(user_id),)),
            "pending": await one("SELECT COUNT(*) FROM referrals WHERE referrer_id=? AND status='pending'", (int(user_id),)),
            "rewarded": await one("SELECT COUNT(*) FROM referrals WHERE referrer_id=? AND status='rewarded'", (int(user_id),)),
            "rejected": await one("SELECT COUNT(*) FROM referrals WHERE referrer_id=? AND status='rejected'", (int(user_id),)),
        }


async def get_referral_admin_stats() -> dict:
    async with connect() as db:
        async def one(sql, args=()):
            cur = await db.execute(sql, args)
            row = await cur.fetchone()
            return int(row[0] if row and row[0] is not None else 0)
        return {
            "refs_total": await one("SELECT COUNT(*) FROM referrals"),
            "refs_pending": await one("SELECT COUNT(*) FROM referrals WHERE status='pending'"),
            "refs_rewarded": await one("SELECT COUNT(*) FROM referrals WHERE status='rewarded'"),
            "errors_total": await one("SELECT COUNT(*) FROM error_logs"),
        }


# ---------- Manual payment requests ----------

async def create_payment_request(user_id: int, plan: str, days: int, receipt_type: str = "", receipt_info: str = "") -> int:
    plan = (plan or "").lower().strip()
    if plan not in PLANS or plan == "free":
        raise ValueError("Можно оплатить только pro или business")
    async with connect() as db:
        cur = await db.execute(
            """
            INSERT INTO payment_requests(user_id, plan, days, receipt_type, receipt_info, status)
            VALUES(?,?,?,?,?, 'pending')
            """,
            (int(user_id), plan, int(days), receipt_type[:40], (receipt_info or "")[:500]),
        )
        await db.commit()
        return int(cur.lastrowid)


async def list_payment_requests(status: str = "pending", limit: int = 10):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        if status == "all":
            cur = await db.execute(
                """
                SELECT pr.*, u.username, u.first_name
                FROM payment_requests pr
                LEFT JOIN users u ON u.telegram_id=pr.user_id
                ORDER BY pr.id DESC
                LIMIT ?
                """,
                (limit,),
            )
        else:
            cur = await db.execute(
                """
                SELECT pr.*, u.username, u.first_name
                FROM payment_requests pr
                LEFT JOIN users u ON u.telegram_id=pr.user_id
                WHERE pr.status=?
                ORDER BY pr.id DESC
                LIMIT ?
                """,
                (status, limit),
            )
        return await cur.fetchall()


async def get_payment_request(payment_id: int):
    async with connect() as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM payment_requests WHERE id=?", (int(payment_id),))
        return await cur.fetchone()


async def set_payment_status(payment_id: int, status: str, admin_comment: str = "") -> None:
    async with connect() as db:
        await db.execute(
            """
            UPDATE payment_requests
            SET status=?, admin_comment=?, reviewed_at=CURRENT_TIMESTAMP
            WHERE id=?
            """,
            (status, (admin_comment or "")[:500], int(payment_id)),
        )
        await db.commit()


async def payment_requests_text(status: str = "pending", limit: int = 10) -> str:
    rows = await list_payment_requests(status=status, limit=limit)
    title = "💳 <b>Заявки на оплату</b>"
    if not rows:
        return title + "\n\nПока заявок нет."
    lines = [title, ""]
    for r in rows:
        username = h(("@" + r["username"]) if r["username"] else (r["first_name"] or "без username"))
        lines.append(
            f"#{h(r['id'])} — <b>{h(r['plan'])}</b> на {h(r['days'])} дн.\n"
            f"Пользователь: <code>{h(r['user_id'])}</code> ({username})\n"
            f"Статус: <b>{h(r['status'])}</b> | {h(r['created_at'])}\n"
            f"Чек: {h(r['receipt_type'] or 'не указан')} {h(r['receipt_info'] or '')}\n"
            f"Выдать: <code>/approve {r['id']}</code> | отказ: <code>/reject {r['id']}</code>\n"
        )
    return "\n".join(lines)
