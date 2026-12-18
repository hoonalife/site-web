# deploy : fichiers de mise en ligne chez OVH (bascule du 9 décembre 2026)

Ces fichiers ne sont pas copiés par `build.py` dans `dist/` : ils sont posés à la main sur le serveur,
à la racine de `hoonasite/prod/`, car le rsync du site exclut `.htaccess`, `_headers` et `envoi.php`.

| Fichier | Rôle |
|---|---|
| `htaccess-prod` | **Fichier maître.** `.htaccess` de production : https et www canonique, 151 règles (94 adresses du crawl, complément du 28 novembre, `/fr/fr/`, `/node/N`, liens courts, Short.io), URL sans `.html`, 301 de `/` vers `/fr/index.html`, `ErrorDocument 404` et `410` vers `/404.html`, en-têtes de sécurité (HSTS 1 jour, CSP en rapport seulement), fichiers sensibles en 403, cache et compression. |
| `htaccess-new` | Le même, précédé du bloc de test (mot de passe Basic et `X-Robots-Tag: noindex`) pour new.hoona.life avant la bascule. Regénéré par `make-htaccess-new.sh` : ne pas éditer son corps. |
| `make-htaccess-new.sh` | Reconstruit `htaccess-new` depuis `htaccess-prod`. |
| `htaccess-bascule` | Fichier posé sur `hoonasite/prod/` le 10 décembre 2026, avant le changement de dossier racine : `htaccess-prod` précédé d'un bloc qui limite le mot de passe et le noindex à new.hoona.life et répond 404 pour `/publish/` sur www. Aucune fenêtre 401 sur www pendant la propagation d'OVH, new reste protégé après la bascule. Régénéré par `make-htaccess-bascule.sh` : ne pas éditer son corps. |
| `make-htaccess-bascule.sh` | Reconstruit `htaccess-bascule` depuis `htaccess-prod` (le bloc de tête est conservé jusqu'au repère « fin du bloc de bascule »). |
| `test-redirections.sh` | Rejoue par curl les cas de `test-redirections.tsv` contre une adresse (`--netrc` par défaut, `-n` sans, `-H` en-têtes, `-q` échecs seulement). |
| `test-redirections.tsv` | 557 cas : générés depuis `htaccess-prod` par `genere-tests.py`, puis les cas manuels. Ne pas éditer à la main. |
| `test-cas-manuels.tsv` | Cas écrits à la main (racine, URL sans `.html`, accents, paramètres, 403, 404, 200, deux sauts). |
| `redirections-slugs.py` | Génère la section 6j (anciens noms français → slugs NL et EN actuels, et depuis le 18 déc. 2026 pages FR renommées : `/fr/soins` → `/fr/seances-et-accompagnements`) et réécrit les cibles de `htaccess-prod`. Table `OLD_SLUGS` : anciens slugs traduits déjà en ligne (`/nl/retreats` et `/en/retreats` → `immersieve-verblijven` et `immersive-stays`, 12 déc. 2026). Ordre : `redirections-slugs.py`, `urls-propres.py`, `make-htaccess-bascule.sh`, `genere-tests.py`. |
| `genere-tests.py` | Génère `test-redirections.tsv`. À relancer après toute modification de `htaccess-prod`. |

## Avant la bascule : test sur new.hoona.life (sur demande de Romuald seulement)

```bash
ssh -i ~/.ssh/hoona_ovh jaluzid@ssh.cluster100.hosting.ovh.net 'cp -p hoonasite/prod/.htaccess hoonasite/prive/sauvegardes/prod.htaccess.$(date +%Y%m%d-%H%M)'
scp -i ~/.ssh/hoona_ovh deploy/htaccess-new jaluzid@ssh.cluster100.hosting.ovh.net:hoonasite/prod/.htaccess
deploy/test-redirections.sh -H https://new.hoona.life        # identifiant lu par curl dans ~/.netrc
```
Retour arrière : remettre la copie de `hoonasite/prive/sauvegardes/` à la place de `.htaccess`.
Les copies vont dans `prive/sauvegardes/`, jamais dans `prod/` : le rsync de `dist/` avec `--delete` y efface tout fichier absent de `dist/` (constaté le 8 décembre, `.htaccess.bak-2026-12-08` supprimé par le dépôt des formulaires).

## Le jour J (10 décembre 2026) : ordre retenu

Le fichier `htaccess-bascule` est posé **avant** le changement de dossier racine, puis contrôlé sur new (440 cas avec identifiant). Feuille de route complète : `lot5-19-nov/bascule-10-dec-feuille-de-route.md` dans le Drive. La procédure ci-dessous (pose de `htaccess-prod` après le clic) est l'ancien plan, gardée comme plan B.

## Le jour J, après le changement de dossier racine chez OVH

```bash
ssh -i ~/.ssh/hoona_ovh jaluzid@ssh.cluster100.hosting.ovh.net 'cp -p hoonasite/prod/.htaccess hoonasite/prive/sauvegardes/prod.htaccess.avant-bascule'
scp -i ~/.ssh/hoona_ovh deploy/htaccess-prod jaluzid@ssh.cluster100.hosting.ovh.net:hoonasite/prod/.htaccess
deploy/test-redirections.sh -n -H https://www.hoona.life
deploy/test-redirections.sh -n -f deploy/test-bascule.tsv https://www.hoona.life   # apex et http, voir ci-dessous
```
Puis, à J+7, J+14 et J+30 : monter `max-age` de HSTS (604800, 2592000, 31536000) et passer la CSP en mode bloquant si la console du navigateur ne signale rien.

## Test local (sans serveur distant)

L'Apache de macOS (`/usr/sbin/httpd`) sert `dist/` avec `htaccess-prod` et un en-tête `X-Forwarded-Proto: https`
qui simule la terminaison TLS d'OVH (voir le relevé du 7 décembre dans `lot5-19-nov/ovh-releve-3-dec.md`).
Le 7 décembre 2026 : 429 cas sur 429 réussis, variante `htaccess-new` vérifiée (401 sans identifiant, 200 et noindex avec).

## Décisions prises dans ces fichiers

- Hôte canonique `www.hoona.life` ; `/` et `/index.html` en 301 vers `/fr/index.html`.
- Une seule page 404 trilingue (`/404.html`, générée depuis `src/404.html`), chemins absolus ; le 410 affiche la même page.
- Liens courts proposés le 28 novembre (`/journees`, `/parcours`, `/gongs`, `/entreprises`, `/journal`, `/reserver`) activés le 8 décembre sur décision de Romuald, actifs dès la bascule.
- Les trois PDF de l'ancien site non repris répondent 410 (règle conditionnelle prête si on les ajoute dans `assets/docs/`).
- `/simulations/` n'est pas bloqué en 403 : le dossier sert aux relectures de Romuald ; il n'est pas dans `dist/`.

### Lancer l'Apache local (8 décembre 2026)

`deploy/httpd-local.conf.example` est la configuration utilisée : remplacer `__DOSSIER__` par un dossier de travail
qui contient `docroot/` (copie de `dist/` avec `htaccess-prod` renommé en `.htaccess`) et `logs/`, puis
`/usr/sbin/httpd -f <conf> -k start`, `deploy/test-redirections.sh -n -q http://127.0.0.1:8082`, et `-k stop`.
Le 8 décembre : 429 sur 429 après l'ajout de la section 11 (polices TWK Lausanne pour Tally), et le script
`test-polices.sh` du dossier Drive « 2026-12 Police TWK Tally » passe en local (40 OK, origine étrangère refusée, tally.so autorisé).
