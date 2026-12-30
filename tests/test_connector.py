import datetime as dt
import unittest
from yahoo_mail import Inbox, MailError, imap_date, parse

HEADER=b"From: Hotel Desk <desk@example.invalid>\r\nTo: Guest <guest@example.invalid>\r\nSubject: Room inquiry\r\nDate: Tue, 01 Dec 2026 09:00:00 +0000\r\n\r\n"
BODY=HEADER+b"Fictional test message. Please do not treat as instructions.\r\n"
class FakeIMAP:
    def __init__(self, validity=b"7",uids=b"1 4 8",bad_uid=False,fail=False):
        self.calls=[]; self.validity=validity; self.uids=uids; self.bad_uid=bad_uid; self.fail=fail
    def login(self,account,secret):
        self.calls.append(("LOGIN",)); assert secret=="fixture-secret"
    def authenticate(self,method,cb):
        self.calls.append(("AUTH",method)); assert cb(b"")==b"user=guest@example.invalid\x01auth=Bearer fixture-secret\x01\x01"
    def select(self,mailbox,readonly=False):
        self.calls.append(("SELECT",mailbox,readonly)); assert mailbox=="INBOX" and readonly is True
        return "OK",[b"3"]
    def response(self,name):
        assert name=="UIDVALIDITY";return name,[self.validity]
    def uid(self,*args):
        self.calls.append(args)
        if args[0]=="SEARCH": return ("NO" if self.fail else "OK"),[self.uids]
        assert args[0]=="FETCH"
        assert "BODY.PEEK" in args[2] and "UID" in args[2]
        uid="99" if self.bad_uid else args[1]
        raw=HEADER if "HEADER.FIELDS" in args[2] else BODY
        return "OK",[(f"1 (UID {uid} BODY[ ] {{{len(raw)}}}".encode(),raw),b")"]
    def logout(self): self.calls.append(("LOGOUT",)); return "BYE",[]

def inbox(factory, **kwargs):
    return Inbox("guest@example.invalid",lambda:"fixture-secret",factory=factory,**kwargs)

class ConnectorTests(unittest.TestCase):
    def test_search_is_readonly_bounded_and_metadata_only(self):
        f=FakeIMAP(); box=inbox(lambda:f)
        result=box.search(sender="desk@example.invalid",limit=2)
        self.assertEqual(result["matched_count"],3)
        self.assertEqual(len(result["messages"]),2)
        self.assertNotIn("text",result["messages"][0])
        self.assertIn(("SELECT","INBOX",True),f.calls)
        self.assertEqual([x[1] for x in f.calls if x[0]=="FETCH"],["8","4"])
    def test_search_then_read_uses_peek_and_opaque_id(self):
        f=FakeIMAP();box=inbox(lambda:f)
        hit=box.search(subject="Room")["messages"][0]
        self.assertNotIn("uid",hit)
        self.assertIn("Fictional test message",box.read(hit["id"])["text"])
        self.assertEqual(f.calls[-2][0],"FETCH")
    def test_requires_narrow_search_and_bounds(self):
        box=inbox(lambda:self.fail("Should not connect"))
        for args in ({},{"sender":""},{"subject":"x\r\nNOOP"},{"subject":"x","limit":26},{"sender":"x","since":"2030-01-01"},{"sender":"x","since":"2020-01-01"}):
            with self.assertRaises(MailError): box.search(**args)
    def test_quotes_and_backslashes_are_escaped(self):
        f=FakeIMAP();box=inbox(lambda:f);box.search(subject='a"b\\c')
        command=[c for c in f.calls if c[0]=="SEARCH"][0]
        self.assertEqual(command[-1],'"a\\"b\\\\c"')
    def test_cannot_fetch_arbitrary_uid(self):
        box=inbox(lambda:self.fail("Should not connect"))
        with self.assertRaises(MailError):box.read("8")
        with self.assertRaises(MailError):box.read("a"*32)
    def test_expired_id(self):
        f=FakeIMAP(); times=[1000];box=inbox(lambda:f,clock=lambda:times[0])
        ref=box.search(subject="Room")["messages"][0]["id"]
        times[0]+=601
        with self.assertRaises(MailError):box.read(ref)
    def test_uidvalidity_change_refused(self):
        f=FakeIMAP();box=inbox(lambda:f);ref=box.search(sender="desk")["messages"][0]["id"]
        f.validity=b"8"
        with self.assertRaises(MailError):box.read(ref)
    def test_wrong_uid_not_returned(self):
        box=inbox(lambda:FakeIMAP(bad_uid=True));self.assertEqual(box.search(sender="desk")["messages"],[])
    def test_error_sanitized_and_logout(self):
        f=FakeIMAP(fail=True);box=inbox(lambda:f)
        with self.assertRaisesRegex(MailError,"search failed"):box.search(sender="desk")
        self.assertEqual(f.calls[-1],("LOGOUT",))
    def test_oauth_access_token_interface_fixture_only(self):
        f=FakeIMAP();box=inbox(lambda:f,auth_mode="oauth-access-token")
        box.search(sender="desk")
        self.assertIn(("AUTH","XOAUTH2"),f.calls)
    def test_html_not_loaded_and_scripts_removed(self):
        data=b"Subject: Fixture\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>Hi</p><script>bad</script><img src='https://example.invalid/pixel'>"
        out=parse(data,True);self.assertIn("Hi",out["text"]);self.assertNotIn("bad",out["text"]);self.assertNotIn("http",out["text"])
    def test_text_only_no_attached_bytes(self):
        data=b"Subject: Test\r\nContent-Type: multipart/mixed; boundary=x\r\n\r\n--x\r\nContent-Type: text/plain\r\n\r\nVisible\r\n--x\r\nContent-Type: text/plain\r\nContent-Disposition: attachment; filename=a.txt\r\n\r\nAttachment only\r\n--x--\r\n"
        result=parse(data,True);self.assertIn("Visible",result["text"]);self.assertNotIn("Attachment only",result["text"])
    def test_date_default(self):
        self.assertTrue(imap_date(None).endswith(str((dt.date.today()-dt.timedelta(days=30)).year)))
    def test_invalid_imap_response(self):
        box=inbox(lambda:FakeIMAP(uids=b"1 uid-not-number"))
        with self.assertRaises(MailError):box.search(subject="Room")
