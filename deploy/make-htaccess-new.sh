#!/usr/bin/env bash
# Régénère deploy/htaccess-new à partir de deploy/htaccess-prod (fichier maître) :
# le bloc de test (mot de passe Basic + X-Robots-Tag noindex) est ajouté en tête.
set -eu
cd "$(dirname "$0")"
{ sed -n '1,/^$/p' htaccess-new | sed '$d' | sed -n '1,/^<\/IfModule>$/p'; echo; cat htaccess-prod; } > htaccess-new.tmp
mv htaccess-new.tmp htaccess-new
echo "deploy/htaccess-new régénéré ($(wc -l < htaccess-new) lignes)"
