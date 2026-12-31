#!/usr/bin/env bash
set -euo pipefail
multiple=false
if [[ ${1:-} == --traces || ${1:-} == --skylight ]]; then multiple=true; fi
if [[ $# == 0 || ( $multiple == true && $# == 1 ) || ( $multiple == false && ( $# -gt 2 || ( $# == 2 && $1 == --* && $1 != --blocks && $1 != --density && $1 != --terrain-scout ) ) ) ]]; then
    echo "Usage: tests/compat/check.sh TRACE [COLUMNS] | --traces TRACE... | --skylight FILE.sky... | --effects | --enchantments | --brewing | --materials | --natural | --trees | --features | --reefs | --flowers | --ores | --glowstone | --fortress | --bastions | --villages | --strongholds | --stronghold-rooms | --temple-stencils | --monument-stencils | --landmarks | --scattered | --nether-portals | --end-cities | --jigsaws | --terrain-scout [SEEDS_CSV] | --density OUTPUT | --origins | --cover | --climate | --tags | --blocks [PROBE] | --neighbors | --support" >&2
    exit 2
fi
root=$(cd "$(dirname "$0")/../.." && pwd)
schema=${ENTITY_DATA:-"$root/.tools/reference/beichen-779/data/entity_data.json"}
if [[ -f $schema ]]; then
    export ENTITY_DATA="$(realpath -e -- "$schema")"
elif [[ -n ${ENTITY_DATA:-} ]]; then
    echo "Missing entity metadata report" >&2
    exit 2
fi
if [[ $multiple == true ]]; then
    if [[ $1 == --skylight ]]; then
        main=SkyCheck
        args=()
    else
        main=TraceCheck
        args=(--traces)
    fi
    shift
    for trace in "$@"; do
        path=$(realpath -e -- "$trace")
        test -f "$path" && test -s "$path" || { echo "Missing or empty trace" >&2; exit 1; }
        args+=("$path")
    done
elif [[ $1 == --brewing ]]; then
    main=BrewCheck
    args=()
elif [[ $1 == --enchantments ]]; then
    main=EnchantCheck
    args=()
elif [[ $1 == --effects ]]; then
    main=EffectCheck
    args=()
elif [[ $1 == --natural ]]; then
    main=NaturalTable
    args=("$root/server/materials.blood")
elif [[ $1 == --climate ]]; then
    main=ClimateCheck
    args=()
elif [[ $1 == --cover ]]; then
    main=CoverCheck
    args=()
elif [[ $1 == --density ]]; then
    [[ $# == 2 ]] || { echo "Supply a new output folder" >&2; exit 2; }
    main=DensityCheck
    destination=$(realpath -m -- "$2")
    args=("$root/tests/compat/density-sites.txt" "$destination/ref")
elif [[ $1 == --terrain-scout ]]; then
    main=TerrainScout
    args=("${@:2}")
elif [[ $1 == --origins ]]; then
    main=SpawnCheck
    args=()
elif [[ $1 == --jigsaws ]]; then
    main=VillageCheck
    args=(ancient_cities trial_chambers trail_ruins)
elif [[ $1 == --monument-stencils ]]; then
    main=MonumentStencils
    mkdir -p "$root/build/beichen"
    args=("${MONUMENT_OUTPUT:-$root/build/beichen/monument-index.json}")
elif [[ $1 == --temple-stencils ]]; then
    main=TempleStencils
    mkdir -p "$root/build/beichen"
    args=("${TEMPLE_OUTPUT:-$root/build/beichen/temple-index.json}")
elif [[ $1 == --stronghold-rooms ]]; then
    main=StrongholdRooms
    mkdir -p "$root/build/beichen"
    args=("${STRONGHOLD_OUTPUT:-$root/build/beichen/stronghold-rooms.json}")
elif [[ $1 == --strongholds ]]; then
    main=StrongholdCheck
    args=()
elif [[ $1 == --nether-portals ]]; then
    main=VillageCheck
    args=(ruined_portals)
elif [[ $1 == --end-cities ]]; then
    main=VillageCheck
    args=(end_cities)
elif [[ $1 == --scattered ]]; then
    main=VillageCheck
    args=(shipwrecks ocean_ruins buried_treasures ruined_portals igloos swamp_huts
          desert_pyramids jungle_temples ocean_monuments woodland_mansions)
elif [[ $1 == --landmarks ]]; then
    main=VillageCheck
    args=(abandoned_camp pillager_outposts)
elif [[ $1 == --villages ]]; then
    main=VillageCheck
    args=()
elif [[ $1 == --bastions ]]; then
    main=BastionCheck
    args=()
elif [[ $1 == --fortress ]]; then
    main=FortressCheck
    mkdir -p "$root/build/beichen"
    args=("${FORTRESS_OUTPUT:-$root/build/beichen/fortress-pieces.json}")
elif [[ $1 == --ores ]]; then
    main=OreCheck
    args=()
elif [[ $1 == --features || $1 == --flowers || $1 == --reefs ]]; then
    main=TreeCheck
    args=("$1")
elif [[ $1 == --trees ]]; then
    main=TreeCheck
    args=()
elif [[ $1 == --glowstone ]]; then
    main=GlowstoneCheck
    args=()
elif [[ $1 == --tags ]]; then
    main=TagTable
    args=()
elif [[ $1 == --blocks ]]; then
    main=BlockRegistry
    args=("$root/server")
    if [[ $# == 2 ]]; then args+=("$(realpath -e -- "$2")"); fi
elif [[ $1 == --neighbors ]]; then
    main=NeighborRegistry
    args=()
elif [[ $1 == --support ]]; then
    main=SupportRegistry
    args=()
elif [[ $1 == --materials ]]; then
    main=MaterialTable
    args=()
else
    main=TraceCheck
    args=("$(realpath -e -- "$1")")
    if [[ $# == 2 ]]; then
        args+=("$(realpath -e -- "$2")" "$root/server")
    fi
fi
bundle=$(realpath -e -- "${SERVER_JAR:-$root/.tools/protocol/server.jar}")
expected=ca9ff6a1b27e603d4abb3660eb00884019675471f8cfe99a4f4659d2c79ffa96
printf '%s  %s\n' "$expected" "$bundle" | sha256sum -c - --quiet

mkdir -p "$root/.tools/compat"
work=$(mktemp -d "$root/.tools/compat/check.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
unzip -qj "$bundle" 'META-INF/libraries/*.jar' 'META-INF/versions/26.4.1/server-26.4.1.jar'
nice -n 18 javac -J-XX:ActiveProcessorCount=1 -J-Xmx256m -proc:none -cp '*' \
    -sourcepath "$root/tests/compat" -d . "$root/tests/compat/$main.java"
if [[ $main == DensityCheck ]]; then
    mkdir -m 700 -- "$destination"
    mkdir -- "$destination/ref"
    cp "${args[0]}" "$destination/plan"
fi
nice -n 18 java -XX:ActiveProcessorCount=1 -Xmx512m -cp '.:*' "$main" "${args[@]}"
