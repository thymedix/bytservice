-- BytService 3
SET NAMES utf8mb4;

CREATE TABLE settings (
    id INTEGER PRIMARY KEY CHECK(id=1), card VARCHAR(4) NOT NULL,
    daily_limit INTEGER NOT NULL CHECK(daily_limit >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE masters (
    id INTEGER PRIMARY KEY, category VARCHAR(60) NOT NULL, name VARCHAR(70) NOT NULL,
    base_price INTEGER NOT NULL CHECK(base_price>0), verified INTEGER NOT NULL CHECK(verified IN (0,1)),
    dismissed INTEGER NOT NULL DEFAULT 0 CHECK(dismissed IN (0,1)), genitive VARCHAR(100) NOT NULL DEFAULT ''
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE orders (
    id INTEGER PRIMARY KEY, master_id INTEGER NOT NULL, description VARCHAR(300) NOT NULL,
    created VARCHAR(19) NOT NULL, status VARCHAR(32) NOT NULL DEFAULT 'Ждём смету',
    labor INTEGER NOT NULL DEFAULT 0, materials INTEGER NOT NULL DEFAULT 0,
    note VARCHAR(300) NOT NULL DEFAULT '', paid_at VARCHAR(19) NOT NULL DEFAULT '',
    paid_card VARCHAR(4) NOT NULL DEFAULT '',
    had_markup INTEGER NOT NULL DEFAULT 0 CHECK(had_markup IN (0,1)),
    FOREIGN KEY(master_id) REFERENCES masters(id),
    CHECK(status IN ('Ждём смету','На проверке','Одобрено','Отклонено','Оплачено')),
    CHECK(labor>=0 AND materials>=0 AND (status='Ждём смету' OR labor+materials>0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
START TRANSACTION;
INSERT INTO settings VALUES (1,'4242',250000);
INSERT INTO masters VALUES (0,'Сантехника','Сергей Волков',150000,1,0,'Сергея Волкова');
INSERT INTO masters VALUES (1,'Электрика','Андрей Соколов',120000,1,0,'Андрея Соколова');
INSERT INTO masters VALUES (2,'Двери и замки','Михаил Орлов',140000,1,0,'Михаила Орлова');
INSERT INTO masters VALUES (3,'Доставка','Ирина Морозова',70000,1,0,'Ирины Морозовой');
INSERT INTO masters VALUES (4,'Помощь по дому','Ольга Лебедева',100000,1,0,'Ольги Лебедевой');
INSERT INTO orders VALUES (1,3,'Нужно доставить продукты из магазина','2026-12-15 12:12:51','Оплачено',70000,0,'Доставка до квартиры','2026-12-15 12:12:52','4242',0);
INSERT INTO orders VALUES (2,1,'Не горит свет в коридоре','2026-12-15 12:12:53','На проверке',100000,35000,'Замена лампы и патрона','','',1);
INSERT INTO orders VALUES (3,4,'Помогите собрать шкаф в прихожей','2026-12-15 12:12:53','Одобрено',85000,0,'Сборка шкафа','','',0);
INSERT INTO orders VALUES (4,2,'Сломался замок на входной двери','2026-12-15 12:12:54','Ждём смету',0,0,'','','',0);
COMMIT;
