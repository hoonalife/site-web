#!/usr/bin/env bash
#
# test-redirections.sh : rejoue par curl une liste de règles de redirection
# Apache contre une adresse de base et dit PASS ou FAIL pour chacune.
#
# Usage :
#   deploy/test-redirections.sh [-n] [-f fichier.tsv] [-H] [-q] BASE_URL
#
#   BASE_URL  adresse de base sans slash final (ex. https://new.hoona.life
#             ou http://localhost:8081). Un slash final est retiré.
#   -f FICHIER  fichier de règles (défaut : test-redirections.tsv à côté du script)
#   -n        n'envoie pas --netrc (test local sans mot de passe)
#   -p        site protégé sans identifiant : un 200 attendu est accepté en 401
#   -H        vérifie aussi les en-têtes de sécurité sur BASE/fr/index.html
#   -q        n'affiche que les FAIL et le résumé
#
# Format du TSV : une règle par ligne, trois colonnes séparées par une tabulation :
#   chemin_demandé <TAB> code_attendu <TAB> cible_attendue [<TAB> 2sauts]
#   - 4e colonne facultative « 2sauts » : la cible est elle-même une redirection (301 accepté).
#   - chemin_demandé : commence par / (préfixé par BASE) ou URL absolue complète
#     (http://hoona.life/ : BASE n'est alors pas préfixée, pour tester http->https
#     et apex->www).
#   - code_attendu : 301, 302, 410, 403, 404, 200, 401...
#   - cible_attendue : pour un 301/302, chemin absolu attendu dans Location
#     (ex. /fr/sejours.html) ou URL absolue ; "-" s'il n'y a pas de redirection.
#   Les lignes vides et celles qui commencent par # sont ignorées.
#
# Authentification : new.hoona.life est protégé par un mot de passe Basic. Le
# script passe --netrc à curl : l'identifiant est lu par curl dans ~/.netrc.
# Le script ne lit ni n'affiche jamais cet identifiant.
#
# Pour chaque 301 réussi dont la cible est relative, la cible est aussi
# requêtée (une seule fois) et doit répondre 200.
# Code de sortie : 0 si aucun échec, 1 sinon.
# Compatible bash 3.2 (macOS).

set -u

CANON="https://www.hoona.life"
NETRC="--netrc"
PROT=0
HDR=0
QUIET=0
TSV=""

usage() {
  sed -n '3,12p' "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

while getopts "npf:Hqh" opt; do
  case "$opt" in
    n) NETRC="" ;;
    p) PROT=1 ;;
    f) TSV="$OPTARG" ;;
    H) HDR=1 ;;
    q) QUIET=1 ;;
    *) usage ;;
  esac
done
shift $((OPTIND - 1))
[ $# -eq 1 ] || usage

BASE="${1%/}"
if [ -z "$TSV" ]; then
  TSV="$(cd "$(dirname "$0")" && pwd)/test-redirections.tsv"
fi
if [ ! -r "$TSV" ]; then
  echo "Fichier de règles introuvable : $TSV" >&2
  exit 2
fi

# Met en minuscules le schéma et l'hôte d'une URL absolue (le reste est inchangé).
# Apache local : le TLS est simule (X-Forwarded-Proto), les Location sortent en https
# alors que BASE est en http ; on ramene https://hote-de-base a http://hote-de-base.
norm() {
  printf '%s\n' "$1" | awk -v base="$BASE" '{
    if (match($0, /^[A-Za-z][A-Za-z0-9+.-]*:\/\/[^\/]*/)) {
      $0 = tolower(substr($0, 1, RLENGTH)) substr($0, RLENGTH + 1)
    }
    if (base ~ /^http:\/\//) {
      h = substr(base, 8); sub(/\/.*$/, "", h)
      if (index($0, "https://" h) == 1) $0 = "http://" substr($0, 9)
    }
    print
  }'
}

TOTAL=0
PASS=0
FAIL=0
SEEN=""   # lignes "code<TAB>cible" des cibles déjà testées

ok()   { PASS=$((PASS + 1)); [ "$QUIET" -eq 1 ] || echo "PASS $1"; }
bad()  { FAIL=$((FAIL + 1)); echo "FAIL $1"; }

# Teste une cible relative : renvoie son code HTTP (mémorisé).
target_code() {
  local t="$1" c
  c="$(printf '%s\n' "$SEEN" | awk -F'\t' -v t="$t" '$2==t {print $1; exit}')"
  if [ -z "$c" ]; then
    c="$(curl -s -o /dev/null $NETRC --path-as-is -w '%{http_code}' --max-time 20 "$BASE$t")"
    SEEN="$SEEN
$c	$t"
  fi
  printf '%s' "$c"
}

while IFS=$'\t' read -r path code want extra || [ -n "${path:-}" ]; do
  path="${path%$'\r'}"; code="${code:-}"; want="${want:-}"; want="${want%$'\r'}"; extra="${extra:-}"; extra="${extra%$'\r'}"
  case "$path" in ''|'#'*) continue ;; esac
  TOTAL=$((TOTAL + 1))
  [ -n "$want" ] || want="-"
  if [ "$PROT" -eq 1 ] && [ "$code" = "200" ]; then code="401"; fi

  case "$path" in
    http://*|https://*) url="$path" ;;
    *) url="$BASE$path" ;;
  esac

  out="$(curl -s -o /dev/null $NETRC --path-as-is -w '%{http_code}\t%{redirect_url}' --max-time 20 "$url")"
  got_code="${out%%$'\t'*}"
  got_loc="${out#*$'\t'}"

  if [ "$got_code" != "$code" ]; then
    bad "attendu $code $want, obtenu $got_code $got_loc ($path)"
    continue
  fi

  case "$code" in
    301|302|303|307|308)
      case "$want" in
        http://*|https://*) cand1="$want"; cand2="$want" ;;
        -)                  cand1=""; cand2="" ;;
        *)                  cand1="$BASE$want"; cand2="$CANON$want" ;;
      esac
      g="$(norm "$got_loc")"; c1="$(norm "$cand1")"; c2="$(norm "$cand2")"
      match=0
      if [ "$want" != "-" ] && { [ "$g" = "$c1" ] || [ "$g" = "$c2" ]; }; then match=1; fi
      if [ "$match" -ne 1 ]; then
        bad "attendu $code $want, obtenu $got_code $got_loc ($path)"
        continue
      fi
      # Cible relative d'un 301 : elle doit répondre 200.
      if [ "$code" = "301" ]; then
        case "$want" in
          /*)
            tc="$(target_code "$want")"
            # Colonne 4 « 2sauts » : la cible est elle-même une redirection voulue (301 accepté).
            if [ "$extra" = "2sauts" ] && [ "$tc" = "301" ]; then tc="200"; fi
            if [ "$PROT" -eq 1 ] && [ "$tc" = "401" ]; then tc="200"; fi
            if [ "$tc" != "200" ]; then
              bad "cible $want répond $tc ($path)"
              continue
            fi
            ;;
        esac
      fi
      ok "$code $path -> $want"
      ;;
    *)
      ok "$code $path"
      ;;
  esac
done < "$TSV"

# Vérification des en-têtes (option -H).
if [ "$HDR" -eq 1 ]; then
  heads="$(curl -sI $NETRC --max-time 20 "$BASE/fr/index.html" | tr -d '\r' | tr 'A-Z' 'a-z')"
  hcheck() { # nom_affiché motif_grep
    TOTAL=$((TOTAL + 1))
    if printf '%s\n' "$heads" | grep -q "$2"; then
      ok "en-tête $1"
    else
      bad "en-tête $1 absent sur $BASE/fr/index.html"
    fi
  }
  hcheck "strict-transport-security" '^strict-transport-security:'
  hcheck "content-security-policy-report-only" '^content-security-policy-report-only:'
  hcheck "x-content-type-options: nosniff" '^x-content-type-options:[[:space:]]*nosniff'
  hcheck "x-frame-options" '^x-frame-options:'
  hcheck "referrer-policy" '^referrer-policy:'
  robots="$(printf '%s\n' "$heads" | grep '^x-robots-tag:' | head -1)"
  if [ -n "$robots" ]; then
    echo "INFO $robots"
    case "$BASE" in
      *www.hoona.life*)
        TOTAL=$((TOTAL + 1))
        bad "x-robots-tag présent sur le site de production ($robots)"
        ;;
    esac
  else
    echo "INFO x-robots-tag absent"
  fi
fi

echo "$TOTAL règles, $PASS réussites, $FAIL échecs"
[ "$FAIL" -eq 0 ]
