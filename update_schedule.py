import re, json, html, sys, datetime, urllib.request
UA = {"User-Agent": "Mozilla/5.0 (compatible; ftmo-hours-bot)"}
MON = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
DATE = re.compile(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4})")

def get(u):
    return urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read().decode("utf-8", "ignore")

def to_text(h):
    h = re.sub(r"<(script|style).*?</\1>", "", h, flags=re.S)
    h = re.sub(r"</?(br|p|li|h\d|div|ul)[^>]*>", "\n", h)
    return html.unescape(re.sub(r"<[^>]+>", "", h)).replace("**", "")

def parse(t):
    out, cur, warns = [], None, []
    for line in t.split("\n"):
        s = line.strip(" \t-•*")
        m = DATE.search(s)
        if m and s.endswith(":") and len(s) < 70:
            cur = "%s-%02d-%02d" % (m[3], MON[m[2]], int(m[1])); continue
        if not cur: continue
        syms = []
        if re.search(r"Metals|XAUUSD|\bXAU", s): syms.append("XAUUSD")
        if "GER40" in s: syms.append("GER40")
        closed = re.search(r"closed (for the )?whole day", s, re.I)
        early = re.search(r"close early at (\d{1,2}:\d{2})", s)
        late = re.search(r"open late at (\d{1,2}:\d{2})", s)
        if syms and re.search(r"early|late|clos|open|halt|break|maint", s, re.I) and not (closed or early or late):
            warns.append(dict(date=cur, text=s[:140]))
        for sy in syms:
            if closed: out.append(dict(date=cur, sym=sy, type="closed", time=""))
            if early: out.append(dict(date=cur, sym=sy, type="early", time=early[1].zfill(5)))
            if late: out.append(dict(date=cur, sym=sy, type="late", time=late[1].zfill(5)))
    return out, warns

SYM_RX = ((re.compile(r"Metals|XAUUSD|\bXAU|Gold", re.I), "XAUUSD"), (re.compile(r"GER40|DAX", re.I), "GER40"))
HDR_DATE = re.compile(r"(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\.?(?:\s+(\d{4}))?", re.I)

def cells(row):
    return [html.unescape(re.sub(r"<[^>]+>", " ", c)).replace("\xa0", " ").strip()
            for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, flags=re.S | re.I)]

def col_date(h, pub):
    """'Fri 1 Jan' -> ISO date; the year is taken from the update's publication date."""
    m = HDR_DATE.search(h)
    if not m: return None
    mon = MON[m[2][:3].title()]
    if m[3]: return "%s-%02d-%02d" % (m[3], mon, int(m[1]))
    best = None
    for y in (pub.year - 1, pub.year, pub.year + 1):
        try: d = datetime.date(y, mon, int(m[1]))
        except ValueError: continue
        if best is None or abs((d - pub).days) < abs((best - pub).days): best = d
    return best.isoformat() if best else None

def cell_changes(txt):
    """'Closed' / 'Close early at 20:45' / 'Open late at 16:35 and close early at 20:05'."""
    out = []
    late = re.search(r"open(?:s|ing)? late at (\d{1,2}:\d{2})", txt, re.I)
    early = re.search(r"clos(?:e|es|ing) early at (\d{1,2}:\d{2})", txt, re.I)
    if late: out.append(("late", late[1].zfill(5)))
    if early: out.append(("early", early[1].zfill(5)))
    if not out and re.fullmatch(r"(market )?closed( (for the )?whole day| all day)?\.?", txt.strip(), re.I):
        out.append(("closed", ""))
    return out

def parse_tables(h, pub):
    """FTMO holiday table: rows = symbols, columns = dates."""
    out, warns = [], []
    for tb in re.findall(r"<table.*?</table>", h, flags=re.S | re.I):
        rows = [cells(r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, flags=re.S | re.I)]
        if not rows: continue
        dates = [col_date(c, pub) for c in rows[0]]
        if sum(1 for d in dates if d) < 1: continue
        for r in rows[1:]:
            if not r: continue
            syms = [sy for rx, sy in SYM_RX if rx.search(r[0])]
            for sy in syms:
                for i, c in enumerate(r[1:], 1):
                    d = dates[i] if i < len(dates) else None
                    if not d or not c: continue
                    ch = cell_changes(c)
                    if not ch: warns.append(dict(date=d, text="%s: %s" % (r[0], c[:120])))
                    for typ, t in ch: out.append(dict(date=d, sym=sy, type=typ, time=t))
    return out, warns

def pub_date(h, url=""):
    m = re.search(r"Trading Update \| (\d{1,2} \w{3} \d{4})", h) or re.search(r"trading-update-(\d{1,2})-(\w{3})-(\d{4})", url)
    try:
        if m and m.lastindex == 3: return datetime.date(int(m[3]), MON[m[2].title()], int(m[1]))
        if m: return datetime.datetime.strptime(m[1], "%d %b %Y").date()
    except Exception: pass
    return datetime.date.today()

DAYLINE = re.compile(r"^((?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*,?\s+)?\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{4}"
                     r"(?:\s*(?:,|and|&)\s*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*,?\s+)?\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{4})*)\s*:\s*(.+)$")
EVENT = re.compile(r"(closed (?:for the )?whole day|clos(?:e|es|ing) early at (\d{1,2}:\d{2})|open(?:s|ing)? late at (\d{1,2}:\d{2})|\bat (\d{1,2}:\d{2}))", re.I)

def parse_daylines(t):
    """'Thursday, 24 Dec 2026: ... GER40.cash ... are closed whole day.' (one line per day)."""
    out = []
    for line in t.split("\n"):
        m = DAYLINE.match(line.strip(" \t-•*"))
        if not m: continue
        dates = ["%s-%02d-%02d" % (d[2], MON[d[1]], int(d[0])) for d in re.findall(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* (\d{4})", m[1])]
        for sent in re.split(r"(?<=\.)\s+", m[2]):
            for rx, sy in SYM_RX:
                sm = rx.search(sent)
                if not sm: continue
                last = None
                for e in EVENT.finditer(sent, sm.end()):
                    if e[4] and last: typ, tt = last, e[4]           # "... open late at 02:20 and UK100.cash at 03:05"
                    elif e[2]: typ, tt = "early", e[2]
                    elif e[3]: typ, tt = "late", e[3]
                    elif not e[4]: typ, tt = "closed", ""
                    else: continue
                    last = typ
                    for d in dates: out.append(dict(date=d, sym=sy, type=typ, time=tt.zfill(5) if tt else ""))
                    break
    return out

def parse_page(h, url=""):
    """Table first (FTMO's holiday format since Dec 2026); text bullets as before for the rest."""
    tbl, tw = parse_tables(h, pub_date(h, url))
    plain = to_text(re.sub(r"<table.*?</table>", "\n", h, flags=re.S | re.I))
    txt, w = parse(plain)
    have_t = {(o["date"], o["sym"]) for o in txt}
    txt += [o for o in parse_daylines(plain) if (o["date"], o["sym"]) not in have_t]
    have = {(o["date"], o["sym"]) for o in tbl}
    return [o for o in txt if (o["date"], o["sym"]) not in have] + tbl, w + tw

FF = ("https://nfs.faireconomy.media/ff_calendar_thisweek.json",
      "https://nfs.faireconomy.media/ff_calendar_nextweek.json")

def fetch_news():
    out = []
    for i, u in enumerate(FF):
        try:
            d = json.loads(get(u))
            if not isinstance(d, list): raise ValueError("unexpected format")
        except Exception:
            if i == 0: raise
            continue
        if i == 0 and not d: raise ValueError("empty calendar")
        for x in d:
            if x.get("impact") in ("High", "Holiday") and x.get("country") in ("USD", "EUR"):
                out.append(dict(t=x["date"], impact=x["impact"], cur=x["country"], title=x.get("title", ""),
                                forecast=x.get("forecast", ""), previous=x.get("previous", "")))
    out.sort(key=lambda o: (o["t"], o["cur"], o["title"]))
    return out

def main():
    try:
        old = json.load(open("schedule.json", encoding="utf-8"))
    except Exception:
        old = {}
    now = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        news, news_updated, news_error = fetch_news(), now, ""
    except Exception as e:
        news, news_updated = old.get("news", []), old.get("news_updated")
        news_error = ("Не удалось прочитать Forex Factory: " + str(e))[:120]
        print(news_error)
    main_html = get("https://ftmo.com/en/trading-updates/")
    if "Trading Update" not in main_html: sys.exit("unexpected page")
    links = []
    for l in re.findall(r"https://ftmo\.com/en/blog/trading-updates/trading-update-[\w-]+/", main_html):
        if l not in links: links.append(l)
    items, warns = [], []
    for l in reversed(links[:6]):
        try: items += parse_page(get(l), l)[0]
        except Exception as e: print("skip", l, e)
    main_text = to_text(main_html)
    it, warns = parse_page(main_html)
    # a newer update replaces everything an older one said for the same symbol and day
    for k in {(o["date"], o["sym"]) for o in it}:
        items = [o for o in items if (o["date"], o["sym"]) != k]
    items += it
    m = re.search(r"Trading Update \| (\d{1,2} \w{3} \d{4})", main_text)
    latest = m[1] if m else None
    if not latest: warns.append(dict(date="", text="Не удалось определить последнюю новость FTMO"))
    merged = {(o["date"], o["sym"], o["type"]): o for o in items}
    keep = datetime.date.today() - datetime.timedelta(days=2)
    res = [o for o in merged.values() if o["date"] >= keep.isoformat()]
    res.sort(key=lambda o: (o["date"], o["sym"]))
    warns = [w for w in warns if not w["date"] or w["date"] >= keep.isoformat()]
    json.dump({"news": news, "news_updated": news_updated, "news_error": news_error, "latest_update": latest, "warnings": warns, "updated": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "overrides": res},
              open("schedule.json", "w"), ensure_ascii=False, indent=1)
    embed()
    print(len(res), "changes")

def embed():
    """Put a copy of schedule.json inside index.html, so the page shows correct hours even without loading files."""
    page = open("index.html", encoding="utf-8").read()
    data = json.dumps(json.load(open("schedule.json", encoding="utf-8")), ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new = re.sub(r"/\*DATA\*/.*?/\*END\*/", lambda m: "/*DATA*/" + data + "/*END*/", page, count=1, flags=re.S)
    if new != page: open("index.html", "w", encoding="utf-8").write(new)

if __name__ == "__main__": main()
