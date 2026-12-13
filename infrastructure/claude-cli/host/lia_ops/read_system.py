"""The judge's rules for the host itself: services, journals, time, disks, kernel, packages.

Each rule names the forms of a program that only read (ADR-408, R60) and the options it
reads with, one by one (R70): ``systemctl status``, never ``restart``; ``sysctl NAME``, never
``NAME=VALUE``; ``smartctl -H``, never a test; ``apt list``, never an install. An option a
grammar leaves out — ``journalctl --vacuum-size``, ``dmesg --clear``, ``ss --kill`` — is no
read, abbreviated or not. The option sets are Debian 13's, measured on its ``--help``.
"""

from __future__ import annotations

from collections.abc import Iterable

from lia_ops.read_base import Context, Grammar, Validator, computed, subcommands
from lia_ops.shell import Unread


def _literal(words: Iterable[str]) -> None:
    """Operands that decide what a call does are written out, never computed."""
    if any(computed(word) for word in words):
        raise Unread


# `date -s` and an operand that is no `+FORMAT` set the clock.
_DATE = Grammar(
    "Rud:f:r:I::",
    "date= debug file= iso-8601? reference= resolution rfc-3339= rfc-email" " universal utc",
)


def _date(args: list[str], _context: Context) -> None:
    found = _DATE.parse(args).operands
    _literal(found)
    if any(not operand.startswith("+") for operand in found):
        raise Unread


# `hostname NAME`, `-F FILE` and `-b` set the name.
_HOSTNAME = Grammar(
    "AadfiIsVy", "alias all-fqdns all-ip-addresses domain fqdn long ip-address short nis yp"
)


def _hostname(args: list[str], _context: Context) -> None:
    if _HOSTNAME.parse(args).operands:
        raise Unread


_CRONTAB = Grammar("lu:")


def _crontab(args: list[str], _context: Context) -> None:
    """``crontab -l`` lists; an operand installs a table, ``-e``/``-r`` edit or remove it."""
    parsed = _CRONTAB.parse(args)
    if parsed.operands or not parsed.has("-l"):
        raise Unread


_TOP = Grammar(
    "1bcEHiOSsVd:e:n:o:p:u:U:w::",
    "batch-mode cmdline-toggle delay= idle-toggle iterations= list-fields pid= sort-override="
    " secure-mode accum-time-toggle threads-show filter-only-euser= filter-any-user="
    " scale-summary-mem= scale-task-mem= single-cpu-toggle width?",
)


def _top(args: list[str], _context: Context) -> None:
    """Only the batch mode: the screen mode waits for a key nobody presses."""
    if not _TOP.parse(args).has("-b", "--batch-mode"):
        raise Unread


def _mount(args: list[str], _context: Context) -> None:
    if any(arg != "-l" for arg in args):
        raise Unread


_SWAPON = Grammar("s", "show? summary noheadings bytes raw")


def _swapon(args: list[str], _context: Context) -> None:
    """Shown, never turned on: ``--show`` or ``-s``, nothing else."""
    parsed = _SWAPON.parse(args)
    if parsed.operands or not parsed.has("--show", "-s", "--summary"):
        raise Unread


_SYSCTL = Grammar("abeNnqAXdr:", "all binary ignore names values quiet deprecated pattern=")


def _sysctl(args: list[str], _context: Context) -> None:
    """A value read, never one written: no ``-w``, no ``-p``, no ``NAME=VALUE``."""
    found = _SYSCTL.parse(args).operands
    _literal(found)
    if any("=" in operand for operand in found):
        raise Unread


_SYSTEMCTL_READS = frozenset(
    (
        "status show cat is-active is-enabled is-failed is-system-running list-units"
        " list-timers list-unit-files list-sockets list-dependencies list-jobs list-machines"
        " list-automounts list-paths get-default show-environment help"
    ).split()
)
_SYSTEMCTL = subcommands(
    _SYSTEMCTL_READS,
    Grammar(
        "alqrt:p:P:n:o:",
        "system user type= state= failed property= all full recursive reverse before after"
        " with-dependencies show-types value quiet no-warn legend= no-pager no-ask-password"
        " global root= image= image-policy= lines= output= plain timestamp=",
    ),
)

_DPKG_ACTIONS = frozenset(
    (
        "-l --list -L --listfiles -s --status -S --search -p --print-avail --get-selections"
        " --print-architecture --print-foreign-architectures -c --contents -I --info -V"
        " --verify --audit -C"
    ).split()
)
_DPKG = Grammar(
    "lLsSpcIVC",
    "list listfiles status search print-avail get-selections print-architecture"
    " print-foreign-architectures contents info verify audit admindir= root= no-pager",
)


def _dpkg(args: list[str], _context: Context) -> None:
    parsed = _DPKG.parse(args)
    if not any(name in _DPKG_ACTIONS for name, _ in parsed.given):
        raise Unread


# lshw's options are words with one dash; `-dump FILE` writes a database, `-X` opens a window.
_LSHW_FLAGS = frozenset(
    "-version -html -xml -json -short -businfo -quiet -sanitize -numeric -notime".split()
)
_LSHW_VALUED = frozenset("-class -C -c -disable -enable".split())


def _lshw(args: list[str], _context: Context) -> None:
    index = 0
    while index < len(args):
        arg = args[index]
        if arg in _LSHW_VALUED and index + 1 < len(args) and not computed(args[index + 1]):
            index += 2
        elif arg in _LSHW_FLAGS:
            index += 1
        else:
            raise Unread


# `blkid -c FILE` keeps its cache there: the null device alone, never a file.
_BLKID = Grammar(
    "c:dko:s:t:lL:U:piH:S:O:u:n:D",
    "cache-file= no-encoding list-filesystems output= match-tag= match-token= list-one label="
    " uuid= probe info hint= size= offset= usages= match-types= no-part-details",
)


def _blkid(args: list[str], _context: Context) -> None:
    if any(found != "/dev/null" for found in _BLKID.parse(args).values("-c", "--cache-file")):
        raise Unread


_VCGENCMD_READS = (
    "measure_temp measure_volts measure_clock get_throttled get_mem get_config version"
    " codec_enabled get_camera bootloader_version bootloader_config read_ring_osc get_lcd_info"
    " mem_reloc_stats pmic_read_adc"
).split()
_SYSTEMD_ANALYZE_READS = (
    "time blame critical-chain verify dot plot security calendar timestamp timespan cat-config"
    " unit-paths condition dump syscall-filter filesystems capability inspect-elf fdstore"
    " image-policy pcrs has-tpm2"
).split()
_CHRONYC_READS = (
    "tracking sources sourcestats activity ntpdata serverstats selectdata authdata clients"
).split()
#: What systemd's small tools read with; `-H` (another machine, over ssh) and `-M` (a
#: container) are left out: no read of this host.
_SYSTEMD_TOOL = Grammar(
    "hlap:n:o:",
    "no-pager no-legend no-ask-password json= all full property= value lines= output= monitor"
    " system user adjust-system-clock",
)
#: apt reads with these; `-o` and `-c` load another configuration (hooks, methods).
_APT = Grammar(
    "aiqhv",
    "all-versions installed upgradable manual-installed names-only full quiet? no-all-versions"
    " important recurse no-recommends no-suggests no-conflicts no-breaks no-replaces"
    " no-enhances no-pre-depends",
)

PROGRAMS: dict[str, Validator] = {
    "date": _date,
    "hostname": _hostname,
    "crontab": _crontab,
    "top": _top,
    "mount": _mount,
    "swapon": _swapon,
    "sysctl": _sysctl,
    "systemctl": _SYSTEMCTL,
    "dpkg": _dpkg,
    "lshw": _lshw,
    "blkid": _blkid,
    # Left out of each: what acts or writes — killing (`fuser -k`), closing sockets
    # (`ss -K`), a dump (`ss -D`), a value set (`sensors -s`), a record cleared
    # (`lastlog -C`), a program run (`pidstat -e`), a file written (`sar -o`).
    "fuser": Grammar(
        "acfiImMsuvwl46n:",
        "all inode interactive ismountpoint mount namespace= silent user verbose writeonly"
        " list-signals ipv4 ipv6",
    ),
    "ss": Grammar(
        "nralBoemipTisbEZzN:46tMSudwxf:HQOA:F:0",
        "numeric resolve all listening bound-inactive options extended memory processes"
        " threads info tipcinfo summary tos cgroup bpf bpf-maps bpf-map-id= events context"
        " contexts net= ipv4 ipv6 packet tcp mptcp sctp udp dccp raw unix tipc vsock xdp"
        " family= no-header no-queues oneline inet-sockopt query= socket= filter=",
    ),
    "sensors": Grammar("c:fAujn", "config-file= fahrenheit no-adapter bus-list allow-no-sensors"),
    "lastlog": Grammar("b:t:u:", "before= time= user="),
    "pidstat": Grammar("dhHIlrRstuUvwC:G:p:T:", "dec= human"),
    # Its optional values are never taken from the next word: `-I -o FILE` would write.
    "sar": Grammar("ABbdeFfHhIpqrSsuvWwyzm:n:P:i:j:", "dec= human pretty iface= fs="),
    "dmesg": Grammar(
        "F:K:f:HJkL::l:PprSs:uwWxdeTth",
        "file= kmsg-file= facility= human json kernel color? level= nopager force-prefix raw"
        " noescape syslog buffer-size= userspace follow follow-new decode show-delta reltime"
        " ctime notime time-format= since= until=",
    ),
    "journalctl": Grammar(
        "hmD:i:S:U:c:b::u:It:T:p:g:ko:n::rxafqeNF:",
        "system user merge directory= file= root= image= image-policy= namespace= since="
        " until= cursor= after-cursor= boot? unit= user-unit= invocation= identifier="
        " exclude-identifier= priority= facility= grep= case-sensitive? dmesg output="
        " output-fields= lines? reverse show-cursor utc catalog no-hostname no-full all follow"
        " no-tail truncate-newline quiet no-pager pager-end interval= verify-key= fields field="
        " list-boots list-invocations list-namespaces disk-usage verify header list-catalog"
        " dump-catalog",
        numbers=True,
    ),
    "smartctl": Grammar(
        "hViaxjHcAg:q:d:T:b:r:n:f:l:v:F:P:B:",
        "usage copyright license info identify? get= all xall scan scan-open json? quietmode="
        " device= tolerance= badsum= report= nocheck= health capabilities attributes format="
        " log= vendorattribute= firmwarebug= presets= drivedb=",
    ),
    "vcgencmd": subcommands(_VCGENCMD_READS, Grammar(), bare=False),
    "systemd-analyze": subcommands(
        _SYSTEMD_ANALYZE_READS,
        Grammar(
            "q",
            "system user global order require from-pattern= to-pattern= fuzz= man? root="
            " image= no-pager json= threshold= security-policy= offline= profile= table"
            " no-legend quiet recursive-errors= iterations= base-time= unit= tldr scale-svg="
            " detailed",
        ),
    ),
    # `-m` runs each operand as a command of its own; `-f` reads another configuration.
    "chronyc": subcommands(_CHRONYC_READS, Grammar("ncd46aeNvh:p:"), bare=False),
    "timedatectl": subcommands(
        ("status", "show", "list-timezones", "timesync-status", "show-timesync"), _SYSTEMD_TOOL
    ),
    "hostnamectl": subcommands(("status",), _SYSTEMD_TOOL),
    "localectl": subcommands(("status", "list-locales", "list-keymaps"), _SYSTEMD_TOOL),
    "loginctl": subcommands(
        (
            "list-sessions",
            "list-users",
            "list-seats",
            "session-status",
            "show-session",
            "user-status",
            "show-user",
            "seat-status",
            "show-seat",
        ),
        _SYSTEMD_TOOL,
    ),
    "networkctl": subcommands(("list", "status", "lldp", "label"), _SYSTEMD_TOOL),
    "resolvectl": subcommands(("status", "query", "statistics"), _SYSTEMD_TOOL),
    "apt": subcommands(
        ("list", "show", "policy", "search", "depends", "rdepends", "changelog", "showsrc"),
        _APT,
        bare=False,
    ),
    "apt-cache": subcommands(
        (
            "show showpkg showsrc stats dump dumpavail unmet search depends rdepends pkgnames"
            " policy madison"
        ).split(),
        _APT,
        bare=False,
    ),
    "snap": subcommands(
        ("list", "info", "version", "connections", "services", "changes", "find"),
        Grammar("", "all abs-time color= unicode= verbose narrow private section="),
        bare=False,
    ),
}
