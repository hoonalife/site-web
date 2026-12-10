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
