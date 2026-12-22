import sqlite3

from nihil_history.sync_nxc import _extract_hosts, _pick_hosts


def _smb_db(tmp_path, rows):
    db = tmp_path / "smb.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE hosts (id INTEGER PRIMARY KEY, ip TEXT, hostname TEXT, domain TEXT, os TEXT)")
    conn.executemany("INSERT INTO hosts (ip, hostname, domain, os) VALUES (?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()
    return db


def test_machine_name_as_domain_is_not_a_domain(tmp_path):
    db = _smb_db(tmp_path, [("10.1.10.22", "CASTELBLACK", "CASTELBLACK", "Windows Server 2019")])
    [host] = _extract_hosts(db, "SELECT ip, hostname, domain, os FROM hosts", "nxc:test")
    assert host["hostname"] == "CASTELBLACK"
    assert host["domain"] is None


def test_real_domain_still_builds_fqdn(tmp_path):
    db = _smb_db(tmp_path, [("10.1.10.22", "CASTELBLACK", "north.sevenkingdoms.local", None)])
    [host] = _extract_hosts(db, "SELECT ip, hostname, domain, os FROM hosts", "nxc:test")
    assert host["hostname"] == "CASTELBLACK.north.sevenkingdoms.local"


def test_one_host_per_ip_keeps_the_domain_spelling():
    rows = [
        {"ip": "10.1.10.22", "hostname": "CASTELBLACK", "domain": None, "os": "Windows"},
        {"ip": "10.1.10.22", "hostname": "CASTELBLACK.north.sevenkingdoms.local", "domain": "north.sevenkingdoms.local", "os": None},
        {"ip": "10.1.10.11", "hostname": "WINTERFELL.north.sevenkingdoms.local", "domain": "north.sevenkingdoms.local", "os": None},
    ]
    picked = _pick_hosts(rows, set(), set())
    assert [(h["ip"], h["hostname"]) for h in picked] == [
        ("10.1.10.22", "CASTELBLACK.north.sevenkingdoms.local"),
        ("10.1.10.11", "WINTERFELL.north.sevenkingdoms.local"),
    ]


def test_ipless_row_for_known_machine_is_dropped():
    rows = [{"ip": None, "hostname": "WINTERFELL.north.sevenkingdoms.local", "domain": "north.sevenkingdoms.local", "os": None}]
    assert _pick_hosts(rows, {"10.1.10.11"}, {"winterfell.north.sevenkingdoms.local"}) == []
    assert _pick_hosts(rows, {"10.1.10.11"}, {"winterfell"}) == []


def test_known_ip_is_not_added_again():
    rows = [{"ip": "10.1.10.10", "hostname": "KINGSLANDING.KINGSLANDING", "domain": None, "os": None}]
    assert _pick_hosts(rows, {"10.1.10.10"}, set()) == []
