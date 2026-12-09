#!/usr/bin/env bash
# Régénère deploy/htaccess-bascule à partir de deploy/htaccess-prod (fichier maître) :
# le bloc de tête (mot de passe et noindex limités à new.hoona.life, publish/ en 404 sur www)
# est conservé jusqu'au repère « # fin du bloc de bascule », puis htaccess-prod est ajouté à la suite.
set -eu
cd "$(dirname "$0")"
{ sed -n '1,/^# fin du bloc de bascule/p' htaccess-bascule; echo; cat htaccess-prod; } > htaccess-bascule.tmp
mv htaccess-bascule.tmp htaccess-bascule
echo "deploy/htaccess-bascule régénéré ($(wc -l < htaccess-bascule) lignes)"
