"""Export redacted local trip fixtures solely for UI regression; never modifies the DB."""
import json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.storage import store
items=[]
with sqlite3.connect(store.path) as db:
    rows=db.execute("SELECT id FROM sessions ORDER BY rowid DESC LIMIT 80").fetchall()
for (sid,) in rows:
    try:
        s=store.get(sid)
        for m in s.get("messages",[]):
            if isinstance(m,dict) and isinstance(m.get("text"),str):
                m["text"]="Saved message"
        items.append(s)
    except Exception as e:
        items.append({"fixture_error":type(e).__name__})
print(json.dumps(items,ensure_ascii=True))
