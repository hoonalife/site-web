<?php
/*
 * hoona : réception des formulaires du site et envoi par Brevo.
 *
 * Formulaires reconnus (champ caché form-name) : newsletter, contact, demande-entreprise, reservation-sejour.
 * La clé Brevo et les réglages sont lus hors du web, dans ../prive/formulaires/config.php :
 *   <?php return ['brevo_key' => '...', 'to' => 'hello@hoona.life', 'from_email' => 'hello@hoona.life',
 *                 'from_name' => 'hoona', 'list_ids' => [3], 'welcome_template' => 2];
 * Aucune clé ne doit être écrite dans ce fichier ni dans le dépôt GitHub.
 */
declare(strict_types=1);

const FORMS = ['newsletter', 'contact', 'demande-entreprise', 'reservation-sejour'];
const LANGS = ['fr', 'nl', 'en'];
const KEEP_DAYS = 30;          // durée de conservation de la copie des demandes
const RATE_MAX = 6;            // envois maximum par adresse IP...
const RATE_WINDOW = 900;       // ...sur 15 minutes
const MIN_MS = 2500;           // un humain met plus de 2,5 s à remplir un formulaire

$PRIVE = dirname(__DIR__) . '/prive/formulaires';
$wantsJson = stripos($_SERVER['HTTP_ACCEPT'] ?? '', 'application/json') !== false;

function journal(string $msg): void {
    global $PRIVE;
    @file_put_contents($PRIVE . '/erreurs.log', date('c') . ' ' . $msg . "\n", FILE_APPEND | LOCK_EX);
}

/** Répond au navigateur : JSON pour le JavaScript, redirection pour un envoi sans JavaScript. */
function repondre(bool $ok, int $code = 200, string $suite = ''): void {
    global $wantsJson;
    if ($wantsJson) {
        http_response_code($ok ? 200 : $code);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        echo json_encode(['ok' => $ok]);
        exit;
    }
    $retour = $_SERVER['HTTP_REFERER'] ?? '/';
    $host = $_SERVER['HTTP_HOST'] ?? '';
    if (parse_url($retour, PHP_URL_HOST) !== $host) $retour = '/';
    if ($ok && $suite !== '') $retour = $suite;
    elseif (!$ok) $retour .= (strpos($retour, '?') === false ? '?' : '&') . 'envoi=erreur';
    header('Location: ' . $retour, true, 303);
    exit;
}

function champ(string $k, int $max = 300): string {
    $v = $_POST[$k] ?? '';
    if (is_array($v)) $v = implode(', ', array_map('strval', $v));
    $v = preg_replace('/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/u', '', trim((string)$v)) ?? '';
    return mb_substr($v, 0, $max);
}

function h(string $s): string { return htmlspecialchars($s, ENT_QUOTES | ENT_HTML5, 'UTF-8'); }

function brevo(array $cfg, string $path, array $body): bool {
    $ch = curl_init('https://api.brevo.com/v3/' . $path);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT => 15,
        CURLOPT_HTTPHEADER => ['accept: application/json', 'content-type: application/json', 'api-key: ' . $cfg['brevo_key']],
        CURLOPT_POSTFIELDS => json_encode($body, JSON_UNESCAPED_UNICODE),
    ]);
    $rep = curl_exec($ch);
    $code = (int)curl_getinfo($ch, CURLINFO_HTTP_CODE);
    $err = curl_error($ch);
    curl_close($ch);
    if ($code >= 200 && $code < 300) return true;
    journal("Brevo $path : HTTP $code $err " . mb_substr((string)$rep, 0, 300));
    return false;
}

function inscrire(array $cfg, string $email, string $lang): bool {
    return brevo($cfg, 'contacts', [
        'email' => $email,
        'updateEnabled' => true,
        'listIds' => array_map('intval', $cfg['list_ids'] ?? [3]),
        'attributes' => ['SOURCE' => 'website', 'LANGUE' => $lang],
    ]);
}

function courriel(array $cfg, array $to, string $sujet, string $html, ?array $replyTo = null): bool {
    $body = [
        'sender' => ['name' => $cfg['from_name'] ?? 'hoona', 'email' => $cfg['from_email']],
        'to' => [$to],
        'subject' => $sujet,
        'htmlContent' => $html,
    ];
    if ($replyTo) $body['replyTo'] = $replyTo;
    return brevo($cfg, 'smtp/email', $body);
}

function tableau(array $lignes): string {
    $t = '';
    foreach ($lignes as $label => $val) {
        if ($val === '') continue;
        $t .= '<tr><td style="padding:4px 12px 4px 0;color:#666;vertical-align:top">' . h($label) . '</td><td style="padding:4px 0">' . nl2br(h($val)) . '</td></tr>';
    }
    return '<table style="border-collapse:collapse;font:15px/1.5 Arial,sans-serif">' . $t . '</table>';
}

/** Envoi sans JavaScript : rien n'est envoyé, le visiteur voit comment nous joindre autrement. */
function refus_sans_js(string $lang): void {
    $t = [
        'fr' => ["Votre message n'a pas pu être envoyé", "Un problème technique a empêché l'envoi du formulaire. Écrivez-nous directement à %s ou appelez-nous au %s : nous vous répondrons avec plaisir.", 'Revenir au site'],
        'nl' => ['Je bericht kon niet worden verzonden', 'Door een technisch probleem kon het formulier niet worden verzonden. Schrijf ons rechtstreeks op %s of bel ons op %s: we helpen je graag verder.', 'Terug naar de site'],
        'en' => ['Your message could not be sent', 'A technical problem stopped the form from being sent. Write to us directly at %s or call us on %s: we\'ll be glad to help.', 'Back to the site'],
    ];
    if (!isset($t[$lang])) $lang = 'fr';
    $t = $t[$lang];
    $retour = $_SERVER['HTTP_REFERER'] ?? '';
    if (parse_url($retour, PHP_URL_HOST) !== ($_SERVER['HTTP_HOST'] ?? '')) $retour = '/' . $lang . '/';
    http_response_code(400);
    header('Content-Type: text/html; charset=utf-8');
    header('Cache-Control: no-store');
    header('X-Robots-Tag: noindex');
    $mail = '<a href="mailto:hello@hoona.life">hello@hoona.life</a>';
    $tel = '<a href="tel:+32471250922">+32 471 25 09 22</a>';
    echo '<!DOCTYPE html><html lang="' . $lang . '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
       . '<meta name="robots" content="noindex"><title>' . h($t[0]) . ' · hoona</title></head>'
       . '<body style="margin:0;background:#f6f1ea;color:#1d2b36;font:17px/1.6 Georgia,serif">'
       . '<main style="max-width:560px;margin:12vh auto;padding:0 24px"><h1 style="font-weight:normal;font-size:28px;line-height:1.3">' . h($t[0]) . '</h1>'
       . '<p>' . sprintf(h($t[1]), $mail, $tel) . '</p>'
       . '<p><a href="' . h($retour) . '">' . h($t[2]) . '</a></p></main></body></html>';
    exit;
}

function page_html(string $contenu): string {
    return '<!DOCTYPE html><html><body style="font:15px/1.6 Arial,sans-serif;color:#222;max-width:620px">' . $contenu . '</body></html>';
}

/* ---------- Contrôles d'entrée ---------- */
if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') { http_response_code(405); header('Allow: POST'); exit; }

$form = champ('form-name', 40);
if (!in_array($form, FORMS, true)) repondre(false, 400);

// Robots : champ piège rempli ou formulaire rempli trop vite. On fait semblant d'accepter.
if (champ('site') !== '') repondre(true);
if (isset($_POST['ms']) && (int)$_POST['ms'] < MIN_MS) repondre(true);
// Champ ms absent : envoi sans le JavaScript du site. Depuis décembre 2026, tous les spams reçus arrivent ainsi
// (robots qui postent directement). La demande est copiée puis refusée avec un message visible : voir refus_sans_js().
$sansJs = !isset($_POST['ms']);

$cfgFile = $PRIVE . '/config.php';
$cfg = is_file($cfgFile) ? include $cfgFile : null;
if (!is_array($cfg) || empty($cfg['brevo_key']) || empty($cfg['to']) || empty($cfg['from_email'])) {
    journal('Configuration absente ou incomplète');
    repondre(false, 500);
}

// Limite d'envois par adresse IP (adresse non conservée : empreinte seulement).
$dirLim = $PRIVE . '/limites';
if (!is_dir($dirLim)) @mkdir($dirLim, 0700, true);
$fLim = $dirLim . '/' . hash('sha256', ($_SERVER['REMOTE_ADDR'] ?? '') . '|' . substr(hash('sha256', $cfg['brevo_key']), 0, 16));
$now = time();
$hits = array_filter(array_map('intval', is_file($fLim) ? file($fLim, FILE_IGNORE_NEW_LINES) : []), fn($t) => $t > $now - RATE_WINDOW);
if (count($hits) >= RATE_MAX) { journal("Limite atteinte ($form)"); repondre(false, 429); }
$hits[] = $now;
@file_put_contents($fLim, implode("\n", $hits), LOCK_EX);

$email = champ('email', 254);
if (!filter_var($email, FILTER_VALIDATE_EMAIL)) repondre(false, 400);

// Langue du visiteur. Dans demande-entreprise, le champ « langue » est celui de l'activité : la langue du site vient de « langue_site ».
$lang = champ($form === 'demande-entreprise' ? 'langue_site' : 'langue', 5);
if (!in_array($lang, LANGS, true)) $lang = 'fr';

$hoteProd = in_array($_SERVER['HTTP_HOST'] ?? '', ['www.hoona.life', 'hoona.life'], true);
$prefixe = $hoteProd ? '' : '[TEST ' . ($_SERVER['HTTP_HOST'] ?? '?') . '] ';

/* ---------- Copie de sécurité (30 jours, hors du web) ---------- */
$dirDem = $PRIVE . '/demandes';
if (!is_dir($dirDem)) @mkdir($dirDem, 0700, true);
$copie = ['date' => date('c'), 'formulaire' => $form, 'hote' => $_SERVER['HTTP_HOST'] ?? ''] + ($sansJs ? ['refus' => 'envoi sans JavaScript'] : []);
foreach ($_POST as $k => $v) {
    if (in_array($k, ['site', 'ms', 'form-name'], true)) continue;
    $copie[$k] = champ((string)$k, 5000);
}
$fDem = $dirDem . '/' . date('Y-m-d') . '.jsonl';
@file_put_contents($fDem, json_encode($copie, JSON_UNESCAPED_UNICODE) . "\n", FILE_APPEND | LOCK_EX);
@chmod($fDem, 0600);
foreach (glob($dirDem . '/*.jsonl') ?: [] as $f) {
    if (filemtime($f) < $now - KEEP_DAYS * 86400) @unlink($f);
}
if ($sansJs) refus_sans_js($lang);

$signature = '<p>L\'équipe hoona<br>Elisabethlaan 6, 3080 Tervuren<br>+32 471 25 09 22 · <a href="mailto:hello@hoona.life">hello@hoona.life</a></p>';
$signatures = [
    'fr' => $signature,
    'nl' => '<p>Het hoona-team<br>Elisabethlaan 6, 3080 Tervuren<br>+32 471 25 09 22 · <a href="mailto:hello@hoona.life">hello@hoona.life</a></p>',
    'en' => '<p>The hoona team<br>Elisabethlaan 6, 3080 Tervuren<br>+32 471 25 09 22 · <a href="mailto:hello@hoona.life">hello@hoona.life</a></p>',
];
// Pages de remerciement après un envoi sans JavaScript. Vide = retour à la page d'origine (pages NL/EN à renseigner une fois créées).
$merci = [
    'demande-entreprise' => ['fr' => '/fr/merci-entreprise', 'nl' => '/nl/bedankt-bedrijven', 'en' => '/en/thank-you-companies'],
    'reservation-sejour' => ['fr' => '/fr/merci-sejour', 'nl' => '/nl/bedankt-verblijf', 'en' => '/en/thank-you-stay'],
];
$admin = ['email' => $cfg['to']];
$equipe = ['email' => $cfg['to'], 'name' => 'hoona'];

/* ---------- Newsletter : comme l'ancien site (liste 3, puis modèle de bienvenue) ---------- */
if ($form === 'newsletter') {
    if (!inscrire($cfg, $email, $lang)) repondre(false, 502);
    if (!empty($cfg['welcome_template'])) {
        brevo($cfg, 'smtp/email', ['sender' => ['name' => $cfg['from_name'] ?? 'hoona', 'email' => $cfg['from_email']], 'to' => [['email' => $email]], 'templateId' => (int)$cfg['welcome_template']]);
    }
    repondre(true);
}

/* ---------- Contact ---------- */
if ($form === 'contact') {
    $nom = champ('nom', 120);
    $sujets = ['sejour' => 'Un séjour immersif', 'experience' => "Une expérience d'une demi-journée", 'soin' => 'Une séance ou un accompagnement',
               'session' => 'Une session collective', 'cadeau' => 'Un bon cadeau', 'entreprise' => 'Un projet pour une entreprise ou une équipe', 'autre' => 'Autre chose'];
    $sujet = $sujets[champ('sujet', 40)] ?? champ('sujet', 80);
    $message = champ('message', 5000);
    if ($nom === '' || $message === '') repondre(false, 400);
    $lettre = isset($_POST['lettre']);
    $lignes = ['Sujet' => $sujet, 'Nom' => $nom, 'E-mail' => $email, 'Téléphone' => champ('tel', 40), 'Langue' => strtoupper($lang),
               'Lettre hoona' => $lettre ? 'oui' : 'non', 'Message' => $message, 'Page' => champ('page', 200)];
    if (!courriel($cfg, $admin, $prefixe . 'Site hoona : contact (' . $sujet . ') de ' . $nom,
                  page_html('<p>Nouvelle demande reçue par le formulaire de contact.</p>' . tableau($lignes)), ['email' => $email, 'name' => $nom])) {
        repondre(false, 502);
    }
    $accuse = [
        'fr' => ['hoona : nous avons bien reçu votre message', "<p>Bonjour %s,</p><p>Merci pour votre message. Nous l'avons bien reçu et nous revenons vers vous au plus vite.</p><p>Pour rappel, voici ce que vous nous avez écrit :</p>"],
        'nl' => ['hoona: we hebben je bericht goed ontvangen', '<p>Hallo %s,</p><p>Bedankt voor je bericht. We hebben het goed ontvangen en nemen zo snel mogelijk contact met je op.</p><p>Ter herinnering, dit schreef je ons:</p>'],
        'en' => ['hoona: we have received your message', '<p>Hello %s,</p><p>Thank you for your message. We have received it and will get back to you as soon as possible.</p><p>For your records, here is what you wrote:</p>'],
    ][$lang];
    courriel($cfg, ['email' => $email, 'name' => $nom], $prefixe . $accuse[0],
             page_html(sprintf($accuse[1], h($nom)) . '<blockquote style="border-left:3px solid #ccc;margin:0;padding-left:12px">' . nl2br(h($message)) . '</blockquote>' . $signatures[$lang]), $equipe);
    if ($lettre) inscrire($cfg, $email, $lang);
    repondre(true);
}

/* ---------- Demande entreprise ---------- */
if ($form === 'demande-entreprise') {
    $nom = champ('nom', 120);
    $societe = champ('societe', 160);
    if ($nom === '' || $societe === '') repondre(false, 400);
    $lignes = ['Langue du visiteur' => strtoupper($lang), 'Entreprise' => $societe, 'Fonction' => champ('fonction', 120), 'Nom' => $nom, 'E-mail' => $email, 'Téléphone' => champ('tel', 40),
               'Participants' => champ('participants', 40), 'Format' => champ('format', 120), 'Période' => champ('periode', 120),
               'Objectifs' => champ('objectif', 400), "Langue de l'activité" => champ('langue', 40), 'Budget' => champ('budget', 120),
               'Message' => champ('message', 5000), 'Page' => champ('page', 200)];
    if (!courriel($cfg, $admin, $prefixe . 'Site hoona : demande entreprise de ' . $societe,
                  page_html('<p>Nouvelle demande reçue par le formulaire entreprises.</p>' . tableau($lignes)), ['email' => $email, 'name' => $nom])) {
        repondre(false, 502);
    }
    $accuse = [
        'fr' => ['hoona : votre demande pour votre équipe', '<p>Bonjour %s,</p><p>Votre demande pour votre équipe est bien arrivée. Nous revenons vers vous par e-mail ou par téléphone pour fixer un premier échange.</p>',
                 ['Entreprise' => 'Entreprise', 'Participants' => 'Participants', 'Format' => 'Format', 'Période' => 'Période', 'Message' => 'Message']],
        'nl' => ['hoona: je aanvraag voor jouw team', '<p>Hallo %s,</p><p>Je aanvraag voor jouw team is goed aangekomen. We nemen per e-mail of telefoon contact met je op om een eerste gesprek te plannen.</p>',
                 ['Entreprise' => 'Bedrijf', 'Participants' => 'Deelnemers', 'Format' => 'Formule', 'Période' => 'Periode', 'Message' => 'Bericht']],
        'en' => ['hoona: your request for your team', '<p>Hello %s,</p><p>Your request for your team has reached us. We will get back to you by e-mail or phone to set up a first conversation.</p>',
                 ['Entreprise' => 'Company', 'Participants' => 'Participants', 'Format' => 'Format', 'Période' => 'Period', 'Message' => 'Message']],
    ][$lang];
    $recapAccuse = [];
    /* Les choix arrivent en français (valeurs des options) : l'e-mail interne les garde, l'accusé les traduit. */
    $choix = [
        'nl' => ['Moins de 8' => 'Minder dan 8', '8 à 15' => '8 tot 15', '16 à 30' => '16 tot 30', 'Plus de 30' => 'Meer dan 30',
                 'Je ne sais pas encore' => 'Ik weet het nog niet', 'Demi-journée' => 'Halve dag', 'Journée' => 'Dag',
                 'Plusieurs jours, avec hébergement' => 'Meerdere dagen, met overnachting', 'Atelier dans nos locaux' => 'Workshop in onze lokalen'],
        'en' => ['Moins de 8' => 'Fewer than 8', '8 à 15' => '8 to 15', '16 à 30' => '16 to 30', 'Plus de 30' => 'More than 30',
                 'Je ne sais pas encore' => "I don't know yet", 'Demi-journée' => 'Half-day', 'Journée' => 'Day',
                 'Plusieurs jours, avec hébergement' => 'Several days, with accommodation', 'Atelier dans nos locaux' => 'Workshop at our premises'],
    ];
    foreach ($accuse[2] as $cle => $libelle) {
        $val = $lignes[$cle] ?? '';
        if (in_array($cle, ['Participants', 'Format'], true) && isset($choix[$lang][$val])) $val = $choix[$lang][$val];
        $recapAccuse[$libelle] = $val;
    }
    courriel($cfg, ['email' => $email, 'name' => $nom], $prefixe . $accuse[0],
             page_html(sprintf($accuse[1], h($nom)) . tableau($recapAccuse) . $signatures[$lang]), $equipe);
    repondre(true, 200, $merci['demande-entreprise'][$lang]);
}

/* ---------- Réservation de séjour ---------- */
if ($form === 'reservation-sejour') {
    $prenom = champ('prenom', 80);
    $nom = champ('nom', 120);
    if ($prenom === '' || $nom === '' || !isset($_POST['conditions'])) repondre(false, 400);
    $lettre = isset($_POST['lettre']);
    /* Montants au format de la langue : FR « 2.950 € » (comme sur le site), NL « € 2.950 », EN « €2,950 ». */
    $montant = function (string $k, string $l): string {
        $v = champ($k, 20);
        if ($v === '' || !is_numeric($v)) return $v === '' ? '' : $v . ' €';
        $n = number_format((float) $v, 0, ',', $l === 'en' ? ',' : '.');
        return $l === 'en' ? '€' . $n : ($l === 'nl' ? "€\u{00A0}" . $n : $n . "\u{00A0}€");
    };
    $eur = fn(string $k) => $montant($k, 'fr');
    $recap = ['Séjour' => champ('sejour_libelle', 200) ?: champ('sejour', 80), 'Chambre' => champ('chambre_libelle', 120) ?: champ('chambre', 40),
              'Personnes' => champ('personnes', 5), 'Prix par personne' => $eur('prix_par_personne'), 'Total' => $eur('total'),
              'Montant à régler à la réservation' => $eur('acompte'), 'Solde' => in_array(champ('solde', 20), ['', '0'], true) ? '' : $eur('solde')];
    $lignes = $recap + ['Langue' => strtoupper($lang), 'Prénom' => $prenom, 'Nom' => $nom, 'E-mail' => $email, 'Téléphone' => champ('tel', 40), 'Message' => champ('message', 5000),
              'Conditions acceptées' => 'oui', 'Lettre hoona' => $lettre ? 'oui' : 'non', 'Page' => champ('page', 200),
              'utm_source' => champ('utm_source', 100), 'utm_medium' => champ('utm_medium', 100), 'utm_campaign' => champ('utm_campaign', 100),
              'utm_content' => champ('utm_content', 100), 'gclid' => champ('gclid', 200), 'fbclid' => champ('fbclid', 200)];
    if (!courriel($cfg, $admin, $prefixe . 'Site hoona : demande de réservation de ' . $prenom . ' ' . $nom,
                  page_html('<p>Nouvelle demande de réservation de séjour.</p>' . tableau($lignes)), ['email' => $email, 'name' => "$prenom $nom"])) {
        repondre(false, 502);
    }
    $accuse = [
        'fr' => ['hoona : votre demande de réservation', '<p>Bonjour %s,</p><p>Votre demande de réservation est bien arrivée. Nous revenons vers vous sous deux jours ouvrés, par e-mail ou par téléphone, avec le lien de paiement du séjour.</p>',
                 ['Séjour' => 'Séjour', 'Chambre' => 'Chambre', 'Personnes' => 'Personnes', 'Prix par personne' => 'Prix par personne', 'Total' => 'Total',
                  'Montant à régler à la réservation' => 'Montant à régler à la réservation', 'Solde' => 'Solde']],
        'nl' => ['hoona: je reserveringsaanvraag', '<p>Hallo %s,</p><p>Je reserveringsaanvraag is goed aangekomen. Binnen twee werkdagen nemen we per e-mail of telefoon contact met je op, met de betaallink voor het immersieve verblijf.</p>',
                 ['Séjour' => 'Immersief verblijf', 'Chambre' => 'Kamer', 'Personnes' => 'Personen', 'Prix par personne' => 'Prijs per persoon', 'Total' => 'Totaal',
                  'Montant à régler à la réservation' => 'Te betalen bij de reservatie', 'Solde' => 'Saldo']],
        'en' => ['hoona: your booking request', '<p>Hello %s,</p><p>Your booking request has reached us. We will get back to you within two working days, by e-mail or phone, with the payment link for your immersive stay.</p>',
                 ['Séjour' => 'Immersive stay', 'Chambre' => 'Room', 'Personnes' => 'Guests', 'Prix par personne' => 'Price per person', 'Total' => 'Total',
                  'Montant à régler à la réservation' => 'Amount due at booking', 'Solde' => 'Balance']],
    ][$lang];
    $recapAccuse = [];
    $montantsAccuse = ['Prix par personne' => 'prix_par_personne', 'Total' => 'total', 'Montant à régler à la réservation' => 'acompte', 'Solde' => 'solde'];
    foreach ($accuse[2] as $cle => $libelle) {
        $val = $recap[$cle] ?? '';
        if ($val !== '' && isset($montantsAccuse[$cle])) $val = $montant($montantsAccuse[$cle], $lang);
        $recapAccuse[$libelle] = $val;
    }
    courriel($cfg, ['email' => $email, 'name' => "$prenom $nom"], $prefixe . $accuse[0],
             page_html(sprintf($accuse[1], h($prenom)) . tableau($recapAccuse) . $signatures[$lang]), $equipe);
    if ($lettre) inscrire($cfg, $email, $lang);
    repondre(true, 200, $merci['reservation-sejour'][$lang]);
}

repondre(false, 400);
