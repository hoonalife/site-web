#!/usr/bin/env python3
"""
hoona v7 : générateur de site statique multilingue (sans dépendance).

    python3 v7/build.py

Entrées
  src/layout.html            gabarit commun ; textes en {{t:clé}}, traduits par src/i18n/<langue>.json
  src/pages/<langue>/*.html  une page par fichier, précédée de son en-tête de métadonnées
  src/partials/*.svg         fragments partagés (la fleur des 7 axes)

Sorties
  v7/<langue>/*.html         une arborescence par langue (fr/, nl/, en/), comme hoona.life
  v7/index.html              aiguillage vers la langue du navigateur (français par défaut)
  v7/dist/                   ce qui part en ligne

Ajouter une langue : créer src/pages/nl/ (ou en/) avec les pages traduites, sous les
mêmes noms de fichiers. Une page absente d'une langue n'y est pas publiée et
n'apparaît ni dans le sélecteur de langue, ni dans les balises hreflang.

Contenus éditables dans Sveltia CMS (admin/) :
  content/sejours.json         les dates de séjours immersifs (et « complet »). Le bandeau
                               « prochain séjour », les trois prochaines dates de l'accueil,
                               le calendrier de la page Séjours et les dates du module de
                               réservation (reserver-sejour.html) en sont calculés. Les dates
                               passées sont écartées au build, puis par le navigateur (data-start).
  content/soins/<langue>.json  le catalogue des soins (catégories, prestations, durées, prix, axes,
                               lien Acuity de la séance, pack 5+1 et son lien)
  content/sessions/<langue>.json  les sessions collectives (horaires, prix, pack, abonnement, liens, axes)
  content/journal/<langue>/<slug>.md  les articles du Journal : en-tête YAML (title, description, date, axes,
                               image, image_alt, author, cta_label, cta_url, cta_text, et en option une seconde paire
                               cta2_label, cta2_url rendue en bouton secondaire) puis le texte en Markdown.
                               Produit <langue>/journal.html (liste), <langue>/journal/<slug>.html (une page par
                               article, données BlogPosting), <langue>/journal.xml (flux RSS). Un article daté dans
                               le futur attend sa date ; `draft: true` le garde hors ligne.
  content/journees/<langue>.json  les journées et demi-journées (nom, description, prix, lien Acuity ; en_plus et note pour la journée)
  content/temoignages/<langue>.json  avis Google (texte, auteur, format, séjour) et témoignages vidéo (fichier, affiche,
                               auteur, format, durée) : accueil et page séjours
  content/parcours/<langue>.json les quatre parcours de l'accueil : signaux, étapes conseillées, soins et sessions
                               recommandés (par nom, repris des catalogues), articles du Journal. Produit
                               <langue>/parcours-<slug>.html.
  sitemap.xml                  généré à chaque build (toutes les pages indexables, trois langues).

    python3 v7/build.py --watch   reconstruit à chaque enregistrement dans le CMS
"""
import datetime as dt
from zoneinfo import ZoneInfo
import collections
import html as htmllib
from html.parser import HTMLParser  # Lot 4 S1 : index de recherche
import json
import pathlib
import posixpath
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse

ROOT = pathlib.Path(__file__).parent
SRC = ROOT / "src"
DIST = ROOT / "dist"
LAYOUT = (SRC / "layout.html").read_text(encoding="utf-8")


def flower(lang):
    """La fleur des 7 axes, dans la langue de la page (partials/flower.<langue>.svg), sinon en français."""
    p = SRC / "partials" / ("flower.%s.svg" % lang)
    return (p if p.exists() else SRC / "partials" / "flower.svg").read_text(encoding="utf-8")

SITE_URL = "https://www.hoona.life"   # pour les balises hreflang absolues
LANGS = ["fr", "nl", "en"]             # ordre du sélecteur
DEFAULT_LANG = "fr"
NAV_KEYS = ["APPROCHE", "SEJOURS", "SOINS", "SESSIONS", "APROPOS", "CONSULTATION", "JOURNEES"]
# Les entrées à sous-menu de la barre sont marquées « page courante » pour toutes les pages qu'elles regroupent.
NAV_GROUPS = {"COMPRENDRE": {"CONSULTATION", "PARCOURS", "CALL"}, "EXPERIMENTER": {"SOINS", "SESSIONS", "JOURNEES", "CADEAU"},
              "IMMERGER": {"SEJOURS"}, "APROPOS": {"APPROCHE", "APROPOS", "JOURNAL", "SOUTIEN", "CONTACT"}}

CONTENT = ROOT / "content"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def d(s):
    return dt.date.fromisoformat(s)


# ---------- Dates, dans la langue de la page ----------

def span(t, lang, start, end, year=True):
    """« 19 au 23 octobre 2026 » · « 19 to 23 October 2026 » · « 19 tot 23 oktober 2026 »."""
    a, b = d(start), d(end)
    months = t["months"]
    day = (lambda n: "1er" if n == 1 else str(n)) if lang == "fr" else str
    first = day(a.day) + (" " + months[a.month - 1] if a.month != b.month else "")
    last = "%s %s" % (day(b.day), months[b.month - 1]) + (" %d" % b.year if year else "")
    return "%s %s %s" % (first, t["date_to"], last)


MONTHS_SHORT = {
    "fr": ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."],
    "nl": ["jan.", "feb.", "mrt.", "apr.", "mei", "jun.", "jul.", "aug.", "sep.", "okt.", "nov.", "dec."],
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sept", "Oct", "Nov", "Dec"],
}


def span_short(t, lang, start, end):
    """Dates courtes, l'année une seule fois en fin : « 30 nov. au 4 déc. 2026 », « 30 Nov to 4 Dec 2026 »,
    « 28 déc. 2026 au 1er janv. 2027 » quand l'année change (module de réservation, une date par ligne)."""
    a, b = d(start), d(end)
    months = MONTHS_SHORT.get(lang) or MONTHS_SHORT["fr"]
    day = (lambda n: "1er" if n == 1 else str(n)) if lang == "fr" else str
    first = day(a.day)
    if (a.year, a.month) != (b.year, b.month):
        first += " " + months[a.month - 1]
    if a.year != b.year:
        first += " %d" % a.year
    return "%s %s %s %s %d" % (first, t["date_to"], day(b.day), months[b.month - 1], b.year)


def sejours():
    """Les séjours triés par date de début : [{debut, fin, complet}]."""
    rows = load_json(CONTENT / "sejours.json").get("sejours", [])
    return sorted(
        ({"debut": str(r["debut"])[:10], "fin": str(r["fin"])[:10], "complet": bool(r.get("complet"))} for r in rows),
        key=lambda r: r["debut"],
    )


def upcoming(today, open_only=False):
    return [s for s in sejours() if d(s["debut"]) > today and not (open_only and s["complet"])]


def render_next(t, lang, today):
    nxt = upcoming(today, open_only=True)
    return span(t, lang, nxt[0]["debut"], nxt[0]["fin"]) if nxt else t["banner_none"]


def render_next_short(t, lang, today):
    """Même prochain séjour, en dates courtes (30/11 au 4/12) pour le bandeau sur mobile."""
    nxt = upcoming(today, open_only=True)
    if not nxt:
        return t["banner_none"]
    b, e = d(nxt[0]["debut"]), d(nxt[0]["fin"])
    return "%d/%02d %s %d/%02d" % (b.day, b.month, t["date_to"], e.day, e.month)


def render_next3(t, lang, today):
    return "\n".join(
        '<li data-start="%s"><svg class="i" aria-hidden="true"><use href="#i-cal"/></svg><time datetime="%s">%s</time></li>' % (s["debut"], s["debut"], span(t, lang, s["debut"], s["fin"]))
        for s in upcoming(today, open_only=True)[:3]
    )


def render_calendar(t, lang, today, book_page="contact.html?sejour=%s#reserver"):
    """Un groupe par mois, une ligne filetée par séjour ; « complet » remplace le lien de réservation."""
    groups = {}
    for s in upcoming(today):
        a = d(s["debut"])
        groups.setdefault((a.year, a.month), []).append(s)
    out = []
    for (year, month), rows in groups.items():
        lis = []
        for s in rows:
            if s["complet"]:
                action = '<span class="cal__full">%s</span>' % t["cal_full"]
            else:
                action = ('<a class="link" href="%s">%s<span class="visually-hidden"> %s %s</span></a>'
                          % (book_page % s["debut"], t["cal_book"], t["cal_book_sr"], span(t, lang, s["debut"], s["fin"])))
            lis.append('      <li data-start="%s"><time datetime="%s">%s</time>%s</li>'
                       % (s["debut"], s["debut"], span(t, lang, s["debut"], s["fin"], year=False), action))
        out.append(
            '  <div class="cal__month" data-month="%d-%02d">\n'
            '    <h3 class="cal__label">%s <span>%d</span></h3>\n'
            '    <ul class="cal__list">\n%s\n    </ul>\n  </div>'
            % (year, month, t["months"][month - 1].capitalize(), year, "\n".join(lis))
        )
    return "\n".join(out)


def render_options(t, lang, today):
    """Les dates à venir du module de réservation : un bouton radio par séjour, « complet » désactivé.
    Le libellé visible est court et tient sur une ligne (span_short) ; data-label garde la date longue pour le récapitulatif.
    data-start permet au navigateur de retirer lui-même une date passée entre deux builds."""
    out = []
    for s in upcoming(today):
        full = s["complet"]
        out.append(
            '<label class="rsv__date%s" data-start="%s">'
            '<input type="radio" name="sejour" value="%s" data-label="%s"%s required>'
            '<span class="rsv__date-main"><time datetime="%s">%s</time></span>'
            '%s</label>'
            % (" is-full" if full else "", s["debut"], s["debut"],
               htmllib.escape(span(t, lang, s["debut"], s["fin"]), quote=True),
               " disabled" if full else "", s["debut"],
               htmllib.escape(span_short(t, lang, s["debut"], s["fin"]), quote=False),
               ('<span class="rsv__date-year">%s</span>' % t["cal_full"]) if full else "")
        )
    return "\n".join(out)


# ---------- Catalogue des soins ----------

def duree(minutes, lang):
    """fr : « 50 min », « 1h20 », « 3h » · en : « 80 min », « 2 hr 50 » · nl : « 80 min », « 2 u 50 »."""
    m = int(minutes)
    if lang == "fr":
        if m < 60:
            return "%d min" % m
        return "%dh" % (m // 60) + ("%02d" % (m % 60) if m % 60 else "")
    if m < 120:
        return "%d min" % m
    # 4 déc. 2026 : « 2 hr », « 2 hr 50 » en anglais ; « 2 u », « 2 u 30 » en néerlandais (convention du site).
    unit = {"en": "hr", "nl": "u"}[lang]
    return "%d %s" % (m // 60, unit) + (" %02d" % (m % 60) if m % 60 else "")


def prix(value, t, lang):
    if value in (None, ""):
        return t["price_on_request"]
    # 4 déc. 2026 (décision Romuald) : milliers avec un point en FR et en NL (« 2.650 € »), une virgule en EN.
    n = "{:,}".format(int(value)).replace(",", "," if lang == "en" else ".")
    return {"fr": n + "\u00a0€", "en": "€" + n, "nl": "€\u00a0" + n}[lang]


AXES = ["nutrition", "sommeil", "mouvement", "detox", "systeme-nerveux", "psycho-emotionnel", "sens"]


def axes_picker(t, lang):
    """Le sélecteur des 7 axes : la fleur (pétales cliquables) et sept pastilles, sans numéros.
    Les compteurs par axe sont remplis par hoona.js d'après les lignes présentes."""
    e = lambda x: htmllib.escape(str(x), quote=True)
    svg = flower(lang)
    svg = re.sub(r'<a href="approche\.html#axe-([a-z-]+)" aria-label="([^"]+)">',
                 r'<a href="#" role="button" aria-pressed="false" data-axis="\1" aria-label="\2">', svg)
    pills = "".join(
        '<li><button type="button" class="axes__btn" data-axis="%s" aria-pressed="false"><span class="t">%s</span><span class="count" data-axis-count="%s"></span></button></li>'
        % (a, e(t["axes"][a]), a) for a in AXES)
    return (
        '<section class="axes" aria-labelledby="axes-title" data-axes-picker>\n'
        '  <figure class="axes__flower" id="axes-flower">%s</figure>\n'
        '  <div class="axes__pick">\n'
        '    <p class="insert" id="axes-title">%s</p>\n'
        '    <p class="muted">%s</p>\n'
        '    <ul class="axes__list">%s</ul>\n'
        '    <p class="axes__status"><span data-axes-status>%s</span> <button class="link" type="button" data-axes-clear hidden>%s</button></p>\n'
        '    <button class="axes__toggle link" type="button" aria-expanded="false" aria-controls="axes-flower" data-axes-toggle data-show="%s" data-hide="%s">%s</button>\n'
        '  </div>\n</section>'
        % (svg, e(t["axes_pick_title"]), e(t["axes_pick_hint"]), pills, e(t["axes_all"]), e(t["show_all"]),
           e(t["axes_show"]), e(t["axes_hide"]), e(t["axes_show"]))
    )


def axes_tags(item, t, label=False):
    """Les axes d'une prestation ; `label` : précédés de « Axes concernés : » (lignes de soins et de sessions)."""
    e = lambda x: htmllib.escape(str(x), quote=True)
    axes = [a for a in item.get("axes", []) if a in AXES]
    if not axes:
        return ""
    lab = '<span class="axes-label">%s</span>' % e(t["axes_label"]) if label else ""
    if len(axes) == 7:
        return '<span class="axes-tags">%s<span class="axes-tag axes-tag--all">%s</span></span>' % (lab, e(t["axes_all_tag"]))
    return '<span class="axes-tags">%s%s</span>' % (lab, "".join('<span class="axes-tag">%s</span>' % e(t["axes"][a]) for a in axes))


def desc_html(text, lang, page=None):
    """Description d'une prestation : texte échappé, sauf <br> qui reste un retour à la ligne (hydrothérapie du côlon, 26 nov. 2026)."""
    return link_products(htmllib.escape(str(text or ""), quote=True), lang, page).replace("&lt;br&gt;", "<br>")


def desc_plain(text):
    """La même description sans balise, pour les données structurées."""
    return re.sub(r"(<br\s*/?>)+", " ", str(text or ""))


def actions(item, t, lang):
    """Réserver (agenda Acuity, nouvel onglet) ou Nous contacter, puis Pack 5+1 et Abonnement s'ils existent."""
    e = lambda x: htmllib.escape(str(x), quote=True)
    u = item.get("url") or ""
    if u.startswith("mailto:"):
        # Lot 4 : un seul bouton « Nous contacter » qui déplie « Par téléphone » et « Par email » (hoona.js, [data-askpanel]).
        aid = "ask-" + slugify(str(item.get("nom") or "soin"))
        out = ('<div class="askpanel" data-askpanel>'
               '<button class="btn btn--sm btn--line askpanel__btn" type="button" aria-expanded="false" aria-controls="%s">%s'
               '<svg class="i askpanel__chev" aria-hidden="true" viewBox="0 0 16 16"><path d="M3.5 6l4.5 4.5L12.5 6" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg></button>'
               '<div class="askpanel__menu" id="%s" hidden>'
               '<a href="tel:%s" title="%s"><svg class="i" aria-hidden="true"><use href="#i-phone"/></svg>%s</a>'
               '<a href="%s"><svg class="i" aria-hidden="true"><use href="#i-mail"/></svg>%s</a>'
               '</div></div>'
               % (aid, e(t["contact_us"]), aid, e(t["tel_link"]), e(t["tel_label"]), e(t["contact_tel"]), e(u), e(t["contact_mail"])))
    elif u.startswith("http"):
        out = ('<a class="btn btn--sm" href="%s" target="_blank" rel="noopener">%s<span class="visually-hidden">%s%s %s</span></a>'
               % (e(u), e(t["book"]), " : " if lang == "fr" else ": ", e(item.get("nom")), e(t["book_sr"])))
    else:
        out = '<a class="btn btn--sm btn--line" href="contact.html?sujet=soin#reserver">%s</a>' % e(t["contact_us"])
    return out + offer_buttons(item, t, lang)


def offer_buttons(item, t, lang):
    """Les boutons Pack 5+1 et Abonnement, quand la prestation en propose."""
    e = lambda x: htmllib.escape(str(x), quote=True)
    out = ""
    for key, url_key, label, suffix in (("pack", "url_pack", t["pack_label"], ""), ("abo", "url_abo", t["abo_label"], t["per_month"])):
        if item.get(key):
            price = prix(item[key], t, lang) + suffix
            link = item.get(url_key) or ""
            out += ('<a class="btn btn--sm btn--line offer-btn" href="%s" target="_blank" rel="noopener">%s <b>%s</b></a>' % (e(link), e(label), e(price))
                    if link.startswith("http") else '<span class="btn btn--sm btn--line offer-btn is-static">%s <b>%s</b></span>' % (e(label), e(price)))
    return out


# La virgule du logo hoona (symbole #i-virgule du gabarit) marque les soins accessibles après une première consultation.
ICON_VIRGULE = '<svg class="i i--fill i--virgule" aria-hidden="true"><use href="#i-virgule"/></svg>'


def locked(item):
    """Vrai si la prestation se réserve après une première consultation."""
    return bool(item.get("apres_consultation"))


def lock_badge(t):
    return '<span class="badge badge--lock">%s%s</span>' % (ICON_VIRGULE, htmllib.escape(t["after_consult"], quote=False))


def anchor_chips(cats, key, t):
    # Lot 4 : onglets collants. Les rubriques deviennent des onglets texte (a.tab) ; hoona.js pose aria-current sur l'onglet de la rubrique à l'écran.
    # Seuls les deux gabarits de catalogue (soins, sessions) appellent cette fonction.
    e = lambda x: htmllib.escape(str(x), quote=True)
    return "\n      ".join('<a class="tab" href="#%s">%s<span class="count">%d</span></a>' % (e(c["slug"]), e(c["nom"]), len(c.get(key, []))) for c in cats)



def webp_size(rel):
    """Largeur et hauteur d'un WebP (VP8, VP8L ou VP8X) pour les attributs width/height ; (1600, 900) si illisible."""
    try:
        d = (ROOT / rel).read_bytes()[:30]
        k = d[12:16]
        if k == b"VP8 ":
            return int.from_bytes(d[26:28], "little") & 0x3FFF, int.from_bytes(d[28:30], "little") & 0x3FFF
        if k == b"VP8L":
            b = d[21:25]
            return 1 + (((b[1] & 0x3F) << 8) | b[0]), 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
        if k == b"VP8X":
            return 1 + int.from_bytes(d[24:27], "little"), 1 + int.from_bytes(d[27:30], "little")
    except Exception:
        pass
    return 1600, 900

def cat_head(c, note=""):
    """L'en-tête d'une catégorie : bandeau photo avec le titre en réserve et une légende, puis l'intro ; sans photo, titre et intro.
    `note` : une phrase facultative sous l'intro (les soins réservés après consultation)."""
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    note = '      <p class="cat-note">%s%s</p>\n' % (ICON_VIRGULE, e(note)) if note else ""
    if not c.get("image"):
        return '      <h2 id="h-%s">%s</h2>\n      <p class="cat-intro">%s</p>\n%s' % (e(c["slug"]), e(c["nom"]), e(c.get("intro")), note)
    # La photo porte seulement le titre de la rubrique (la légende `image_caption` n'est plus affichée, 17 nov. 2026).
    # `image_position` (facultatif, ex. "center 62%") : point de cadrage quand la photo est recadrée en bandeau.
    pos = ' style="object-position:%s"' % e(c["image_position"]) if c.get("image_position") else ""
    w, h = webp_size(c["image"].lstrip("/"))
    return ('      <figure class="cat-plate"><img src="%s" alt="" width="%d" height="%d" loading="lazy" decoding="async"%s>'
            '<figcaption><h2 id="h-%s">%s</h2></figcaption></figure>\n      <p class="cat-intro">%s</p>\n%s'
            % (e(c["image"].lstrip("/")), w, h, pos, e(c["slug"]), e(c["nom"]), e(c.get("intro")), note))


ICON_CLOCK = '<svg class="i" aria-hidden="true"><use href="#i-clock"/></svg>'
ICON_CAL = '<svg class="i" aria-hidden="true"><use href="#i-cal"/></svg>'


def pill(text, icon="", cls=""):
    return '<span class="row__pill%s">%s%s</span>' % ((" " + cls) if cls else "", icon, htmllib.escape(str(text), quote=False))


def price_span(value, t, lang):
    """Le prix en gras, ou « sur demande » en pastille quand il n'y a pas de prix."""
    if value in (None, ""):
        return '<span class="row__price row__price--ask">%s</span>' % htmllib.escape(t["price_on_request"], quote=False)
    return '<span class="row__price">%s</span>' % prix(value, t, lang)


_PRODUCT_LINKS = {}

def product_links(lang):
    """[(alias, page)] des prestations qui ont une page dédiée (clé `page`, alias facultatifs), du plus long au plus court."""
    if lang not in _PRODUCT_LINKS:
        out = []
        for kind in ("soins", "sessions"):
            for i in catalogue_items(kind, lang).values():
                if i.get("page"):
                    for a in [i["nom"]] + list(i.get("alias", [])):
                        out.append((a, i["page"]))
        _PRODUCT_LINKS[lang] = sorted(out, key=lambda x: -len(x[0]))
    return _PRODUCT_LINKS[lang]


def link_products(text, lang, skip_page=None):
    """Relie la première mention d'une prestation à sa page dédiée. `text` est déjà échappé."""
    done = set()
    for alias, page in product_links(lang):
        if page == skip_page or page in done or "<a " in text and alias in re.sub(r"<a [^>]*>.*?</a>", "", text, flags=re.S) is False:
            continue
        m = re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(alias), text)
        if m:
            text = text[:m.start()] + '<a href="%s">%s</a>' % (page, alias) + text[m.end():]
            done.add(page)
    return text


def row_title(i, e):
    """Le nom de la prestation, relié à sa page dédiée quand elle existe."""
    if i.get("page"):
        nom = e(i.get("nom")); head, _, last = nom.rpartition(" ")
        return '<a class="row__link" href="%s">%s<span class="nowrap">%s<svg class="i" aria-hidden="true"><use href="#i-arrow"/></svg></span></a>' % (e(i["page"]), head + " " if head else "", last)
    return e(i.get("nom"))


def soin_row(i, t, lang):
    """Une ligne de soin ; les soins réservés après consultation portent un badge (la virgule hoona) à côté de la durée,
    visible même replié sur mobile, et se réservent directement comme les autres."""
    e = lambda x: htmllib.escape(str(x or ""), quote=False)
    lock = locked(i)
    # Les anciens noms et mots-clés (`alias`) restent trouvables par la recherche locale (data-alias, lu par hoona.js).
    alias = ' data-alias="%s"' % htmllib.escape(" ".join(i["alias"]), quote=True) if i.get("alias") else ""
    # row--fold : sur mobile la ligne se replie sur titre, durée et prix (hoona.js, « Lignes de catalogue repliables »)
    return ('        <div class="row row--soin row--fold item%s" data-axes="%s"%s><span class="row__title">%s</span>'
            '<span class="row__desc">%s%s</span><span class="row__meta">%s</span>%s'
            '<span class="row__act">%s</span></div>'
            % (" row--locked" if lock else "", " ".join(a for a in i.get("axes", []) if a in AXES), alias, row_title(i, e),
               desc_html(i.get("description"), lang, i.get("page")), axes_tags(i, t, label=True),
               pill(duree(i.get("duree", 0), lang), ICON_CLOCK) + (lock_badge(t) if lock else ""), price_span(i.get("prix"), t, lang),
               actions(i, t, lang)))


def session_row(i, t, lang):
    """Une ligne de session ; repliée sur mobile comme les soins, la durée et les horaires restent visibles."""
    e = lambda x: htmllib.escape(str(x or ""), quote=False)
    when = horaire(i, t, lang)
    pills = pill(duree(i.get("duree", 0), lang), ICON_CLOCK) + "".join(pill(w, ICON_CAL, "row__pill--when") for w in when.split(" · "))
    return ('        <div class="row row--soin row--fold item" id="s-%s" data-axes="%s"><span class="row__title">%s</span>'
            '<span class="row__desc">%s%s</span><span class="row__meta">%s</span>%s'
            '<span class="row__act">%s</span></div>'
            % (slugify(i.get("nom", "")), " ".join(a for a in i.get("axes", []) if a in AXES), row_title(i, e), desc_html(i.get("description"), lang, i.get("page")),
               axes_tags(i, t, label=True), pills, price_span(i.get("prix"), t, lang), actions(i, t, lang)))


def catalogue_items(kind, lang):
    """Toutes les prestations (soins) ou sessions d'une langue, indexées par nom."""
    path = CONTENT / kind / ("%s.json" % lang)
    if not path.exists():
        return {}
    out = {}
    for c in load_json(path).get("categories", []):
        for i in c.get("prestations" if kind == "soins" else "sessions", []):
            out[i.get("nom", "")] = i
    return out


def parcours_html(c, parcours, t, lang, arts):
    """La page d'un parcours : signaux, étapes conseillées, soins et sessions recommandés, Journal, autres parcours."""
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    soins, sessions = catalogue_items("soins", lang), catalogue_items("sessions", lang)
    missing = [n for n in c.get("soins", []) + c.get("sessions", []) if n not in soins and n not in sessions]
    if missing:
        print("⚠ parcours %s : introuvable dans les catalogues %s" % (c["slug"], missing))
    rows_soins = "\n".join(soin_row(soins[n], t, lang) for n in c.get("soins", []) if n in soins)
    # Lot 5 : les soins réservés après une première consultation, sur les axes du parcours (six au plus), listés à part dans le repli.
    paxes = set(c.get("axes", []))
    lock_items = [i for i in soins.values() if locked(i) and (not paxes or paxes & set(i.get("axes", [])))][:6]
    rows_locked = "\n".join(soin_row(i, t, lang) for i in lock_items)
    rows_sessions = "\n".join(session_row(sessions[n], t, lang) for n in c.get("sessions", []) if n in sessions)
    # Bouton d'en-tête : l'étape marquée "principal", sinon la première.
    first = next((s for s in c["etapes"] if s.get("principal")), c["etapes"][0])
    # Le parcours se lit en trois notions (phase : point / experimenter / immerger), sans numéros.
    # Les cartes S'immerger et Expérimenter portent déjà un bouton vers la formule (journée, séjour) : leur texte
    # ne relie pas les prestations citées, pour ne pas mettre deux liens concurrents dans la même carte.
    # Le champ "liens" (true ou false) d'une étape force le choix.
    def step_card(s):
        texte = e(s["texte"])
        if s.get("liens", (s.get("phase") or "experimenter") not in ("experimenter", "immerger")):
            texte = link_products(texte, lang)
        return ('        <li class="path-step"><h4>%s</h4><p>%s</p>'
                '<p class="path-step__go"><a class="btn btn--sm" href="%s">%s</a>%s</p></li>'
                % (e(s["titre"]), texte, e(s["url"]), e(s["label"]),
                   ('<span class="path-step__price">%s</span>' % e(s["prix"])) if s.get("prix") else ""))
    groups = []
    for s in c["etapes"]:
        ph = s.get("phase") or "experimenter"
        if ph not in ("point", "experimenter", "immerger"):
            print("⚠ parcours %s : phase inconnue « %s »" % (c["slug"], ph)); ph = "experimenter"
        if groups and groups[-1][0] == ph:
            groups[-1][1].append(s)
        else:
            groups.append((ph, [s]))
    steps = "\n".join(
        '      <li class="path-phase" style="--n:%d"><h3 class="path-phase__name">%s<span class="path-phase__sub">%s</span></h3>\n'
        '      <ul class="path-steps">\n%s\n      </ul></li>'
        % (len(ss), e(t["phase_" + ph]), e(t["phase_" + ph + "_sub"]), "\n".join(step_card(s) for s in ss))
        for ph, ss in groups)
    path_cols = len(c["etapes"])
    by_slug = {a["slug"]: a for a in arts}
    posts = [by_slug[s] for s in c.get("journal", []) if s in by_slug][:3]
    journal = ('<section class="section section--tight" aria-labelledby="cj-title">\n  <div class="wrap">\n'
               '    <h2 id="cj-title" style="font-size:var(--text-xl);margin-bottom:var(--space-lg)">%s</h2>\n'
               '    <div class="posts posts--3">\n%s\n    </div>\n  </div>\n</section>\n'
               % (e(t["parcours_journal"]), "\n".join(post_card(a, t, lang, level=3) for a in posts))) if posts else ""
    others = "\n".join(
        '      <a class="chemin-card" href="parcours-%s.html"><img src="%s" alt="" loading="lazy" decoding="async">'
        '<span class="chemin-card__body"><span class="chemin-card__title">%s</span></span></a>'
        % (e(o["slug"]), e(o["image"]), e(o["titre"])) for o in parcours if o["slug"] != c["slug"])
    signals = "\n".join("      <li>%s</li>" % e(s) for s in c.get("signaux", []))
    return (
        '<header class="wrap page-head">\n'
        '  <ol class="crumbs" aria-label="%(crumbs)s"><li><a href="index.html">%(home)s</a></li><li><a href="index.html#parcours">%(kicker_all)s</a></li><li><span aria-current="page">%(nom)s</span></li></ol>\n'
        '  <h1>%(titre)s</h1>\n'
        '  <p class="chapeau">%(chapeau)s</p>\n'
        '  <div class="actions"><a class="btn" href="%(first_url)s">%(first_label)s</a></div>\n'
        '</header>\n'
        '<figure class="plate plate--short reveal reveal--scale"><img src="%(image)s" alt="%(image_alt)s" width="1600" height="1000" loading="eager" decoding="async"%(image_pos)s></figure>\n'
        '<section class="section section--tight" aria-labelledby="cs-title">\n  <div class="wrap doc">\n'
        '    <div><h2 id="cs-title" style="font-size:var(--text-xl)">%(signals_title)s</h2></div>\n'
        '    <ul class="signals">\n%(signals)s\n    </ul>\n  </div>\n</section>\n'
        '<section class="section" aria-labelledby="cp-title">\n  <div class="wrap">\n'
        '    <div class="stack" style="margin-bottom:var(--space-xl)"><p class="insert">%(path_kicker)s</p><h2 id="cp-title">%(path_title)s</h2><p class="muted measure">%(path_intro)s</p></div>\n'
        '    <ol class="path-phases" style="--cols:%(path_cols)d">\n%(steps)s\n    </ol>\n  </div>\n</section>\n'
        '<section class="section section--deep" aria-labelledby="cr-title">\n  <div class="wrap">\n'
        '    <details class="reco" id="a-la-carte">\n'
        '      <summary><span class="reco__txt"><span class="insert">%(reco_kicker)s</span><span class="reco__title" id="cr-title">%(reco_fold)s</span></span><svg class="i reco__chev" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></summary>\n'
        '      <div class="reco__body">\n'
        '        <p class="muted measure">%(reco_intro)s</p>\n'
        '        <div class="rows rows--compact">\n%(rows_soins)s\n    </div>\n'
        '%(sessions_block)s'
        '%(locked_block)s'
        '        <p class="actions" style="margin-top:var(--space-lg)"><a class="btn btn--line" href="soins.html">%(all_soins)s</a><a class="link" href="sessions.html">%(all_sessions)s</a></p>\n'
        '      </div>\n    </details>\n'
        '  </div>\n</section>\n'
        '%(journal)s'
        '<section class="section section--tight" aria-labelledby="cc-title">\n  <div class="wrap"><aside class="post__cta">\n'
        '    <p class="insert" id="cc-title">%(cta_kicker)s</p>\n    <p>%(cta_text)s</p>\n'
        '    <p class="actions"><a class="btn" href="echange-decouverte.html">%(call)s</a></p>\n'
        '  </aside></div>\n</section>\n'
        '<section class="section section--tight" aria-labelledby="co-title">\n  <div class="wrap">\n'
        '    <h2 id="co-title" style="font-size:var(--text-xl);margin-bottom:var(--space-lg)">%(others_title)s</h2>\n'
        '    <div class="chemins-nav">\n%(others)s\n    </div>\n  </div>\n</section>\n'
        % {
            "crumbs": e(t["crumbs"]), "home": e(t["m_home"]), "kicker_all": e(t["parcours_all"]), "nom": e(c["nom"]),
            "kicker": e(t["parcours_kicker"]), "num": e(c["num"]), "titre": e(c["titre"]), "chapeau": e(c["chapeau"]),
            "first_url": e(first["url"]), "first_label": e(first["label"]), "call": e(t["m_call"]),
            "image": e(c["image"].lstrip("/")), "image_alt": e(c.get("image_alt")), "image_caption": e(c.get("image_caption")),
            "image_pos": (' style="object-position:%s"' % e(c["image_position"])) if c.get("image_position") else "",
            "signals_title": e(t["parcours_signals"]), "signals": signals,
            "path_kicker": e(t["parcours_path_kicker"]), "path_title": e(t["parcours_path_title"]), "path_intro": e(t["parcours_path_intro"]), "steps": steps, "path_cols": path_cols,
            "reco_kicker": e(t["parcours_reco_kicker"]), "reco_title": e(t["parcours_reco_title"]), "reco_intro": e(t["parcours_reco_intro"]), "rows_soins": rows_soins, "reco_fold": e(t["parcours_reco_fold"]),
            "locked_block": ('        <h3 class="chemin-sub">%s</h3>\n        <p class="muted measure">%s</p>\n        <div class="rows rows--compact">\n%s\n    </div>\n' % (e(t["locked_heading"]), e(t["locked_text"]), rows_locked)) if rows_locked else "",
            "sessions_block": ('    <h3 class="chemin-sub">%s</h3>\n    <div class="rows rows--compact">\n%s\n    </div>\n' % (e(t["parcours_sessions"]), rows_sessions)) if rows_sessions else "",
            "all_soins": e(t["parcours_all_soins"]), "all_sessions": e(t["parcours_all_sessions"]), "journal": journal,
            "cta_kicker": e(t["parcours_cta_kicker"]), "cta_text": e(t["parcours_cta_text"]), "others_title": e(t["parcours_others"]), "others": others,
        }
    )


def strip_tips(x):
    """Le texte d'une séance sans les crochets [[…]] qui marquent les infobulles."""
    return re.sub(r"\[\[|\]\]", "", x)


def render_journees(t, lang):
    """Les journées et demi-journées, depuis content/journees/<langue>.json : chaque ligne a son bouton Réserver
    (lien direct vers le produit Acuity de la formule, relevé le 9 déc. 2026)."""
    path = CONTENT / "journees" / ("%s.json" % lang)
    if not path.exists():
        return {}
    e = lambda x: htmllib.escape(str(x or ""), quote=False)
    def inclus(i):
        # « Inclus : soin · soin · … » sur sa propre ligne, les soins qui ont une page sont reliés
        if not i.get("inclus"):
            return ""
        return '<span class="row__inclus">%s %s</span>' % (e(t["included"]), link_products(" · ".join(e(strip_tips(x)) for x in i["inclus"]), lang))
    out = {}
    for c in load_json(path).get("categories", []):
        demi = c["slug"] == "demi-journees"
        # id par ligne (demi-<thème> / journee-<thème>), pour que les pages parcours y renvoient ; repliée sur mobile (row--fold)
        rows = "\n".join(
            '        <div class="row row--soin row--fold" id="%s-%s"><span class="row__title">%s</span><span class="row__desc">%s%s</span><span class="row__meta">%s</span>'
            '%s<span class="row__act">%s</span></div>'
            % ("demi" if demi else "journee", slugify(i.get("nom", "")), e(i.get("nom")), link_products(e(i.get("description")), lang), inclus(i),
               pill(i["duree_txt"], ICON_CLOCK) if i.get("duree_txt") else "", price_span(i.get("prix"), t, lang), actions(i, t, lang))
            for i in c.get("prestations", []))
        key = "DEMI" if demi else "COMPLETES"
        out["{{JOURNEES_%s}}" % key] = '<div class="rows rows--compact">\n%s\n    </div>' % rows
        prix = [i["prix"] for i in c.get("prestations", []) if isinstance(i.get("prix"), (int, float))]
        if prix:
            out["{{JOURNEES_%s_PRIX}}" % key] = {"fr": "%d à %d\u00a0€", "nl": "€\u00a0%d tot €\u00a0%d", "en": "€%d to €%d"}[lang] % (min(prix), max(prix))
    # Présentation par thème (page Journées) : le nom du thème, puis la demi-journée avec son contenu
    # et la journée avec ce qu'elle ajoute (champ en_plus, note facultative quand une séance change).
    cats = load_json(path).get("categories", [])
    demi_list = next((c for c in cats if c["slug"] == "demi-journees"), {}).get("prestations", [])
    jour_map = {i.get("nom"): i for c in cats if c["slug"] == "journees" for i in c.get("prestations", [])}
    # Séances nommées comme sur la page Soins ([[Nom]] dans le JSON) : le nom ouvre sa description,
    # en infobulle sur ordinateur, en case dépliée sous la ligne sur mobile (hoona.js, « Infobulles des programmes »).
    soins_desc = {}
    sp = CONTENT / "soins" / ("%s.json" % lang)
    if sp.exists():
        for sc in load_json(sp).get("categories", []):
            for si in sc.get("prestations", []):
                soins_desc[si["nom"]] = re.sub(r"<br\s*/?>.*", "", si.get("description", ""), flags=re.S).strip()
    # Séances sans fiche sur la page Soins (Papimi) : leur description vit dans le JSON des journées.
    soins_desc.update(load_json(path).get("descriptions", {}))
    tip_n = [0]
    def tip(nom):
        desc = soins_desc.get(nom)
        if not desc:
            return e(nom)
        tip_n[0] += 1
        tid = "tip-%d" % tip_n[0]
        return ('<span class="tip"><span class="tip__btn" role="button" tabindex="0" aria-expanded="false" aria-describedby="%s">%s</span>'
                '<span class="tip__box" id="%s" role="tooltip">%s</span></span>' % (tid, e(nom), tid, e(desc)))
    def tips(x):
        return "".join(tip(part[2:-2]) if part.startswith("[[") else e(part) for part in re.split(r"(\[\[[^\]]+\]\])", x))
    def formule(i, label, lead, items, note, jour):
        li = "".join("<li>%s</li>" % tips(x) for x in items)
        return ('<article class="formule%s" id="%s-%s"><header class="formule__head"><p class="formule__label">%s</p>%s</header>'
                '%s<ul class="formule__list">%s</ul>%s'
                '<footer class="formule__foot">%s%s</footer></article>'
                % (" formule--jour" if jour else "", "journee" if jour else "demi", slugify(i.get("nom", "")), e(label),
                   pill(i["duree_txt"], ICON_CLOCK) if i.get("duree_txt") else "",
                   '<p class="formule__lead">%s</p>' % e(lead) if lead else "", li,
                   '<p class="formule__note">%s</p>' % e(note) if note else "", price_span(i.get("prix"), t, lang), actions(i, t, lang)))
    themes = []
    for d in demi_list:
        j = jour_map.get(d.get("nom"))
        if not j:
            continue
        themes.append('      <div class="theme" id="theme-%s"><div class="theme__intro"><h3 class="theme__title">%s</h3><p class="muted">%s</p></div><div class="theme__formules">%s%s</div></div>'
                      % (slugify(d["nom"]), e(d["nom"]), link_products(e(d.get("description")), lang),
                         formule(d, t["jt_demi"], t["jt_demi_lead"], d.get("inclus", []), d.get("note", ""), False),
                         formule(j, t["jt_jour"], t["jt_jour_lead"], j.get("en_plus") or j.get("inclus", []), j.get("note", ""), True)))
    out["{{JOURNEES_THEMES}}"] = '<div class="themes">\n%s\n    </div>' % "\n".join(themes)
    return out


def render_temoignages(t, lang):
    """Avis Google et témoignages vidéo, depuis content/temoignages/<langue>.json."""
    path = CONTENT / "temoignages" / ("%s.json" % lang)
    if not path.exists():
        return {}
    d = load_json(path)
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    def quote_card(a):
        who = e(a["auteur"]) + ('<span class="quote__fmt">, %s</span>' % e(a["format"]) if a.get("format") else "")
        pic = ('<img class="quote__pic" src="%s" width="96" height="96" alt="" loading="lazy" decoding="async">' % e(a["photo"])
               if a.get("photo") else '<span class="quote__pic quote__pic--none" aria-hidden="true">%s</span>' % e(a["auteur"][:1]))
        if a.get("url"):
            footer = ('<a class="quote__who" href="%s" target="_blank" rel="noopener" title="%s">%s<span class="quote__name">%s</span>'
                      '<svg class="i quote__ext" aria-hidden="true"><use href="#i-arrow"/></svg><span class="visually-hidden"> (%s)</span></a>'
                      % (e(a["url"]), e(t["quote_link"]), pic, who, e(t["quote_link"])))
        else:
            footer = '<span class="quote__who">%s<span class="quote__name">%s</span></span>' % (pic, who)
        return '      <blockquote class="quote">\n        <p>%s</p>\n        <footer>%s</footer>\n      </blockquote>' % (e(a["texte"]), footer)
    def bar(kicker, prev, nxt):
        """Intitulé de la bande et flèches précédent / suivant (hoona.js, « Bande d'avis », les affiche quand la bande déborde)."""
        return ('<div class="quotes__bar"><p class="insert vt-kicker">%s</p><div class="quotes__nav">'
                '<button type="button" data-prev aria-label="%s"><svg class="i" aria-hidden="true"><use href="#i-arrow"/></svg></button>'
                '<button type="button" data-next aria-label="%s"><svg class="i" aria-hidden="true"><use href="#i-arrow"/></svg></button></div></div>\n'
                % (e(kicker), e(prev), e(nxt)))
    def quotes(items):
        if not items:
            return ""
        nav = bar(t["temoin_google_kicker"], t["quotes_prev"], t["quotes_next"])
        return '<div class="quotes-wrap" data-quotes>\n    ' + nav + '    <div class="quotes" data-stagger>\n' + "\n".join(
            quote_card(a) for a in items) + "\n    </div>\n    </div>"
    def video_block(videos):
        """Témoignages vidéo : même bande que les avis (flèches, carte suivante amorcée sur mobile)."""
        if not videos:
            return ""
        return ('<div class="quotes-wrap vt-wrap" data-quotes>\n    ' + bar(t["temoin_video"], t["vt_prev"], t["vt_next"])
                + '    <div class="vt-grid" data-stagger>\n' + "\n".join(
            '      <figure class="vt"><button class="vt__play" type="button" data-video="%s" aria-label="%s %s">'
            '<img src="%s" alt="" width="540" height="960" loading="lazy" decoding="async"><span class="vt__icon" aria-hidden="true"></span>%s</button>'
            '<figcaption>%s%s</figcaption></figure>'
            % (e(x["fichier"].lstrip("/")), e(t["temoin_play"]), e(x["auteur"]), e(x["affiche"].lstrip("/")),
               ('<span class="vt__dur">%s</span>' % e(x["duree"])) if x.get("duree") else "",
               e(x["auteur"]), (", " + e(x["format"])) if x.get("format") else "") for x in videos) + "\n    </div>\n    </div>")
    videos = d.get("videos", [])
    # Pastille Google : la même partout (accueil, séjours), note, nombre d'avis et lien vers tous les avis.
    link = ('<a class="avis__google" href="%s" target="_blank" rel="noopener"><span class="avis__stars" aria-hidden="true">★★★★★</span>'
            '<strong>%s %s</strong><span>%s %s <svg class="i" aria-hidden="true"><use href="#i-arrow"/></svg></span></a>'
            % (e(d.get("google_url", "")), e(d.get("google_note", "")), e(t["temoin_on_google"]), e(d.get("google_nombre", "")), e(t["temoin_reviews"])))
    return {"{{AVIS_GOOGLE}}": quotes(d.get("google", [])), "{{AVIS_SEJOUR}}": quotes([a for a in d.get("google", []) if a.get("sejour")]),
            "{{TEMOIGNAGES_VIDEO}}": video_block([x for x in videos if x.get("accueil")]),
            "{{TEMOIGNAGES_VIDEO_SEJOUR}}": video_block([x for x in videos if x.get("sejour")]), "{{AVIS_GOOGLE_LINK}}": link}


def render_soins(t, lang):
    """Sommaire par catégorie, compteur et groupes de la page Soins, depuis content/soins/<langue>.json.
    Chaque ligne porte ses axes (data-axes), ses étiquettes et ses boutons de réservation."""
    path = CONTENT / "soins" / ("%s.json" % lang)
    if not path.exists():
        return {}
    cats = load_json(path).get("categories", [])
    e = lambda x: htmllib.escape(str(x or ""), quote=False)
    total = sum(len(c.get("prestations", [])) for c in cats)
    # Dans chaque catégorie, les soins ouverts à tous d'abord ; les soins réservés après une première consultation
    # suivent dans un accordéon fermé « Déjà venu·e chez hoona ? » qui en explique l'accès (17 nov. 2026).
    groups = []
    for c in cats:
        items = c.get("prestations", [])
        open_items, locked_items = [i for i in items if not locked(i)], [i for i in items if locked(i)]
        body = ('      <div class="rows rows--compact">\n%s\n      </div>\n' % "\n".join(soin_row(i, t, lang) for i in open_items)) if open_items else ""
        if locked_items:
            body += ('      <details class="cat-locked" id="%(s)s-deja">\n'
                     '        <summary>%(icon)s<span class="cat-locked__title">%(h)s</span><span class="cat-locked__count" data-locked-count>%(n)d</span></summary>\n'
                     '        <p class="cat-locked__text">%(txt)s %(lead)s <a href="%(url)s">%(cta)s</a>.</p>\n'
                     '        <div class="rows rows--compact">\n%(r)s\n        </div>\n      </details>\n'
                     % {"s": e(c["slug"]), "icon": ICON_VIRGULE, "h": e(t["locked_heading"]), "n": len(locked_items),
                        "txt": e(t["locked_text"]), "lead": e(t["locked_lead"]), "url": htmllib.escape(t["url_consultation"], quote=True),
                        "cta": e(t["locked_cta"]), "r": "\n".join(soin_row(i, t, lang) for i in locked_items)})
        groups.append(
            '    <section class="cat-group" data-cat="%(s)s" id="%(s)s" aria-labelledby="h-%(s)s">\n%(h)s%(b)s    </section>'
            % {"s": e(c["slug"]), "h": cat_head(c), "b": body}
        )
    return {
        "{{SOINS_FILTERS}}": anchor_chips(cats, "prestations", t),
        "{{SOINS_STATUS}}": "%d %s" % (total, t["js"]["many"] if total > 1 else t["js"]["one"]),
        "{{SOINS_GROUPS}}": "\n\n".join(groups),
        "{{AXES_PICKER}}": axes_picker(t, lang),
        "{{SOINS_JSONLD}}": soins_jsonld(cats, t, lang),
    }


def horaire(item, t, lang):
    slots = item.get("horaire") or []
    if not slots:
        return t["on_request"]
    def heure(h):
        if lang != "fr":
            return h
        hh, mm = h.split(":")
        return "%sh%s" % (int(hh), "" if mm == "00" else mm)
    return " · ".join("%s %s" % (t["jours"].get(x["jour"], x["jour"]), heure(x["heure"])) for x in slots)


def render_week(cats, t, lang, href_prefix=""):
    """L'agenda de la semaine, calculé depuis les horaires des sessions : chaque créneau mène à sa ligne réservable."""
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    days, on_request = {}, []
    for c in cats:
        for i in c.get("sessions", []):
            sid, label = "s-" + slugify(i.get("nom", "")), i.get("nom", "").split(",")[0]
            if not i.get("horaire"):
                on_request.append((label, sid))
                continue
            for x in i["horaire"]:
                h, m = (int(v) for v in x["heure"].split(":"))
                end = h * 60 + m + int(i.get("duree") or 60)
                days.setdefault(x["jour"], []).append((h * 60 + m, label, sid, "%d:%02d-%d:%02d" % (h, m, end // 60, end % 60), i.get("note", "")))
    out = []
    for jour in ("lun", "mar", "mer", "jeu", "ven", "sam", "dim"):
        if jour not in days:
            continue
        lis = "\n".join('          <li><a href="%s#%s">%s%s</a><time>%s</time></li>'
                        % (href_prefix, sid, e(label), ' <span class="note">%s</span>' % e(note) if note else "", when)
                        for _, label, sid, when, note in sorted(days[jour]))
        out.append('      <div class="day">\n        <h3 class="day__name">%s</h3>\n        <ul class="day__slots">\n%s\n        </ul>\n      </div>'
                   % (e(t["jours"][jour].capitalize()), lis))
    html = '    <div class="week">\n%s\n    </div>' % "\n".join(out)
    if on_request:
        html += '\n    <p class="week__note muted">%s%s%s</p>' % (
            e(t["on_request"][:1].upper() + t["on_request"][1:]), " : " if lang == "fr" else ": ", ", ".join('<a href="%s#%s">%s</a>' % (href_prefix, sid, e(label)) for label, sid in on_request))
    return html


def render_sessions(t, lang, today):
    """Les sessions collectives réservables, depuis content/sessions/<langue>.json : horaire sous le nom,
    prix de la session, Pack 5+1 et Abonnement."""
    path = CONTENT / "sessions" / ("%s.json" % lang)
    if not path.exists():
        return {}
    cats = load_json(path).get("categories", [])
    e = lambda x: htmllib.escape(str(x or ""), quote=False)
    total = sum(len(c.get("sessions", [])) for c in cats)
    groups = []
    for c in cats:
        rows = "\n".join(session_row(i, t, lang) for i in c.get("sessions", []))
        groups.append(
            '    <section class="cat-group" data-cat="%(s)s" id="%(s)s" aria-labelledby="h-%(s)s">\n%(h)s'
            '      <div class="rows rows--compact">\n%(r)s\n      </div>\n    </section>'
            % {"s": e(c["slug"]), "h": cat_head(c), "r": rows}
        )
    return {
        "{{SESSIONS_FILTERS}}": anchor_chips(cats, "sessions", t),
        "{{SESSIONS_STATUS}}": "%d %s" % (total, t["js"]["session_many"] if total > 1 else t["js"]["session_one"]),
        "{{SESSIONS_GROUPS}}": "\n\n".join(groups),
        "{{SESSIONS_JSONLD}}": sessions_jsonld(cats, t, lang, today),
        "{{SESSIONS_WEEK}}": render_week(cats, t, lang),
    }


# ---------- Données structurées des catalogues ----------

ORG = {"@type": "HealthAndBeautyBusiness", "name": "hoona", "url": SITE_URL + "/",
       "address": {"@type": "PostalAddress", "streetAddress": "Elisabethlaan 6", "postalCode": "3080", "addressLocality": "Tervuren", "addressCountry": "BE"}}
PLACE = {"@type": "Place", "name": "hoona", "address": ORG["address"]}
TZ = ZoneInfo("Europe/Brussels")
DOW = {"lun": 0, "mar": 1, "mer": 2, "jeu": 3, "ven": 4, "sam": 5, "dim": 6}
SCHEMA_DAY = {"lun": "Monday", "mar": "Tuesday", "mer": "Wednesday", "jeu": "Thursday", "ven": "Friday", "sam": "Saturday", "dim": "Sunday"}


def jsonld(obj):
    return '<script type="application/ld+json">\n%s\n</script>' % json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def offer(price, url, lang, page):
    o = {"@type": "Offer", "price": int(price), "priceCurrency": "EUR", "availability": "https://schema.org/InStock"}
    o["url"] = url if (url or "").startswith("http") else "%s/%s/%s.html" % (SITE_URL, lang, page)
    return o


def soins_jsonld(cats, t, lang):
    items = []
    for c in cats:
        for i in c.get("prestations", []):
            if i.get("prix") in (None, ""):
                continue
            svc = {"@type": "Service", "name": i.get("nom"), "description": desc_plain(i.get("description")), "provider": ORG,
                   "serviceType": c.get("nom"), "offers": [offer(i["prix"], i.get("url"), lang, "soins")]}
            if i.get("pack"):
                svc["offers"].append(dict(offer(i["pack"], i.get("url_pack"), lang, "soins"), name=t["pack_label"]))
            items.append(svc)
    return jsonld({"@context": "https://schema.org", "@type": "ItemList", "name": t["m_soins"], "numberOfItems": len(items),
                   "itemListElement": [{"@type": "ListItem", "position": n + 1, "item": it} for n, it in enumerate(items)]})


def sessions_jsonld(cats, t, lang, today):
    """Un Event par session hebdomadaire, daté de sa prochaine occurrence, avec son horaire récurrent."""
    items = []
    for c in cats:
        for i in c.get("sessions", []):
            if not i.get("horaire"):
                continue
            slot = min(i["horaire"], key=lambda x: ((DOW.get(x["jour"], 0) - today.weekday()) % 7, x["heure"]))
            delta = (DOW.get(slot["jour"], 0) - today.weekday()) % 7
            h, m = (int(x) for x in slot["heure"].split(":"))
            start = dt.datetime.combine(today + dt.timedelta(days=delta), dt.time(h, m), tzinfo=TZ)
            end = start + dt.timedelta(minutes=int(i.get("duree") or 60))
            ev = {"@type": "Event", "name": i.get("nom"), "description": i.get("description") or "",
                  "startDate": start.isoformat(), "endDate": end.isoformat(),
                  "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "eventStatus": "https://schema.org/EventScheduled",
                  "location": PLACE, "organizer": ORG, "inLanguage": ["fr", "en"],
                  "eventSchedule": [{"@type": "Schedule", "repeatFrequency": "P1W", "byDay": "https://schema.org/" + SCHEMA_DAY.get(x["jour"], "Monday"),
                                     "startTime": x["heure"] if len(x["heure"]) == 5 else "0" + x["heure"], "scheduleTimezone": "Europe/Brussels"} for x in i["horaire"]]}
            if i.get("prix") not in (None, ""):
                ev["offers"] = [offer(i["prix"], i.get("url"), lang, "sessions")]
                if i.get("pack"):
                    ev["offers"].append(dict(offer(i["pack"], i.get("url_pack"), lang, "sessions"), name=t["pack_label"]))
                if i.get("abo"):
                    ev["offers"].append(dict(offer(i["abo"], i.get("url_abo"), lang, "sessions"), name=t["abo_label"]))
            items.append(ev)
    return jsonld({"@context": "https://schema.org", "@type": "ItemList", "name": t["m_sessions"], "numberOfItems": len(items),
                   "itemListElement": [{"@type": "ListItem", "position": n + 1, "item": it} for n, it in enumerate(items)]})


# ---------- Journal ----------

JOURNAL = CONTENT / "journal"


def slugify(s):
    s = unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", s)).strip("-")


def parse_md_front_matter(text):
    """En-tête YAML minimal : `clé: valeur`, listes `[a, b]` ou `- a` sur les lignes suivantes."""
    meta, key = {}, None
    m = re.match(r"\s*---[ \t]*\n(.*?)\n---[ \t]*\n", text, re.S)
    if not m:
        return meta, text
    for line in m.group(1).splitlines():
        if re.match(r"^\s+-\s+", line) and key:
            meta[key] = (meta[key] if isinstance(meta[key], list) else []) + [line.split("-", 1)[1].strip().strip("'\"")]
        elif ":" in line and not line.startswith(" "):
            key, v = line.split(":", 1)
            key, v = key.strip().lower(), v.strip()
            if v.startswith("[") and v.endswith("]"):
                v = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
            else:
                v = v.strip("'\"")
            meta[key] = v
    return meta, text[m.end():]


def md_inline(s):
    s = htmllib.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


def md_to_html(md):
    """Markdown réduit : titres ##/###, paragraphes, listes, citations (dernière ligne `-- Auteur`), images, liens, gras, italique."""
    out, para, lines, i = [], [], md.replace("\r\n", "\n").split("\n"), 0
    bullet = re.compile(r"^([-*]|\d+[.)])\s+(.*)")

    def flush():
        if para:
            out.append("<p>%s</p>" % md_inline(" ".join(x.strip() for x in para)))
            del para[:]

    while i < len(lines):
        s = lines[i].strip()
        if not s:
            flush(); i += 1; continue
        m = re.match(r"^(#{2,4})\s+(.*)", s)
        if m:
            flush()
            lvl, txt = len(m.group(1)), m.group(2).strip()
            out.append('<h%d id="%s">%s</h%d>' % (lvl, slugify(txt), md_inline(txt), lvl)); i += 1; continue
        m = re.match(r'^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)$', s)
        if m:
            flush()
            cap = "<figcaption>%s</figcaption>" % md_inline(m.group(3)) if m.group(3) else ""
            out.append('<figure><img src="%s" alt="%s" loading="lazy" decoding="async">%s</figure>'
                       % (m.group(2), htmllib.escape(m.group(1), quote=True), cap)); i += 1; continue
        if s.startswith(">"):
            flush()
            q = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q.append(lines[i].strip()[1:].strip()); i += 1
            foot = "<footer>%s</footer>" % md_inline(q.pop()[3:]) if q and q[-1].startswith("-- ") else ""
            paras = [x.strip() for x in re.split(r"\n\s*\n", "\n".join(q)) if x.strip()]
            out.append("<blockquote>%s%s</blockquote>" % ("".join("<p>%s</p>" % md_inline(x.replace("\n", " ")) for x in paras), foot)); continue
        m = bullet.match(s)
        if m:
            flush()
            ordered, items = m.group(1)[0].isdigit(), []
            while i < len(lines) and bullet.match(lines[i].strip()):
                items.append(md_inline(bullet.match(lines[i].strip()).group(2))); i += 1
            tag = "ol" if ordered else "ul"
            out.append("<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % x for x in items), tag)); continue
        para.append(s); i += 1
    flush()
    return "\n".join(out)


def fmt_date(day, t, lang):
    n = ("1er" if day.day == 1 else str(day.day)) if lang == "fr" else str(day.day)
    return "%s %s %d" % (n, t["months"][day.month - 1], day.year)


def load_articles(lang, today):
    """Les articles publiés d'une langue, du plus récent au plus ancien."""
    folder = JOURNAL / lang
    if not folder.is_dir():
        return []
    arts = []
    for p in sorted(folder.glob("*.md")):
        meta, body = parse_md_front_matter(p.read_text(encoding="utf-8"))
        if str(meta.get("draft", "")).lower() == "true":
            continue
        day = d(str(meta.get("date", today))[:10])
        if day > today:
            continue
        html = md_to_html(body)
        words = len(re.sub(r"<[^>]+>", " ", html).split())
        axes = meta.get("axes") or []
        arts.append({
            "slug": p.stem, "title": meta.get("title", p.stem), "description": meta.get("description", ""), "meta": meta.get("meta", ""),
            "date": day, "axes": [a for a in ([axes] if isinstance(axes, str) else axes) if a in AXES],
            "image": (meta.get("image", "") or "").lstrip("/"), "image_alt": meta.get("image_alt", ""), "image_caption": meta.get("image_caption", ""),
            "image_position": meta.get("image_position", ""),
            "author": meta.get("author", "hoona"), "cta_label": meta.get("cta_label", ""), "cta_url": meta.get("cta_url", ""),
            "cta_text": meta.get("cta_text", ""), "cta2_label": meta.get("cta2_label", ""), "cta2_url": meta.get("cta2_url", ""), "html": html, "minutes": max(1, round(words / 200)),
        })
    return sorted(arts, key=lambda a: (a["date"], a["slug"]), reverse=True)


def img_pos(a):
    """`image_position` d'un article (ex. "center 20%") : point de cadrage du bandeau et de la vignette."""
    return (' style="object-position:%s"' % htmllib.escape(a["image_position"], quote=True)) if a.get("image_position") else ""


def post_card(a, t, lang, level=2):
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    img = ('<img src="%s" alt="%s" loading="lazy" decoding="async"%s>' % (e(a["image"]), e(a["image_alt"]), img_pos(a))) if a["image"] else ""
    return (
        '<article class="post-card item" data-axes="%s">\n'
        '  <a class="post-card__link" href="journal/%s.html">\n'
        '    <figure class="post-card__media">%s</figure>\n'
        '    <p class="post-card__when"><time datetime="%s">%s</time> · <span>%d %s</span></p>\n'
        '    <p class="post-card__axes">%s</p>\n'
        '    <h%d class="post-card__title">%s</h%d>\n'
        '    <p class="post-card__desc">%s</p>\n'
        '  </a>\n</article>'
        % (" ".join(a["axes"]), e(a["slug"]), img, a["date"].isoformat(), fmt_date(a["date"], t, lang),
           a["minutes"], e(t["journal_min"]), axes_tags(a, t), level, e(a["title"]), level, e(a["description"]))
    )


def article_jsonld(a, t, lang):
    url = "%s/%s/journal/%s.html" % (SITE_URL, lang, a["slug"])
    author = ({"@type": "Person", "name": a["author"], "jobTitle": t["journal_founder"]} if a["author"] == "Olivia De Stoop"
              else {"@type": "Organization", "name": "hoona", "url": SITE_URL + "/"})
    obj = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": a["title"], "description": a["description"],
           "datePublished": a["date"].isoformat(), "dateModified": a["date"].isoformat(), "inLanguage": lang, "url": url,
           "mainEntityOfPage": {"@type": "WebPage", "@id": url}, "author": author,
           "publisher": {"@type": "Organization", "name": "hoona", "url": SITE_URL + "/",
                         "logo": {"@type": "ImageObject", "url": SITE_URL + "/assets/img/logo-hoona.svg"}},
           "keywords": [t["axes"][x] for x in a["axes"]], "articleSection": t["m_journal"]}
    if a["image"]:
        obj["image"] = SITE_URL + "/" + a["image"]
    return jsonld(obj)


def article_html(a, arts, t, lang):
    """La page d'un article : en-tête, photo, texte, appel à l'action, « à lire aussi »."""
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    related = [b for b in arts if b["slug"] != a["slug"] and set(b["axes"]) & set(a["axes"])]
    related += [b for b in arts if b["slug"] != a["slug"] and b not in related]
    figure = ""
    if a["image"]:
        figure = ('<figure class="plate plate--short reveal reveal--scale"><img src="%s" alt="%s" width="1600" height="1000" loading="eager" decoding="async"%s></figure>'
                  % (e(a["image"]), e(a["image_alt"]), img_pos(a)))
    cta_url = a["cta_url"] or "echange-decouverte.html"
    cta_label = a["cta_label"] or t["call"]
    cta_text = a["cta_text"] or t["journal_cta_default"]
    ext = ' target="_blank" rel="noopener"' if cta_url.startswith("http") else ""
    cta2 = ""
    if a["cta2_label"] and a["cta2_url"]:
        cta2 = '<a class="btn btn--line" href="%s"%s>%s</a>' % (
            e(a["cta2_url"]), ' target="_blank" rel="noopener"' if a["cta2_url"].startswith("http") else "", e(a["cta2_label"]))
    return (
        '<header class="wrap page-head page-head--compact post__head">\n'
        '  <ol class="crumbs" aria-label="%(crumbs)s"><li><a href="index.html">%(home)s</a></li><li><a href="journal.html">%(journal)s</a></li><li><span aria-current="page">%(title)s</span></li></ol>\n'
        '  <p class="post__meta">%(tags)s<time datetime="%(iso)s">%(date)s</time><span>%(min)d %(minlbl)s</span></p>\n'
        '  <h1>%(title)s</h1>\n'
        '  <p class="chapeau">%(desc)s</p>\n'
        '</header>\n%(figure)s\n'
        '<div class="wrap doc section--tight post" style="padding-top:var(--space-lg)">\n'
        '  <aside class="post__aside">\n'
        '    <p><span class="post__label">%(bylbl)s</span>%(author)s</p>\n'
        '    <p><span class="post__label">%(axeslbl)s</span>%(axes)s</p>\n'
        '    <p><a class="link" href="journal.html">%(back)s</a></p>\n'
        '  </aside>\n'
        '  <article class="prose post__body">\n%(body)s\n'
        '    <p class="post__sign">%(sign)s</p>\n'
        '  </article>\n'
        '</div>\n'
        '<section class="section section--tight" aria-labelledby="post-cta-title">\n'
        '  <div class="wrap"><aside class="post__cta">\n'
        '    <p class="insert" id="post-cta-title">%(ctakick)s</p>\n'
        '    <p>%(ctatext)s</p>\n'
        '    <p class="actions"><a class="btn" href="%(ctaurl)s"%(ext)s>%(ctalabel)s</a>%(cta2)s<a class="link" href="journal.html">%(back)s</a></p>\n'
        '  </aside></div>\n'
        '</section>\n'
        '%(related)s'
        '%(jsonld)s'
        % {
            "crumbs": e(t["crumbs"]), "home": e(t["m_home"]), "journal": e(t["m_journal"]), "title": e(a["title"]),
            "tags": axes_tags(a, t), "iso": a["date"].isoformat(), "date": fmt_date(a["date"], t, lang), "min": a["minutes"],
            "minlbl": e(t["journal_min"]), "desc": e(a["description"]), "figure": figure,
            "bylbl": e(t["journal_by"]), "author": e(a["author"]), "axeslbl": e(t["journal_axes"]),
            "axes": ", ".join(e(t["axes"][x]) for x in a["axes"]) or e(t["axes_all_tag"]), "back": e(t["journal_back"]),
            "body": a["html"], "sign": e(t["journal_sign"]),
            "ctakick": e(t["journal_cta_kicker"]), "ctatext": e(cta_text), "ctaurl": e(cta_url), "ext": ext, "ctalabel": e(cta_label), "cta2": cta2,
            "related": ('<section class="section section--deep" aria-labelledby="related-title">\n  <div class="wrap">\n'
                        '    <h2 id="related-title" style="font-size:var(--text-xl);margin-bottom:var(--space-lg)">%s</h2>\n'
                        '    <div class="posts posts--3">\n%s\n    </div>\n  </div>\n</section>\n'
                        % (e(t["journal_more"]), "\n".join(post_card(b, t, lang, level=3) for b in related[:3]))) if related else "",
            "jsonld": article_jsonld(a, t, lang),
        }
    )


def render_journal(arts, t, lang):
    """Jetons de la page journal.html : filtres par axe, cartes, compteur, données structurées."""
    e = lambda x: htmllib.escape(str(x or ""), quote=True)
    if not arts:
        return {"{{JOURNAL_FILTERS}}": "", "{{JOURNAL_CARDS}}": "", "{{JOURNAL_COUNT}}": "", "{{JOURNAL_JSONLD}}": "", "{{JOURNAL_CTA}}": ""}
    # Bandeau « Vous hésitez ? » avant la lettre, sur le modèle des parcours.
    cta_text = t["journal_list_cta_text"]
    cta = ('<section class="section section--tight" aria-labelledby="jc-title">\n  <div class="wrap"><aside class="post__cta">\n'
           '    <p class="insert" id="jc-title">%s</p>\n    <p>%s</p>\n'
           '    <p class="actions"><a class="btn" href="echange-decouverte.html">%s</a></p>\n'
           '  </aside></div>\n</section>' % (e(t["parcours_cta_kicker"]), e(cta_text), e(t["m_call"])))
    counts = {a: sum(1 for x in arts if a in x["axes"]) for a in AXES}
    chips = ['<button class="chip" type="button" data-axis="" aria-pressed="true">%s<span class="count">%d</span></button>' % (e(t["journal_all"]), len(arts))]
    chips += ['<button class="chip" type="button" data-axis="%s" aria-pressed="false">%s<span class="count">%d</span></button>' % (a, e(t["axes"][a]), counts[a])
              for a in AXES if counts[a]]
    blog = {"@context": "https://schema.org", "@type": "Blog", "name": t["journal_title"], "description": t["journal_desc"],
            "url": "%s/%s/journal.html" % (SITE_URL, lang), "inLanguage": lang, "publisher": ORG,
            "blogPost": [{"@type": "BlogPosting", "headline": a["title"], "url": "%s/%s/journal/%s.html" % (SITE_URL, lang, a["slug"]),
                          "datePublished": a["date"].isoformat()} for a in arts]}
    return {
        "{{JOURNAL_FILTERS}}": "\n      ".join(chips),
        "{{JOURNAL_CARDS}}": "\n".join(post_card(a, t, lang) for a in arts),
        "{{JOURNAL_COUNT}}": "%d %s" % (len(arts), t["journal_one"] if len(arts) == 1 else t["journal_many"]),
        "{{JOURNAL_JSONLD}}": jsonld(blog),
        "{{JOURNAL_CTA}}": cta,
    }


def rss(arts, t, lang):
    e = lambda x: htmllib.escape(str(x or ""), quote=False)
    base = "%s/%s/" % (SITE_URL, lang)
    items = []
    for a in arts[:20]:
        pub = dt.datetime.combine(a["date"], dt.time(8, 0), tzinfo=TZ).strftime("%a, %d %b %Y %H:%M:%S %z")
        cats = "".join("<category>%s</category>" % e(t["axes"][x]) for x in a["axes"])
        img = '<enclosure url="%s/%s" type="image/%s" length="0"/>' % (SITE_URL, a["image"], "webp" if a["image"].endswith(".webp") else "jpeg") if a["image"] else ""
        items.append("<item><title>%s</title><link>%sjournal/%s.html</link><guid isPermaLink=\"true\">%sjournal/%s.html</guid>"
                     "<pubDate>%s</pubDate><description>%s</description>%s%s</item>"
                     % (e(a["title"]), base, a["slug"], base, a["slug"], pub, e(a["description"]), cats, img))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n<channel>\n'
            '<title>%s</title>\n<link>%sjournal.html</link>\n<atom:link href="%sjournal.xml" rel="self" type="application/rss+xml"/>\n'
            '<description>%s</description>\n<language>%s</language>\n%s\n</channel>\n</rss>\n'
            % (e(t["journal_title"]), base, base, e(t["journal_desc"]), {"fr": "fr-be", "nl": "nl-be", "en": "en"}[lang], "\n".join(items)))


# ---------- Mise en forme ----------

def typographie(html, lang):
    """Apostrophes typographiques partout ; espaces insécables à la française en fr.
    Ne touche qu'au texte visible (hors balises, scripts et styles)."""
    parts = re.split(r"(<script.*?</script>|<style.*?</style>|<[^>]+>)", html, flags=re.S)
    # 4 déc. 2026 : les apostrophes venant des JSON arrivent échappées (&#x27;) ; elles deviennent aussi typographiques,
    # et les attributs lus ou affichés (alt, aria-label, title, placeholder, content des meta) sont traités comme le texte.
    attr_re = re.compile(r'((?:alt|aria-label|title|placeholder|content)=")([^"]*)(")')
    for i in range(1, len(parts), 2):
        if parts[i].startswith("<script") or parts[i].startswith("<style"):
            continue
        parts[i] = attr_re.sub(lambda m: m.group(1) + m.group(2).replace("&#x27;", "’").replace("&#39;", "’").replace("'", "’") + m.group(3), parts[i])
    for i in range(0, len(parts), 2):
        s = parts[i].replace("&#x27;", "’").replace("&#39;", "’").replace("'", "’")
        if lang == "fr":
            s = s.replace("« ", "« ")
            s = re.sub(r" (»)", " \\1", s)
            s = re.sub(r" ([:;?!])", " \\1", s)
        parts[i] = s
    return "".join(parts)


def lang_switch(t, lang, page, available, depth=0):
    """Sélecteur de langue : uniquement les langues où cette page existe."""
    # Toujours les trois langues : si la page n'existe pas dans une langue, le lien mène à l'accueil de cette langue
    # (sans hreflang, qui ne vaut que pour une vraie traduction).
    links = "".join(
        '<a href="%s%s/%s.html"%s lang="%s"%s>%s</a>'
        % ("../" * (depth + 1), l, page if page in available[l] else "index",
           ' hreflang="%s"' % l if page in available[l] else "", l,
           ' aria-current="true"' if l == lang else "", l.upper())
        for l in LANGS
    )
    return '<nav class="langs" aria-label="%s">%s</nav>' % (htmllib.escape(t["lang_switch"]), links)


def hreflang(page, available):
    tags = [
        '<link rel="alternate" hreflang="%s" href="%s/%s/%s.html">' % (l, SITE_URL, l, page)
        for l in LANGS if page in available[l]
    ]
    if page in available[DEFAULT_LANG]:
        tags.append('<link rel="alternate" hreflang="x-default" href="%s/%s/%s.html">' % (SITE_URL, DEFAULT_LANG, page))
    return "\n".join(tags)


def parse_front_matter(text):
    """Lit un en-tête `<!-- clé: valeur -->` en tête de fichier."""
    meta = {}
    m = re.match(r"\s*<!--\s*(.*?)\s*-->\s*", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip().lower()] = v.strip()
        text = text[m.end():]
    return meta, text


# Charte éditoriale hoona : vocabulaire à bannir (contrôlé sur le français).
BANNED_FR = re.compile(
    r"\b(soigner|soigne|traiter|traitement|diagnostic|patients?|guérir|guérison|"
    r"ordonnance|convalescence|cours collectifs?|il faut)\b",
    re.I,
)
# Les mêmes interdits, transposés en anglais et en néerlandais.
# (« sound healing » reste toléré : c'est le nom de la pratique, employé tel quel en français.)
BANNED = {
    "fr": BANNED_FR,
    "en": re.compile(
        r"\b(treat\w*|cure[sd]?|curing|heal(s|ed)?|patients?|diagnos\w*|prescription\w*|"
        r"convalescen\w*|group class(es)?|you must|you have to)\b",
        re.I,
    ),
    "nl": re.compile(
        r"\b(behandel\w*|genez\w*|geneest|genees\w*|patiënt\w*|diagnos\w*|voorschrift\w*|"
        r"convalescentie|groepsles(sen)?|je moet|u moet)\b",
        re.I,
    ),
}


# V9 (4 déc. 2026) : les pages légales parlent de « traitement des données » et d'avis médical ; la mention
# « ni un diagnostic ni un traitement » est demandée par l'avocate. Ni l'une ni l'autre ne sont signalées.
LEGAL_PAGES = {"conditions-generales", "confidentialite", "cookies", "non-responsabilite"}
BANNED_OK = re.compile(r"ni un diagnostic ni un traitement|neither a diagnosis nor a treatment|geen diagnose en geen behandeling", re.I)


def page_jsonld(html, lang, depth):
    """FAQPage depuis les blocs <details> de la page, BreadcrumbList depuis le fil d'Ariane."""
    strip = lambda x: re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
    out = []
    faqs = re.findall(r'<details>\s*<summary>(.*?)</summary>\s*<div class="answer">(.*?)</div>\s*</details>', html, re.S)
    if faqs:
        out.append(jsonld({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": strip(q), "acceptedAnswer": {"@type": "Answer", "text": strip(a)}} for q, a in faqs]}))
    m = re.search(r'<ol class="crumbs"[^>]*>(.*?)</ol>', html, re.S)
    if m:
        items = []
        for li in re.findall(r"<li>(.*?)</li>", m.group(1), re.S):
            a = re.search(r'href="([^"]+)"', li)
            href = a.group(1) if a else None
            if href and not href.startswith("http"):
                href = "%s/%s/%s" % (SITE_URL, lang, re.sub(r"^(\.\./)+", "", href))
            item = {"@type": "ListItem", "position": len(items) + 1, "name": strip(li)}
            if href:
                item["item"] = href
            items.append(item)
        if len(items) > 1:
            out.append(jsonld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}))
    return "\n".join(out) + ("\n" if out else "")


def meta_desc(text, limit=160):
    """Une description qui tient dans les résultats de recherche : coupée à la dernière phrase complète sous la limite."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    # 4 déc. 2026 : une phrase se termine aussi par « ? » ou « ! » ; on ne coupe jamais au milieu d'un mot.
    cut = max(text.rfind(". ", 0, limit), text.rfind("? ", 0, limit), text.rfind("! ", 0, limit),
              text.rfind(" : ", 0, limit), text.rfind(", ", 0, limit))
    if cut > 60:
        piece = text[:cut + 1]
        return piece if piece.endswith((".", "?", "!")) else piece.rstrip(" ,:") + "…"
    piece = text[:limit - 1]
    piece = piece[:piece.rfind(" ")] if " " in piece else piece
    return piece.rstrip(" ,:;") + "…"


def render_page(lang, t, page_id, meta, content, tokens, available, outpath, warnings, depth=0):
    """Habille un contenu du gabarit, remplace les jetons, corrige la typographie et contrôle la charte.
    `depth` : profondeur du fichier sous /<langue>/ (0 pour les pages, 1 pour journal/<slug>.html) ;
    les liens relatifs et les médias sont réécrits en conséquence."""
    html = LAYOUT.replace("{{CONTENT}}", content.rstrip() + "\n")
    html = html.replace("{{TITLE}}", meta.get("title", "hoona"))
    html = html.replace("{{DESC}}", meta.get("description", ""))
    html = html.replace("{{PAGE}}", page_id.replace("/", "-"))
    html = html.replace("{{HEADER}}", meta.get("header", "solid"))
    html = html.replace("{{ROBOTS}}", '<meta name="robots" content="noindex, nofollow">' if meta.get("noindex") == "true" else "")
    html = html.replace("{{CANONICAL}}", "%s/%s/%s.html" % (SITE_URL, lang, page_id))
    html = html.replace("{{HREFLANG}}", hreflang(page_id, available))
    html = html.replace("{{LANGSWITCH}}", lang_switch(t, lang, page_id, available, depth))
    active = meta.get("nav", "").upper()
    for key in NAV_KEYS:
        html = html.replace("{{CUR_%s}}" % key, 'aria-current="page"' if key == active else "")
    for group, members in NAV_GROUPS.items():
        html = html.replace("{{CUR_G_%s}}" % group, 'aria-current="page"' if active in members else "")
    for k, v in tokens.items():
        html = html.replace(k, v)
    # V9 : une URL de traduction qui renvoie vers une autre langue (« ../en/… ») remonte aussi d'un niveau par profondeur.
    tv = lambda k: ("../" * depth + t[k]) if depth and k.endswith("_url") and t[k].startswith("../") else t[k]
    html = re.sub(r"\{\{t:([a-z0-9_]+)\}\}", lambda m: htmllib.escape(tv(m.group(1)), quote=True), html)
    # Les pages vivent dans /<langue>/ : les médias partagés sont un niveau plus haut.
    up = "../" * (depth + 1)
    html = re.sub(r'((?:src|srcset|href|data-src|data-src-webm|data-src-mobile|data-src-mobile-webm|data-video|content)=")assets/', r"\g<1>%s" % up + "assets/", html)
    if depth:
        # Les liens internes sont écrits depuis la racine de la langue : on remonte d'autant.
        html = re.sub(r'(href=")((?:[a-z0-9-]+/)*[a-z0-9-]+\.html(?:[?#][^"]*)?")', r"\g<1>%s\g<2>" % ("../" * depth), html)
    html = html.replace("</main>", page_jsonld(html, lang, depth) + "</main>", 1)
    parts = re.split(r'(<script type="application/ld\+json">.*?</script>)', html, flags=re.S)
    html = "".join(x if x.startswith('<script type="application/ld+json">') else typographie(x, lang) for x in parts)

    name = "%s/%s.html" % (lang, page_id)
    missing = re.findall(r"\{\{[^}]+\}\}", html)
    if missing:
        warnings.append("%s : jetons non remplacés %s" % (name, sorted(set(missing))))
    for ch in ("—", "–"):
        if ch in html:
            warnings.append("%s : tiret long %r" % (name, ch))
    if lang in BANNED and page_id not in LEGAL_PAGES:
        visible = BANNED_OK.sub(" ", re.sub(r"<[^>]+>", " ", html))
        for m in BANNED[lang].finditer(visible):
            warnings.append("%s : « %s » (charte éditoriale)" % (name, m.group(0)))
    outpath.parent.mkdir(parents=True, exist_ok=True)
    outpath.write_text(html, encoding="utf-8")
    return name


# ---- Lot 4 S1 : recherche globale ----
# Après la génération des pages, chaque langue reçoit un index assets/search-<langue>.json, lu par la loupe de l'en-tête
# (hoona.js, chargé à la première ouverture). Il est extrait des pages générées, plus une entrée par soin et par session.
SEARCH_SKIP = {"script", "style", "nav", "footer", "svg", "noscript", "template", "button", "select", "form", "dialog"}
SEARCH_INLINE = {"a", "strong", "em", "b", "i", "small", "abbr", "mark", "sup", "sub", "time", "q", "cite", "u"}
SEARCH_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
SEARCH_SKIP_CLASS = {"crumbs", "post__meta", "post__aside"}  # fil d'Ariane, date et axes d'un article
SEARCH_TEXT_MAX = 1500


def _search_clean(s):
    """Espaces compactés ; les espaces insécables de la typographie restent en place."""
    return re.sub(r"[ \t\r\n\f\v]+", " ", s or "").strip()


class _SearchPage(HTMLParser):
    """Lit une page générée : <title>, meta description, h1/h2/h3 et texte visible de <main>."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.desc, self.h1, self.heads, self.text = "", "", "", [], []
        self.noindex = False
        self._in_title = self._in_main = False
        self._skip = 0
        self._head = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta" and a.get("name") == "description":
            self.desc = a.get("content") or ""
        elif tag == "meta" and a.get("name") == "robots" and "noindex" in (a.get("content") or ""):
            self.noindex = True
        elif tag == "main":
            self._in_main = True
        if not self._in_main or tag in SEARCH_VOID:
            if tag in SEARCH_VOID and tag not in SEARCH_INLINE and self._in_main and not self._skip:
                self.text.append(" ")
            return
        if self._skip:
            self._skip += 1
            return
        if tag in SEARCH_SKIP or a.get("aria-hidden") == "true" or SEARCH_SKIP_CLASS & set((a.get("class") or "").split()):
            self._skip = 1
            return
        if tag in ("h1", "h2", "h3"):
            self._head = [tag, []]
        if tag not in SEARCH_INLINE:
            self.text.append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag == "meta":
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if not self._in_main or tag in SEARCH_VOID:
            return
        if tag == "main":
            self._in_main = False
            return
        if self._skip:
            self._skip -= 1
            return
        if self._head and tag == self._head[0]:
            txt = _search_clean("".join(self._head[1]))
            if tag == "h1" and not self.h1:
                self.h1 = txt
            elif txt:
                self.heads.append(txt)
            self._head = None
        if tag not in SEARCH_INLINE:
            self.text.append(" ")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_main and not self._skip:
            if not (self._head and self._head[0] == "h1"):  # le h1 est déjà dans headings
                self.text.append(data)
            if self._head:
                self._head[1].append(data)


def _search_cut(text, limit=SEARCH_TEXT_MAX):
    if len(text) <= limit:
        return text
    cut = text.rfind(" ", 0, limit)
    return text[:cut if cut > limit * 0.8 else limit].rstrip(" ,;:") + "…"


def write_search_index(langs):
    """assets/search-<langue>.json : une entrée par page publique (pages, articles du Journal, parcours),
    puis une entrée par soin et par session qui pointe vers sa ligne du catalogue ou sa page dédiée."""
    section_of = {"SOINS": "m_soins", "SESSIONS": "m_sessions", "SEJOURS": "m_sejours", "JOURNAL": "m_journal",
                  "JOURNEES": "nav_experimenter", "CADEAU": "nav_experimenter",
                  "CONSULTATION": "nav_comprendre", "PARCOURS": "nav_comprendre", "CALL": "nav_comprendre",
                  "APPROCHE": "nav_apropos", "APROPOS": "nav_apropos", "SOUTIEN": "nav_apropos", "CONTACT": "nav_apropos"}
    section_page = {"index": "m_home", "contact": "m_contact", "bon-cadeau": "nav_experimenter", "entreprises": "m_entreprises",
                    "echange-decouverte": "nav_comprendre", "journal": "m_journal", "reserver-sejour": "m_sejours"}
    for lang in langs:
        t = json.loads((SRC / "i18n" / ("%s.json" % lang)).read_text(encoding="utf-8"))
        root = ROOT / lang
        entries = []
        files = sorted(root.glob("*.html")) + sorted((root / "journal").glob("*.html"))
        for f in files:
            rel = f.relative_to(root).as_posix()
            if f.name.startswith("_") or f.name.startswith("merci-"):
                continue
            p = _SearchPage()
            p.feed(f.read_text(encoding="utf-8"))
            if p.noindex:
                continue
            src = SRC / "pages" / lang / f.name
            nav = parse_front_matter(src.read_text(encoding="utf-8"))[0].get("nav", "").strip().upper() if src.exists() and "/" not in rel else ""
            if rel.startswith("journal/"):
                key = "m_journal"
            elif f.stem.startswith("parcours-"):
                key = "nav_comprendre"
            else:
                key = section_page.get(f.stem) or section_of.get(nav) or "nav_apropos"
            title = re.sub(r"^\s*hoona\s*\|\s*", "", re.sub(r"\s*\|\s*hoona.*$", "", _search_clean(p.title)))
            heads = ([p.h1] if p.h1 else []) + [h for h in p.heads if len(h) < 140][:24]
            entries.append({"url": rel, "title": title, "description": _search_clean(p.desc), "section": t.get(key, ""),
                            "headings": heads, "text": _search_cut(_search_clean("".join(p.text))), "lang": lang})
        pages = {e["url"] for e in entries}
        for kind, list_key, page, key in (("soins", "prestations", "soins.html", "m_soins"), ("sessions", "sessions", "sessions.html", "m_sessions")):
            path = CONTENT / kind / ("%s.json" % lang)
            if not path.exists() or page not in pages:
                continue
            for c in load_json(path).get("categories", []):
                for i in c.get(list_key, []):
                    nom = _search_clean(i.get("nom"))
                    if not nom or (i.get("page") and i["page"] in pages):
                        continue  # la page dédiée est déjà indexée
                    url = i.get("page") or ("%s#s-%s" % (page, slugify(nom)) if kind == "sessions" else "%s#%s" % (page, c.get("slug", "")))
                    entries.append({"url": url, "title": nom, "description": _search_clean(re.sub(r"<[^>]+>", " ", str(i.get("description") or ""))),
                                    "section": t.get(key, ""), "headings": [_search_clean(c.get("nom"))], "text": "", "lang": lang, "item": True})
        payload = json.dumps(entries, ensure_ascii=False, separators=(",", ":"))
        (ROOT / "assets" / ("search-%s.json" % lang)).write_text(payload, encoding="utf-8")
        # Même index sous forme de script : chargeable par <script src>, donc aussi depuis un fichier local (file://),
        # là où fetch() est refusé par le navigateur.
        (ROOT / "assets" / ("search-%s.js" % lang)).write_text(
            'window.hoonaSearchIndex=window.hoonaSearchIndex||{};window.hoonaSearchIndex[%s]=%s;' % (json.dumps(lang), payload),
            encoding="utf-8")



# ---- 10 déc. 2026 : adresses traduites des pages NL et EN ----
# Les sources gardent les noms français (identifiants internes). Une fois tout généré, on renomme les fichiers
# NL et EN selon src/i18n/slugs.json et on réécrit, dans toutes les langues, les liens relatifs et absolus,
# les ancres, les hreflang, le sitemap, le flux RSS et l'index de recherche.
SLUGS_PATH = SRC / "i18n" / "slugs.json"


def _slugs():
    return json.loads(SLUGS_PATH.read_text(encoding="utf-8")) if SLUGS_PATH.exists() else {}


def slug_of(slugs, lang, page):
    return slugs.get(lang, {}).get("pages", {}).get(page, page)


def anchor_of(slugs, lang, frag):
    m = slugs.get(lang, {})
    if frag in m.get("anchors", {}):
        return m["anchors"][frag]
    for a, b in m.get("anchor_prefixes", {}).items():
        if frag.startswith(a):
            return b + frag[len(a):]
    return frag


def localize_urls(langs):
    slugs = {k: v for k, v in _slugs().items() if not k.startswith("_")}
    if not slugs:
        return
    url_re = re.compile(r"%s/(%s)/([a-z0-9/-]+)\.html(#[a-z0-9-]+)?" % (re.escape(SITE_URL), "|".join(slugs)))

    def abs_sub(m):
        l, p, f = m.group(1), m.group(2), m.group(3)
        return "%s/%s/%s.html%s" % (SITE_URL, l, slug_of(slugs, l, p), ("#" + anchor_of(slugs, l, f[1:])) if f else "")

    def new_path(rel):
        lang = rel.split("/", 1)[0]
        if lang not in slugs or not rel.endswith(".html"):
            return rel
        return "%s/%s.html" % (lang, slug_of(slugs, lang, rel[len(lang) + 1:-5]))

    # 12 déc. 2026 : action= et data-thanks= aussi (page de remerciement des formulaires séjour et entreprise en NL/EN).
    href_re = re.compile(r'((?:href|action|data-thanks)=")([^"#?:]*?\.html)((?:\?[^"#]*)?)(#[^"]*)?(")')
    renames = []
    for lang in langs:
        for f in sorted((ROOT / lang).rglob("*.html")):
            rel = f.relative_to(ROOT).as_posix()
            new_rel = new_path(rel)
            html = url_re.sub(abs_sub, f.read_text(encoding="utf-8"))

            def h(m):
                tgt = posixpath.normpath(posixpath.join(posixpath.dirname(rel), m.group(2)))
                tl = tgt.split("/", 1)[0]
                frag = m.group(4) or ""
                if tl in slugs and frag:
                    frag = "#" + anchor_of(slugs, tl, frag[1:])
                href = posixpath.relpath(new_path(tgt), posixpath.dirname(new_rel))
                return m.group(1) + href + m.group(3) + frag + m.group(5)

            html = href_re.sub(h, html)
            if lang in slugs:
                html = re.sub(r'(href="#)([a-z0-9-]+)(")', lambda m: m.group(1) + anchor_of(slugs, lang, m.group(2)) + m.group(3), html)
                html = re.sub(r'(\s(?:id|for|aria-controls|aria-labelledby|aria-describedby)=")([a-z0-9-]+)(")',
                              lambda m: m.group(1) + anchor_of(slugs, lang, m.group(2)) + m.group(3), html)
            f.write_text(html, encoding="utf-8")
            if new_rel != rel:
                renames.append((f, ROOT / new_rel))
    for a, b in renames:
        b.parent.mkdir(parents=True, exist_ok=True)
        a.rename(b)
    for lang in langs:
        for d_ in sorted((ROOT / lang).glob("*/"), reverse=True):
            if d_.is_dir() and not any(d_.iterdir()):
                d_.rmdir()
    # Flux RSS et sitemap : adresses absolues.
    for x in [ROOT / "sitemap.xml"] + [ROOT / l / "journal.xml" for l in langs]:
        if x.exists():
            x.write_text(url_re.sub(abs_sub, x.read_text(encoding="utf-8")), encoding="utf-8")
    # Index de recherche : adresses relatives à la racine de la langue.
    for lang in slugs:
        for ext in ("json", "js"):
            x = ROOT / "assets" / ("search-%s.%s" % (lang, ext))
            if not x.exists():
                continue

            def u(m):
                path, frag = (m.group(2).split("#", 1) + [""])[:2]
                tgt = new_path("%s/%s" % (lang, path))[len(lang) + 1:]
                return m.group(1) + tgt + (("#" + anchor_of(slugs, lang, frag)) if frag else "") + m.group(3)

            x.write_text(re.sub(r'("url":")([^"]+\.html(?:#[a-z0-9-]+)?)(")', u, x.read_text(encoding="utf-8")), encoding="utf-8")



# ---- 10 déc. 2026 : adresses propres (sans .html, accueil en /<langue>/) ----
# Les fichiers restent des .html sur le disque ; Apache sert /fr/soins depuis fr/soins.html (voir deploy/htaccess-prod,
# section 8). Les liens, canoniques, hreflang, sitemap, RSS et l'index de recherche s'écrivent sans .html.
def clean_href(path):
    """« soins.html » → « soins » ; « index.html » → « ./ » ; « ../nl/index.html » → « ../nl/ »."""
    if path == "index.html":
        return "./"
    if path.endswith("/index.html"):
        return path[:-len("index.html")]
    return path[:-5] if path.endswith(".html") else path


ACUITY_OWNER_KEY = "584843fc"


def tag_acuity_links(langs):
    """12 déc. 2026, mesure des campagnes.
    1. Les liens de panier catalog.php?…&id=N deviennent catalog/<clé>/?productId=N&clearCart=true : la redirection
       d'Acuity effaçait fbclid et les UTM que hoona.js ajoute au clic.
    2. Chaque lien vers Acuity reçoit data-acuity="<catégorie>" (bon_cadeau, experience, collectif, decouverte, autre),
       lu par hoona.js pour l’événement clic_reservation (AddToCart côté Meta). Les boutons vers la demande
       de séjour reçoivent data-acuity="sejour". Table : src/acuity-categories.json."""
    cfg = json.loads((SRC / "acuity-categories.json").read_text(encoding="utf-8"))
    prod = {i: c for c, ids in cfg["produits"].items() for i in ids}
    rdv = {i: c for c, ids in cfg["rendez_vous"].items() for i in ids}
    boutique = cfg["boutique_categories"]
    tag_re = re.compile(r'<a\b[^>]*\bhref="(https://(?:app\.acuityscheduling\.com|hoonalife\.as\.me)[^"]*)"[^>]*>')
    count = collections.Counter()

    def category(url):
        q = urllib.parse.urlparse(url)
        args = urllib.parse.parse_qs(q.query)
        pid = (args.get("id") or args.get("productId") or [None])[0]
        if "/catalog" in q.path:
            if pid:
                return prod.get(pid, "autre")
            for name, c in boutique.items():
                if name in (args.get("categories") or [""])[0]:
                    return c
            return "autre"
        m = re.search(r"/appointment/(\d+)", q.path)
        tid = m.group(1) if m else (args.get("appointmentType") or [None])[0]
        return rdv.get(tid, "autre") if tid else "autre"

    def sub(m):
        tag, url = m.group(0), htmllib.unescape(m.group(1))
        q = urllib.parse.urlparse(url)
        if q.path.endswith("/catalog.php"):
            pid = (urllib.parse.parse_qs(q.query).get("id") or [None])[0]
            if pid:
                url = "https://app.acuityscheduling.com/catalog/%s/?productId=%s&clearCart=true" % (ACUITY_OWNER_KEY, pid)
        c = category(url)
        count[c] += 1
        tag = tag.replace(m.group(1), htmllib.escape(url, quote=True), 1)
        if "data-acuity=" not in tag:
            tag = tag[:2] + ' data-acuity="%s"' % c + tag[2:]
        return tag

    # Boutons vers la demande de séjour : page Réserver en FR, formulaire de contact (sujet séjour) en NL et EN.
    names = {"reserver-sejour"} | {v["pages"]["reserver-sejour"] for k, v in _slugs().items() if not k.startswith("_") and "reserver-sejour" in v.get("pages", {})}
    sejour_re = re.compile(r'<a\b[^>]*\bhref="(?:[^"]*/)?(?:%s|contact\?sujet=sejour)(?:[?#"][^"]*)?"[^>]*>' % "|".join(sorted(map(re.escape, names))))

    def sub_sejour(m):
        count["sejour"] += 1
        tag = m.group(0)
        return tag if "data-acuity=" in tag else tag[:2] + ' data-acuity="sejour"' + tag[2:]

    for lang in langs:
        for f in (ROOT / lang).rglob("*.html"):
            html = f.read_text(encoding="utf-8")
            new = sejour_re.sub(sub_sejour, tag_re.sub(sub, html))
            if new != html:
                f.write_text(new, encoding="utf-8")
    print("Liens mesurés :", dict(count))


def clean_urls(langs):
    abs_re = re.compile(r"(%s)?(/(?:%s)/)([a-z0-9/-]*?)(index)?\.html" % (re.escape(SITE_URL), "|".join(langs)))

    def abs_sub(m):
        site, root, path, idx = m.group(1) or "", m.group(2), m.group(3), m.group(4)
        if idx and (path == "" or path.endswith("/")):
            return site + root + path
        return site + root + path + (idx or "")

    rel_re = re.compile(r'((?:href|action|data-thanks)=")((?:\.\./)*[a-z0-9/-]*\.html)((?:[?#][^"]*)?")')
    files = [f for l in langs for f in (ROOT / l).rglob("*.html")]
    for f in files:
        html = f.read_text(encoding="utf-8")
        html = abs_re.sub(abs_sub, html)
        html = rel_re.sub(lambda m: m.group(1) + clean_href(m.group(2)) + m.group(3), html)
        f.write_text(html, encoding="utf-8")
    for x in [ROOT / "sitemap.xml"] + [ROOT / l / "journal.xml" for l in langs]:
        if x.exists():
            x.write_text(abs_re.sub(abs_sub, x.read_text(encoding="utf-8")), encoding="utf-8")
    for lang in langs:
        for ext in ("json", "js"):
            x = ROOT / "assets" / ("search-%s.%s" % (lang, ext))
            if x.exists():
                x.write_text(re.sub(r'("url":")([^"]+?\.html)', lambda m: m.group(1) + clean_href(m.group(2)),
                                    x.read_text(encoding="utf-8")), encoding="utf-8")


def build():
    today = dt.date.today()
    articles = {l: load_articles(l, today) for l in LANGS}
    parcours = {l: (load_json(CONTENT / "parcours" / ("%s.json" % l)).get("parcours", []) if (CONTENT / "parcours" / ("%s.json" % l)).exists() else []) for l in LANGS}
    available = {
        l: ({p.stem for p in (SRC / "pages" / l).glob("*.html")} if (SRC / "pages" / l).is_dir() else set())
           | {"journal/%s" % a["slug"] for a in articles[l]} | {"parcours-%s" % c["slug"] for c in parcours[l]}
        for l in LANGS
    }
    for l in LANGS:
        if not articles[l]:
            available[l].discard("journal")
    if not available[DEFAULT_LANG]:
        sys.exit("src/pages/%s introuvable" % DEFAULT_LANG)

    built, warnings, sitemap = [], [], []
    langs_live = [l for l in LANGS if available[l]]

    for lang in langs_live:
        t = json.loads((SRC / "i18n" / ("%s.json" % lang)).read_text(encoding="utf-8"))
        outdir = ROOT / lang
        if outdir.exists():
            shutil.rmtree(outdir)
        outdir.mkdir()
        arts = articles[lang]

        tokens = {
            "{{SEJOUR_NEXT}}": render_next(t, lang, today),
            "{{SEJOUR_NEXT_SHORT}}": render_next_short(t, lang, today),
            "{{SEJOURS_NEXT3}}": render_next3(t, lang, today),
            "{{SEJOURS_CALENDAR}}": render_calendar(
                t, lang, today,
                "reserver-sejour.html?sejour=%s" if "reserver-sejour" in available[lang] else "contact.html?sejour=%s#reserver"),
            "{{SEJOURS_OPTIONS}}": render_options(t, lang, today),
            "{{YEAR}}": str(today.year),
            "{{FLOWER}}": flower(lang),
            "{{LANG}}": lang,
            "{{JS_I18N}}": json.dumps(dict(t["js"], lang=lang), ensure_ascii=False),
            "{{PARCOURS_LI}}": '<li><a href="index.html#parcours">%s</a></li>' % htmllib.escape(t["m_parcours"], quote=True) if parcours[lang] else "",
            "{{JOURNEE_TYPE_LI}}": '<li><a href="sejours.html#journee-type">%s</a></li>' % htmllib.escape(t["m_journee_type"], quote=True) if "sejours" in available[lang] else "",
            "{{SOUTIEN_LI}}": '<li><a href="hoona-soutien.html">%s</a></li>' % htmllib.escape(t["m_soutien"], quote=True) if "hoona-soutien" in available[lang] else "",
            "{{JOURNAL_LI}}": '<li><a href="journal.html">%s</a></li>' % htmllib.escape(t["m_journal"], quote=True) if arts else "",
            "{{FOOT_PLUS_LI}}": "".join('<li><a href="%s.html">%s</a></li>' % (pg, htmllib.escape(t[key], quote=True))
                                        for pg, key in (("entreprises", "m_entreprises"), ("hoona-soutien", "m_soutien")) if pg in available[lang]),
            "{{RSS_LINK}}": ('<link rel="alternate" type="application/rss+xml" title="%s" href="%s/%s/journal.xml">'
                             % (htmllib.escape(t["journal_title"], quote=True), SITE_URL, lang)) if arts else "",
        }
        sessions_path = CONTENT / "sessions" / ("%s.json" % lang)
        tokens["{{HOME_WEEK}}"] = (render_week(load_json(sessions_path).get("categories", []), t, lang, href_prefix="sessions.html")
                                   if sessions_path.exists() else "")
        tokens.update(render_soins(t, lang))
        tokens.update(render_sessions(t, lang, today))
        tokens.update(render_journees(t, lang))
        tokens.update(render_temoignages(t, lang))
        tokens.update(render_journal(arts, t, lang))

        for page in sorted((SRC / "pages" / lang).glob("*.html")):
            meta, content = parse_front_matter(page.read_text(encoding="utf-8"))
            if page.stem == "journal" and not arts:
                continue  # pas d'article dans cette langue : pas de page Journal
            built.append(render_page(lang, t, page.stem, meta, content, tokens, available, outdir / page.name, warnings))
            if meta.get("noindex") != "true":
                sitemap.append(("%s/%s/%s.html" % (SITE_URL, lang, page.stem), today.isoformat(), page.stem, lang))

        for a in arts:
            meta = {"title": "%s | hoona" % a["title"], "description": meta_desc(a.get("meta") or a["description"]), "nav": "JOURNAL"}
            built.append(render_page(lang, t, "journal/%s" % a["slug"], meta, article_html(a, arts, t, lang), tokens, available,
                                     outdir / "journal" / ("%s.html" % a["slug"]), warnings, depth=1))
            sitemap.append(("%s/%s/journal/%s.html" % (SITE_URL, lang, a["slug"]), a["date"].isoformat(), "journal/%s" % a["slug"], lang))
        if arts:
            (outdir / "journal.xml").write_text(rss(arts, t, lang), encoding="utf-8")

        for c in parcours[lang]:
            meta = {"title": "%s | hoona" % c["titre"], "description": meta_desc(c.get("meta") or c["chapeau"]), "nav": "PARCOURS"}
            built.append(render_page(lang, t, "parcours-%s" % c["slug"], meta, parcours_html(c, parcours[lang], t, lang, arts), tokens, available,
                                     outdir / ("parcours-%s.html" % c["slug"]), warnings))
            sitemap.append(("%s/%s/parcours-%s.html" % (SITE_URL, lang, c["slug"]), today.isoformat(), "parcours-%s" % c["slug"], lang))

    # sitemap.xml : une entrée par page indexable, avec ses versions linguistiques.
    urls = []
    for loc, lastmod, page_id, lang in sitemap:
        alts = "".join('<xhtml:link rel="alternate" hreflang="%s" href="%s/%s/%s.html"/>' % (l, SITE_URL, l, page_id)
                       for l in LANGS if page_id in available[l])
        urls.append("<url><loc>%s</loc><lastmod>%s</lastmod>%s</url>" % (loc, lastmod, alts))
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n%s\n</urlset>\n'
        % "\n".join(urls), encoding="utf-8")

    # Aiguillage racine : la langue du navigateur si elle est publiée, sinon le français.
    (ROOT / "index.html").write_text(
        """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>hoona</title>
<meta name="robots" content="noindex">
<link rel="canonical" href="%(site)s/%(d)s/">
<script>(function(){var a=%(langs)s,n=navigator.languages||[navigator.language||""];
for(var i=0;i<n.length;i++){var l=(n[i]||"").slice(0,2).toLowerCase();if(a.indexOf(l)>-1){location.replace(l+"/");return;}}
location.replace("%(d)s/");})();</script>
<noscript><meta http-equiv="refresh" content="0; url=%(d)s/"></noscript>
</head><body><p><a href="%(d)s/">hoona</a></p></body></html>
""" % {"d": DEFAULT_LANG, "site": SITE_URL, "langs": json.dumps(langs_live)},
        encoding="utf-8",
    )

    write_search_index(langs_live)  # Lot 4 S1 : recherche globale, avant la copie vers dist/
    localize_urls(langs_live)  # 10 déc. 2026 : adresses NL et EN traduites (src/i18n/slugs.json)
    clean_urls(langs_live)  # 10 déc. 2026 : adresses sans .html, accueil en /<langue>/
    tag_acuity_links(langs_live)  # 12 déc. 2026 : liens de boutique directs et catégorie de mesure (src/acuity-categories.json)

    print("Généré : " + ", ".join(built))
    if warnings:
        print("⚠ À vérifier :\n  " + "\n  ".join(warnings))

    # dist/ = ce qui part en ligne.
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir()
    shutil.copy2(ROOT / "index.html", DIST / "index.html")
    for lang in langs_live:
        shutil.copytree(ROOT / lang, DIST / lang)
    # symlinks=False : les médias partagés avec la v2 sont copiés en dur.
    shutil.copytree(ROOT / "assets", DIST / "assets", symlinks=False)
    # Page 404 trilingue (ErrorDocument Apache) : chemins absolus, donc hors render_page.
    _v = re.search(r"hoona\.css\?v=(\d+)", LAYOUT)
    (ROOT / "404.html").write_text(
        (SRC / "404.html").read_text(encoding="utf-8").replace("{{V}}", _v.group(1) if _v else "1"),
        encoding="utf-8")
    for extra in ("_headers", "robots.txt", "sitemap.xml", "llms.txt", "404.html", "envoi.php"):
        if (ROOT / extra).exists():
            shutil.copy2(ROOT / extra, DIST / extra)
    print("dist/ prêt pour la mise en ligne")


def watch():
    """Reconstruit le site dès qu'un fichier de src/ ou content/ change (édition dans le CMS)."""
    def stamp():
        return max((f.stat().st_mtime for d in (SRC, CONTENT) for f in d.rglob("*") if f.is_file()), default=0)
    last = None
    print("Surveillance de src/ et content/ (Ctrl+C pour arrêter)…")
    while True:
        now = stamp()
        if now != last:
            last = now
            global LAYOUT
            LAYOUT = (SRC / "layout.html").read_text(encoding="utf-8")
            try:
                build()
            except Exception as exc:  # un JSON en cours d'écriture ne doit pas arrêter la surveillance
                print("⚠ build interrompu :", exc)
        time.sleep(1)


if __name__ == "__main__":
    watch() if "--watch" in sys.argv else build()
