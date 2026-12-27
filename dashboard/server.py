"""Пульт мода FM2007: локальная страница статуса.

Только стандартная библиотека Python. Слушает 127.0.0.1; с --lan — ещё и адрес в домашней сети, только на просмотр (телефон).

Источники данных (каталог data/, по умолчанию fmmod/data):
  state.json     — текущий снимок: подключения, режимы, клуб, матч, триггеры
  history.json   — ряды для графиков развития
  events.jsonl   — лента: решения, триггеры, разборы, изменения параметров, система
Реальный прогресс проекта читается из 70_mod/ROADMAP.md и лога анализа Ghidra.

Запуск:  python server.py [--port 8707] [--data <dir>]
Демо:    python demo.py   (заполняет data-demo/ и запускает с ней: python server.py --data ../data-demo)
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import uuid
from datetime import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATIC = HERE / "static"
KB_ROOT = HERE.parent.parent
ROADMAP = KB_ROOT / "70_mod" / "ROADMAP.md"
GHIDRA_LOG = Path(r"C:\tools\ghidra_projects\fm2007_analysis.log")
GHIDRA_REP = Path(r"C:\tools\ghidra_projects\fm2007.rep")

DATA = HERE.parent / "data"
_lock = threading.Lock()


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def read_events(limit=500):
    path = DATA / "events.jsonl"
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-limit:]:
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def append_event(ev):
    ev.setdefault("id", uuid.uuid4().hex[:12])
    ev.setdefault("ts", datetime.now().isoformat(timespec="seconds"))
    DATA.mkdir(parents=True, exist_ok=True)
    with _lock, open(DATA / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return ev


def roadmap_status():
    stages = []
    try:
        text = ROADMAP.read_text(encoding="utf-8")
    except OSError:
        return {"stages": [], "error": "ROADMAP.md не найден"}
    for m in re.finditer(r"^- \[( |x)\] (\d+[а-яa-z]?)\. (.+)$", text, re.M):
        stages.append({"n": m.group(2), "done": m.group(1) == "x", "title": m.group(3).strip()})
    return {"stages": stages}


QUESTIONS = KB_ROOT / "70_mod" / "QUESTIONS.md"


def md_plain(s):
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = s.replace("`", "").replace("**", "")
    return " ".join(s.split())


def questions_status():
    try:
        text = QUESTIONS.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for block in re.split(r"^## ", text, flags=re.M)[1:]:
        head, _, body = block.partition("\n")
        m = re.match(r"(Q\d+)\.\s*(.+)", head.strip())
        if not m:
            continue
        st = re.search(r"^Статус:\s*(.+)$", body, re.M)
        known = re.search(r"^Что известно:\s*(.+?)(?=^(?:Как проверить|Статус):|\Z)", body, re.M | re.S)
        out.append({"id": m.group(1), "q": m.group(2).strip(),
                    "status": st.group(1).strip() if st else "открыт",
                    "known": md_plain(known.group(1)) if known else ""})
    return out


def ghidra_status():
    st = {"state": "not_started"}
    if GHIDRA_LOG.exists():
        st["state"] = "running"
        st["log_mtime"] = datetime.fromtimestamp(GHIDRA_LOG.stat().st_mtime).isoformat(timespec="seconds")
        try:
            tail = GHIDRA_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
        except OSError:
            tail = []
        joined = "\n".join(tail)
        if "REPORT: Analysis succeeded" in joined or "Save succeeded" in joined:
            st["state"] = "done"
        elif "ERROR" in joined and "Abort" in joined:
            st["state"] = "failed"
        st["tail"] = [l for l in tail if l.strip()][-6:]
    elif GHIDRA_REP.exists():
        st["state"] = "running"
        st["note"] = "проект создан, лог появится по завершении"
        st["started"] = datetime.fromtimestamp(GHIDRA_REP.stat().st_ctime).isoformat(timespec="seconds")
    return st


_hooks_cache = {"t": 0.0, "v": []}


def probe_hooks():
    """Ищет запущенные копии игры с fmhook на 127.0.0.1:8706..8715 (кэш 3 с)."""
    import urllib.request
    now = time.time()
    if now - _hooks_cache["t"] < 3:
        return _hooks_cache["v"]
    found = []
    for port in range(8706, 8716):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=0.3) as r:
                found.append(json.loads(r.read()))
        except (OSError, ValueError):
            pass
    _hooks_cache.update(t=now, v=found)
    return found


def last_jsonl(path):
    try:
        lines = [l for l in open(path, encoding="utf-8").read().splitlines() if l.strip()]
        return json.loads(lines[-1]) if lines else {}
    except Exception:
        return {}


SQUAD_FIELDS = ("age", "dob", "nation", "positions", "position_raw", "ca", "pa", "scores_ca", "condition", "sharp", "morale", "injured", "injury",
                "out_until", "attrs", "hidden", "season")
_CELL = {"f": None}


def pos_cells(raw):
    """Оценки мест 1..20 как в engine/prospects_watch.cells (rating.cell); движок не загрузился — сырые клетки."""
    if not raw:
        return {}
    if _CELL["f"] is None:
        try:
            sys.path[:0] = [str(HERE.parent / "engine"), str(HERE.parent / "fmhook")]
            import rating
            _CELL["f"] = lambda r, k: r[0] if k == "GK" else rating.cell(r, k) if len(r) >= 25 else round(rating.familiarity(r, k) * 20)
        except Exception:
            at = {"GK": 0, "DL": 12, "DC": 13, "DR": 14, "DMC": 15, "ML": 16, "MC": 17, "MR": 18, "AML": 19, "AMC": 20, "AMR": 21, "FC": 22}
            _CELL["f"] = lambda r, k: r[at[k]] if len(r) > at[k] else None
    out = {}
    for k in ("GK", "DL", "DC", "DR", "DMC", "ML", "MC", "MR", "AML", "AMC", "AMR", "FC"):
        try:
            out[k] = _CELL["f"](raw, k)
        except Exception:
            out[k] = None
    return out


def squad_api():
    """Вкладка «Состав»: все наши (основа, дубль, аренда) одним списком. Основа — data/squad_view.json (пишет engine/prospects_watch.py), поверх —
    более свежий data/ratings.json; контракты — data/contracts_screen.json; кого нет нигде, но есть в дубле — строка из data/reserve_team.json."""
    view = read_json(DATA / "squad_view.json", {}) or {}
    rt = read_json(DATA / "ratings.json", {}) or {}
    res = read_json(DATA / "reserve_team.json", {}) or {}
    cs = (read_json(DATA / "contracts_screen.json", {}) or {}).get("players", {})
    keep = (read_json(DATA / "squad_plan.json", {}) or {}).get("keep", {})
    players = {p["name"]: dict(p) for p in view.get("players", [])}
    vdate, rdate = view.get("date") or "", rt.get("date") or ""
    if rt.get("players") and rdate >= vdate:
        first = {p["name"] for p in rt["players"]}
        for q in players.values():                      # из основы ушёл в дубль после записи карточки
            if q.get("team") == 0 and q["name"] not in first and q.get("where") != "аренда":
                q.update(team=1, where="дубль")
        for p in rt["players"]:
            q = players.setdefault(p["name"], {"name": p["name"]})
            q.update({k: p[k] for k in SQUAD_FIELDS if k in p})
            q["team"] = 0
            if q.get("where") != "аренда":
                q["where"] = "основа"
            sc = p.get("scores_ca") or p.get("scores") or {}
            if sc:
                q["best_role"] = max(sc, key=sc.get)
                q["best"] = round(sc[q["best_role"]], 2)
    for p in res.get("players", []):                    # дубль без полной карточки (прогон ещё не писал squad_view.json)
        if p["name"] not in players:
            players[p["name"]] = {"name": p["name"], "age": p.get("age"), "ca": p.get("ca"), "pa": p.get("pa"), "best_role": p.get("role"),
                                  "condition": p.get("condition"), "injured": p.get("injured"), "team": 1, "where": "дубль", "partial": True,
                                  "season": {"starts": p.get("games"), "subs": 0, "goals": p.get("goals"), "avg_rating": p.get("rating")}}
    for q in players.values():
        c = cs.get(q["name"]) or {}
        if c:
            q.update(wage=c.get("wage"), contract_end=c.get("end"), contract_kind=c.get("kind"))
        if q["name"] in keep:
            q["plan"] = keep[q["name"]]
        if q.get("position_raw") and not q.get("cells"):
            q["cells"] = pos_cells(q["position_raw"])
    return {"date": max(vdate, rdate, res.get("date") or ""), "view_date": vdate, "ratings_date": rdate,
            "xi": rt.get("xi_442") or [], "subs": rt.get("subs") or [], "slots": ["GK", "DR", "DL", "DC", "DC", "MR", "ML", "MC", "MC", "FC", "FC"],
            "mode": rt.get("mode"), "players": list(players.values())}


def snapshot():
    state = read_json(DATA / "state.json", {})
    hooks = [] if state.get("demo") else probe_hooks()
    if not state.get("demo"):
        conns = state.setdefault("connections", {})
        if hooks:
            detail = ", ".join(f"pid {h['pid']} · порт {h['port']}" for h in hooks)
            conns["hook"] = {"ok": True, "detail": f"fmhook {hooks[0].get('fmhook', '?')} · {detail}"}
            conns.setdefault("game", {"ok": True, "detail": f"копий игры с хуком: {len(hooks)}"})
        else:
            conns.setdefault("hook", {"ok": False, "detail": "хук не найден на портах 8706–8715"})
    return {
        "state": state,
        "history": read_json(DATA / "history.json", {}),
        "ratings": read_json(DATA / "ratings.json", {}),
        "manager": read_json(DATA / "manager.json", {}),
        "aspects": read_json(DATA / "aspects.json", {}),
        "decisions": read_json(DATA / "decisions.json", {}),
        "analysis": last_jsonl(DATA / "analyses.jsonl"),
        "season": read_json(DATA / "season_review.json", {}),
        "pitch": read_json(DATA / "pitch.json", {}),
        "opponent": read_json(DATA / "opponent_plan.json", {}),
        "training": read_json(DATA / "training.json", {}),
        "development": read_json(DATA / "development.json", {}),
        "player_plan": read_json(DATA / "player_plan.json", {}),
        "staff": read_json(DATA / "staff_board.json", {}),
        "facilities": read_json(DATA / "facilities.json", {}),
        "transfers": {"tried": read_json(DATA / "signing_tried.json", {}), "contracts": read_json(DATA / "contracts.json", {}),
                      "events": [e for e in read_events() if any(k in (e.get("text") or "") for k in
                                 ("Подписание", "Предложение контракта", "set to sign"))][-30:]},
        "events": read_events(),
        "hooks": hooks,
        "project": {"roadmap": roadmap_status(), "ghidra": ghidra_status(), "questions": questions_status()},
        "server_time": datetime.now().isoformat(timespec="seconds"),
        "data_dir": str(DATA),
    }


def data_signature():
    sig = []
    for name in ("state.json", "history.json", "events.jsonl", "ratings.json", "manager.json", "aspects.json", "decisions.json", "analyses.jsonl", "season_review.json", "pitch.json", "signing_tried.json", "contracts.json", "opponent_plan.json", "training.json", "development.json", "player_plan.json", "staff_board.json", "facilities.json"):
        p = DATA / name
        try:
            s = p.stat()
            sig.append((name, s.st_mtime_ns, s.st_size))
        except OSError:
            sig.append((name, 0, 0))
    for p in (ROADMAP, GHIDRA_LOG, QUESTIONS):
        try:
            sig.append((p.name, p.stat().st_mtime_ns))
        except OSError:
            sig.append((p.name, 0))
    if not read_json(DATA / "state.json", {}).get("demo"):
        sig.append(tuple((h.get("pid"), h.get("port")) for h in probe_hooks()))
    return tuple(sig)


class Handler(BaseHTTPRequestHandler):
    server_version = "fmmod-dashboard/0.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/snapshot":
            return self._send(200, snapshot())
        if path == "/api/stream":
            return self._stream()
        if path == "/api/match":                          # последний матч по кадрам; ?v=метка — не слать то же самое
            p = DATA / "match_live.json"
            stamp = str(p.stat().st_mtime_ns) if p.exists() else ""
            if stamp and self.path.endswith("v=" + stamp):
                return self._send(200, {"same": True, "now": now_line()})
            return self._send(200, {"stamp": stamp, "match": read_json(p, None), "now": now_line()})
        if path == "/api/improve":                        # вкладка «Улучшения» (engine/improve.py)
            return self._send(200, read_json(DATA / "improve.json", {}))
        if path == "/api/pause":
            return self._send(200, {"asked": (DATA / "user_pause").exists(), "paused": (DATA / "user_pause").exists() and (DATA / "pause_state.json").exists()})
        if path == "/api/schedule":                       # 22.12.2026: расписание сезона (engine/schedule.py)
            try:                                          # 22.12.2026: считаем при запросе из свежих файлов прогона
                sys.path.insert(0, str(HERE.parent / "engine")) if str(HERE.parent / "engine") not in sys.path else None
                return self._send(200, __import__("schedule").compute())
            except Exception:
                return self._send(200, read_json(DATA / "schedule.json", {}))
        if path == "/api/version":                        # 29.06.2011: открытая страница после правок жила со старым кодом и писала «выбыли, сейчас Первый круг»
            return self._send(200, {"v": max(p.stat().st_mtime_ns for p in STATIC.iterdir() if p.is_file()).__str__()})
        if path == "/api/prices":                         # 17.07.2011: ценники игроков по рынку (engine/price_matrix.py)
            return self._send(200, read_json(DATA / "price_tags.json", {}))
        if path == "/api/world":                          # 22.12.2026: рейтинги стран и высших лиг (engine/world_ratings.py)
            when, levels = {}, []
            try:                                          # 21.12.2026: когда рейтинги обновятся (engine/rating_dates.py)
                sys.path.insert(0, str(HERE.parent / "engine")) if str(HERE.parent / "engine") not in sys.path else None
                when = __import__("rating_dates").when()
                levels = __import__("league_rating").levels()       # 23.12.2026: сколько очков нужно для каждого рейтинга
            except Exception:
                pass
            return self._send(200, dict(read_json(DATA / "world_ratings.json", {}), live=read_json(DATA / "uefa_live.json", {}), when=when, levels=levels))
        if path == "/api/formulas":                       # вкладка «Формулы»: влияние качеств (engine/attr_effect.py)
            d = read_json(DATA / "attr_effect.json", {}) or {}
            d["code"] = (read_json(DATA / "attr_code.json", {}) or {}).get("attrs", {})      # 21.12.2026: как навык работает в коде игры (engine/attr_code.py)
            d["role_weights"] = {r: v.get("weights", {}) for r, v in ((read_json(DATA / "role_weights.json", {}) or {}).get("roles") or {}).items()}      # 22.12.2026
            return self._send(200, d)
        if path == "/api/reserves":                       # карточка «Дубль» (engine/reserve_team.py)
            return self._send(200, read_json(DATA / "reserve_team.json", {}))
        if path == "/api/squad":                          # вкладка «Состав»: таблица игроков (squad_api)
            return self._send(200, squad_api())
        if path == "/api/prospects":                      # «Юниоры под наблюдением» (engine/prospects_watch.py)
            return self._send(200, read_json(DATA / "prospects_watch.json", {}))
        if path == "/api/club":                           # вкладка «Клуб» (engine/club_card.py)
            return self._send(200, read_json(DATA / "club.json", {}))
        if path == "/api/me":                             # вкладка «Менеджер» (engine/manager_card.py)
            return self._send(200, read_json(DATA / "manager_card.json", {}))
        if path == "/api/review":                         # полный разбор матчей (engine/loss_review.py), последние первыми
            book = read_json(DATA / "loss_reviews.json", {}) or {}
            return self._send(200, [book[k] for k in sorted(book, reverse=True)][:10])
        if path == "/":
            path = "/index.html"
        f = (STATIC / path.lstrip("/")).resolve()
        if STATIC not in f.parents or not f.is_file():
            return self._send(404, {"error": "not found"})
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}.get(f.suffix, "application/octet-stream")
        self._send(200, f.read_bytes(), ctype)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        m = re.fullmatch(r"/api/decision/([A-Za-z0-9_-]+)/(approve|reject)", path)
        if m:
            ev = append_event({"type": "review", "decision_id": m.group(1),
                               "verdict": "approved" if m.group(2) == "approve" else "rejected",
                               "by": "user", "note": body.get("note", "")})
            return self._send(200, ev)
        if path == "/api/pause":                          # кнопка «Пауза» (только с этого компьютера): прогон отпускает игру между днями
            flag = DATA / "user_pause"
            if body.get("on"):
                flag.write_text("1", encoding="utf-8")
            else:
                flag.unlink(missing_ok=True)
            return self._send(200, {"asked": flag.exists()})
        if path == "/api/event":
            if not isinstance(body, dict) or "type" not in body:
                return self._send(400, {"error": "event needs type"})
            return self._send(200, append_event(body))
        self._send(404, {"error": "not found"})

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        last = None
        last_ping = 0.0
        try:
            while True:
                sig = data_signature()
                now = time.time()
                if sig != last:
                    last = sig
                    payload = json.dumps(snapshot(), ensure_ascii=False)
                    self.wfile.write(f"event: snapshot\ndata: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last_ping = now
                elif now - last_ping > 15:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_ping = now
                time.sleep(0.5)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            return


def now_line():
    """Что происходит прямо сейчас: последнее событие журнала, игровая дата, сколько секунд назад (пользователь 30.09)."""
    p = DATA / "events.jsonl"
    try:
        with open(p, "rb") as f:
            f.seek(max(0, p.stat().st_size - 6000))
            e = json.loads(f.read().decode("utf-8", "ignore").strip().splitlines()[-1])
        ago = (datetime.now() - datetime.fromisoformat(e["ts"])).total_seconds()
        return {"date": e.get("game_date"), "text": (e.get("text") or "")[:140], "ago": int(ago)}
    except Exception:
        return None


def keep_staff_fresh(every=30):
    """Карточка «Тренеры» — из памяти игры каждые 30 с (пользователь 27.09): раньше её писал только
    движок раз в 3 игровых дня. Чтение без экранов, прогону не мешает; игра выключена — остаётся последняя запись."""
    import subprocess
    code = "import sys; sys.path[:0]=['../fmhook','.']; import coach_search; coach_search.board()"
    club = "import sys; sys.path[:0]=['../fmhook','.']; import club_card; club_card.build()"       # 16.12: вкладка «Клуб» — раз в 5 минут
    n = 0
    while True:
        n += 1
        try:
            subprocess.run([sys.executable, "-c", club if n % 10 == 2 else code], cwd=str(Path(__file__).resolve().parent.parent / "engine"), timeout=60,
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        time.sleep(every)


class ViewOnly(Handler):
    """Телефон и другие устройства домашней сети: смотреть можно, записывать (решения, события) — нет."""

    def do_POST(self):
        self._send(403, {"error": "view only"})


def lan_ip():
    """Адрес этого компьютера в домашней сети или None. connect у UDP ничего не отправляет — только выбирает сетевую карту."""
    import ipaddress
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as k:
        try:
            k.connect(("192.0.2.1", 9))
            ip = k.getsockname()[0]
        except OSError:
            return None
    home = any(ipaddress.ip_address(ip) in ipaddress.ip_network(n) for n in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"))
    return ip if home else None


def serve_lan(port):
    """Держать просмотр на адресе домашней сети; роутер выдал другой адрес → переехать на него."""
    now, srv = None, None
    while True:
        ip = lan_ip()
        if ip != now:
            if srv:
                srv.shutdown()
                srv.server_close()
            now, srv = None, None
            if ip:
                try:
                    srv = ThreadingHTTPServer((ip, port), ViewOnly)
                    srv.daemon_threads = True
                    threading.Thread(target=srv.serve_forever, daemon=True).start()
                    now = ip
                    print(f"С телефона (тот же Wi-Fi, только просмотр): http://{ip}:{port}/", flush=True)
                except OSError as e:
                    print(f"Просмотр в домашней сети не открыт: {e}", flush=True)
        time.sleep(30)


def main():
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    global DATA
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8707)
    ap.add_argument("--data", default=str(DATA))
    ap.add_argument("--lan", action="store_true", help="открыть просмотр для устройств домашней сети")
    a = ap.parse_args()
    DATA = Path(a.data).resolve()
    DATA.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.daemon_threads = True
    print(f"Пульт: http://127.0.0.1:{a.port}/   данные: {DATA}", flush=True)
    if a.lan:
        threading.Thread(target=serve_lan, args=(a.port,), daemon=True).start()
    # 30.09: keep_staff_fresh отключён — просмотр памяти параллельно с прогоном мог подвесить хук (27.09, 19:42); карточку пишет advance
    srv.serve_forever()


if __name__ == "__main__":
    main()
