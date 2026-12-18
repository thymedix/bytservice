"""Обмен данными с настольным БытСервисом. Пароли и сессии не экспортируются."""

import csv
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction

from .access import make_login
from .catalog import CARDS, SERVICES, name_case
from .models import Backup, Master, Order, Wallet

# Структура прошлой версии нужна для чтения старых .sql и .db.
OLD_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY CHECK(id=1), card VARCHAR(4) NOT NULL,
    daily_limit INTEGER NOT NULL CHECK(daily_limit >= 0)
);
CREATE TABLE IF NOT EXISTS masters (
    id INTEGER PRIMARY KEY, category VARCHAR(60) NOT NULL, name VARCHAR(70) NOT NULL,
    base_price INTEGER NOT NULL CHECK(base_price>0), verified INTEGER NOT NULL CHECK(verified IN (0,1))
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY, master_id INTEGER NOT NULL, description VARCHAR(300) NOT NULL,
    created VARCHAR(19) NOT NULL, status VARCHAR(32) NOT NULL DEFAULT 'Ждём смету',
    labor INTEGER NOT NULL DEFAULT 0, materials INTEGER NOT NULL DEFAULT 0,
    note VARCHAR(300) NOT NULL DEFAULT '', paid_at VARCHAR(19) NOT NULL DEFAULT '',
    paid_card VARCHAR(4) NOT NULL DEFAULT '',
    FOREIGN KEY(master_id) REFERENCES masters(id),
    CHECK(status IN ('Ждём смету','На проверке','Одобрено','Отклонено','Оплачено')),
    CHECK(labor>=0 AND materials>=0 AND (status='Ждём смету' OR labor+materials>0))
);
"""
EXTRA = (
    "dismissed INTEGER NOT NULL DEFAULT 0 CHECK(dismissed IN (0,1))",
    "genitive VARCHAR(100) NOT NULL DEFAULT ''",
)
SCHEMA = OLD_SCHEMA.replace(
    "CHECK(verified IN (0,1))", "CHECK(verified IN (0,1)),\n    " + ", ".join(EXTRA)
)
# Флаг сохраняет факт превышения после исправления отклонённой сметы.
MARKUP = "had_markup INTEGER NOT NULL DEFAULT 0 CHECK(had_markup IN (0,1))"
SCHEMA = SCHEMA.replace("    FOREIGN KEY", "    " + MARKUP + ",\n    FOREIGN KEY")
TABLES = ("settings", "masters", "orders")


def sql_header(version=3):
    layout = SCHEMA if version == 3 else OLD_SCHEMA
    schema = layout.replace(" IF NOT EXISTS", "").replace(
        ");", ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"
    )
    return f"-- BytService {version}\nSET NAMES utf8mb4;\n" + schema + "START TRANSACTION;\n"


def export_sql(db):
    # Формат для phpMyAdmin. Текст в кавычках, числа без кавычек.
    out = StringIO()
    out.write(sql_header())
    writer = csv.writer(out, quotechar="'", quoting=csv.QUOTE_NONNUMERIC, lineterminator=");\n")
    for table in TABLES:
        for record in db.execute(f"SELECT * FROM {table} ORDER BY id"):
            out.write(f"INSERT INTO {table} VALUES (")
            writer.writerow(v.replace("\\", "\\\\") if isinstance(v, str) else v for v in record)
    return (out.getvalue() + "COMMIT;\n").encode()


def read_file(path):
    """Читаем только записи. Команды SQL из импортированного файла не исполняются."""
    if path.suffix.lower() == ".db":
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as src:
            src.execute("PRAGMA trusted_schema=OFF")
            tables = {r[1] for r in src.execute("PRAGMA table_list") if r[2] == "table"}
            if not set(TABLES) <= tables:
                raise ValueError("В файле нет таблиц БытСервиса.")
            src.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 16384)
            return {t: src.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in TABLES}
    text = path.read_text(encoding="utf-8-sig")
    header = sql_header(2) if text.startswith("-- BytService 2") else sql_header()
    if not text.startswith(header) or not text.endswith("COMMIT;\n"):
        raise ValueError("Выберите SQL-файл, экспортированный из этой версии БытСервиса.")
    data = {t: [] for t in TABLES}
    for line in text.removeprefix(header).removesuffix("COMMIT;\n").split("\n"):
        if not line:
            continue
        match = re.fullmatch(r"INSERT INTO (\w+) VALUES \((.*)\);", line)
        if not match or match[1] not in data:
            raise ValueError("Некорректная запись в файле.")
        values = next(csv.reader([match[2]], quotechar="'", strict=True))
        data[match[1]].append([v.replace("\\\\", "\\") for v in values])
    return data


def validate(path):
    rows = read_file(path)
    if rows["masters"] and all(len(r) == 5 for r in rows["masters"]):
        rows["masters"] = [(*r, 0, name_case(str(r[2]))) for r in rows["masters"]]
    if all(len(r) == 10 for r in rows["orders"]):
        rows["orders"] = [(*r, 0) for r in rows["orders"]]
    # Сначала проверяем структуру и связи в памяти. Текущие записи остаются целы при ошибке.
    with closing(sqlite3.connect(":memory:")) as check:
        check.execute("PRAGMA foreign_keys=ON")
        check.executescript(SCHEMA)
        for t in TABLES:
            columns = check.execute(f"PRAGMA table_info({t})").fetchall()
            marks = ",".join("?" for _ in columns)
            check.executemany(f"INSERT INTO {t} VALUES ({marks})", rows[t])
            for record in check.execute(f"SELECT * FROM {t}"):
                for value, col in zip(record, columns):
                    if col[2] == "INTEGER":
                        if type(value) is not int or not 0 <= value <= 2147483647:
                            raise ValueError("Некорректное число в базе.")
                    else:
                        limit = int(col[2].removeprefix("VARCHAR(").removesuffix(")"))
                        if (
                            not isinstance(value, str)
                            or len(value) > limit
                            or re.search(r"[\r\n\x00]", value)
                        ):
                            raise ValueError("Некорректный текст в базе.")
        config = check.execute("SELECT card FROM settings").fetchone()
        if not config or config[0] not in CARDS or not rows["masters"]:
            raise ValueError("Настройки или каталог мастеров не подходят.")
        for _, service, name, price, verified, dismissed, case in check.execute("SELECT * FROM masters"):
            if (
                service not in SERVICES
                or price != SERVICES[service][1] * 100
                or not name.strip()
                or not case.strip()
                or (dismissed and verified)
            ):
                raise ValueError("Проверьте данные мастера.")
        for created, state, paid, card in check.execute(
            "SELECT created,status,paid_at,paid_card FROM orders"
        ):
            datetime.strptime(created, "%Y-%m-%d %H:%M:%S")
            if state == "Оплачено":
                datetime.strptime(paid, "%Y-%m-%d %H:%M:%S")
                if card not in CARDS[1:]:
                    raise ValueError("Неизвестная учебная карта.")
            elif paid or card:
                raise ValueError("У неоплаченной заявки есть данные об оплате.")
        return {t: check.execute(f"SELECT * FROM {t} ORDER BY id").fetchall() for t in TABLES}


def stamp(value):
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else ""


@transaction.atomic
def export_data(fmt):
    """Формируем отдельную базу из трёх таблиц исходного приложения."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "copy.db"
        with closing(sqlite3.connect(path)) as db:
            db.executescript(SCHEMA)
            w = Wallet.objects.get(pk=1)
            db.execute("INSERT INTO settings VALUES (1,?,?)", (w.card, w.daily_limit))
            db.executemany(
                "INSERT INTO masters VALUES (?,?,?,?,?,?,?)",
                Master.objects.values_list(
                    "id", "category", "name", "base_price", "verified", "dismissed", "genitive"
                ),
            )
            db.executemany(
                "INSERT INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    (
                        o.id,
                        o.master_id,
                        o.description,
                        stamp(o.created),
                        o.status,
                        o.labor,
                        o.materials,
                        o.note,
                        stamp(o.paid_at),
                        o.paid_card,
                        o.had_markup,
                    )
                    for o in Order.objects.all()
                ),
            )
            db.commit()
            if fmt == "sql":
                return export_sql(db)
        return path.read_bytes()


def parse_upload(upload):
    suffix = Path(upload.name).suffix.lower()
    if suffix not in (".db", ".sql") or upload.size > 10 * 1024**2:
        raise ValueError("Выберите .db или .sql БытСервиса размером до 10 МБ.")
    with TemporaryDirectory() as folder:
        path = Path(folder) / ("import" + suffix)
        path.write_bytes(upload.read())
        return validate(path)


@transaction.atomic
def replace_data(rows):
    Backup.objects.update_or_create(pk=1, defaults={"data": export_data("db")})
    Order.objects.all().delete()
    _, card, limit = rows["settings"][0]
    Wallet.objects.filter(pk=1).update(card=card, daily_limit=limit)
    # Сохраняем аккаунт только при совпадении идентификатора, имени и специальности.
    incoming = {m[0]: (m[2], m[1]) for m in rows["masters"]}
    for m in Master.objects.select_related("account__user"):
        if incoming.get(m.pk) != (m.name, m.category):
            if hasattr(m, "account"):
                m.account.user.delete()
            m.delete()
    for pk, cat, name, price, verified, dismissed, case in rows["masters"]:
        m, created = Master.objects.update_or_create(
            pk=pk,
            defaults=dict(
                category=cat,
                name=name,
                base_price=price,
                verified=bool(verified),
                dismissed=bool(dismissed),
                genitive=case,
            ),
        )
        if settings.WITH_LOGIN:
            if created or not hasattr(m, "account"):
                make_login(m)
            else:
                User.objects.filter(pk=m.account.user_id).update(is_active=bool(verified))
    Order.objects.bulk_create(
        [
            Order(
                pk=pk,
                master_id=master,
                description=desc,
                created=created,
                status=status,
                labor=labor,
                materials=materials,
                note=note,
                paid_at=paid or None,
                paid_card=card,
                had_markup=bool(markup),
            )
            for pk, master, desc, created, status, labor, materials, note, paid, card, markup in rows[
                "orders"
            ]
        ]
    )
