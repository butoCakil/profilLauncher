import argparse
import sys

from core.config import load_config, get_profile
from core.runner import run_profile, run_item
from core.scanner import scan_all, search, load_known_appids


def cmd_scan(keyword: str | None, show_system: bool, verbose: bool) -> int:
    entries, warnings = scan_all(include_system=show_system)
    for w in warnings:
        print(f"[PERINGATAN] {w}", file=sys.stderr)

    if keyword:
        entries = search(entries, keyword)

    if not entries:
        print("Tidak ada hasil.")
        return 0

    for e in entries:
        tag = " [SISTEM]" if e["system"] else ""
        print(f"{e['name']}{tag}")
        shown = e["launchers"] if verbose else e["launchers"][:1]
        for lc in shown:
            extra = f"  args: {lc['args']}" if lc["args"] else ""
            print(f"    {lc['type']:<6} {lc['target']}{extra}")
        sisa = len(e["launchers"]) - len(shown)
        if sisa > 0:
            print(f"    (+{sisa} cara peluncuran lain, pakai -v untuk melihat)")

    print(f"\nTotal: {len(entries)} aplikasi.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Profile launcher")
    parser.add_argument("--profile", "-p", help="nama profil yang dijalankan")
    parser.add_argument("--list", "-l", action="store_true", help="tampilkan daftar profil")
    parser.add_argument("--scan", "-s", nargs="?", const="", metavar="KATA",
                        help="pindai aplikasi terpasang, opsional saring dengan kata kunci")
    parser.add_argument("--system", action="store_true",
                        help="ikut tampilkan aplikasi sistem saat scan")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="tampilkan semua cara peluncuran tiap aplikasi")
    parser.add_argument("--test", metavar="TIPE:TARGET",
                        help="uji satu item, contoh: appid:Claude_pzs8sxrjxfjjc!Claude")
    ns = parser.parse_args()

    if ns.scan is not None:
        return cmd_scan(ns.scan or None, ns.system, ns.verbose)

    if ns.test:
        itype, _, target = ns.test.partition(":")
        ok, msg = run_item({"type": itype, "target": target}, load_known_appids())
        print(f"[{'OK' if ok else 'GAGAL'}] {target} -> {msg}")
        return 0 if ok else 2

    cfg = load_config()

    if ns.list or not ns.profile:
        names = [p.get("name", "?") for p in cfg.get("profiles", [])]
        print("Profil tersedia:" if names else "Belum ada profil.")
        for n in names:
            print(f"  - {n}")
        return 0

    profile = get_profile(cfg, ns.profile)
    if profile is None:
        print(f"Profil '{ns.profile}' tidak ditemukan.", file=sys.stderr)
        return 1

    def report(rec):
        mark = "OK " if rec["ok"] else "GAGAL"
        print(f"[{mark}] {rec['target']} -> {rec['message']}")

    results = run_profile(profile, on_event=report)
    failed = sum(1 for r in results if not r["ok"])
    print(f"\nSelesai: {len(results) - failed} berhasil, {failed} gagal.")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())