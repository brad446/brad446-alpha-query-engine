# 3:30 exit: close TSLA call spread in full (last 1 ct) at the mark; cancel the
# on-hold CAT working order (0 contracts, never filled). Run after remark.
import json
from datetime import datetime
from order_log import append_order
TS=datetime.now().strftime("%Y-%m-%d %H:%M")
POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))
by={p.get("id"):p for p in pos}

# --- TSLA: sell the remaining contract(s) at the mark, close ---
t=by.get("tsla_callspread")
if t and not t.get("closed"):
    ct=int(t.get("contracts") or 0)
    if ct>0:
        m=mk.get("tsla_callspread") or {}; px=float(m.get("mark") if m.get("mark") is not None else t["entry_prem"])
        mult=float(t.get("mult") or 100); e=float(t["entry_prem"]); pk=t.get("premium_kind","debit")
        rl=round(((e-px) if pk=="credit" else (px-e))*mult*ct)
        t["contracts"]=0; t["closed"]=True
        t["realized"]=round(float(t.get("realized") or 0))+rl
        t["note"]=(t.get("note") or "")+f" | EXITED IN FULL at 3:30 {TS}: sold {ct} @ {px} = {rl:+}. Closed."
        mk.setdefault("tsla_callspread",{})["mark"]=px
        append_order(ts=TS,id="tsla_callspread",sym=t["sym"],action="cut",side="Long",qty=ct,unit="ct",px=px,kind="option",
                     detail="full exit of the TSLA call-spread runner (3:30)",usd=round(px*mult*ct),realized=rl,status="filled")
        print(f"TSLA: sold {ct} @ {px} = {rl:+}. Total realized {t['realized']:+}. Closed.")
    else:
        print("TSLA: 0 contracts - nothing to sell.")
else:
    print("TSLA: not open - skip.")

# --- CAT: cancel the on-hold working order (0 ct, never filled) ---
c=by.get("cat_callspread")
if c and not c.get("closed"):
    c["closed"]=True; c["pending"]=False; c["status"]="cancelled"
    c["note"]=(c.get("note") or "")+f" | CANCELLED the on-hold working order {TS} (0 ct, never filled - exited in full per user)."
    append_order(ts=TS,id="cat_callspread",sym=c["sym"],action="cancel",side="Long",qty=0,unit="ct",px=0,kind="option",
                 detail="cancel on-hold CAT call-spread working order",usd=0,realized=0,status="cancelled")
    print("CAT: on-hold working order cancelled (0 ct, no fill).")
else:
    print("CAT: not present/already closed - skip.")

json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)
