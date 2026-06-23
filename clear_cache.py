"""Inspect and clear stale/poisoned schema cache entries from SQLite."""
import sqlite3
import json

db = sqlite3.connect("./data/deac.db")
c = db.cursor()

c.execute("SELECT report_id, schema_json, fetched_at FROM metadata_cache ORDER BY fetched_at DESC")
rows = c.fetchall()

print(f"Total cached schemas: {len(rows)}\n")
poisoned = []
for report_id, schema_json, fetched_at in rows:
    try:
        schema = json.loads(schema_json)
        cols = [col["name"] for col in schema.get("columns", [])]
        is_poisoned = cols == ["'ERROR'"] or cols == ["ERROR"] or (len(cols) == 1 and "ERROR" in cols[0])
        status = "*** POISONED ***" if is_poisoned else "OK"
        print(f"  [{status}] report_id={report_id}  cols={cols[:5]}  fetched={fetched_at}")
        if is_poisoned:
            poisoned.append(report_id)
    except Exception as e:
        print(f"  [INVALID JSON] report_id={report_id}  error={e}")
        poisoned.append(report_id)

if poisoned:
    print(f"\nDeleting {len(poisoned)} poisoned cache entries: {poisoned}")
    for rid in poisoned:
        c.execute("DELETE FROM metadata_cache WHERE report_id=?", (rid,))
    db.commit()
    print("Done. Deleted all poisoned entries.")
else:
    print("\nNo poisoned entries found.")

db.close()
