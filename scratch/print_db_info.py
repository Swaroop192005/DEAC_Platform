import sqlite3
import json

db = sqlite3.connect("./data/deac.db")
c = db.cursor()

# Print cached navigation
c.execute("SELECT cache_key, tree_json, fetched_at FROM navigation_cache;")
nav_rows = c.fetchall()
if nav_rows:
    print("\nNavigation Tree cached:")
    for key, val, fetched_at in nav_rows:
        try:
            tree = json.loads(val)
            print("Domains:")
            for d in tree.get("domains", []):
                print(f"  - Domain: {d['name']}")
                for sub in d.get("children", []):
                    print(f"    - Subdomain: {sub['name']}")
                    for rep in sub.get("children", []):
                        print(f"      - Report: ID={rep['id']}, Name={rep['name']}")
        except Exception as e:
            print(f"Error parsing navigation JSON: {e}")
else:
    print("\nNo cached navigation tree in navigation_cache.")

db.close()
