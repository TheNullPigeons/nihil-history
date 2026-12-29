from __future__ import annotations

from pathlib import Path
import sys

import typer
from rich.console import Console
from rich.table import Table

from nihil_history import __version__
from nihil_history.config import load_config, save_config
from nihil_history.services import (
    MissingEngagementError,
    ensure_default_engagement,
    access_link,
    access_list,
    access_matrix,
    access_remove,
    creds_add,
    creds_remove,
    creds_set,
    creds_list,
    engagement_init,
    engagement_list,
    engagement_set_workspace,
    engagement_use,
    env_exports,
    install_shell_integration,
    uninstall_shell_integration,
    write_env_file,
    export_report_json,
    export_report_markdown,
    hosts_add,
    hosts_remove,
    hosts_set,
    hosts_list,
    require_engagement,
    targets_add,
    targets_list,
    targets_remove,
    targets_set,
    targets_update,
)
from nihil_history.sync_nmap import import_nmap_xml
from nihil_history.sync_nxc import import_nxc_db
from nihil_history.sync_gofenrir import import_gofenrir_db
from nihil_history.tui import NihilHistoryTUI

app = typer.Typer(no_args_is_help=True, help="nihil-history CLI", context_settings={"help_option_names": ["-h", "--help"]})
engagement_app = typer.Typer(no_args_is_help=True, help="Manage engagements.")
creds_app = typer.Typer(no_args_is_help=True, help="Manage credentials.")
hosts_app = typer.Typer(no_args_is_help=True, help="Manage hosts.")
targets_app = typer.Typer(no_args_is_help=True, help="Manage AD targets.")
access_app = typer.Typer(no_args_is_help=True, help="Manage access links.")
env_app = typer.Typer(no_args_is_help=True, help="Print environment exports.")
sync_app = typer.Typer(no_args_is_help=True, help="Synchronize from external tools.")
export_app = typer.Typer(no_args_is_help=True, help="Export engagement reports.")
config_app = typer.Typer(no_args_is_help=True, help="Manage nihil-history settings.")
console = Console()


def _handle_missing_engagement(exc: MissingEngagementError) -> None:
    console.print(f"[red]{exc}[/red]")
    raise typer.Exit(code=1)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"nihil-history {__version__}", highlight=False)
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-v", callback=_version_callback, is_eager=True, help="Show the version and exit."),
) -> None:
    binary_name = Path(sys.argv[0]).name
    if binary_name == "nxh":
        console.print("[yellow]Deprecated alias:[/yellow] use `nhi` instead of `nxh`.")
    ensure_default_engagement()
    if ctx.invoked_subcommand not in ("sync", "tui"):  # the TUI syncs after its first frame
        try:
            entry = require_engagement()
            import_nxc_db(workspace_name=entry.nxc_workspace or entry.name)
        except Exception:
            pass
        try:
            entry = require_engagement()
            import_gofenrir_db(workspace_name=entry.nxc_workspace or entry.name)
        except Exception:
            pass


app.add_typer(engagement_app, name="engagement")
app.add_typer(creds_app, name="creds")
app.add_typer(hosts_app, name="hosts")
app.add_typer(targets_app, name="targets")
app.add_typer(access_app, name="access")
app.add_typer(env_app, name="env")
app.add_typer(sync_app, name="sync")
app.add_typer(export_app, name="export")
app.add_typer(config_app, name="config")


@config_app.command("sync")
def cmd_config_sync(
    credentials: bool | None = typer.Option(None, "--credentials/--no-credentials", help="Enable or disable credential synchronization."),
    hosts: bool | None = typer.Option(None, "--hosts/--no-hosts", help="Enable or disable host synchronization."),
) -> None:
    config = load_config()
    if credentials is not None:
        config.sync_credentials = credentials
    if hosts is not None:
        config.sync_hosts = hosts
    save_config(config)
    console.print(
        f"[green]Sync settings:[/green] credentials={'on' if config.sync_credentials else 'off'}, "
        f"hosts={'on' if config.sync_hosts else 'off'}"
    )


@engagement_app.command("init")
def cmd_engagement_init(
    name: str,
    nxc_workspace: str = typer.Option(None, "--workspace", "-w", help="NXC workspace name (default: engagement name)"),
) -> None:
    entry = engagement_init(name, nxc_workspace=nxc_workspace)
    console.print(f"[green]Engagement ready:[/green] {entry.name} [dim](nxc-ws: {entry.nxc_workspace})[/dim]")


@engagement_app.command("use")
def cmd_engagement_use(name: str) -> None:
    try:
        entry = engagement_use(name)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    console.print(f"[green]Active engagement:[/green] {entry.name} [dim](nxc-ws: {entry.nxc_workspace or entry.name})[/dim]")


@engagement_app.command("set-workspace")
def cmd_engagement_set_workspace(
    workspace: str,
    name: str = typer.Option(None, "--engagement", "-e", help="Engagement name (default: current)"),
) -> None:
    if name is None:
        try:
            name = require_engagement().name
        except MissingEngagementError as exc:
            _handle_missing_engagement(exc)
    try:
        entry = engagement_set_workspace(name, workspace)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    console.print(f"[green]Engagement[/green] {entry.name} [green]now linked to NXC workspace[/green] {entry.nxc_workspace}")


@engagement_app.command("list")
def cmd_engagement_list() -> None:
    entries = engagement_list()
    table = Table(title="Engagements")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("NXC workspace")
    table.add_column("Created")
    for entry in entries:
        table.add_row(str(entry.id), entry.name, entry.nxc_workspace or "-", entry.created_at.isoformat())
    console.print(table)


@creds_app.command("add")
def cmd_creds_add(
    username: str | None = typer.Option(None, "--username", "-u"),
    password: str | None = typer.Option(None, "--password", "-p"),
    hash: str | None = typer.Option(None, "--hash"),
    secret: str | None = typer.Option(None, "--secret", "-s"),
    domain: str | None = typer.Option(None, "--domain", "-d"),
) -> None:
    try:
        cred = creds_add(
            username=username,
            password=password,
            hash=hash,
            secret=secret,
            domain=domain,
        )
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Credential added:[/green] id={cred.id} user={cred.username or '-'}")


@creds_app.command("list")
def cmd_creds_list() -> None:
    try:
        entries = creds_list()
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    table = Table(title="Credentials")
    table.add_column("ID")
    table.add_column("Username")
    table.add_column("Domain")
    table.add_column("Password")
    table.add_column("Hash")
    table.add_column("Secret")
    table.add_column("Source")
    for cred in entries:
        table.add_row(
            str(cred.id),
            cred.username or "-",
            cred.domain or "-",
            "***" if cred.password else "-",
            "***" if cred.hash else "-",
            "***" if cred.secret else "-",
            cred.source,
        )
    console.print(table)


@creds_app.command("set")
def cmd_creds_set(cred_id: int = typer.Option(..., "--id")) -> None:
    try:
        cred = creds_set(cred_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Selected credential:[/green] id={cred.id} user={cred.username}")


@creds_app.command("rm")
def cmd_creds_rm(cred_id: int = typer.Option(..., "--id")) -> None:
    try:
        creds_remove(cred_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Credential removed:[/green] id={cred_id}")


@hosts_app.command("add")
def cmd_hosts_add(
    ip: str | None = typer.Option(None, "--ip"),
    hostname: str | None = typer.Option(None, "--hostname"),
    domain: str | None = typer.Option(None, "--domain"),
    os_name: str | None = typer.Option(None, "--os"),
    role: str | None = typer.Option(None, "--role", help="Comma-separated roles (e.g. DC,ADCS)."),
    ca_name: str | None = typer.Option(None, "--ca-name", help="AD CS common name, exported as CA_NAME."),
) -> None:
    try:
        host = hosts_add(ip=ip, hostname=hostname, domain=domain, operating_system=os_name, role=role, ca_name=ca_name)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Host added:[/green] id={host.id} ip={host.ip}")


@hosts_app.command("list")
def cmd_hosts_list() -> None:
    try:
        entries = hosts_list()
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    table = Table(title="Hosts")
    table.add_column("ID")
    table.add_column("IP")
    table.add_column("Hostname")
    table.add_column("Domain")
    table.add_column("OS")
    table.add_column("Role")
    table.add_column("CA_NAME")
    for host in entries:
        table.add_row(str(host.id), host.ip or "-", host.hostname or "-", host.domain or "-", host.operating_system or "-", host.role or "-", host.ca_name or "-")
    console.print(table)


@hosts_app.command("set")
def cmd_hosts_set(host_id: int = typer.Option(..., "--id")) -> None:
    try:
        host = hosts_set(host_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Selected host:[/green] id={host.id} ip={host.ip}")


@hosts_app.command("rm")
def cmd_hosts_rm(host_id: int = typer.Option(..., "--id")) -> None:
    try:
        hosts_remove(host_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Host removed:[/green] id={host_id}")


@targets_app.command("add")
def cmd_targets_add(
    name: str = typer.Option(..., "--name", "-n"),
    user: str | None = typer.Option(None, "--user", "-u", help="TARGET_USER"),
    group: str | None = typer.Option(None, "--group", "-g", help="TARGET_GROUP"),
    object_: str | None = typer.Option(None, "--object", "-o", help="TARGET_OBJECT"),
    computer: str | None = typer.Option(None, "--computer", "-c", help="TARGET_COMPUTER"),
    domain: str | None = typer.Option(None, "--domain", "-d", help="TARGET_DOMAIN"),
    principal: str | None = typer.Option(None, "--principal", "-p", help="TARGET_PRINCIPAL"),
) -> None:
    try:
        target = targets_add(name=name, user=user, group=group, object_=object_, computer=computer, domain=domain, principal=principal)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Target added:[/green] id={target.id} name={target.name}")


@targets_app.command("list")
def cmd_targets_list() -> None:
    try:
        entries = targets_list()
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    table = Table(title="Targets")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("TARGET_USER")
    table.add_column("TARGET_GROUP")
    table.add_column("TARGET_OBJECT")
    table.add_column("TARGET_COMPUTER")
    table.add_column("TARGET_DOMAIN")
    table.add_column("TARGET_PRINCIPAL")
    for t in entries:
        table.add_row(str(t.id), t.name, t.user or "-", t.group or "-", t.object or "-", t.computer or "-", t.domain or "-", t.principal or "-")
    console.print(table)


@targets_app.command("set")
def cmd_targets_set(target_id: int = typer.Option(..., "--id")) -> None:
    try:
        target = targets_set(target_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Selected target:[/green] id={target.id} name={target.name}")


@targets_app.command("rm")
def cmd_targets_rm(target_id: int = typer.Option(..., "--id")) -> None:
    try:
        targets_remove(target_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Target removed:[/green] id={target_id}")


@hosts_app.command("import-nmap")
def cmd_hosts_import_nmap(file: str = typer.Option(..., "--file", "-f")) -> None:
    try:
        result = import_nmap_xml(file)
    except FileNotFoundError:
        console.print(f"[red]File not found:[/red] {file}")
        raise typer.Exit(code=1)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except Exception as exc:
        console.print(f"[red]Invalid Nmap XML:[/red] {exc}")
        raise typer.Exit(code=1)
    console.print(f"[green]Nmap import complete:[/green] hosts={result['hosts']}")


@access_app.command("link")
def cmd_access_link(
    cred_id: int = typer.Option(..., "--cred-id"),
    host_id: int = typer.Option(..., "--host-id"),
    protocol: str = typer.Option(..., "--protocol"),
    status: str = typer.Option("unknown", "--status"),
) -> None:
    try:
        link = access_link(cred_id=cred_id, host_id=host_id, protocol=protocol, status=status)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Access linked:[/green] id={link.id} cred={cred_id} host={host_id} {protocol}/{status}")


@access_app.command("list")
def cmd_access_list() -> None:
    try:
        entries = access_list()
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    table = Table(title="Access Links")
    table.add_column("ID")
    table.add_column("Cred")
    table.add_column("Host")
    table.add_column("Protocol")
    table.add_column("Status")
    table.add_column("Source")
    for link in entries:
        table.add_row(str(link.id), str(link.cred_id), str(link.host_id), link.protocol, link.status, link.source)
    console.print(table)


@access_app.command("rm")
def cmd_access_rm(link_id: int = typer.Option(..., "--id")) -> None:
    try:
        access_remove(link_id)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Access link removed:[/green] id={link_id}")


@access_app.command("matrix")
def cmd_access_matrix() -> None:
    try:
        hosts, creds, matrix = access_matrix()
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    table = Table(title="Access Matrix")
    table.add_column("Host \\ Cred")
    for cred in creds:
        table.add_column(f"{cred.id}:{cred.username}", justify="center")
    for host in hosts:
        row = [f"{host.id}:{host.ip}"]
        for cred in creds:
            row.append(matrix.get((host.id, cred.id), "-"))
        table.add_row(*row)
    console.print(table)


@env_app.command("print")
def cmd_env_print(shell: str = typer.Option("bash", "--shell")) -> None:
    export_rows = list(env_exports())
    if shell not in {"bash", "zsh", "fish"}:
        console.print("[red]Unsupported shell. Use bash, zsh, or fish.[/red]")
        raise typer.Exit(code=1)
    for key, value in export_rows:
        escaped = value.replace('"', '\\"')
        if shell == "fish":
            console.print(f'set -gx {key} "{escaped}"')
        else:
            console.print(f'export {key}="{escaped}"')


@env_app.command("export")
def cmd_env_export(
    shell: str = typer.Option("zsh", "--shell"),
) -> None:
    """Write env exports to ~/.nihil-history/env.sh."""
    try:
        path = write_env_file(shell=shell)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
        return
    console.print(f"[green]Written:[/green] {path}")
    console.print(f"[dim]Add to ~/.zshrc:[/dim]  source {path}")


@env_app.command("install-shell")
def cmd_env_install_shell(
    shell: str = typer.Option(None, "--shell", help="Target shell (zsh|bash). Defaults to $SHELL."),
) -> None:
    """Patch ~/.zshrc or ~/.bashrc with auto-source + nhi/nhit/nhitf/nihil-history wrappers."""
    try:
        rc_path = install_shell_integration(shell)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    console.print(f"[green]Shell integration installed in[/green] {rc_path}")
    console.print("[dim]Open a new shell or run:[/dim]  exec $SHELL -l")


@env_app.command("uninstall-shell")
def cmd_env_uninstall_shell(
    shell: str = typer.Option(None, "--shell", help="Target shell (zsh|bash). Defaults to $SHELL."),
) -> None:
    """Remove the nihil-history shell integration block."""
    try:
        rc_path = uninstall_shell_integration(shell)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    if rc_path is None:
        console.print("[yellow]No nihil-history block found.[/yellow]")
        return
    console.print(f"[green]Shell integration removed from[/green] {rc_path}")


@sync_app.command("nxc")
def cmd_sync_nxc(
    workspace_path: str = typer.Option(None, "--workspace-path", help="Path to ~/.nxc/workspaces (default: ~/.nxc/workspaces)"),
    workspace_name: str = typer.Option(None, "--workspace", "-w", help="Single NXC workspace to import (default: engagement-linked)"),
    all_workspaces: bool = typer.Option(False, "--all", help="Import from all NXC workspaces (overrides engagement link)"),
) -> None:
    if workspace_name is None and not all_workspaces:
        try:
            entry = require_engagement()
            workspace_name = entry.nxc_workspace or entry.name
        except MissingEngagementError as exc:
            _handle_missing_engagement(exc)
    try:
        result = import_nxc_db(workspace_path, workspace_name=workspace_name)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    scope = "all workspaces" if all_workspaces else f"workspace '{workspace_name}'"
    console.print(
        f"[green]NXC sync complete[/green] [dim]({scope})[/dim]: creds={result['creds']} hosts={result['hosts']} links={result['links']}"
    )


@sync_app.command("gofenrir")
def cmd_sync_gofenrir(
    workspace_path: str = typer.Option(None, "--workspace-path", help="Path to ~/.gofenrir (default: ~/.gofenrir)"),
    workspace_name: str = typer.Option(None, "--workspace", "-w", help="Single GoFenrir workspace to import (default: engagement-linked)"),
    all_workspaces: bool = typer.Option(False, "--all", help="Import from all GoFenrir workspaces (overrides engagement link)"),
) -> None:
    if workspace_name is None and not all_workspaces:
        try:
            entry = require_engagement()
            workspace_name = entry.nxc_workspace or entry.name
        except MissingEngagementError as exc:
            _handle_missing_engagement(exc)
    try:
        result = import_gofenrir_db(workspace_path, workspace_name=workspace_name)
    except FileNotFoundError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    scope = "all workspaces" if all_workspaces else f"workspace '{workspace_name}'"
    console.print(
        f"[green]GoFenrir sync complete[/green] [dim]({scope})[/dim]: creds={result['creds']} hosts={result['hosts']} links={result['links']}"
    )


@app.command("tui")
def cmd_tui(full: bool = typer.Option(False, "--full", help="Use the full terminal screen.")) -> None:
    NihilHistoryTUI().run(inline=not full)


@export_app.command("json")
def cmd_export_json(
    output: str | None = typer.Option(None, "--output", "-o"),
    include_secrets: bool = typer.Option(False, "--include-secrets"),
) -> None:
    try:
        payload = export_report_json(include_secrets=include_secrets)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    if output:
        Path(output).write_text(payload, encoding="utf-8")
        console.print(f"[green]JSON report written:[/green] {output}")
        return
    console.print(payload)


@export_app.command("markdown")
def cmd_export_markdown(
    output: str | None = typer.Option(None, "--output", "-o"),
    include_secrets: bool = typer.Option(False, "--include-secrets"),
) -> None:
    try:
        payload = export_report_markdown(include_secrets=include_secrets)
    except MissingEngagementError as exc:
        _handle_missing_engagement(exc)
    if output:
        Path(output).write_text(payload, encoding="utf-8")
        console.print(f"[green]Markdown report written:[/green] {output}")
        return
    console.print(payload)
