---
name: serato-library-fixer
description: >
  Fix broken file paths in Serato DJ Pro's library database when music files have been moved
  to a new location (e.g., from Dropbox to Google Drive, local to external drive, etc.).
  Use this skill whenever the user mentions Serato DJ tracks not found, missing files in Serato,
  broken Serato library paths, music files moved and Serato can't find them, or wants to
  relocate/remap Serato library paths. Also trigger for Japanese equivalents like
  "Seratoのファイルが見つからない", "Seratoのパスを修正", "音楽ファイルを移動した".
---

# Serato DJ Library Path Fixer

Fixes broken file paths in Serato DJ Pro's library when music files have been moved to a new location.

## Important: Serato Must Be Quit

Before making ANY changes, verify Serato DJ Pro is not running:
```bash
pgrep -fl "Serato"
```
If running, ask the user to quit it first. Serato overwrites the database on exit, which would destroy your changes.

## Overview of the Workflow

1. **Analyze** the Serato database to understand current path patterns
2. **Ask** the user where their music files are now
3. **Validate** that files exist at the new location
4. **Backup** the database
5. **Rewrite** paths in both `database V2` and `.crate` files
6. **Optionally remove** orphaned entries (files that don't exist anywhere)

## Serato Database Format

Serato stores its library at `~/Music/_Serato_/`. The binary format uses big-endian encoding throughout.

### Structure

```
database V2:
  vrsn (4 bytes) + length (4 bytes BE) + version data
  otrk (4 bytes) + length (4 bytes BE) + sub-tags...
  otrk (4 bytes) + length (4 bytes BE) + sub-tags...
  ...

Sub-tags inside otrk:
  pfil (4 bytes) + length (4 bytes BE) + UTF-16BE file path
  tsng (4 bytes) + length (4 bytes BE) + UTF-16BE song name
  tart (4 bytes) + length (4 bytes BE) + UTF-16BE artist
  ... (tbpm, tkey, tlen, etc.)
```

Crate files (`.crate` in `Subcrates/`) use the same format but with `ptrk` instead of `pfil`.

### Critical: Path Format

- Paths have **no leading `/`**: `Users/username/Music/...` (not `/Users/username/Music/...`)
- Paths are encoded as **UTF-16 Big Endian**

### Critical: Length Fields

When changing a path, you change the byte length of the `pfil`/`ptrk` data. You **MUST** also update the parent `otrk` entry's length field, because it encompasses all sub-tags. If you only update the `pfil` length but not `otrk`, Serato cannot parse the database and most tracks will disappear.

## Step-by-Step Implementation

### Step 1: Extract and Analyze Paths

Use the bundled script to extract all paths:
```bash
python3 <skill-path>/scripts/serato_fixer.py analyze ~/Music/_Serato_/
```

Or do it inline — parse the database, find all `pfil` entries, and group by path prefix to show the user where their files were stored. Example output:
```
14822  Users/username/Dropbox/Music/iTunes
13905  Users/username/Music/iTunes/iTunes Media
  169  Users/username/.Trash
```

### Step 2: Ask Where Files Are Now

Present the path prefix analysis and ask the user where their music files currently are. Common scenarios:
- Dropbox → Google Drive
- Local iTunes → External drive
- Old Mac path → New Mac path

### Step 3: Validate Remapping

Before changing anything, test how many files would be found at the new location. Check `os.path.exists('/' + new_path)` for each remapped path. Report results:
```
Remappable: 28,415
Found at new location: 26,030 (91.6%)
Not found: 2,385
```

### Step 4: Backup

Always backup before modifying:
```bash
cp "~/Music/_Serato_/database V2" "~/Music/_Serato_/database V2.backup.$(date +%Y%m%d_%H%M%S)"
```

### Step 5: Rewrite Paths

Use the bundled script or implement inline. The key algorithm:

```python
# Parse: vrsn header, then otrk entries
# For each otrk:
#   1. Find pfil sub-tag
#   2. Decode UTF-16BE path
#   3. If path matches old prefix AND file exists at new location:
#      - Encode new path as UTF-16BE
#      - Replace pfil data and update pfil length
#      - Rebuild otrk data
#      - Update otrk length (this is the critical step!)
#   4. Write updated otrk to output
```

The script at `scripts/serato_fixer.py` handles all of this correctly.

### Step 6: Fix Crate Files

Process all `.crate` files in `~/Music/_Serato_/Subcrates/` using the same logic, but look for `ptrk` instead of `pfil`.

### Step 7: Remove Orphaned Entries (Optional)

If the user wants to clean up entries where files no longer exist anywhere:
- Re-parse the database after path rewriting
- For each `otrk`, check if `'/' + pfil_path` exists
- Only keep entries where the file exists
- Update `otrk` lengths accordingly

Always confirm with the user before removing entries, and report how many will be removed.

## Using the Bundled Script

The script at `scripts/serato_fixer.py` supports these commands:

```bash
# Analyze paths in the database
python3 scripts/serato_fixer.py analyze <serato_dir>

# Rewrite paths (with backup)
python3 scripts/serato_fixer.py rewrite <serato_dir> --old-prefix "Users/x/Dropbox/Music/iTunes" --new-prefix "Users/x/Library/CloudStorage/GoogleDrive-.../Music/iTunes"

# Remove orphaned entries
python3 scripts/serato_fixer.py cleanup <serato_dir>
```

## Common Google Drive Path

On macOS, Google Drive files are at:
```
/Users/<username>/Library/CloudStorage/GoogleDrive-<email>/マイドライブ/...
```
This is a very long path but Serato handles it fine as long as `otrk` lengths are correct.
