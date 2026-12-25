"""
"Siroj Sherbutayev | Buxgalter" kanali yangiliklar boti (tasdiqlash bilan).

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
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

import uslub

# ===================== SOZLAMALAR =====================
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_CHAT_ID = int(os.environ["ADMIN_CHAT_ID"])   # sizning Telegram ID raqamingiz
KANAL = "@buxgalter_sherbutayev"
# GitHub sozlamasida eski manzil qolib ketgan bo'lsa ham post yangi kanalga chiqadi
ESKI_NOMLAR = ("milliy_hisobchi_uz", "sherbutayevbuxgalter")
TARGET = os.environ.get("TARGET_CHANNEL") or KANAL
if TARGET.strip().lstrip("@").lower() in ESKI_NOMLAR:
    TARGET = KANAL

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
    # Adliya vazirligi: hamma soha bo'yicha yozadi, faqat buxgalterga keraklisi olinadi
    "huquqiyaxborot": ("Huquqiy axborot (Adliya vazirligi)", "HUQUQ"),
    # Prezident va Hukumat — faqat buxgalteriya/soliq/moliyaga oid postlar
    "shmirziyoyev": ("Prezident matbuot xizmati", "FISKAL"),
    "portal_gov_uz": ("Hukumat portali (gov.uz)", "FISKAL"),
    # Boshqa buxgalteriya kanallari — faqat RASMIY yangiliklar olinadi
    "murod_muhamedjanov": ("Murod Muhamedjanov | UTAX", "RASMIY"),
    "Adham_Mirzaxmadov_buxgalteriya": ("Adham Mirzaxmadov", "RASMIY"),
    "Akbarbek_Mustaqimov": ("Akbarbek Mustaqimov", "RASMIY"),
}

# Yangiliklar tasdiqsiz, DARHOL kanalga chiqadi (sizga nusxa + "O'chirish" tugmasi)
AUTO_PUBLISH = True
# Manba rasmi o'rniga har doim o'zimizning mavzuli kartamiz qo'yiladi
OWN_IMAGES = True

# Boshqa kanallardan faqat rasmiy hujjat/idoraga oid postlar olinadi
RASMIY_RE = re.compile(
    r"\b(pf|pq|vmq|o.rq|ўрқ|пф|пқ|пп|уп)[-–\s]?\d+|qaror|farmon|qonun|"
    r"soliq qo.mita|markaziy bank|vazirlar mahkamasi|moliya vazirligi|"
    r"lex\.uz|nizom|buyru|kuchga kir|o.zgartirish kiritil|"
    r"постановлен|указ|закон|налогов\w* комитет|центральн\w* банк|"
    r"кабинет\w* министр|министерств\w* финанс|вступ\w* в силу", re.I)
# Reklama / kurs sotuvi — olinmaydi
REKLAMA_RE = re.compile(
    r"reklama|aksiya|chegirma|kursga yozil|kursimiz|ro.yxatdan o.ting|"
    r"joylar soni|narxi:|so.m dan|1xbet|\bbet\b|konsultatsiya uchun|"
    r"murojaat uchun|xizmatlarimiz|реклам|скидк|акци|запис\w* на курс|"
    r"вебинар|marafon|vebinar|giveaway|konkurs", re.I)

# Prezident va hukumat kanallari uchun qattiq filtr: shu so'zlardan biri bo'lsa olinadi
FISKAL = [
    "soliq", "qqs", "qo'shilgan qiymat", "buxgalter", "hisobot", "byudjet",
    "ish haqi", "eng kam", "pensiya", "bojxona", "imtiyoz", "jarima",
    "aylanma", "daromad", "moliya", "kredit", "stavka", "tadbirkor",
    "yatt", "korxona", "to'lov", "ijtimoiy soliq", "mol-mulk",
    "налог", "ндс", "бухгалт", "бюджет", "зарплат", "льгот", "предприним",
    "пенси", "таможен", "штраф", "кредит", "ставк",
]
# "Huquqiy axborot" uchun: soliq, ish haqi, mehnat, bojxona, tadbirkorlik mavzulari...
HUQUQ_RE = re.compile(
    r"\bsoli[qg]|\bqqs|qo.shilgan qiymat|buxgalter|moliyaviy hisobot|bojxona to.lov|"
    r"mehnat (shartnoma|kodeks|ta.til|daftar)|mehnatga haq to.lash|eng kam ish haqi|"
    r"ish beruvchi|bazaviy hisoblash miqdori (?:etib|\d)|hisobvaraq-faktura|"
    r"onlayn-nazorat|kassa apparat|naqd pul|tadbirkorlik subyekt|\bpenya", re.I)
# ...lekin bular kerak emas
HUQUQ_YOQ = re.compile(
    r"viktorina|quiz|tibbiyot|shifokor|ilmiy daraja|dissertatsiya|ipoteka|"
    r"sanatoriy|jinoyat|nikoh|meros|batafsil video|migrant", re.I)
# Buxgalter.uz ning pullik vebinar, kurs va gazeta obunasi e'lonlari - olinmaydi
SOTUV_RE = re.compile(
    r"vebinar|\bseminar|obuna kampaniya|obuna shartnoma|gazetalariga obuna|obunani rasmiylash|"
    r"gazeta\.norma|norma.{0,3} kompaniyasidan|bonuslar|sovg.alar|chegirma|promokod|"
    r"kursga yozil|kursimiz|ro.yxatdan o.tish\s*(>|havola)|joylar soni|tarifni tanla", re.I)
SOTUVCHI = {"uz_buxgalter"}
CHECK_EVERY = 300
# ---- Kanalga kuniga nechta yangilik chiqadi ----
KUNIGA = 4                 # kuniga ko'pi bilan shuncha yangilik (eng muhimlari)
ORALIQ_DAQ = 150           # ikki yangilik orasidagi eng kam vaqt, daqiqa
CHIQISH_VAQTI = ("09:30", "20:00")   # yangiliklar shu oraliqda chiqadi
SHOSHILINCH = 11           # shundan yuqori ball: oraliq kutilmaydi, kuniga 1 ta ortiq ham mumkin
ENG_KAM_BALL = 4           # bundan past balli post umuman navbatga olinmaydi
NAVBAT_SOAT = 20           # navbatda shuncha soat turib chiqmasa, eskirgan hisoblanadi
UZAYMADI_POSTI = False     # "to'lov vaqti uzaytirilmadi" posti (True bo'lsa yana chiqadi)
# Kanalga keraksiz: tabrik, efir e'loni, so'rovnoma, uchrashuv...
KERAKMAS_RE = re.compile(
    r"tabrikla|muborakbod|yubiley|faxriy unvon|ta'ziya|translyatsiya|jonli efir|matbuot anjumani|"
    r"ochiq muloqot|so'rovnoma|hamjamiyat|ishtirok etishga taklif|vakansiya|ishga taklif|"
    r"tashrif buyur|delegatsiya|memorandum|forum|sport|musobaqa|konsert", re.I)
BALLAR = [
    (4, r"\bqonun\b|qonuni|qaror|farmon|\b(pf|pq|vmq)\b|kuchga kir|o'zgartirish kirit|joriy etil|yangi tartib|bekor qilin"),
    (3, r"so'nggi kun|oxirgi kun|muddat|gacha (topshir|to'la)|uzaytiril|kechiktirmay"),
    (3, r"\bqqs|qo'shilgan qiymat|daromad soli|ijtimoiy soli|foyda soli|aylanma soli|aylanmadan|mol-mulk soli"),
    (3, r"ish haqi|bazaviy hisoblash|\bbhm\b|asosiy stavka|mehnat shartnoma|ta'til"),
    (2, r"hisobot|faktura|buxgalter"),
    (2, r"bhms|mhms|auditor"),
    (2, r"jarima|penya|imtiyoz|qo'llanma|markirovka|kassa apparat|onlayn-nazorat|qaytaril|kamay|oshiril"),
    (1, r"2027"),
    (-4, r"loyiha|konsepsiya|konseptual|strategiya|muhokama"),
    (-3, r"firibgar|soxta|inflyatsiya ko'rsatkich|sovuq suv"),
]
# To'lov hujjatlarini qabul qilish vaqti ("reys") — tezkor, TASDIQSIZ joylanadi
REYS_KANALLAR = ["Adham_Mirzaxmadov_buxgalteriya"]
REYS_EVERY = 60            # soniyada bir tekshirish (ish kunlari 14:00–19:30)          # manbalarni necha soniyada bir tekshirish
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
    r"(obuna bo.ling|kanalimiz|kanalga ulanish|каналга уланиш|подпис|наш канал|t\.me/|@\w+bot\b)", re.I
)
# ======================================================

API = f"https://api.telegram.org/bot{BOT_TOKEN}"


def tg(method, **data):
    for k, v in list(data.items()):
        if isinstance(v, (dict, list)):
            data[k] = json.dumps(v)
    wait = int(data.get("timeout", 0)) + 30
    r = requests.post(f"{API}/{method}", data=data, timeout=wait)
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
    for d in s["drafts"].values():  # kutilayotgan qoralamalarda eski nom qolmasin
        for eski in ESKI_NOMLAR:
            d["footer"] = d["footer"].replace("@" + eski, KANAL)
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
        tm = msg.select_one("time[datetime]")
        posts.append({"id": post_id, "text": text.strip(), "photo": photo,
                      "date": tm["datetime"] if tm else ""})
    return sorted(posts, key=lambda p: p["id"])


def clean_text(text, channel):
    # "#2027_йил_1_январдан" — bu teg emas, xabarning muhim qismi
    text = re.sub(r"#(\d{4})_(йил|yil)_(\d{1,2})_(\w+)",
                  r"\1-\2 \3-\4:", text)
    text = re.sub(r"#\w+", "", text)                       # eski teglar
    text = re.sub(rf"@{channel}\b", "", text, flags=re.I)  # manba @nomi
    lines = [ln.rstrip() for ln in text.splitlines()]
    lines = [ln for ln in lines if not JUNK_LINE.search(ln)]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


KIRILL = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ё": "yo", "ж": "j",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n",
    "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "x", "ц": "s", "ч": "ch", "ш": "sh", "ъ": "'", "ь": "", "э": "e",
    "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'", "ҳ": "h",
}
UNLI = set("аеёиоуэюяўАЕЁИОУЭЮЯЎ")


def to_latin(text):
    """O'zbek kirill matnini lotinga o'giradi (rus matniga tegmaydi).
    Shuningdek ö, ğ, ş, ç kabi harflarni odatiy o', g', sh, ch ga almashtiradi."""
    for a, b in (("ö", "o'"), ("Ö", "O'"), ("ğ", "g'"), ("Ğ", "G'"),
                 ("ş", "sh"), ("Ş", "Sh"), ("ç", "ch"), ("Ç", "Ch")):
        text = text.replace(a, b)
    if not re.search(r"[ўқғҳЎҚҒҲ]", text):
        return text  # o'zbek kirilli emas (masalan, rus tili)
    out = []
    for i, ch in enumerate(text):
        low = ch.lower()
        if low == "е":
            prev = text[i - 1] if i else " "
            lat = "ye" if (not prev.isalpha() or prev in UNLI
                           or prev in "ъьЪЬ") else "e"
        elif low == "ъ" and text[i + 1:i + 2] in ("е", "Е"):
            continue  # "субъект" -> "subyekt"
        elif low in KIRILL:
            lat = KIRILL[low]
        else:
            out.append(ch)
            continue
        if ch != low and lat:
            nxt = text[i + 1] if i + 1 < len(text) else ""
            lat = lat.upper() if (nxt.isupper() and len(lat) > 1) else \
                lat[0].upper() + lat[1:]
        out.append(lat)
    return "".join(out)


TEMA_EMOJI = [("#QQS", "🧾"), ("#asosiy_stavka", "🏦"), ("#valyuta_kursi", "💱"),
              ("#qonunchilik", "⚖️"), ("#ish_haqi", "💰"), ("#kadrlar", "👥"),
              ("#hisobot", "📊"), ("#faktura", "📄"), ("#kassa", "🧮"),
              ("#mulk_soligi", "🏠"), ("#soliq", "💼")]
BATAFSIL = re.compile(r"(batafsil|подробн|батафсил|batafsil o'qish)", re.I)


def beautify(body, tags):
    """Manba matnini o'z uslubimizda bezaydi (uslub.py). tags — post osti (footer)."""
    return uslub.beza(to_latin(body), 1024 - uslub.uzunlik(tags) - 6)


def make_tags(text):
    low = text.lower()
    tags = [tag for pattern, tag in TAG_RULES if re.search(pattern, low)]
    return " ".join(list(dict.fromkeys(tags))[:4] or DEFAULT_TAGS)


def make_footer(text, channel, post_id, source_name):
    link = f"https://t.me/{channel}/{post_id}"
    return (f"\n\n{make_tags(text)}\n\n"
            f"🔗 <a href=\"{link}\">Batafsil — {html.escape(source_name)}</a>\n"
            f"{SUBSCRIBE}")


def compose(body_plain, footer, has_photo, pretty=None):
    """pretty — beautify() natijasi (HTML). Bo'lmasa oddiy matn ishlatiladi."""
    limit = 1024 if has_photo else 4096
    room = limit - uslub.uzunlik(footer) - 5
    if pretty:
        if uslub.uzunlik(pretty) <= room:
            return pretty + footer
        # uzun bo'lsa — HTML buzilmasligi uchun sarlavha + qisqa matn
        head, _, tail = pretty.partition("\n\n")
        tail = re.sub(r"<[^>]+>", "", tail)
        cut = room - len(head) - 6
        tail = tail[:max(cut, 0)].rsplit(" ", 1)[0] + " …" if cut > 20 else ""
        return f"{head}\n\n{tail}".strip() + footer
    body = html.escape(body_plain, quote=False)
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
    pretty = None if custom_body is not None else draft.get("pretty")
    text = compose(body, draft["footer"], bool(photo), pretty)
    send(TARGET, text, photo)
    print(f"[{key}] kanalga joylandi")


def process_answers(state, poll=0):
    drafts = state["drafts"]
    by_msg = {d["msg_id"]: k for k, d in drafts.items()}
    updates = tg("getUpdates", offset=state["offset"], timeout=poll,
                 allowed_updates=["callback_query", "message"])
    for u in updates:
        state["offset"] = u["update_id"] + 1

        cq = u.get("callback_query")
        if cq:
            if cq["from"]["id"] != ADMIN_CHAT_ID:
                continue
            action, _, key = cq.get("data", "").partition(":")
            if action == "del":
                try:
                    tg("deleteMessage", chat_id=TARGET, message_id=int(key))
                    note = "🗑 Kanaldan o'chirildi"
                    tg("editMessageReplyMarkup", chat_id=ADMIN_CHAT_ID,
                       message_id=cq["message"]["message_id"],
                       reply_markup={"inline_keyboard": []})
                except Exception as e:
                    note = f"O'chirib bo'lmadi: {str(e)[:150]}"
                try:
                    tg("answerCallbackQuery", callback_query_id=cq["id"], text=note)
                except Exception:
                    pass
                continue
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


# ---------------- yangiliklar uchun rasm-karta ----------------
KARTA_TEMA = [  # (teg, yozuv, rang1, rang2)
    ("#QQS", "QQS", "#5b2a86", "#9b4dca"),
    ("#asosiy_stavka", "MARKAZIY BANK", "#0b3d2e", "#1f7a5a"),
    ("#valyuta_kursi", "VALYUTA", "#0b3d2e", "#1f7a5a"),
    ("#qonunchilik", "QONUNCHILIK", "#3a1c12", "#9a4a24"),
    ("#ish_haqi", "ISH HAQI", "#12406b", "#2b7bc0"),
    ("#kadrlar", "KADRLAR", "#12406b", "#2b7bc0"),
    ("#hisobot", "HISOBOT", "#1d2a6b", "#4459c9"),
    ("#faktura", "FAKTURA", "#1d2a6b", "#4459c9"),
    ("#kassa", "KASSA", "#5a3a07", "#c58a12"),
    ("#mulk_soligi", "MULK SOLIG'I", "#5a3a07", "#c58a12"),
    ("#soliq", "SOLIQ", "#0d3b6e", "#1f6fb2"),
]


def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


# Mavzuga qarab rasm (ikonka): (naqsh, ikonka)
IKON_RULES = [
    (r"muddat|gacha topshir|kechiktir|uzaytiril|vaqt|soat|срок|продлен", "soat"),
    (r"ta.lim|o.quv|yosh|talaba|o.qituvchi|maktab|universitet|kurs\b|обучен|молод", "kitob"),
    (r"ish haqi|xodim|mehnat|kadr|pensiya|ijtimoiy|зарплат|работник|пенси", "odamlar"),
    (r"valyuta|kurs|dollar|bank|kredit|stavka|валют|банк|кредит|ставк", "bank"),
    (r"hisobot|statistika|balans|отчет|отчёт|статист", "grafik"),
    (r"kassa|kkm|naqd|chek|касс", "kalkulyator"),
    (r"qonun|qaror|farmon|sud|jarima|huquq|закон|постанов|указ|штраф", "tarozi"),
    (r"soliq|qqs|faktura|didox|bojxona|налог|ндс|фактур", "hujjat"),
]


def ikon_tanla(text):
    low = (text or "").lower()
    return next((ik for pat, ik in IKON_RULES if re.search(pat, low)), "gazeta")


def draw_icon(img, kind, cx, cy, s):
    """Oq rangdagi oddiy mavzuli ikonka (Pillow bilan chiziladi)."""
    from PIL import Image, ImageDraw
    big = Image.new("RGBA", (s * 4, s * 4), (0, 0, 0, 0))  # silliq chiziq uchun 4x
    d = ImageDraw.Draw(big)
    S = s * 4
    W = (255, 255, 255, 255)
    lw = max(6, S // 28)
    # orqa doira
    d.ellipse([0, 0, S - 1, S - 1], fill=(255, 255, 255, 40))
    c = S // 2
    u = S / 10
    if kind == "soat":
        d.ellipse([c - 3.3 * u, c - 3.3 * u, c + 3.3 * u, c + 3.3 * u], outline=W, width=lw)
        for i in range(12):
            import math
            a = math.pi * 2 * i / 12
            r1, r2 = 2.7 * u, 3.0 * u
            d.line([(c + r1 * math.sin(a), c - r1 * math.cos(a)),
                    (c + r2 * math.sin(a), c - r2 * math.cos(a))], fill=W, width=lw // 2)
        d.line([(c, c), (c, c - 2.2 * u)], fill=W, width=lw)
        d.line([(c, c), (c + 1.6 * u, c + 0.9 * u)], fill=W, width=lw)
        d.ellipse([c - 0.3 * u, c - 0.3 * u, c + 0.3 * u, c + 0.3 * u], fill=W)
    elif kind == "kitob":
        d.polygon([(c, c - 1.6 * u), (c - 3.4 * u, c - 2.4 * u), (c - 3.4 * u, c + 2.2 * u),
                   (c, c + 3.0 * u)], outline=W, width=lw)
        d.polygon([(c, c - 1.6 * u), (c + 3.4 * u, c - 2.4 * u), (c + 3.4 * u, c + 2.2 * u),
                   (c, c + 3.0 * u)], outline=W, width=lw)
        for k in (-0.6, 0.4, 1.4):
            d.line([(c - 2.7 * u, c + (k - 0.6) * u), (c - 0.7 * u, c + (k - 0.1) * u)], fill=W, width=lw // 2)
            d.line([(c + 0.7 * u, c + (k - 0.1) * u), (c + 2.7 * u, c + (k - 0.6) * u)], fill=W, width=lw // 2)
    elif kind == "odamlar":
        for dx, sc in ((-1.9, 0.8), (1.9, 0.8), (0, 1.0)):
            x = c + dx * u
            d.ellipse([x - 1.0 * sc * u, c - 2.8 * sc * u, x + 1.0 * sc * u, c - 0.8 * sc * u], fill=W)
            d.pieslice([x - 1.8 * sc * u, c - 0.2 * sc * u, x + 1.8 * sc * u, c + 3.4 * sc * u], 180, 360, fill=W)
    elif kind == "bank":
        d.polygon([(c, c - 3.4 * u), (c - 3.6 * u, c - 1.6 * u), (c + 3.6 * u, c - 1.6 * u)], fill=W)
        for dx in (-2.6, -0.9, 0.9, 2.6):
            d.rectangle([c + dx * u - 0.45 * u, c - 1.2 * u, c + dx * u + 0.45 * u, c + 2.0 * u], fill=W)
        d.rectangle([c - 3.6 * u, c + 2.3 * u, c + 3.6 * u, c + 3.0 * u], fill=W)
    elif kind == "grafik":
        for i, h in enumerate((1.8, 3.2, 2.4, 4.6)):
            x = c - 3.2 * u + i * 1.75 * u
            d.rectangle([x, c + 2.8 * u - h * u, x + 1.2 * u, c + 2.8 * u], fill=W)
        d.line([(c - 3.6 * u, c + 3.1 * u), (c + 3.6 * u, c + 3.1 * u)], fill=W, width=lw)
    elif kind == "kalkulyator":
        d.rounded_rectangle([c - 2.4 * u, c - 3.4 * u, c + 2.4 * u, c + 3.4 * u], radius=int(u * 0.6), outline=W, width=lw)
        d.rectangle([c - 1.6 * u, c - 2.6 * u, c + 1.6 * u, c - 1.2 * u], fill=W)
        for r in range(3):
            for k in range(3):
                x, y = c - 1.5 * u + k * 1.5 * u, c + r * 1.4 * u
                d.ellipse([x - 0.45 * u, y - 0.45 * u, x + 0.45 * u, y + 0.45 * u], fill=W)
    elif kind == "tarozi":
        d.line([(c, c - 3.2 * u), (c, c + 2.6 * u)], fill=W, width=lw)
        d.line([(c - 3.0 * u, c - 2.2 * u), (c + 3.0 * u, c - 2.2 * u)], fill=W, width=lw)
        d.rectangle([c - 1.6 * u, c + 2.5 * u, c + 1.6 * u, c + 3.1 * u], fill=W)
        for sx in (-3.0, 3.0):
            x = c + sx * u
            d.line([(x, c - 2.2 * u), (x - 1.2 * u, c + 0.6 * u)], fill=W, width=lw // 2)
            d.line([(x, c - 2.2 * u), (x + 1.2 * u, c + 0.6 * u)], fill=W, width=lw // 2)
            d.chord([x - 1.4 * u, c - 0.6 * u, x + 1.4 * u, c + 1.8 * u], 0, 180, fill=W)
    elif kind == "hujjat":
        d.polygon([(c - 2.4 * u, c - 3.4 * u), (c + 1.2 * u, c - 3.4 * u), (c + 2.4 * u, c - 2.2 * u),
                   (c + 2.4 * u, c + 3.4 * u), (c - 2.4 * u, c + 3.4 * u)], outline=W, width=lw)
        for k in range(3):
            d.line([(c - 1.5 * u, c - 1.8 * u + k * 1.0 * u), (c + 1.5 * u, c - 1.8 * u + k * 1.0 * u)], fill=W, width=lw // 2)
        f = _font(int(2.4 * u), True)
        d.text((c, c + 1.9 * u), "%", font=f, fill=W, anchor="mm")
    else:  # gazeta
        d.rounded_rectangle([c - 3.2 * u, c - 2.6 * u, c + 3.2 * u, c + 2.8 * u], radius=int(u * 0.4), outline=W, width=lw)
        d.rectangle([c - 2.4 * u, c - 1.8 * u, c - 0.2 * u, c + 0.2 * u], fill=W)
        for k in range(4):
            y = c - 1.6 * u + k * 1.1 * u
            d.line([(c + 0.4 * u, y), (c + 2.4 * u, y)], fill=W, width=lw // 2)
        d.line([(c - 2.4 * u, c + 1.3 * u), (c + 2.4 * u, c + 1.3 * u)], fill=W, width=lw // 2)
        d.line([(c - 2.4 * u, c + 2.1 * u), (c + 2.4 * u, c + 2.1 * u)], fill=W, width=lw // 2)
    small = big.resize((s, s), Image.LANCZOS)
    img.paste(small, (cx - s // 2, cy - s // 2), small)


def news_card(title, tags, source, matn=""):
    """Yangilik uchun 1080x1080 mavzuli karta (PNG baytlari)."""
    now = datetime.now(TASHKENT)
    try:
        return uslub.karta(title, "" if source == "Bank to'lov tizimi" else source, TARGET,
                           f"{now.day}-{OYLAR[now.month - 1]}", _font, _wrap, matn)
    except Exception as e:  # belgilar.zip topilmasa, oddiy karta chiziladi
        print(f"mavzuli karta chiqmadi: {e}")
    import io
    from PIL import Image, ImageDraw
    label, c1, c2 = next(((l, a, b) for t, l, a, b in KARTA_TEMA if t in tags),
                         ("YANGILIK", "#22313f", "#4a6278"))
    if source == "Bank to'lov tizimi":
        label, c1, c2 = "BANK • TO'LOV VAQTI", "#7a1020", "#c0392b"
    a, b = _hex(c1), _hex(c2)
    W = H = 1080
    img = Image.new("RGB", (W, H))
    dr = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        dr.line([(0, y), (W, y)],
                fill=tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3)))
    for r, al in ((520, 18), (380, 26)):  # bezak doiralar
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(ov).ellipse([W - r, -r // 2, W + r // 2, r], fill=(255, 255, 255, al))
        img.paste(ov, (0, 0), ov)
    draw_icon(img, "soat" if source == "Bank to'lov tizimi"
              else ikon_tanla(title + " " + matn), W - 200, 200, 240)
    dr = ImageDraw.Draw(img)
    f = _font(30, True)
    tw = dr.textlength(label, font=f)
    dr.rounded_rectangle([70, 80, 70 + tw + 56, 140], 30, fill="white")
    dr.text((98, 110), label, font=f, fill=c1, anchor="lm")
    # sarlavha — sig'adigan eng katta shrift
    for size in (64, 58, 52, 46, 40, 36):
        lines = _wrap(dr, title, _font(size, True), W - 150)
        if len(lines) * size * 1.25 <= 520:
            break
    lines = lines[:10]
    y = 340 + (540 - len(lines) * size * 1.25) / 2
    for ln in lines:
        dr.text((75, y), ln, font=_font(size, True), fill="white")
        y += size * 1.25
    dr.line([(75, H - 170), (W - 75, H - 170)], fill=(255, 255, 255), width=2)
    sana = datetime.now(TASHKENT)
    dr.text((75, H - 140), TARGET, font=_font(40, True), fill="white")
    pastki = (f"Tezkor xabar  •  {sana.day}-{OYLAR[sana.month - 1]}"
              if source == "Bank to'lov tizimi" else
              f"Manba: {source}  •  {sana.day}-{OYLAR[sana.month - 1]}")
    dr.text((75, H - 85), pastki, font=_font(28), fill=(235, 240, 250))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def card_title(pretty, body):
    m = re.search(r"<b>(.*?)</b>", pretty or "", re.S)
    t = html.unescape(m.group(1)) if m else to_latin(body).split("\n")[0]
    return t if len(t) <= 260 else t[:257].rsplit(" ", 1)[0] + "…"


def send_draft(state, key, channel, name, p, body):
    """Qoralamani sizga yuboradi; rasm bo'lmasa — karta yasaydi."""
    footer = make_footer(to_latin(body), channel, p["id"], name)
    pretty = beautify(body, footer)
    preview = compose(body, footer, True, pretty)
    buttons = [[{"text": "✅ Joylash", "callback_data": f"ok:{key}"},
                {"text": "❌ O'tkazish", "callback_data": f"no:{key}"}]]
    photo = None if OWN_IMAGES else p["photo"]
    sent = None
    if not photo:
        try:
            png = news_card(card_title(pretty, body), footer, name, matn=to_latin(body))
            r = requests.post(
                f"{API}/sendPhoto",
                data={"chat_id": ADMIN_CHAT_ID, "caption": preview,
                      "parse_mode": "HTML",
                      "reply_markup": json.dumps({"inline_keyboard": buttons})},
                files={"photo": ("yangilik.png", png, "image/png")},
                timeout=60).json()
            if not r.get("ok"):
                raise RuntimeError(r.get("description"))
            sent = r["result"]
            photo = sent["photo"][-1]["file_id"]  # kanalga shu rasm qayta ishlatiladi
        except Exception as e:
            print(f"[{key}] karta chiqmadi: {e}")
    if sent is None:
        sent = send(ADMIN_CHAT_ID, compose(body, footer, bool(photo), pretty),
                    photo, buttons)
    state["drafts"][key] = {
        "msg_id": sent["message_id"], "body": body, "footer": footer,
        "pretty": pretty, "photo": photo, "created": time.time(),
    }
    return sent


def send_elon(state, e):
    """elon.json dagi e'lonni rasm va Joylash/O'tkazish tugmasi bilan SIZGA yuboradi."""
    key = f"elon-{e['id']}"
    footer = f"\n\n{e.get('teglar', '')}\n{SUBSCRIBE}"
    caption = compose("", footer, True, e["matn"])
    buttons = [[{"text": "✅ Joylash", "callback_data": f"ok:{key}"},
                {"text": "❌ O'tkazish", "callback_data": f"no:{key}"}]]
    rasm = STATE_FILE.with_name(e["rasm"]).read_bytes()
    r = requests.post(
        f"{API}/sendPhoto",
        data={"chat_id": ADMIN_CHAT_ID, "caption": caption, "parse_mode": "HTML",
              "reply_markup": json.dumps({"inline_keyboard": buttons})},
        files={"photo": (e["rasm"], rasm, "image/jpeg")}, timeout=60).json()
    if not r.get("ok"):
        raise RuntimeError(r.get("description"))
    state["drafts"][key] = {
        "msg_id": r["result"]["message_id"], "body": "", "footer": footer,
        "pretty": e["matn"], "photo": r["result"]["photo"][-1]["file_id"],
        "created": time.time(),
    }


def elon_yubor(state):
    """elon.json dagi e'lonni bir marta yuboradi. Yangisi uchun "id" ni almashtiring."""
    fayl = STATE_FILE.with_name("elon.json")
    if not fayl.exists():
        return
    e = json.loads(fayl.read_text(encoding="utf-8"))
    if state.get("elon_done") == e["id"]:
        return
    state["elon_done"] = e["id"]
    try:
        send_elon(state, e)
    except Exception as x:
        notify(f"⚠️ E'lon yuborilmadi: {x}")
    save_state(state)
    git_save()


def barmoq_izi(low):
    """Bir xil yangilikni turli kanallardan ikki marta qo'ymaslik uchun."""
    t = re.sub(r"[^a-z0-9а-я]+", "", low)
    return t[:80]


# ---------------- takror xabarlarni aniqlash ----------------
ESLAB_QOLISH_KUN = 5      # shuncha kun ichidagi postlar bilan solishtiriladi
OXSHASHLIK = 0.5          # so'z juftlarining yarmi bir xil bo'lsa, takror
# Rasmiy kanallar bitta xabarni o'zbekcha va ruscha alohida chiqaradi: ruschasi olinmaydi
IKKI_TILLI = {"soliqnews", "centralbankuzbekistan", "lexuzofficial",
              "shmirziyoyev", "portal_gov_uz"}
# "22-23 dekabr ma'lumot. Buxgalter.uz saytida: ..." - chiqib bo'lgan maqolalar ro'yxati
ROYXAT_RE = re.compile(r"buxgalter\.uz saytida\s*:", re.I)


def ruscha(text):
    """Matn ruschami? O'zbek kirilida ў, қ, ғ, ҳ harflari bo'ladi."""
    harf = re.findall(r"[a-zа-яёўқғҳ]", text.lower())
    kir = [h for h in harf if not h.isascii()]
    return len(kir) > 0.6 * max(len(harf), 1) and not re.search(r"[ўқғҳ]", text.lower())


def ruscha_qismsiz(text):
    """Chiziq (____) dan keyin ruscha tarjimasi berilgan bo'lsa, uni kesadi."""
    qism = re.split(r"\n[_—–-]{3,}\s*(?=\n|$)", text)
    if len(qism) > 1 and not ruscha(qism[0]):
        qism = [q for q in qism if not ruscha(q)]
        return "\n".join(qism).strip()
    return text


def juftlar(text):
    """Matndagi ketma-ket so'z juftlari (alifbo, belgi va tutuq farqisiz)."""
    t = re.sub(r"https?://\S+|#\w+|@\w+", " ", to_latin(text).lower())
    t = re.sub(r"['ʻʼ‘’`ʿ]", "", t)
    w = re.findall(r"\w+", t)
    return set(zip(w, w[1:]))


HUJJAT_RE = re.compile(r"\b(pf|pq|vmq|o'?rq)\s*-?\s*(\d{2,5})|\b(\d{2,5})\s*-?\s*son\w*\s+(pf|pq|vmq|o'?rq)")
UMUMIY_SOZ = set("""soliq uchun hamda bilan bo'yic qilis qilin bo'lga mumki kerak yilda yilni ushbu
    tomon orqal endil hisob qo'mi amalg oshir taqdi tarti haqid uning ularn shaxs belgi asosa joriy
    dekab yanva kiyin qaysi qanda barch boshq""".split())


KENG_MAVZU = {"YANGILIK", "MARKIROVKA", "SOLIQ", "QQS", "QONUNCHILIK", "BUXGALTERIYA", "IQTISODIYOT",
              "TADBIRKORLARGA", "KORXONA SOLIQLARI", "MUDDATNI UNUTMANG", "ISH HAQI VA KADRLAR"}


def ozak(text):
    """Muhim so'zlarning o'zagi (dastlabki 5 harfi): qo'shimchalar farq qilmasin."""
    t = re.sub(r"[ʻʼ‘’`ʿ]", "'", to_latin(text).lower())
    return {w[:5] for w in re.findall(r"[a-zа-яё'ўқғҳ]{4,}", t)} - UMUMIY_SOZ


def hujjatlar(text):
    """Matndagi hujjat raqamlari: PQ-430, 678-son VMQ. Qonunlar (O'RQ) juda keng, olinmaydi."""
    t = re.sub(r"[ʻʼ‘’`ʿ]", "'", to_latin(text).lower()).replace("–", "-")
    t = re.sub(r"(p[fq])\s*-?\s*(\d+)-son", r"\1-\2", t)
    chiq = set()
    for a, b, c, d in HUJJAT_RE.findall(t):
        tur, son = (a or d).replace("'", ""), b or c
        if tur != "orq":
            chiq.add(f"{tur}-{son}")
    return chiq


def mazmun(text):
    """Har postda takrorlanadigan telefon va havola qatorlarisiz matn."""
    return "\n".join(q for q in text.split("\n")
                     if not uslub.KERAKSIZ.search(uslub.oddiy(to_latin(q))))


def bir_voqea(body, eski):
    """Boshqa so'zlar bilan yozilgan, lekin aynan bir yangilikmi?"""
    body, eski = mazmun(body), mazmun(eski)
    a, b = ozak(body[:900]), ozak(eski[:900])
    if min(len(a), len(b)) < 6:
        return False
    ulush = len(a & b) / min(len(a), len(b))
    if hujjatlar(body[:900]) & hujjatlar(eski[:900]):  # bitta hujjat haqida
        return ulush >= 0.22
    sa, sb = ozak(sarlavha_qismi(body)), ozak(sarlavha_qismi(eski))
    sar = len(sa & sb) / max(min(len(sa), len(sb)), 1) if min(len(sa), len(sb)) >= 4 else 0
    if ulush >= 0.55 or (ulush >= 0.42 and sar >= 0.6):
        return True
    # tor mavzu (yoqilg'i, markirovka, zargarlik...) bir xil bo'lsa, kamroq o'xshashlik ham yetadi
    ma, mb = (uslub.mavzu(sarlavha_qismi(to_latin(x)), to_latin(x))[1] for x in (body, eski))
    return ma == mb and ma not in KENG_MAVZU and ulush >= 0.38


def sarlavha_qismi(text):
    qat = [q for q in text.split("\n") if re.search(r"\w{3}", q) and not uslub.KERAKSIZ.search(uslub.oddiy(to_latin(q)))]
    return " ".join(qat[:2])[:200]


def takrormi(body, eskilar):
    """Yaqinda chiqqanmi? "aynan" — matni bir xil, "voqea" — boshqa so'z bilan, "" — yangi."""
    a = juftlar(mazmun(body))
    voqea = ""
    for e in eskilar:
        b = juftlar(mazmun(e))
        kichik = min(len(a), len(b))
        if kichik >= 8 and len(a & b) >= OXSHASHLIK * kichik:
            return "aynan"
        if bir_voqea(body, e):
            voqea = "voqea"
    return voqea


def otkazildi_xabari(channel, p, name, body):
    """Boshqa so'zlar bilan yozilgan takror o'tkazilganda adminga ovozsiz xabar."""
    try:
        tg("sendMessage", chat_id=ADMIN_CHAT_ID, parse_mode="HTML",
           disable_notification=True, disable_web_page_preview=True,
           text=f"🔁 Bu yangilik kanalda bor, shuning uchun qo'yilmadi:\n"
                f"<i>{html.escape(to_latin(sarlavha_qismi(body))[:180])}</i>\n\n"
                f"<a href=\"https://t.me/{channel}/{p['id']}\">Asl post — {html.escape(name)}</a>")
    except Exception as e:
        print(f"admin xabari: {e}")


def yaqinda_chiqqan(state):
    """Oxirgi kunlarda chiqqan matnlar: xotiradan va kanalning o'zidan."""
    chegara = time.time() - ESLAB_QOLISH_KUN * 86400
    state["matnlar"] = [x for x in state.get("matnlar", []) if x[0] > chegara][-80:]
    matn = [x[1] for x in state["matnlar"]]
    try:  # xotira yo'qolsa ham kanalda bor post qayta chiqmasin
        for p in fetch_posts(TARGET.lstrip("@")):
            matn.append(re.split(r"\n\s*#\w|\n🔗", p["text"])[0])
    except Exception as e:
        print(f"kanalni o'qib bo'lmadi: {e}")
    return matn


# ---------------- navbat: kuniga faqat eng muhimlari ----------------
def ball(text):
    """Yangilik buxgalterga qanchalik muhim? Keraksiz bo'lsa -99."""
    t = re.sub(r"[ʻʼ‘’`ʿ]", "'", to_latin(text).lower())
    if KERAKMAS_RE.search(t[:1200]):
        return -99
    return sum(b for b, pat in BALLAR if re.search(pat, t[:1200]))


def navbatdan_chiqar(state):
    """Navbatdagi eng muhim yangilikni, vaqti kelgan bo'lsa, kanalga chiqaradi."""
    navbat = state.setdefault("navbat", [])
    now, hozir = datetime.now(TASHKENT), time.time()
    kun = now.strftime("%Y-%m-%d")
    if state.get("nav_kun") != kun:
        # 25-dekabrda eski tartibda allaqachon bir nechta post chiqqan edi
        state["nav_soni"] = 3 if kun == "2026-12-25" and "nav_kun" not in state else 0
        state["nav_kun"] = kun
    qolgan, tashlandi = [], state.setdefault("chiqmadi", [])
    for x in navbat:
        # "bugun oxirgi kun" degan eslatma ertasiga chiqmasin
        shu_kun = re.search(r"so.nggi kun|oxirgi kun|\bbugun", to_latin(x["body"]).lower())
        eski = hozir - x["t"] > NAVBAT_SOAT * 3600 or (shu_kun and x["kun"] != kun)
        if eski:
            tashlandi.append([x["channel"], x["p"]["id"], x["name"], to_latin(sarlavha_qismi(x["body"]))[:110]])
        else:
            qolgan.append(x)
    navbat[:] = qolgan
    del tashlandi[:-40]
    # kechqurun: chiqmagan yangiliklar ro'yxati faqat adminga, ovozsiz
    if now.strftime("%H:%M") >= "20:15" and state.get("royxat_kun") != kun:
        state["royxat_kun"] = kun
        ro = tashlandi + [[x["channel"], x["p"]["id"], x["name"], to_latin(sarlavha_qismi(x["body"]))[:110]] for x in navbat]
        if ro:
            try:
                tg("sendMessage", chat_id=ADMIN_CHAT_ID, parse_mode="HTML", disable_notification=True,
                   disable_web_page_preview=True, text="📋 Bugun kanalga chiqmagan yangiliklar:\n\n" + "\n".join(
                       f"• <a href=\"https://t.me/{c}/{i}\">{html.escape(t)}</a>" for c, i, n, t in ro[-15:]))
            except Exception as e:
                print(f"ro'yxat yuborilmadi: {e}")
        tashlandi.clear()
    if not navbat or not (CHIQISH_VAQTI[0] <= now.strftime("%H:%M") <= CHIQISH_VAQTI[1]):
        return 0
    x = max(navbat, key=lambda q: (q["ball"], q["t"]))
    tez = x["ball"] >= SHOSHILINCH
    if state["nav_soni"] >= KUNIGA + (1 if tez else 0):
        return 0
    if not tez and hozir - state.get("nav_oxirgi", 0) < ORALIQ_DAQ * 60:
        return 0
    navbat.remove(x)
    key = f"{x['channel']}-{x['p']['id']}"
    try:
        auto_publish(state, key, x["channel"], x["name"], x["p"], x["body"])
    except Exception as e:
        print(f"[{key}] yuborilmadi: {e}")
        x["urin"] = x.get("urin", 0) + 1
        if x["urin"] < 3:
            navbat.append(x)
        return 0
    state["nav_soni"] += 1
    state["nav_oxirgi"] = int(hozir)
    print(f"[{key}] kanalga joylandi (ball {x['ball']}, bugun {state['nav_soni']}-yangilik)")
    return 1


def auto_publish(state, key, channel, name, p, body):
    """Yangilikni darhol kanalga o'zimizning kartamiz bilan joylaydi."""
    footer = make_footer(to_latin(body), channel, p["id"], name)
    pretty = beautify(body, footer)
    caption = compose(body, footer, True, pretty)
    photo = None if OWN_IMAGES else p["photo"]
    sent = None
    try:
        png = news_card(card_title(pretty, body), footer, name, matn=to_latin(body))
        r = requests.post(
            f"{API}/sendPhoto",
            data={"chat_id": TARGET, "caption": caption, "parse_mode": "HTML"},
            files={"photo": ("yangilik.png", png, "image/png")}, timeout=60).json()
        if not r.get("ok"):
            raise RuntimeError(r.get("description"))
        sent = r["result"]
    except Exception as e:
        print(f"[{key}] karta chiqmadi: {e}")
    if sent is None:
        sent = send(TARGET, compose(body, footer, bool(photo), pretty), photo)
    # sizga xabar: qaysi post chiqdi + o'chirish tugmasi
    try:
        tg("sendMessage", chat_id=ADMIN_CHAT_ID, disable_web_page_preview=True,
           parse_mode="HTML",
           text=f"📢 Kanalga joylandi ({html.escape(name)}):\n"
                f"<i>{html.escape(card_title(pretty, body))}</i>",
           reply_markup={"inline_keyboard": [[{
               "text": "🗑 Kanaldan o'chirish",
               "callback_data": f"del:{sent['message_id']}"}]]})
    except Exception as e:
        print(f"[{key}] admin xabari: {e}")
    return sent


# ---------------- yangi qoralamalar ----------------
def make_drafts(state):
    made = 0
    eskilar = None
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
            body = clean_text(ruscha_qismsiz(p["text"]), channel)
            if not body:
                continue
            if channel in IKKI_TILLI and ruscha(body):
                print(f"[{channel}-{p['id']}] ruscha nusxa — o'tkazildi")
                continue
            low = to_latin(body).lower().replace("ʻ", "'").replace("‘", "'")
            if ROYXAT_RE.search(low):
                continue
            if channel in SOTUVCHI and SOTUV_RE.search(to_latin(p["text"])):
                print(f"[{channel}-{p['id']}] reklama — o'tkazildi")
                continue
            if keywords == "RASMIY":
                if (not RASMIY_RE.search(low) or REKLAMA_RE.search(low)
                        or reys_parse(body) or not any(k in low for k in FISKAL + [
                            "buxgalter", "hisob", "faktura", "didox", "kassa",
                            "mehnat", "xodim", "bank"])):
                    continue
            elif keywords == "HUQUQ":
                if not HUQUQ_RE.search(low) or HUQUQ_YOQ.search(low):
                    continue
            else:
                kw = FISKAL if keywords == "FISKAL" else keywords
                if kw and not any(k in low for k in kw):
                    continue
            key = f"{channel}-{p['id']}"
            if key in state["drafts"]:
                continue
            fp = barmoq_izi(low)
            seen = state.setdefault("seen", [])
            if fp in seen:
                print(f"[{key}] takror — boshqa kanalda chiqqan")
                continue
            if eskilar is None:
                eskilar = yaqinda_chiqqan(state)
            takror = takrormi(body, eskilar)
            if takror:
                print(f"[{key}] takror ({takror}) — shu xabar yaqinda chiqqan")
                if takror == "voqea":
                    otkazildi_xabari(channel, p, name, body)
                seen.append(fp)
                continue
            b = ball(body)
            if AUTO_PUBLISH and b < ENG_KAM_BALL:
                print(f"[{key}] muhim emas (ball {b}) — o'tkazildi")
                seen.append(fp)
                if b > -99:
                    state.setdefault("chiqmadi", []).append(
                        [channel, p["id"], name, to_latin(sarlavha_qismi(body))[:110]])
                continue
            try:
                if AUTO_PUBLISH:
                    state.setdefault("navbat", []).append(dict(
                        channel=channel, name=name, body=body, ball=b, t=int(time.time()),
                        kun=datetime.now(TASHKENT).strftime("%Y-%m-%d"),
                        p={"id": p["id"], "photo": None}))
                else:
                    send_draft(state, key, channel, name, p, body)
            except Exception as e:
                print(f"[{key}] yuborilmadi: {e}")
                continue
            seen.append(fp)
            del seen[:-300]
            state.setdefault("matnlar", []).append([int(time.time()), to_latin(body)[:900]])
            eskilar.append(body)
            made += 1
            print(f"[{key}] {f'navbatga olindi (ball {b})' if AUTO_PUBLISH else 'qoralama sizga yuborildi'}")
            if not AUTO_PUBLISH:
                time.sleep(2)
    if AUTO_PUBLISH:
        made += navbatdan_chiqar(state)
    return made


OYLAR = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul",
         "avgust", "sentyabr", "oktyabr", "noyabr", "dekabr"]
HAFTA = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma",
         "shanba", "yakshanba"]
MASLAHATLAR = [
    "Kun boshida bank ko'chirmasini tekshiring — kechagi tushumlar va to'lovlar provodkasini o'sha kuniyoq kiriting.",
    "Didox'dagi kiruvchi hisob-fakturalarni har kuni ko'rib chiqing: o'z vaqtida tasdiqlanmagan faktura QQS hisobiga olinmay qolishi mumkin.",
    "Kassa daftarini har kuni yoping va qoldiqni hisobdagi summa bilan solishtiring.",
    "Kontragent bilan solishtirma dalolatnomani (akt sverka) har chorakda tuzing — kelishmovchilik kech aniqlansa, tuzatish qiyinlashadi.",
    "Asosiy vositalar bo'yicha amortizatsiya har oy hisoblanganini tekshiring.",
    "Xodim ishga qabul qilinganda buyruq, mehnat shartnomasi va elektron mehnat daftaridagi yozuv bir xil sanada bo'lishi kerak.",
    "Hisobot topshirishni oxirgi kunga qoldirmang: soliq kabinetidagi nosozlik jarimaga sabab bo'lmasin.",
    "Har bir hujjatni elektron arxivda oy va kontragent bo'yicha saqlang — tekshiruvda vaqtingizni tejaydi.",
    "Shaxsiy kabinetdagi soliq qarzdorligi va ortiqcha to'lovni haftada bir marta tekshirib turing.",
    "Avans to'lovlari bo'yicha olingan va berilgan avanslarni alohida subschyotlarda yuriting.",
    "Ish haqi qaydnomasini tuzishdan oldin tabeldagi ish kunlarini qayta tekshiring.",
    "Ombordagi qoldiqlarni yilda kamida bir marta inventarizatsiya qiling — yil oxiri buning uchun eng qulay vaqt.",
    "Yangi qonun hujjatlarini kuzatib boring: o'zgarish kuchga kirgan sanani alohida eslatma qilib qo'ying.",
    "Hisob siyosatini yil boshida yangilang va korxona rahbariga tasdiqlating.",
    "Hisob-fakturadagi IKPU kodi to'g'riligini tekshiring — noto'g'ri kod QQS hisobiga olishda muammo tug'diradi.",
]
# (vaziyat, debet, kredit) — BHMS 21 hisobvaraqlar rejasi bo'yicha
PROVODKALAR = [
    ("Xaridordan bank hisobraqamiga pul tushdi",
     "5110 Hisob-kitob schyoti", "4010 Xaridorlardan olinadigan schyotlar"),
    ("Mol yetkazib beruvchiga bank orqali to'lov qilindi",
     "6010 Mol yetkazib beruvchilarga schyotlar", "5110 Hisob-kitob schyoti"),
    ("Yetkazib beruvchidan tovar kirim qilindi (QQSsiz summa)",
     "2910 Ombordagi tovarlar", "6010 Mol yetkazib beruvchilarga schyotlar"),
    ("Kirim qilingan tovar bo'yicha QQS hisobga olindi",
     "4410 Byudjetga bo'nak to'lovlari (QQS)", "6010 Mol yetkazib beruvchilarga schyotlar"),
    ("Tovar sotildi — daromad aks ettirildi (QQSsiz)",
     "4010 Xaridorlardan olinadigan schyotlar", "9020 Tovarlarni sotishdan daromad"),
    ("Sotilgan tovar bo'yicha QQS hisoblandi",
     "4010 Xaridorlardan olinadigan schyotlar", "6410 Byudjetga to'lovlar bo'yicha qarz"),
    ("Sotilgan tovarlar tannarxi hisobdan chiqarildi",
     "9120 Sotilgan tovarlar tannarxi", "2910 Ombordagi tovarlar"),
    ("Ma'muriy xodimlarga ish haqi hisoblandi",
     "9420 Ma'muriy xarajatlar", "6710 Mehnat haqi bo'yicha hisob-kitoblar"),
    ("Ish haqidan JShDS ushlab qolindi",
     "6710 Mehnat haqi bo'yicha hisob-kitoblar", "6410 Byudjetga to'lovlar bo'yicha qarz"),
    ("Ish haqi xodimlarning kartasiga o'tkazildi",
     "6710 Mehnat haqi bo'yicha hisob-kitoblar", "5110 Hisob-kitob schyoti"),
    ("Ish haqidan ijtimoiy soliq hisoblandi (ma'muriy xodimlar)",
     "9420 Ma'muriy xarajatlar", "6520 Davlat maqsadli fondlariga to'lovlar"),
    ("Bankdan kassaga naqd pul olindi",
     "5010 Milliy valyutadagi kassa", "5110 Hisob-kitob schyoti"),
    ("Hisobdor shaxsga kassadan pul berildi",
     "4220 Xizmat safarlari bo'yicha bo'naklar", "5010 Milliy valyutadagi kassa"),
    ("Xaridordan oldindan to'lov (bo'nak) olindi",
     "5110 Hisob-kitob schyoti", "6310 Xaridorlardan olingan bo'naklar"),
    ("Yetkazib beruvchiga bo'nak to'landi",
     "4310 Mol yetkazib beruvchilarga berilgan bo'naklar", "5110 Hisob-kitob schyoti"),
    ("Byudjetga soliq to'landi",
     "6410 Byudjetga to'lovlar bo'yicha qarz", "5110 Hisob-kitob schyoti"),
    ("Ma'muriy maqsaddagi asosiy vositaga amortizatsiya hisoblandi",
     "9420 Ma'muriy xarajatlar", "0200 Asosiy vositalar eskirishi (02xx)"),
    ("Sotib olingan asosiy vosita o'rnatishga qabul qilindi",
     "0820 Asosiy vositalarni xarid qilish", "6010 Mol yetkazib beruvchilarga schyotlar"),
]

NIYATLAR = [
    "Bugun bitta eski muammoni yoping — ertaga yengil bo'ladi. 💪",
    "Aniq hisob — tinch uyqu. Kuningiz xatosiz o'tsin! ✅",
    "Kichik qadam ham oldinga qadam. Bugun ham o'sing! 📈",
    "Ishingizga baraka, hisobingizga aniqlik tilaymiz! 🤲",
    "Yaxshi buxgalter — korxonaning tayanchi. Siz shundaysiz! 🏆",
    "Bugungi rejangizni yozib oling — yarim ish shu bilan bitadi. 📝",
    "Sabr va diqqat — har bir balansning siri. 🔍",
]


def _kun(now):
    day = now.timetuple().tm_yday
    sana = f"{now.day}-{OYLAR[now.month - 1]}, {HAFTA[now.weekday()]}"
    next_month = (now.replace(day=28) + timedelta(days=4)).replace(day=1)
    oy_qoldi = (next_month.date() - now.date()).days - 1
    yil_qoldi = (now.replace(month=12, day=31).date() - now.date()).days
    if now.month == 12:
        qoldi = f"Yil yakuniga {yil_qoldi} kun qoldi"
    else:
        qoldi = f"Oy tugashiga {oy_qoldi} kun qoldi"
    salom = ("Yangi hafta muborak" if now.weekday() == 0 else
             "Juma muborak" if now.weekday() == 4 else "Xayrli tong")
    return dict(
        sana=sana, qoldi=qoldi, salom=salom,
        hikmat=HIKMATLAR[day % len(HIKMATLAR)],
        maslahat=MASLAHATLAR[day % len(MASLAHATLAR)],
        niyat=NIYATLAR[day % len(NIYATLAR)],
        prov=PROVODKALAR[day % len(PROVODKALAR)])


def morning_text(now):
    k = _kun(now)
    e = lambda t: html.escape(t, quote=False)
    vaz, dt, kt = k["prov"]
    yil = " — yillik hisobotlarga tayyorlaning!" if now.month == 12 else "."
    return (f"<blockquote><i>«{e(k['hikmat'])}»</i>\n— xalq hikmati 📜</blockquote>\n"
            f"🌅 <b>Assalomu alaykum, hurmatli hisobchilar!</b>\n"
            f"☀️ {k['salom']}! Bugungi kun barchamizga barakali kelsin.\n\n"
            f"📅 <b>{k['sana']}</b>\n⏳ {k['qoldi']}{yil}\n\n"
            f"📒 <b>Kun provodkasi:</b> {e(vaz)}\n"
            f"<code>Dt {e(dt)}\nKt {e(kt)}</code>\n\n"
            f"<blockquote>💡 <b>Kun maslahati:</b>\n{e(k['maslahat'])}</blockquote>\n"
            f"🎯 {k['niyat']}\n\n"
            f"#xayrli_tong #provodka #maslahat\n{SUBSCRIBE}")


def _wrap(dr, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if dr.textlength(t, font=font) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def morning_image(now):
    """Ertalabki post uchun rasm: sana, hikmat va kun provodkasi."""
    import io
    from PIL import Image, ImageDraw
    k = _kun(now)
    W, H = 1080, 1080
    img = Image.new("RGB", (W, H))
    dr = ImageDraw.Draw(img)
    for y in range(H):  # tong osmoni: to'q ko'kdan to'q sariqqa
        t = y / H
        c = (int(18 + 200 * t ** 1.6), int(42 + 95 * t ** 1.3),
             int(94 + 20 * t))
        dr.line([(0, y), (W, y)], fill=c)
    dr.ellipse([W - 330, H - 330, W + 130, H + 130], fill="#ffcf6b")
    dr.text((70, 70), "XAYRLI TONG!", font=_font(76, True), fill="white")
    dr.text((72, 165), k["sana"].upper(), font=_font(34, True), fill="#ffd98a")
    dr.text((72, 212), k["qoldi"], font=_font(30), fill="#dfe8ff")
    # hikmat
    y = 300
    dr.rounded_rectangle([60, y, W - 60, y + 210], 26, fill=(255, 255, 255))
    dr.text((95, y + 22), "KUN HIKMATI", font=_font(26, True), fill="#c07a00")
    yy = y + 62
    for ln in _wrap(dr, f"«{k['hikmat']}»", _font(40, True), W - 190)[:3]:
        dr.text((95, yy), ln, font=_font(40, True), fill="#12305e")
        yy += 50
    # provodka
    vaz, dt, kt = k["prov"]
    y = 545
    dr.rounded_rectangle([60, y, W - 60, y + 330], 26, fill=(255, 255, 255))
    dr.text((95, y + 22), "KUN PROVODKASI", font=_font(26, True), fill="#c07a00")
    yy = y + 62
    for ln in _wrap(dr, vaz, _font(32, True), W - 190)[:2]:
        dr.text((95, yy), ln, font=_font(32, True), fill="#222222")
        yy += 42
    yy += 14
    for lab, acc, col in (("Dt", dt, "#1a7f45"), ("Kt", kt, "#b8322a")):
        dr.rounded_rectangle([95, yy, 165, yy + 56], 12, fill=col)
        dr.text((130, yy + 28), lab, font=_font(30, True), fill="white",
                anchor="mm")
        for j, ln in enumerate(_wrap(dr, acc, _font(30), W - 300)[:2]):
            dr.text((185, yy + 10 + j * 36), ln, font=_font(30), fill="#12305e")
        yy += 90
    dr.text((70, H - 110), TARGET, font=_font(40, True), fill="white")
    dr.text((72, H - 60), "Har kuni: hikmat, provodka, maslahat", font=_font(26),
            fill="#fff3dc")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def send_morning(chat_id, now):
    text = morning_text(now)
    try:
        png = morning_image(now)
        caption = text if len(text) <= 1024 else None
        r = requests.post(f"{API}/sendPhoto",
                          data={"chat_id": chat_id, "parse_mode": "HTML",
                                **({"caption": caption} if caption else {})},
                          files={"photo": ("tong.png", png, "image/png")},
                          timeout=60).json()
        if not r.get("ok"):
            raise RuntimeError(r.get("description"))
        if caption:
            return
    except Exception as e:
        print(f"tong rasmi chiqmadi: {e}")
    tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML")


def morning_post(state):
    """Har kuni ertalab MORNING_TIME dan keyin bir marta salom posti."""
    now = datetime.now(TASHKENT)
    today = now.strftime("%Y-%m-%d")
    if state.get("morning_date") == today:
        return
    if now.strftime("%H:%M") < MORNING_TIME or now.hour >= 11:
        return  # 11:00 dan keyin kechikkan salomni yubormaymiz
    try:
        send_morning(TARGET, now)
        state["morning_date"] = today
        print("ertalabki salom joylandi")
    except Exception as e:
        print(f"ertalabki salom yuborilmadi: {e}")


def fmt_sum(x):
    whole, _, frac = f"{x:,.2f}".partition(".")
    return whole.replace(",", " ") + "," + frac


UZ_NOMI = {"USD": "AQSH dollari", "EUR": "Yevro", "RUB": "Rossiya rubli",
           "GBP": "Funt sterling", "CNY": "Xitoy yuani", "KZT": "Qozoq tengesi"}


def _font(size, bold=False):
    from PIL import ImageFont
    names = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold
             else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for folder in ["/usr/share/fonts/truetype/dejavu",
                   "/usr/share/fonts/truetype/liberation", ""]:
        for n in names:
            try:
                return ImageFont.truetype(os.path.join(folder, n), size)
            except OSError:
                pass
    return ImageFont.load_default(size=size)


def kurs_image(data, date):
    """Rasmiy kurslarni chiroyli jadval-rasm qilib chizadi (PNG baytlari)."""
    import io
    from PIL import Image, ImageDraw
    rows = [d for d in (data.get(c) for c, _ in KURS_LIST) if d]
    W, top, rh = 1080, 260, 112
    H = top + rh * len(rows) + 150
    img = Image.new("RGB", (W, H), "#f4f7fb")
    dr = ImageDraw.Draw(img)
    for y in range(top):  # ko'k gradient sarlavha
        t = y / top
        c = (int(13 + 20 * t), int(59 + 40 * t), int(110 + 60 * t))
        dr.line([(0, y), (W, y)], fill=c)
    dr.text((60, 40), "MARKAZIY BANK", font=_font(50, True), fill="white")
    dr.text((60, 104), "Rasmiy valyuta kurslari, so'mda", font=_font(32),
            fill="#cfe0ff")
    dr.rounded_rectangle([W - 330, 52, W - 60, 152], 18, fill="white")
    dr.text((W - 195, 102), date, font=_font(38, True), fill="#0d3b6e",
            anchor="mm")
    hy = top - 58
    dr.text((60, hy), "VALYUTA", font=_font(28, True), fill="#cfe0ff")
    dr.text((W - 300, hy), "KURS", font=_font(28, True), fill="#cfe0ff",
            anchor="ra")
    dr.text((W - 60, hy), "O'ZGARISH", font=_font(28, True), fill="#cfe0ff",
            anchor="ra")
    for i, d in enumerate(rows):
        y = top + i * rh
        if i % 2:
            dr.rectangle([0, y, W, y + rh], fill="#e8eef7")
        rate, diff = float(d["Rate"]), float(d["Diff"])
        col = "#1a9c4a" if diff > 0 else ("#d33a3a" if diff < 0 else "#777777")
        sign = "▲" if diff > 0 else ("▼" if diff < 0 else "•")
        dr.text((60, y + 22), d["Ccy"], font=_font(44, True), fill="#0d3b6e")
        dr.text((200, y + 32), UZ_NOMI.get(d["Ccy"], ""), font=_font(32),
                fill="#444444")
        dr.text((W - 300, y + 26), fmt_sum(rate), font=_font(44, True),
                fill="#111111", anchor="ra")
        dr.text((W - 60, y + 30), f"{sign} {abs(diff):.2f}",
                font=_font(36, True), fill=col, anchor="ra")
    fy = top + rh * len(rows) + 50
    dr.text((60, fy), "Manba: cbu.uz", font=_font(30), fill="#555555")
    dr.text((W - 60, fy), TARGET, font=_font(34, True), fill="#0d3b6e",
            anchor="ra")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def send_kurs(chat_id):
    """Kurs postini rasm bilan yuboradi; rasm chiqmasa — matn bilan."""
    text, date, data = kurs_text(with_data=True)
    try:
        png = kurs_image(data, date)
        caption = (f"💱 <b>Markaziy bankning rasmiy valyuta kurslari</b>\n"
                   f"📅 {date} dan amal qiladi\n\n"
                   f"Bankka borishdan oldin kursni tekshirib oling! 🏦\n\n"
                   f"#valyuta_kursi #markaziy_bank\n{SUBSCRIBE}")
        r = requests.post(f"{API}/sendPhoto",
                          data={"chat_id": chat_id, "caption": caption,
                                "parse_mode": "HTML"},
                          files={"photo": ("kurs.png", png, "image/png")},
                          timeout=60).json()
        if not r.get("ok"):
            raise RuntimeError(r.get("description"))
    except Exception as e:
        print(f"kurs rasmi chiqmadi, matn yuboriladi: {e}")
        tg("sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
           disable_web_page_preview=True)
    return date


def kurs_text(with_data=False):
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
    if with_data:
        return text, date, by
    return text, date


def kurs_post(state):
    """Kunda bir marta, Markaziy bank yangi kurs e'lon qilgan bo'lsa."""
    now = datetime.now(TASHKENT)
    if now.strftime("%H:%M") < KURS_TIME or now.hour >= 18:
        return
    try:
        _, date = kurs_text()
        if state.get("kurs_date") == date:
            return  # bu kurslar allaqachon joylangan (masalan, dam olish kuni)
        send_kurs(TARGET)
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
        send_morning(ADMIN_CHAT_ID, datetime.now(TASHKENT))
    except Exception as e:
        notify(f"⚠️ Salom namunasi chiqmadi: {e}")
    try:
        kdate = send_kurs(ADMIN_CHAT_ID)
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
            kw = FISKAL if keywords == "FISKAL" else keywords
            low = to_latin(body).lower().replace("ʻ", "'").replace("‘", "'")
            if kw and not any(k in low for k in kw):
                continue
            key = f"{channel}-{p['id']}"
            if key in state["drafts"]:
                break
            try:
                send_draft(state, key, channel, name, p, body)
            except Exception as e:
                notify(f"⚠️ {name} namunasi chiqmadi: {e}")
            time.sleep(2)
            break
        else:
            notify(f"ℹ️ {name}: oxirgi postlar orasida mos post topilmadi.")


REYS_MAVZU = re.compile(r"to.lov hujjatlari\w* qabul qilish vaqti", re.I)


def reys_parse(text):
    """("yes", "18:30") | ("no", None) | None"""
    t = to_latin(text).replace("ʻ", "'").replace("‘", "'").replace("’", "'")
    if not REYS_MAVZU.search(t):
        return None
    if re.search(r"uzaytirilmadi|продлени[ея] нет", t, re.I):
        return ("no", None)
    m = re.search(r"(\d{1,2})[:.](\d{2})\s*gacha\s+uzaytirildi", t, re.I) or \
        re.search(r"продлени[ея] до\s*(\d{1,2})[:.](\d{2})", t, re.I)
    if m:
        return ("yes", f"{int(m.group(1)):02d}:{m.group(2)}")
    return None


def reys_post(status, vaqt, now):
    sana = f"{now.day}-{OYLAR[now.month - 1]}"
    if status == "yes":
        sarlavha = f"To'lov hujjatlarini qabul qilish vaqti {vaqt} gacha uzaytirildi"
        matn = (f"🏦 <b>DIQQAT! Bugun to'lov vaqti uzaytirildi</b>\n\n"
                f"📅 {sana}: yuridik shaxslar va YATTlarning elektron to'lov "
                f"hujjatlari <b>soat {vaqt} gacha</b> qabul qilinadi.\n\n"
                f"⏰ To'lovlarni shu vaqtgacha yuborib ulguring!\n\n"
                f"#bank #tolov_vaqti\n{SUBSCRIBE}")
    else:
        sarlavha = "Bugun to'lov hujjatlarini qabul qilish vaqti uzaytirilmadi"
        matn = (f"🏦 <b>Bugun to'lov vaqti uzaytirilmadi</b>\n\n"
                f"📅 {sana}: yuridik shaxslar va YATTlarning elektron to'lov "
                f"hujjatlari odatdagi ish vaqtida qabul qilinadi.\n\n"
                f"⚠️ To'lovlarni kechiktirmang!\n\n"
                f"#bank #tolov_vaqti\n{SUBSCRIBE}")
    return sarlavha, matn


def reys_check(state):
    now = datetime.now(TASHKENT)
    if now.weekday() >= 6 or not ("14:00" <= now.strftime("%H:%M") <= "19:30"):
        return
    today = now.strftime("%Y-%m-%d")
    if state.get("pause_until", "") > today:
        return  # bugun kanalga hech narsa chiqmasin
    done = state.setdefault("reys_done", [])
    for ch in REYS_KANALLAR:
        try:
            posts = fetch_posts(ch)
        except Exception as e:
            print(f"[reys {ch}] o'qib bo'lmadi: {e}")
            continue
        for p in posts[-6:]:
            try:
                d = datetime.fromisoformat(p["date"]).astimezone(TASHKENT)
            except Exception:
                continue
            if d.strftime("%Y-%m-%d") != today:
                continue
            r = reys_parse(p["text"])
            if not r or (r[0] == "no" and not UZAYMADI_POSTI):
                continue
            key = f"{today}|{r[0]}|{r[1]}"
            if key in done:
                continue
            done.append(key)
            del done[:-20]
            sarlavha, matn = reys_post(r[0], r[1], now)
            try:
                png = news_card(sarlavha, "", "Bank to'lov tizimi")
                res = requests.post(f"{API}/sendPhoto",
                                    data={"chat_id": TARGET, "caption": matn,
                                          "parse_mode": "HTML"},
                                    files={"photo": ("bank.png", png, "image/png")},
                                    timeout=60).json()
                if not res.get("ok"):
                    raise RuntimeError(res.get("description"))
            except Exception as e:
                print(f"[reys] rasm chiqmadi: {e}")
                try:
                    tg("sendMessage", chat_id=TARGET, text=matn, parse_mode="HTML")
                except Exception as e2:
                    notify(f"⚠️ To'lov vaqti xabarini joylab bo'lmadi: {e2}")
                    continue
            notify(f"⚡️ Kanalga darhol joylandi: {sarlavha}")
            print(f"[reys] joylandi: {key}")


def git_save(msg="holat yangilandi"):
    """state.json ni GitHub'ga saqlaydi (faqat GitHub Actions ichida)."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    cmds = [["git", "add", "state.json"],
            ["git", "commit", "-q", "-m", msg],
            ["git", "pull", "-q", "--rebase", "-X", "theirs"],
            ["git", "push", "-q"]]
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode and c[1] != "commit":
            print(f"git xato ({' '.join(c)}): {r.stderr.strip()[:200]}")
            return


def one_round(state, poll=0):
    try:
        process_answers(state, poll)
    except Exception as e:
        print(f"javoblarni o'qib bo'lmadi: {e}")
    if state.pop("test", False):
        run_test(state)
    elon_yubor(state)
    today = datetime.now(TASHKENT).strftime("%Y-%m-%d")
    if state.get("pause_until", "") <= today:  # "pause_until": shu kungacha
        morning_post(state)                     # salom va kurs chiqmaydi
        kurs_post(state)
    return make_drafts(state)


def holatni_yangila():
    """Ish navbatda kutib qolsa, GitHub eski state.json bilan boshlaydi va postlar
    qayta chiqadi. Shuning uchun avval eng oxirgi holat olinadi."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    for c in (["git", "fetch", "-q", "--depth=1", "origin", "main"],
              ["git", "reset", "-q", "--hard", "FETCH_HEAD"]):
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode:
            print(f"git xato ({' '.join(c)}): {r.stderr.strip()[:200]}")
            return


def main():
    holatni_yangila()
    state = load_state()
    minutes = int(os.environ.get("RUN_MINUTES", "0") or 0)
    if minutes <= 0:  # bir martalik ishga tushirish
        made = one_round(state)
        save_state(state)
        print(f"Yangi qoralamalar: {made}, kutilayotgan: {len(state['drafts'])}")
        return
    # Uzluksiz rejim: tugmalar bir necha soniyada bajariladi,
    # manbalar har CHECK_EVERY soniyada tekshiriladi.
    stop_at = time.time() + minutes * 60
    next_check, next_save, next_reys = 0, time.time() + 600, 0
    saved = json.dumps(state, sort_keys=True)
    while time.time() < stop_at:
        yangi = 0
        if time.time() >= next_reys:
            reys_check(state)
            next_reys = time.time() + REYS_EVERY
        if time.time() >= next_check:
            yangi = one_round(state)
            next_check = time.time() + CHECK_EVERY
        else:
            try:
                process_answers(state, poll=50)
            except Exception as e:
                print(f"javoblarni o'qib bo'lmadi: {e}")
                time.sleep(10)
        now_state = json.dumps(state, sort_keys=True)
        if now_state != saved and (yangi or time.time() >= next_save):
            save_state(state)
            git_save()
            saved, next_save = now_state, time.time() + 600
    save_state(state)
    git_save()
    print(f"Tugadi. Kutilayotgan qoralamalar: {len(state['drafts'])}")


if __name__ == "__main__":
    main()
