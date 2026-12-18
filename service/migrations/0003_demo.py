"""Начальные данные из example/bytservice_demo.db."""
from django.db import migrations
from django.conf import settings
from django.contrib.auth.hashers import make_password

MASTERS = [
    (0, 'Сантехника', 'Сергей Волков', 150000, 1, 0, 'Сергея Волкова'),
    (1, 'Электрика', 'Андрей Соколов', 120000, 1, 0, 'Андрея Соколова'),
    (2, 'Двери и замки', 'Михаил Орлов', 140000, 1, 0, 'Михаила Орлова'),
    (3, 'Доставка', 'Ирина Морозова', 70000, 1, 0, 'Ирины Морозовой'),
    (4, 'Помощь по дому', 'Ольга Лебедева', 100000, 1, 0, 'Ольги Лебедевой'),
]
ORDERS = [
    (1, 3, 'Нужно доставить продукты из магазина', '2026-12-15 12:12:51', 'Оплачено', 70000, 0, 'Доставка до квартиры', '2026-12-15 12:12:52', '4242', 0),
    (2, 1, 'Не горит свет в коридоре', '2026-12-15 12:12:53', 'На проверке', 100000, 35000, 'Замена лампы и патрона', '', '', 1),
    (3, 4, 'Помогите собрать шкаф в прихожей', '2026-12-15 12:12:53', 'Одобрено', 85000, 0, 'Сборка шкафа', '', '', 0),
    (4, 2, 'Сломался замок на входной двери', '2026-12-15 12:12:54', 'Ждём смету', 0, 0, '', '', '', 0),
]


def seed(apps, schema_editor):
    Master = apps.get_model("service", "Master")
    Order = apps.get_model("service", "Order")
    Account = apps.get_model("service", "Account")
    Wallet = apps.get_model("service", "Wallet")
    User = apps.get_model("auth", "User")
    Wallet.objects.create(pk=1, card="4242", daily_limit=250000)
    for row in MASTERS:
        Master.objects.create(**dict(zip(
            ("id", "category", "name", "base_price", "verified", "dismissed", "genitive"), row)))
    for row in ORDERS:
        values = dict(zip(("id", "master_id", "description", "created", "status",
                          "labor", "materials", "note", "paid_at", "paid_card", "had_markup"), row))
        values["paid_at"] = values["paid_at"] or None
        Order.objects.create(**values)
    if settings.WITH_LOGIN:
        for role, password in [("admin", "Admin-2026"), ("relative", "Family-2026"), ("client", "Client-2026")]:
            user = User.objects.create(username=role, password=make_password(password))
            Account.objects.create(role=role, user=user)
        for master in Master.objects.all():
            num = master.id + 1
            user = User.objects.create(username=f"master{num}", password=make_password(f"Master-100{num}"))
            Account.objects.create(role="master", master=master, user=user)


class Migration(migrations.Migration):
    dependencies = [("service", "0002_backup"), ("auth", "0012_alter_user_first_name_max_length")]
    operations = [migrations.RunPython(seed)]
