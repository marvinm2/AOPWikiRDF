#!/usr/bin/env bash
#
# Throw-away local Virtuoso for the consumer gate (docs/consumer-gate.md).
#
#   scripts/gate_store.sh up NAME TTL_DIR PORT [YYYY-MM-DD]
#   scripts/gate_store.sh down NAME
#
# "up" starts container NAME, listening on 127.0.0.1:PORT only, and loads the five TTLs
# in TTL_DIR with the production loader (deploy/aopwiki-snorql/load.sh). With a date
# everything goes into http://aopwiki.org/graph/<date>, the layout of the multi-version
# endpoint behind the dashboard. "down" removes NAME, and only a container that this
# script started.
set -euo pipefail

IMAGE="${GATE_IMAGE:-openlink/virtuoso-opensource-7:7.2.11}"
LABEL="org.aopwikirdf.consumer-gate"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
FILES=(AOPWikiRDF.ttl AOPWikiRDF-Enriched.ttl AOPWikiRDF-Genes.ttl AOPWikiRDF-Void.ttl ServiceDescription.ttl)

die() { echo "ERROR: $*" >&2; exit 1; }
usage() { sed -n '3,12p' "$0" | sed 's/^# \{0,1\}//'; exit 1; }

up() {
    local name="$1" dir="$2" port="$3" version="${4:-}" loader
    [[ -z "$version" || "$version" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || die "the version must be YYYY-MM-DD"
    for f in "${FILES[@]}"; do [[ -s "$dir/$f" ]] || die "$dir/$f is missing"; done
    ! docker container inspect "$name" >/dev/null 2>&1 || die "container $name already exists"

    # Same result caps and execution limit as the production endpoint; the cost estimate
    # limit is raised so that a heavy query is run instead of refused.
    docker run -d --name "$name" --label "$LABEL=1" -p "127.0.0.1:$port:8890" -e DBA_PASSWORD=dba \
        -e VIRT_Parameters_DirsAllowed="., ../vad, /usr/share/proj, /database/data" \
        -e VIRT_Parameters_NumberOfBuffers=170000 -e VIRT_Parameters_MaxDirtyBuffers=130000 \
        -e VIRT_SPARQL_ResultSetMaxRows=200000 -e VIRT_SPARQL_MaxQueryCostEstimationTime=100000 \
        "$IMAGE" >/dev/null
    for _ in $(seq 90); do
        docker exec "$name" isql -U dba -P dba exec="select 1;" >/dev/null 2>&1 && break
        sleep 2
    done
    docker exec "$name" mkdir -p /database/data
    for f in "${FILES[@]}"; do docker cp -q "$dir/$f" "$name:/database/data/$f"; done
    loader="$(cat "$REPO/deploy/aopwiki-snorql/load.sh")"
    if [[ -n "$version" ]]; then
        loader="$(sed -E "/^load_func/s#'http://aopwiki\.org/[a-z]*'#'http://aopwiki.org/graph/$version'#" <<<"$loader")"
    fi
    docker exec -i "$name" bash -c 'cat > /database/data/load.sh' <<<"$loader"
    docker exec "$name" bash /database/data/load.sh /database/data/load.log dba >/dev/null

    # ld_dir reports a failed file only in load_list, so ask.
    local failed
    failed="$(docker exec "$name" isql -U dba -P dba VERBOSE=OFF BANNER=OFF PROMPT=OFF \
        exec="select count(*) from DB.DBA.load_list where ll_state <> 2 or ll_error is not null;" | tr -dc '0-9')"
    [[ "$failed" == 0 ]] || die "$failed files did not load; see: docker exec $name cat /database/data/load.log"
    echo "$name ready: http://localhost:$port/sparql"
    curl -sf "http://localhost:$port/sparql" -H 'Accept: text/csv' --data-urlencode \
        'query=SELECT ?g (COUNT(*) AS ?triples) WHERE { GRAPH ?g { ?s ?p ?o } FILTER(STRSTARTS(STR(?g), "http://aopwiki.org/")) } GROUP BY ?g'
}

down() {
    [[ "$(docker inspect -f "{{ index .Config.Labels \"$LABEL\" }}" "$1" 2>/dev/null)" == 1 ]] \
        || die "$1 is not a container started by this script"
    docker rm -f -v "$1" >/dev/null && echo "$1 removed"
}

case "${1:-}" in
    up) [[ $# -ge 4 ]] || usage; shift; up "$@" ;;
    down) [[ $# -eq 2 ]] || usage; down "$2" ;;
    *) usage ;;
esac
