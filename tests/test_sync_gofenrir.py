import sqlite3
from pathlib import Path


def _seed_store(root: Path, workspace: str = "default") -> None:
    ws = root / workspace
    ws.mkdir(parents=True)
    conn = sqlite3.connect(ws / "store.db")
    conn.executescript(
        """
        CREATE TABLE hosts (ip TEXT PRIMARY KEY, name TEXT, domain TEXT, os TEXT, signing TEXT, first_seen TEXT);
        CREATE TABLE creds (domain TEXT, username TEXT, secret TEXT, is_hash INTEGER, first_seen TEXT, PRIMARY KEY (domain, username, secret));
        CREATE TABLE admins (ip TEXT, domain TEXT, username TEXT, PRIMARY KEY (ip, domain, username));
        CREATE TABLE shares (ip TEXT, name TEXT, type TEXT, access TEXT, remark TEXT, PRIMARY KEY (ip, name));
        """
    )
    conn.execute("INSERT INTO hosts VALUES ('10.0.0.1','DC01','corp.local','Windows Server 2022','','')")
    conn.execute("INSERT INTO creds VALUES ('corp.local','admin','Passw0rd',0,'')")
    conn.execute("INSERT INTO creds VALUES ('corp.local','svc','aad3b435b51404eeaad3b435b51404ee:31d6...',1,'')")
    conn.execute("INSERT INTO admins VALUES ('10.0.0.1','corp.local','admin')")
    conn.commit()
    conn.close()


def test_import_gofenrir_db(tmp_path, monkeypatch):
    monkeypatch.setenv("NIHIL_HISTORY_HOME", str(tmp_path / "nihil"))
    gofenrir_root = tmp_path / "gofenrir"
    _seed_store(gofenrir_root)

    from nihil_history.services import ensure_default_engagement, creds_list, hosts_list, access_list
    from nihil_history.sync_gofenrir import import_gofenrir_db, gofenrir_delete_credential

    ensure_default_engagement()
    result = import_gofenrir_db(str(gofenrir_root), workspace_name="default")
    assert result == {"creds": 2, "hosts": 1, "links": 1}

    hashes = {c.username: (c.password, c.hash) for c in creds_list()}
    assert hashes["admin"][0] == "Passw0rd" and hashes["admin"][1] is None
    assert hashes["svc"][0] is None and hashes["svc"][1] is not None  # is_hash=1 -> hash column

    host = hosts_list()[0]
    assert host.ip == "10.0.0.1" and host.hostname == "DC01.corp.local"

    link = access_list()[0]
    assert link.host_id == host.id and link.admin is True and link.protocol == "smb"

    # Re-import is idempotent (dedup), and delete-propagation removes from the store.
    assert import_gofenrir_db(str(gofenrir_root), workspace_name="default") == {"creds": 0, "hosts": 0, "links": 0}
    assert gofenrir_delete_credential("default", "admin", "corp.local", "Passw0rd", None, str(gofenrir_root)) == 1
    with sqlite3.connect(gofenrir_root / "default" / "store.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM creds").fetchone()[0] == 1
