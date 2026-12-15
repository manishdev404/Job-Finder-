"""Is a job's location anywhere in India?

With "india" in filters.locations a job anywhere in the country counts, not
only in the cities listed there: every state and union territory, the cities
boards name without a state ("Nagpur", "Lucknow"), remote-in-India, and the
country's code on its own ("Remote - IN"). Boards write places every way, so
a short list of big cities dropped jobs that were in India.
"""
from __future__ import annotations

import re

_STATES = [
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat",
    "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh",
    "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "orissa", "punjab",
    "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh", "uttarakhand",
    "west bengal", "andaman", "chandigarh", "dadra", "daman", "delhi", "jammu", "kashmir", "ladakh",
    "lakshadweep", "puducherry", "pondicherry",
]
# Cities boards name on their own. Left out on purpose: names shared with
# places abroad (Salem, Oregon; Kota, elsewhere) - those still count when the
# location also names the state or India.
_CITIES = [
    "bengaluru", "bangalore", "hyderabad", "secunderabad", "pune", "mumbai", "bombay", "navi mumbai",
    "thane", "chennai", "madras", "kolkata", "calcutta", "howrah", "new delhi", "ncr", "delhi ncr",
    "gurgaon", "gurugram", "noida", "greater noida", "ghaziabad", "faridabad", "ahmedabad",
    "gandhinagar", "surat", "vadodara", "baroda", "rajkot", "jaipur", "jodhpur", "udaipur", "lucknow",
    "kanpur", "agra", "varanasi", "prayagraj", "allahabad", "meerut", "aligarh", "bareilly",
    "nagpur", "nashik", "aurangabad", "kolhapur", "solapur", "indore", "bhopal", "gwalior",
    "jabalpur", "raipur", "bhilai", "patna", "ranchi", "jamshedpur", "dhanbad", "bhubaneswar",
    "cuttack", "guwahati", "shillong", "siliguri", "durgapur", "dehradun", "shimla", "srinagar",
    "ludhiana", "amritsar", "jalandhar", "mohali", "panchkula", "kochi", "cochin", "ernakulam",
    "trivandrum", "thiruvananthapuram", "kozhikode", "calicut", "thrissur", "kollam", "kannur",
    "coimbatore", "madurai", "tiruchirappalli", "trichy", "vellore", "tirunelveli", "hosur",
    "mysore", "mysuru", "mangalore", "mangaluru", "manipal", "udupi", "hubli", "hubballi",
    "dharwad", "belgaum", "belagavi", "visakhapatnam", "vizag", "vijayawada", "guntur", "tirupati",
    "nellore", "kakinada", "rajahmundry", "warangal", "panaji", "pan india", "pan-india",
]
_PLACE = re.compile(r"\b(india|" + "|".join(re.escape(p) for p in
                                            sorted(_STATES + _CITIES, key=len, reverse=True)) + r")\b",
                    re.I)
# The country's code as the whole location, upper case: "IN", "Remote - IN",
# "Remote (IND)". Never "Indianapolis, IN" - that IN is Indiana.
_CODE = re.compile(r"^\s*(?:(?i:remote|wfh|work from home)\s*[-–,:(/]?\s*)?(?:IN|IND)\s*\)?\s*$")
# Hyderabad and Punjab are in Pakistan too.
_ELSEWHERE = re.compile(r"\b(pakistan|bangladesh|sri lanka|nepal)\b", re.I)
_SHARED = re.compile(r"\b(hyderabad|punjab)\b", re.I)


def is_india(location: str | None) -> bool:
    loc = location or ""
    if _ELSEWHERE.search(loc):
        loc = _SHARED.sub(" ", loc)          # Lahore, Punjab, Pakistan is not India
    return bool(_PLACE.search(loc) or _CODE.match(loc))


# --------------------------------------------------------------------------
# Remote jobs that name no country.
#
# The location rule, in order:
#   1. the location names India, a state, a city or "IN"       -> India: keep
#   2. it names no place, only remote / anywhere / worldwide /
#      global / APAC / Asia                                     -> open remote:
#      read the posting before deciding (allows_india below)
#   3. anything else (another country, a foreign city,
#      "Remote - US", "Remote, EMEA")                           -> elsewhere: drop

_OPEN = re.compile(r"^(remote|fully remote|100% remote|anywhere|worldwide|world ?wide|global|globally|"
                   r"work from home|wfh|work from anywhere|distributed|apac|asia|asia[- ]pacific|"
                   r"any location|multiple locations|flexible|remote first|remote-first|"
                   r"timezone|time zone|any time ?zone|hybrid remote|on-?site or remote|"
                   r"remote friendly|remote-friendly|location|locations|n/?a|tbd|various)$", re.I)


def where(location: str | None) -> str:
    """'india', 'open' (remote with no country: read the posting) or 'elsewhere'."""
    if is_india(location):
        return "india"
    parts = [p.strip(" ()[]-–.") for p in re.split(r"[,;/|·•()\-–]+", location or "")]
    parts = [p for p in parts if p]
    if not parts or all(_OPEN.match(p) for p in parts):
        return "open"
    return "elsewhere"


# The posting allows India: it names India or an Indian place, or hires from
# anywhere. "Indian" alone is not enough ("American Indian", "Indian Ocean").
_ALLOWS = re.compile(r"\b(anywhere in the world|from anywhere|work from anywhere|worldwide|world-wide|"
                     r"any country|all countries|globally distributed|global team|hire globally|"
                     r"hiring globally|remote globally|across the globe|apac|asia[- ]pacific)\b", re.I)
# The posting restricts where you may live or work - and the place is not India.
_PLACES_ABROAD = (r"(?:the )?(?:us|u\.s\.?|usa|united states|america|north america|canada|uk|u\.k\.|"
                  r"united kingdom|great britain|eu|e\.u\.|europe|european union|emea|latam|"
                  r"latin america|germany|france|spain|netherlands|ireland|poland|portugal|australia|"
                  r"new zealand|singapore|japan|brazil|mexico|israel|philippines)")
_RESTRICTS = re.compile(
    rf"\b(?:{_PLACES_ABROAD}[- ](?:only|based (?:only|candidates|applicants))"
    rf"|(?:must|need to|required to|should) (?:be |currently )?(?:live|reside|be based|be located|"
    rf"located|based|residing|living)(?: and work)? (?:with)?in {_PLACES_ABROAD}"
    rf"|(?:authori[sz]ed|eligible|legally (?:able|allowed|permitted)|permitted|right) to work "
    rf"(?:\w+ ){{0,2}}in {_PLACES_ABROAD}"
    rf"|(?:open|available) (?:only )?to (?:candidates|applicants|residents) (?:in|of|from|based in) "
    rf"{_PLACES_ABROAD}"
    rf"|(?:candidates|applicants) (?:must be )?(?:located|based|residing) in {_PLACES_ABROAD}"
    rf"|(?:remote|work) (?:with)?in {_PLACES_ABROAD}(?: only)?\b)", re.I)


def allows_india(job: dict) -> tuple[bool, str]:
    """For an 'open' remote job, after its posting is read: may you do it
    from India? Yes only on evidence: the posting names India (or an Indian
    place), or hires from anywhere - and does not limit the job to another
    country. Nothing to read means no evidence: not kept."""
    text = re.sub(r"<[^>]+>", " ", job.get("description") or "")
    text = re.sub(r"\s+", " ", text)
    if len(text) < 200:
        return False, "remote, posting unreadable"
    # In order: India allowed in so many words beats a limit ("remote within
    # India or the US"); a limit beats India merely mentioned ("authorized to
    # work in the US ... our Bangalore office"); a mention or 'work from
    # anywhere' with no limit is enough.
    m = _INDIA_ALLOWED.search(text)
    if m:
        return True, f"remote, allows India: '{m.group(0)[:60]}'"
    m = _RESTRICTS.search(text)
    if m:
        return False, f"remote, limited to elsewhere: '{m.group(0)[:60]}'"
    if _INDIA_NAMED.search(text):
        return True, "remote, posting names India"
    if _ALLOWS.search(text):
        return True, "remote, hires from anywhere"
    return False, "remote, no sign India is allowed"


# Places a posting's text names: the country and the big cities only. The full
# list is for locations; in prose, "NCR" is a company and "Goa" a holiday.
_BIG = (r"(?:india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|gurgaon|gurugram|noida|"
        r"new delhi|delhi ncr|kolkata|ahmedabad|kochi|jaipur|indore|coimbatore|chandigarh)")
_INDIA_NAMED = re.compile(rf"\b{_BIG}\b", re.I)
_INDIA_ALLOWED = re.compile(
    # Words about who may do the job, not where a team sits: "our team based
    # in Bangalore" is no permission, "remote within India" and "hiring in
    # India" are.
    rf"\b(?:remote|hire|hiring|candidates?|applicants?|open to|anywhere in|residents? of|"
    rf"work from|working from|you (?:can|may) (?:be|live|work))\W+(?:\w+\W+){{0,4}}?{_BIG}\b", re.I)
