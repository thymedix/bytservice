"""Локальный запуск без подключения к интернету."""

import os
import socket
import subprocess
import sys
import threading
import time
import venv
import webbrowser
from pathlib import Path

from config.edition import PORT

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
URL = f"http://127.0.0.1:{PORT}/"


def run(*args):
    subprocess.run([str(PYTHON), *args], cwd=ROOT, check=True)


def open_page():
    for _ in range(100):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
                break
        except OSError:
            time.sleep(0.15)
    else:
        return
    webbrowser.open(URL)


def main():
    if sys.version_info < (3, 11):
        sys.exit("Установите Python 3.12 и повторите запуск.")
    if not PYTHON.is_file():
        print("Создаём окружение Python…", flush=True)
        venv.create(ENV, with_pip=True)
    run(
        "-m",
        "pip",
        "install",
        "--no-index",
        "--find-links=wheels",
        "--disable-pip-version-check",
        "--quiet",
        "-r",
        "requirements.txt",
    )
    run("manage.py", "migrate", "--noinput", "--verbosity", "0")
    with socket.socket() as test:
        if test.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"Порт {PORT} уже занят. Проверьте, открыта ли программа по адресу {URL}")
    print(f"БытСервис   {URL}\nОставьте это окно открытым. Для остановки нажмите Ctrl+C.", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Thread(target=open_page, daemon=True).start()
    run("manage.py", "runserver", f"127.0.0.1:{PORT}", "--noreload")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError:
        sys.exit("Проверьте версию Python и убедитесь, что архив распакован целиком.")
