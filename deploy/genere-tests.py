#!/usr/bin/env python3
"""Génère deploy/test-redirections.tsv à partir des RewriteRule de deploy/htaccess-prod.

Chaque règle 301 ou 410 à motif fini (littéraux, groupes d'alternatives, parties optionnelles,
lettres accentuées en \\xC3\\xA9, [12], [1-4], [0-9]+) devient une ou plusieurs lignes de test ;
les motifs génériques (.+, [a-z0-9-]+) sont couverts par les cas écrits à la main dans
deploy/test-cas-manuels.tsv, recopiés à la fin du fichier généré.
Usage : /usr/bin/python3 deploy/genere-tests.py   (depuis la racine du dépôt)
"""
import re, sys, pathlib
from urllib.parse import quote

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "htaccess-prod"
OUT = HERE / "test-redirections.tsv"
MANUAL = HERE / "test-cas-manuels.tsv"

RULE = re.compile(r"^RewriteRule\s+\^(?P<pat>\S+)\s+(?P<target>\S+)\s+\[(?P<flags>[^\]]+)\]")

class Generic(Exception):
    pass

def tokenize(pat):
    """Transforme le motif en liste de noeuds : ('lit', s) | ('group', [alts], optional) | ('end',)."""
    pos = 0
    groups = []        # ordre des groupes capturants
    def parse_seq(stop):
        nonlocal pos
        seq = []
        while pos < len(pat):
            c = pat[pos]
            if c == stop:
                return seq
            if c == '(':
                pos += 1
                idx = len(groups); groups.append(None)
                alts = [parse_seq_alt()]
                while pat[pos] == '|':
                    pos += 1
                    alts.append(parse_seq_alt())
                assert pat[pos] == ')'; pos += 1
                opt = False
                if pos < len(pat) and pat[pos] == '?':
                    opt = True; pos += 1
                node = ('group', alts, opt, idx)
                groups[idx] = node
                seq.append(node)
            elif c == '\\':
                nxt = pat[pos + 1]
                if nxt == 'x':
                    code = pat[pos + 2:pos + 4]; pos += 4
                    seq.append(('byte', int(code, 16)))
                else:
                    seq.append(('lit', nxt)); pos += 2
            elif c == '[':
                end = pat.index(']', pos)
                cls = pat[pos + 1:end]; pos = end + 1
                rep = ''
                if pos < len(pat) and pat[pos] in '+*?':
                    rep = pat[pos]; pos += 1
                if cls == '12': seq.append(('lit', '1'))
                elif cls == '1-4': seq.append(('lit', '1'))
                elif cls == '0-9' and rep == '+': seq.append(('lit', '999'))
                else: raise Generic(cls)
            elif c == '$':
                pos += 1; seq.append(('end',))
            elif c == '/' and pat[pos:pos + 3] == '/?$':
                pos += 3; seq.append(('end',))
            elif c in '.*+?':
                if c == '?' and seq and seq[-1] == ('lit', '/'):
                    seq.pop(); pos += 1; continue   # "/?" en milieu : on retire la barre optionnelle
                if c == '?' and seq:
                    pos += 1; seq[-1] = ('opt', seq[-1]); continue
                raise Generic(c)
            else:
                seq.append(('lit', c)); pos += 1
        return seq
    def parse_seq_alt():
        return parse_seq_group_stop()
    def parse_seq_group_stop():
        nonlocal pos
        seq = []
        while pat[pos] not in '|)':
            start = pos
            sub = parse_one()
            seq.extend(sub)
        return seq
    def parse_one():
        nonlocal pos
        c = pat[pos]
        if c == '(':
            return parse_seq_from_group()
        saved = pos
        s = parse_seq_single()
        return s
    def parse_seq_from_group():
        nonlocal pos
        pos += 1
        idx = len(groups); groups.append(None)
        alts = [parse_seq_group_stop()]
        while pat[pos] == '|':
            pos += 1
            alts.append(parse_seq_group_stop())
        assert pat[pos] == ')'; pos += 1
        opt = False
        if pos < len(pat) and pat[pos] == '?':
            opt = True; pos += 1
        node = ('group', alts, opt, idx)
        groups[idx] = node
        return [node]
    def parse_seq_single():
        nonlocal pos
        c = pat[pos]
        if c == '\\':
            nxt = pat[pos + 1]
            if nxt == 'x':
                code = pat[pos + 2:pos + 4]; pos += 4
                return [('byte', int(code, 16))]
            pos += 2
            return [('lit', nxt)]
        if c == '[':
            end = pat.index(']', pos)
            cls = pat[pos + 1:end]; pos = end + 1
            rep = ''
            if pos < len(pat) and pat[pos] in '+*?':
                rep = pat[pos]; pos += 1
            if cls == '12': return [('lit', '1')]
            if cls == '1-4': return [('lit', '1')]
            if cls == '0-9' and rep == '+': return [('lit', '999')]
            raise Generic(cls)
        if c == '$':
            pos += 1; return [('end',)]
        if c in '.*+':
            raise Generic(c)
        if c == '?':
            raise Generic('?')
        pos += 1
        return [('lit', c)]
    seq = parse_seq(None)
    return seq, groups

def expand(seq):
    """Rend la liste des (chaîne, {idx_groupe: valeur}) possibles."""
    results = [("", {})]
    for node in seq:
        kind = node[0]
        if kind == 'lit':
            results = [(s + node[1], g) for s, g in results]
        elif kind == 'byte':
            results = [(s + "%%%02X" % node[1], g) for s, g in results]
        elif kind == 'end':
            pass
        elif kind == 'opt':
            inner = expand([node[1]])
            results = [(s + t, {**g, **h}) for s, g in results for t, h in inner] + results
        elif kind == 'group':
            _, alts, opt, idx = node
            new = []
            for s, g in results:
                for alt in alts:
                    for t, h in expand(alt):
                        gg = dict(g); gg.update(h); gg[idx] = t
                        new.append((s + t, gg))
                if opt:
                    gg = dict(g); gg[idx] = ""
                    new.append((s, gg))
            results = new
        else:
            raise Generic(kind)
    return results

def main():
    lines = []
    skipped = []
    seen = set()
    conditional = False
    for raw in SRC.read_text(encoding="utf-8").splitlines():
        if raw.startswith("RewriteCond"):
            conditional = True
            continue
        m = RULE.match(raw)
        if not m:
            continue
        if conditional:
            # Règle sous condition (fichier existant, hôte, protocole) : cas écrits à la main.
            conditional = False
            skipped.append(raw); continue
        pat, target, flags = m.group("pat"), m.group("target"), m.group("flags")
        if "R=301" in flags:
            code = "301"
        elif flags.startswith("G") or ",G" in flags or "G," in flags:
            code = "410"
        elif "F" in flags.split(","):
            code = "403"
        else:
            skipped.append(raw); continue
        try:
            seq, groups = tokenize(pat)
            cases = expand(seq)
        except (Generic, IndexError, AssertionError) as e:
            skipped.append(raw); continue
        if code == "403" and len(cases) > 1:
            skipped.append(raw); continue
        for s, g in cases:
            if not s and code != "301":
                continue
            path = "/" + s
            if code == "301":
                t = target.replace("https://%{HTTP_HOST}", "")
                for idx, val in g.items():
                    t = t.replace("$%d" % (idx + 1), val)
                if "$" in t:
                    skipped.append(raw); break
                want = t
            else:
                want = "-"
            if path in seen:
                continue
            seen.add(path)
            lines.append("%s\t%s\t%s" % (path, code, want))
    head = ["# Généré par deploy/genere-tests.py depuis deploy/htaccess-prod : NE PAS ÉDITER À LA MAIN.",
            "# Cas écrits à la main (motifs génériques, sans .html, 403, 404, 200) : deploy/test-cas-manuels.tsv.",
            "# Format : chemin<TAB>code attendu<TAB>cible attendue (- si aucune)[<TAB>2sauts]",
            ""]
    manual = MANUAL.read_text(encoding="utf-8").splitlines() if MANUAL.exists() else []
    OUT.write_text("\n".join(head + lines + ["", "# ---- cas écrits à la main ----"] + manual) + "\n", encoding="utf-8")
    print("%d cas générés, %d cas manuels, %d règles non développées (couvertes à la main) :" % (len(lines), len([l for l in manual if l and not l.startswith('#')]), len(skipped)))
    for s in skipped:
        print("  ", s)

if __name__ == "__main__":
    main()
