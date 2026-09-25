#!/usr/bin/env python3
"""Provision (or update) an AQ Advisor client login.

You type the password at the prompt; it is turned into a salted PBKDF2 hash
LOCALLY. Only the hash ever leaves this machine -- the plaintext password is
never printed, logged, stored, or sent anywhere. Claude never sees it.

Usage (interactive password prompt):
    python provision_client.py --username oakhill --firm "Oak Hill Wealth" \
        --accent "#1F6F54" --mode cobrand

Writes the record to the Cloudflare D1 database `aqr-clients` (INSERT OR REPLACE,
so re-running updates the client / resets the password). Add --local to also
append the record to clients.local.json (the CLIENTS_JSON store used for local
`wrangler pages dev` testing) and to write to the LOCAL D1 instead of remote.

Parameters must match web/_worker.js exactly: PBKDF2-HMAC-SHA256, 100000 iters, 32-byte key.
"""
import argparse, getpass, hashlib, json, os, secrets, subprocess, sys

ITERS = 100000
DKLEN = 32
D1CFG = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".aqr_d1")   # {"database_name":...,"database_id":...}
LOCALJSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "clients.local.json")


def hash_password(password: str, salt_hex: str) -> str:
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), ITERS, dklen=DKLEN)
    return dk.hex()


def make_record(password: str, firm: str, accent: str, mode: str, logo: str) -> dict:
    salt = secrets.token_hex(16)
    return {
        "salt": salt,
        "hash": hash_password(password, salt),
        "firmName": firm,
        "logo": logo or "",
        "accent": accent or "#B8935A",
        "brandMode": mode,
        "active": True,
    }


def d1_name(explicit):
    if explicit:
        return explicit
    if os.path.exists(D1CFG):
        try:
            return json.load(open(D1CFG)).get("database_name")
        except Exception:
            return None
    return None


def sqlq(s):
    """Single-quote and escape a value for a SQL string literal."""
    return "'" + str(s).replace("'", "''") + "'"


def main():
    ap = argparse.ArgumentParser(description="Provision an AQ Advisor client login.")
    ap.add_argument("--username", required=True, help="login username (lowercased)")
    ap.add_argument("--firm", required=True, help="firm display name, e.g. 'Oak Hill Wealth'")
    ap.add_argument("--accent", default="#B8935A", help="brand accent hex (default AQ gold)")
    ap.add_argument("--mode", default="cobrand", choices=["cobrand", "whitelabel"], help="branding mode")
    ap.add_argument("--logo", default="", help="optional logo URL or data: URI")
    ap.add_argument("--database", default=None, help="D1 database name (else read from .aqr_d1)")
    ap.add_argument("--local", action="store_true", help="write to LOCAL D1 + clients.local.json for local dev")
    ap.add_argument("--print-only", action="store_true", help="never call wrangler; just print the SQL")
    args = ap.parse_args()

    username = args.username.strip().lower()
    if not username:
        sys.exit("username cannot be empty")

    # Password source, in order: AQ_PROVISION_PW env var (used by the .bat's visible prompt),
    # else a hidden getpass prompt. Either way it is hashed locally and discarded.
    env_pw = os.environ.get("AQ_PROVISION_PW")
    if env_pw:
        if len(env_pw) < 8:
            sys.exit("password must be at least 8 characters")
        pw1 = env_pw
    else:
        print("\n  Set a password for this login. Your typing is HIDDEN — no characters will")
        print("  appear as you type. Type it, press Enter, then type it again to confirm.\n")

        def read_pw(prompt):
            try:
                return getpass.getpass(prompt)
            except Exception:
                sys.exit("\nThis terminal can't hide password input (common in Git Bash).\n"
                         "Fix: run in PowerShell, or use the Add-FinancialHealth.bat file.\n")

        pw1 = read_pw(f"Password for {username} ({args.firm}): ")
        if len(pw1) < 8:
            sys.exit("password must be at least 8 characters — run the command again")
        pw2 = read_pw("Confirm password: ")
        if pw1 != pw2:
            sys.exit("passwords did not match — run the command again")

    rec = make_record(pw1, args.firm, args.accent, args.mode, args.logo)
    pw1 = None  # drop plaintext from memory asap
    os.environ.pop("AQ_PROVISION_PW", None)

    # local dev store (CLIENTS_JSON path)
    if args.local:
        store = {}
        if os.path.exists(LOCALJSON):
            try:
                store = json.load(open(LOCALJSON))
            except Exception:
                store = {}
        store[username] = rec
        json.dump(store, open(LOCALJSON, "w"), indent=2)
        print(f"[local] wrote {username} -> {LOCALJSON}")

    sql = ("INSERT OR REPLACE INTO clients "
           "(username, salt, hash, firm_name, logo, accent, brand_mode, active) VALUES ("
           + ", ".join([sqlq(username), sqlq(rec["salt"]), sqlq(rec["hash"]), sqlq(rec["firmName"]),
                        sqlq(rec["logo"]), sqlq(rec["accent"]), sqlq(rec["brandMode"]), "1"]) + ");")

    db = d1_name(args.database)
    if args.print_only or not db:
        print("\nRun this to write the record to D1:\n")
        print(f'  npx wrangler d1 execute {db or "aqr-clients"} --remote --command "{sql}"\n')
        if not db:
            print("(No D1 database known. Create with:  npx wrangler d1 create aqr-clients\n"
                  " then save {\"database_name\":\"aqr-clients\",\"database_id\":\"...\"} in .aqr_d1 or pass --database.)")
        return

    scope = "--local" if args.local else "--remote"
    cmd = ["npx", "wrangler", "d1", "execute", db, scope, "--command", sql]
    print(f"Writing {username} to D1 '{db}' ({scope}) ...")
    r = subprocess.run(cmd)
    if r.returncode == 0:
        print(f"[d1] provisioned {username} ({args.firm}) — mode={args.mode}")
    else:
        sys.exit(f"wrangler exited {r.returncode}")


if __name__ == "__main__":
    main()
