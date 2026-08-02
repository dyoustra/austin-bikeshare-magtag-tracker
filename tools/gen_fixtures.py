"""Build test fixtures from a live capture of station_status.

The real system has been fully suspended since a May 2026 fire, so every
station reports zero. Synthetic fixtures are the only way to exercise the
states the display will show once the fleet returns.
"""

import copy
import json
import os
import urllib.request

URL = "https://austin.publicbikesystem.net/customer/gbfs/v3.0/station_status"
OUT = "fixtures"
HOME = "14"


def blank(base):
    return copy.deepcopy(base)


def find(doc, sid):
    return next(s for s in doc["data"]["stations"] if s["station_id"] == sid)


def set_station(st, avail, docks_open, types, disabled=0, docks_bad=0, renting=True):
    st["num_vehicles_available"] = avail
    st["num_docks_available"] = docks_open
    st["num_vehicles_disabled"] = disabled
    st["num_docks_disabled"] = docks_bad
    st["is_renting"] = renting
    st["is_returning"] = docks_open > 0
    st["is_installed"] = True
    st["vehicle_types_available"] = [
        {"vehicle_type_id": k, "count": v} for k, v in types.items()
    ]


def main():
    os.makedirs(OUT, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=30) as r:
        live = json.loads(r.read())

    def write(name, doc):
        with open(os.path.join(OUT, name + ".json"), "w") as f:
            json.dump(doc, f, separators=(",", ":"))
        print("wrote", name)

    # The live feed IS the outage case.
    write("outage", live)

    d = blank(live)
    set_station(find(d, HOME), 3, 9, {"EFIT": 2, "FIT": 1}, docks_bad=1)
    for s in d["data"]["stations"]:
        s["is_renting"] = True
    write("busy", d)

    d = blank(live)
    set_station(find(d, HOME), 13, 0, {"EFIT": 5, "FIT": 8})
    write("full", d)

    d = blank(live)
    set_station(find(d, HOME), 4, 4, {"EFIT": 1, "FIT": 3}, disabled=2, docks_bad=3)
    write("broken_docks", d)

    d = blank(live)
    set_station(find(d, HOME), 1, 12, {"FIT": 1})
    write("single_bike", d)

    # Roughly a third of stations back online, as expected after Aug 11.
    d = blank(live)
    for i, s in enumerate(d["data"]["stations"]):
        if i % 3 == 0:
            cap = s["num_docks_available"]
            avail = min(4, max(1, cap // 4))
            set_station(
                s, avail, cap - avail,
                {"EFIT": avail // 2, "FIT": avail - avail // 2},
            )
    write("partial_recovery", d)

    # Missing keys and a wrong-typed field, to exercise the error paths.
    d = blank(live)
    del d["data"]["stations"][5]["num_vehicles_available"]
    d["data"]["stations"][6]["num_docks_available"] = None
    d["data"]["stations"][7].pop("vehicle_types_available", None)
    write("malformed", d)


if __name__ == "__main__":
    main()
