"""Rows gone from jobradar.db are deleted in Supabase by their key. Only an
in.(...) list puts values in double quotes: a plain eq. takes the quotes as
part of the value, and a number column (application_events.app_id) refuses
them, which failed the whole sync. No network: the requests are recorded."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jobradar import cloud

calls = []
cloud._call = lambda method, path, body=None, prefer="": calls.append((method, path))

# one key: an in.(...) list, quoted, so a comma in a value stays in it
cloud._delete("jobs", ("id",), ["a,b", "c"])
assert calls == [("DELETE", "jobs?id=in.(%22a%2Cb%22,%22c%22)")], calls

# a composite key: eq. per column, the values as they are (URL-encoded only)
calls.clear()
key = cloud._keystr({"app_id": 122, "status": "expired", "at": 1797493392.21884},
                    cloud.TABLES["application_events"]["key"])
cloud._delete("application_events", cloud.TABLES["application_events"]["key"], [key])
assert calls == [("DELETE", "application_events?app_id=eq.122&status=eq.expired"
                            "&at=eq.1797493392.21884")], calls
assert '"' not in calls[0][1] and "%22" not in calls[0][1]

print("ok - test_cloud_delete")
