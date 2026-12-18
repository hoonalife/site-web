#!/usr/bin/env python3
"""Redirections 301 des adresses NL et EN renommées le 10 décembre 2026 (src/i18n/slugs.json).

1. Les cibles « /en/<ancien nom>.html » des règles existantes de htaccess-prod deviennent le nouveau nom
   (un seul saut depuis les adresses de l'ancien site Drupal).
2. La section 6j, entre les repères BEGIN et END, est régénérée : chaque ancienne adresse NL ou EN
   (avec ou sans .html, avec ou sans barre finale) mène en un saut à la nouvelle.
3. Anciens slugs (table OLD_SLUGS ci-dessous) : quand une page traduite est renommée une seconde fois
   (12 déc. 2026 : /nl/retreats et /en/retreats deviennent /nl/immersieve-verblijven et /en/immersive-stays),
   l'ancien slug traduit, qui a été en ligne, est ajouté à OLD_SLUGS[langue][nom français]. Le script
   a) réécrit toutes les cibles « /<langue>/<ancien slug> » (avec ou sans .html) vers le nouveau slug : un seul saut,
      jamais de chaîne ancien slug → nouveau slug ;
   b) retire les garde-fous « RewriteCond %{REQUEST_URI} !^/<langue>/<ancien slug>$ » devenus faux (l'ancien slug
      est désormais une adresse à rediriger) ;
   c) ajoute à la section 6j une règle « ancien slug → nouveau slug » (avec ou sans .html, avec ou sans barre finale,
      sans tenir compte de la casse ; la chaîne de requête est conservée par Apache).
   Un ancien slug dont le nom actuel change encore doit rester dans la liste : on ajoute le nouveau slug à la suite.
5. Français (18 déc. 2026) : slugs.json peut aussi renommer une page FR (« soins » → « seances-et-accompagnements ») ;
   la langue « fr » suit les mêmes étapes (cibles réécrites, règle ancien nom → nouveau nom en section 6j).
   Les cibles sont réécrites qu'elles aient ou non le .html (urls-propres.py les a déjà raccourcies).
4. NEVER_ONLINE : pages NL et EN ajoutées au site après le 10 déc. 2026 (jamais en ligne sous leur nom français) :
   aucune redirection n'est générée pour elles.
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

# Anciens slugs traduits qui ont été en ligne : langue → nom français de la page → liste des anciens slugs.
OLD_SLUGS = {
    "nl": {"sejours": ["retreats"]},   # en ligne du 10 au 12 déc. 2026 ; nouveau slug : immersieve-verblijven
    "en": {"sejours": ["retreats"]},   # idem ; nouveau slug : immersive-stays
}
# Pages jamais en ligne en NL ou EN sous leur nom français (ajoutées le 12 déc. 2026) : pas de redirection.
NEVER_ONLINE = {
    "fr": set(),
    "nl": {"bain-de-gongs", "entreprises", "hoona-soutien", "merci-entreprise", "merci-sejour", "reserver-sejour",
           "conditions-generales", "confidentialite", "cookies", "non-responsabilite"},
    "en": {"bain-de-gongs", "entreprises", "hoona-soutien", "merci-entreprise", "merci-sejour", "reserver-sejour"},
}

text = PROD.read_text(encoding="utf-8")

LANGS = [l for l in ("fr", "nl", "en") if l in SLUGS]

# 1. Cibles existantes vers les anciens noms (avec ou sans .html).
for lang in LANGS:
    for old, new in SLUGS[lang]["pages"].items():
        if old != new:
            text = re.sub(r"(https://%%\{HTTP_HOST\}/%s/)%s(\.html)?(?=[ #?])" % (lang, re.escape(old)),
                          lambda m: m.group(1) + new + (m.group(2) or ""), text)

# 1 ter. Anciens slugs : cibles réécrites vers le slug actuel, garde-fous périmés retirés.
for lang, table in OLD_SLUGS.items():
    for fr, olds in table.items():
        new = SLUGS[lang]["pages"][fr]
        for old in olds:
            assert old != new, "ancien slug identique au slug actuel : " + old
            text = re.sub(r"(https://%%\{HTTP_HOST\}/%s/)%s(\.html)?(?=[ #?])" % (lang, re.escape(old)),
                          lambda m: m.group(1) + new + (m.group(2) or ""), text)
            text = re.sub(r"^RewriteCond %%\{REQUEST_URI\} !\^/%s/%s\$\n" % (lang, re.escape(old)), "", text, flags=re.M)

# 1 bis. Nœuds Drupal « (fr|en)/node/… → $1/<page>.html » : une règle par langue quand le nom EN diffère,
#        pour garder un seul saut.
def split_node(m):
    nodes, page, flags = m.group(1), m.group(2), m.group(3)
    en = SLUGS["en"]["pages"].get(page, page)
    if en == page:
        return m.group(0)
    fr = SLUGS.get("fr", {}).get("pages", {}).get(page, page)
    return ("RewriteRule ^fr/node/%s https://%%{HTTP_HOST}/fr/%s.html %s\n"
            "RewriteRule ^en/node/%s https://%%{HTTP_HOST}/en/%s.html %s" % (nodes, fr, flags, nodes, en, flags))


text = re.sub(r"^RewriteRule \^\(fr\|en\)/node/(\S+) https://%\{HTTP_HOST\}/\$1/([a-z0-9-]+)\.html (\[[^\]]+\])$",
              split_node, text, flags=re.M)

# 2. Section 6j.
lines = [BEGIN,
         "#    Ancien nom (repris des pages françaises) → nom traduit. Les ancres ne passent pas par le serveur :",
         "#    elles restent à la charge des liens du site, déjà réécrits par build.py."]
for lang in LANGS:
    for old, new in SLUGS[lang]["pages"].items():
        if old == new or old in NEVER_ONLINE[lang]:
            continue
        for src in [old] + OLD_SLUGS.get(lang, {}).get(old, []):
            lines.append("RewriteRule ^%s/%s(\\.html)?/?$ https://%%{HTTP_HOST}/%s/%s.html [R=301,L,NC]"
                         % (lang, re.escape(src).replace("\\-", "-").replace("\\/", "/"), lang, new))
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
