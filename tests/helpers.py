from email.message import EmailMessage


def make_eml(body, *, id="a@x", subject="Backend Intern at Nimbus Labs", sender="Nimbus Labs Careers <c@nimbus.example>",
             date="Mon, 21 Dec 2026 10:00:00 +0530", refs=()):
    m = EmailMessage()
    m["From"], m["Subject"] = sender, subject
    if date:
        m["Date"] = date
    if id:
        m["Message-ID"] = f"<{id}>"
    if refs:
        m["References"] = " ".join(f"<{r}>" for r in refs)
    m.set_content(body)
    return m.as_bytes()


INVITE = "Please pick a slot by 5 pm IST on 28 December 2026."
MOVED = "We need to reschedule. The new time is 3 pm IST on 4 January 2027."
