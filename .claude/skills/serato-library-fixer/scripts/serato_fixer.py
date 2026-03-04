#!/usr/bin/env python3
"""
Serato DJ Library Path Fixer

Analyzes, rewrites, and cleans up file paths in Serato DJ Pro's binary database.

Usage:
    python3 serato_fixer.py analyze <serato_dir>
    python3 serato_fixer.py rewrite <serato_dir> --old-prefix <old> --new-prefix <new>
    python3 serato_fixer.py cleanup <serato_dir>
"""

import argparse
import glob
import os
import struct
import sys
from collections import Counter
from datetime import datetime


def read_database(db_path):
    """Read the Serato database file and return raw bytes."""
    with open(db_path, "rb") as f:
        return f.read()


def extract_paths(data, tag=b"pfil"):
    """Extract all file paths from a Serato binary database.

    Args:
        data: Raw bytes of the database file
        tag: The tag to search for (b'pfil' for database, b'ptrk' for crates)

    Returns:
        List of decoded UTF-16BE path strings
    """
    paths = []
    idx = 0
    while True:
        idx = data.find(tag, idx)
        if idx == -1:
            break
        length = int.from_bytes(data[idx + 4 : idx + 8], "big")
        path_bytes = data[idx + 8 : idx + 8 + length]
        try:
            path = path_bytes.decode("utf-16-be")
            paths.append(path)
        except Exception:
            pass
        idx += 8 + length
    return paths


def analyze_paths(paths):
    """Analyze path prefixes and return a Counter of common prefixes."""
    prefixes = Counter()
    for p in paths:
        parts = p.split("/")
        if len(parts) >= 5:
            prefixes["/".join(parts[:5])] += 1
        elif len(parts) >= 3:
            prefixes["/".join(parts[:3])] += 1
        else:
            prefixes[p] += 1
    return prefixes


def check_existence(paths):
    """Check how many paths actually exist on disk.

    Returns:
        Tuple of (existing_count, missing_count, missing_examples)
    """
    exist = 0
    missing = 0
    missing_examples = []
    for p in paths:
        full = "/" + p
        if os.path.exists(full):
            exist += 1
        else:
            missing += 1
            if missing <= 5:
                missing_examples.append(full)
    return exist, missing, missing_examples


def rewrite_database(db_path, old_prefixes, new_prefix, check_exists=True):
    """Rewrite paths in the Serato database V2 file.

    Correctly updates both pfil lengths AND parent otrk lengths.

    Args:
        db_path: Path to 'database V2' file
        old_prefixes: List of old path prefixes to replace (longest first)
        new_prefix: New path prefix
        check_exists: If True, only replace if file exists at new location

    Returns:
        Tuple of (total_otrk_count, replaced_count)
    """
    with open(db_path, "rb") as f:
        data = f.read()

    new_data = bytearray()
    idx = 0

    # Copy vrsn header
    if data[0:4] == b"vrsn":
        vrsn_len = int.from_bytes(data[4:8], "big")
        new_data.extend(data[0 : 8 + vrsn_len])
        idx = 8 + vrsn_len

    replaced_count = 0
    total_otrk = 0

    while idx < len(data):
        if data[idx : idx + 4] == b"otrk":
            total_otrk += 1
            otrk_len = int.from_bytes(data[idx + 4 : idx + 8], "big")
            otrk_data = bytearray(data[idx + 8 : idx + 8 + otrk_len])

            # Find pfil within this otrk
            pfil_pos = otrk_data.find(b"pfil")
            if pfil_pos != -1:
                pfil_len = int.from_bytes(
                    otrk_data[pfil_pos + 4 : pfil_pos + 8], "big"
                )
                pfil_bytes = otrk_data[pfil_pos + 8 : pfil_pos + 8 + pfil_len]

                try:
                    path = pfil_bytes.decode("utf-16-be")
                    new_path = path

                    for old_prefix in old_prefixes:
                        if path.startswith(old_prefix):
                            suffix = path[len(old_prefix) :]
                            candidate = new_prefix + suffix
                            if not check_exists or os.path.exists("/" + candidate):
                                new_path = candidate
                                replaced_count += 1
                            break

                    if new_path != path:
                        new_pfil_bytes = new_path.encode("utf-16-be")
                        new_pfil_len = len(new_pfil_bytes)

                        # Rebuild otrk_data with new pfil
                        new_otrk_data = bytearray()
                        new_otrk_data.extend(otrk_data[:pfil_pos])
                        new_otrk_data.extend(b"pfil")
                        new_otrk_data.extend(struct.pack(">I", new_pfil_len))
                        new_otrk_data.extend(new_pfil_bytes)
                        new_otrk_data.extend(
                            otrk_data[pfil_pos + 8 + pfil_len :]
                        )
                        otrk_data = new_otrk_data
                except Exception:
                    pass

            # Write otrk with UPDATED length
            new_data.extend(b"otrk")
            new_data.extend(struct.pack(">I", len(otrk_data)))
            new_data.extend(otrk_data)

            idx += 8 + otrk_len
        else:
            new_data.append(data[idx])
            idx += 1

    with open(db_path, "wb") as f:
        f.write(new_data)

    return total_otrk, replaced_count


def rewrite_crates(subcrates_dir, old_prefixes, new_prefix, check_exists=True):
    """Rewrite paths in all .crate files.

    Same logic as rewrite_database but uses ptrk instead of pfil.

    Returns:
        Dict of {crate_filename: replaced_count}
    """
    results = {}

    for crate_path in glob.glob(os.path.join(subcrates_dir, "*.crate")):
        with open(crate_path, "rb") as f:
            data = f.read()

        new_data = bytearray()
        idx = 0
        replaced = 0

        # Copy vrsn header
        if data[0:4] == b"vrsn":
            vrsn_len = int.from_bytes(data[4:8], "big")
            new_data.extend(data[0 : 8 + vrsn_len])
            idx = 8 + vrsn_len

        while idx < len(data):
            if data[idx : idx + 4] == b"otrk":
                otrk_len = int.from_bytes(data[idx + 4 : idx + 8], "big")
                otrk_data = bytearray(data[idx + 8 : idx + 8 + otrk_len])

                ptrk_pos = otrk_data.find(b"ptrk")
                if ptrk_pos != -1:
                    ptrk_len = int.from_bytes(
                        otrk_data[ptrk_pos + 4 : ptrk_pos + 8], "big"
                    )
                    try:
                        path = otrk_data[
                            ptrk_pos + 8 : ptrk_pos + 8 + ptrk_len
                        ].decode("utf-16-be")
                        new_path = path

                        for old_prefix in old_prefixes:
                            if path.startswith(old_prefix):
                                suffix = path[len(old_prefix) :]
                                candidate = new_prefix + suffix
                                if not check_exists or os.path.exists(
                                    "/" + candidate
                                ):
                                    new_path = candidate
                                    replaced += 1
                                break

                        if new_path != path:
                            new_ptrk_bytes = new_path.encode("utf-16-be")
                            new_otrk_data = bytearray()
                            new_otrk_data.extend(otrk_data[:ptrk_pos])
                            new_otrk_data.extend(b"ptrk")
                            new_otrk_data.extend(
                                struct.pack(">I", len(new_ptrk_bytes))
                            )
                            new_otrk_data.extend(new_ptrk_bytes)
                            new_otrk_data.extend(
                                otrk_data[ptrk_pos + 8 + ptrk_len :]
                            )
                            otrk_data = new_otrk_data
                    except Exception:
                        pass

                new_data.extend(b"otrk")
                new_data.extend(struct.pack(">I", len(otrk_data)))
                new_data.extend(otrk_data)
                idx += 8 + otrk_len
            else:
                new_data.append(data[idx])
                idx += 1

        with open(crate_path, "wb") as f:
            f.write(new_data)

        results[os.path.basename(crate_path)] = replaced

    return results


def cleanup_database(db_path):
    """Remove entries from the database where the file doesn't exist.

    Returns:
        Tuple of (kept_count, removed_count)
    """
    with open(db_path, "rb") as f:
        data = f.read()

    new_data = bytearray()
    idx = 0

    # Copy vrsn header
    if data[0:4] == b"vrsn":
        vrsn_len = int.from_bytes(data[4:8], "big")
        new_data.extend(data[0 : 8 + vrsn_len])
        idx = 8 + vrsn_len

    kept = 0
    removed = 0

    while idx < len(data):
        if data[idx : idx + 4] == b"otrk":
            otrk_len = int.from_bytes(data[idx + 4 : idx + 8], "big")
            otrk_data = data[idx + 8 : idx + 8 + otrk_len]

            pfil_pos = otrk_data.find(b"pfil")
            keep = True
            if pfil_pos != -1:
                pfil_len = int.from_bytes(
                    otrk_data[pfil_pos + 4 : pfil_pos + 8], "big"
                )
                try:
                    path = otrk_data[
                        pfil_pos + 8 : pfil_pos + 8 + pfil_len
                    ].decode("utf-16-be")
                    if not os.path.exists("/" + path):
                        keep = False
                except Exception:
                    keep = False

            if keep:
                new_data.extend(data[idx : idx + 8 + otrk_len])
                kept += 1
            else:
                removed += 1

            idx += 8 + otrk_len
        else:
            new_data.append(data[idx])
            idx += 1

    with open(db_path, "wb") as f:
        f.write(new_data)

    return kept, removed


def cleanup_crates(subcrates_dir):
    """Remove orphaned entries from all .crate files.

    Returns:
        Dict of {crate_filename: (kept, removed)}
    """
    results = {}

    for crate_path in glob.glob(os.path.join(subcrates_dir, "*.crate")):
        with open(crate_path, "rb") as f:
            data = f.read()

        new_data = bytearray()
        idx = 0
        kept = 0
        removed = 0

        if data[0:4] == b"vrsn":
            vrsn_len = int.from_bytes(data[4:8], "big")
            new_data.extend(data[0 : 8 + vrsn_len])
            idx = 8 + vrsn_len

        while idx < len(data):
            if data[idx : idx + 4] == b"otrk":
                otrk_len = int.from_bytes(data[idx + 4 : idx + 8], "big")
                otrk_data = data[idx + 8 : idx + 8 + otrk_len]

                ptrk_pos = otrk_data.find(b"ptrk")
                keep = True
                if ptrk_pos != -1:
                    ptrk_len = int.from_bytes(
                        otrk_data[ptrk_pos + 4 : ptrk_pos + 8], "big"
                    )
                    try:
                        path = otrk_data[
                            ptrk_pos + 8 : ptrk_pos + 8 + ptrk_len
                        ].decode("utf-16-be")
                        if not os.path.exists("/" + path):
                            keep = False
                    except Exception:
                        keep = False

                if keep:
                    new_data.extend(data[idx : idx + 8 + otrk_len])
                    kept += 1
                else:
                    removed += 1

                idx += 8 + otrk_len
            else:
                new_data.append(data[idx])
                idx += 1

        with open(crate_path, "wb") as f:
            f.write(new_data)

        results[os.path.basename(crate_path)] = (kept, removed)

    return results


def backup_database(serato_dir):
    """Create a timestamped backup of the database."""
    db_path = os.path.join(serato_dir, "database V2")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{db_path}.backup.{timestamp}"
    import shutil

    shutil.copy2(db_path, backup_path)
    return backup_path


def cmd_analyze(args):
    serato_dir = args.serato_dir
    db_path = os.path.join(serato_dir, "database V2")

    if not os.path.exists(db_path):
        print(f"Error: Database not found at {db_path}")
        sys.exit(1)

    data = read_database(db_path)
    paths = extract_paths(data)

    print(f"Total tracks in database: {len(paths)}\n")

    # Analyze prefixes
    prefixes = analyze_paths(paths)
    print("=== Path Prefixes ===")
    for prefix, count in prefixes.most_common(20):
        print(f"  {count:6d}  {prefix}")

    # Check existence
    exist, missing, examples = check_existence(paths)
    print(f"\n=== File Existence ===")
    print(f"  Exist:   {exist}")
    print(f"  Missing: {missing}")

    if examples:
        print(f"\n=== Missing Examples ===")
        for e in examples:
            print(f"  {e}")

    # Also check crates
    subcrates_dir = os.path.join(serato_dir, "Subcrates")
    if os.path.exists(subcrates_dir):
        crate_files = glob.glob(os.path.join(subcrates_dir, "*.crate"))
        if crate_files:
            print(f"\n=== Crate Files ({len(crate_files)}) ===")
            for cf in crate_files:
                crate_data = read_database(cf)
                crate_paths = extract_paths(crate_data, tag=b"ptrk")
                print(f"  {os.path.basename(cf)}: {len(crate_paths)} tracks")


def cmd_rewrite(args):
    serato_dir = args.serato_dir
    db_path = os.path.join(serato_dir, "database V2")
    old_prefixes = [p.strip() for p in args.old_prefix.split(",")]
    new_prefix = args.new_prefix

    # Sort by length (longest first) to avoid partial matches
    old_prefixes.sort(key=len, reverse=True)

    # Backup first
    backup_path = backup_database(serato_dir)
    print(f"Backup created: {backup_path}")

    # Rewrite database
    total, replaced = rewrite_database(db_path, old_prefixes, new_prefix)
    print(f"\nDatabase: {replaced}/{total} paths replaced")

    # Rewrite crates
    subcrates_dir = os.path.join(serato_dir, "Subcrates")
    if os.path.exists(subcrates_dir):
        crate_results = rewrite_crates(subcrates_dir, old_prefixes, new_prefix)
        for name, count in crate_results.items():
            print(f"Crate {name}: {count} paths replaced")


def cmd_cleanup(args):
    serato_dir = args.serato_dir
    db_path = os.path.join(serato_dir, "database V2")

    # Backup first
    backup_path = backup_database(serato_dir)
    print(f"Backup created: {backup_path}")

    # Cleanup database
    kept, removed = cleanup_database(db_path)
    print(f"\nDatabase: kept {kept}, removed {removed}")

    # Cleanup crates
    subcrates_dir = os.path.join(serato_dir, "Subcrates")
    if os.path.exists(subcrates_dir):
        crate_results = cleanup_crates(subcrates_dir)
        for name, (k, r) in crate_results.items():
            print(f"Crate {name}: kept {k}, removed {r}")


def main():
    parser = argparse.ArgumentParser(description="Serato DJ Library Path Fixer")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # analyze
    p_analyze = subparsers.add_parser("analyze", help="Analyze database paths")
    p_analyze.add_argument("serato_dir", help="Path to _Serato_ directory")

    # rewrite
    p_rewrite = subparsers.add_parser("rewrite", help="Rewrite paths in database")
    p_rewrite.add_argument("serato_dir", help="Path to _Serato_ directory")
    p_rewrite.add_argument(
        "--old-prefix",
        required=True,
        help="Old path prefix(es), comma-separated",
    )
    p_rewrite.add_argument(
        "--new-prefix", required=True, help="New path prefix"
    )

    # cleanup
    p_cleanup = subparsers.add_parser(
        "cleanup", help="Remove entries with missing files"
    )
    p_cleanup.add_argument("serato_dir", help="Path to _Serato_ directory")

    args = parser.parse_args()

    if args.command == "analyze":
        cmd_analyze(args)
    elif args.command == "rewrite":
        cmd_rewrite(args)
    elif args.command == "cleanup":
        cmd_cleanup(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
