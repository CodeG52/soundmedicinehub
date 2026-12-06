#!/usr/bin/env python3
"""Receives the consultation form, saves it to disk, then emails it.

Every enquiry is written to DATA_DIR/pending first, so nothing is lost if email is
down or not set up yet. A background loop emails pending enquiries and moves them
to DATA_DIR/sent. Configure email in /etc/soundmedicinehub.env (see README.md).
"""
import json, os, re, smtplib, ssl, threading, time, uuid
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = os.environ.get("DATA_DIR", "/var/lib/soundmedicinehub")
PENDING, SENT = os.path.join(DATA, "pending"), os.path.join(DATA, "sent")
TO = os.environ.get("MAIL_TO", "findyourvoiceandroar@gmail.com")
HOST, PORT = os.environ.get("SMTP_HOST", ""), int(os.environ.get("SMTP_PORT", "465"))
USER, PASS = os.environ.get("SMTP_USER", ""), os.environ.get("SMTP_PASS", "")
FROM = os.environ.get("MAIL_FROM", USER)
LISTEN = ("127.0.0.1", int(os.environ.get("PORT", "8787")))
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
hits, lock = {}, threading.Lock()

def log(*a): print(*a, flush=True)
def clean(v, n=2000): return re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(v)).strip()[:n]
def configured(): return bool(HOST and USER and PASS and FROM)

def send(path):
    with open(path) as f: d = json.load(f)
    f = d["fields"]
    m = EmailMessage()
    m["Subject"] = "New free consultation request from " + clean(f.get("Name", ""), 80).replace("\n", " ")
    m["From"], m["To"], m["Reply-To"] = FROM, TO, f.get("Email", FROM)
    m.set_content("\n\n".join(f"{k}:\n{v}" for k, v in f.items()) + f"\n\nReceived {d['received']}")
    if PORT == 465:
        with smtplib.SMTP_SSL(HOST, PORT, context=ssl.create_default_context(), timeout=30) as s:
            s.login(USER, PASS); s.send_message(m)
    else:
        with smtplib.SMTP(HOST, PORT, timeout=30) as s:
            s.starttls(context=ssl.create_default_context()); s.login(USER, PASS); s.send_message(m)

def flush_pending():
    if not configured(): return
    for name in sorted(os.listdir(PENDING)):
        p = os.path.join(PENDING, name)
        try:
            send(p); os.replace(p, os.path.join(SENT, name)); log("emailed", name)
        except Exception as e:
            log("email failed", name, repr(e)); return

def loop():
    while True:
        flush_pending(); time.sleep(120)

class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        if self.path != "/api/enquiry": return self.reply(404, {"ok": False})
        ip = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
        now = time.time()
        with lock:
            recent = [t for t in hits.get(ip, []) if now - t < 600]
            if len(recent) >= 5: return self.reply(429, {"ok": False, "error": "Too many requests"})
            hits[ip] = recent + [now]
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if n <= 0 or n > 20000: raise ValueError
            body = json.loads(self.rfile.read(n))
            assert isinstance(body, dict)
        except Exception:
            return self.reply(400, {"ok": False, "error": "Bad request"})
        if clean(body.get("_honey", "")): return self.reply(200, {"ok": True})  # bot
        fields = {clean(k, 80): clean(v) for k, v in body.items() if not str(k).startswith("_")}
        if not fields.get("Name") or not EMAIL_RE.match(fields.get("Email", "")):
            return self.reply(400, {"ok": False, "error": "Name and a valid email are required"})
        rid = time.strftime("%Y%m%d-%H%M%S-", time.gmtime()) + uuid.uuid4().hex[:6] + ".json"
        tmp = os.path.join(DATA, rid + ".tmp")
        with open(tmp, "w") as f:
            json.dump({"received": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), "ip": ip, "fields": fields}, f, indent=1)
        os.replace(tmp, os.path.join(PENDING, rid))
        log("saved", rid)
        threading.Thread(target=flush_pending, daemon=True).start()
        self.reply(200, {"ok": True})
    def log_message(self, *a): pass

if __name__ == "__main__":
    os.makedirs(PENDING, exist_ok=True); os.makedirs(SENT, exist_ok=True)
    log("listening", LISTEN, "email configured:", configured())
    threading.Thread(target=loop, daemon=True).start()
    ThreadingHTTPServer(LISTEN, H).serve_forever()
