import asyncio
import re
import sys
import os

# Add backend directory to Python path
sys.path.insert(0, "e:\\Users\\swaroop.naik\\RIL_BOT\\DEAC_Platform")

from backend.core.api_connector import DashboardAPIConnector
from backend.config.settings import get_settings

def split_select_columns(select_text: str) -> list[str]:
    """Split the SELECT clause columns, ignoring commas inside parentheses."""
    columns = []
    current_col = []
    paren_depth = 0
    
    # We iterate character by character to handle parentheses nesting
    for char in select_text:
        if char == '(':
            paren_depth += 1
            current_col.append(char)
        elif char == ')':
            paren_depth = max(0, paren_depth - 1)
            current_col.append(char)
        elif char == ',' and paren_depth == 0:
            columns.append("".join(current_col).strip())
            current_col = []
        else:
            current_col.append(char)
            
    if current_col:
        columns.append("".join(current_col).strip())
        
    return [c for c in columns if c]

def extract_column_name(col_expr: str) -> str:
    """Extract column name/alias from SQL column expression."""
    # Remove extra spaces/newlines
    col_expr = re.sub(r"\s+", " ", col_expr).strip()
    
    # Check if there is an alias (e.g. 'EXPR as ALIAS' or 'EXPR ALIAS')
    # Let's check for ' AS ' (case insensitive)
    match_as = re.search(r"\bAS\b\s+(\w+)\s*$", col_expr, re.IGNORECASE)
    if match_as:
        return match_as.group(1).upper()
        
    # Check if the last word is an alias (cannot contain operator/parenthesis/dot)
    # We must be careful not to pick up part of a function or expression
    # E.g. 'T.UNIT', 'TRUNC(T.CHANGE_DT)', 'T.PROJECT_JOBNO job_identifier'
    words = col_expr.split()
    if len(words) > 1:
        last_word = words[-1]
        # An alias must be a simple identifier: letters, numbers, underscores, no symbols
        if re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", last_word) and not re.match(r"\b(?:END|ELSE|THEN|WHEN|NULL|AND|OR|NOT)\b", last_word, re.IGNORECASE):
            # Verify if the prefix is not just an operator
            return last_word.upper()
            
    # If no alias, clean up table prefix (e.g. 'T.UNIT' -> 'UNIT')
    # If the expression ends with a column name, extract it
    last_segment = col_expr.split('.')[-1].strip()
    # Remove non-identifier chars
    cleaned = re.sub(r"[^a-zA-Z0-9_]", "", last_segment)
    return cleaned.upper()

def infer_columns_from_query(query: str) -> list[str]:
    """Parse column names/aliases from SQL query string."""
    if not query:
        return []
        
    # Standardize whitespace
    query_clean = re.sub(r"\s+", " ", query).strip()
    
    # Find the first SELECT and the matching FROM at the same nesting level.
    # To keep it simple but robust: we find 'SELECT' (case-insensitive)
    # and then find the corresponding 'FROM' (ignoring subqueries inside parens)
    select_match = re.match(r"^SELECT\b", query_clean, re.IGNORECASE)
    if not select_match:
        # If it doesn't start with SELECT, maybe there are leading comments or WITH clause
        # Let's search for the first SELECT
        select_pos = query_clean.lower().find("select ")
        if select_pos == -1:
            return []
        query_clean = query_clean[select_pos:]
        
    # We find the outer 'FROM' by matching parentheses
    paren_depth = 0
    from_pos = -1
    for i in range(len(query_clean) - 4):
        char = query_clean[i]
        if char == '(':
            paren_depth += 1
        elif char == ')':
            paren_depth = max(0, paren_depth - 1)
        elif paren_depth == 0 and query_clean[i:i+5].lower() == 'from ':
            from_pos = i
            break
            
    if from_pos == -1:
        # Fallback to simple regex if nested FROM not found
        from_match = re.search(r"\bFROM\b", query_clean, re.IGNORECASE)
        if from_match:
            from_pos = from_match.start()
        else:
            return []
            
    select_text = query_clean[7:from_pos].strip()
    raw_cols = split_select_columns(select_text)
    
    inferred_cols = []
    for r in raw_cols:
        name = extract_column_name(r)
        if name:
            inferred_cols.append(name)
    return inferred_cols

async def main():
    connector = DashboardAPIConnector()
    print("Fetching active reports from menu...")
    records = await connector._fetch_menu_raw()
    
    success_count = 0
    for i, r in enumerate(records):
        rid = str(r["REPORT_ID"])
        name = r.get("REP_DESC") or r.get("REP_LONG_DESC") or rid
        query = r.get("REPORT_QRY")
        
        cols = infer_columns_from_query(query)
        if cols:
            success_count += 1
            print(f"[{i+1}/{len(records)}] Report {rid} ({name}): parsed {len(cols)} columns successfully")
            print(f"    Columns: {cols[:5]} ... (total {len(cols)})")
        else:
            print(f"[{i+1}/{len(records)}] Report {rid} ({name}): FAILED to parse columns! Query: {query[:100]}...")
            
    print(f"\nParsed {success_count}/{len(records)} reports successfully.")

if __name__ == "__main__":
    asyncio.run(main())
