"""Read-only fixture of exact boot-firewall repair; fake iptables only."""
import os
from pathlib import Path
import re
import subprocess
import unittest

ROOT=Path(__file__).resolve().parents[2]
SCRIPT=ROOT/"ops/url-fetcher/ensure-host-egress-firewall.sh"
VERIFY=SCRIPT.with_name("verify-host-egress-firewall.sh")
UNIT=SCRIPT.parent/"systemd/pdfhub-url-firewall-boot.service"
CHAIN="PDFHUB_T90_URL_EGRESS"
BRIDGE="br-pdfhub-url"
USER_HOOK=f"-A DOCKER-USER -i {BRIDGE} -j {CHAIN}"
INPUT_HOOK=f"-A INPUT -i {BRIDGE} -j DROP"
FORWARD="-P FORWARD DROP\n-A FORWARD -j DOCKER-USER"
PREFIXES=re.search(r"deny_prefixes=\(([^)]+)\)",VERIFY.read_text()).group(1).split()
EXPECTED=[f"-N {CHAIN}"]+[f"-A {CHAIN} -d {p} -j REJECT --reject-with icmp-port-unreachable" for p in PREFIXES]+[
    f"-A {CHAIN} -p tcp -m tcp --dport 443 -j RETURN",
    f"-A {CHAIN} -j REJECT --reject-with icmp-port-unreachable"]

FIXTURE=r'''
source "$1"
iptables() {
    case "$*" in
        "-w -S") printf '%s\n' "$TABLE" ;;
        "-w -S FORWARD") printf '%s\n' "$FORWARD" ;;
        "-w -S DOCKER-USER") printf '%s\n' "$USER_RULES" ;;
        "-w -S INPUT") printf '%s\n' "$INPUT_RULES" ;;
        "-w -S PDFHUB_T90_URL_EGRESS") printf '%s\n' "$CHAIN_RULES" ;;
        "-w -N "*|"-w -A "*|"-w -I "*) printf 'WRITE %s\n' "$*" ;;
        *) printf 'UNEXPECTED COMMAND\n'; return 99 ;;
    esac
}
if inspect_plan; then
    printf 'PLAN %s %s %s\n' "$chain_state" "$user_state" "$input_state"
    restore_missing
else
    printf 'REFUSED\n'
fi
'''


class UrlFirewallBootTests(unittest.TestCase):
    def fixture(self,chain=True,user=USER_HOOK,input=INPUT_HOOK,forward=FORWARD,chain_rules=None,foreign=""):
        rules=EXPECTED if chain_rules is None else chain_rules
        u="-N DOCKER-USER"+("\n"+user if user else "")
        i="-P INPUT ACCEPT"+("\n"+input if input else "")
        # A normal Docker-generated interface rule outside the three protected
        # chains is not altered or mistaken for an unknown guard reference.
        table="\n".join(x for x in (forward,u,i,"-A DOCKER-FORWARD -i br-pdfhub-url -j ACCEPT",
                                      "\n".join(rules) if chain else "",foreign) if x)
        result=subprocess.run(["bash","-c",FIXTURE,"fixture",str(SCRIPT)],capture_output=True,text=True,
            env={**os.environ,"TABLE":table,"FORWARD":forward,"USER_RULES":u,"INPUT_RULES":i,
                 "CHAIN_RULES":"\n".join(rules)},check=True)
        self.assertEqual(result.stderr,"")
        return result.stdout.splitlines()
    def test_healthy_existing_no_mutation(self):
        self.assertEqual(self.fixture(),["PLAN present present present"])
    def test_docker_restart_missing_jump_only(self):
        self.assertEqual(self.fixture(user=""),["PLAN present missing present",
            f"WRITE -w -I DOCKER-USER 1 -i {BRIDGE} -j {CHAIN}"])
    def test_missing_chain_preserves_existing_input_drop(self):
        rows=self.fixture(chain=False,user="")
        self.assertEqual(rows,["PLAN missing missing present"]+
            ["WRITE -w "+x for x in EXPECTED]+[f"WRITE -w -I DOCKER-USER 1 -i {BRIDGE} -j {CHAIN}"])
    def test_missing_all_restores_exact_restrictive_chain(self):
        self.assertEqual(self.fixture(chain=False,user="",input=""),["PLAN missing missing missing"]+
            ["WRITE -w "+x for x in EXPECTED]+[
            f"WRITE -w -I DOCKER-USER 1 -i {BRIDGE} -j {CHAIN}",f"WRITE -w -I INPUT 1 -i {BRIDGE} -j DROP"])
    def test_conflicting_or_partial_rule_refuses_without_any_write(self):
        for args in (
            {"user":USER_HOOK+"\n"+USER_HOOK},
            {"user":"-A DOCKER-USER -j RETURN\n"+USER_HOOK},
            {"input":f"-A INPUT -i {BRIDGE} -j ACCEPT"},
            {"chain_rules":EXPECTED[:-1]},
            {"chain_rules":EXPECTED[:-1]+[f"-A {CHAIN} -j ACCEPT"]},
            {"foreign":f"-A FOREIGN -j {CHAIN}"},
            {"forward":"-P FORWARD DROP\n-A FORWARD -j ACCEPT\n-A FORWARD -j DOCKER-USER"},
            {"chain":False,"user":USER_HOOK},
        ):
            with self.subTest(args=args):
                self.assertEqual(self.fixture(**args),["REFUSED"])
    def test_unit_follows_docker_restart_and_independent_guard(self):
        source=UNIT.read_text()
        for item in ("Requires=docker.service","After=docker.service","PartOf=docker.service",
                     "Before=pdfhub-url-firewall-guard.service","WantedBy=multi-user.target docker.service","RemainAfterExit=true"):
            self.assertIn(item,source)
        self.assertNotIn("ExecStop=",source)
