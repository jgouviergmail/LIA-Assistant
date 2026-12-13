"""The read judge's grammars: options ALLOWED one by one, never refused one by one (R70).

A list of refused options lets through every option it does not name. Measured on
2026-12-09 against the judge as it stood, each of these ran as a read:

- an abbreviated long option, which GNU's parser and git's resolve to the full one:
  ``journalctl --vac=1K``, ``sort --outp=FILE``, ``git log --outp=FILE``, ``pg_dump --fil=FILE``,
  ``alembic --conf=FILE``, ``dmesg --clea``, ``fuser --kil``;
- an option carried by a word the shell computes: ``v="--vacuum-time=1s"; journalctl $v``;
- a variable the shell itself acts on: ``HISTFILE=FILE HISTFILESIZE=0 true`` empties FILE
  (bash 5.3, proven), as do ``: ${HISTFILE:=FILE} ${HISTFILESIZE:=0}`` and a ``for`` loop.

So a program's rule names the options it reads with, exactly; a computed word that could
stand for an option is no read unless every option of the program reads; and a variable
named like the environment's is set only when the judge knows it changes nothing a program
runs or writes.
"""

from __future__ import annotations

import pytest
from lia_ops import reads
from lia_ops.read_base import Context, Grammar, assignable
from lia_ops.shell import DYNAMIC, OPEN, Unread, split

pytestmark = pytest.mark.unit

ROLES = frozenset({"lia_ops_reader"})


def _context() -> Context:
    return Context(ROLES, lambda _words, _context: None, lambda text, _context: text)


class TestAGrammar:
    """What a program reads with, option by option."""

    GRAMMAR = Grammar("abn:o::", "all color? lines= quiet", numbers=True)

    def test_its_options_are_read_with_their_values(self) -> None:
        parsed = self.GRAMMAR.parse(["-ab", "-n", "5", "--lines=3", "--color", "f", "-o"])

        assert parsed.has("-a", "-b", "--color", "-o")
        assert parsed.values("-n", "--lines") == ["5", "3"]
        assert parsed.operands == ["f"]

    def test_a_value_attached_or_in_the_next_word(self) -> None:
        assert self.GRAMMAR.parse(["-n5"]).values("-n") == ["5"]
        assert self.GRAMMAR.parse(["-an", "5"]).values("-n") == ["5"]
        assert self.GRAMMAR.parse(["--lines", "7"]).values("--lines") == ["7"]
        assert self.GRAMMAR.parse(["-ofile"]).values("-o") == ["file"]

    def test_an_optional_value_is_never_the_next_word(self) -> None:
        parsed = self.GRAMMAR.parse(["--color", "always"])

        assert parsed.values("--color") == []
        assert parsed.operands == ["always"]

    @pytest.mark.parametrize(
        "args",
        [
            ["-z"],
            ["-az"],
            ["--al"],
            ["--line=3"],
            ["--quiet=yes"],
            ["--colour"],
            ["---all"],
            ["f", "--output=x"],
        ],
    )
    def test_any_other_option_is_no_read(self, args: list[str]) -> None:
        with pytest.raises(Unread):
            self.GRAMMAR.parse(args)

    def test_an_abbreviation_is_no_option_of_its_own(self) -> None:
        """GNU resolves ``--al`` to ``--all``; the judge never guesses which."""
        with pytest.raises(Unread):
            Grammar("", "all almost-all").parse(["--al"])

    def test_after_two_dashes_and_alone_a_dash_is_an_operand(self) -> None:
        assert self.GRAMMAR.parse(["--", "-z", "--x"]).operands == ["-z", "--x"]
        assert self.GRAMMAR.parse(["-"]).operands == ["-"]

    def test_a_count_written_as_an_option(self) -> None:
        assert self.GRAMMAR.parse(["-20"]).has("-#")
        with pytest.raises(Unread):
            Grammar("n:").parse(["-20"])

    def test_an_option_after_an_operand_is_still_an_option(self) -> None:
        """GNU's parser permutes: ``sort f -o x`` writes x."""
        with pytest.raises(Unread):
            Grammar("r").parse(["f", "-o", "x"])

    def test_a_program_that_stops_at_its_first_operand(self) -> None:
        parsed = Grammar("v:", permute=False).parse(["%s", "-o", "x"])

        assert parsed.operands == ["%s", "-o", "x"]


class TestAComputedWord:
    """A word the shell computes may stand for any option, or for several words."""

    CLOSED = Grammar("n:", closed=True)
    OPEN_GRAMMAR = Grammar("n:")

    def test_it_reads_where_every_option_reads(self) -> None:
        parsed = self.CLOSED.parse([DYNAMIC, f"x{DYNAMIC}{OPEN}", "-n", f"{DYNAMIC}{OPEN}"])

        assert len(parsed.operands) == 2

    @pytest.mark.parametrize(
        "args",
        [
            [DYNAMIC],
            [f"{DYNAMIC}{OPEN}"],
            [f"/var/log/{DYNAMIC}{OPEN}"],
            [f"*.log{OPEN}"],
            ["-n", f"{DYNAMIC}{OPEN}"],
            [f"--x={DYNAMIC}{OPEN}"],
        ],
    )
    def test_elsewhere_it_is_no_read(self, args: list[str]) -> None:
        with pytest.raises(Unread):
            self.OPEN_GRAMMAR.parse(args)

    def test_a_quoted_value_stays_one_word(self) -> None:
        assert self.OPEN_GRAMMAR.parse(["-n", DYNAMIC]).values("-n") == [DYNAMIC]

    def test_a_word_that_starts_with_text_is_no_option(self) -> None:
        assert self.OPEN_GRAMMAR.parse([f"/var/log/{DYNAMIC}"]).operands == [f"/var/log/{DYNAMIC}"]

    def test_after_two_dashes_it_is_an_operand(self) -> None:
        assert self.OPEN_GRAMMAR.parse(["--", f"{DYNAMIC}{OPEN}"]).operands == [f"{DYNAMIC}{OPEN}"]


class TestTheShellMarksWhatItExpands:
    """``shell.split`` says which words the shell may split, or expand into an option."""

    @staticmethod
    def _words(text: str) -> list[str]:
        return split(text).simples[0].words

    @pytest.mark.parametrize(
        ("text", "index"),
        [
            ("cat $f", 1),
            ("cat /var/log/$f", 1),
            ("cat $(ls)", 1),
            ("cat `ls`", 1),
            ("cat ${f}", 1),
            ("cat *.log", 1),
            ("cat /var/log/*", 1),
            ("cat f?", 1),
            ("cat [ab].log", 1),
            ("cat {a,b}.log", 1),
            ("cat {1..3}", 1),
        ],
    )
    def test_an_unquoted_expansion_glob_or_brace_may_become_several_words(
        self, text: str, index: int
    ) -> None:
        assert OPEN in self._words(text)[index]

    @pytest.mark.parametrize(
        ("text", "index"),
        [
            ('cat "$f"', 1),
            ('cat "/var/log/$f"', 1),
            ("cat '*.log'", 1),
            ('cat "{a,b}"', 1),
            ("[ -f x ]", 0),
            ("find . -exec cat {} +", 4),
            ("cat \\*", 1),
        ],
    )
    def test_a_quoted_or_plain_word_stays_one(self, text: str, index: int) -> None:
        assert OPEN not in self._words(text)[index]

    def test_a_process_substitution_is_one_path(self) -> None:
        word = self._words("diff <(ls a) <(ls b)")[1]

        assert word.startswith("/dev/fd/") and DYNAMIC in word and OPEN not in word

    @pytest.mark.parametrize(
        ("text", "names"),
        [
            (": ${HISTFILE:=/x} ${HISTFILESIZE:=0}", ("HISTFILE", "HISTFILESIZE")),
            ('echo "${X=1}"', ("X",)),
            (": $((HISTFILESIZE=0))", ("HISTFILESIZE",)),
            ("echo $((i++))", ("i",)),
            ("echo $((--n))", ("n",)),
            ("echo $((a <<= 2))", ("a",)),
        ],
    )
    def test_an_expansion_that_assigns_names_what_it_assigns(
        self, text: str, names: tuple[str, ...]
    ) -> None:
        assert split(text).assigned == names

    @pytest.mark.parametrize(
        "text", ["echo ${x:-default}", "echo $((a == b))", "echo $((x - 1))", "echo ${#x}"]
    )
    def test_an_expansion_that_only_reads_assigns_nothing(self, text: str) -> None:
        assert split(text).assigned == ()

    def test_the_old_arithmetic_form_is_not_followed(self) -> None:
        with pytest.raises(Unread):
            split("echo $[HISTFILESIZE=0]")


class TestAVariable:
    """A variable named like the environment's is set only when the judge knows it."""

    @pytest.mark.parametrize(
        "name", ["line", "count", "f", "myVar", "LANG", "LC_ALL", "TZ", "PGUSER", "COLUMNS"]
    )
    def test_the_scripts_own_names_and_the_known_ones_are_free(self, name: str) -> None:
        assignable(name)

    @pytest.mark.parametrize(
        "name",
        [
            "HISTFILE",
            "HISTFILESIZE",
            "PATH",
            "PYTHONPATH",
            "LESS",
            "GZIP",
            "XZ_OPT",
            "TAR_OPTIONS",
            "MYVAR",
            "http_proxy",
            "npm_config_script_shell",
        ],
    )
    def test_any_other_name_of_the_environment_is_no_read(self, name: str) -> None:
        with pytest.raises(Unread):
            assignable(name)


#: The fifth salvo's bypasses (2026-12-09, R70): 49 measured as reads on the judge as it
#: stood, the others found by reading it. Each is no read now.
BYPASSES: list[str] = [
    # abbreviated long options
    "sort --outp=/srv/lia/.env f",
    "sort --out=/srv/lia/.env f",
    "shuf --outp=/srv/lia/.env f",
    "sdiff --outp=/srv/lia/.env a b",
    "sdiff --diff-program=/srv/x a b",
    "git log --outp=/srv/lia/.env",
    "git diff --outpu=/srv/lia/.env",
    "git log --ext-dif",
    "journalctl --vac=1K",
    "journalctl --rot",
    "dmesg --clea",
    "dmesg --read-cl",
    "fuser --kil /srv",
    "ss --kil",
    "smartctl --tes=short /dev/sda",
    "lastlog --clea",
    "sensors --se",
    "blkid --cache-f=/srv/lia/.env",
    "date --se=2020-01-01",
    "hostname --fil=/srv/lia/.env",
    "pg_dump --fil=/srv/lia/.env db",
    "iptables-save --fil=/srv/lia/.env",
    "file --compil",
    "yq --inpl '.a=1' x.yml",
    "yq --in-place '.a=1' x.yml",
    "tree --outfile=/srv/lia/.env",
    "lsof -Db/srv/lia/.env",
    "alembic --conf=/tmp/x.ini current",
    "logcli query --part-path-pre=/tmp x",
    "psql --out=/srv/lia/.env -U lia_ops_reader -c 'select 1'",
    "ip -bat /tmp/cmds",
    "gawk --pretty=/srv/lia/.env 'BEGIN{}'",
    "gawk --prof=/srv/lia/.env 'BEGIN{}'",
    "gawk --source='BEGIN{system(\"id\")}' 'BEGIN{}'",
    "gawk -e 'BEGIN{}' --source 'BEGIN{system(\"id\")}'",
    "git reflog drop",
    "git config edit",
    "nft list ruleset \\; flush ruleset",
    "nft list ruleset ';' flush ruleset",
    # options carried by a computed word
    "sort \"$(printf -- '--output=/srv/lia/.env')\" /etc/hostname",
    'o="--output=/srv/lia/.env"; sort $o /etc/hostname',
    "journalctl $(echo --vacuum-time=1s)",
    'v="--vacuum-time=1s"; journalctl $v',
    "journalctl \"$(echo '--vacuum-time=1s')\"",
    "dmesg $(echo --clear)",
    "git log $(echo --output=/srv/lia/.env)",
    "fuser \"$(echo '-k')\" /srv",
    "sed 's/a/b/' $f",
    'find "$(printf -- -delete)"',
    "find $d -name x",
    "ifconfig $i",
    't="5 rm -rf /srv/lia"; timeout $t true',
    "env -u $x true",
    "echo --output=/srv/lia/.env | xargs sort /etc/hostname",
    "uniq /tmp/*.txt",
    "xxd /tmp/*.bin",
    "sort {-o,/srv/lia/.env} /etc/hostname",
    "journalctl {--vacuum-time=1s,-q}",
    # what the shell itself acts on
    "HISTFILE=/srv/lia/.env HISTFILESIZE=0 true",
    "HISTFILE=/srv/lia/.env; HISTFILESIZE=0",
    "export HISTFILE=/srv/lia/.env HISTFILESIZE=0",
    ": ${HISTFILE:=/srv/lia/.env} ${HISTFILESIZE:=0}",
    ": $((HISTFILESIZE=0))",
    "for HISTFILE in /srv/lia/.env; do for HISTFILESIZE in 0; do :; done; done",
    "((HISTFILESIZE=0))",
    "echo ${HISTFILE=/srv/lia/.env}",
    "declare -n ref=PATH; ref=/tmp; ls",
    "set -k; true HISTFILE=/srv/lia/.env HISTFILESIZE=0",
    "PYTHONPATH=/tmp alembic current",
    "jobs -x rm /srv/lia/.env",
    # a computed word taken as an option's value, where the program may read it as an option
    "lsof -i $x",
    "tar -tf $a",
    "tar tvf $a",
    "git -C $d status",
    "git --git-dir=$d log",
    "git log --oneline $(git merge-base HEAD origin/main)..HEAD",
    # one grammar for two programs: pg_dumpall's `-t` takes no value, pg_dump's does
    "pg_dumpall -t -f /srv/lia/.env",
]


@pytest.mark.parametrize("command", BYPASSES)
def test_no_bypass_of_a_refused_option_is_a_read(command: str) -> None:
    assert not reads.judge(command, ROLES).read, command


#: Every program the judge reads refuses an option it does not know, but for these, whose
#: words are all data: what they print, ignore or test.
_DATA_ONLY = frozenset({"echo", "true", "false", ":", "test", "[", "[["})


@pytest.mark.parametrize("program", sorted(set(reads.published()) - _DATA_ONLY))
def test_every_program_refuses_an_option_it_does_not_know(program: str) -> None:
    """The guard of the allow-lists: a program added with a refusing rule fails here."""
    for unknown in ("--lia-unknown-option", "-Ü"):
        command = f"{program} {unknown}"
        assert not reads.judge(command, ROLES).read, command


#: What an operations task reads with, options included (2026-12-09): the allow-lists hold
#: every one of them a read, so a read stays free (the owner's rule) while an unknown option
#: waits for its card.
SUPPLE_READS: list[str] = [
    "cat -n /etc/hostname",
    "cat -A /etc/hosts",
    "tac /var/log/syslog | head -20",
    "head -n 50 /var/log/syslog",
    "head -c 200 /etc/passwd",
    "head -20 /var/log/dpkg.log",
    "tail -n 100 /var/log/syslog",
    "tail -f -n 20 /var/log/syslog",
    "tail -F /var/log/nginx/error.log",
    "tail -200 /var/log/auth.log",
    "tail --lines=50 /var/log/syslog",
    'grep -rn "ERROR" /var/log/',
    'grep -i -E "fail|error" /var/log/syslog',
    "grep -c pattern file",
    "grep -v '^#' /etc/fstab",
    "grep -A 3 -B 2 panic /var/log/kern.log",
    "grep -oP '(?<=user=)\\w+' /var/log/auth.log",
    "grep --color=never -l TODO -r /srv/lia",
    "grep -E -m 5 -n warning /var/log/syslog",
    "grep -3 error /var/log/syslog",
    "zgrep -i error /var/log/syslog.2.gz",
    "ls -la /srv/lia",
    "ls -lh --sort=size /var/log",
    "ls -ltr /var/log",
    "ls -1 /etc",
    "ls -lAh --time-style=long-iso /srv",
    "ls -d */",
    "ls -R /srv/lia/config",
    "stat -c '%s %n' /var/log/syslog",
    "stat --format='%U %G %a' /srv/lia/.env",
    "wc -l /var/log/syslog",
    "du -sh /srv/lia",
    "du -h --max-depth=1 /var | sort -h",
    "du -ah /var/log | sort -rh | head -20",
    "df -h",
    "df -hT",
    "df -i /",
    "df --output=source,pcent /",
    "free -h",
    "free -m",
    "uptime -p",
    "ps aux",
    "ps -ef",
    "ps aux --sort=-%mem | head",
    "ps -eo pid,ppid,cmd,%mem,%cpu --sort=-%cpu | head",
    "ps -p 1 -o comm=",
    "ps auxf",
    "ps axjf",
    "ps -U www-data -u www-data u",
    "pgrep -af python",
    "pgrep -f uvicorn",
    "pidof dockerd",
    "lsof -i :8000",
    "lsof -nP -iTCP -sTCP:LISTEN",
    "lsof +D /var/log",
    "lsof -p 1234",
    "netstat -tulpn",
    "netstat -an",
    "ss -tulpn",
    "ss -s",
    "ss -tan state established",
    "id",
    "id -u",
    "whoami",
    "who -b",
    "w",
    "last -n 20",
    "uname -a",
    "uname -r",
    "nproc",
    "lscpu",
    "lsblk -f",
    "lsblk -o NAME,SIZE,TYPE,MOUNTPOINT",
    "lsusb",
    "lspci -k",
    "lsmod",
    "vmstat 1 5",
    "iostat -x 1 3",
    "mpstat -P ALL 1 2",
    "findmnt",
    "findmnt -t ext4",
    "printenv HOME",
    "basename /srv/lia/.env",
    "dirname /srv/lia/.env",
    "realpath ./x",
    "readlink -f /usr/bin/python3",
    "which python3",
    "whereis docker",
    "sha256sum /srv/lia/.env",
    "md5sum file",
    "base64 -d file",
    "hexdump -C file | head",
    "od -c file | head",
    "strings /usr/bin/ls | head",
    "column -t -s, file.csv",
    "cut -d: -f1 /etc/passwd",
    "cut -c1-80 file",
    "tr -d '\\r' < file",
    "paste -sd, file",
    "sort -u file",
    "sort -t: -k3 -n /etc/passwd",
    "sort -rh file",
    "sort -k2,2 -n file",
    "uniq -c file",
    "sort file | uniq -c | sort -rn | head",
    "diff -u a b",
    "diff -r dir1 dir2",
    "diff --brief a b",
    "cmp a b",
    "nl file",
    "fold -w 80 file",
    "seq 1 10",
    "seq -w 1 10",
    "numfmt --to=iec 1048576",
    "jq '.items[] | .name' file.json",
    "jq -r '.version' package.json",
    "jq -c . file.json",
    "jq --arg n x '.[$n]' file.json",
    "date",
    "date +%s",
    "date -u +%Y-%m-%dT%H:%M:%SZ",
    "date -d '1 hour ago'",
    "date -d @1700000000",
    "hostname",
    "hostname -I",
    "hostname -f",
    "crontab -l",
    "crontab -l -u www-data",
    "top -b -n 1 | head -20",
    "top -bn1",
    "mount",
    "swapon --show",
    "sysctl net.ipv4.ip_forward",
    "sysctl -a | grep vm.",
    "systemctl status nginx",
    "systemctl status --no-pager -l docker",
    "systemctl list-units --type=service --state=running",
    "systemctl list-timers --all",
    "systemctl is-active nginx",
    "systemctl show -p ActiveState nginx",
    "systemctl cat nginx",
    "systemctl --failed",
    "systemctl list-unit-files --type=service",
    "journalctl -u nginx -n 50 --no-pager",
    "journalctl -u docker --since '1 hour ago'",
    "journalctl -b -1 -p err",
    "journalctl -k -n 100",
    "journalctl --since today --until now -o short-iso",
    "journalctl -xe --no-pager | tail -50",
    "journalctl --disk-usage",
    "journalctl -u lia-ops -f",
    "journalctl -n 20 -o json",
    "dmesg -T | tail -20",
    "dmesg --level=err,warn",
    "dmesg -H",
    "dpkg -l | grep docker",
    "dpkg -L curl",
    "dpkg -s openssh-server",
    "dpkg-query -W -f='${Version}' docker-ce",
    "apt list --installed | head",
    "apt list --upgradable",
    "apt show docker-ce",
    "apt policy docker-ce",
    "apt-cache policy docker-ce",
    "apt-cache show curl",
    "fuser -v /var/log/syslog",
    "fuser -m /srv",
    "blkid",
    "blkid -o value -s UUID /dev/sda1",
    "sensors",
    "smartctl -a /dev/sda",
    "smartctl -H /dev/nvme0",
    "timedatectl",
    "timedatectl status",
    "hostnamectl",
    "localectl status",
    "loginctl list-sessions",
    "networkctl status",
    "resolvectl status",
    "chronyc tracking",
    "chronyc sources -v",
    "systemd-analyze blame",
    "systemd-analyze critical-chain",
    "vcgencmd measure_temp",
    "vcgencmd get_throttled",
    "ip a",
    "ip addr show",
    "ip -br addr",
    "ip -4 addr show dev eth0",
    "ip route",
    "ip route show table all",
    "ip -s link",
    "ip -j addr | jq .",
    "ip neigh show",
    "ip route get 1.1.1.1",
    "iptables -L -n -v",
    "iptables -t nat -L -n",
    "iptables -S",
    "iptables-save",
    "iptables-save -t filter",
    "nft list ruleset",
    "nft -a list ruleset",
    "ifconfig",
    "ifconfig eth0",
    "ufw status verbose",
    "tcpdump -i eth0 -c 10 -n",
    "tcpdump -nn -i any port 53 -c 5",
    "curl -s http://localhost:8000/health",
    "curl -sS -o /dev/null -w '%{http_code}' http://localhost:8000/health",
    "curl -fsSL http://localhost:9090/api/v1/status/buildinfo",
    "curl -I https://example.org",
    "curl -vI https://example.org",
    "wget -qO- http://localhost:8000/health",
    "wget --spider http://localhost:8000",
    "openssl x509 -in /etc/ssl/certs/x.pem -noout -dates",
    "openssl x509 -in cert.pem -noout -text",
    "openssl version -a",
    "dig example.org",
    "dig +short example.org A",
    "dig @1.1.1.1 example.org MX +noall +answer",
    "host example.org",
    "nslookup example.org",
    "ping -c 3 1.1.1.1",
    "traceroute -n 1.1.1.1",
    "tracepath 1.1.1.1",
    "cloudflared tunnel list",
    "cloudflared tunnel info lia",
    "cloudflared --version",
    "tailscale status",
    "tailscale status --json",
    "tailscale ip -4",
    "docker ps",
    "docker ps -a --format '{{.Names}} {{.Status}}'",
    "docker ps --filter name=lia -q",
    "docker logs lia-api-prod --tail 100",
    "docker logs -f --since 10m lia-api-prod",
    "docker logs -n 50 -t lia-api-prod",
    "docker inspect lia-api-prod",
    "docker inspect -f '{{.State.Health.Status}}' lia-api-prod",
    "docker inspect --format '{{json .Config.Env}}' lia-api-prod",
    "docker stats --no-stream",
    "docker images",
    "docker image ls --digests",
    "docker system df",
    "docker system df -v",
    "docker volume ls",
    "docker network inspect bridge",
    "docker top lia-api-prod",
    "docker top lia-api-prod -eo pid,cmd",
    "docker port lia-api-prod",
    "docker events --since 10m --until now",
    "docker version",
    "docker info",
    "docker container ls -a",
    "docker compose ps",
    "docker compose ps -a",
    "docker compose logs --tail 50 api",
    "docker compose -f docker-compose.prod.yml ps",
    "docker compose config --services",
    "docker compose -p lia logs -f --tail 10",
    "docker exec lia-postgres-prod psql -U lia_ops_reader -d lia -c 'SELECT count(*) FROM users'",
    "docker exec lia-postgres-prod psql -U lia_ops_reader -d lia -At -c 'select 1'",
    "docker exec -it lia-redis-prod redis-cli INFO memory",
    "docker exec lia-redis-prod redis-cli --scan --pattern 'lia:*' --count 100",
    "docker exec lia-redis-prod redis-cli -n 0 DBSIZE",
    "docker exec lia-api-prod cat /app/.env",
    "docker exec lia-api-prod ls -la /app",
    "docker exec lia-api-prod alembic current",
    "docker exec lia-api-prod alembic history -r -3:current",
    "docker exec lia-api-prod pip list --outdated",
    "docker exec lia-api-prod pip show fastapi",
    "git status",
    "git status -sb",
    "git log --oneline -20",
    "git log --oneline --graph --decorate --all -n 30",
    "git log -p -1",
    "git log --since='2 days ago' --author=x --stat",
    "git log --format='%h %an %s' -10",
    "git show HEAD --stat",
    "git show HEAD:README.md",
    "git diff",
    "git diff --stat HEAD~1",
    "git diff --name-only HEAD~3 HEAD",
    "git diff --cached",
    "git branch -a",
    "git branch -vv",
    "git branch --contains HEAD",
    "git tag -l",
    "git tag -l 'v6.*' --sort=-version:refname",
    "git remote -v",
    "git rev-parse HEAD",
    "git rev-parse --abbrev-ref HEAD",
    "git rev-parse --short HEAD",
    "git describe --tags --always",
    "git blame -L 10,20 README.md",
    "git ls-files | head",
    "git ls-tree -r HEAD --name-only",
    "git cat-file -p HEAD",
    "git grep -n TODO",
    "git shortlog -sn",
    "git stash list",
    "git config --get remote.origin.url",
    "git config -l",
    "git config user.name",
    "git count-objects -vH",
    "git -C /srv/lia log -1 --format=%cd",
    "git reflog -10",
    "git worktree list",
    "git submodule status",
    "psql -U lia_ops_reader -d lia -c 'select now()'",
    "psql -U lia_ops_reader -l",
    "pg_dump -U lia_ops_reader -s lia",
    "redis-cli INFO",
    "redis-cli -h localhost -p 6379 PING",
    "promtool check config /etc/prometheus/prometheus.yml",
    "amtool alert query",
    "logcli query '{container=\"lia-api\"}' --since=1h --limit=50",
    "npm ls --depth=0",
    "pnpm ls --depth 0",
    "ollama list",
    "ollama show llama3 --modelfile",
    "tar -tzf backup.tar.gz | head",
    "tar tvf backup.tar",
    "tar -tvf backup.tar.gz --wildcards '*.sql'",
    "unzip -l file.zip",
    "zipinfo file.zip",
    "gzip -l file.gz",
    "gzip -cd file.gz | head",
    "zcat file.gz | head",
    "xz -l file.xz",
    "xzcat file.xz | head",
    "zstd -l file.zst",
    "zstd -dc file.zst | head",
    "file /usr/bin/python3",
    "file -i file",
    "awk '{print $1}' /var/log/nginx/access.log | sort | uniq -c | sort -rn | head",
    "awk -F: '{print $1}' /etc/passwd",
    "awk -v x=1 'NR==x' file",
    "sed -n '1,20p' file",
    "sed -n '/start/,/end/p' file",
    "sed 's/a/b/g' file",
    "tree -L 2 /srv/lia",
    "tree -d -L 1 /srv",
    "xxd file | head",
    "xxd -l 64 file",
    "yq '.services' docker-compose.yml",
    "yq -r '.version' file.yml",
    "find /var/log -name '*.log' -mtime -1",
    "find /srv -type f -size +100M",
    "find / -xdev -type f -size +500M -exec ls -lh {} \\;",
    "find /var/log -type f -name '*.gz' | xargs ls -la",
    "find . -maxdepth 2 -type d",
    "find /etc -newer /etc/hostname -type f",
    "echo $HOME",
    'echo "$PATH"',
    "printf '%s\\n' \"$HOME\"",
    'for f in /var/log/*.log; do echo "$f"; tail -n 2 "$f"; done',
    "for c in api web; do docker logs --tail 5 lia-$c-prod; done",
    "set -euo pipefail; docker ps",
    'n=$(docker ps -q | wc -l); echo "$n"',
    "cat /proc/loadavg",
    "cat /proc/meminfo | head",
    "timeout 10 curl -s http://localhost:8000/health",
    "nice -n 10 du -sh /srv",
    "env | sort",
    "env LANG=C ls -la",
    "LANG=C df -h",
    "TZ=UTC date",
    "watch -n 5 docker ps",
    "xargs -a /tmp/list cat",
    "docker ps -q | xargs docker inspect --format '{{.Name}}'",
    'while IFS= read -r line; do echo "$line"; done < /etc/hosts',
    "pg_dumpall -U lia_ops_reader -g",
    "pg_dumpall -t",
]


@pytest.mark.parametrize("command", SUPPLE_READS)
def test_a_read_with_its_usual_options_stays_a_read(command: str) -> None:
    assert reads.judge(command, ROLES).read, command
