#!/bin/bash
# Creates the SmartCart price server in Oracle Cloud (run inside Oracle Cloud Shell).
# Free (Always Free) machine in the home region, Ubuntu, setup.sh as its startup script,
# a public network that lets in SSH (22) and the price files port (8080).
set -euo pipefail
C=${OCI_TENANCY:?run this in Oracle Cloud Shell}
NAME=smartcart
say(){ echo >&2; echo ">>> $*" >&2; }
q(){ oci "$@" 2>/dev/null; }

AD=$(oci iam availability-domain list -c "$C" --query 'data[0].name' --raw-output)
say "availability domain: $AD"

VCN=$(oci network vcn list -c "$C" --display-name $NAME-vcn --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$VCN" ] || [ "$VCN" = "None" ]; then
  say "creating network"
  VCN=$(oci network vcn create -c "$C" --display-name $NAME-vcn --cidr-block 10.0.0.0/16 --dns-label smartcart --wait-for-state AVAILABLE --query 'data.id' --raw-output)
fi
VCNJ=$(oci network vcn get --vcn-id "$VCN")
RT=$(echo "$VCNJ" | jq -r '.data."default-route-table-id"')
SL=$(echo "$VCNJ" | jq -r '.data."default-security-list-id"')

IGW=$(oci network internet-gateway list -c "$C" --vcn-id "$VCN" --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$IGW" ] || [ "$IGW" = "None" ]; then
  IGW=$(oci network internet-gateway create -c "$C" --vcn-id "$VCN" --is-enabled true --display-name $NAME-igw --wait-for-state AVAILABLE --query 'data.id' --raw-output)
fi
oci network route-table update --rt-id "$RT" --force \
  --route-rules "[{\"destination\":\"0.0.0.0/0\",\"destinationType\":\"CIDR_BLOCK\",\"networkEntityId\":\"$IGW\"}]" >/dev/null
oci network security-list update --security-list-id "$SL" --force \
  --egress-security-rules '[{"destination":"0.0.0.0/0","protocol":"all","isStateless":false}]' \
  --ingress-security-rules '[{"source":"0.0.0.0/0","protocol":"6","isStateless":false,"tcpOptions":{"destinationPortRange":{"min":22,"max":22}}},{"source":"0.0.0.0/0","protocol":"6","isStateless":false,"tcpOptions":{"destinationPortRange":{"min":8080,"max":8080}}}]' >/dev/null
say "network ready (ports 22, 8080 open)"

SUB=$(oci network subnet list -c "$C" --vcn-id "$VCN" --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$SUB" ] || [ "$SUB" = "None" ]; then
  SUB=$(oci network subnet create -c "$C" --vcn-id "$VCN" --cidr-block 10.0.0.0/24 --display-name $NAME-subnet --dns-label pub --route-table-id "$RT" --security-list-ids "[\"$SL\"]" --wait-for-state AVAILABLE --query 'data.id' --raw-output)
fi

[ -f ~/.ssh/smartcart ] || ssh-keygen -t rsa -b 4096 -N '' -f ~/.ssh/smartcart -q
curl -fsSL https://raw.githubusercontent.com/a0527182632-byte/expert-potato/main/server/setup.sh -o /tmp/setup.sh
UD=$(base64 -w0 /tmp/setup.sh)

image(){ # newest full (not Minimal) Ubuntu 24.04, else 22.04, image for a shape
  local all
  all=$(oci compute image list -c "$C" --operating-system "Canonical Ubuntu" --shape "$1" \
        --sort-by TIMECREATED --sort-order DESC --all --query 'data[].[id,"display-name"]' --output json)
  for v in 24.04 22.04; do
    id=$(echo "$all" | jq -r --arg v "$v" '[.[] | select(.[1] | test("Ubuntu-" + $v + "-(aarch64-)?20")) ][0][0] // empty')
    [ -n "$id" ] && { echo "$id"; return; }
  done
}

launch(){ # shape [ocpus mem]
  local shape=$1 img cfg=()
  img=$(image "$shape"); [ -n "$img" ] || return 1
  [ $# -gt 1 ] && cfg=(--shape-config "{\"ocpus\":$2,\"memoryInGBs\":$3}")
  say "trying $shape ${2:-} ${3:-}"
  oci compute instance launch -c "$C" --availability-domain "$AD" --display-name $NAME-server \
    --shape "$shape" "${cfg[@]}" --image-id "$img" --subnet-id "$SUB" --assign-public-ip true \
    --boot-volume-size-in-gbs 50 --ssh-authorized-keys-file ~/.ssh/smartcart.pub \
    --metadata "{\"user_data\":\"$UD\"}" --wait-for-state RUNNING --query 'data.id' --raw-output
}

INST=$(oci compute instance list -c "$C" --display-name $NAME-server --lifecycle-state RUNNING --query 'data[0].id' --raw-output 2>/dev/null || true)
if [ -z "$INST" ] || [ "$INST" = "None" ]; then
  INST=$(launch VM.Standard.A1.Flex 2 12 || launch VM.Standard.E2.1.Micro) || { say "NO FREE CAPACITY right now - try again later"; exit 1; }
fi
IP=$(oci compute instance list-vnics --instance-id "$INST" --query 'data[0]."public-ip"' --raw-output)
SHAPE=$(oci compute instance get --instance-id "$INST" --query 'data.shape' --raw-output)
say "DONE  server: $SHAPE  public IP: $IP"
echo "SMARTCART_IP=$IP"
