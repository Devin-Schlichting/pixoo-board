# Startet die Bruecke. Kommt eine frisch geladene Fassung nicht hoch, gilt wieder die alte.
import json, os, sys, time, machine


def zurueck():
    try:
        with open("probe.json") as f:
            p = json.load(f)
    except (OSError, ValueError):
        return
    p["starts"] += 1
    if p["starts"] <= 4:
        with open("probe.json", "w") as f:
            json.dump(p, f)
        return
    print("Neue Fassung laeuft nicht, nehme die alte")
    with open("schlecht.json", "w") as f:
        json.dump(p["programm"], f)
    for n in ("board.py", "idm.py"):
        if n + ".alt" in os.listdir():
            os.rename(n + ".alt", n)
    os.remove("probe.json")


zurueck()
try:
    import board
    board.los()
except Exception as e:
    sys.print_exception(e)
    time.sleep(10)
    machine.reset()
