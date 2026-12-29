from __future__ import annotations

import ipaddress
import sqlite3
from pathlib import Path

from nihil_history.config import load_config
from nihil_history.services import access_link, access_list, access_set_admin, creds_add, creds_list, hosts_add, hosts_list
from nihil_history.sync_nxc import _build_cred_index, _build_host_index, _clean_domain, _cred_key, _norm, _norm_secret

# GoFenrir keeps one SQLite store per workspace at ~/.gofenrir/<ws>/store.db,
# with tables hosts(ip,name,domain,os), creds(domain,username,secret,is_hash)
# and admins(ip,domain,username) - the cred-is-local-admin-on-host relation.
_DEFAULT_WORKSPACES = Path("~/.gofenrir")


def _store(workspace_name: str, workspaces_path: str | None = None) -> Path:
    root = Path(workspaces_path).expanduser() if workspaces_path else _DEFAULT_WORKSPACES.expanduser()
    return root / workspace_name / "store.db"


def _read_store(db_path: Path) -> tuple[list, list, list]:
    """Return (creds, hosts, admins) rows, or empty lists on any read error."""
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        creds = cur.execute("SELECT domain, username, secret, is_hash FROM creds").fetchall()
        hosts = cur.execute("SELECT ip, name, domain, os FROM hosts").fetchall()
        admins = cur.execute("SELECT ip, domain, username FROM admins").fetchall()
        conn.close()
        return creds, hosts, admins
    except Exception:
        return [], [], []


def import_gofenrir_db(workspaces_path: str | None = None, workspace_name: str | None = None) -> dict[str, int]:
    root = Path(workspaces_path).expanduser() if workspaces_path else _DEFAULT_WORKSPACES.expanduser()
    if not root.exists():
        raise FileNotFoundError(f"GoFenrir workspaces directory not found: {root}")

    config = load_config()
    added_creds = added_hosts = added_links = 0

    candidates = [root / workspace_name] if workspace_name else sorted(root.iterdir())

    cred_index = _build_cred_index(creds_list()) if config.sync_credentials else {}
    host_pairs, host_by_ip = _build_host_index(hosts_list()) if config.sync_hosts else (set(), {})

    for workspace in candidates:
        db_path = workspace / "store.db"
        if not db_path.is_file():
            continue
        source = f"gofenrir:{workspace.name}"
        creds, hosts, admins = _read_store(db_path)

        if config.sync_hosts:
            for ip, name, domain, os_name in hosts:
                hostname = name or None
                if hostname and domain and "." not in hostname:
                    hostname = f"{hostname}.{domain}"
                if ip:
                    try:
                        ipaddress.ip_address(ip.strip())
                    except ValueError:
                        hostname = hostname or ip
                        ip = None
                if not ip and not hostname:
                    continue
                pair = (ip, hostname)
                if pair in host_pairs:
                    continue
                try:
                    host = hosts_add(ip=ip, hostname=hostname, domain=domain, operating_system=os_name, source=source)
                except ValueError:
                    host = hosts_add(ip=ip, hostname=hostname, domain=None, operating_system=os_name, source=source)
                host_pairs.add(pair)
                if host.ip:
                    host_by_ip[host.ip] = host.id
                added_hosts += 1

        # Map identity -> cred id for this workspace so admin rows (which carry
        # no secret) can resolve to the credential we just imported.
        ident_to_cred: dict[tuple, int] = {}
        if config.sync_credentials:
            seen: set[tuple] = set()
            for domain, username, secret, is_hash in creds:
                if not username:
                    continue
                password = secret if not is_hash else None
                hash_ = secret if is_hash else None
                dom = _clean_domain(domain)
                key = _cred_key(username, dom, password, hash_)
                if key in seen:
                    continue
                seen.add(key)
                cred_id = cred_index.get(key)
                if cred_id is None:
                    try:
                        cred = creds_add(username=username, password=password, hash=hash_, secret=None, domain=dom, source=source)
                    except ValueError:
                        cred = creds_add(username=username, password=password, hash=hash_, secret=None, domain=None, source=source)
                    cred_id = cred.id
                    cred_index[_cred_key(cred.username, cred.domain, cred.password, cred.hash)] = cred_id
                    added_creds += 1
                ident_to_cred[(_norm(username), _norm(dom))] = cred_id

        # Access Matrix: GoFenrir records only admin-on-host relations, over SMB.
        if config.sync_credentials and config.sync_hosts:
            existing = {(link.cred_id, link.host_id, link.protocol): link for link in access_list()}
            for ip, domain, username in admins:
                cred_id = ident_to_cred.get((_norm(username), _norm(_clean_domain(domain))))
                host_id = host_by_ip.get(ip)
                if cred_id is None or host_id is None:
                    continue
                key = (cred_id, host_id, "smb")
                if key in existing:
                    access_set_admin(existing[key].id, True)
                    continue
                try:
                    access_link(cred_id=cred_id, host_id=host_id, protocol="smb", status="valid", source=source, admin=True)
                except ValueError:
                    continue
                existing[key] = True
                added_links += 1

    return {"creds": added_creds, "hosts": added_hosts, "links": added_links}


def gofenrir_delete_credential(
    workspace_name: str,
    username: str,
    domain: str | None,
    password: str | None,
    hash_: str | None,
    workspaces_path: str | None = None,
) -> int:
    """Drop the matching credential row(s) from GoFenrir's own store, so a
    deleted cred is not re-imported on the next sync. Matches on username +
    secret; domain only when our side has one (local accounts normalize away)."""
    db_path = _store(workspace_name, workspaces_path)
    if not db_path.is_file():
        return 0
    username_n = _norm(username)
    domain_n = _norm(domain)
    secret = _norm_secret(password) or _norm_secret(hash_)
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        rows = cur.execute("SELECT rowid, domain, username, secret FROM creds").fetchall()
        to_delete = []
        for rowid, rdomain, rusername, rsecret in rows:
            if _norm(rusername) != username_n or _norm_secret(rsecret) != secret:
                continue
            if domain_n is not None and _norm(_clean_domain(rdomain)) != domain_n:
                continue
            to_delete.append(rowid)
        cur.executemany("DELETE FROM creds WHERE rowid = ?", [(r,) for r in to_delete])
        conn.commit()
        conn.close()
        return len(to_delete)
    except Exception:
        return 0


def gofenrir_delete_host(
    workspace_name: str,
    ip: str | None,
    hostname: str | None,
    workspaces_path: str | None = None,
) -> int:
    """Drop the matching host (and its admin relations) from GoFenrir's store."""
    db_path = _store(workspace_name, workspaces_path)
    if not db_path.is_file():
        return 0
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()
        rows = cur.execute("SELECT ip, name FROM hosts").fetchall()
        ips = []
        for rip, rname in rows:
            if ip and rip and rip.strip() == ip.strip():
                ips.append(rip)
            elif not ip and hostname and rname and rname.strip().lower() == hostname.strip().lower():
                ips.append(rip)
        if not ips:
            conn.close()
            return 0
        cur.executemany("DELETE FROM hosts WHERE ip = ?", [(i,) for i in ips])
        cur.executemany("DELETE FROM admins WHERE ip = ?", [(i,) for i in ips])
        conn.commit()
        conn.close()
        return len(ips)
    except Exception:
        return 0
