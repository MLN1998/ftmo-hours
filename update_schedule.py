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

def main():
    main_html = get("https://ftmo.com/en/trading-updates/")
    if "Trading Update" not in main_html: sys.exit("unexpected page")
    links = []
    for l in re.findall(r"https://ftmo\.com/en/blog/trading-updates/trading-update-[\w-]+/", main_html):
        if l not in links: links.append(l)
    items, warns = [], []
    for l in reversed(links[:6]):
        try: items += parse(to_text(get(l)))[0]
        except Exception as e: print("skip", l, e)
    main_text = to_text(main_html)
    it, warns = parse(main_text)
    items += it
    m = re.search(r"Trading Update \| (\d{1,2} \w{3} \d{4})", main_text)
    latest = m[1] if m else None
    if not latest: warns.append(dict(date="", text="Не удалось определить последнюю новость FTMO"))
    merged = {(o["date"], o["sym"], o["type"]): o for o in items}
    keep = datetime.date.today() - datetime.timedelta(days=2)
    res = [o for o in merged.values() if o["date"] >= keep.isoformat()]
    res.sort(key=lambda o: (o["date"], o["sym"]))
    warns = [w for w in warns if not w["date"] or w["date"] >= keep.isoformat()]
    json.dump({"latest_update": latest, "warnings": warns, "updated": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "overrides": res},
              open("schedule.json", "w"), ensure_ascii=False, indent=1)
    print(len(res), "changes")

if __name__ == "__main__": main()
