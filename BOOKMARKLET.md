# DEAC Token Auto-Refresh Bookmarklet

## How to set up (one-time)

1. Open Chrome/Edge bookmarks bar (Ctrl+Shift+B to show it)
2. Right-click the bookmarks bar → **Add page** (or "Add bookmark")
3. Set **Name**: `DEAC Token Refresh`
4. Set **URL**: copy the entire line below (starting with `javascript:`)

## Bookmarklet URL

```
javascript:(function(){fetch('https://ssodev.ril.com/gentoken/fetchToken',{credentials:'include',headers:{'applicationcode':'RPMG~CRW','accept':'application/json'}}).then(r=>r.json()).then(d=>{if(!d.access_token){alert('DEAC: No token in SSO response');return;}return fetch('http://10.45.179.135:8005/api/admin/token',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bearer_token:d.access_token,refresh_token:d.refresh_token||''})});}).then(r=>r&&r.json()).then(d=>d&&alert('DEAC Token Refreshed!\nToken: '+d.token)).catch(e=>alert('DEAC Token Error: '+e));})();
```

## How to use

1. Open **https://rpmg1dev.ril.com** in your browser (must be logged in)
2. Click the **DEAC Token Refresh** bookmark
3. A popup confirms: "DEAC Token Refreshed! Token: 1bdf7943…"
4. Done — the DEAC backend now has a fresh token, valid for ~1 hour

## When to click it

- When you see authentication errors in the DEAC chat
- Or proactively every ~50 minutes to stay ahead of expiry

## What it does

1. Calls `ssodev.ril.com/gentoken/fetchToken` from your browser (which already has your MYSSO cookie)
2. Gets a fresh `access_token` + `refresh_token`
3. POSTs the token to `http://10.45.179.135:8005/api/admin/token`
4. DEAC backend updates immediately — no SSH, no restart needed

## When MYSSO cookie itself expires (rare, ~weeks)

You'll see the bookmarklet alert an error instead of a token.  
Copy the new MYSSO cookie from browser DevTools → Network tab → any request to `ssodev.ril.com` → Request Headers → `cookie` → the `MYSSO=...` value.  
Update `RIL_SSO_MYSSO_COOKIE` in `backend/.env` and restart the backend.
