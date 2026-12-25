import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect

from app.rules import RulesExtractor
from app.web import create_app
from tests.helpers import INVITE, MOVED, make_eml


@pytest.fixture
def site(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(tmp_path / "t.db", RulesExtractor()), port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(5)


def test_reschedule_shows_only_the_latest_time(page, site, tmp_path):
    (tmp_path / "1.eml").write_bytes(make_eml(INVITE))
    (tmp_path / "2.eml").write_bytes(make_eml("Thank you for applying.", id="b@x", refs=["a@x"]))
    (tmp_path / "3.eml").write_bytes(make_eml(MOVED, id="c@x", refs=["a@x", "b@x"], date="Tue, 22 Dec 2026 10:00:00 +0530"))
    page.goto(site)
    page.set_input_files("input[type=file]", [tmp_path / "1.eml", tmp_path / "2.eml"])
    page.click("text=Upload")
    expect(page.locator(".when")).to_have_text(["28 Dec 2026, 5:00 pm IST"])
    page.set_input_files("input[type=file]", tmp_path / "3.eml")
    page.click("text=Upload")
    page.reload()
    expect(page.locator(".when")).to_have_text(["4 Jan 2027, 3:00 pm IST"])
    page.click("text=See the email")
    expect(page.locator("mark")).to_have_text("The new time is 3 pm IST on 4 January 2027.")
