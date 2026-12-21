"""
Milliy Hisobchi yangiliklar boti (tasdiqlash bilan).

Har ishga tushganda:
 1. Sizning tugma bosganingizni tekshiradi:
      ✅ Joylash   -> post kanalga chiqadi
      ❌ O'tkazish -> post tashlab yuboriladi
      Qoralamaga "javob" (reply) qilib o'z matningizni yozsangiz,
      kanalga sizning matningiz chiqadi (teglar va manba qo'shiladi).
 2. Manba kanallardan yangi postlarni oladi, eski teglar va reklamani
    tozalaydi, o'z teglarimizni qo'yadi va qoralamani SIZGA yuboradi.

Hammasi tekin: kanallar t.me/s/... ochiq sahifasidan o'qiladi
(API ID kerak emas), postlar Telegram Bot API orqali yuboriladi.
"""
import html
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

# ===================== SOZLAMALAR =====================
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])   # sizning Telegram ID raqamingiz
TARGET = os.environ.get("TARGET_CHANNEL") or "@milliy_hisobchi_uz"

# Manba kanallar: username -> (ko'rinadigan nom, kalit so'zlar filtri yoki None)
SOURCES = {
    "uz_buxgalter": ("Buxgalter.uz", None),
    "soliqnews": ("Soliq qo'mitasi", None),
    "centralbankuzbekistan": ("Markaziy bank", [
        "stavka", "kurs", "valyuta", "dollar", "inflyatsiya", "pul-kredit",
        "refinans", "ставк", "курс", "валют", "инфляц",
    ]),
    "lexuzofficial": ("Lex.uz", [
        "soliq", "buxgalter", "hisobot", "qqs", "ish haqi", "mehnat",
        "tadbirkor", "korxona", "bank", "kassa", "byudjet", "hisob",
    ]),
    # Yana qo'shish mumkin, masalan:
    # "buh_uz": ("Buxgalter.uz (rus)", None),
}

MAX_DRAFTS_PER_RUN = 5     # bir martada ko'pi bilan nechta qoralama
DRAFT_TTL_DAYS = 3         # shuncha kunda javob bo'lmasa, qoralama o'chadi
STATE_FILE = Path(__file__).with_name("state.json")

# Matnda shu so'z bo'lsa -> shu teg qo'yiladi
TAG_RULES = [
    (r"\bqqs\b|qo.shilgan qiymat|ндс", "#QQS"),
    (r"aylanma", "#aylanma_soliq"),
    (r"foyda solig", "#foyda_soligi"),
    (r"ish haqi|jshds|daromad solig|ндфл|зарплат", "#ish_haqi"),
    (r"mol-mulk solig|yer solig", "#mulk_soligi"),
    (r"hisobot|отчет|отчёт", "#hisobot"),
    (r"didox|faktura|счет-фактур", "#faktura"),
    (r"kassa|kkm|onlayn-nazorat", "#kassa"),
    (r"mehnat|xodim|ta.til|kadr", "#kadrlar"),
    (r"qonun|qaror|farmon|buyruq|постановлен|закон|указ", "#qonunchilik"),
    (r"asosiy stavka|refinans|ставк", "#asosiy_stavka"),
    (r"valyuta|kurs|dollar|валют|курс", "#valyuta_kursi"),
    (r"soliq|налог", "#soliq"),
    (r"buxgalter|бухгалтер", "#buxgalteriya"),
]
DEFAULT_TAGS = ["#yangilik"]

# Har bir post oxiridagi obuna chaqiruvi
SUBSCRIBE = f"✅ Obuna bo'ling 👉 {TARGET}"

# Ertalabki salom posti (Toshkent vaqti bilan). Tasdiqsiz, o'zi chiqadi.
TASHKENT = timezone(timedelta(hours=5))
MORNING_TIME = "08:10"

# Markaziy bank valyuta kurslari posti (cbu.uz). Tasdiqsiz, o'zi chiqadi.
# Faqat Markaziy bank yangi kurs e'lon qilgan kunlari chiqadi.
KURS_TIME = "09:00"
KURS_URL = "https://cbu.uz/uz/arkhiv-kursov-valyut/json/"
KURS_LIST = [("USD", "🇺🇸"), ("EUR", "🇪🇺"), ("RUB", "🇷🇺"),
             ("GBP", "🇬🇧"), ("CNY", "🇨🇳"), ("KZT", "🇰🇿")]
HIKMATLAR = [
    "Hisobli do'st ayrilmas.",
    "Tomchi-tomchi ko'l bo'lur.",
    "Sabr tagi — sariq oltin.",
    "Ilm — baxt keltirar, bilim — taxt keltirar.",
    "Yetti o'lchab, bir kes.",
    "Mehnatning tagi — rohat.",
    "Bugungi ishni ertaga qo'yma.",
    "Ko'z — qo'rqoq, qo'l — botir.",
    "Erta turgan yigitning rizqi ortar.",
    "O'qigan o'zar, o'qimagan to'zar.",
    "Bilmaganni so'rab o'rgangan olim, orlanib so'ramagan o'ziga zolim.",
    "Ish ishtaha ochar, dangasa ishdan qochar.",
    "Qatra-qatra yig'ilib daryo bo'lur.",
    "Aql — yoshda emas, boshda.",
    "Har ishning vaqti bor.",
    "Ko'p o'qigan ko'p bilar.",
    "Har bir so'm hisobini bilgan boyib ketar.",
    "Oz-oz o'rganib dono bo'lur.",
    "Kuch — birlikda.",
    "Ilmsiz bir yashar, ilmli ming yashar.",
    "Mehnat qilsang, rohat ko'rasan.",
    "Tejagan — topgan.",
    "Ishonchli hisob — ishonchli biznes.",
    "Kichik xato — katta jarima: hisobotni vaqtida topshiring.",
    "Bilim — tuganmas boylik.",
    "Ishni boshlash — yarmini qilish.",
    "Rejali ish — natijali ish.",
    "Daraxt mevasi bilan, inson mehnati bilan.",
    "Bir kun qilingan ish emas, har kungi odat natija beradi.",
]

# Manba kanal reklamasini olib tashlash uchun satrlar
JUNK_LINE = re.compile(
    r"(obuna bo.ling|kanalimiz|подпис|наш канал|t\.me/|@\w+bot\b)", re.I
)
# ======================================================

API = f"https://api.telegram.org/bot{BOT_TOKEN}"


def tg(method, **data):
    for k, v in list(data.items()):
        if isinstance(v, (dict, list)):
            data[k] = json.dumps(v)
    r = requests.post(f"{API}/{method}", data=data, timeout=30)
    j = r.json()
    if not j.get("ok"):
        raise RuntimeError(f"{method}: {j.get('description')}")
    return j["result"]


def load_state():
    if STATE_FILE.exists():
        s = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    else:
        s = {}
    s.setdefault("last", {})
    s.setdefault("drafts", {})
    s.setdefault("offset", 0)
    return s


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1),
                          encoding="utf-8")


# ---------------- manbalarni o'qish ----------------
def fetch_posts(channel):
    """t.me/s/<kanal> sahifasidan oxirgi postlarni oladi."""
    r = requests.get(f"https://t.me/s/{channel}",
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    posts = []
    for msg in soup.select("div.tgme_widget_message[data-post]"):
        post_id = int(msg["data-post"].split("/")[-1])
        text_div = msg.select_one("div.tgme_widget_message_text")
        text = ""
        if text_div:
            for br in text_div.find_all("br"):
                br.replace_with("\n")
            text = text_div.get_text()
        photo = None
        pw = msg.select_one("a.tgme_widget_message_photo_wrap")
        if pw and "background-image" in pw.get("style", ""):
            m = re.search(r"url\('(.+?)'\)", pw["style"])
            if m:
                photo = m.group(1)
        posts.append({"id": post_id, "text": text.strip(), "photo": photo})
    return sorted(posts, key=lambda p: p["id"])


def clean_text(text, channel):
    text = re.sub(r"#\w+", "", text)                       # eski teglar
    text = re.sub(rf"@{channel}\b", "", text, flags=re.I)  # manba @nomi
    lines = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln for ln in lines if not JUNK_LINE.search(ln)]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def make_tags(text):
    low = text.lower()
    tags = [tag for pattern, tag in TAG_RULES if re.search(pattern, low)]
    return " ".join(list(dict.fromkeys(tags))[:4] or DEFAULT_TAGS)


def make_footer(text, channel, post_id, source_name):
    link = f"https://t.me/{channel}/{post_id}"
    return (f"\n\n{make_tags(text)}\n\n"
            f"📌 Manba: <a href=\"{link}\">{html.escape(source_name)}</a>\n"
            f"{SUBSCRIBE}")


def compose(body_plain, footer, has_photo):
    limit = 1024 if has_photo else 4096
    body = html.escape(body_plain, quote=False)
    room = limit - len(footer) - 5
    if len(body) > room:
        body = body[:room].rsplit(" ", 1)[0] + " …"
    return body + footer


def send(chat_id, text, photo, buttons=None):
    extra = {"reply_markup": {"inline_keyboard": buttons}} if buttons else {}
    if photo:
        try:
            return tg("sendPhoto", chat_id=chat_id, photo=photo,
                      caption=text, parse_mode="HTML", **extra)
        except Exception as e:
            print(f"rasm o'tmadi, matn yuboriladi: {e}")
    return tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
              disable_web_page_preview=True, **extra)


# ---------------- tasdiqlash ----------------
def notify(text):
    try:
        tg("sendMessage", chat_id=ADMIN_CHAT_ID, text=text)
    except Exception as e:
        print(f"xabar yuborilmadi: {e}")


def remove_buttons(draft):
    try:
        tg("editMessageReplyMarkup", chat_id=ADMIN_CHAT_ID,
           message_id=draft["msg_id"], reply_markup={"inline_keyboard": []})
    except Exception:
        pass


def publish(key, draft, custom_body=None):
    body = custom_body if custom_body is not None else draft["body"]
    photo = draft["photo"]
    text = compose(body, draft["footer"], bool(photo))
    send(TARGET, text, photo)
    print(f"[{key}] kanalga joylandi")


def process_answers(state):
    drafts = state["drafts"]
    by_msg = {d["msg_id"]: k for k, d in drafts.items()}
    updates = tg("getUpdates", offset=state["offset"], timeout=0,
                 allowed_updates=["callback_query", "message"])
    for u in updates:
        state["offset"] = u["update_id"] + 1

        cq = u.get("callback_query")
        if cq:
            if cq["from"]["id"] != ADMIN_CHAT_ID:
                continue
            action, _, key = cq.get("data", "").partition(":")
            draft = drafts.get(key)
            if not draft:
                tg("answerCallbackQuery", callback_query_id=cq["id"],
                   text="Bu qoralama allaqachon ko'rib chiqilgan")
                continue
            try:
                if action == "ok":
                    publish(key, draft)
                    note = "✅ Kanalga joylandi"
                else:
                    note = "❌ O'tkazib yuborildi"
                tg("answerCallbackQuery", callback_query_id=cq["id"], text=note)
            except Exception as e:
                # callback eskirgan bo'lishi mumkin — bu muhim emas
                print(f"[{key}] {e}")
                if action == "ok" and "answerCallbackQuery" not in str(e):
                    notify(f"⚠️ Joylab bo'lmadi: {e}")
                    continue
            remove_buttons(draft)
            drafts.pop(key, None)
            continue

        msg = u.get("message")
        if msg and msg.get("chat", {}).get("id") == ADMIN_CHAT_ID:
            reply = msg.get("reply_to_message")
            key = by_msg.get(reply["message_id"]) if reply else None
            if key and key in drafts and msg.get("text"):
                try:
                    publish(key, drafts[key], custom_body=msg["text"])
                    notify("✅ Sizning matningiz bilan kanalga joylandi")
                    remove_buttons(drafts[key])
                    drafts.pop(key, None)
                except Exception as e:
                    notify(f"⚠️ Joylab bo'lmadi: {e}")
            elif msg.get("text", "").startswith("/start"):
                notify("Bot ishlayapti. Yangi qoralamalar shu yerga keladi.")

    # eskirgan qoralamalarni tozalash
    now = time.time()
    for key in [k for k, d in drafts.items()
                if now - d["created"] > DRAFT_TTL_DAYS * 86400]:
        remove_buttons(drafts.pop(key))


# ---------------- yangi qoralamalar ----------------
def make_drafts(state):
    made = 0
    for channel, (name, keywords) in SOURCES.items():
        try:
            posts = fetch_posts(channel)
        except Exception as e:
            print(f"[{channel}] o'qib bo'lmadi: {e}")
            continue
        if not posts:
            continue
        last = state["last"].get(channel)
        if last is None:
            # Birinchi ishga tushishda eski postlar to'kilib ketmasin
            state["last"][channel] = posts[-1]["id"]
            print(f"[{channel}] boshlang'ich nuqta: {posts[-1]['id']}")
            continue
        for p in posts:
            if p["id"] <= last or made >= MAX_DRAFTS_PER_RUN:
                continue
            state["last"][channel] = p["id"]
            body = clean_text(p["text"], channel)
            if not body:
                continue
            if keywords and not any(k in body.lower() for k in keywords):
                continue
            key = f"{channel}-{p['id']}"
            if key in state["drafts"]:
                continue
            footer = make_footer(body, channel, p["id"], name)
            preview = compose(body, footer, bool(p["photo"]))
            buttons = [[{"text": "✅ Joylash", "callback_data": f"ok:{key}"},
                        {"text": "❌ O'tkazish", "callback_data": f"no:{key}"}]]
            try:
                sent = send(ADMIN_CHAT_ID, preview, p["photo"], buttons)
            except Exception as e:
                print(f"[{key}] qoralama yuborilmadi: {e}")
                continue
            state["drafts"][key] = {
                "msg_id": sent["message_id"], "body": body, "footer": footer,
                "photo": p["photo"], "created": time.time(),
            }
            made += 1
            print(f"[{key}] qoralama sizga yuborildi")
            time.sleep(2)
    return made


def morning_text(now):
    day = now.timetuple().tm_yday
    hikmat = HIKMATLAR[day % len(HIKMATLAR)]
    return (f"🌅 <b>Assalomu alaykum, hurmatli hisobchilar!</b> ☀️\n\n"
            f"💬 <i>{html.escape(hikmat, quote=False)}</i>\n\n"
            f"Kuningiz unumli, hisob-kitoblaringiz aniq bo'lsin! 📊✨\n\n"
            f"#xayrli_tong #hikmat\n{SUBSCRIBE}")


def morning_post(state):
    """Har kuni ertalab MORNING_TIME dan keyin bir marta salom posti."""
    now = datetime.now(TASHKENT)
    today = now.strftime("%Y-%m-%d")
    if state.get("morning_date") == today:
        return
    if now.strftime("%H:%M") < MORNING_TIME or now.hour >= 11:
        return  # 11:00 dan keyin kechikkan salomni yubormaymiz
    text = morning_text(now)
    try:
        tg("sendMessage", chat_id=TARGET, text=text, parse_mode="HTML")
        state["morning_date"] = today
        print("ertalabki salom joylandi")
    except Exception as e:
        print(f"ertalabki salom yuborilmadi: {e}")


def fmt_sum(x):
    whole, _, frac = f"{x:,.2f}".partition(".")
    return whole.replace(",", " ") + "," + frac


def kurs_text():
    """Markaziy bank rasmiy kurslari. (matn, kurs sanasi) qaytaradi."""
    data = requests.get(KURS_URL, timeout=30).json()
    by = {d["Ccy"]: d for d in data}
    date = by["USD"]["Date"]
    lines = []
    for ccy, flag in KURS_LIST:
        d = by.get(ccy)
        if not d:
            continue
        rate, diff = float(d["Rate"]), float(d["Diff"])
        arrow = "🔺" if diff > 0 else ("🔻" if diff < 0 else "➖")
        nom = d.get("Nominal", "1")
        lines.append(f"{flag} {nom} {ccy} = <b>{fmt_sum(rate)}</b> so'm "
                     f"{arrow} {diff:+.2f}")
    text = (f"💱 <b>Markaziy bankning rasmiy valyuta kurslari</b>\n"
            f"📅 {date} dan amal qiladi\n\n" + "\n".join(lines) +
            f"\n\n📌 Manba: <a href=\"https://cbu.uz\">cbu.uz</a>\n"
            f"#valyuta_kursi #markaziy_bank\n{SUBSCRIBE}")
    return text, date


def kurs_post(state):
    """Kunda bir marta, Markaziy bank yangi kurs e'lon qilgan bo'lsa."""
    now = datetime.now(TASHKENT)
    if now.strftime("%H:%M") < KURS_TIME or now.hour >= 18:
        return
    try:
        text, date = kurs_text()
        if state.get("kurs_date") == date:
            return  # bu kurslar allaqachon joylangan (masalan, dam olish kuni)
        tg("sendMessage", chat_id=TARGET, text=text, parse_mode="HTML",
           disable_web_page_preview=True)
        state["kurs_date"] = date
        print(f"valyuta kurslari joylandi ({date})")
    except Exception as e:
        print(f"valyuta kurslari yuborilmadi: {e}")


def run_test(state):
    """Sinov: har bir post turidan bittadan namunani SIZGA yuboradi."""
    notify("🧪 SINOV: quyida har bir post turidan bittadan namuna. "
           "Salom va kurs posti har kuni kanalga o'zi chiqadi; "
           "yangiliklar esa tugma bosganingizdan keyin chiqadi.")
    try:
        tg("sendMessage", chat_id=ADMIN_CHAT_ID, parse_mode="HTML",
           text=morning_text(datetime.now(TASHKENT)))
    except Exception as e:
        notify(f"⚠️ Salom namunasi chiqmadi: {e}")
    try:
        ktext, kdate = kurs_text()
        tg("sendMessage", chat_id=ADMIN_CHAT_ID, parse_mode="HTML",
           text=ktext, disable_web_page_preview=True)
        # shu kurslar bugun kanalga qayta chiqmasin; keyingi yangi kurs chiqadi
        state["kurs_date"] = kdate
    except Exception as e:
        notify(f"⚠️ Kurs namunasi chiqmadi: {e}")
    for channel, (name, keywords) in SOURCES.items():
        try:
            posts = fetch_posts(channel)
        except Exception as e:
            notify(f"⚠️ {name} kanalini o'qib bo'lmadi: {e}")
            continue
        for p in reversed(posts):
            body = clean_text(p["text"], channel)
            if not body:
                continue
            if keywords and not any(k in body.lower() for k in keywords):
                continue
            key = f"{channel}-{p['id']}"
            if key in state["drafts"]:
                break
            footer = make_footer(body, channel, p["id"], name)
            preview = compose(body, footer, bool(p["photo"]))
            buttons = [[{"text": "✅ Joylash", "callback_data": f"ok:{key}"},
                        {"text": "❌ O'tkazish", "callback_data": f"no:{key}"}]]
            try:
                sent = send(ADMIN_CHAT_ID, preview, p["photo"], buttons)
                state["drafts"][key] = {
                    "msg_id": sent["message_id"], "body": body,
                    "footer": footer, "photo": p["photo"],
                    "created": time.time(),
                }
            except Exception as e:
                notify(f"⚠️ {name} namunasi chiqmadi: {e}")
            time.sleep(2)
            break
        else:
            notify(f"ℹ️ {name}: oxirgi postlar orasida mos post topilmadi.")


def main():
    state = load_state()
    try:
        process_answers(state)
    except Exception as e:
        print(f"javoblarni o'qib bo'lmadi: {e}")
    if state.pop("test", False):
        run_test(state)
    morning_post(state)
    kurs_post(state)
    made = make_drafts(state)
    save_state(state)
    print(f"Yangi qoralamalar: {made}, kutilayotgan: {len(state['drafts'])}")


if __name__ == "__main__":
    main()
