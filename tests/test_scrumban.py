"""Behavioural tests for the Scrumban rules.  Run:  python tests/test_scrumban.py"""
import io, os, sys, tempfile
os.environ["SCRUMBAN_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as A

PW = {"daniel": "daniel1234", "raul": "raul1985", "christopher": "christopher1234",
      "cristian": "cristian1234", "masoud": "masoud1234", "testdev": "developer1234", "testview": "testview1234", "vic": "viewerpass1"}
def client(user):
    c = A.app.test_client()
    assert c.post("/login", data={"username": user, "password": PW[user]}).status_code == 302
    return c
def board(c): return c.get("/api/board").get_json()
def col(b, kind): return next(x for x in b["columns"] if x["kind"] == kind)
def card(b, title): return next(x for x in b["cards"] if title in x["title"])
def mv(c, cid, col_id, **kw): return c.post(f"/api/cards/{cid}/move", json={"to_col_id": col_id, **kw})

dana, alice, pat = client("daniel"), client("testdev"), client("masoud")
# the team has no viewer account, so create one to test read-only access
assert dana.post("/api/users", json={"name": "Vic Viewer", "username": "vic", "password": PW["vic"], "role": "viewer"}).status_code == 200
vic = client("vic")
# roles: Masoud is the Product Owner, Raul is an Admin, the others are Developers
assert client("raul").get("/settings").status_code == 200
assert client("cristian").get("/settings").status_code == 200      # every team member is an Admin
assert client("christopher").get("/settings").status_code == 200
assert client("testview").post("/api/cards", json={"title": "x"}).status_code == 403
assert pat.post("/api/backlog/rank", json={"ordered_ids": []}).status_code == 200
b = board(dana)
prog, review, done, ready, backlog, blocked = (col(b, k) for k in ("active", "review", "done", "ready", "backlog", "blocked"))

# 1. hard WIP limit blocks a pull (In Progress is 4/4)
bk = card(b, "Lock the final version")
r = mv(alice, bk["id"], prog["id"])
assert r.status_code == 409 and r.get_json()["code"] == "wip_blocked", r.get_json()
assert r.get_json()["can_override"] is False            # developers cannot override
# 2. manager override needs a reason, is logged, and marks the column over limit
assert mv(pat, bk["id"], prog["id"]).status_code == 409
assert mv(pat, bk["id"], prog["id"], override_reason="x").status_code == 409   # too short
r = mv(pat, bk["id"], prog["id"], override_reason="Demo for the sponsor tomorrow")
assert r.status_code == 200 and r.get_json()["override"] and r.get_json()["violation"], r.get_json()
b = board(dana); assert col(b, "active")["state"] == "over"
d = dana.get(f"/api/cards/{bk['id']}").get_json()["card"]
assert any(e["type"] == "override" and "sponsor" in e["detail"] for e in d["events"])
# 3. over-limit column still blocks other pulls
assert mv(alice, card(b, "Wrap up the interface work")["id"], prog["id"]).status_code == 409
# 4. correction: moving a card out brings it back within limit and closes the violation
c1 = card(b, "Monitor the server")
assert mv(alice, c1["id"], blocked["id"]).status_code == 200
b = board(dana); assert col(b, "active")["state"] == "at_limit"
m = dana.get("/api/measures").get_json()["summary"]["m2"]; assert m["violations"] >= 6
# 5. DoD gate
rv = card(b, "Practice the sponsor demo")
r = mv(alice, rv["id"], done["id"]); assert r.status_code == 422 and r.get_json()["code"] == "dod_incomplete"
for it in dana.get(f"/api/cards/{rv['id']}").get_json()["card"]["dod"]:
    alice.patch(f"/api/dod/{it['id']}", json={"checked": True})
assert mv(alice, rv["id"], done["id"]).status_code == 200
b = board(dana); assert card(b, "Practice the sponsor demo")["completed_at"]
# 6. blocked column sets flag; leaving clears it
assert card(b, "Monitor the server")["blocked"]
mv(alice, c1["id"], ready["id"]); assert not card(board(dana), "Monitor the server")["blocked"]
# 7. order point: Ready (2) is below 3 -> trigger; replenish clears it
assert b["order_point"]["triggered"]
r = dana.post("/api/backlog/replenish", json={"card_ids": [card(b, "Wrap up the interface work")["id"]]}).get_json()
assert r["moved"] == 1 and not board(dana)["order_point"]["triggered"]
# 8. permissions: viewer read-only, developer cannot rank backlog, flat mode opens it
assert mv(vic, card(b, "Review the database one last time")["id"], ready["id"]).status_code == 403
assert alice.post("/api/backlog/rank", json={"ordered_ids": []}).status_code == 403
assert alice.get("/settings").status_code == 403
dana.put("/api/settings", json={"flat_mode": True})
assert alice.post("/api/backlog/rank", json={"ordered_ids": []}).status_code == 200
assert vic.post("/api/cards", json={"title": "Flat-mode card"}).status_code == 200
dana.put("/api/settings", json={"flat_mode": False})
assert vic.post("/api/cards", json={"title": "nope"}).status_code == 403
# 9. creating cards copies DoD templates; bug gets the extra items
nc = dana.post("/api/cards", json={"title": "Bug X", "task_type": "bug", "size": "S"}).get_json()["card"]
assert nc["dod_total"] == 6 and nc["size"] == "S", nc
assert dana.post("/api/cards", json={"title": "bad", "size": "XXL"}).status_code == 400
# 10. rank
ids = [c["id"] for c in dana.get("/api/backlog").get_json()["backlog"]][::-1]
dana.post("/api/backlog/rank", json={"ordered_ids": ids})
assert [c["id"] for c in dana.get("/api/backlog").get_json()["backlog"]] == ids
# 11. column admin: add, rename, reorder, delete w/ move
r = dana.post("/api/columns", json={"name": "UAT", "kind": "review", "wip_limit": 1, "wip_mode": "soft"}); assert r.status_code == 200
b = board(dana); assert [c["kind"] for c in b["columns"]][-1] == "done"
uat = next(c for c in b["columns"] if c["name"] == "UAT")
dana.patch(f"/api/columns/{uat['id']}", json={"name": "Stakeholder UAT"})
mv(alice, card(b, "Fix critical frontend")["id"], uat["id"])
assert dana.delete(f"/api/columns/{uat['id']}").status_code == 400                # needs a target
assert dana.delete(f"/api/columns/{uat['id']}?move_to={prog['id']}").status_code == 200
assert dana.delete(f"/api/columns/{done['id']}?move_to={prog['id']}").status_code == 400  # last Done
assert alice.post("/api/columns", json={"name": "x"}).status_code == 403
# 12. iterations: timebox validation + rollover
assert dana.post("/api/iterations", json={"name": "Long", "start_date": "2027-01-01", "end_date": "2027-03-01"}).status_code == 400
its = dana.get("/api/iterations").get_json()["iterations"]; act = next(i for i in its if i["status"] == "active")
r = dana.post(f"/api/iterations/{act['id']}/close", json={}).get_json()
assert r["ok"] and r["rolled"] > 0 and r["next"], r
# 13. automation: all subtasks done fires; due_within escalates
cid = card(board(dana), "Monitor the event data")["id"]
sid = dana.post(f"/api/cards/{cid}/subtasks", json={"title": "only one"}) ; d = dana.get(f"/api/cards/{cid}").get_json()["card"]
dana.patch(f"/api/subtasks/{d['subtasks'][0]['id']}", json={"done": True})
n = dana.get("/api/notifications").get_json()["items"]; assert any("ready for testing" in x["message"] for x in n), n
# 14. import
csv = "title,priority,type,size,assignee\nImported A,high,bug,M,christopher\n,low,feature,,\nImported B,weird,feature,XXL,nobody\n"
r = dana.post("/api/import/cards", data={"file": (io.BytesIO(csv.encode()), "x.csv")}, content_type="multipart/form-data").get_json()
assert r["created"] == 2 and r["skipped"] == 1, r
# 15. retro action -> backlog
rid = dana.post("/api/retros", json={"name": "T", "fmt": "ssc"}).get_json()["id"]
dana.post(f"/api/retros/{rid}/items", json={"category": "start", "text": "Pair more"})
item = dana.get(f"/api/retros/{rid}").get_json()["retro"]["items"][0]
r = dana.post(f"/api/retro-items/{item['id']}/convert", json={}).get_json(); assert r["card"]["title"] == "Pair more"
# 16. analytics + exports still fine after all that
assert dana.get("/api/analytics").get_json()["kpis"]["avg_cycle"] is not None
assert dana.get("/export/report.pdf").data[:4] == b"%PDF"
print("ALL TESTS PASSED")
