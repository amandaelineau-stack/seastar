import os
import tempfile

import project


def test_create_and_scan():
    assert project.project_name(" 225", "CE26008", "AR7E") == "ifcb_sn225_ce26008_ar7e"
    assert project.extractor_name("v1.3.1 (commit 1d0687e)") == "whoi_v4_release131"
    assert project.extractor_name(None) == "whoi_v4"
    with tempfile.TemporaryDirectory() as tmp:
        root = project.create_project(tmp, "ifcb_sn225_ce26008_ar7e")
        day = os.path.join(root, "raw", "D20260802")
        os.makedirs(day)
        for ext in (".hdr", ".adc", ".roi"):
            open(os.path.join(day, "D20260802T010203_IFCB225" + ext), "w").close()
        open(os.path.join(day, "D20260802T020000_IFCB225.hdr"), "w").close()  # incomplete bin
        assert project.bins_without_features(root) == ["D20260802T010203_IFCB225"]  # the incomplete bin is left out
        feat = project.feature_file(os.path.join(root, project.FEATURES_DIR), "D20260802T010203_IFCB225")
        os.makedirs(os.path.dirname(feat))
        open(feat, "w").close()
        assert project.bins_without_features(root) == []
        b = "D20260802T010203_IFCB225"
        assert project.feature_file_problem(root, b) == "feature file without a roi_number column"  # empty file
        with open(feat, "w") as f:
            f.write("roi_number,Area\n")
        assert project.feature_file_problem(root, b) == "feature file without any row"
        with open(feat, "w") as f:
            f.write("roi_number,Area\n1,10\n2,12\n")
        assert project.feature_file_problem(root, b) is None
        assert project.feature_file_problem(root, b, {b: {"rois": 3.0}}) == "feature file has 2 rows for 3 images"
        assert project.feature_file_problem(root, b, {b: {"rois": 2.0}}) is None
        assert project.select_bins(root, ["D20260802T010203_IFCB225"]) == (["D20260802T010203_IFCB225"], [])
        assert project.select_bins(root, ["D20260802"]) == (["D20260802T010203_IFCB225"], [])  # a day: its complete bins
        chosen, unknown = project.select_bins(root, ["D20260802T010204_IFCB225", "D20260802T020000_IFCB225"])
        assert chosen == [] and len(unknown) == 2 and "closest: D20260802T010203_IFCB225" in unknown[0], unknown

        with open(os.path.join(day, "D20260802T010203_IFCB225.hdr"), "w") as f:
            f.write("softwareVersion: 1.0\nrunTime: 1260\ninhibitTime: 60\ntriggerCount: 3\nhumidity: 95.5\n"
                    "HumidityAlarmThreshold(%): 90\nSyringeSampleVolume: 5\nroiCount: 2\n")
        with open(os.path.join(day, "D20260802T010203_IFCB225.adc"), "w") as f:  # 2 images, 1 trigger without image
            f.write("\n".join(",".join(["1"] * 13 + [x, y, w, w] + ["0"] * 7) for x, y, w in
                              (("0", "5", "10"), ("1", "1", "0"), ("2", "9", "12"))))
        stats = project.bin_stats(root, ["D20260802T010203_IFCB225"])["D20260802T010203_IFCB225"]
        expected = {"rois": 2, "ml_analyzed": 5.0, "rois_per_ml": 0.4,  # 0.25 mL/min x 20 min
                    "triggers": 3, "images_per_trigger": 0.667, "run_time": 1260, "humidity": 95.5, "humidity_alarm": 90,
                    "stream_y_median": 7, "cut_left": 1, "right_edge": 14, "cut_right": 1, "syringe_ml": 5, "alternative": 0, "roi_count": 2}
        assert {k: stats[k] for k in expected} == expected, stats
        assert os.path.isfile(os.path.join(root, "log", project.STATS_CSV))
        assert project.load_stats(root)["D20260802T010203_IFCB225"] == stats  # saved and read back
        assert [r["x"] for r in project.roi_positions(root, "D20260802T010203_IFCB225")] == [0, 2]
        old = {k: v for k, v in stats.items() if k != "syringe_ml"}  # counted before syringe_ml: only the .hdr is read
        project.save_stats(root, {"D20260802T010203_IFCB225": old})
        assert project.bin_stats(root, ["D20260802T010203_IFCB225"])["D20260802T010203_IFCB225"] == stats
        with open(os.path.join(day, "D20260802T010203_IFCB225.hdr"), "a") as f:  # alternative settings: their volume
            f.write("sampleType: Alternative\naltSyringeSampleVolume: 2.5\n")
        project.save_stats(root, {"D20260802T010203_IFCB225": {k: v for k, v in stats.items() if k != "alternative"}})
        again = project.bin_stats(root, ["D20260802T010203_IFCB225"])["D20260802T010203_IFCB225"]
        assert (again["syringe_ml"], again["alternative"]) == (2.5, 1), again  # an older row is read again

        from datetime import datetime
        t = lambda b: datetime.strptime(b.split("_")[0], "D%Y%m%dT%H%M%S")
        cruise = {f"D20260802T{h:02d}0000_IFCB225": {"rois": 3000, "ml_analyzed": 4.5, "rois_per_ml": 666}
                  for h in range(0, 8)}
        cruise["D20260802T030000_IFCB225"] = {"rois": 12, "ml_analyzed": 1.0, "rois_per_ml": 12}  # few: not a check
        cruise["D20260802T230000_IFCB225"] = {"rois": 3000, "ml_analyzed": 4.5, "rois_per_ml": 666}  # after 16 h
        checks = {(p["check"], p["bin"]) for p in project.check_bins(cruise, t)}
        assert checks == {("Gap in the sampling", "D20260802T230000_IFCB225")}, checks
        gap_rows = {r["bin"]: r for r in project.qc_rows(cruise, project.check_bins(cruise, t))}
        assert gap_rows["D20260802T230000_IFCB225"]["sample_qc_gap_before_h"] > 10  # value only: the bin stays good
        assert gap_rows["D20260802T230000_IFCB225"]["acq_qc_flag"] != 4
        assert [p["check"] for p in project.check_bins({"D20260802T010000_IFCB225": {  # one bin is enough
            "rois": 80, "triggers": 100, "images_per_trigger": 0.8, "run_time": 250, "syringe_ml": 2.5}}, t)] == ["Incomplete run",
                                                                                     "Few images per trigger"]

        ok = {"rois": 3000, "ml_analyzed": 4.5, "rois_per_ml": 666, "triggers": 2950, "images_per_trigger": 1.02,
              "run_time": 1200, "humidity": 22, "humidity_alarm": 90, "stream_y_median": 560, "stream_y_spread": 440,
              "cut_left": 6, "right_edge": 1358, "cut_right": 9, "syringe_ml": 5}
        cruise = {f"D20260802T{h:02d}0000_IFCB225": dict(ok, stream_y_median=550 + h) for h in range(0, 8)}
        bad = {"D20260802T010000_IFCB225": {"images_per_trigger": 0.847},  # roiCount / triggerCount under 0.85
               "D20260802T020000_IFCB225": {"humidity": 93},
               "D20260802T030000_IFCB225": {"stream_y_median": 700},
               "D20260802T040000_IFCB225": {"stream_y_spread": 800},
               "D20260802T050000_IFCB225": {"cut_right": 400},
               "D20260802T060000_IFCB225": {"run_time": 590, "ml_analyzed": 2.0},  # 5 mL: under 600 s
               "D20260802T070000_IFCB225": {"images_per_trigger": 0.851, "run_time": 610}}  # 0.851 and 610 s: ok
        for b, change in bad.items():
            cruise[b].update(change)
        found = {(p["bin"], p["check"]) for p in project.check_bins(cruise, t)}
        import csv
        qc_file = project.write_qc(root, cruise, project.check_bins(cruise, t))
        rows = {r["bin"]: r for r in csv.DictReader(open(qc_file, encoding="utf-8"))}
        bad = ["D20260802T010000_IFCB225", "D20260802T060000_IFCB225"]  # images lost, incomplete run
        assert project.bad_bins(root) == bad
        assert project.skip_bad(root, sorted(cruise), False) == ([b for b in sorted(cruise) if b not in bad], bad)
        assert project.skip_bad(root, sorted(cruise), True) == (sorted(cruise), [])
        assert rows["D20260802T060000_IFCB225"]["acq_qc_flag_causes"] == "Incomplete run", rows
        r6 = rows["D20260802T060000_IFCB225"]
        assert r6["acq_qc_run_time_s_flag"] == "4" and r6["acq_qc_flag"] == "4", r6
        assert "acq_volume_analyzed_ml_flag" not in r6 and "acq_qc_cut_images_pct_flag" not in r6
        assert rows["D20260802T010000_IFCB225"]["acq_qc_images_per_trigger_flag"] == "4"
        assert "acq_qc_images_per_trigger" not in rows["D20260802T010000_IFCB225"]  # = acq_roi_count / acq_trigger_count
        for b in ("020000", "030000", "040000", "050000", "070000"):  # humidity, stream, cut images: values only
            assert rows[f"D20260802T{b}_IFCB225"]["acq_qc_flag"] == "1", b
        no_syringe = {"D20260802T010000_IFCB225": {k: v for k, v in ok.items() if k != "syringe_ml"}}
        assert project.qc_rows(no_syringe, [])[0]["acq_qc_run_time_s_flag"] == 9
        assert 6 <= project.count_sample_columns(root) <= project.SAMPLE_COLUMNS_MAX
        assert rows["D20260802T070000_IFCB225"]["acq_qc_flag_causes"] == "ok" and "acq_qc_images" not in rows["D20260802T070000_IFCB225"]
        binds = project.qc_bindcols(root)
        assert "acq_qc_flag_causes:t:acq_qc_flag_causes" in binds and "acq_qc_run_time_s:f:acq_qc_run_time_s" in binds
        assert len(binds) == 8 and "acq_volume_analyzed_ml:f:acq_volume_analyzed_ml" in binds and not any("cut_images" in b for b in binds), binds  # only the checks with a flag
        with open(qc_file, "w", encoding="utf-8") as f:  # a file of before 2026-11-24
            f.write("bin,sample_qc_flag\nD20260802T010000_IFCB225,4\n")  # the name until 2026-11-25
        assert project.bad_bins(root) == ["D20260802T010000_IFCB225"]
        assert any("older format" in w for w in project.warnings(root, "ecotaxa"))
        qc_file = project.write_qc(root, cruise, project.check_bins(cruise, t))
        assert project.bad_bins(root) == ["D20260802T010000_IFCB225", "D20260802T060000_IFCB225"], project.bad_bins(root)
        os.utime(qc_file, (1, 1))  # the same content again: the file is not rewritten
        project.write_qc(root, cruise, project.check_bins(cruise, t))
        assert os.path.getmtime(qc_file) == 1
        assert found == {("D20260802T010000_IFCB225", "Few images per trigger"),
                         ("D20260802T060000_IFCB225", "Incomplete run")}, found

        s = project.scan_project(root)
        assert s["days"]["D20260802"] == {"bins": 2, "complete_bins": 1, "bad_bins": 0, "features": 1, "ecotaxa_zips": 0}, s["days"]
        assert project.day_incomplete(s["days"]["D20260802"])
        ok = {"bins": 3, "complete_bins": 3, "bad_bins": 1, "features": 2, "ecotaxa_zips": 2}
        assert not project.day_incomplete(ok) and not project.day_incomplete({**ok, "features": 3})  # bad bin with or without
        assert project.day_incomplete({**ok, "ecotaxa_zips": 1})  # a good bin without its zip
        assert s["name_info"] == {"serial": "225", "cruise_id": "ce26008", "cruise_name": "ar7e"}
        assert all(s["present"].values())

        try:
            project.create_project(tmp, "ifcb_sn225_ce26008_ar7e")
            assert False, "must refuse to overwrite"
        except FileExistsError:
            pass


def test_warnings():
    import json
    project.latest_whoi_release = lambda: ("v1.4.0", "2027-01-01")  # no network in tests
    project.whoi_version = lambda: "v1.3.1 (commit 1d0687e)"
    with tempfile.TemporaryDirectory() as tmp:
        root = project.create_project(tmp, "ifcb_sn225_ce26008_ar7e")
        assert project.warnings(root, "all")[0].startswith("No IFCB bin")
        day = os.path.join(root, "raw", "D20260802")
        os.makedirs(day)
        for ext in (".hdr", ".adc", ".roi"):
            open(os.path.join(day, "D20260802T010203_IFCB225" + ext), "w").close()
        open(os.path.join(day, "D20260802T020000_IFCB225.roi"), "w").close()
        with open(os.path.join(root, "log", "features_status.json"), "w") as f:
            json.dump({"whoi_version": "v1.3.0", "done": 3, "total": 9, "errors": [], "finished": None}, f)
        w = project.warnings(root, "features")
        assert "D20260802T020000_IFCB225 (no .hdr, .adc)" in w[0], w
        assert any("not the one of the last extraction" in x for x in w) and any("v1.4.0" in x for x in w)
        assert any("did not finish (3 / 9 bins)" in x for x in w)
        w = project.warnings(root, "ecotaxa")
        assert any("1 bin(s) without features" in x for x in w) and any("No metadata file" in x for x in w)
        assert any("No metadata check yet" in x for x in w), w
        with open(os.path.join(root, "log", "bins_check_20261119_100000.txt"), "w") as f:
            f.write("Bins check\nFrom: x\n9 bins, 0 point(s) to check\n")
        assert not any("bins check" in x for x in project.warnings(root, "ecotaxa"))


def test_timeline():
    with tempfile.TemporaryDirectory() as tmp:
        root = project.create_project(tmp, "ifcb_sn225_ce26008_ar7e")
        bins = ["D20260802T010000_IFCB225", "D20260802T020000_IFCB225"]
        os.makedirs(os.path.join(root, "raw", "D20260802"))
        for b in bins:
            for ext in (".hdr", ".adc", ".roi"):
                open(os.path.join(root, "raw", "D20260802", b + ext), "w").close()
            feat = project.feature_file(os.path.join(root, project.FEATURES_DIR), b)
            os.makedirs(os.path.dirname(feat), exist_ok=True)
            open(feat, "w").close()
            os.utime(feat, (1e9, 1e9))
            open(os.path.join(root, "ecotaxa_import_zip_seastar", f"AR7E_{b}.zip"), "w").close()
        assert project.timeline(root)["order"] == []
        with open(os.path.join(root, "metadata", "metadata_ecotaxa.csv"), "w") as f:
            f.write(f"bin,sample_metadata_flag\n{bins[0]},9\n")
        os.utime(os.path.join(root, "metadata", "metadata_ecotaxa.csv"), (2e9, 2e9))
        t = project.timeline(root)  # metadata saved after the zips, and without the second bin
        assert (t["bins"], t["features"], t["zips"], t["metadata_flagged"]) == (2, 2, 2, 2), t
        assert len(t["order"]) == 2 and "older than the metadata" in t["order"][1], t["order"]
        os.utime(feat, (3e9, 3e9))  # second bin re-extracted after its zip
        assert any("older than its feature file: make them again (step 5, chosen bins): " + bins[1] in x
                   for x in project.timeline(root)["order"])


if __name__ == "__main__":
    test_create_and_scan()
    test_warnings()
    test_timeline()
    print("ok")
