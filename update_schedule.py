import re, json, html, sys, os, hashlib, datetime, urllib.request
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

# ---------- reading the update with Claude (optional: works only when ANTHROPIC_API_KEY is set) ----------
AI_MODEL = "claude-opus-5-5"
AI_SYSTEM = """You read FTMO "Trading Update" announcements (CFD prop firm, MetaTrader 5) and extract changes to trading hours for exactly two instruments:
- XAUUSD (gold). FTMO may call it XAUUSD, XAUUSD.cash, Gold, Metals, "Metals CFD", "precious metals", or cover it with "every symbol", "all symbols", "all instruments", "all CFDs".
- GER40 (GER40.cash, the DAX, the German index). It may be covered by "every symbol", "all symbols", "all indices", "European indices", "EU indices".
Read for meaning, not for keywords: the wording can change from update to update, so decide from what the text says will happen to trading in these instruments.

Rules:
- Report only days whose hours differ from normal: "closed" (no trading the whole day), "early" (closes earlier than usual) or "late" (opens later than usual).
- "time" is the MetaTrader platform time exactly as written, HH:MM, 24-hour. Leave it "" for "closed". Never convert it.
- "date" is YYYY-MM-DD. Infer the year from the publication date (a January date in a December update belongs to the next year).
- Include a group statement only if it clearly covers the instrument (for example "every symbol in the table is closed" when the instrument is in the table). A statement about "selected indices" or "most symbols" does not cover an instrument unless the instrument is named or the table shows it.
- If a table and the text disagree, the table wins. If a day has both a late open and an early close, return two entries.
- Ignore past announcements that the update itself says were cancelled or replaced.
- Also count as "closed" a trading halt or maintenance that stops trading for the whole trading day, and as "early"/"late" one that cuts the start or the end of the session; give the time it stops or starts.
- "unclear": every statement that may change when XAUUSD or GER40 can be traded but that you cannot turn into an exact date and type and time (for example "may close early", "hours will be announced later", a time without a date, a half-day without a time). One entry per statement: date (YYYY-MM-DD, or "" if none), symbol ("XAUUSD", "GER40" or "both"), and text_ru: one short Russian sentence saying what FTMO wrote. Leave it empty when everything is clear.
- "relevant" is true if the update says anything that matters for trading XAUUSD or GER40 (hours, closures, maintenance, symbol, margin or leverage changes).
- "summary_ru": 1-3 short, plain sentences in Russian for a trader, about XAUUSD and GER40 only: which days, what happens, and times in Warsaw time (Warsaw time = platform time minus exactly 1 hour; write "по Варшаве"). Mention other changes for these two instruments if there are any. If the update says nothing about them, write "Изменений по XAUUSD и GER40 нет.\""""
AI_SCHEMA = {
    "type": "object",
    "properties": {
        "changes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "date": {"type": "string"},
                "symbol": {"type": "string", "enum": ["XAUUSD", "GER40"]},
                "type": {"type": "string", "enum": ["closed", "early", "late"]},
                "time": {"type": "string"},
            },
            "required": ["date", "symbol", "type", "time"],
            "additionalProperties": False}},
        "unclear": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "date": {"type": "string"},
                "symbol": {"type": "string", "enum": ["XAUUSD", "GER40", "both"]},
                "text_ru": {"type": "string"},
            },
            "required": ["date", "symbol", "text_ru"],
            "additionalProperties": False}},
        "relevant": {"type": "boolean"},
        "summary_ru": {"type": "string"},
    },
    "required": ["changes", "unclear", "relevant", "summary_ru"],
    "additionalProperties": False,
}

def table_lines(h):
    """Tables as readable lines: 'Metals CFD: Thu 24 Dec - Close early at 20:45; Fri 25 Dec - Closed'."""
    def one(m):
        rows = [cells(r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", m[0], flags=re.S | re.I)]
        if not rows: return "\n"
        hdr = rows[0]
        out = ["\n[TABLE] " + " | ".join(hdr)]
        for r in rows[1:]:
            if not r: continue
            parts = ["%s - %s" % (hdr[i] if i < len(hdr) else "?", c) for i, c in enumerate(r[1:], 1) if c]
            out.append("%s: %s" % (r[0], "; ".join(parts) if parts else "no changes"))
        return "\n".join(out) + "\n[END TABLE]\n"
    return re.sub(r"<table.*?</table>", one, h, flags=re.S | re.I)

def article_text(h):
    """Only the update itself: from its heading to the end of its own text."""
    lines = [l.strip() for l in to_text(table_lines(h)).split("\n") if l.strip()]
    start = next((i for i, l in enumerate(lines) if re.fullmatch(r"Trading Update \| \d{1,2} \w{3} \d{4}", l)), 0)
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"(Overnight rollover swaps are subject|CFD Trading Updates in Your Pocket|Related$|The situation in Ukraine)", lines[i]):
            end = i; break
    return "\n".join(lines[start:end])[:20000]

_ai_client = None
def ai_read(text, pub, url):
    """Ask Claude to read one update. Returns dict(changes, relevant, summary_ru) or raises."""
    global _ai_client
    import anthropic
    if _ai_client is None: _ai_client = anthropic.Anthropic()
    msg = [{"role": "user", "content": "Publication date: %s\nURL: %s\n\n<update>\n%s\n</update>" % (pub.isoformat(), url, text)}]
    cfg = {"effort": "medium", "format": {"type": "json_schema", "schema": AI_SCHEMA}}
    try:
        r = _ai_client.beta.messages.create(model=AI_MODEL, max_tokens=16000, system=AI_SYSTEM, messages=msg, output_config=cfg,
                                            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.BadRequestError as e:
        print("fallbacks not accepted, plain request:", e.message)
        r = _ai_client.messages.create(model=AI_MODEL, max_tokens=16000, system=AI_SYSTEM, messages=msg, output_config=cfg)
    if r.stop_reason == "refusal": raise RuntimeError("model declined")
    if r.stop_reason == "max_tokens": raise RuntimeError("answer cut off")
    d = json.loads(next(b.text for b in r.content if b.type == "text"))
    ok = []
    for c in d.get("changes", []):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", c.get("date", "")): continue
        if c.get("symbol") not in ("XAUUSD", "GER40") or c.get("type") not in ("closed", "early", "late"): continue
        t = c.get("time", "")
        if c["type"] == "closed": t = ""
        elif not re.fullmatch(r"\d{1,2}:\d{2}", t): continue
        ok.append(dict(date=c["date"], sym=c["symbol"], type=c["type"], time=t.zfill(5) if t else ""))
    unclear = [dict(date=u.get("date", "") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", u.get("date", "")) else "",
                    sym=u.get("symbol", "both"), text=str(u.get("text_ru", ""))[:300])
               for u in d.get("unclear", []) if u.get("text_ru")]
    return dict(changes=ok, unclear=unclear, relevant=bool(d.get("relevant")), summary_ru=str(d.get("summary_ru", ""))[:600])

def wtime(t):
    """platform HH:MM -> Warsaw HH:MM (platform = Warsaw + 1 h)."""
    h, m = map(int, t.split(":"))
    return "%02d:%02d" % ((h - 1) % 24, m)

def summary_from(changes):
    """Russian summary built from the changes, used when Claude is not available."""
    if not changes: return "Изменений по XAUUSD и GER40 нет."
    by = {}
    for o in sorted(changes, key=lambda o: (o["date"], o["sym"])):
        by.setdefault(o["date"], []).append(o)
    out = []
    for d, lst in by.items():
        dd = datetime.date.fromisoformat(d).strftime("%d.%m")
        parts = []
        for o in lst:
            if o["type"] == "closed": parts.append("%s закрыт весь день" % o["sym"])
            elif o["type"] == "early": parts.append("%s закрывается раньше, в %s" % (o["sym"], wtime(o["time"])))
            else: parts.append("%s открывается позже, в %s" % (o["sym"], wtime(o["time"])))
        out.append("%s: %s" % (dd, ", ".join(parts)))
    return "; ".join(out) + " (время по Варшаве)."

MENTION = ((re.compile(r"XAU|Gold|Metals", re.I), ("XAUUSD",)), (re.compile(r"GER40|DAX|German index", re.I), ("GER40",)),
           (re.compile(r"(every|all) (symbols?|instruments|CFDs|markets)", re.I), ("XAUUSD", "GER40")))
HOURS_WORDS = re.compile(r"clos|open|halt|maint|suspend|break|trading hours|session|holiday|unavailable|disabled|earl|late|finish|\bend|stop|shorten|half|pause|not (be )?(available|tradable|traded)|no trading", re.I)
LINE_DATE = re.compile(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* (\d{4})")

def touched(article, pub):
    """All dates an update talks about (text and table headers)."""
    out = {"%s-%02d-%02d" % (d[2], MON[d[1]], int(d[0])) for d in LINE_DATE.findall(article)}
    for l in article.split("\n"):
        if l.startswith("[TABLE]"):
            out |= {d for d in (col_date(c, pub) for c in l[7:].split("|")) if d}
    return out

def mentions(article):
    """(dates, symbols, line) for every dated line of the update that names our instruments and talks about hours."""
    out = []
    for line in article.split("\n"):
        if line.startswith("[TABLE]") or not HOURS_WORDS.search(line): continue
        dates = ["%s-%02d-%02d" % (d[2], MON[d[1]], int(d[0])) for d in LINE_DATE.findall(line)]
        syms = sorted({sy for rx, ss in MENTION if rx.search(line) for sy in ss})
        if dates and syms: out.append((dates, syms, line))
    return out

def page_changes(h, url, cache, used, ai_on):
    """Changes, warnings and a Russian note for one update page."""
    pub = pub_date(h, url)
    rules, warns = parse_page(h, url)
    text = article_text(h)
    note = dict(date=pub.isoformat(), url=url, by="rules", mentions=mentions(text), touched=sorted(touched(text, pub)))
    if not text: warns.append(dict(date="", text="Не удалось выделить текст новости FTMO " + url))
    if ai_on and text:
        key = hashlib.sha1((AI_MODEL + AI_SYSTEM + text).encode("utf-8")).hexdigest()
        used.add(key)
        try:
            if key not in cache:
                cache[key] = ai_read(text, pub, url)
                print("Claude read", url)
            ai = cache[key]
            have = {(o["date"], o["sym"]) for o in ai["changes"]}
            extra = [o for o in rules if (o["date"], o["sym"]) not in have]
            if extra: print("rules found more than Claude:", extra)
            note.update(by="claude", summary=ai["summary_ru"], relevant=ai["relevant"] or bool(ai["changes"]) or bool(ai.get("unclear")))
            unclear = [dict(date=u["date"], text="%s: %s" % (u["sym"] if u["sym"] != "both" else "XAUUSD и GER40", u["text"]), ru=True)
                       for u in ai.get("unclear", [])]
            return ai["changes"] + extra, unclear, note
        except Exception as e:
            print("Claude failed for", url, "-", e)
            note["ai_error"] = str(e)[:120]
    note.update(summary=summary_from(rules), relevant=bool(rules or warns))
    return rules, warns, note

def main():
    try:
        old = json.load(open("schedule.json", encoding="utf-8"))
    except Exception:
        old = {}
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        news, news_updated, news_error = fetch_news(), now, ""
    except Exception as e:
        news, news_updated = old.get("news", []), old.get("news_updated")
        news_error = ("Не удалось прочитать Forex Factory: " + str(e))[:120]
        print(news_error)
    def keep_old(why):
        """FTMO could not be read: keep what we knew, and tell the page."""
        print(why)
        o = dict(old)
        o.update(news=news, news_updated=news_updated, news_error=news_error, ftmo_error=why[:160],
                 ftmo_ok=old.get("ftmo_ok") or old.get("updated"),
                 updated=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        json.dump(o, open("schedule.json", "w"), ensure_ascii=False, indent=1)
        embed()
        sys.exit(1)                                   # the run shows red in GitHub too
    try:
        main_html = get("https://ftmo.com/en/trading-updates/")
    except Exception as e:
        keep_old("Не удалось открыть сайт FTMO: %s" % e)
    if "Trading Update" not in main_html: keep_old("Страница Trading Updates FTMO изменилась: бот не нашёл на ней новостей")
    links = []
    for l in re.findall(r"https://ftmo\.com/en/blog/trading-updates/trading-update-[\w-]+/", main_html):
        if l not in links: links.append(l)
    main_text = to_text(main_html)
    m = re.search(r"Trading Update \| (\d{1,2}) (\w{3}) (\d{4})", main_text)
    latest = "%s %s %s" % (m[1], m[2], m[3]) if m else None
    latest_url = ("https://ftmo.com/en/blog/trading-updates/trading-update-%s-%s-%s/" % (m[1], m[2].lower(), m[3])) if m else "https://ftmo.com/en/trading-updates/"

    ai_on = bool(os.environ.get("ANTHROPIC_API_KEY"))
    print("Claude:", "on" if ai_on else "off (no ANTHROPIC_API_KEY)")
    cache, used = old.get("ai_cache", {}), set()
    pages = [(l, None) for l in reversed(links[:6]) if l != latest_url] + [(latest_url, main_html)]   # oldest first, latest last
    state, warns, notes = {}, [], []
    for url, h in pages:
        try:
            h = h or get(url)
            ch, w, note = page_changes(h, url, cache, used, ai_on)
        except Exception as e:
            print("skip", url, e)
            if url == latest_url:
                keep_old("Не удалось прочитать последнюю новость FTMO (%s): %s" % (latest or "?", e))   # never wipe known changes
            continue
        # a newer update replaces everything an older one said for the same symbol and day
        for k in {(o["date"], o["sym"]) for o in ch}: state[k] = []
        for o in ch: state[(o["date"], o["sym"])].append(o)
        warns += w; notes.append(note)
    if not latest: warns.append(dict(date="", text="Не удалось определить последнюю новость FTMO"))
    keep = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()
    res = sorted({(o["date"], o["sym"], o["type"]): o for lst in state.values() for o in lst if o["date"] >= keep}.values(),
                 key=lambda o: (o["date"], o["sym"], o["type"]))
    # safety net: FTMO names our instrument for a day, but nothing was set for that day
    have = {(o["date"], o["sym"]) for o in res}
    seen = set()
    newest = {}                                       # date -> newest update that talks about it
    for n in notes:
        for d in n.get("touched", []): newest[d] = max(newest.get(d, ""), n["date"])
    for n in notes:
        for dates, syms, line in n.pop("mentions", []):
            for d in dates:
                if n["date"] < newest.get(d, ""): continue   # a newer update already spoke about that day
                for sy in syms:
                    if d >= keep and (d, sy) not in have and (d, sy, line) not in seen and not (d.endswith(("-12-25", "-01-01"))):
                        seen.add((d, sy, line))
                        warns.append(dict(date=d, text="%s: %s" % (sy, line[:220])))
    warns = [w for w in warns if not w["date"] or w["date"] >= keep]
    for n in notes: n.pop("touched", None)
    notes.sort(key=lambda n: n["date"], reverse=True)
    json.dump({"news": news, "news_updated": news_updated, "news_error": news_error, "latest_update": latest, "warnings": warns,
               "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "overrides": res,
               "ftmo_notes": notes, "reader": "claude" if ai_on else "rules", "ftmo_error": "",
               "ftmo_ok": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "ai_error": next((n["ai_error"] for n in notes if n.get("ai_error")), ""),
               "ai_cache": {k: v for k, v in cache.items() if k in used}},
              open("schedule.json", "w"), ensure_ascii=False, indent=1)
    embed()
    print(len(res), "changes")

def embed():
    """Put a copy of schedule.json inside index.html, so the page shows correct hours even without loading files."""
    page = open("index.html", encoding="utf-8").read()
    d = json.load(open("schedule.json", encoding="utf-8"))
    d.pop("ai_cache", None)
    data = json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    new = re.sub(r"/\*DATA\*/.*?/\*END\*/", lambda m: "/*DATA*/" + data + "/*END*/", page, count=1, flags=re.S)
    if new != page: open("index.html", "w", encoding="utf-8").write(new)

if __name__ == "__main__": main()
