"""Окно игры с единственной кнопкой «OK»: прочитать, записать, закрыть. 30.03.2007: «not allowed to sign U18 players from Brazil»
осталось открытым после заявки на аренду, и прогон не мог нажать Continue. Запреты по странам помним — таких игроков больше не зовём."""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "fmhook")]
NO_U18 = HERE.parent / "data" / "no_u18.json"


def blocked():
    try:
        return json.load(open(NO_U18, encoding="utf-8"))
    except (OSError, ValueError):
        return []


def allowed(age, nation):
    return (age or 99) >= 18 or nation not in blocked()


def close():
    """Закрыть окно «OK». → его текст или None, если такого окна нет."""
    import fmapi
    import fmui as U
    if U.current_dialogs() != ["OK_DIALOG"]:
        return None
    b = [x for x in U.buttons(["ACTION_BUTTON"]) if x["abs"] != (0, 0) and x.get("text")]
    if len(b) != 1 or b[0]["text"].upper() != "OK":
        return None
    tx = " ".join(t[3] for t in U.screen_texts(("TEXT",)) if len(t[3]) > 10)[:300]
    m = re.search(r"not allowed to sign U18 players from ([A-Z][\w .'-]+?)\.", tx)
    if m and m[1] not in blocked():
        json.dump(blocked() + [m[1]], open(NO_U18, "w", encoding="utf-8"), ensure_ascii=False)
    U.press_addr(b[0]["addr"], None, "Сообщение игры: OK")
    U.wait(lambda: "OK_DIALOG" not in U.current_dialogs(), 3)
    # 21.12.2026: «X is injured, and is unavailable for this match» — игра сообщает о травме в прежнем составе; состав затем выбирается
    # заново без него (14.10.2015 Смирновс: «Вне основы: Smirnovs (травма)»). Известное сообщение — не тревога
    known = m or re.search(r"(?:is|are) (?:injured|suspended), and (?:is|are) unavailable for this match", tx)      # 22.12.2026: и про двоих («are»)
    fmapi.log({"type": "system" if known else "alert", "text": "Сообщение игры прочитано и закрыто", "detail": tx})
    # 23.12.2026 (01.02.2017): окно замен в плей-офф — «cannot select more than 22», «must have at least 4 players trained by the club»:
    # заявка не прошла по правилам, игра держит Continue → заявляем заново (наш выбор с проверкой квот, иначе выбор игры)
    if re.search(r"must select at least|cannot select more than|must have at least \d+ players trained", tx):
        try:
            import squad_register as SR
            SR.register()
        except Exception as e:
            fmapi.log({"type": "alert", "text": "Заявка на турнир не выполнена", "detail": repr(e)[:150]})
    return tx or "окно без текста"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import fmmem
    fmmem.attach()
    print(close())
