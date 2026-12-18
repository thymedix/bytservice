"""Проверки обеих сборок на отдельной временной базе Django."""

from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from .catalog import SERVICES
from .exchange import parse_upload, validate
from .models import Backup, Master, Order, Wallet


class ServiceTests(TestCase):
    def as_role(self, username):
        if settings.WITH_LOGIN:
            self.client.force_login(User.objects.get(username=username))
        elif username.startswith("master"):
            self.client.post("/master/select/", {"master": int(username[6:]) - 1})

    def act(self, role, pk, action, **data):
        url = f"/{role}/order/{pk}/"
        token = self.client.get(url).context["revision"]
        return self.client.post(url, dict(action=action, revision=token, **data))

    def test_seed_and_home(self):
        self.assertEqual(Master.objects.count(), 5)
        self.assertEqual(Order.objects.count(), 4)
        self.assertRedirects(self.client.get("/"), "/login/" if settings.WITH_LOGIN else "/client/")
        self.assertEqual(User.objects.count(), 8 if settings.WITH_LOGIN else 0)

    def test_order_cycle(self):
        self.as_role("client")
        self.client.post("/client/new/", {"description": SERVICES["Сантехника"][2], "master": "0"})
        o = Order.objects.first()
        self.assertEqual(o.master_id, 0)
        self.as_role("master1")
        self.act("master", o.pk, "bill", labor="1500", materials="105,50", note="Работа")
        o.refresh_from_db()
        self.assertEqual(o.total, 160550)
        self.assertEqual(o.status, Order.REVIEW)
        self.as_role("relative")
        self.act("relative", o.pk, "reject")
        self.as_role("master1")
        self.act("master", o.pk, "bill", labor="1400", materials="60")
        self.as_role("relative")
        self.client.post("/relative/card/", {"card": "7777", "daily_limit": "1"})
        self.assertContains(self.client.get(f"/relative/order/{o.pk}/"), "превышен дневной лимит")
        self.act("relative", o.pk, "approve")
        self.as_role("client")
        self.act("client", o.pk, "pay")
        o.refresh_from_db()
        self.assertTrue(o.had_markup)
        self.assertEqual(o.paid_card, "7777")
        self.assertEqual(o.status, Order.PAID)
        receipt = self.client.get(f"/client/order/{o.pk}/receipt/")
        self.assertIn("1 460 руб.", receipt.content.decode("utf-8-sig"))
        self.assertEqual(self.act("client", o.pk, "pay").status_code, 403)

    def test_no_card_or_approval(self):
        self.as_role("client")
        self.assertEqual(self.act("client", 2, "pay").status_code, 403)
        self.assertEqual(self.act("client", 2, "approve").status_code, 403)
        Wallet.objects.update(card="")
        self.assertEqual(self.act("client", 3, "pay").status_code, 403)
        self.assertEqual(self.client.get("/client/order/3/receipt/").status_code, 404)

    def test_stale_form(self):
        self.as_role("relative")
        path = "/relative/order/2/"
        token = self.client.get(path).context["revision"]
        Order.objects.filter(pk=2).update(labor=400000)
        self.client.post(path, {"action": "approve", "revision": token})
        self.assertEqual(Order.objects.get(pk=2).status, Order.REVIEW)

    def test_active_master_only(self):
        self.as_role("master3")
        self.assertEqual(self.client.get("/master/order/2/").status_code, 404)
        self.assertEqual(self.client.get("/master/order/4/").status_code, 200)
        for labor in ("-10", "9.999", "0", "abc"):
            result = self.act("master", 4, "bill", labor=labor, materials="0")
            self.assertTrue(result.context["bill"].errors)
        self.assertEqual(Order.objects.get(pk=4).status, Order.WAIT)

    def test_staff(self):
        self.as_role("admin")
        self.client.post(
            "/admin/staff/", {"action": "add", "name": "Артём Петров", "category": "Сантехника"}
        )
        m = Master.objects.get(name="Артём Петров")
        self.assertEqual(m.genitive, "Артёма Петрова")
        for action in ["block", "enable", "block", "dismiss"]:
            self.client.post("/admin/staff/", {"action": action, "master": m.pk})
            m.refresh_from_db()
            self.assertEqual(m.verified, action == "enable")
            if settings.WITH_LOGIN:
                self.assertEqual(m.account.user.is_active, m.verified)
        self.assertTrue(m.dismissed)

    def test_free_text_and_filter(self):
        self.as_role("client")
        self.client.post("/client/new/", {"description": "Собрать полку"})
        self.assertEqual(Order.objects.first().master.category, "Помощь по дому")
        result = self.client.get("/client/?filter=paid")
        self.assertEqual(len(result.context["orders"]), 1)
        self.assertNotContains(result, "Собрать полку")

    def test_round_trip(self):
        self.as_role("admin")
        expected = validate(Path(settings.BASE_DIR) / "example/bytservice_demo.db")
        for suffix in ["db", "sql"]:
            result = self.client.get(f"/admin/export/{suffix}/")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(expected, parse_upload(SimpleUploadedFile("test." + suffix, result.content)))
            self.assertNotIn(b"auth_user", result.content)
            Order.objects.filter(pk=4).delete()
            self.client.post(
                "/admin/database/",
                {"file": SimpleUploadedFile("copy." + suffix, result.content), "confirm": "on"},
            )
            self.assertEqual(Order.objects.count(), 4)
            before = self.client.get("/admin/export/backup/")
            self.assertEqual(len(parse_upload(SimpleUploadedFile("old.db", before.content))["orders"]), 3)

    def test_invalid_import(self):
        self.as_role("admin")
        for name in ("broken.db", "broken.sql"):
            self.client.post(
                "/admin/database/", {"file": SimpleUploadedFile(name, b"wrong"), "confirm": "on"}
            )
        self.assertFalse(Backup.objects.exists())
        self.assertEqual(Order.objects.count(), 4)

    def test_blocked_master(self):
        self.as_role("admin")
        self.client.post("/admin/staff/", {"master": 1, "action": "block"})
        self.as_role("relative")
        self.assertEqual(self.act("relative", 2, "approve").status_code, 403)

    def test_permissions(self):
        if not settings.WITH_LOGIN:
            for role in ["client", "master", "relative", "admin"]:
                self.assertContains(self.client.get(f"/{role}/"), "Выбор роли")
            self.client.post("/master/select/", {"master": 2})
            self.assertContains(self.client.get("/master/"), "Сломался замок")
            self.assertNotContains(self.client.get("/master/"), "Не горит свет")
            return
        self.assertRedirects(self.client.get("/admin/"), "/login/")
        self.assertTrue(self.client.login(username="master1", password="Master-1001"))
        for path in ["/admin/", "/client/", "/relative/", "/admin/export/db/", "/admin/staff/"]:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post("/master/select/", {"master": 2}).status_code, 403)
        admin = Client()
        admin.force_login(User.objects.get(username="admin"))
        admin.post("/admin/staff/", {"action": "block", "master": 0})
        self.assertRedirects(self.client.get("/master/"), "/login/")
        self.assertFalse(self.client.login(username="master1", password="Master-1001"))
