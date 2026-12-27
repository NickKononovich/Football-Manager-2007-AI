"""Память скрипта между запусками (пользователь 15.12).
Файл data/memory.db (SQLite, часть Python: сервер и пароль не нужны). Игру только читает.

  python memory_db.py sync            — забрать новые новости, разговоры и мораль
  python memory_db.py recall <имя>    — всё, что помним об игроке
  python memory_db.py effect          — что дала каждая похвала/критика
  python memory_db.py note <тема> <текст> | notes [тема]

Новость: +0x14 дата (u16 день года с 0, u16 год), +0x1C номер. Игрок в новости = указатель состава + 0xD4.
Разговор: OWN_PLAYER_INT_MEDIA_COMMENT (+0x30 мы, +0x34 игрок, +0x28 код нашей фразы).
Ответ игрока: OWN_PLAYER_MEDIA_COMMENT (+0x30 игрок, +0x34 мы, +0x28 код ответа, +0x2C код нашей фразы).
Откат на старый сейв: строки с датой позже текущей получают void=1 — в этой игре этого не было."""
import datetime
import json
import sqlite3
import statistics
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
DATA = HERE.parent / "data"
DB = DATA / "memory.db"
NEWS_PTR = 0xD4
SAID = {415: "pleased", 418: "delighted"}          # сверено с talk_sent.json 27.08–20.09
DROP = -2                                           # мораль против остального состава: хуже этого — похвала не помогла

SCHEMA = """
CREATE TABLE IF NOT EXISTS news(news_id INTEGER, date TEXT, type TEXT, person TEXT, code INTEGER, reply_to INTEGER,
  void INTEGER DEFAULT 0, PRIMARY KEY(news_id, date, type));
CREATE TABLE IF NOT EXISTS talks(date TEXT, person TEXT, tone TEXT, reason TEXT, reply_code INTEGER, reply_date TEXT,
  void INTEGER DEFAULT 0, PRIMARY KEY(date, person));
CREATE TABLE IF NOT EXISTS morale(date TEXT, person TEXT, value INTEGER, void INTEGER DEFAULT 0, PRIMARY KEY(date, person));
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, ts TEXT, date TEXT, topic TEXT, text TEXT);
"""


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def add_talk(date, person, tone, reason=""):
    with db() as c:
        c.execute("INSERT INTO talks(date,person,tone,reason) VALUES(?,?,?,?) ON CONFLICT(date,person) DO UPDATE SET "
                  "tone=excluded.tone, reason=excluded.reason, void=0", (date, person, tone, reason))


def note(topic, text, date=None):
    with db() as c:
        c.execute("INSERT INTO notes(ts,date,topic,text) VALUES(?,?,?,?)",
                  (datetime.datetime.now().isoformat(timespec="seconds"), date, topic, text))


def sync():
    """Снять из памяти игры новости и мораль. Возвращает (дата игры, новых новостей)."""
    import fmmem as M
    import inbox_mem as I
    import rating as R
    gd, pl = R.squad(mode="fast")
    by = {p["ptr"] + NEWS_PTR: p["name"] for p in pl}
    with db() as c:
        for t in ("news", "talks", "morale"):
            c.execute(f"UPDATE {t} SET void=1 WHERE date>?", (gd,))
        before = c.execute("SELECT COUNT(*) FROM news WHERE void=0").fetchone()[0]
        for it in I.items():
            # 02.08.2009: новость 0x7ADC2FD0 лежит у самого края страницы памяти — 0x60 байт не прочитать, и падали все новости и похвала игрокам
            at = int(it["addr"], 16)
            b = M.try_mem(at, 0x60) or (M.try_mem(at, 0x1000 - at % 0x1000) or b"").ljust(0x60, b"\0")
            day, year = struct.unpack_from("<2H", b, 0x14)
            if not 2000 < year < 2100 or day > 365:
                continue
            d = (datetime.date(year, 1, 1) + datetime.timedelta(days=day)).isoformat()
            nid = struct.unpack_from("<I", b, 0x1C)[0]
            who = next((by[v] for v in struct.unpack_from("<16I", b, 0x20) if v in by), None)
            code = reply = None
            if it["type"].endswith("MEDIA_COMMENT_NEWS_ITEM"):
                code, reply = struct.unpack_from("<2i", b, 0x28)
            c.execute("INSERT INTO news(news_id,date,type,person,code,reply_to) VALUES(?,?,?,?,?,?) "
                      "ON CONFLICT(news_id,date,type) DO UPDATE SET void=0, person=COALESCE(excluded.person,person), "
                      "code=excluded.code, reply_to=excluded.reply_to", (nid, d, it["type"], who, code, reply))
        for r in c.execute("SELECT * FROM news WHERE void=0 AND person IS NOT NULL AND "
                           "type='OWN_PLAYER_INT_MEDIA_COMMENT_NEWS_ITEM'").fetchall():
            c.execute("INSERT INTO talks(date,person,tone,reason) VALUES(?,?,?,'из новостей') ON CONFLICT(date,person) "
                      "DO UPDATE SET void=0", (r["date"], r["person"], SAID.get(r["code"], f"код {r['code']}")))
        for r in c.execute("SELECT * FROM news WHERE void=0 AND person IS NOT NULL AND reply_to>0 AND "
                           "type='OWN_PLAYER_MEDIA_COMMENT_NEWS_ITEM'").fetchall():
            c.execute("UPDATE talks SET reply_code=?, reply_date=? WHERE void=0 AND person=? AND date=(SELECT MAX(date) FROM "
                      "talks WHERE void=0 AND person=? AND date<=? AND julianday(?)-julianday(date)<=7)",
                      (r["code"], r["date"], r["person"], r["person"], r["date"], r["date"]))
        path = DATA / "morale_track.json"
        track = json.load(open(path, encoding="utf-8")) if path.exists() else {}
        track = {d: v for d, v in track.items() if d < gd}
        track[gd] = {p["name"]: M.mem(p["ptr"] + 0x48, 1)[0] for p in pl}
        for d, v in track.items():
            c.executemany("INSERT INTO morale(date,person,value) VALUES(?,?,?) ON CONFLICT(date,person) DO UPDATE SET "
                          "value=excluded.value, void=0", [(d, n, x) for n, x in v.items()])
        after = c.execute("SELECT COUNT(*) FROM news WHERE void=0").fetchone()[0]
    return gd, after - before


def effect(person=None):
    """По каждому разговору: мораль до (последний снимок ≤ дня разговора) и после (первый снимок позже), и сдвиг против
    медианы тех, с кем в эти дни не говорили — иначе победа в матче выглядела бы заслугой похвалы."""
    out = []
    with db() as c:
        talks = c.execute("SELECT * FROM talks WHERE void=0 ORDER BY date").fetchall()
        days = [r[0] for r in c.execute("SELECT DISTINCT date FROM morale WHERE void=0 ORDER BY date")]
        m = {}
        for r in c.execute("SELECT * FROM morale WHERE void=0"):
            m.setdefault(r["date"], {})[r["person"]] = r["value"]
    for t in talks:
        if person and t["person"] != person:
            continue
        a, b = [d for d in days if d <= t["date"]][-1:], [d for d in days if d > t["date"]][:1]
        row = dict(t, before=None, after=None, net=None)
        if a and b and t["person"] in m[a[0]] and t["person"] in m[b[0]]:
            x, y = m[a[0]], m[b[0]]
            talked = {q["person"] for q in talks if a[0] <= q["date"] < b[0]}
            rest = [y[n] - x[n] for n in x if n in y and n not in talked]
            row.update(before=x[t["person"]], after=y[t["person"]], until=b[0],
                       net=y[t["person"]] - x[t["person"]] - (statistics.median(rest) if rest else 0))
        out.append(row)
    return out


def last_talk(person):
    r = effect(person)
    return r[-1] if r else None


def recall(person):
    with db() as c:
        news = c.execute("SELECT date,type,code FROM news WHERE void=0 AND person=? ORDER BY date", (person,)).fetchall()
        notes = c.execute("SELECT ts,topic,text FROM notes WHERE topic=? ORDER BY id", (person,)).fetchall()
    return {"news": [tuple(r) for r in news], "talks": effect(person), "notes": [tuple(r) for r in notes]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    cmd, a = (sys.argv[1] if len(sys.argv) > 1 else "sync"), sys.argv[2:]
    if cmd == "sync":
        print("дата игры {}, новых новостей {}".format(*sync()))
    elif cmd == "recall":
        r = recall(" ".join(a))
        for k, v in r.items():
            print(k, len(v))
            for x in v:
                print("  ", x)
    elif cmd == "effect":
        for r in effect():
            print(r["date"], f"{r['person']:22} {r['tone']:10} ответ {r['reply_code']}  мораль {r['before']}→{r['after']}  против остальных {r['net']}")
    elif cmd == "note":
        note(a[0], " ".join(a[1:]))
    elif cmd == "notes":
        with db() as c:
            for r in c.execute("SELECT * FROM notes WHERE topic LIKE ? ORDER BY id", (a[0] if a else "%",)):
                print(tuple(r))
