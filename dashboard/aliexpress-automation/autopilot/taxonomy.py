"""Feed categories and keyword 'niches' (coherent themes for picks), with English and Hebrew labels."""

import re

# feed category -> (slug, English label, Hebrew label)
CATEGORIES = {
    "Toys & Hobbies": ("toys-hobbies", "Toys & Hobbies", "צעצועים ותחביבים"),
    "Sports & Entertainment": ("sports-entertainment", "Sports & Entertainment", "ספורט ופנאי"),
    "Home & Garden": ("home-garden", "Home & Garden", "בית וגן"),
    "Beauty & Health": ("beauty-health", "Beauty & Personal Care", "יופי וטיפוח"),
    "Automobiles, Parts & Accessories": ("car-accessories", "Car Accessories", "אביזרים לרכב"),
    "Jewelry & Accessories": ("jewelry", "Jewelry & Accessories", "תכשיטים ואביזרים"),
    "Home Improvement": ("home-improvement", "Home Improvement", "שיפוץ ובית"),
    "Tools": ("tools", "Tools", "כלי עבודה"),
    "Apparel Accessories": ("apparel-accessories", "Apparel Accessories", "אביזרי לבוש"),
    "Lights & Lighting": ("lighting", "Lights & Lighting", "תאורה"),
    "Watches": ("watches", "Watches", "שעונים"),
    "Mother & Kids": ("mother-kids", "Mother & Kids", "אמא וילדים"),
    "Motorcycle Equipments & Parts": ("motorcycle", "Motorcycle Gear", "ציוד לאופנועים"),
    "Sports Shoes,Clothing&Accessories": ("sportswear", "Sportswear & Shoes", "ביגוד ונעלי ספורט"),
    "Underwear": ("underwear", "Underwear", "הלבשה תחתונה"),
    "Home Appliances": ("appliances", "Home Appliances", "מכשירי חשמל לבית"),
    "Women's Clothing": ("womens-clothing", "Women's Clothing", "אופנת נשים"),
    "Security & Protection": ("security", "Security & Protection", "אבטחה והגנה"),
    "Luggage & Bags": ("bags", "Luggage & Bags", "תיקים ומזוודות"),
    "Furniture": ("furniture", "Furniture", "ריהוט"),
    "Hair Extensions & Wigs": ("hair", "Hair & Wigs", "שיער ופאות"),
    "Shoes": ("shoes", "Shoes", "נעליים"),
}

# Categories that are never featured in a pick (still allowed in the searchable catalog).
CATALOG_ONLY_CATEGORIES = {"Underwear"}

# (slug, English label, Hebrew label, regex on lowercase title). First match wins.
NICHES = [
    ("car", "Car upgrades", "שדרוגים לרכב",
     r"\btesla\b|carplay|android auto|dash ?cam|car (vacuum|air pump|cover|seat|mirror|charger|phone)|jump starter|\bobd\b|headlight|trunk|windshield|\bvcds\b|\bvag"),
    ("cycling", "Cycling gear", "ציוד לאופניים",
     r"\bbike\b|bicycle|cycling|\bmtb\b|saddle|e-bike|\bhub\b.*(bike|mtb)"),
    ("fishing", "Fishing gear", "ציוד דיג",
     r"fishing|baitcasting|\blure\b|\breel\b|\brod\b|squid|\bxbraid"),
    ("coffee", "Coffee gear", "ציוד לקפה",
     r"coffee|espresso|gooseneck|portafilter|\btamper\b"),
    ("watches", "Watches", "שעונים",
     r"\bwatch(es)?\b|smartwatch|smart ring"),
    ("audio", "Audio gear", "אוזניות וסאונד",
     r"earbud|earphone|headphone|headset|\biem\b|\bdac\b|amplifier|speaker|microphone|\btws\b"),
    ("gaming", "Gaming", "גיימינג",
     r"gamepad|game controller|controller for|retro game|handheld game|game console|\bps5\b|\bxbox\b|steam deck|joystick|switch 2"),
    ("pc", "PC & desk setup", "מחשב ושולחן עבודה",
     r"\bssd\b|nvme|\bddr[345]\b|\bram\b|\bcpu\b|motherboard|graphics card|webcam|capture card|laptop stand|mini pc|monitor|keyboard|\bmouse\b|usb hub|usb-c hub|docking"),
    ("charging", "Chargers & power banks", "מטענים וסוללות ניידות",
     r"power bank|charger|charging|\bgan\b|wireless charg|travel adapter"),
    ("tools", "Tools", "כלי עבודה",
     r"\bdrill\b|impact (driver|wrench)|wrench|screwdriver|soldering|multimeter|clamp meter|caliper|\btool\b|jackhammer|angle grinder|oscillating"),
    ("camping", "Camping & outdoors", "קמפינג ושטח",
     r"camping|hiking|\btent\b|sleeping pad|\btarp\b|flashlight|headlamp|lantern|solar panel|power station|lifepo4|\bsolar\b"),
    ("kids-toys", "Toys & kids", "צעצועים וילדים",
     r"\bkids?\b|children|\btoys?\b|building block|\bdoll\b|microscope for kids|early education"),
    ("beauty", "Beauty & grooming", "טיפוח ויופי",
     r"\bnail\b|shaver|trimmer|toothbrush|\bwig\b|human hair|makeup|skin care"),
    ("fashion", "Fashion", "אופנה",
     r"jacket|\bcoat\b|\bdress\b|sweater|sneaker|running shoes|\bshoes\b|jersey|shorts|\bpants\b|sandals"),
    ("bags", "Bags & travel", "תיקים ונסיעות",
     r"luggage|suitcase|backpack|shoulder bag|handbag|organizer|travel"),
    ("cleaning", "Cleaning", "ניקיון הבית",
     r"vacuum|cleaner|cleaning|steam|window cleaning|\bmop\b|cleaning brush"),
    ("smart-home", "Smart home", "בית חכם",
     r"\bsmart\b|\bwifi\b|tuya|doorbell|\bcctv\b|surveillance|ip camera|projector|android tv"),
    ("home", "Home upgrades", "שדרוגים לבית",
     r"kitchen|vacuum sealer|dehumidifier|ceiling fan|\blamp\b|shelving|shelf|storage|humidifier"),
]
_NICHE_RE = [(s, en, he, re.compile(p)) for s, en, he, p in NICHES]
NICHE_BY_SLUG = {s: (en, he) for s, en, he, _ in NICHES}


def niche_of(title: str):
    t = (title or "").lower()
    for slug, _en, _he, rx in _NICHE_RE:
        if rx.search(t):
            return slug
    return None


def niche_label(slug: str, lang: str = "en") -> str:
    en, he = NICHE_BY_SLUG.get(slug, (slug.replace("-", " ").title(), slug))
    return he if lang == "he" else en


def category_info(name: str):
    if name in CATEGORIES:
        return CATEGORIES[name]
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "other").lower()).strip("-") or "other"
    return (slug, name or "Other", name or "Other")
