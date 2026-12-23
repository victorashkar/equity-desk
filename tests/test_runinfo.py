from equity_desk import runinfo


def test_record_names_the_command_machine_versions_and_commit():
    r = runinfo.record("python -m equity_desk.bench")
    assert r["command"] == "python -m equity_desk.bench"
    m = r["machine"]
    assert m["cores"] >= 1 and m["arch"] and m["os"]
    assert set(r["versions"]) == {"python", *runinfo.PACKAGES}
    assert r["versions"]["duckdb"] and r["versions"]["scikit-learn"]
    assert isinstance(r["uncommitted_code_or_data"], bool)


def test_describe_is_one_readable_line():
    run = {"command": "python -m equity_desk.bench",
           "machine": {"os": "macOS 26.5", "arch": "arm64", "cpu": "Apple M2", "cores": 8,
                       "memory_gb": 16.0},
           "versions": {"python": "3.11.16"}, "commit": "73e06e3abcde",
           "uncommitted_code_or_data": False}
    assert runinfo.describe(run) == ("`python -m equity_desk.bench` on Apple M2 (8 cores, 16 GB), "
                                     "macOS 26.5, Python 3.11.16, commit 73e06e3abcde")
    run["uncommitted_code_or_data"] = True
    assert runinfo.describe(run).endswith("with uncommitted changes")
