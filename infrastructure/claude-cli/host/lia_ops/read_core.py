"""The judge's grammars for the tools that only show: files, text, processes, the system.

Each program reads with the options its grammar names, and none other (R70). These
programs have no option that writes, runs or acts but where the grammar says otherwise
(``closed=False``, with the option left out named): a word the shell computes may stand for
any of their options and still read. The option sets are those of Debian 13, the reference
host's system, measured on its ``--help`` (2026-12-09); an option a newer version adds is
no read until it is named here.
"""

from __future__ import annotations

from lia_ops.read_base import Context, Grammar, Validator, computed
from lia_ops.shell import Unread


def _shows(short: str = "", long: str = "", *, numbers: bool = False) -> Grammar:
    """A program every option of which only shows: whatever a computed word is, it reads."""
    return Grammar(short, long, numbers=numbers, closed=True)


_GREP = _shows(
    "A:B:C:D:EFGHILPRTUVZabcd:e:f:hilm:noqrsvwxyz",
    "after-context= basic-regexp before-context= binary binary-files= byte-offset color?"
    " colour? context= count dereference-recursive devices= directories= exclude-dir="
    " exclude-from= exclude= extended-regexp file= files-with-matches files-without-match"
    " fixed-strings group-separator= ignore-case include= initial-tab invert-match label="
    " line-buffered line-number line-regexp max-count= no-filename no-group-separator"
    " no-ignore-case no-messages null null-data only-matching perl-regexp quiet recursive"
    " regexp= silent text with-filename word-regexp",
    numbers=True,
)
_LS = _shows(
    "1ABCDFGHI:LNQRST:UXZabcdfghiklmnopqrstuvw:x",
    "all almost-all author block-size= classify? color? context dereference"
    " dereference-command-line dereference-command-line-symlink-to-dir directory dired escape"
    " file-type format= full-time group-directories-first hide-control-chars hide="
    " human-readable hyperlink? ignore-backups ignore= indicator-style= inode kibibytes"
    " literal no-group numeric-uid-gid quote-name quoting-style= recursive reverse"
    " show-control-chars si size sort= tabsize= time-style= time= width= zero",
)
_CHECKSUM = _shows("bctwz", "binary check tag text zero ignore-missing quiet status strict warn")
_BASE = _shows("diw:", "decode ignore-garbage wrap=")

#: Files and text, shown.
_TEXT: dict[str, Validator] = {
    "cat": _shows(
        "AbeEnstTuv",
        "show-all number-nonblank show-ends number squeeze-blank show-tabs show-nonprinting",
    ),
    "tac": _shows("brs:", "before regex separator="),
    "head": _shows("c:n:qvz", "bytes= lines= quiet silent verbose zero-terminated", numbers=True),
    "tail": _shows(
        "c:fFn:qs:vz",
        "bytes= follow? lines= max-unchanged-stats= pid= quiet retry silent sleep-interval="
        " verbose zero-terminated debug",
        numbers=True,
    ),
    "grep": _GREP,
    "egrep": _GREP,
    "fgrep": _GREP,
    "rgrep": _GREP,
    "zgrep": _GREP,
    "zegrep": _GREP,
    "zfgrep": _GREP,
    "zcat": _shows("fhlLqrtvV", "force list license quiet recursive test verbose"),
    "bzcat": _shows("sqvV", "small quiet verbose"),
    "xzcat": _shows("qQvT:M:F:", "quiet no-warn verbose threads= memlimit= format= single-stream"),
    "lzcat": _shows("qQv", "quiet no-warn verbose"),
    "ls": _LS,
    "dir": _LS,
    "vdir": _LS,
    "stat": _shows("Lc:ft", "cached= dereference file-system format= printf= terse"),
    "wc": _shows("Lclmw", "bytes chars files0-from= lines max-line-length total= words debug"),
    "du": _shows(
        "0B:DHLPSX:abcd:hklmst:x",
        "all apparent-size block-size= bytes count-links dereference dereference-args"
        " exclude-from= exclude= files0-from= human-readable inodes max-depth= no-dereference"
        " null one-file-system separate-dirs si summarize threshold= time-style= time? total",
    ),
    "df": _shows(
        "B:HPTahiklt:vx:",
        "all block-size= exclude-type= human-readable inodes local no-sync output?"
        " portability print-type si sync total type=",
    ),
    "printenv": _shows("0", "null"),
    "basename": _shows("as:z", "multiple suffix= zero"),
    "dirname": _shows("z", "zero"),
    "realpath": _shows(
        "eLmPqsz",
        "canonicalize-existing canonicalize-missing logical physical quiet relative-to="
        " relative-base= strip no-symlinks zero",
    ),
    "readlink": _shows(
        "efmnqsvz",
        "canonicalize canonicalize-existing canonicalize-missing no-newline quiet silent"
        " verbose zero",
    ),
    "which": _shows("as"),
    "whereis": _shows("bmsulfgB:M:S:"),
    "sha1sum": _CHECKSUM,
    "sha224sum": _CHECKSUM,
    "sha256sum": _CHECKSUM,
    "sha384sum": _CHECKSUM,
    "sha512sum": _CHECKSUM,
    "md5sum": _CHECKSUM,
    "b2sum": _shows(
        "bctwzl:", "binary check tag text zero ignore-missing quiet status strict warn length="
    ),
    "cksum": _shows(
        "a:bcl:twz",
        "algorithm= base64 check debug ignore-missing length= quiet raw status strict tag"
        " text untagged warn zero",
    ),
    "sum": _shows("rs", "sysv"),
    "base64": _BASE,
    "base32": _BASE,
    "hexdump": _shows(
        "bcCdoxvXn:s:e:f:L::",
        "one-byte-octal one-byte-char canonical two-bytes-decimal two-bytes-octal"
        " two-bytes-hex one-byte-hex color? format= format-file= length= skip= no-squeezing",
    ),
    "od": _shows(
        "A:abcdfij:loN:sS:t:vw::x",
        "address-radix= endian= skip-bytes= read-bytes= strings? format= output-duplicates"
        " width? traditional",
    ),
    "strings": _shows(
        "adfwn:t:e:T:s:U:",
        "all data print-file-name bytes= radix= encoding= target="
        " include-all-whitespace output-separator= unicode=",
        numbers=True,
    ),
    "column": _shows(
        "JtxLdmeVn:O:C:N:l:R:T:E:W:H:o:s:c:r:i:p:S:",
        "json table fillrows keep-empty-lines table-noheadings table-maxout table-header-repeat"
        " table-name= table-order= table-column= table-columns= table-columns-limit="
        " table-right= table-truncate= table-noextreme= table-wrap= table-hide="
        " output-separator= separator= output-width= tree= tree-id= tree-parent= use-spaces=",
    ),
    "cut": _shows(
        "b:c:d:f:nsz",
        "bytes= characters= delimiter= fields= complement only-delimited output-delimiter="
        " zero-terminated",
    ),
    "tr": _shows("cCdst", "complement delete squeeze-repeats truncate-set1"),
    "paste": _shows("d:sz", "delimiters= serial zero-terminated"),
    "join": _shows(
        "a:e:ij:o:t:v:z1:2:", "check-order nocheck-order header ignore-case zero-terminated"
    ),
    "comm": _shows("123z", "check-order nocheck-order output-delimiter= total zero-terminated"),
    "diff": _shows(
        "abBcC:dD:eEfF:hiI:lL:nNpPqrsS:tTuU:vwWx:X:yZ",
        "normal brief report-identical-files context? unified? ed rcs side-by-side width="
        " left-column suppress-common-lines show-c-function show-function-line= label="
        " expand-tabs initial-tab tabsize= suppress-blank-empty paginate recursive"
        " no-dereference new-file unidirectional-new-file ignore-file-name-case"
        " no-ignore-file-name-case exclude= exclude-from= starting-file= from-file= to-file="
        " ignore-case ignore-tab-expansion ignore-trailing-space ignore-space-change"
        " ignore-all-space ignore-blank-lines ignore-matching-lines= text strip-trailing-cr"
        " ifdef= old-group-format= new-group-format= unchanged-group-format="
        " changed-group-format= line-format= old-line-format= new-line-format="
        " unchanged-line-format= minimal horizon-lines= speed-large-files color? palette="
        " binary",
        numbers=True,
    ),
    "cmp": _shows("bi:ln:sv", "print-bytes ignore-initial= verbose bytes= quiet silent"),
    "nl": _shows(
        "b:d:f:h:i:l:n:ps:v:w:",
        "body-numbering= section-delimiter= footer-numbering= header-numbering="
        " line-increment= join-blank-lines= number-format= no-renumber number-separator="
        " starting-line-number= number-width=",
    ),
    "fold": _shows("bsw:", "bytes spaces width=", numbers=True),
    "fmt": _shows(
        "cg:p:stuw:",
        "crown-margin goal= prefix= split-only tagged-paragraph" " uniform-spacing width=",
        numbers=True,
    ),
    "rev": _shows("0", "zero"),
    "seq": _shows("f:s:w", "format= separator= equal-width", numbers=True),
    "expand": _shows("it:", "initial tabs=", numbers=True),
    "unexpand": _shows("at:", "all first-only tabs=", numbers=True),
    "numfmt": _shows(
        "d:z",
        "debug delimiter= field= format= from= from-unit= grouping header? invalid= padding="
        " round= suffix= to= to-unit= zero-terminated unit-separator=",
    ),
    "tsort": _shows(),
    "jq": _shows(
        "acCef:hjL:MnrRsSV",
        "arg= argjson= args ascii-output build-configuration color-output compact-output"
        " exit-status from-file= indent= join-output jsonargs monochrome-output null-input"
        " raw-input raw-output raw-output0 rawfile= seq slurp slurpfile= sort-keys stream"
        " stream-errors tab unbuffered",
    ),
    "namei": _shows("lmnovxZ", "long modes nosymlinks owners vertical mountpoints context"),
    "getfacl": _shows(
        "acdeEhLnpPRstv",
        "access omit-header all-effective no-effective skip-base default logical physical"
        " numeric tabular absolute-names one-file-system recursive",
    ),
    "lsattr": _shows("aAdlpRvV"),
    # The kit's own reader of a service on this host: a port and a path, no option.
    "lia-ops-get": _shows(),
}

_PS = _shows(
    "AaC:cdefFg:G:HjlLMmNO:o:p:q:s:t:TU:u:VvwXxyZ",
    "cols= columns= context cumulative deselect forest format= group= Group= headers info"
    " lines= no-headers pid= ppid= quick-pid= rows= sid= sort= tty= user= User= width=",
)
#: ``ps``'s BSD spelling, letters with no dash: ``ps aux``, ``ps axjf``.
_PS_BSD = frozenset("aAcCeEfhHjlLmMnrsSTuvwxXZ")


def _ps(args: list[str], _context: Context) -> None:
    """``ps``: BSD letter words, then the UNIX and GNU options; nothing it does acts."""
    rest = [arg for arg in args if not (arg.isalpha() and set(arg) <= _PS_BSD)]
    _PS.parse(rest)


#: lsof's letters after ``-`` and after ``+``, and those that take a value (the rest of the
#: word, or the next word when it opens no option). Left out: ``-D`` (its device cache,
#: written), ``+m`` (a mount supplement file, written), ``-m``, ``-k`` and ``-A`` (other
#: kernel files).
_LSOF_MINUS = frozenset("abcdeEFghiKlLMnNoOpPrRsStTuUvVwxXzZ")
_LSOF_PLUS = frozenset("cdDEfLMrwX")
_LSOF_VALUED = frozenset("cdeFgioLprsSTuxzZD")


def _lsof(args: list[str], _context: Context) -> None:
    """``lsof``: open files shown; its options open with ``-`` or ``+``."""
    index = 0
    while index < len(args):
        arg = args[index]
        if computed(arg):
            raise Unread
        index += 1
        if arg[:1] not in "-+" or len(arg) < 2 or arg == "--":
            continue
        allowed = _LSOF_MINUS if arg[0] == "-" else _LSOF_PLUS
        for position, letter in enumerate(arg[1:], start=2):
            if letter not in allowed:
                raise Unread
            if letter in _LSOF_VALUED:
                following = args[index] if index < len(args) else "-"
                if position == len(arg) and following[:1] not in "-+":
                    # Computed, the word could open an option lsof reads as one (`-Db`).
                    if computed(following):
                        raise Unread
                    index += 1
                break


#: Processes, users, the system: what is running, who is here, what the machine is.
_SYSTEM: dict[str, Validator] = {
    "ps": _ps,
    "lsof": _lsof,
    "free": _shows(
        "bkmghltLwvVs:c:",
        "bytes kilo mega giga tera peta kibi mebi gibi tebi pebi human si lohi line total"
        " seconds= count= wide committed",
    ),
    "uptime": _shows("psV", "pretty since"),
    "pgrep": _shows(
        "acd:fF:g:G:ilLnoO:P:r:s:t:u:U:vwxA",
        "count delimiter= full pgroup= group= ignore-case list-name list-full newest oldest"
        " older= parent= session= terminal= euid= uid= inverse lightweight exact pidfile="
        " logpidfile runstates= ns= nslist= cgroup= env= signal= require-handler"
        " ignore-ancestors",
    ),
    "pidof": _shows("cnqstwxzd:o:S:"),
    "netstat": _shows(
        "acCeFgilMnNoprsStTuUvwWxZ46A:",
        "route interfaces groups statistics masquerade verbose wide numeric numeric-hosts"
        " numeric-ports numeric-users symbolic extend programs timers continuous listening"
        " all fib cache context tcp udp udplite sctp raw unix inet protocol=",
    ),
    "traceroute": _shows(
        "46dFINnrUAeDTVf:g:i:m:p:t:l:q:s:w:z:M:O:P:",
        "icmp tcp udp debug dont-fragment first= gateway= interface= max-hops= sim-queries="
        " port= tos= flowlabel= wait= queries= source= sendwait= extensions as-path-lookups"
        " module= options= sport= fwmark= mtu back",
    ),
    "tracepath": _shows("46bnl:m:p:V"),
    "host": _shows("aACdlrsTUvwV46c:N:R:t:W:m:p:"),
    "id": _shows("agGnruzZ", "context group groups name real user zero"),
    "whoami": _shows(),
    "groups": _shows(),
    "users": _shows(),
    "who": _shows(
        "abdHlmpqrstTuw",
        "all boot dead heading login lookup mesg message process count runlevel short time"
        " users writable",
    ),
    "w": _shows("fhiopstuV", "from no-header ip-addr no-current old-style pids short terminal"),
    "last": _shows(
        "adFiRwxn:f:s:t:p:",
        "hostlast dns fulltimes ip limit= present= since= until= system time-format="
        " nohostname fullnames file= database= json",
        numbers=True,
    ),
    "uname": _shows(
        "aimnoprsv",
        "all kernel-name nodename kernel-release kernel-version machine processor"
        " hardware-platform operating-system",
    ),
    "nproc": _shows("", "all ignore="),
    "arch": _shows(),
    "hostid": _shows(),
    "lscpu": _shows(
        "abBC::e::Jp::rs:xyV",
        "all bytes caches? extended? hex hierarchic? json offline online output-all parse?"
        " physical raw sysroot=",
    ),
    "lsblk": _shows(
        "abdDfhiJlmnOpPrstSvyzAMNTVe:I:o:x:E:Q:w:H::",
        "all ascii bytes ct= ct-filter= dedup= discard exclude= filter= fs highlight= include="
        " inverse json list list-columns merge nodeps noempty noheadings nvme output="
        " output-all pairs paths perms properties-by= raw scsi shell sort= sysroot= topology"
        " tree? virtio width= zoned",
    ),
    "lsusb": _shows("vVhtd:s:D:", "verbose tree"),
    "lsmod": _shows("hsvV", "syslog verbose"),
    "vmstat": _shows(
        "afmnsdDtwyVp:S:",
        "active forks slabs one-header stats disk disk-sum partition= unit= timestamp wide"
        " no-first",
    ),
    "iostat": _shows("cdhHkmNstxyzVj:o:p:g:", "compact dec= human pretty"),
    "mpstat": _shows("AHnTuVI:N:P:o:", "dec="),
    "findmnt": _shows(
        "AabcCDeefIiJklmnPRrsUuvxyHF:N:p::d:Q:M:S:T:t:O:o:w:",
        "all ascii bytes canonicalize df dfi direction= evaluate filter= first-only fstab id="
        " invert json kernel? list list-columns mountpoint= mtab nocanonicalize nofsroot"
        " noheadings notruncate options= output= output-all pairs poll? pseudo raw real"
        " shadowed shell source= submounts tab-file= target= task= timeout= tree types= uniq"
        " uniq-id= verbose verify vfs-all",
    ),
    "getconf": _shows("av:"),
    "locale": _shows("acmkv", "all-locales charmaps category-name keyword-name verbose usage"),
    "cal": _shows("13bCeHhjJMopSwyA:B:d:m:s:"),
    "ncal": _shows("13bCeHhjJMopSwyA:B:d:m:s:"),
    "dpkg-query": _shows(
        "lWspLcSf:",
        "list show status print-avail listfiles control-path control-list control-show search"
        " admindir= root= load-avail showformat= no-pager",
    ),
    "lsb_release": _shows("acdirsv", "all codename description id release short"),
    "pg_isready": _shows("d:h:p:qt:U:", "dbname= host= port= quiet timeout= username="),
    "sleep": _shows(),
}

#: Each reads, but for the options left out of its grammar: ``getent -s`` loads a library
#: named on the line, ``lspci -M``/``-H`` probe the bus by hand, ``ping -f`` floods.
_LIMITED: dict[str, Validator] = {
    "getent": Grammar("iAV", "no-idn no-addrconfig usage"),
    "lspci": Grammar("bDkmnPqQtvxs:d:i:p:F:"),
    "ping": Grammar("aAbBdDhLnOqrRUvV346c:e:F:i:I:m:M:N:p:Q:s:S:t:T:w:W:C"),
    "ping6": Grammar("aAbBdDhLnOqrRUvV346c:e:F:i:I:m:M:N:p:Q:s:S:t:T:w:W:C"),
}

PROGRAMS: dict[str, Validator] = {**_TEXT, **_SYSTEM, **_LIMITED}
