#!/usr/bin/env python3
"""Reads the analytics events and prints a plain-English report.

Usage:  python3 stats.py [days]      (default 30)
"""
import json, os, sys, time
from collections import Counter, defaultdict

DATA = os.environ.get("DATA_DIR", "/var/lib/soundmedicinehub")
EVENTS, SENT, PENDING = (os.path.join(DATA, d) for d in ("events", "sent", "pending"))
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 30

def load(days):
    rows, now = [], time.time()
    if not os.path.isdir(EVENTS): return rows
    for name in sorted(os.listdir(EVENTS)):
        if not name.endswith(".jsonl"): continue
        day = name[:-6]
        try:
            age = (now - time.mktime(time.strptime(day, "%Y-%m-%d"))) / 86400
        except ValueError:
            continue
        if age > days: continue
        for line in open(os.path.join(EVENTS, name)):
            try:
                r = json.loads(line); r["day"] = day; rows.append(r)
            except Exception: pass
    return rows

rows = load(DAYS)
print(f"\n  SOUND MEDICINE HUB — last {DAYS} days\n  {'='*52}")
if not rows:
    print("\n  No analytics data yet. If the site has just been deployed,")
    print("  give it a day, then run this again.\n")
else:
    by_day = defaultdict(lambda: defaultdict(set))
    for r in rows: by_day[r["day"]][r["t"]].add(r["v"])
    V = lambda t: len({r["v"] for r in rows if r["t"] == t})
    views, reached, started, sent_ = V("view"), V("reached_form"), V("form_start"), V("form_submit")
    books = V("book_submit")
    pct = lambda a, b: f"{a/b*100:5.1f}%" if b else "    — "

    print(f"\n  VISITORS                     {views}")
    print(f"  total pageviews              {sum(1 for r in rows if r['t']=='view')}\n")
    print("  FUNNEL                    people   of visitors")
    print(f"    saw the page            {views:>6}   {pct(views, views)}")
    print(f"    scrolled to the form    {reached:>6}   {pct(reached, views)}")
    print(f"    started filling it in   {started:>6}   {pct(started, views)}")
    print(f"    submitted it            {sent_:>6}   {pct(sent_, views)}")
    print(f"    asked for the book      {books:>6}   {pct(books, views)}")
    if started: print(f"\n  Of those who started the form, {sent_/started*100:.0f}% finished it.")

    refs = Counter(r["r"] for r in rows if r["t"] == "view" and r["r"])
    direct = sum(1 for r in rows if r["t"] == "view" and not r["r"])
    print("\n  WHERE THEY CAME FROM")
    print(f"    {'direct / bookmark / unknown':<34} {direct}")
    for host, n in refs.most_common(10): print(f"    {host:<34} {n}")

    print("\n  BY DAY                 visitors  reached form  submitted")
    for day in sorted(by_day)[-14:]:
        d = by_day[day]
        print(f"    {day}           {len(d['view']):>6}  {len(d['reached_form']):>12}  {len(d['form_submit']):>9}")

n_sent = len(os.listdir(SENT)) if os.path.isdir(SENT) else 0
n_pend = len(os.listdir(PENDING)) if os.path.isdir(PENDING) else 0
print(f"\n  ENQUIRIES STORED (all time)  {n_sent} emailed, {n_pend} waiting to send\n")
