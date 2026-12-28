#!/usr/bin/env bash
# Restore only the exact previously reviewed URL-egress rules after Docker boot.
# No new configuration, broad firewall rewrite, rule removal or permissive fallback.
set -Eeuo pipefail
ROOT=/usr/local/libexec/pdfhub
CHAIN=PDFHUB_T90_URL_EGRESS
BRIDGE_IF=br-pdfhub-url
ATTESTATION=/etc/pdfhub/url-egress.attested

# Keep in byte-equivalent rule order with the independent existing verifier.
deny_prefixes=(
  0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8
  169.254.0.0/16 172.16.0.0/12 192.0.0.0/24
  192.0.2.0/24 192.168.0.0/16 198.18.0.0/15
  198.51.100.0/24 203.0.113.0/24 224.0.0.0/4
  240.0.0.0/4
)
expected_chain=("-N $CHAIN")
for prefix in "${deny_prefixes[@]}"; do
  expected_chain+=("-A $CHAIN -d $prefix -j REJECT --reject-with icmp-port-unreachable")
done
expected_chain+=("-A $CHAIN -p tcp -m tcp --dport 443 -j RETURN")
expected_chain+=("-A $CHAIN -j REJECT --reject-with icmp-port-unreachable")

# The already provisioned lease inode is bind-mounted read-only into the
# fetcher. Never replace/create it at boot or follow a changed symlink.
lease_safe() {
  local mode
  [[ -d /etc/pdfhub && ! -L /etc/pdfhub && "$(stat -c '%u' /etc/pdfhub)" == 0 ]] || return 1
  mode="$(stat -c '%a' /etc/pdfhub)" || return 1
  [[ "$mode" =~ ^[0-7]{3,4}$ ]] && (( (8#$mode & 022)==0 )) || return 1
  [[ -f "$ATTESTATION" && ! -L "$ATTESTATION" && "$(stat -c '%u:%a' "$ATTESTATION")" == '0:444' ]]
}
invalidate() {
  lease_safe && printf 'DISABLED\n' > "$ATTESTATION"
}
fail() {
  invalidate || true
  echo 'PDF Hub URL firewall boot restore refused; keep lease disabled and inspect rules.' >&2
  exit 1
}

# Classify an exact hook as present-first or missing. Never remove, reorder,
# duplicate or overwrite conflicting references, even if the wanted rule exists.
hook_state() {
  local rules="$1" expected="$2" line first count=0
  first="$(printf '%s\n' "$rules" | sed -n '2p')"
  while IFS= read -r line; do
    if [[ "$line" == *"$BRIDGE_IF"* || "$line" == *"$CHAIN"* ]]; then
      [[ "$line" == "$expected" ]] || return 1
      ((count+=1))
    fi
  done <<< "$rules"
  if [[ "$count" -eq 0 ]]; then printf 'missing'
  elif [[ "$count" -eq 1 && "$first" == "$expected" ]]; then printf 'present'
  else return 1
  fi
}

# Read the full fixed filter-table observations before planning any write.
# A missing chain is determined from a successful listing, not an arbitrary
# iptables error. Unknown or partially modified chains refuse without repair.
inspect_plan() {
  local table forward user input chain_rules line
  table="$(iptables -w -S)" || return 1
  forward="$(iptables -w -S FORWARD)" || return 1
  user="$(iptables -w -S DOCKER-USER)" || return 1
  input="$(iptables -w -S INPUT)" || return 1
  [[ "$(printf '%s\n' "$forward" | sed -n '2p')" == '-A FORWARD -j DOCKER-USER' ]] || return 1
  user_state="$(hook_state "$user" "-A DOCKER-USER -i $BRIDGE_IF -j $CHAIN")" || return 1
  input_state="$(hook_state "$input" "-A INPUT -i $BRIDGE_IF -j DROP")" || return 1
  # No other chain may reference the fixed bridge/URL guard. Only the exact
  # wanted rule hooks and the fixed guard's own rules are permitted.
  while IFS= read -r line; do
    if [[ "$line" == *"$CHAIN"* ]]; then
      case "$line" in
        "-N $CHAIN"|"-A $CHAIN "*|"-A DOCKER-USER -i $BRIDGE_IF -j $CHAIN"|"-A INPUT -i $BRIDGE_IF -j DROP") ;;
        *) return 1 ;;
      esac
    fi
  done <<< "$table"
  if grep -Fxq -- "-N $CHAIN" <<< "$table"; then
    chain_state=present
    chain_rules="$(iptables -w -S "$CHAIN")" || return 1
    [[ "$chain_rules" == "$(printf '%s\n' "${expected_chain[@]}")" ]] || return 1
  else
    # A jump to a missing chain is inconsistent, not a missing-rule repair.
    [[ "$user_state" == missing ]] || return 1
    chain_state=missing
  fi
}

restore_missing() {
  local line
  local -a args
  if [[ "$chain_state" == missing ]]; then
    for line in "${expected_chain[@]}"; do
      read -r -a args <<< "$line"
      iptables -w "${args[@]}" || return 1
    done
  fi
  if [[ "$user_state" == missing ]]; then
    iptables -w -I DOCKER-USER 1 -i "$BRIDGE_IF" -j "$CHAIN" || return 1
  fi
  if [[ "$input_state" == missing ]]; then
    iptables -w -I INPUT 1 -i "$BRIDGE_IF" -j DROP || return 1
  fi
}

main() {
  [[ "$EUID" -eq 0 ]] || { echo 'URL firewall setup requires root' >&2; exit 1; }
  for executable in iptables stat sed grep; do command -v "$executable" >/dev/null || fail; done
  lease_safe || fail
  inspect_plan || fail
  if [[ "$chain_state" != present || "$user_state" != present || "$input_state" != present ]]; then
    # Fail closed throughout any partial write; the guard timer can only
    # invalidate in this interval. No rollback/removal of restrictive rules.
    invalidate || fail
    restore_missing || fail
    inspect_plan || fail
    [[ "$chain_state" == present && "$user_state" == present && "$input_state" == present ]] || fail
  fi
  # Independently verify exact rule order before issuing the short lease.
  exec bash "$ROOT/verify-host-egress-firewall.sh"
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then main "$@"; fi
