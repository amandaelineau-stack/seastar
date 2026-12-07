"""EcoTaxa import zips of an IFCB project with SeaSTAR, one zip per bin, run in the background by the app.

    python make_ecotaxa.py <project folder> --operator "Full Name" [--qcdby "Full Name"] [--project-name NAME]
                           [--ship SHIP] [--cruise CRUISE] [--blobs] [--workers N] [--bins BIN_OR_DAY ...]
                           [--include-bad] [--tables-only]

Each zip has the images, the WHOI features, the metadata of step 3 (metadata/metadata_ecotaxa.csv) and the
feature extractor version; with --blobs, the blob of each image as a second image (img_rank 1).
Bins that already have their zip are skipped. With --bins, only those bins (or all the bins of a day, e.g.
D20260729) are made, even if they have their zip: the new zip replaces the old one once complete. Zips: ecotaxa_import_zip_seastar/<cruise name>_<bin>.zip (e.g. pap2025new_D20250810T164958_IFCB225.zip).
The bad bins of the raw data check (acq_qc_flag 4 in metadata/qc_bins.csv) are left out, unless --include-bad.
With --tables-only, only the EcoTaxa table of each bin, without images and blobs (much faster), in
ecotaxa_tables_seastar/ecotaxa_<cruise name>_<bin>.tsv: to update the metadata and QC columns of objects already in
EcoTaxa (an import of tables only updates the objects it finds by object_id). The zips are not touched.
Progress is written to log/ecotaxa_status.json (read by the app) and log/ecotaxa_<date>.log.
"""
import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ecotaxa
import metadata
import project

ZIP_DIR = "ecotaxa_import_zip_seastar"
TABLE_DIR = "ecotaxa_tables_seastar"  # --tables-only


def zip_path(root, bin_name, tables_only=False):
    """The zip of a bin, or its table alone (EcoTaxa reads only the tables named ecotaxa*.tsv)."""
    info = project.scan_name(root)
    prefix = info["cruise_name"] + "_" if info else ""  # lower case, as the project folder (was upper case before 2026-11-23)
    if tables_only:
        return os.path.join(root, TABLE_DIR, "ecotaxa_" + prefix + bin_name + ".tsv")
    return os.path.join(root, ZIP_DIR, prefix + bin_name + ".zip")


def plan(root, tables_only=False):
    """(bins to do, bins without features, bins already done)."""
    bins = project.complete_bins(root)
    without = set(project.bins_without_features(root))
    with_features = [b for b in bins if b not in without]
    out_dir = os.path.join(root, TABLE_DIR if tables_only else ZIP_DIR)
    # one listing: a check per bin is slow on Y:. Lower case: the older AR7E_<bin>.zip names count too
    made = {f.lower() for f in os.listdir(out_dir)} if os.path.isdir(out_dir) else set()
    done = [b for b in with_features if os.path.basename(zip_path(root, b, tables_only)).lower() in made]
    return [b for b in with_features if b not in set(done)], sorted(without), done


def one_row_csv(path, folder, name, bin_name, key="bin"):
    """The rows of `path` for this bin only, in a small CSV: SeaSTAR reads a whole metadata table for every image."""
    if not os.path.isfile(path):
        return None
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [r for r in reader if r[key] == bin_name]
        fields = reader.fieldnames
    if not rows:
        return None
    out = os.path.join(folder, name)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows[-1:])  # the last row: a re-extracted bin has its latest version last
    return out


def metadata_csv(root, folder, bin_name):
    """The metadata row of this bin; a bin added to raw/ after step 3 gets one from the saved choices (date, time and
    the values 'If empty', sample_metadata_flag 9), so that it still gets its EcoTaxa table."""
    path = one_row_csv(os.path.join(root, "metadata", metadata.OUTPUT_CSV), folder, "metadata.csv", bin_name)
    choices = metadata.read_choices(os.path.join(root, "metadata"))
    if path or not choices.get("mapping"):
        return path
    columns, out, _ = metadata.build([], choices.get("bin_column", ""), choices["mapping"], [bin_name])
    path = os.path.join(folder, "metadata.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(columns))
        w.writeheader()
        w.writerows(out)
    return path


def make_one(root, bin_name, raw_path, args, bindcols, stats=None):
    features_dir = os.path.join(root, project.FEATURES_DIR)
    problem = project.feature_file_problem(root, bin_name, stats)
    if problem:  # SeaSTAR would make a zip without features and no error
        raise RuntimeError(problem + ": run extract_features.py --bins " + bin_name)
    out = zip_path(root, bin_name, args.tables_only)
    with tempfile.TemporaryDirectory() as tmp:
        new = os.path.join(tmp, os.path.basename(out))  # replaces `out` only once complete: a failed redo keeps the old zip
        inputs = [raw_path + ext for ext in (".hdr", ".adc", ".roi")]
        inputs.append(project.feature_file(features_dir, bin_name))
        for p in (metadata_csv(root, tmp, bin_name),
                  one_row_csv(os.path.join(root, "metadata", project.QC_CSV), tmp, "qc.csv", bin_name),
                  one_row_csv(os.path.join(features_dir, project.VERSIONS_CSV), tmp, "versions.csv", bin_name)):
            if p:
                inputs.append(p)
        cmd = [sys.executable, "-m", "seastartool", "ifcb_to_ecotaxa", "-i", *inputs, "--operator", args.operator]
        for option, value in (("--qcdby", args.qcdby), ("--project", args.project_name), ("--ship", args.ship),
                              ("--cruise", args.cruise)):
            if value:
                cmd += [option, value]
        cmd += ["--bindcol", "feature_extractor_release:t:process_feature_extractor_release", *bindcols, "-o", new]
        if args.tables_only:
            cmd.append("--tableonly")
        run = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        errors = [l for l in run.stdout.splitlines() if l.startswith("[ERR]")]
        if run.returncode != 0 or not os.path.isfile(new):
            last = (run.stderr.strip().splitlines() or run.stdout.strip().splitlines() or ["no message"])[-1]
            raise RuntimeError(f"SeaSTAR failed: {last}")
        # empty for now: the checks of each trigger and of each image are to come
        ecotaxa.add_columns(new, {**project.ACQ_QC_COLUMNS, **project.OBJECT_QC_COLUMNS})
        blobs = ecotaxa.add_blobs(new, root) if args.blobs and not args.tables_only else 0
        shutil.copyfile(new, out + ".part")  # never half a zip under its real name (copy: tmp and out may be on two drives)
        os.replace(out + ".part", out)
    return f"{len(errors)} missing values" + (f", {blobs} blobs" if blobs else "")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project")
    parser.add_argument("--operator", required=True, help="Full name of the person who ran the IFCB")
    parser.add_argument("--qcdby", help="Full name of the person who checked the metadata")
    parser.add_argument("--project-name", help="sample_project, e.g. ce26008_AR7E")
    parser.add_argument("--ship")
    parser.add_argument("--cruise")
    parser.add_argument("--blobs", action="store_true", help="add the blob of each image as a second image (img_rank 1)")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--bins", nargs="+", metavar="BIN_OR_DAY",
                        help="only these bins (names, or days DYYYYMMDD), made again even if they have their zip")
    parser.add_argument("--include-bad", action="store_true",
                        help="also the bad bins of the raw data check (acq_qc_flag 4), left out by default")
    parser.add_argument("--tables-only", action="store_true",
                        help=f"only the EcoTaxa table of each bin, without images, in {TABLE_DIR}/ (to update objects already in EcoTaxa)")
    args = parser.parse_args()
    try:  # an older SeaSTAR makes one EcoTaxa acquisition per trigger, and no acq_ column of the .hdr
        from seastartool.jobs.ifcb_to_ecotaxa.job import HDR_SETTINGS  # noqa: F401
    except ImportError:
        sys.exit("The SeaSTAR installed is too old (one EcoTaxa acquisition per trigger). Update it in ifcb_app with:\n"
                 "  pip install --force-reinstall --no-deps -r requirements.txt")

    root = os.path.abspath(args.project)
    log_dir = os.path.join(root, "log")
    skipped = []
    if args.bins:
        chosen, unknown = project.select_bins(root, args.bins)
        if unknown:
            sys.exit("Not a complete bin or day of raw/: " + "; ".join(unknown))
        # bad bins first: they have no features on purpose, so they are not reported as "no features yet"
        chosen, bad = project.skip_bad(root, chosen, args.include_bad)
        without = set(project.bins_without_features(root))
        todo = [b for b in chosen if b not in without]
        skipped = [b for b in chosen if b in without]
    else:
        todo, _, _ = plan(root, args.tables_only)
        todo, bad = project.skip_bad(root, todo, args.include_bad)
    os.makedirs(os.path.join(root, TABLE_DIR if args.tables_only else ZIP_DIR), exist_ok=True)
    raw = project.raw_bin_paths(root, todo)
    stats = project.load_stats(root)  # image counts, to check the feature files
    columns = metadata.read_choices(os.path.join(root, "metadata")).get("columns", {})
    bindcols = metadata.bindcol_args(columns) if os.path.isfile(os.path.join(root, "metadata", metadata.OUTPUT_CSV)) else []
    bindcols += project.qc_bindcols(root)  # the result of the raw data check, as acq_qc_ columns
    status = {"pid": os.getpid(), "started": datetime.now().isoformat(timespec="seconds"), "workers": args.workers,
              "blobs": args.blobs and not args.tables_only, "tables_only": args.tables_only, "total": len(todo), "done": 0, "errors": [], "finished": None}
    status_path = os.path.join(log_dir, "ecotaxa_status.json")
    log = open(os.path.join(log_dir, f"ecotaxa_{datetime.now():%Y%m%d_%H%M%S}.log"), "a", encoding="utf-8")

    def save():
        project.write_status(status_path, status)

    def say(text):  # the log file and the screen
        log.write(text)
        print(text, end="", flush=True)

    warnings = project.warnings(root, "ecotaxa")  # before save(): it reads the status of the last run
    if skipped:
        warnings.append(f"Left out, no features yet (run extract_features.py --bins first): {', '.join(skipped)}")
    save()
    for w in warnings:
        say(f"WARNING: {w}\n")
    if bad:
        say(f"{len(bad)} bad bin(s) (flag 4) not processed (--include-bad to process them): {', '.join(bad)}\n")
    say(f"SeaSTAR EcoTaxa {'tables only (no images)' if args.tables_only else 'zips'}, {len(todo)} bins, "
        f"{args.workers} at a time, blobs: {args.blobs and not args.tables_only}, "
              f"metadata columns: {len(bindcols)}\n")
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:  # threads: the work is in the SeaSTAR processes
        futures = {pool.submit(make_one, root, b, raw[b], args, bindcols, stats): b for b in todo}
        for fut in as_completed(futures):
            b = futures[fut]
            try:
                say(f"[{status['done'] + 1}/{len(todo)}] {b} ok, {fut.result()}\n")
            except Exception as e:
                status["errors"].append(f"{b}: {e}")
                say(f"[{status['done'] + 1}/{len(todo)}] {b} ERROR {e}\n")
            status["done"] += 1
            log.flush()
            save()
    status["finished"] = datetime.now().isoformat(timespec="seconds")
    save()
    say(f"Finished in {time.time() - t0:.0f} s, {len(status['errors'])} errors\n")
    for e in status["errors"]:
        say(f"  failed: {e}\n")
    log.close()


if __name__ == "__main__":
    main()
