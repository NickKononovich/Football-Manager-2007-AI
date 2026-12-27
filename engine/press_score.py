"""Оценка ответа прессе: что сказать, чтобы команде было лучше (пользователь 16.12).
  python press_score.py          — разложить все ответы игры (news_catalog.json) по видам и показать неразобранные
  python press_score.py history  — как ответили бы на прошлые вопросы

Порядок: похвала своему игроку или команде > спокойная уверенность > уважение к сопернику > нейтрально > отмолчаться > самоуверенность > критика своих, грубость.
Исключения по смыслу вопроса: судья — только нейтрально (штраф); слух о переходе — «не собираемся», если не зовём, и «хотим», если зовём;
проиграли крупно — без оправданий и без похвалы игре; игрок правда плох (средняя ниже 6,3) — поддержать, а не «лучший в команде»."""
import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
# (вид, вес, слова)
RULES = [
    ("остаёмся в клубе", 9, r"want to stay|nothing more than to stay|i will certainly be staying|there's nowhere else in the world|couldn't dream of leaving|won't be leaving|talk about a new deal|offer me a new contract|reach an agreement with the board"),
    ("хвалим команду", 8, r"proved themselves the best|done wonders|done the club proud|great effort|excellent this season|can win anything|great achievement|can't wait for next season|future looks|bounce straight back|no doubts whatsoever|good chance of|beginning next season on a high|getting better|great team"),
    ("думаем уйти", -9, r"consider (?:my future|them|all of)|other challenges out there|most likely be leaving|not certain i will stay|may mean i won't stay|where i take my career|match my ambitions|don't feel the club share"),
    ("уходим из клуба", -9, r"time to move on|moving on|move on\b|fresh challenge|challenge .{0,30} could offer|no longer have the desire|as far as i can and|better suited to a club|left to give|had to apply|future now lies|right for me|time for a change|achieved what i set out|further my career|sacked|destiny is already|stale here|fans want me out"),
    ("теряем своего", -6, r"able to keep|keep hold of|hard to keep|he could go|for ever|further his career|but i just can't|persuade .{0,40} to stay|show me the money|break the bank"),
    ("грубость", -8, r"who's <|who's \w+\?$|what do you think i think|press are too quick|mountain|smacks of|waste my time|no time to answer|fill their newspapers|blown the team|hype|pinch of salt|one swallow|absolute rubbish|sour grapes|are just bitter|lighten up|idiot|joke|pathetic|disgrace|ridiculous|nonsense|stupid|laughable|moan|whing|excuse for|should be ashamed|cheat|shocking"),
    ("критика своих", -7, r"won't be missed|feel he'll be missed that much|still going to have to learn|hasn't done enough|grave danger|haven't been impressed|better than average|worst performance|best performance in the world|wasn't a bad performance|not .{0,20}strong enough|mid-table (?:squad|side)|no chance of|deserved to (?:get|be) relegated|remodel our squad|harsh lesson|too big to go down|need to replace some|no room for sentiment|getting any younger|won't be staying to defend|bring in (?:some )?(?:new|experienced)|running this risk|too pessimistic|(?:isn't|is not|not) ready|don't think .{0,60}(?:ready|person to cover)|get(?:ting)? replaced|not convinced|haven't been performing|this bunch|not been defending|prove to me|have to show me|socks up|be dropped|not (?:a )?strong enough|not one of them|much chance of|honestly see it continuing|judge him|looks unlikely|just can't see it|quite a lot of luck|poor result sooner|last forever|forget what winning|won't have any chance|having trouble|another keeper|need to tighten|fresh faces|new face|get some more players|conceding too many|hasn't been good|long way from the finished|still got a lot to learn|won't necessarily|don't think we'll necessarily|should come out on top|very tough indeed|feeling a bit of pressure|feel the pressure|let anyone down|be changes in|otherwise we|taught|wasn't good enough|weren't good enough|not good enough|not nearly good enough|let (?:me|us|the club|the fans|himself|themselves) down|dismal|poor performance|very poor|was poor|were poor|awful|terrible|disappointed with|unhappy with (?:him|his|my|the team|the players)|fairly average|seen better|"
                          r"can't see us|needs to (?:improve|work|buck|do more|prove)|must (?:improve|do better)|lacks?\b|lazy|not (?:up to|of the) (?:standard|required)|isn't (?:good|ready)|overrated|replaceable|struggle|drop him|axe|blame (?:him|the players|my)|out of his depth|mistakes? (?:cost|by)|inexcusable|unacceptable|embarrass"),
    ("давление", -3, r"eat my hat|cannot fail|no way .{0,40}cope|presenting us with any|by far the best|no reason why any of the rest|show .{0,30} how to play|won't complain|proves otherwise|will expect consistency|i expect (?:another|a|us to|nothing less)|really expect us|unbeatable|no-?one can (?:beat|stop)|will win (?:the|it|this)|going to win|easily|should (?:beat|win)|nothing less than|demand|must win|no excuses|should have won|deserved? (?:more|to win|better|at least)"),
    ("обида на судью", -5, r"unhappy with the decision|except the officials|decision cost|cost us|robbed|ruined the game|disgraceful decision|harshly done|blame the ref|referee (?:was wrong|got it wrong|had a)|not happy"),
    ("похвала игроку", 8, r"one of my best|vital part|(?:good|great|excellent|an good) debut|debut performance|better debut|debut today|fine (?:young )?player|major role|(?:massive|big) impact|great potential|promising|well for us|marvellous|bring more quality|step up|come in and do well|make it to the top|not let him leave|no way will he be leaving|not going anywhere|how it's staying|good player for this club|go from strength|miss a player of his|has the potential|done ok recently|certainly feel his absence|big loss|no hesitation in putting|first name on the team-?sheet|enjoying his football|excellent signing|great (?:player|signing|talent|prospect)|big player for us|key player|important (?:player|part)|fantastic|superb|outstanding|brilliant|deserves? (?:all|his|it|the|a lot|credit|great|praise)|full of confidence|in great form|did (?:really |very )?well|"
                          r"played (?:really |very )?well|credit to (?:him|the|my)|proud of|delighted (?:for|with)|pleased (?:for|with)|happy with (?:him|his|the|my)|bright future|big future|great asset|couldn't (?:have )?ask|well done|excellent (?:performance|display|game|season)|top class|quality player|more to come from|lot (?:more )?to offer|good to (?:finally )?see|great to (?:finally )?see|can't speak highly"),
    ("уверенность", 6, r"full confidence|essential part of my team|good enough squad|have the ability to improve|see much better performances|love to (?:be able to )?defend|great to defend|nothing better than to defend|hard work|once he gets used|what it takes|(?:handle|cope with) .{0,40}absence|(?:good|got) cover|won't be a problem|things will (?:improve|come right)|bound to improve|turn it round|basis for victory|see us beating|definitely have the quality|thrive on|very excited|prove them wrong|win them around|doing a job|here to do a job|manage the team|no concerns|couple of wins|keep battling|good start|right man for the job|keep searching for a win|put that right|cause (?:them|him) (?:a few )?problem|never been in question|nothing i can't handle|see a need to make any changes|confident|believe in|have (?:every )?(?:faith|confidence|belief)|i think we can win|we can (?:win|do|get|go)|in (?:great|good) form|shouldn't be underestimated but|play(?:ing)? (?:some )?(?:great|good|nice|well)|rise to the challenge|bounce back|good enough to|capable of|got (?:the )?(?:players|ability|quality)|team spirit|work(?:ing)? hard|positive|looking forward|"
                       r"hope (?:it|we|he|this|they)|really hope|build on|keep going|keep it going|adequate cover|squad (?:player|is strong|depth)|opportunity for|chance for|someone (?:else )?(?:to|can|will)|get by without"),
    ("уважение", 4, r"every right to feel aggrieved|have sympathy|no easy task|no illusions|much tougher|get(?:ting)? carried away|mark him tightly|pose a (?:great )?threat|solid as ever|up for this game|match them|won't be underestimating|aware of the threats|fancy their chances|could be tough|little bit careful|settle in|bound to be pressure|good (?:team|side|opposition)|respect|tough (?:game|match|opponents?|place|test)|difficult (?:game|match|place|to)|ability to cause us problems|dangerous|quality (?:side|team|opposition)|guard against complacency|feet on the ground|don't get carried|take (?:each|one) game|one game at a time|wish (?:him|them)|good luck|congratulat|they (?:played|deserved|defended|were the better)"),
    ("нейтрально", 2, r"never make predictions|fortune-teller|sat down with the board|board to talk about|need to strengthen|on the chin|spot on|doesn't make a team|part and parcel|any other player|endured such speculation|every week|team have played as a whole|not panic time|clicking|unlucky|these things happen|part of (?:the game|football)|just (?:want|ask|asking)|good performance|committed performance|difficult job|didn't see|view was blocked|see what happens|wait and see|we'll see|time will tell|concentrat|focus|matter for|up to (?:him|them|the)|not (?:thinking|worried|concerned|bothered)|doesn't (?:matter|bother)|one of a number|every game|it's only|early (?:days|in the season)|correct decision|got the decision|decision spot on|referee was right"),
    ("отмолчаться", -1, r"wish i could comment|couldn't possibly comment|won't help anyone|appropriate to comment|talk about my tactics|place to talk|single out|not be commenting|not making any comment|going to speculate|read the papers|press speculation|stay between|no comment|not going to (?:comment|answer|discuss)|don't (?:want|wish) to (?:comment|talk|discuss)|rather not|not willing to|not prepared to|nothing to say|not interested in talking|between (?:me|us|him)|private|keep .{0,20}to myself|not (?:got )?anything to say|superstitious"),
]
REF = re.compile(r"referee|official|decision|penalty|offside|incident", re.I)
RUMOUR = re.compile(r"speculation|plans to sign|never even heard of|players i'm looking at|love to make (?:him|\w+)|great addition|hope to make him", re.I)


def kind(text):
    """→ (вид, вес). Самый тяжёлый минус важнее плюса: «good player but …» с критикой — критика."""
    t = text.replace("’", "'").lower()
    hit = [(k, w) for k, w, rx in RULES if re.search(rx, t)]
    if not hit:
        return "не разобрано", 1
    bad = [x for x in hit if x[1] <= -5]
    if bad:
        return min(bad, key=lambda x: x[1])
    mute = [x for x in hit if x[0] == "отмолчаться"]
    if mute:
        return mute[0]
    if any(k == "давление" for k, _ in hit) and not any(k in ("похвала игроку", "уважение") for k, _ in hit):
        return "давление", -3
    return max(hit, key=lambda x: x[1])


def choose(options, question="", wanted=False, lost_by=0, rating=None):
    """options: [текст] → (номер, вид, почему). question — заголовок и текст письма."""
    ref = sum(bool(REF.search(o)) for o in options) >= 2
    rumour = sum(bool(RUMOUR.search(o)) for o in options) >= 2
    best = []
    for n, o in enumerate(options):
        k, w = kind(o)
        low = o.lower()
        if rumour:
            w = (9 if re.search(r"great signing|love to make|great addition|hope to make|big fan", low) else 3 if "number of players" in low else -2) if wanted else \
                (9 if "no plans to sign" in low else 4 if "pure speculation" in low else -8 if "rubbish" in low else 0)
            k = "слух: зовём" if wanted else "слух: не зовём"
        elif ref:
            calm = re.search(r"these things happen|didn't see|view was blocked|difficult job|can accept|correct decision|decision right|spot on|was right", low)
            w, k = (7 if re.search(r"these things happen|difficult job|didn't see|view was blocked", low) else 5) if calm else (0 if k == "отмолчаться" else -6), "судья"
        elif lost_by >= 2 and k in ("похвала игроку",) and re.search(r"team|performance|display|we played", low):
            w = 1
        elif rating is not None and rating < 6.3 and "team-sheet" in low:
            w = 3
        best.append((w, -n, k))
    w, n, k = max(best)
    return -n, k, w


def catalog():
    c = json.load(open(DATA / "news_catalog.json", encoding="utf-8"))
    out = []
    for n in ("PRE_MATCH_QUESTION_NEWS", "POST_MATCH_QUESTION_NEWS"):
        out += [x for x in c[n]["buttons"] if len(x) > 12]
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["history"]:
        seen = set()
        for line in open(DATA / "events.jsonl", encoding="utf-8"):
            if '"Ответ прессе"' not in line:
                continue
            e = json.loads(line)
            alt = e.get("alternatives") or []
            k = tuple(sorted(a[:50] for a in alt))
            if k in seen or not alt:
                continue
            seen.add(k)
            n, v, w = choose(alt)
            mark = " " if alt[n][:45] == (e.get("detail") or "")[:45] else "≠"
            print(mark, f"[{v}] {alt[n][:95]}" + (f"   БЫЛО: {e['detail'][:80]}" if mark == "≠" else ""))
    else:
        from collections import Counter
        L = catalog()
        K = [(kind(x), x) for x in L]
        print(len(L), Counter(k for (k, _), _ in K).most_common())
        for (k, w), x in K:
            if k == "не разобрано" or "-v" in sys.argv and k == sys.argv[-1]:
                print("  ", x[:125])
