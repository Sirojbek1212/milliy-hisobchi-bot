"""Yangiliklar postining ko'rinishi: mavzuli rasm va tartibli, emojili matn."""
import html
import io
import re
import zipfile
from pathlib import Path

PAPKA = Path(__file__).parent

# (kalit so'zlar, yorliq, to'q rang, och rang, [katta belgi va yonidagilar])
# Tartib muhim: aniq mavzular yuqorida, umumiylari pastda
MAVZULAR = [
    (r"to.lov hujjatlarini qabul|to.lov vaqti", "BANK • TO'LOV VAQTI", "#7a1020", "#d2453a", "🏦⏰💳📨"),
    (r"soxta|firibgar|aldov|ogoh bo.l|virus", "OGOH BO'LING", "#6d0f1f", "#e0393e", "🚨🛡️⚠️📵"),
    (r"markirovka|asl belgisi|\bgtin", "MARKIROVKA", "#063f46", "#12a594", "🏷️📦🥤📱"),
    (r"zargar|qimmatbaho metall|affinaj", "ZARGARLIK", "#4a1458", "#b04fc4", "💍💎⚖️🧾"),
    (r"benzin|yoqilg|suyultirilgan gaz|taksi|kuryer|yuk tash", "YOQILG'I VA TRANSPORT", "#7a2a05", "#f0861d", "⛽🚕🚚🧾"),
    (r"chorva|qishloq xo.jalig|fermer", "YER VA QISHLOQ XO'JALIGI", "#1b4d1e", "#6bab33", "🌾🐄🚜🏞️"),
    (r"texnik ish|server|axborot tizim|uzilish", "TEXNIK ISHLAR", "#1f2937", "#5b7083", "🛠️💻⏳🔌"),
    (r"so.nggi kun|oxirgi kun|eslatma|eslatadi|muddat", "MUDDATNI UNUTMANG", "#7b1231", "#ef5a4c", "⏰🔔📝⏳"),
    (r"korporativ karta|bank karta|korporativ bank", "KORPORATIV KARTA", "#152a72", "#4a7bf0", "💳🛒📱🧾"),
    (r"hisobvaraq-faktura|hisob-faktura|\behf|didox", "ELEKTRON FAKTURA", "#14346b", "#2f87d8", "🧾💻✍️📨"),
    (r"kassa|\bkkm|onlayn-nkt|naqd pul|\bchek", "KASSA", "#5a3a07", "#d99a1c", "🧾💵🛒🖨️"),
    (r"pensiya|nafaqa|bolnichniy|ijtimoiy sug.urta", "PENSIYA VA NAFAQA", "#40306e", "#8f74d6", "👵💊🤝💰"),
    (r"mhms|bhms|audit|balans|moliyaviy hisobot", "HISOB VA AUDIT", "#17306b", "#3f7fce", "📊🔍📚🧮"),
    (r"ish haqi|mehnat|xodim|ta.til|jshds|kadr", "ISH HAQI VA KADRLAR", "#0f3f6b", "#2f94c9", "👥💰📋🧮"),
    (r"pul-kredit|inflya|asosiy stavka|refinans", "PUL-KREDIT SIYOSATI", "#0b3d2e", "#2a9d6f", "🏦📈🪙📊"),
    (r"valyuta|dollar|yevro", "VALYUTA", "#0b3d2e", "#2fae66", "💱💵💶📈"),
    (r"bojxona|import|eksport", "BOJXONA", "#0b3558", "#2b8fb8", "🚢📦🌍🛃"),
    (r"o.quv markaz|ta.lim|talaba|maktab|universitet", "TA'LIM", "#0f3a6b", "#4b93e6", "🎓📚🏫✏️"),
    (r"qarz ber|qarz shartnoma|\bkredit", "QARZ VA KREDIT", "#4a2511", "#c67b3a", "🤝💰📝🏦"),
    (r"jarima|penya|tekshiruv", "TEKSHIRUV VA JARIMA", "#5b1522", "#c8463f", "🔎📋⚖️💸"),
    (r"mol-mulk|yer solig|ko.chmas mulk|ijara", "MOL-MULK", "#4a2f10", "#c08a35", "🏠🔑📐🧾"),
    (r"\bqqs|qo.shilgan qiymat", "QQS", "#43206f", "#9a55d6", "🧮🧾🛒💰"),
    (r"foyda solig|aylanma", "KORXONA SOLIQLARI", "#143a63", "#3a88c8", "🏢📈🧮💰"),
    (r"viloyat|yig.ilish|investitsiya|iqtisodiyot", "IQTISODIYOT", "#0c4a5e", "#26a0b5", "🏙️📈🤝🏗️"),
    (r"imtiyoz|tadbirkor|biznes", "TADBIRKORLARGA", "#124a3c", "#2fa67e", "💼🚀🤝📈"),
    (r"qonun|qaror|farmon|kodeks|nizom", "QONUNCHILIK", "#3a1c12", "#b0622f", "⚖️📜🏛️🖋️"),
    (r"soliq", "SOLIQ", "#0d3b6e", "#2a7fc6", "🏛️🧾🧮💼"),
    (r"buxgalter|hisobot", "BUXGALTERIYA", "#1d2a6b", "#5870dc", "🧮📊🗂️☕"),
]
UMUMIY = ("", "YANGILIK", "#22313f", "#56788f", "📰📢🗞️💬")


def oddiy(t):
    return re.sub(r"[ʻʼ‘’`ʿ]", "'", t).lower()


def mavzu(sarlavha, matn=""):
    """Avval sarlavhaga, topilmasa matnga qarab mavzuni tanlaydi."""
    for t in (sarlavha, matn[:700]):
        t = oddiy(t)
        for m in MAVZULAR:
            if re.search(r"(?<!\w)(?:" + m[0] + ")", t):
                return m
    return UMUMIY


def belgilar(m):
    """'⛽🚕🚚🧾' -> ro'yxat (tarkibiy belgilarni buzmasdan)."""
    return re.findall(r".\ufe0f?", m[4])


# ---------------- matn ----------------
# Har postda takrorlanadigan aloqa ma'lumotlari va havolasi yo'qolgan qatorlar
KERAKSIZ = re.compile(
    r"tezkor yordam|hududlararo soliq inspeksiyasi bilan|call-markaz|ichki raqam|"
    r"savol va javob|^.{0,40}(?:batafsil|подробн).{0,40}$|maqolani o'qish|> > >|"
    r"tavsiya siz uchun foydali|^\W*soliq qo'mitasi xabar beradi|"
    r"^\W*buxgalter\.uz eslatadi|^\W*(telegram|тelegram|prezident\.uz)\s*\||"
    r"(facebook|youtube|instagram|threads).*\|", re.I)
# O'zga saytning maqolasiga ishora: bizning kanalda ma'nosi yo'q
ISHORA = re.compile(r"[^.!?]*\b(?:maqolamizda|sharhimizda|tavsiyamizda)\b[^.!?]*[.!?]?\s*", re.I)
BELGI = r"[^\w\s\"'«»“”(№+]"        # qator boshidagi emoji va nuqtalar
ROYXAT = re.compile(r"^\s*(?:[-–—•▪●*◾◽🔹🔸▫✔✅➡👉🔵⭕]\ufe0f?\s*|\d+[.)]\s+)+")
QATOR_EMOJI = [
    (r"^misol", "🧮"), (r"^(muhim|diqqat)", "❗️"), (r"qanday olish|ariza", "📝"),
    (r"kimlar|quyidagi toifa", "👤"), (r"manzil", "📍"), (r"telefon|qo'ng'iroq", "📞"),
    (r"jarima|taqiqlan|mumkin emas", "⛔️"), (r"muddat|gacha|kun ichida", "⏳"),
    (r"kuchga kir|amal qiladi", "📅"), (r"imtiyoz|qaytaril", "🎁"),
    (r"\d\s*(foiz|%)|stavka", "📈"), (r"\d so'm|summasi", "💰"),
    (r"kodeksi|qarori|farmoni|qonuni\b|vmq|pq-|pf-|o'rq", "📜"),
    (r"ilova|kabinet|my\.soliq|onlayn", "📱"),
]


def uzunlik(t):
    """Telegram hisobidagi uzunlik: teglarsiz, UTF-16 birliklarida."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", t)).encode("utf-16-le")) // 2


def _e(t):
    return html.escape(t, quote=False)


def _bosh(t):
    t = t.strip()
    return t[:1].upper() + t[1:]


def beza(matn, joy=760):
    """Lotinga o'girilgan matndan tartibli post yasaydi.
    Bloklar orasi ochiq, ro'yxatlar ramkada; sig'maganda butun gap yoki butun band tushadi."""
    # matnda xatboshilar bo'sh qator bilan ajratilgan; qatorlar tartibi saqlanadi
    qat = [re.sub(r"[ \t\xa0]+", " ", x).strip() for x in matn.split("\n")]
    toza, tashla = [], False
    for x in qat:
        lo = oddiy(x)
        if "tavsiya siz uchun foydali" in lo:
            tashla = True  # undan keyin faqat havolasi yo'qolgan maqola nomlari keladi
        if tashla or KERAKSIZ.search(lo) or (x and not re.search(r"\w", x)):
            continue
        qisqa = ISHORA.sub("", x).strip()
        x = qisqa if len(qisqa) > 40 else x
        if x or (toza and toza[-1]):
            toza.append(x)
    dona = [x for x in toza if x]
    if not dona:
        return ""
    # --- sarlavha
    sar = re.sub(rf"^(?:{BELGI}|\s)+", "", dona[0])
    keyin = toza[toza.index(dona[0]) + 1:]
    while keyin and not keyin[0]:
        keyin.pop(0)
    m = mavzu(sar, matn)
    if re.match(r"hurmatli\b", sar, re.I):
        m = mavzu("", matn.split("\n", 2)[-1])
        sar = {"TEXNIK ISHLAR": "Texnik ishlar: tizimda uzilish bo'lishi mumkin"}.get(m[1], "Muhim e'lon")
    elif keyin and len(sar) < 28 and len(keyin[0]) < (240 if re.match(r"\d{4}-yil", sar) else 170) and not ROYXAT.match(keyin[0]):
        qosh = re.sub(rf"^(?:{BELGI}|\s)+", "", keyin.pop(0))
        sar = sar.rstrip(" :.") + ": " + qosh
    elif len(sar) > 150:  # sarlavhasi yo'q, bitta uzun xatboshi
        g = re.match(r"(.{30,210}?[.!?])\s+(?=[A-ZO'«\"0-9])(.*)", sar, re.S)
        if g:
            sar = g.group(1)
            keyin.insert(0, g.group(2))
    sar = _bosh(sar).rstrip(" .:-—–;")
    asosiy = belgilar(m)[0]
    # --- bloklar: xatboshi yoki ro'yxat
    blok, i = [], 0
    while i < len(keyin):
        x = keyin[i]
        if not x:
            i += 1
            continue
        if ROYXAT.match(x):
            r = []
            while i < len(keyin) and (not keyin[i] or ROYXAT.match(keyin[i])):
                if keyin[i]:
                    r.append(ROYXAT.sub("", keyin[i]).strip())
                i += 1
            blok.append(("r", r))
            continue
        # ";" bilan tugagan ketma-ket xatboshilar aslida ro'yxat
        r, j = [], i
        while j < len(keyin) and (not keyin[j] or keyin[j].endswith(";") or (r and r[-1].endswith(";"))):
            if keyin[j]:
                r.append(keyin[j])
            j += 1
        if len(r) > 1:
            blok.append(("r", r))
            i = j
            continue
        yopishgan = i > 0 and bool(keyin[i - 1]) and bool(blok) and blok[-1][0] != "r"
        blok.append(("y" if yopishgan else "p", re.sub(rf"^(?:{BELGI}|\s)+", "", x)))
        i += 1
    # --- yig'ish
    chiq = f"{asosiy} <b>{_e(sar)}</b>"
    ishlatilgan = {asosiy}

    def belgi(t, yoq):
        for p, em in QATOR_EMOJI:
            if em not in ishlatilgan and re.search(p, oddiy(t)):
                ishlatilgan.add(em)
                return em
        return yoq

    bosh_edi = False
    for n, (tur, q) in enumerate(blok):
        ora = "\n" if tur == "y" or bosh_edi else "\n\n"
        bosh_edi = False
        if tur == "r":
            qator, ichki = [], ""
            for z in q:
                g = re.match(r"([^:–—]{3,60}?)\s*(?::|\s[-–—])\s+(.+)", z)
                t = f"<b>{_e(_bosh(g.group(1)))}:</b> {_e(g.group(2))}" if g else _e(_bosh(z))
                yangi = "\n".join(qator + ["🔹 " + t])
                if uzunlik(chiq + "\n\n" + yangi) > joy:
                    break
                qator.append("🔹 " + t)
                ichki = yangi
            if not qator:
                break
            chiq += f"{ora}<blockquote>{ichki}</blockquote>"
            if len(qator) < len(q):
                break
            continue
        kichik = len(q) < 60 and (q.endswith((":", "?")) or (
            n + 1 < len(blok) and len(q) < 25 and not q.endswith(".")))
        if kichik:  # oraliq sarlavha: ostidagisi sig'masa, yolg'iz qolmasin
            if n + 1 >= len(blok) or uzunlik(chiq) + len(q) + 90 > joy:
                break
            chiq += f"\n\n{belgi(q, '📌')} <b>{_e(_bosh(q))}</b>"
            bosh_edi = True
            continue
        old = "" if n == 0 else (belgi(q, "") + " ").lstrip()
        if uzunlik(chiq) + 4 + uzunlik(old) + len(q) > joy:
            butun = ""
            for g in re.split(r"(?<=[.!?])\s+(?=[A-ZO«\"])", q):
                if uzunlik(chiq) + 6 + len(butun) + len(g) > joy:
                    break
                butun = (butun + " " + g).strip()
            if butun:
                chiq += f"{ora}{old}{_e(butun)}"
            break
        chiq += f"{ora}{old}{_e(q)}"
    # oxirida yolg'iz qolgan oraliq sarlavha bo'lsa, olib tashlanadi
    return re.sub(r"\n\n\S+ <b>[^<]*</b>$", "", chiq) if chiq.count("\n\n") else chiq


# ---------------- rasm ----------------
def _hex(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _emoji(em):
    """Rangli belgi (Noto Emoji, OFL litsenziyasi) belgilar.zip dan olinadi."""
    from PIL import Image
    kod = "-".join(f"{ord(c):x}" for c in em if c != "\ufe0f")
    with zipfile.ZipFile(PAPKA / "belgilar.zip") as z:
        return Image.open(io.BytesIO(z.read(kod + ".png"))).convert("RGBA")


def stiker(em, olcham, burchak=0):
    """Belgini oq hoshiyali, soyali stikerga aylantiradi."""
    from PIL import Image, ImageFilter
    q = max(6, olcham // 22)
    e = _emoji(em).resize((olcham, olcham), Image.LANCZOS)
    if burchak:
        e = e.rotate(burchak, Image.BICUBIC, expand=True)
    ch = q * 5
    W, H = e.width + 2 * ch, e.height + 2 * ch
    niqob = Image.new("L", (W, H), 0)
    niqob.paste(e.getchannel("A"), (ch, ch))
    kich = niqob.resize((W // 2, H // 2)).point(lambda v: 255 if v > 90 else 0)
    k = q | 1
    kich = kich.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.GaussianBlur(k / 2.2))
    hosh = kich.resize((W, H), Image.BICUBIC).point(lambda v: max(0, min(255, (v - 105) * 6)))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    soya = hosh.filter(ImageFilter.GaussianBlur(q * 1.4)).point(lambda v: v * 45 // 100)
    out.paste((0, 0, 0, 255), (0, q), soya)
    out.paste((255, 255, 255, 255), (0, 0), hosh)
    out.alpha_composite(e, (ch, ch))
    return out


def karta(sarlavha, manba, kanal, sana, shrift, ora, matn=""):
    """1080x1080 mavzuli rasm (PNG baytlari)."""
    from PIL import Image, ImageDraw
    m = mavzu(sarlavha, matn)
    a, b = _hex(m[2]), _hex(m[3])
    W = H = 1080
    # qiya rang o'tishi
    g = Image.linear_gradient("L").resize((W, H)).rotate(35, Image.BICUBIC, expand=True)
    g = g.crop(((g.width - 760) // 2, (g.height - 760) // 2, (g.width + 760) // 2, (g.height + 760) // 2)).resize((W, H))
    img = Image.composite(Image.new("RGB", (W, H), b), Image.new("RGB", (W, H), a), g).convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    d.ellipse([560, -260, 1300, 480], fill=(255, 255, 255, 26))
    d.ellipse([680, -140, 1180, 360], fill=(255, 255, 255, 30))
    for x in range(60, W, 60):  # mayda nuqtali naqsh
        for y in range(60, 480, 60):
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(255, 255, 255, 34))
    img.alpha_composite(ov)
    bl = belgilar(m)
    for em, olch, bur, x, y in ((bl[2], 160, 12, 160, 335), (bl[3], 150, -10, 370, 270),
                                (bl[1], 185, -12, 590, 330), (bl[0], 330, 6, 850, 240)):
        s = stiker(em, olch, bur)
        # rasm chetidan chiqmasligi uchun kesib qo'yiladi
        qat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        qat.paste(s, (x - s.width // 2, y - s.height // 2))
        img.alpha_composite(qat)
    dr = ImageDraw.Draw(img)
    f = shrift(32, True)
    tw = dr.textlength(m[1], font=f)
    dr.rounded_rectangle([60, 66, 60 + tw + 60, 132], 33, fill="white")
    dr.text((90, 99), m[1], font=f, fill=a, anchor="lm")
    # oq varaqda sarlavha
    dr.rounded_rectangle([45, 470, W - 45, 905], 44, fill="white")
    dr.rounded_rectangle([85, 520, 97, 855], 6, fill=b)
    for olch in (60, 54, 48, 43, 38, 34, 30):
        qator = ora(dr, sarlavha, shrift(olch, True), W - 45 - 130 - 50)
        if len(qator) * olch * 1.24 <= 350:
            break
    y = 687 - len(qator) * olch * 1.24 / 2
    for q in qator:
        dr.text((130, y + olch * .62), q, font=shrift(olch, True), fill=(24, 32, 44), anchor="lm")
        y += olch * 1.24
    dr.text((60, 962), kanal, font=shrift(40, True), fill="white", anchor="lm")
    dr.text((60, 1020), f"{'Manba: ' + manba + '  •  ' if manba else ''}{sana}", font=shrift(28), fill=(238, 243, 250), anchor="lm")
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    return buf.getvalue()
