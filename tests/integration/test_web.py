import pytest
from fastapi.testclient import TestClient

from app.rules import RulesExtractor
from app.web import create_app
from tests.helpers import INVITE, make_eml


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "t.db", RulesExtractor()))


def upload(client, raw, name="a.eml"):
    return client.post("/upload", files=[("files", (name, raw))])


def test_upload_and_highlight(client):
    assert "28 Dec 2026, 5:00 pm IST" in upload(client, make_eml(INVITE)).text
    assert f"<mark>{INVITE}</mark>" in client.get("/messages/1").text


def test_fix_in_review_becomes_a_task(client):
    quote = "Please pick a slot by 5 pm on 30 December 2026."
    upload(client, make_eml(quote, date="Mon, 21 Dec 2026 10:00:00 +0000"))
    form = dict(action="save", company="Nimbus Labs", role="Backend Intern", event="interview_invite",
                deadline_ist="2026-12-30T17:00", quote="made up")
    assert "copied exactly" in client.post("/review/1", data=form).text
    assert "Nothing to review" in client.post("/review/1", data={**form, "quote": quote}).text
    assert "30 Dec 2026, 5:00 pm IST" in client.get("/").text
    assert client.post("/review/1", data=form).status_code == 404


def test_marking_wrong_moves_it_to_review(client):
    upload(client, make_eml(INVITE))
    assert "You marked this as wrong" in client.post("/items/1/wrong").text
    assert "No tasks yet" in client.get("/").text
    client.post("/review/1", data={"action": "dismiss"})
    assert "No tasks yet" in client.get("/").text


def test_email_html_is_not_run(client):
    upload(client, make_eml("<script>alert(1)</script> " + INVITE))
    for path in ("/", "/review", "/messages/1"):
        assert "<script>" not in client.get(path).text


def test_other_sites_and_other_files_are_refused(client):
    assert client.post("/items/1/wrong", headers={"origin": "http://evil.example"}).status_code == 403
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400
    assert "Not imported: a.txt" in upload(client, b"hi", "a.txt").text
