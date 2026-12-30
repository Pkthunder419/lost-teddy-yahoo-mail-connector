"""Read-only, local Yahoo IMAP adapter. No sync, write, or SMTP endpoints."""
from __future__ import annotations
import contextlib
import datetime as dt
import email
from email import policy
from html.parser import HTMLParser
import imaplib
import re
import ssl
import threading
import time
import secrets
import unicodedata
from dataclasses import dataclass
from typing import Callable

HOST = "imap.mail.yahoo.com"
PORT = 993
MAX_RESULTS = 25
MAX_BYTES = 128_000
MAX_TEXT = 12_000
MAX_HEADER = 8_192
MONTHS = ("Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec")

class MailError(Exception):
    """Sanitized failures; never forward raw server errors or credentials."""

def clean(value: str, limit: int) -> str:
    return "".join(c for c in str(value) if c in "\t\n" or not unicodedata.category(c).startswith("C"))[:limit]

def validate_search(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 120 or not value.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise MailError(f"Invalid {label}; use 1-120 printable ASCII characters.")
    return value.strip()

def quote(value: str) -> str:
    return '"' + value.replace("\\","\\\\").replace('"','\\"') + '"'

def imap_date(s: str | None) -> str:
    if s is None:
        d = dt.date.today() - dt.timedelta(days=30)
    else:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",s): raise ValueError
            d = dt.date.fromisoformat(s)
        except (TypeError, ValueError):
            raise MailError("Use YYYY-MM-DD for since.") from None
    if d < dt.date.today() - dt.timedelta(days=366) or d > dt.date.today():
        raise MailError("Choose a date in the past year.")
    return f"{d.day:02d}-{MONTHS[d.month-1]}-{d.year:04d}"

class HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks = []
        self.hidden = 0
    def handle_starttag(self,tag,attrs):
        if tag in {"script","style","template"}: self.hidden += 1
        if tag in {"p","div","br","li","tr"} and not self.hidden: self.chunks.append("\n")
    def handle_endtag(self,tag):
        if tag in {"script","style","template"}: self.hidden = max(0,self.hidden-1)
    def handle_data(self,data):
        if not self.hidden: self.chunks.append(data)

def parse(raw: bytes, include_body: bool) -> dict:
    msg = email.message_from_bytes(raw, policy=policy.default)
    headers = {key:clean(msg.get(key, ""), 500) for key in ("From","To","Subject","Date")}
    result = {"headers":headers,"untrusted_email_content":True}
    if include_body:
        part = msg.get_body(preferencelist=("plain","html"))
        if part is None or part.get_content_disposition() == "attachment":
            result["text"] = ""
        else:
            try:
                content = part.get_content()
            except (LookupError, UnicodeError, ValueError):
                content = ""
            if not isinstance(content,str): content = ""
            if part.get_content_type()=="text/html":
                h=HTMLText(); h.feed(content); content="".join(h.chunks)
            result["text"]=clean(content,MAX_TEXT)
        result["body_is_excerpt"] = True
    return result

def literal(rows, uid: str, cap: int) -> bytes:
    for row in rows or []:
        if isinstance(row,tuple) and len(row)==2 and isinstance(row[0],bytes) and isinstance(row[1],bytes):
            meta,body=row
            m=re.search(rb"\bUID ([0-9]+)\b",meta)
            if m and m.group(1).decode()==uid and len(body)<=cap:
                return body
    raise MailError("Message unavailable or response exceeded the expected limit.")

@dataclass(frozen=True)
class Ref:
    validity: str
    uid: str
    expires: float

class Inbox:
    def __init__(self, account: str, secret_reader: Callable[[],str], auth_mode: str = "app-password", factory=None, clock=time.monotonic):
        if not re.fullmatch(r"[^\s@\x00-\x1f]+@[^\s@\x00-\x1f]+",account or ""):
            raise MailError("Configure an authorized mailbox address locally.")
        if auth_mode not in {"app-password","oauth-access-token"}:
            raise MailError("Unsupported authentication mode.")
        self.account=account
        self.secret_reader=secret_reader
        self.auth_mode=auth_mode
        self.factory=factory or (lambda:imaplib.IMAP4_SSL(HOST,PORT,ssl_context=ssl.create_default_context(),timeout=15))
        self.clock=clock
        self.refs:dict[str,Ref]={}
        self.lock=threading.Lock()
    @contextlib.contextmanager
    def mailbox(self):
        c=None
        try:
            c=self.factory()
            secret=self.secret_reader()
            if not secret or any(x in secret for x in ("\r","\n","\x00","\x01")):
                raise MailError("Local credential is unavailable or invalid.")
            if self.auth_mode=="app-password":
                c.login(self.account,secret)
            else:
                c.authenticate("XOAUTH2",lambda challenge: (f"user={self.account}\x01auth=Bearer {secret}\x01\x01").encode() if not challenge else b"")
            status,_=c.select("INBOX",readonly=True)
            if status!="OK": raise MailError("Read-only mailbox selection failed.")
            _,values=c.response("UIDVALIDITY")
            if len(values or [])!=1 or not isinstance(values[0],bytes) or not re.fullmatch(rb"[0-9]+",values[0]):
                raise MailError("Inbox identity could not be verified.")
            yield c,values[0].decode()
        except MailError:
            raise
        except (imaplib.IMAP4.error,OSError,ValueError):
            raise MailError("Yahoo connection or read failed. Verify local authorization and try again.") from None
        finally:
            if c:
                try: c.logout()
                except (imaplib.IMAP4.error,OSError): pass
    def search(self, sender: str|None=None, subject: str|None=None, since: str|None=None, limit:int=10):
        if sender is None and subject is None: raise MailError("Specify a sender or subject.")
        if type(limit) is not int or not 1<=limit<=MAX_RESULTS: raise MailError("Limit must be 1-25.")
        date=imap_date(since)
        criteria=["SINCE",date]
        if sender is not None: criteria.extend(["FROM",quote(validate_search(sender,"sender"))])
        if subject is not None: criteria.extend(["SUBJECT",quote(validate_search(subject,"subject"))])
        hits=[]
        with self.lock,self.mailbox() as (c,validity):
            now=self.clock()
            self.refs={k:r for k,r in self.refs.items() if r.expires>now}
            status,rows=c.uid("SEARCH",None,*criteria)
            if status!="OK": raise MailError("Yahoo search failed.")
            raw=rows[0] if rows else b""
            if raw is None: raw=b""
            if not isinstance(raw,bytes) or len(raw)>2_000_000 or any(not i.isdigit() for i in raw.split()):
                raise MailError("Unexpected search response.")
            ids=sorted(set(raw.split()),key=int,reverse=True)[:limit]
            for uid_bytes in ids:
                uid=uid_bytes.decode()
                status,data=c.uid("FETCH",uid,f"(UID BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE)]<0.{MAX_HEADER}>)")
                if status!="OK": continue
                try: item=parse(literal(data,uid,MAX_HEADER),False)
                except MailError: continue
                # At most 250 recently returned references in this process; IDs cannot reveal or select mailbox data directly.
                while len(self.refs)>=250: self.refs.pop(next(iter(self.refs)))
                ref=secrets.token_urlsafe(24); self.refs[ref]=Ref(validity,uid,now+600)
                hits.append({"id":ref,**item})
            return {"messages":hits,"matched_count":len(set(raw.split())),"coverage":"INBOX only; newest UID first; metadata only","untrusted_email_content":True}
    def read(self, id: str):
        if not isinstance(id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",id):
            raise MailError("Use an ID returned by search.")
        with self.lock:
            ref=self.refs.get(id)
            if not ref or ref.expires<=self.clock(): raise MailError("Search again; reference missing or expired.")
            with self.mailbox() as (c,validity):
                if validity!=ref.validity:
                    self.refs.pop(id,None); raise MailError("Mailbox identity changed; search again.")
                status,rows=c.uid("FETCH",ref.uid,f"(UID BODY.PEEK[]<0.{MAX_BYTES}>)")
                if status!="OK": raise MailError("Message read failed.")
                return {"id":id,**parse(literal(rows,ref.uid,MAX_BYTES),True),"coverage":"Bounded excerpt; no attachment bytes, remote images, or link fetching."}
