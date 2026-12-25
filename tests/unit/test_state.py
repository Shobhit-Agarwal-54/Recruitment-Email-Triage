from app.state import latest_state


def item(id, event, sent, role="Backend Intern", when=None, extractor="rules"):
    return dict(id=id, thread_key="t", company="Nimbus Labs", role=role, event=event, sent_at_utc=sent,
                extractor=extractor, deadline_utc=when)


def test_cancelled_invite_disappears():
    assert latest_state([item(1, "interview_invite", "1"), item(2, "withdrawn", "2")]) == []


def test_two_roles_stay_apart():
    tasks = latest_state([item(1, "interview_invite", "1"), item(2, "interview_invite", "1", role="Data Intern")])
    assert {t["role"] for t in tasks} == {"Backend Intern", "Data Intern"}


def test_newest_sent_wins_even_if_imported_first():
    tasks = latest_state([item(1, "reschedule", "2", when="new"), item(2, "interview_invite", "1", when="old")])
    assert [t["deadline_utc"] for t in tasks] == ["new"]


def test_reply_without_a_role_uses_the_only_role():
    tasks = latest_state([item(1, "interview_invite", "1"), item(2, "reschedule", "2", role=None, when="new")])
    assert [(t["role"], t["deadline_utc"]) for t in tasks] == [("Backend Intern", "new")]


def test_unclear_cancel_warns_and_does_not_guess():
    tasks = latest_state([item(1, "interview_invite", "1"), item(2, "interview_invite", "1", role="Data Intern"),
                          item(3, "withdrawn", "2", role=None)])
    assert len(tasks) == 2 and all(t["warning"] for t in tasks)


def test_receipt_does_not_replace_invite_and_human_beats_rules():
    tasks = latest_state([item(1, "interview_invite", "1", when="human", extractor="human"),
                          item(2, "interview_invite", "1", when="rules"), item(3, "receipt", "2")])
    assert [t["deadline_utc"] for t in tasks] == ["human"]
