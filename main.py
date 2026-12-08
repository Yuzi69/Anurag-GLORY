# ═══════════════════════════════════════════════════════════════════════════
#  main.py — Entry Point & Security (Locking System)
#  Owner: Anurag Singh | Telegram: @Developer_NovaG
# ═══════════════════════════════════════════════════════════════════════════

import sys
import os
import hashlib
import asyncio
from datetime import datetime

# ═══════════════ OWNER DETAILS ═══════════════
_OWNER_NAME = "Anurag Singh"
_TG_ID = "@Developer_NovaG"

_SIG_FILE = "signature.txt"

def _lock_tool():
    """Pehli baar chalane par match.py ka hash bana kar lock karta hai."""
    try:
        with open("match.py", "rb") as f:
            match_data = f.read()
        match_hash = hashlib.sha256(match_data).hexdigest()
        
        with open(_SIG_FILE, "w") as f:
            f.write(match_hash)
        print(f"\n  🔒 [SECURITY LOCKED]")
        print(f"  Match.py ka hash save ho gaya hai. Ab koi ise change nahi kar sakta.")
    except Exception as e:
        print(f"  X Error locking file: {e}")
        sys.exit(1)

def _verify_match_integrity():
    """Check karta hai ki match.py ke saath ched-chaad hui hai ya nahi."""
    if not os.path.exists(_SIG_FILE):
        _lock_tool() # Agar signature nahi hai, toh pehli baar lock kar do
        return True

    try:
        with open(_SIG_FILE, "r") as f:
            expected_hash = f.read().strip()
            
        with open("match.py", "rb") as f:
            match_data = f.read()
        current_hash = hashlib.sha256(match_data).hexdigest()
        
        if current_hash != expected_hash:
            return False
        return True
    except Exception as e:
        print(f"  [Error checking match.py: {e}]")
        return False

def _show_violation():
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║  ⛔ SECURITY VIOLATION / ACCESS DENIED                        ║
║                                                              ║
║  match.py file has been MODIFIED without permission!         ║
║  The cryptographic integrity check failed.                   ║
║                                                              ║
║  OWNER: {_OWNER_NAME:<52}║
║  TELEGRAM: {_TG_ID:<48}║
║                                                              ║
║  IF CANNOT CHANGE ANYTHING 😄                                 ║
║  BECAUSE OWNER IS YOUR DAD {_OWNER_NAME.upper():<28}║
║                                                              ║
║  AIS AAAJYE KOI KUCH BHI FILE ME CHANGE KRE THODA SA BHI     ║
║  TO AAJYE                                                    ║
╚══════════════════════════════════════════════════════════════╝
""")

# ═══════════════ BANNER ═══════════════
def _show_banner():
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║   █████╗ ███╗   ██╗██╗   ██╗██████╗  █████╗  ██████╗         ║
║  ██╔══██╗████╗  ██║██║   ██║██╔══██╗██╔══██╗██╔════╝         ║
║  ███████║██╔██╗ ██║██║   ██║██████╔╝███████║██║  ███╗        ║
║  ██╔══██║██║╚██╗██║██║   ██║██╔══██╗██╔══██║██║   ██║        ║
║  ██║  ██║██║ ╚████║╚██████╔╝██║  ██║██║  ██║╚██████╔╝        ║
║  ╚═╝  ╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝ ╚═════╝         ║
║                                                              ║
║  SINGH EDITION — All Regions Support                         ║
║                                                              ║
║  Owner      : {_OWNER_NAME:<46}║
║  Telegram   : {_TG_ID:<46}║
║                                                              ║
║  🔒 THIS FILE IS CRYPTOGRAPHICALLY LOCKED                    ║
║  ⚠️  ANY MODIFICATION WILL BREAK THE TOOL                    ║
║                                                              ║
╚══════════════════════════════════════════════════════════════╝
""")

# ═══════════════ MENU ═══════════════
def main_menu():
    # 1. Match.py Integrity Check
    if not _verify_match_integrity():
        _show_violation()
        sys.exit(1)

    # 2. Show Banner
    _show_banner()

    while True:
        print()
        print("  ╔══════════════════════════════════════════╗")
        print("  ║         MAIN MENU  BY ANURAG SINGH       ║")
        print("  ╠══════════════════════════════════════════╣")
        print("  ║  1. Gen Accounts (all regions)           ║")
        print("  ║  2. Join Guild                           ║")
        print("  ║  3. Start Match (all regions)            ║")
        print("  ║  4. Exit                                 ║")
        print("  ╚══════════════════════════════════════════╝")
        print()
        try:
            choice = input("  > ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if choice == "1":
            try:
                from core import generate_accounts_interactive
                generate_accounts_interactive()
            except Exception as e:
                print(f"  X {e}")
        elif choice == "2":
            try:
                from core import join_clan_interactive
                asyncio.run(join_clan_interactive())
            except Exception as e:
                print(f"  X {e}")
        elif choice == "3":
            try:
                from match import start_match_interactive
                asyncio.run(start_match_interactive())
            except Exception as e:
                print(f"  X {e}")
        elif choice == "4":
            break
        else:
            print(f"  ! Invalid choice")

        print()
        try:
            input("  Press Enter to continue...")
        except (EOFError, KeyboardInterrupt):
            break


if __name__ == "__main__":
    try:
        main_menu()
    except KeyboardInterrupt:
        print("\n  interrupted")
        sys.exit(0)
    except Exception as e:
        print(f"\n  Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)