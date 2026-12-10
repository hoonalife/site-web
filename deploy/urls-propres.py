#!/usr/bin/env python3
"""Adresses propres (10 décembre 2026) : /fr/ pour l'accueil, /fr/soins pour les pages, sans .html.

Sur deploy/htaccess-prod, idempotent :
1. toutes les cibles de redirection « …/x.html » deviennent « …/x », et « …/index.html » devient « …/ » ;
2. une règle de l'ancien site dont le motif accepte sa propre cible (ex. ^en/about/?$ → /en/about) bouclerait :
   elle reçoit une condition qui exclut la cible ;
3. la section 8 est remplacée par la version « adresses propres » (bloc entre les repères BEGIN et END).
À lancer après deploy/redirections-slugs.py, puis deploy/make-htaccess-bascule.sh et deploy/genere-tests.py.
"""
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
PROD = HERE / "htaccess-prod"
text = PROD.read_text(encoding="utf-8")

# 1. Cibles sans .html.
target_re = re.compile(r"(https://%\{HTTP_HOST\}/[^ \[]*?)(index)?\.html([#?][^ ]*)?( \[)")
text = target_re.sub(lambda m: m.group(1) + (m.group(3) or "") + m.group(4), text)  # « x.html » → « x », « dir/index.html » → « dir/ »

# 2. Règles qui acceptent leur propre cible.
out = []
lines = text.split("\n")
rule_re = re.compile(r"^RewriteRule \^(\S+) https://%\{HTTP_HOST\}/(\S+) \[(?:[^\]]*R=301[^\]]*)\]$")
for i, line in enumerate(lines):
    m = rule_re.match(line)
    if m and "$" not in m.group(2):
        pat, tgt = m.group(1), m.group(2)
        try:
            loops = re.match("^" + pat, tgt, re.I) is not None
        except re.error:
            loops = False
        guard = "RewriteCond %%{REQUEST_URI} !^/%s$" % re.escape(tgt).replace("\\-", "-").replace("\\/", "/")
        if loops and (not out or out[-1] != guard):
            out.append(guard)
    out.append(line)
text = "\n".join(out)

# 3. Section 8.
BEGIN = "# 8. Adresses propres (10 déc. 2026) : BEGIN, bloc écrit par deploy/urls-propres.py"
END = "# 8. END"
block = r"""# 8. Adresses propres (10 déc. 2026) : BEGIN, bloc écrit par deploy/urls-propres.py
#    /fr/ sert fr/index.html (DirectoryIndex) ; /fr/soins sert fr/soins.html (réécriture interne, sans redirection).
#    Les anciennes formes en .html, demandées par un navigateur ou un moteur, redirigent en 301 vers la forme propre :
#    THE_REQUEST ne voit que la requête d'origine, la réécriture interne ne boucle donc pas.
#    Seulement si le fichier existe : une ancienne adresse inconnue en .html reste un 404 direct ;
#    REDIRECT_STATUS vide : pas sur la page 404 servie en interne (ErrorDocument), dont THE_REQUEST est celle d'origine.
#    DirectorySlash Off (section 0) : /fr/journal est la page du Journal, pas le dossier des articles.
RewriteRule ^(fr|en|nl)$ https://%{HTTP_HOST}/$1/ [R=301,L]
RewriteCond %{ENV:REDIRECT_STATUS} ^$
RewriteCond %{REQUEST_FILENAME} -f
RewriteCond %{THE_REQUEST} \s/+((?:fr|en|nl)/(?:[a-z0-9-]+/)*)index\.html[?\s] [NC]
RewriteRule ^ https://%{HTTP_HOST}/%1 [R=301,L]
RewriteCond %{ENV:REDIRECT_STATUS} ^$
RewriteCond %{REQUEST_FILENAME} -f
RewriteCond %{THE_REQUEST} \s/+((?:fr|en|nl)/[a-z0-9/-]+)\.html[?\s] [NC]
RewriteRule ^ https://%{HTTP_HOST}/%1 [R=301,L]
# Barre oblique finale en trop (/fr/soins/, /fr/journal/) : retirée, sauf pour les accueils de langue
RewriteRule ^(fr|en|nl)/(.+)/$ https://%{HTTP_HOST}/$1/$2 [R=301,L]
# Réécriture interne : /fr/soins → fr/soins.html, si le fichier existe
RewriteCond %{REQUEST_FILENAME}.html -f
RewriteRule ^(fr|en|nl)/[a-z0-9/-]+$ $0.html [L]
# 8. END"""
if BEGIN in text:
    text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), lambda m: block, text, flags=re.S)
else:
    old = re.search(r"# 8\. Accueils de langue et adresses sans « \.html ».*?(?=</IfModule>)", text, flags=re.S)
    assert old, "section 8 introuvable"
    start = text.rfind("# ---------------------------------------------------------------------\n# 7. Alias actuel", 0, old.start())
    head = "# ---------------------------------------------------------------------\n# 7. Alias actuel sans préfixe vu par Semrush : /sejours-experiences est en 6c.\n" \
           "# ---------------------------------------------------------------------\n"
    text = text[:start] + head + block + "\n" + text[old.end():]

# Section 0 : DirectorySlash Off.
if "\nDirectorySlash Off\n" not in text:
    text = text.replace("DirectoryIndex index.html\n",
                        "DirectoryIndex index.html\n# Adresses propres : /fr/journal est une page (fr/journal.html), pas le dossier fr/journal/.\nDirectorySlash Off\n", 1)

PROD.write_text(text, encoding="utf-8")
print("htaccess-prod : adresses propres appliquées")
