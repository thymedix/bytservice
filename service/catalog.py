"""Справочник БытСервиса. Все суммы в базе хранятся в копейках."""

import re
from decimal import Decimal

ROLES = {"client": "Клиент", "master": "Мастер", "relative": "Родственник", "admin": "Администратор"}
CARDS = ("", "4242", "1234", "7777")
# Услуга, значок, ориентир в рублях, пример, мастер и имя для заголовка.
SERVICES = {
    "Сантехника": ("water", 1500, "Течёт кран на кухне", "Сергей Волков", "Сергея Волкова"),
    "Электрика": ("power", 1200, "Не горит свет в коридоре", "Андрей Соколов", "Андрея Соколова"),
    "Двери и замки": ("locks", 1400, "Сломался замок на входной двери", "Михаил Орлов", "Михаила Орлова"),
    "Доставка": (
        "delivery",
        700,
        "Нужно доставить продукты из магазина",
        "Ирина Морозова",
        "Ирины Морозовой",
    ),
    "Помощь по дому": ("home", 1000, "Помогите вымыть окна", "Ольга Лебедева", "Ольги Лебедевой"),
}
UNIVERSAL = "Помощь по дому"


def name_case(name):
    """Подсказку для заголовка администратор может исправить перед сохранением."""

    def decline(word, surname):
        if surname and word.endswith(("ова", "ева", "ина")):
            return word[:-1] + "ой"
        if surname and word.endswith("ая"):
            return word[:-2] + "ой"
        if word.endswith("ий") and surname:
            return word[:-2] + "ого"
        if word.endswith("ия"):
            return word[:-1] + "и"
        if word.endswith(("й", "ь")):
            return word[:-1] + "я"
        if word.endswith("я"):
            return word[:-1] + "и"
        if word.endswith("а"):
            return word[:-1] + ("и" if word[-2:-1] in "гкхжчшщ" else "ы")
        if word[-1] in "бвгджзклмнпрстфхцчшщ":
            return word + "а"
        return word

    return " ".join(decline(w, i > 0) for i, w in enumerate(name.split()))


def kopecks(text):
    value = text.strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,7}(\.[0-9]{1,2})?", value):
        raise ValueError("Введите сумму от 0 до 9 999 999,99 руб.")
    return int(Decimal(value) * 100)


def rub(amount):
    return f"{amount / 100:,.2f}".replace(",", " ").replace(".", ",").removesuffix(",00") + " руб."


def amount_text(amount):
    return rub(amount).removesuffix(" руб.").replace(" ", "")
