"""The location rule: anywhere in India, or remote where the posting allows
India. Every case here is a way boards actually write places."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobradar.india import allows_india, is_india, where
from jobradar.main import passes_filters, remote_blocked

# --- 1. anywhere in India: country, any state, any city, the code ----------------------
for loc in ["India", "Remote, India", "India (Remote)", "Pan India", "Bengaluru", "Bangalore, Karnataka",
            "Lucknow, Uttar Pradesh", "Nagpur", "Kochi, Kerala", "Remote - IN", "IN", "Remote (IND)",
            "Hyderabad, Telangana", "Gurugram / Remote", "Bhubaneswar", "Thane West", "Delhi NCR",
            "Ahmedabad, GJ, IN", "Work from home - Pune", "Visakhapatnam, AP"]:
    assert is_india(loc) and where(loc) == "india", loc

# never India: Indiana's code, India inside other words, places abroad of the same name
for loc in ["Indianapolis, IN", "Indiana", "Carmel, IN", "Hyderabad, Sindh, Pakistan",
            "Lahore, Punjab, Pakistan", "Remote - US", "London", "Salem, Oregon", "Dhaka, Bangladesh",
            "Inside Sales"]:
    assert not is_india(loc), loc

# --- 2. remote with no country: read the posting first ---------------------------------
for loc in ["Remote", "Anywhere", "Worldwide", "Remote - Worldwide", "Global", "Remote (APAC)",
            "Work from home", "", "Remote / Anywhere", "Flexible"]:
    assert where(loc) == "open", loc
# --- 3. anything else is elsewhere -----------------------------------------------------
for loc in ["Remote - US", "Remote, EMEA", "San Francisco", "Remote (Canada)", "United States",
            "Berlin, Germany", "Remote - Europe", "Seattle or Remote"]:
    assert where(loc) == "elsewhere", loc

# --- the posting decides an open remote job ---------------------------------------------
pad = " We build tools for teams. " * 10        # a posting long enough to judge


def post(text):
    return {"description": pad + text}


yes = ["This role is fully remote within India.",
       "We are hiring across India, Bengaluru preferred.",
       "Candidates based in India or the US are welcome.",
       "Remote within India or the US.",                         # India allowed beats a limit
       "Work from anywhere in the world - we are a globally distributed team.",
       "Our team is spread worldwide.",
       "We have engineers in Pune and Berlin."]                  # names India, no limit
no = ["You must be authorized to work in the United States. Our Bangalore office is growing.",
      "This position is US only.",
      "Candidates must reside in the US or Canada.",
      "Open to residents of the European Union.",
      "Remote within the US only.",
      "We value great code and great people.",                   # no sign India is allowed
      ]
for t in yes:
    ok, why = allows_india(post(t))
    assert ok, (t, why)
for t in no:
    ok, why = allows_india(post(t))
    assert not ok, (t, why)
assert allows_india({"description": "Remote."}) == (False, "remote, posting unreadable")

# --- wired into the filters --------------------------------------------------------------
f = {"locations": ["india", "bengaluru"]}
job = lambda loc, desc="": {"title": "Backend Developer", "location": loc, "company": "Acme",  # noqa: E731
                            "url": "https://acme.in/jobs/1", "description": desc}
assert passes_filters(job("Nagpur, Maharashtra"), f, check_experience=False)       # any city now
assert passes_filters(job("Remote - IN"), f, check_experience=False)
assert passes_filters(job("Remote"), f, check_experience=False)                    # read it first
assert not passes_filters(job("Remote - US"), f, check_experience=False)
assert not passes_filters(job("Indianapolis, IN"), f, check_experience=False)
# after the posting is read
assert remote_blocked(job("Remote", pad + "Remote within India."), f) == ""
assert remote_blocked(job("Remote", pad + "Must be authorized to work in the US."), f).startswith(
    "remote, limited to elsewhere")
assert remote_blocked(job("Bengaluru"), f) == ""                                    # not remote: no check
# someone who lists "remote" themselves takes every remote job, unread
assert remote_blocked(job("Remote", "short"), {"locations": ["india", "remote"]}) == ""
# without "india" in the list nothing changes: only the listed words count
assert not passes_filters(job("Nagpur"), {"locations": ["bengaluru"]}, check_experience=False)

print("india tests PASS")
