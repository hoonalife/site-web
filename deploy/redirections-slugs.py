#!/usr/bin/env python3
"""Redirections 301 des adresses NL et EN renommées le 10 décembre 2026 (src/i18n/slugs.json).

1. Les cibles « /en/<ancien nom>.html » des règles existantes de htaccess-prod deviennent le nouveau nom
   (un seul saut depuis les adresses de l'ancien site Drupal).
2. La section 6j, entre les repères BEGIN et END, est régénérée : chaque ancienne adresse NL ou EN
   (avec ou sans .html, avec ou sans barre finale) mène en un saut à la nouvelle.
Ensuite : deploy/make-htaccess-bascule.sh puis deploy/genere-tests.py.
Usage : /usr/bin/python3 deploy/redirections-slugs.py   (depuis la racine du dépôt)
"""
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
PROD = HERE / "htaccess-prod"
SLUGS = json.loads((HERE.parent / "src" / "i18n" / "slugs.json").read_text(encoding="utf-8"))
BEGIN = "# 6j. Adresses NL et EN traduites (10 déc. 2026) : BEGIN, bloc généré par deploy/redirections-slugs.py"
END = "# 6j. END"

text = PROD.read_text(encoding="utf-8")

# 1. Cibles existantes vers les anciens noms.
for lang in ("nl", "en"):
    for old, new in SLUGS[lang]["pages"].items():
        if old != new:
            text = text.replace("https://%%{HTTP_HOST}/%s/%s.html " % (lang, old),
                                "https://%%{HTTP_HOST}/%s/%s.html " % (lang, new))

# 1 bis. Nœuds Drupal « (fr|en)/node/… → $1/<page>.html » : une règle par langue quand le nom EN diffère,
#        pour garder un seul saut.
def split_node(m):
    nodes, page, flags = m.group(1), m.group(2), m.group(3)
    en = SLUGS["en"]["pages"].get(page, page)
    if en == page:
        return m.group(0)
    return ("RewriteRule ^fr/node/%s https://%%{HTTP_HOST}/fr/%s.html %s\n"
            "RewriteRule ^en/node/%s https://%%{HTTP_HOST}/en/%s.html %s" % (nodes, page, flags, nodes, en, flags))


text = re.sub(r"^RewriteRule \^\(fr\|en\)/node/(\S+) https://%\{HTTP_HOST\}/\$1/([a-z0-9-]+)\.html (\[[^\]]+\])$",
              split_node, text, flags=re.M)

# 2. Section 6j.
lines = [BEGIN,
         "#    Ancien nom (repris des pages françaises) → nom traduit. Les ancres ne passent pas par le serveur :",
         "#    elles restent à la charge des liens du site, déjà réécrits par build.py."]
for lang in ("nl", "en"):
    for old, new in SLUGS[lang]["pages"].items():
        if old == new:
            continue
        lines.append("RewriteRule ^%s/%s(\\.html)?/?$ https://%%{HTTP_HOST}/%s/%s.html [R=301,L,NC]"
                     % (lang, re.escape(old).replace("\\-", "-").replace("\\/", "/"), lang, new))
    # Page du Journal renommée : sans .html, l'adresse tomberait sur le dossier des articles (barre ajoutée par Apache).
    j = SLUGS[lang]["pages"].get("journal", "journal")
    if j != "journal":
        lines.append("RewriteRule ^%s/%s/?$ https://%%{HTTP_HOST}/%s/%s.html [R=301,L,NC]" % (lang, j, lang, j))
lines.append(END)
block = "\n".join(lines)

if BEGIN in text:
    text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), lambda m: block, text, flags=re.S)
else:
    anchor = "# ---------------------------------------------------------------------\n# 7. Alias actuel"
    assert text.count(anchor) == 1, "repère de la section 7 introuvable"
    text = text.replace(anchor, block + "\n\n" + anchor, 1)

PROD.write_text(text, encoding="utf-8")
print("htaccess-prod : section 6j régénérée (%d règles)" % sum(1 for l in lines if l.startswith("RewriteRule")))
