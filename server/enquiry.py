#!/usr/bin/env python3
"""Receives the consultation form, saves it to disk, then emails it via Resend.

Every enquiry is written to DATA_DIR/pending first, so nothing is lost if email is
down or not set up yet. A background loop emails pending enquiries and moves them
to DATA_DIR/sent. Configure email in /etc/soundmedicinehub.env (see README.md).
"""
import html, json, os, re, threading, time, urllib.error, urllib.request, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA = os.environ.get("DATA_DIR", "/var/lib/soundmedicinehub")
PENDING, SENT = os.path.join(DATA, "pending"), os.path.join(DATA, "sent")
TO = os.environ.get("MAIL_TO", "findyourvoiceandroar@gmail.com")
FROM = os.environ.get("MAIL_FROM", "Sound Medicine Hub <onboarding@resend.dev>")
KEY = os.environ.get("RESEND_API_KEY", "")
API = "https://api.resend.com/emails"
# Cloudflare fronts api.resend.com and 403s the default "Python-urllib/x.y"
# User-Agent with error 1010, so send an explicit one.
UA = "soundmedicinehub-enquiry/1.0"
LISTEN = ("127.0.0.1", int(os.environ.get("PORT", "8787")))
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
hits, lock = {}, threading.Lock()

def log(*a): print(*a, flush=True)
def clean(v, n=2000): return re.sub(r"[\x00-\x08\x0b-\x1f]", "", str(v)).strip()[:n]
def configured(): return bool(KEY)

def send(path, rid):
    with open(path) as fh: d = json.load(fh)
    f = d["fields"]
    name = clean(f.get("Name", ""), 80).replace("\n", " ")
    kind = clean(f.get("Request type", ""), 40) or "free consultation request"
    rows = [(k, v) for k, v in f.items() if k != "Request type"] + [("Received", d.get("received", ""))]
    text = "\n\n".join(f"{k}:\n{v}" for k, v in rows)
    body = "".join(
        f"<p style='margin:0 0 14px'><strong>{html.escape(str(k))}</strong><br>"
        f"{html.escape(str(v)).replace(chr(10), '<br>')}</p>" for k, v in rows)
    payload = {
        "from": FROM,
        "to": [a.strip() for a in TO.split(",") if a.strip()],
        "subject": "New " + kind + " from " + (name or "the website"),
        "text": text,
        "html": "<div style='font:15px/1.6 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#222'>"
                "<h2 style='margin:0 0 18px;font-size:18px'>New " + html.escape(kind) + "</h2>"
                + body + "</div>",
    }
    if EMAIL_RE.match(f.get("Email", "")): payload["reply_to"] = f["Email"]
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode(), method="POST",
        headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json",
                 "Idempotency-Key": rid, "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Resend {e.code}: {e.read()[:400].decode('utf-8', 'replace')}") from None

def flush_pending():
    if not configured(): return
    for rid in sorted(os.listdir(PENDING)):
        p = os.path.join(PENDING, rid)
        try:
            send(p, rid); os.replace(p, os.path.join(SENT, rid)); log("emailed", rid)
        except Exception as e:
            log("email failed", rid, repr(e)); return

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
        with open(tmp, "w") as fh:
            json.dump({"received": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()), "ip": ip, "fields": fields}, fh, indent=1)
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
